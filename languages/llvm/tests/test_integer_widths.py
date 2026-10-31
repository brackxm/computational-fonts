# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Nonstandard integer widths and wide register adapters against native code."""
from contextlib import contextmanager
import ctypes
import itertools
import os
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font, evaluate, reference as binary_reference
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit

MASK64 = (1<<64)-1


def encode(value,width):
    return [value] if width<=64 else [value&MASK64,value>>64]


def decode(value,width):
    return value if width<=64 else value[0]|(value[1]<<64)


@contextmanager
def native_integer(tmp_path,source,width,arity,result_width=None):
    """Use i64 C-callable wrappers; Clang links wide compiler-rt operations."""
    compiler=shutil.which('clang')
    if not compiler: pytest.skip('Clang required for arbitrary-width native reference')
    result_width = result_width or width
    argument_count = arity*(1 if width<=64 else 2)
    parameters=','.join(f'i64 %v{i}' for i in range(argument_count))
    setup,values = [],[]
    for i in range(arity):
        if width<64:
            setup.append(f'%a{i}=trunc i64 %v{i} to i{width}'); values.append(f'%a{i}')
        elif width==64: values.append(f'%v{i}')
        else:
            setup += [f'%l{i}=zext i64 %v{i*2} to i{width}',
                      f'%h{i}=zext i64 %v{i*2+1} to i{width}',
                      f'%s{i}=shl i{width} %h{i},64',
                      f'%a{i}=or i{width} %l{i},%s{i}']
            values.append(f'%a{i}')
    arguments=','.join(f'i{width} {v}' for v in values)
    body='\n'.join(setup)+f'\n%r=call i{result_width} @compute({arguments})\n'
    for part in range((result_width+63)//64):
        finish=body
        value='%r'
        if part:
            finish += f'%shift=lshr i{result_width} %r,64\n'; value='%shift'
        if result_width!=64:
            finish += f'%out={"zext" if result_width<64 else "trunc"} i{result_width} {value} to i64\n'
            value='%out'
        source += f'\ndefine i64 @reference{part}({parameters}){{{finish}ret i64 {value}}}\n'
    path=tmp_path/'reference.ll'; path.write_text(source)
    library_path=tmp_path/'reference.dylib'
    subprocess.run([compiler,'-O0','-shared','-fPIC',str(path),'-o',str(library_path)],check=True,capture_output=True)
    library=ctypes.CDLL(str(library_path))
    functions=[]
    for part in range((result_width+63)//64):
        function=getattr(library,f'reference{part}')
        function.argtypes=[ctypes.c_uint64]*argument_count; function.restype=ctypes.c_uint64
        functions.append(function)
    def invoke(*args): return sum(function(*args)<<(part*64) for part,function in enumerate(functions))
    yield invoke


@pytest.mark.parametrize('width',[3,7,33,65,128])
@pytest.mark.parametrize('operation',['add','sub','mul','xor','shl','lshr','ashr','udiv','sdiv','urem','srem'])
def test_integer_operations_native_and_harfbuzz(width,operation,tmp_path):
    source=f'''define i{width} @compute(i{width} %a,i{width} %b){{
 %r={operation} i{width} %a,%b
 ret i{width} %r}}'''
    rng=random.Random(width)
    mask=(1<<width)-1
    cases=[(mask,1),(0,1),(1<<(width-1),3&mask)]
    cases += [tuple(rng.getrandbits(width) for _ in range(2)) for _ in range(2 if width>64 else 8)]
    with native_integer(tmp_path,source,width,2) as native, font(tmp_path,source,function='compute') as machine:
        for a,b in cases:
            if operation in ('shl','lshr','ashr'): b%=width
            if operation in ('udiv','sdiv','urem','srem') and (b==0 or (operation[0]=='s' and a==1<<(width-1) and b==mask)): continue
            arguments=encode(a,width)+encode(b,width)
            expected=binary_reference(operation,a,b,width)
            assert decode(machine.invoke(*arguments),width)==native(*arguments)==expected


@pytest.mark.parametrize('operation',['add','sub','mul','udiv','sdiv','urem','srem','shl','lshr','ashr'])
def test_exhaustive_i3_operations(operation):
    source=f'define i3 @f(i3 %a,i3 %b){{%r={operation} i3 %a,%b\nret i3 %r}}'
    program=compile_ir(source)
    for a,b in itertools.product(range(8),repeat=2):
        result,flags=evaluate(program,[a,b])
        if operation in ('shl','lshr','ashr') and b>=3: assert flags=={'trap.poison_result'}
        elif operation in ('udiv','sdiv','urem','srem') and (b==0 or (operation[0]=='s' and a==4 and b==7)):
            assert flags=={'trap.undefined_behavior'}
        else: assert (result,flags)==((binary_reference(operation,a,b,3),),set())


@pytest.mark.parametrize('width',[3,17,33,65,127,128])
@pytest.mark.parametrize('operation',['fshl','fshr'])
def test_non_power_of_two_funnels_native(width,operation,tmp_path):
    source=f'''declare i{width} @llvm.{operation}.i{width}(i{width},i{width},i{width})
define i{width} @compute(i{width} %a,i{width} %b,i{width} %count){{
 %r=call i{width} @llvm.{operation}.i{width}(i{width} %a,i{width} %b,i{width} %count)
 ret i{width} %r}}'''
    rng=random.Random(width); mask=(1<<width)-1
    cases=[(mask,0,0),(0,mask,width-1),(mask,1,width),(1,mask,mask)]
    cases += [tuple(rng.getrandbits(width) for _ in range(3)) for _ in range(8)]
    with native_integer(tmp_path,source,width,3) as native, font(tmp_path,source,function='compute') as machine:
        for a,b,count in cases:
            distance=count%width
            both=(a<<width)|b
            expected=(((both<<distance)>>width) if operation=='fshl' else (both>>distance))&mask
            arguments=encode(a,width)+encode(b,width)+encode(count,width)
            assert decode(machine.invoke(*arguments),width)==native(*arguments)==expected


@pytest.mark.parametrize('width',[2,7,17,33,65,128])
@pytest.mark.parametrize('operation',['ctpop','ctlz','cttz','bitreverse'])
def test_count_and_reverse_intrinsics_native(width,operation,tmp_path):
    extra=',i1' if operation in ('ctlz','cttz') else ''
    flag=',i1 false' if extra else ''
    source=f'''declare i{width} @llvm.{operation}.i{width}(i{width}{extra})
define i{width} @compute(i{width} %a){{
 %r=call i{width} @llvm.{operation}.i{width}(i{width} %a{flag})
 ret i{width} %r}}'''
    rng=random.Random(width)
    with native_integer(tmp_path,source,width,1) as native, font(tmp_path,source,function='compute') as machine:
        for value in [0,1,1<<(width-1),(1<<width)-1]+[rng.getrandbits(width) for _ in range(8)]:
            arguments=encode(value,width)
            assert decode(machine.invoke(*arguments),width)==native(*arguments)


@pytest.mark.parametrize('width',[48,80,96,112,128])
def test_byte_swaps_extended_widths_native(width,tmp_path):
    source=f'''declare i{width} @llvm.bswap.i{width}(i{width})
define i{width} @compute(i{width} %a){{%r=call i{width} @llvm.bswap.i{width}(i{width} %a)
ret i{width} %r}}'''
    rng=random.Random(width)
    with native_integer(tmp_path,source,width,1) as native, font(tmp_path,source,function='compute') as machine:
        for value in [0,1,(1<<width)-1]+[rng.getrandbits(width) for _ in range(8)]:
            arguments=encode(value,width)
            assert decode(machine.invoke(*arguments),width)==native(*arguments)==int.from_bytes(value.to_bytes(width//8,'little'),'big')


@pytest.mark.parametrize('width',[3,33,65,128])
@pytest.mark.parametrize('operation',['uadd','sadd','usub','ssub'])
def test_wide_overflow_and_saturation(width,operation,tmp_path):
    source=f'''declare {{i{width},i1}} @llvm.{operation}.with.overflow.i{width}(i{width},i{width})
define {{i{width},i1}} @f(i{width} %a,i{width} %b){{
 %r=call {{i{width},i1}} @llvm.{operation}.with.overflow.i{width}(i{width} %a,i{width} %b)
 ret {{i{width},i1}} %r}}'''
    mask=(1<<width)-1
    with font(tmp_path,source) as machine:
        for a,b in [(mask,1),(1<<(width-1),1),(0,1),(1<<(width-1),mask)]:
            result=machine.invoke(*(encode(a,width)+encode(b,width)))
            number=result[0] if width<=64 else result[0]|(result[1]<<64)
            x=a-(1<<width) if operation[0]=='s' and a>>(width-1) else a
            y=b-(1<<width) if operation[0]=='s' and b>>(width-1) else b
            value=x+y if operation.endswith('add') else x-y
            overflow=not (-(1<<(width-1))<=value<1<<(width-1) if operation[0]=='s' else 0<=value<=mask)
            assert number==value&mask and result[-1]==int(overflow)
    saturation=f'''declare i{width} @llvm.{operation}.sat.i{width}(i{width},i{width})
define i{width} @compute(i{width} %a,i{width} %b){{
 %r=call i{width} @llvm.{operation}.sat.i{width}(i{width} %a,i{width} %b)
 ret i{width} %r}}'''
    with native_integer(tmp_path,saturation,width,2) as native, font(tmp_path,saturation,function='compute') as machine:
        for a,b in [(mask,1),(0,1),(1<<(width-1),1)]:
            arguments=encode(a,width)+encode(b,width)
            assert decode(machine.invoke(*arguments),width)==native(*arguments)


@pytest.mark.parametrize('width',[3,33,65,128])
def test_memory_range_and_wide_aggregate_adapter(width,tmp_path):
    source=f'''define {{i8,i{width}}} @f(i{width} %value){{
 %p=alloca i{width}
 store i{width} %value,ptr %p
 %v=load i{width},ptr %p
 %a=insertvalue {{i8,i{width}}} zeroinitializer,i8 7,0
 %r=insertvalue {{i8,i{width}}} %a,i{width} %v,1
 ret {{i8,i{width}}} %r}}'''
    with font(tmp_path,source) as machine:
        value=(1<<width)-1
        expected=(7,value) if width<=64 else (7,value&MASK64,value>>64)
        assert machine.invoke(*encode(value,width))==expected
        if width>64:
            assert machine.manifest['entry_abi']['wide_results'][0]['path']==[1]
    source=f'''define range(i{width} 0, 3) i{width} @f(i{width} %value){{ret i{width} %value}}'''
    with font(tmp_path,source) as machine:
        assert decode(machine.invoke(*encode(2,width)),width)==2
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(*encode(3,width))


def test_wide_byval_sret_fields_are_split_into_registers(tmp_path):
    source='''%S=type {i128,i8}
define void @f(ptr sret(%S) align 16 %out,ptr byval(%S) align 16 %in){
 %v=load %S,ptr %in
 store %S %v,ptr %out
 ret void}'''
    with font(tmp_path,source) as machine:
        assert machine.manifest['parameter_types']==['i64','i64','i8']
        assert machine.invoke(0xffffffffffffffff,123,7)==(0xffffffffffffffff,123,7)
        assert machine.manifest['entry_abi']['wide_parameters'][0]['arguments']==[0,1]


def test_large_overflow_multiply_has_explicit_resource_limit():
    source='''declare {i128,i1} @llvm.umul.with.overflow.i128(i128,i128)
define {i128,i1} @f(i128 %a,i128 %b){%r=call {i128,i1} @llvm.umul.with.overflow.i128(i128 %a,i128 %b)
ret {i128,i1} %r}'''
    with pytest.raises(ResourceLimit): compile_ir(source,limits=Limits(max_gates=32000))
    with pytest.raises(LLVMError,match='integer type'): compile_ir('define i129 @f(i129 %x){ret i129 %x}')


@pytest.mark.parametrize('width',[33,128])
@pytest.mark.parametrize('predicate',['eq','ne','ugt','uge','ult','ule','sgt','sge','slt','sle'])
def test_wide_comparisons_native(width,predicate,tmp_path):
    source=f'''define i1 @compute(i{width} %a,i{width} %b){{
 %r=icmp {predicate} i{width} %a,%b
 ret i1 %r}}'''
    mask=(1<<width)-1
    rng=random.Random(width)
    cases=[(0,0),(mask,0),(1<<(width-1),mask),(1<<(width-1),0)]
    cases += [tuple(rng.getrandbits(width) for _ in range(2)) for _ in range(12)]
    with native_integer(tmp_path,source,width,2,result_width=1) as native, font(tmp_path,source,function='compute') as machine:
        for a,b in cases:
            arguments=encode(a,width)+encode(b,width)
            assert machine.invoke(*arguments)==native(*arguments)


@pytest.mark.parametrize('operation,original,target',[
    ('trunc',128,33),('trunc',65,3),('zext',33,128),
    ('zext',65,128),('sext',33,128),('sext',65,128)])
def test_wide_conversions_native(operation,original,target,tmp_path):
    source=f'''define i{target} @compute(i{original} %a){{
 %r={operation} i{original} %a to i{target}
 ret i{target} %r}}'''
    rng=random.Random(original)
    with native_integer(tmp_path,source,original,1,result_width=target) as native, font(tmp_path,source,function='compute') as machine:
        for value in [0,1,(1<<original)-1,1<<(original-1)]+[rng.getrandbits(original) for _ in range(12)]:
            arguments=encode(value,original)
            assert decode(machine.invoke(*arguments),target)==native(*arguments)


@pytest.mark.parametrize('width',[3,33,65,128])
def test_odd_and_wide_shift_poison_flags(width):
    for instruction,good,bad in [
        ('shl nuw',(1,1),(1<<(width-1),1)),
        ('shl nsw',(1,0),(1<<(width-2),1)),
        ('lshr exact',(2,1),(3,1)),
        ('ashr exact',((1<<width)-2,1),((1<<width)-1,1))]:
        source=f'define i{width} @f(i{width} %a,i{width} %b){{%r={instruction} i{width} %a,%b\nret i{width} %r}}'
        program=compile_ir(source)
        assert evaluate(program,encode(good[0],width)+encode(good[1],width))[1]==set()
        assert evaluate(program,encode(bad[0],width)+encode(bad[1],width))[1]=={'trap.poison_result'}
        assert evaluate(program,encode(0,width)+encode(width,width))[1]=={'trap.poison_result'}


class Parts(ctypes.Structure):
    _fields_=[('lo',ctypes.c_uint64),('hi',ctypes.c_uint64)]


@pytest.mark.parametrize('width',[65,128])
@pytest.mark.parametrize('qualifier',['','inbounds','inbounds nuw'])
@pytest.mark.parametrize('stride',[0,4])
@pytest.mark.parametrize('binary',[False,True])
def test_wide_gep_truncation_before_scaling_native(width,qualifier,stride,binary,tmp_path):
    source=f'''define i1 @compute(i{width} %index){{
 %p=alloca [12 x i8]
 %base=getelementptr i8,ptr %p,i64 4
 %q=getelementptr {qualifier} [{stride} x i8],ptr %base,i{width} %index
 %r=icmp eq ptr %q,%base
 ret i1 %r}}'''
    mask=(1<<width)-1
    with llvm.parse_assembly(source) as module:
        compiled=module.as_bitcode() if binary else source
    with native_integer(tmp_path,source,width,1,result_width=1) as native, font(tmp_path,compiled,function='compute') as machine:
        for index in [-1,0,1,2,1<<63,1<<64,1<<(width-2),1<<(width-1),-(1<<64)]:
            arguments=encode(index&mask,width)
            # Only defined inputs use native execution as their oracle.
            # Oversized indices can wrap their scaled product to zero, but
            # inbounds still requires the unscaled signed truncation to fit.
            invalid=bool(qualifier) and not -(1<<63)<=index<(1<<63)
            invalid |= qualifier=='inbounds nuw' and index<0
            if invalid:
                with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(*arguments)
            else: assert machine.invoke(*arguments)==native(*arguments)


@pytest.mark.parametrize('language',['clang','rust'])
@pytest.mark.parametrize('binary',[False,True])
def test_frontend_wide_programs_against_native(language,binary,tmp_path):
    rust=language=='rust'
    compiler=(os.environ.get('RUSTC') or shutil.which('rustc')) if rust else shutil.which('clang')
    if not compiler: pytest.skip(language+' unavailable')
    src=HERE/'examples'/('wide.rs' if rust else 'wide.c')
    base=([compiler,'--edition=2021','-C','opt-level=1','-C','panic=abort',str(src)] if rust else
          [compiler,'-O1','-fno-vectorize','-fno-slp-vectorize',str(src)])
    library_path=tmp_path/'wide.dylib'
    command=base+(['--crate-type=cdylib','--cfg','native_reference'] if rust else ['-shared','-fPIC'])
    subprocess.run(command+['-o',str(library_path)],check=True,capture_output=True)
    path=tmp_path/('wide.bc' if binary else 'wide.ll')
    command=base+(['--crate-type=lib','--emit='+('llvm-bc' if binary else 'llvm-ir')] if rust else
                  ['-emit-llvm','-c' if binary else '-S'])
    subprocess.run(command+['-o',str(path)],check=True,capture_output=True)
    with (llvm.parse_bitcode(path.read_bytes()) if binary else llvm.parse_assembly(path.read_text())) as module:
        text=str(module)
    assert 'i128' in text and 'llvm.fshl.i128' in text
    if not rust: assert 'i33' in text
    library=ctypes.CDLL(str(library_path))
    rng=random.Random(100)
    mask=(1<<128)-1
    cases=[(MASK64,1),(mask,1),(1<<127,(1<<127)-1),(0,0)]
    cases += [tuple(rng.getrandbits(128) for _ in range(2)) for _ in range(12)]
    for operation in ['add','rotate','saturate']:
        symbol=('rust_' if rust else '')+'wide_'+operation
        reference=getattr(library,'reference_'+operation)
        reference.restype=Parts
        reference.argtypes=([ctypes.c_uint64]*2+[ctypes.c_uint32] if operation=='rotate' else [ctypes.c_uint64]*4)
        with font(tmp_path,path,function=symbol) as machine:
            assert 'wide_parameters' in machine.manifest['entry_abi']
            for a,b in cases:
                arguments=encode(a,128)+([b&0xffffffff] if operation=='rotate' else encode(b,128))
                expected=reference(*arguments)
                assert machine.invoke(*arguments)==(expected.lo,expected.hi)
    if not rust:
        for name,arity in [('bit33_mix',3),('optimized_sum',1)]:
            reference=getattr(library,name)
            reference.restype=ctypes.c_uint64 if arity==3 else ctypes.c_uint32
            reference.argtypes=[ctypes.c_uint64,ctypes.c_uint64,ctypes.c_uint32] if arity==3 else [ctypes.c_uint32]
            cases=[(0,0,0),(MASK64,1,32),(1<<32,MASK64,0xffffffff)] if arity==3 else [(0,),(1,),(5,),(0xffffffff,)]
            with font(tmp_path,path,function=name) as machine:
                for arguments in cases: assert machine.invoke(*arguments)==reference(*arguments)
