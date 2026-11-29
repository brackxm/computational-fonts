# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Virtual pointer bits and allocation authority, checked with native LLVM."""
import ctypes
import itertools
import json
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_vectors import native_vector
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap


VIRTUAL = {'pointer_model':'virtual'}


def roundtrip_source(path):
    transfer = {
        'direct':'%number=ptrtoint ptr %p to i64\n%q=inttoptr i64 %number to ptr',
        'integer_memory':'''%slot=alloca i64,align 8
%number=ptrtoint ptr %p to i64
store i64 %number,ptr %slot,align 8
%bits=load i64,ptr %slot,align 8
%q=inttoptr i64 %bits to ptr''',
        'pointer_memory':'''%slot=alloca ptr,align 8
store ptr %p,ptr %slot,align 8
%bits=load i64,ptr %slot,align 8
%q=inttoptr i64 %bits to ptr''',
        'byte_copy':'''%slot=alloca ptr,align 8
%copy=alloca i64,align 8
store ptr %p,ptr %slot,align 8
'''+''.join(f'%s{i}=getelementptr i8,ptr %slot,i64 {i}\n%d{i}=getelementptr i8,ptr %copy,i64 {i}\n'
                     f'%b{i}=load i8,ptr %s{i}\nstore i8 %b{i},ptr %d{i}\n' for i in range(8))+'''
%q=load ptr,ptr %copy,align 8''',
        'byte_math':'''%slot=alloca ptr,align 8
store ptr %p,ptr %slot,align 8
'''+''.join(f'%s{i}=getelementptr i8,ptr %slot,i64 {i}\n%b{i}=load i8,ptr %s{i}\n'
                     f'%z{i}=zext i8 %b{i} to i64\n%w{i}=shl i64 %z{i},{8*i}\n'+
                     (f'%o{i}=or i64 %o{i-1},%w{i}\n' if i else '%o0=or i64 %w0,0\n') for i in range(8))+'''
%q=inttoptr i64 %o7 to ptr''',
        'vector_bits':'''%number=ptrtoint ptr %p to i64
%bytes=bitcast i64 %number to <8 x i8>
%copy=bitcast <8 x i8> %bytes to i64
%q=inttoptr i64 %copy to ptr''',
        'internal_call':'''%number=ptrtoint ptr %p to i64
%copy=call i64 @identity(i64 %number)
%q=inttoptr i64 %copy to ptr''',
    }[path]
    return f'''define i64 @identity(i64 %x){{ret i64 %x}}
define i32 @compute(i32 %value){{
%p=alloca i32,align 4
store i32 %value,ptr %p
{transfer}
%r=load i32,ptr %q
ret i32 %r}}'''


@pytest.mark.parametrize('path',['direct','integer_memory','pointer_memory','byte_copy','byte_math','vector_bits','internal_call'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_pointer_integer_and_byte_roundtrips_native(path,binary,optimize,tmp_path):
    source = roundtrip_source(path)
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,
                                                     function='compute',optimize=optimize,**VIRTUAL) as machine:
        for value in [0,1,42,0x80000000,0xffffffff]: assert machine.invoke(value)==native(value)==value
        assert machine.manifest['pointer_model']=='virtual-provenance-v1'


@pytest.mark.parametrize('optimize',[False,True])
def test_pointer_offsets_tagging_and_difference_native(optimize,tmp_path):
    source = '''define i32 @compute(i32 %value,i32 %index){
%a=alloca [4 x i32],align 16
store [4 x i32] zeroinitializer,ptr %a,align 16
%index64=zext i32 %index to i64
%p=getelementptr [4 x i32],ptr %a,i64 0,i64 %index64
store i32 %value,ptr %p,align 4
%bits=ptrtoint ptr %a to i64
%tagged=or i64 %bits,3
%clean=and i64 %tagged,-4
%offset=mul i64 %index64,4
%number=add i64 %clean,%offset
%q=inttoptr i64 %number to ptr
%v=load i32,ptr %q,align 4
%end=ptrtoint ptr %q to i64
%diff=sub i64 %end,%bits
%d=trunc i64 %diff to i32
%r=xor i32 %v,%d
ret i32 %r}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute',optimize=optimize,**VIRTUAL) as machine:
        for value,index in itertools.product([0,7,0xffffffff],range(4)):
            assert machine.invoke(value,index)==native(value,index)==value^(4*index)


@pytest.mark.parametrize('phi',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_selected_integer_origins_native(phi,optimize,tmp_path):
    choose = '%bits=select i1 %pick,i64 %ai,i64 %bi'
    if phi: choose = '''br i1 %pick,label %yes,label %no
yes: br label %join
no: br label %join
join: %bits=phi i64 [%ai,%yes],[%bi,%no]'''
    source = f'''define i32 @compute(i32 %x,i32 %y,i1 %pick){{
%a=alloca i32
%b=alloca i32
store i32 %x,ptr %a
store i32 %y,ptr %b
%ai=ptrtoint ptr %a to i64
%bi=ptrtoint ptr %b to i64
{choose}
%q=inttoptr i64 %bits to ptr
%r=load i32,ptr %q
ret i32 %r}}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute',optimize=optimize,**VIRTUAL) as machine:
        for x,y,pick in itertools.product([0,7,0xffffffff],[19,0x80000000],[0,1]):
            assert machine.invoke(x,y,pick)==native(x,y,pick)==(x if pick else y)


@pytest.mark.parametrize('width',[1,8,33,64,65,128])
@pytest.mark.parametrize('binary',[False,True])
def test_integer_cast_truncation_zero_extension_native(width,binary,tmp_path):
    source = f'''define i128 @compute(i{width} %x){{
%p=inttoptr i{width} %x to ptr
%r=ptrtoint ptr %p to i128
ret i128 %r}}'''
    rng = random.Random(width)
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,
                                                     function='compute',**VIRTUAL) as machine:
        for x in [0,1,(1<<width)-1]+[rng.getrandbits(width) for _ in range(8)]:
            args = [x] if width<=64 else [x&((1<<64)-1),x>>64]
            assert machine.invoke(*args)==native(*args)==(x&((1<<64)-1),0)


@pytest.mark.parametrize('predicate',['eq','ne','ult','ule','ugt','uge','slt','sle','sgt','sge'])
def test_ordered_pointer_comparisons_within_allocation_native(predicate,tmp_path):
    source = f'''define i1 @compute(i32 %x,i32 %y){{
%a=alloca [8 x i8]
%p=getelementptr i8,ptr %a,i32 %x
%q=getelementptr i8,ptr %a,i32 %y
%r=icmp {predicate} ptr %p,%q
ret i1 %r}}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute',**VIRTUAL) as machine:
        for x,y in itertools.product(range(9),repeat=2): assert machine.invoke(x,y)==native(x,y)


@pytest.mark.parametrize('predicate', ['eq', 'ult', 'sge'])
@pytest.mark.parametrize('optimize', [False, True])
def test_pointer_samesign_compares_modeled_addresses(predicate, optimize, tmp_path):
    source = f'''
    define i1 @compute(i64 %a, i64 %b) {{
      %left = inttoptr i64 %a to ptr
      %right = inttoptr i64 %b to ptr
      %result = icmp samesign {predicate} ptr %left, %right
      ret i1 %result
    }}'''
    negative = 1 << 63
    with native_vector(tmp_path, source) as native, font(
            tmp_path, bitcode(source) if optimize else source, optimize=optimize, **VIRTUAL) as machine:
        if optimize:
            assert machine.manifest['optimization_skipped'] == {'reason': 'pointer-samesign'}
        for left, right in [(0, 0), (7, 3), (3, 7), (negative, negative + 7), (negative + 7, negative)]:
            assert machine.invoke(left, right) == native(left, right)
        for left, right in [(1, negative), (negative, 1)]:
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(left, right)


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_function_pointer_representations_global_expressions_native(binary,optimize,tmp_path):
    source = '''@callbacks=constant [2 x i64] [i64 ptrtoint(ptr @add to i64),i64 ptrtoint(ptr @sub to i64)]
@data=global [2 x i32] [i32 7,i32 13]
@relocation=constant i64 add(i64 ptrtoint(ptr @data to i64),i64 4)
define i32 @add(i32 %x){%r=add i32 %x,3
ret i32 %r}
define i32 @sub(i32 %x){%r=sub i32 %x,5
ret i32 %r}
define i32 @compute(i32 %x,i1 %choose){
%index=zext i1 %choose to i64
%slot=getelementptr [2 x i64],ptr @callbacks,i64 0,i64 %index
%bits=load i64,ptr %slot
%tag=or i64 %bits,1
%clean=and i64 %tag,-2
%f=inttoptr i64 %clean to ptr
%r=call i32 %f(i32 %x)
%addr=load i64,ptr @relocation
%p=inttoptr i64 %addr to ptr
%value=load i32,ptr %p
%out=add i32 %r,%value
ret i32 %out}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,
                                                     function='compute',optimize=optimize,**VIRTUAL) as machine:
        for x,which in itertools.product([0,7,0xffffffff],[0,1]):
            assert machine.invoke(x,which)==native(x,which)==(x+(8 if which else 16))&0xffffffff


@pytest.mark.parametrize('binary',[False,True])
def test_vector_pointer_casts_native(binary,tmp_path):
    source = '''define <2 x i32> @compute(i32 %x,i32 %y){
%a=alloca i32
%b=alloca i32
store i32 %x,ptr %a
store i32 %y,ptr %b
%p0=insertelement <2 x ptr> poison,ptr %a,i32 0
%p1=insertelement <2 x ptr> %p0,ptr %b,i32 1
%v=ptrtoint <2 x ptr> %p1 to <2 x i128>
%p=inttoptr <2 x i128> %v to <2 x ptr>
%q0=extractelement <2 x ptr> %p,i32 0
%q1=extractelement <2 x ptr> %p,i32 1
%x0=load i32,ptr %q0
%x1=load i32,ptr %q1
%r0=insertelement <2 x i32> poison,i32 %x0,i32 0
%r1=insertelement <2 x i32> %r0,i32 %x1,i32 1
ret <2 x i32> %r1}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,
                                                     function='compute',**VIRTUAL) as machine:
        for x,y in [(0,7),(3,19),(0xffffffff,0x80000000)]: assert machine.invoke(x,y)==native(x,y)==(x,y)


@pytest.mark.parametrize('operation',['ptrtoint','inttoptr','byte_load'])
@pytest.mark.parametrize('freeze',[False,True])
def test_cast_and_byte_poison_preserved_or_frozen(operation,freeze,tmp_path):
    source = {
        'ptrtoint':'%r=ptrtoint ptr poison to i64',
        'inttoptr':'%p=inttoptr i64 poison to ptr\n%r=ptrtoint ptr %p to i64',
        'byte_load':'%slot=alloca ptr\nstore ptr poison,ptr %slot\n%r=load i64,ptr %slot,align 8',
    }[operation]
    tail = '%f=freeze i64 %r\nret i64 %f' if freeze else 'ret i64 %r'
    with font(tmp_path,'define i64 @compute(){'+source+'\n'+tail+'}',function='compute',**VIRTUAL) as machine:
        if freeze: assert machine.invoke()==0
        else:
            with pytest.raises(WasmTrap,match='poison_result'): machine.invoke()


@pytest.mark.parametrize('offset',[4,8,1<<32,-1])
def test_pointer_arithmetic_cannot_acquire_unrelated_allocation(offset,tmp_path):
    # A and B have neighboring virtual banks; a full-bank step must retain A's
    # authority rather than becoming a valid pointer to B's bytes.
    source = f'''define i32 @compute(){{
%a=alloca i32
%b=alloca i32
store i32 19,ptr %b
%bits=ptrtoint ptr %a to i64
%changed=add i64 %bits,{offset}
%p=inttoptr i64 %changed to ptr
%v=load i32,ptr %p,align 1
ret i32 %v}}'''
    with font(tmp_path,source,function='compute',**VIRTUAL) as machine:
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke()


def test_unrelated_integer_bits_do_not_grant_allocation_authority(tmp_path):
    source = '''define i32 @compute(i64 %bits){%a=alloca i32
store i32 19,ptr %a
%p=inttoptr i64 %bits to ptr
%v=load i32,ptr %p
ret i32 %v}'''
    with font(tmp_path,source,function='compute',**VIRTUAL) as machine:
        for bits in [0,1,1<<32]:
            with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(bits)


def test_numeric_bits_roundtrip_without_dereference(tmp_path):
    source = '''define i64 @compute(i64 %bits){%p=inttoptr i64 %bits to ptr
%r=ptrtoint ptr %p to i64
ret i64 %r}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute',**VIRTUAL) as machine:
        for bits in [0,1,1<<32,(1<<64)-1]: assert machine.invoke(bits)==native(bits)==bits


def test_partial_pointer_byte_writes_retain_origin_and_change_offset_native(tmp_path):
    source = '''define i8 @compute(i8 %x){%a=alloca [8 x i8],align 8
store [8 x i8] zeroinitializer,ptr %a,align 8
%p=getelementptr i8,ptr %a,i64 3
store i8 %x,ptr %p
%slot=alloca ptr,align 8
store ptr %p,ptr %slot
%byte=load i8,ptr %slot
%before=add i8 %byte,-1
store i8 %before,ptr %slot
%q=load ptr,ptr %slot
%expected=getelementptr i8,ptr %a,i64 2
%same=icmp eq ptr %q,%expected
%value=load i8,ptr %p
%out=select i1 %same,i8 %value,i8 0
ret i8 %out}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute',**VIRTUAL) as machine:
        for value in [1,19,255]: assert machine.invoke(value)==native(value)==value


def test_opaque_mode_keeps_its_existing_rejections(tmp_path):
    with pytest.raises(LLVMError,match='pointer-model virtual'):
        compile_ir(roundtrip_source('direct'),function='compute')
    with pytest.raises(LLVMError,match='pointer_model'):
        compile_ir('define i8 @f(){ret i8 7}',pointer_model='host')


@pytest.mark.parametrize('vector',[False,True])
def test_pointer_mask_preserves_data_pointer_authority_native(vector,tmp_path):
    declaration = ('declare <2 x ptr> @llvm.ptrmask.v2p0.v2i64(<2 x ptr>,<2 x i64>)' if vector else
                   'declare ptr @llvm.ptrmask.p0.i64(ptr,i64)')
    operation = '''%v0=insertelement <2 x ptr> poison,ptr %tagged,i32 0
%v1=insertelement <2 x ptr> %v0,ptr %tagged,i32 1
%masked=call <2 x ptr> @llvm.ptrmask.v2p0.v2i64(<2 x ptr> %v1,<2 x i64> <i64 -4,i64 -4>)
%q=extractelement <2 x ptr> %masked,i32 0''' if vector else '%q=call ptr @llvm.ptrmask.p0.i64(ptr %tagged,i64 -4)'
    source = declaration+f'''\ndefine i32 @compute(i32 %x){{%a=alloca i32,align 4
store i32 %x,ptr %a
%bits=ptrtoint ptr %a to i64
%number=or i64 %bits,3
%tagged=inttoptr i64 %number to ptr
{operation}
%r=load i32,ptr %q
ret i32 %r}}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute',**VIRTUAL) as machine:
        for x in [0,19,0xffffffff]: assert machine.invoke(x)==native(x)==x


def test_vector_intrinsics_do_not_acquire_other_lane_origins(tmp_path):
    source = '''declare <2 x i64> @llvm.bitreverse.v2i64(<2 x i64>)
define i32 @compute(){%a=alloca i32
%b=alloca i32
store i32 19,ptr %b
%v0=insertelement <2 x ptr> poison,ptr %a,i32 0
%v1=insertelement <2 x ptr> %v0,ptr %b,i32 1
%bits=ptrtoint <2 x ptr> %v1 to <2 x i64>
%rev=call <2 x i64> @llvm.bitreverse.v2i64(<2 x i64> %bits)
%back=call <2 x i64> @llvm.bitreverse.v2i64(<2 x i64> %rev)
%number=extractelement <2 x i64> %back,i32 0
%changed=add i64 %number,4294967296
%q=inttoptr i64 %changed to ptr
%r=load i32,ptr %q
ret i32 %r}'''
    with font(tmp_path,source,function='compute',**VIRTUAL) as machine:
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke()


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_clang_pointer_frontend_matches_native(level,binary,optimize,tmp_path):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    source = HERE/'examples/pointers.c'
    base = [compiler,f'-O{level}','-Xclang','-disable-lifetime-markers',str(source)]
    path = tmp_path/('pointers.bc' if binary else 'pointers.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library = tmp_path/'pointers.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native = ctypes.CDLL(str(library))
    cases = {
        'tagged_data':list(itertools.product([0,19,0xffffffff],range(4))),
        'tagged_callback':list(itertools.product([0,19,0xffffffff],range(2))),
        'byte_roundtrip':[(x,) for x in [0,19,0xffffffff]],
        'pointer_distance':[(x,) for x in [0,3,15,19]],
        'alignment_offset':[(x,) for x in [0,3,15,19]],
        'numeric_bits':[(x,) for x in [0,1,1<<32,(1<<64)-1]],
        'pointer_patch':[(x,) for x in [0,19,255,0xffffffff]],
    }
    for name,inputs in cases.items():
        reference = getattr(native,name)
        integer = ctypes.c_uint64 if name=='numeric_bits' else ctypes.c_uint32
        reference.restype = integer
        reference.argtypes = [integer]*len(inputs[0])
        with font(tmp_path,path,function=name,optimize=optimize,**VIRTUAL,
                  limits=Limits(max_steps=32,max_memory_bytes=128)) as machine:
            for args in inputs: assert machine.invoke(*args)==reference(*args),(name,args)


from build_examples import DEMOS, demo_options
POINTER_DEMOS = [demo for demo in DEMOS if demo[1] in ('clang-pointers.ll','pointer-addresses.ll')]


@pytest.mark.parametrize('name,source,function,args,expected',POINTER_DEMOS)
def test_bundled_pointer_bitcode_reproduces_fonts(name,source,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/source.replace('.ll','.bc'),function=function,
              **demo_options(source)) as machine:
        assert machine.invoke(*args)==expected
        bundled = HERE/'fonts'/(name+'.ttf')
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest=={**manifest,'llvm_version':list(llvm.llvm_version_info)}


@pytest.mark.parametrize('operation',['atomic_load','rmw','cmpxchg'])
def test_virtual_pointer_bytes_through_atomics_native(operation,tmp_path):
    transfer = {
        'atomic_load':'%bits=load atomic i64,ptr %slot acquire,align 8',
        'rmw':'%old=atomicrmw or ptr %slot,i64 3 seq_cst,align 8\n%tag=load i64,ptr %slot\n%bits=and i64 %tag,-4',
        'cmpxchg':'%r=cmpxchg ptr %slot,ptr %a,ptr %b seq_cst seq_cst,align 8\n%bits=load i64,ptr %slot',
    }[operation]
    source = f'''define i32 @compute(i32 %x,i32 %y){{
%a=alloca i32,align 4
%b=alloca i32,align 4
%slot=alloca ptr,align 8
store i32 %x,ptr %a
store i32 %y,ptr %b
store atomic ptr %a,ptr %slot release,align 8
{transfer}
%p=inttoptr i64 %bits to ptr
%value=load i32,ptr %p
ret i32 %value}}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute',**VIRTUAL) as machine:
        for x,y in [(0,19),(42,7),(0xffffffff,0)]:
            assert machine.invoke(x,y)==native(x,y)==(y if operation=='cmpxchg' else x)


@pytest.mark.parametrize('nullable',[False,True])
def test_inttoptr_dereferenceability_metadata(nullable,tmp_path):
    tag = 'dereferenceable_or_null' if nullable else 'dereferenceable'
    source = f'''define i1 @compute(i32 %offset,i1 %null){{
%a=alloca [4 x i8]
%ai=ptrtoint ptr %a to i64
%o=zext i32 %offset to i64
%bits=add i64 %ai,%o
%number=select i1 %null,i64 0,i64 %bits
%p=inttoptr i64 %number to ptr,!{tag} !0
%r=icmp eq ptr %p,null
ret i1 %r}}
!0=!{{i64 4}}'''
    with font(tmp_path,source,function='compute',**VIRTUAL) as machine:
        assert machine.invoke(0,0)==0
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1,0)
        if nullable: assert machine.invoke(0,1)==1
        else:
            with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(0,1)


def test_raw_nonnull_objectsize_is_unknown_and_null_is_zero(tmp_path):
    source = '''declare i64 @llvm.objectsize.i64.p0(ptr,i1,i1,i1)
define i64 @compute(i64 %bits){%p=inttoptr i64 %bits to ptr
%size=call i64 @llvm.objectsize.i64.p0(ptr %p,i1 false,i1 false,i1 true)
ret i64 %size}'''
    with font(tmp_path,source,function='compute',**VIRTUAL) as machine:
        assert machine.invoke(0)==0
        for bits in [1,1<<32,(1<<64)-1]: assert machine.invoke(bits)==(1<<64)-1


def test_origin_limit_is_enforced_before_expanding_cast_authority():
    from fontcircuit.gsub.circuit import ResourceLimit
    globals_ = '\n'.join(f'@g{i}=global i8 0' for i in range(257))
    previous = '0'
    instructions = []
    for i in range(257):
        instructions += [f'%bits{i}=ptrtoint ptr @g{i} to i64',f'%r{i}=xor i64 %bits{i},{previous}']
        previous = f'%r{i}'
    source = globals_+'\ndefine i64 @compute(){\n'+'\n'.join(instructions)+f'\nret i64 {previous}}}'
    with pytest.raises(ResourceLimit,match='256 origins'):
        compile_ir(source,function='compute',limits=Limits(max_memory_bytes=512),**VIRTUAL)


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_vector_global_address_arithmetic_native(binary,optimize,tmp_path):
    source = '''@a=global [2 x i32] [i32 7,i32 19],align 8
@b=global [2 x i32] [i32 11,i32 42],align 8
@numbers=constant <2 x i64> add (<2 x i64> ptrtoint (<2 x ptr> <ptr @a,ptr @b> to <2 x i64>),<2 x i64> <i64 4,i64 4>)
define i32 @compute(i1 %which){%v=load <2 x i64>,ptr @numbers
%i=zext i1 %which to i32
%bits=extractelement <2 x i64> %v,i32 %i
%p=inttoptr i64 %bits to ptr
%r=load i32,ptr %p
ret i32 %r}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,
                                                     function='compute',optimize=optimize,**VIRTUAL) as machine:
        for which in [0,1]: assert machine.invoke(which)==native(which)==(42 if which else 19)
