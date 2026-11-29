# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Element-wise atomic bulk transfers in the closed single-thread memory model."""
from contextlib import contextmanager, ExitStack
import ctypes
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
from fontcircuit.gsub.circuit import ResourceLimit
from build_examples import DEMOS, demo_options


def runtime_source():
    # LLVM's dynamic-count lowering calls these runtime entry points. With no
    # other threads, libc provides an independent reference for the final bytes.
    text='#include <stddef.h>\n#include <string.h>\n'
    for size in (1,2,4,8,16):
        for op in ('memcpy','memmove'):
            text+=f'void __llvm_{op}_element_unordered_atomic_{size}(void *d,const void *s,size_t n){{{op}(d,s,n);}}\n'
        text+=f'void __llvm_memset_element_unordered_atomic_{size}(void *d,int v,size_t n){{memset(d,v,n);}}\n'
    return text


@contextmanager
def native_atomic_memory(tmp_path,source,function='compute'):
    runtime=tmp_path/'atomic-runtime.c';runtime.write_text(runtime_source())
    with native_vector(tmp_path,source,function=function,link_flags=(str(runtime),)) as reference:yield reference


def memory_source(op='memcpy',element=4,bits=64,*,count=None,full=True):
    is_set=op=='memset';name=f'llvm.{op}.element.unordered.atomic.p0'+('' if is_set else '.p0')+f'.i{bits}'
    length=f'i{bits} '+('%count' if count is None else str(count))
    args=f'ptr align {element} %d,'+('i8 %fill' if is_set else f'ptr align {element} %s')+f',{length},i32 {element}'
    low='['+','.join(f'i8 {i}' for i in range(16))+']'
    high='['+','.join(f'i8 {i}' for i in range(16,32))+']'
    returned='{[16 x i8],[16 x i8]}' if full else '[16 x i8]'
    return f'''@low=global [16 x i8] zeroinitializer,align 16
@high=global [16 x i8] zeroinitializer,align 16
declare void @{name}(ptr,{'i8' if is_set else 'ptr'},i{bits},i32 immarg)
define {returned} @compute(i32 %dest,i32 %source,i{bits} %count,i8 %fill){{
store [16 x i8] {low},ptr @low,align 16
store [16 x i8] {high},ptr @high,align 16
%dl=icmp ult i32 %dest,16
%sl=icmp ult i32 %source,16
%dv=icmp ult i32 %dest,32
%sv=icmp ult i32 %source,32
%db=select i1 %dl,ptr @low,ptr @high
%sb=select i1 %sl,ptr @low,ptr @high
%di=and i32 %dest,15
%si=and i32 %source,15
%d0=getelementptr i8,ptr %db,i32 %di
%s0=getelementptr i8,ptr %sb,i32 %si
%d=select i1 %dv,ptr %d0,ptr null
%s=select i1 %sv,ptr %s0,ptr null
call void @{name}({args})
%lo=load [16 x i8],ptr @low,align 16
'''+('''%hi=load [16 x i8],ptr @high,align 16
%r0=insertvalue {[16 x i8],[16 x i8]} poison,[16 x i8] %lo,0
%r=insertvalue {[16 x i8],[16 x i8]} %r0,[16 x i8] %hi,1
ret {[16 x i8],[16 x i8]} %r}''' if full else 'ret [16 x i8] %lo}')


@pytest.mark.parametrize('op',['memcpy','memmove','memset'])
@pytest.mark.parametrize('element',[1,2,4,8,16])
@pytest.mark.parametrize('bits,binary,optimize',[(32,False,False),(64,True,True)])
def test_atomic_bulk_native_bytes_alignment_bounds_and_counts(op,element,bits,binary,optimize,tmp_path):
    source=memory_source(op,element,bits)
    values=list(range(32))
    data=bitcode(source) if binary else source
    program=compile_ir(data,function='compute',optimize=optimize)
    with native_atomic_memory(tmp_path,source) as native,ExitStack() as stack:
        machine=stack.enter_context(font(tmp_path,data,function='compute',optimize=optimize)) if element==4 and op=='memcpy' and not binary else None
        for dest,start,count in [(0,16,16),(16,0,16),(0,0,element),(element,0,element),(0,element,element),
                                 (0,16,0),(0,16,element+1),(1,16,element),(16,24,16),(24,0,16),(32,0,element)]:
            args=[dest,start,count,0xa5]
            result,flags=evaluate(program,args)
            if not count or count%element:
                assert 'trap.undefined_behavior' in flags
                if machine:
                    with pytest.raises(WasmTrap,match='undefined_behavior'):machine.invoke(*args)
                continue
            if dest>=32 or dest%element or dest%16+count>16 or (op!='memset' and (start>=32 or start%element or start%16+count>16)):
                assert (result,flags)==(tuple(values),{'trap.invalid_memory'})
                if machine:
                    with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(*args)
                continue
            if op=='memcpy' and max(dest,start)<min(dest+count,start+count):
                assert 'trap.memcpy_overlap' in flags
                if machine:
                    with pytest.raises(WasmTrap,match='memcpy_overlap'):machine.invoke(*args)
                continue
            expected=values.copy();expected[dest:dest+count]=[0xa5]*count if op=='memset' else values[start:start+count]
            assert not flags
            assert result==native(*args)==tuple(expected)
            if machine:assert machine.invoke(*args)==tuple(expected)
        assert program.metadata['atomic_memory_model']=='single-thread-per-shape'
        assert program.metadata.get('atomic_memory_intrinsics') or optimize


@pytest.mark.parametrize('op,bits,element',[('memcpy',3,2),('memmove',65,2),('memset',1,1),('memset',128,2)])
def test_atomic_bulk_uses_the_full_count_width(op,bits,element,tmp_path):
    source = memory_source(op,element,bits,full=False)
    with font(tmp_path,bitcode(source),function='compute',optimize=True) as machine:
        def invoke(low,high=0):
            count = (low,high) if bits>64 else (low,)
            return machine.invoke(0,16,*count,0xa5)
        original = tuple(range(16))
        payload = (0xa5,)*element if op=='memset' else tuple(range(16,16+element))
        assert invoke(element)==payload+original[element:]
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            invoke(0)
        if element>1:
            with pytest.raises(WasmTrap,match='undefined_behavior'):
                invoke(1)
        if bits>64:
            for low in (0,element):
                with pytest.raises(WasmTrap,match='invalid_memory'):
                    invoke(low,1)


@pytest.mark.parametrize('op',['memcpy','memmove','memset'])
@pytest.mark.parametrize('element,pointer_model',[(32,'opaque'),(64,'virtual')])
def test_atomic_bulk_handles_larger_power_of_two_elements(op,element,pointer_model,tmp_path):
    suffix = '.p0.i16' if op=='memset' else '.p0.p0.i16'
    name = f'llvm.{op}.element.unordered.atomic'+suffix
    source_type = 'i8' if op=='memset' else 'ptr'
    source_arg = 'i8 %fill' if op=='memset' else f'ptr align {element} %buf'
    destination = '%p2' if op=='memcpy' else '%p1'
    source = f'''
    declare void @{name}(ptr, {source_type}, i16, i32 immarg)
    define {{i8,i8,i8,i8}} @compute(i8 %fill) {{
      %buf = alloca [{4*element} x i8], align {element}
      %p1 = getelementptr i8, ptr %buf, i64 {element}
      %p2 = getelementptr i8, ptr %buf, i64 {2*element}
      %p3 = getelementptr i8, ptr %buf, i64 {3*element}
      store i8 19, ptr %buf
      store i8 33, ptr %p1
      store i8 51, ptr %p2
      store i8 87, ptr %p3
      call void @{name}(ptr align {element} {destination}, {source_arg}, i16 {2*element}, i32 {element})
      %a = load i8, ptr %buf
      %b = load i8, ptr %p1
      %c = load i8, ptr %p2
      %d = load i8, ptr %p3
      %r0 = insertvalue {{i8,i8,i8,i8}} poison, i8 %a, 0
      %r1 = insertvalue {{i8,i8,i8,i8}} %r0, i8 %b, 1
      %r2 = insertvalue {{i8,i8,i8,i8}} %r1, i8 %c, 2
      %result = insertvalue {{i8,i8,i8,i8}} %r2, i8 %d, 3
      ret {{i8,i8,i8,i8}} %result
    }}'''
    with font(tmp_path,source,optimize=True,pointer_model=pointer_model,
              limits=Limits(max_memory_bytes=4*element)) as machine:
        if op=='memcpy':
            assert machine.invoke(73)==(19,33,19,33)
        elif op=='memmove':
            assert machine.invoke(73)==(19,19,33,87)
        else:
            for fill in (0,73,255):
                assert machine.invoke(fill)==(19,fill,fill,87)


@pytest.mark.parametrize('op',['memcpy','memmove','memset'])
@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('invalid',['size_zero','size_nonpower','size_dynamic','no_align','small_align','abi'])
def test_atomic_bulk_malformed_contracts_reject_before_optimization(op,optimize,invalid):
    source=memory_source(op,4)
    if invalid.startswith('size_'):
        number={'size_zero':'0','size_nonpower':'3','size_dynamic':'%dest'}[invalid]
        source=source.replace('i32 4)',f'i32 {number})')
    if invalid=='no_align':source=source.replace('ptr align 4','ptr')
    if invalid=='small_align':source=source.replace('ptr align 4','ptr align 2')
    if invalid=='abi':source=source.replace('ptr align 4 %d','ptr byval(i8) align 4 %d')
    with pytest.raises(LLVMError):compile_ir(source,function='compute',optimize=optimize)


@pytest.mark.parametrize('op',['memcpy','memmove','memset'])
@pytest.mark.parametrize('control',['length','element','pointer'])
def test_atomic_bulk_poison_controls_suppress_effects(op,control,tmp_path):
    source=memory_source(op,4,count=4,full=False)
    if control=='length':source=source.replace('i64 4,i32 4','i64 range(i64 0, 4) 4,i32 4')
    if control=='element':source=source.replace('i32 4)','i32 range(i32 0, 4) 4)')
    if control=='pointer':source=source.replace('ptr align 4 %d','ptr align 4 poison')
    if control=='element' and llvm.llvm_version_info[0]>=22:
        with pytest.raises(LLVMError,match='immarg value 4 out of range'):
            compile_ir(source,function='compute')
        return
    program=compile_ir(source,function='compute')
    args=[0,16,4,0xa5]
    expected='trap.invalid_memory' if control=='pointer' else 'trap.undefined_behavior'
    assert evaluate(program,args)==(tuple(range(16)),{expected})
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match=expected[5:]):machine.invoke(*args)


@pytest.mark.parametrize('op',['memcpy','memmove','memset'])
def test_atomic_bulk_payload_poison_is_a_support_diagnostic(op,tmp_path):
    source=memory_source(op,4,count=4,full=False)
    if op=='memset':source=source.replace('i8 %fill,i64 4','i8 poison,i64 4')
    else:source=source.replace('call void @llvm.','store i8 poison,ptr %s,align 1\ncall void @llvm.')
    program=compile_ir(source,function='compute')
    args=[0,16,4,0xa5]
    result,flags=evaluate(program,args)
    assert flags=={'trap.unsupported_poison_atomic'}
    assert result==tuple(range(16))
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='unsupported_poison_atomic'):machine.invoke(*args)


def test_atomic_bulk_expansion_budget():
    with pytest.raises(ResourceLimit,match='max_lowered_instructions'):
        compile_ir(memory_source(),function='compute',limits=Limits(max_lowered_instructions=32))


@pytest.mark.parametrize('op',['memcpy','memmove','memset'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_atomic_bulk_inactive_calls_and_fresh_results(op,binary,optimize,tmp_path):
    source=memory_source(op,4)
    source=source.replace('ptr align 4 %d','ptr align 4 @low').replace('ptr align 4 %s','ptr align 4 @high')
    source=source.replace('i8 %fill){','i8 %fill,i1 %run){')
    source=source.replace('call void @llvm.','br i1 %run,label %access,label %done\naccess:\ncall void @llvm.')
    source=source.replace('i32 4)\n%lo=load','i32 4)\nbr label %done\ndone:\n%lo=load')
    with font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for count in [0,3,4]:assert machine.invoke(0,16,count,0xa5,0)==tuple(range(32))
        for count in [0,3]:
            with pytest.raises(WasmTrap,match='undefined_behavior'):machine.invoke(0,16,count,0xa5,1)
        assert machine.invoke(0,16,0,0xa5,0)==tuple(range(32))
        expected=list(range(32));expected[:4]=[0xa5]*4 if op=='memset' else list(range(16,20))
        assert machine.invoke(0,16,4,0xa5,1)==tuple(expected)


@pytest.mark.parametrize('op',['memcpy','memmove','memset'])
def test_atomic_bulk_readonly_and_noundef_pointer(op,tmp_path):
    source=memory_source(op,4,count=4).replace('@low=global','@low=constant')
    source='\n'.join(line for line in source.splitlines() if not line.startswith('store [16 x i8]') or 'ptr @low' not in line)
    program=compile_ir(source,function='compute')
    assert evaluate(program,[0,16,4,0xa5])[1]=={'trap.readonly_memory'}
    source=memory_source(op,4,count=4).replace('ptr align 4 %d','ptr noundef align 4 poison')
    program=compile_ir(source,function='compute')
    assert evaluate(program,[0,16,4,0xa5])[1]=={'trap.undefined_behavior','trap.invalid_memory'}


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_atomic_copy_pointer_bytes_keep_authority(binary,optimize,pointer_model,tmp_path):
    source=(HERE/'examples/atomic-memory.ll').read_text()
    with native_atomic_memory(tmp_path,source,function='atomic_copy_pointer') as native,font(tmp_path,bitcode(source) if binary else source,function='atomic_copy_pointer',pointer_model=pointer_model,optimize=optimize) as machine:
        for value in [0,42,0xffffffff]:assert machine.invoke(value)==native(value)==value


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_atomic_copy_sixteen_byte_elements_native(binary,optimize,tmp_path):
    source=(HERE/'examples/atomic-memory.ll').read_text()
    with native_atomic_memory(tmp_path,source,function='atomic_copy_wide') as native,font(tmp_path,bitcode(source) if binary else source,function='atomic_copy_wide',optimize=optimize) as machine:
        for values in [(42,19),(0,0xffffffffffffffff),(0xffffffffffffffff,1)]:assert machine.invoke(*values)==native(*values)==values


@pytest.mark.parametrize('level',[1,2])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_clang_atomic_bulk_frontend(level,binary,optimize,tmp_path):
    clang=shutil.which('clang')
    if not clang:pytest.skip('Clang unavailable')
    base=[clang,'-std=c11',f'-O{level}','-Xclang','-disable-lifetime-markers',str(HERE/'examples/atomic-memory.c')]
    path=tmp_path/('atomic-memory.bc' if binary else 'atomic-memory.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    runtime=tmp_path/'atomic-runtime.c';runtime.write_text(runtime_source())
    library=tmp_path/'atomic-memory.so'
    subprocess.run(base+['-shared','-fPIC',str(runtime),'-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library));rng=random.Random(548)
    for name,arity in [('atomic_copy_word',2),('atomic_move_word',2),('atomic_set_word',3)]:
        reference=getattr(native,name);reference.argtypes=[ctypes.c_uint64]+[ctypes.c_uint32]*(arity-1);reference.restype=ctypes.c_uint64
        with font(tmp_path,path,function=name,optimize=optimize) as machine:
            for values in [[0]*arity,[0xffffffffffffffff]+[0xffffffff]*(arity-1)]+[[rng.getrandbits(64)]+[rng.getrandbits(32) for _ in range(arity-1)] for _ in range(8)]:
                assert machine.invoke(*values)==reference(*values),(name,values)


ATOMIC_MEMORY_DEMOS=[d for d in DEMOS if d[1] in ('atomic-memory.ll','clang-atomic-memory.ll')]
@pytest.mark.parametrize('name,source,function,args,expected',ATOMIC_MEMORY_DEMOS)
def test_atomic_bulk_bitcode_reproduces_fonts(name,source,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/source.replace('.ll','.bc'),function=function,**demo_options(source)) as machine:
        assert machine.invoke(*args)==expected
        bundled=HERE/'fonts'/(name+'.ttf')
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
        manifest = bundled.with_suffix('.json').read_bytes()
        if llvm.llvm_version_info[0] == 20:
            assert (tmp_path/'test.json').read_bytes()==manifest
        else:
            expected_manifest = json.loads(manifest)
            expected_manifest['llvm_version'] = list(llvm.llvm_version_info)
            assert machine.manifest == expected_manifest
