# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Integer matrix intrinsics, actual LLVM lowering and Clang matrix types."""
from contextlib import contextmanager
import ctypes
import itertools
import json
import random
import shutil
import subprocess

import pytest

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_vectors import native_vector
from test_masked_memory import encode
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit
from build_examples import DEMOS, demo_options


def transpose_source(width=8,rows=2,columns=3,count=None):
    count=rows*columns if count is None else count
    typ=f'<{count} x i{width}>';name=f'llvm.matrix.transpose.v{count}i{width}'
    return f'''declare {typ} @{name}({typ},i32 immarg,i32 immarg)
define {typ} @compute({typ} %a){{%r=call {typ} @{name}({typ} %a,i32 {rows},i32 {columns})
ret {typ} %r}}'''


def multiply_source(width=8,rows=2,inner=3,columns=2,counts=None):
    out,na,nb=counts or (rows*columns,rows*inner,inner*columns)
    r,a,b=[f'<{n} x i{width}>' for n in (out,na,nb)]
    name=f'llvm.matrix.multiply.v{out}i{width}.v{na}i{width}.v{nb}i{width}'
    return f'''declare {r} @{name}({a},{b},i32 immarg,i32 immarg,i32 immarg)
define {r} @compute({a} %a,{b} %b){{%r=call {r} @{name}({a} %a,{b} %b,i32 {rows},i32 {inner},i32 {columns})
ret {r} %r}}'''


@contextmanager
def native_matrix(tmp_path,source,function='compute'):
    clang=shutil.which('clang')
    if not clang:pytest.skip('Clang required for native matrix lowering')
    # llvmlite does not expose LowerMatrixIntrinsics. Clang's matrix-enabled
    # pipeline lowers the actual intrinsic before the LLVM native ABI shim.
    lowered=subprocess.run([clang,'-fenable-matrix','-O1','-x','ir','-S','-emit-llvm','-','-o','-'],
                           input=source,text=True,capture_output=True,check=True,timeout=30).stdout
    assert 'call ' not in '\n'.join(line for line in lowered.splitlines() if '@llvm.matrix.' in line)
    with native_vector(tmp_path,lowered,function=function) as reference:yield reference


def result(values,width):
    values=tuple(encode(values,width))
    return values[0] if len(values)==1 else values


def product(a,b,rows,inner,columns,width):
    # A row-based oracle assembled from the column-major argument buffers.
    a_rows=list(zip(*(a[i:i+rows] for i in range(0,len(a),rows))))
    b_columns=[b[i:i+inner] for i in range(0,len(b),inner)]
    return [sum(x*y for x,y in zip(row,column))&((1<<width)-1) for column in b_columns for row in a_rows]


@pytest.mark.parametrize('width',[1,3,8,33,65,128])
@pytest.mark.parametrize('rows,columns',[(1,1),(1,4),(2,3),(3,2),(4,4)])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_matrix_transpose_native(width,rows,columns,binary,optimize,tmp_path):
    source=transpose_source(width,rows,columns)
    rng=random.Random(418);mask=(1<<width)-1
    with native_matrix(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for values in [[i&mask for i in range(rows*columns)],[mask]*(rows*columns)]+[[rng.getrandbits(width) for _ in range(rows*columns)] for _ in range(3)]:
            original_columns=[values[i:i+rows] for i in range(0,len(values),rows)]
            expected=result([x for row in zip(*original_columns) for x in row],width)
            assert machine.invoke(*encode(values,width))==native(*encode(values,width))==expected
        assert machine.manifest.get('matrix_intrinsics') or optimize


@pytest.mark.parametrize('width',[1,3,8,16])
@pytest.mark.parametrize('rows,inner,columns',[(1,1,1),(1,3,1),(2,2,2),(2,3,2),(3,1,2)])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_matrix_multiply_native_wrapping(width,rows,inner,columns,binary,optimize,tmp_path):
    source=multiply_source(width,rows,inner,columns)
    rng=random.Random(719);mask=(1<<width)-1
    with native_matrix(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for a,b in [([mask]*(rows*inner),[mask]*(inner*columns)),([0]*(rows*inner),[mask]*(inner*columns))]+[
                ([rng.getrandbits(width) for _ in range(rows*inner)],[rng.getrandbits(width) for _ in range(inner*columns)]) for _ in range(4)]:
            expected=result(product(a,b,rows,inner,columns,width),width)
            args=encode(a+b,width)
            assert machine.invoke(*args)==native(*args)==expected


@pytest.mark.parametrize('width',[33,65,128])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_wide_matrix_scalar_product_native_circuit(width,binary,optimize,tmp_path):
    source=multiply_source(width,1,1,1)
    program=compile_ir(bitcode(source) if binary else source,function='compute',optimize=optimize)
    mask=(1<<width)-1
    with native_matrix(tmp_path,source) as native:
        for a,b in [(0,mask),(mask,mask),(1<<(width-1),3),(23,19)]:
            args=encode([a,b],width)
            expected=result([a*b&mask],width)
            observed,flags=evaluate(program,args)
            assert not flags
            assert (observed[0] if len(observed)==1 else observed)==native(*args)==expected


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_multiply_poison_only_affects_its_output_rows_and_columns(binary,optimize,tmp_path):
    source=(HERE/'examples/matrices.ll').read_text()
    with native_matrix(tmp_path,source,function='matrix_poison_row') as native,font(tmp_path,bitcode(source) if binary else source,function='matrix_poison_row',optimize=optimize) as machine:
        for lane,expected in [(1,2),(3,4)]:assert machine.invoke(lane)==native(lane)==expected
        for lane in [0,2]:
            with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(lane)
        assert machine.invoke(1)==2


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_transpose_preserves_virtual_pointer_bytes_native(binary,optimize,tmp_path):
    source=(HERE/'examples/matrix-byte-copy.ll').read_text()
    with native_matrix(tmp_path,source,function='matrix_pointer_bytes') as native,font(tmp_path,bitcode(source) if binary else source,function='matrix_pointer_bytes',pointer_model='virtual',optimize=optimize) as machine:
        for value in [0,42,0xffffffff]:assert machine.invoke(value)==native(value)==value


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_matrix_byte_views_still_require_virtual_pointers(binary,optimize,tmp_path):
    source=(HERE/'examples/matrix-byte-copy.ll').read_text()
    data=bitcode(source) if binary else source
    if not optimize:
        _,flags=evaluate(compile_ir(data,function='matrix_pointer_bytes'),[42])
        assert 'trap.pointer_as_integer' in flags
    else:
        # SROA exposes the pointer/integer conversion explicitly.
        with pytest.raises(LLVMError,match='virtual'):
            compile_ir(data,function='matrix_pointer_bytes',optimize=True)
        return
    with font(tmp_path,data,function='matrix_pointer_bytes',optimize=optimize) as machine:
        with pytest.raises(WasmTrap,match='pointer_as_integer|invalid_memory'):machine.invoke(42)


@pytest.mark.parametrize('op',['transpose','multiply'])
@pytest.mark.parametrize('optimize',[False,True])
def test_unrelated_matrix_lanes_cannot_authorize_raw_pointer_bits(op,optimize,tmp_path):
    declarations=('declare <4 x i64> @llvm.matrix.transpose.v4i64(<4 x i64>,i32 immarg,i32 immarg)' if op=='transpose' else
                  'declare <2 x i64> @llvm.matrix.multiply.v2i64.v2i64.v1i64(<2 x i64>,<1 x i64>,i32 immarg,i32 immarg,i32 immarg)')
    transform=('''%v0=insertelement <4 x i64> zeroinitializer,i64 %address,i32 0
%v=insertelement <4 x i64> %v0,i64 %raw,i32 1
%m=call <4 x i64> @llvm.matrix.transpose.v4i64(<4 x i64> %v,i32 2,i32 2)
%good=extractelement <4 x i64> %m,i32 0
%bad=extractelement <4 x i64> %m,i32 2''' if op=='transpose' else '''%v0=insertelement <2 x i64> zeroinitializer,i64 %raw,i32 0
%v=insertelement <2 x i64> %v0,i64 %address,i32 1
%m=call <2 x i64> @llvm.matrix.multiply.v2i64.v2i64.v1i64(<2 x i64> %v,<1 x i64> <i64 1>,i32 2,i32 1,i32 1)
%good=extractelement <2 x i64> %m,i32 1
%bad=extractelement <2 x i64> %m,i32 0''')
    source=declarations+'''\ndefine i32 @compute(i32 %x,i64 %raw,i1 %use_raw){
%a=alloca i32,align 4
store i32 %x,ptr %a,align 4
%address=ptrtoint ptr %a to i64
'''+transform+'''
%bits=select i1 %use_raw,i64 %bad,i64 %good
%p=inttoptr i64 %bits to ptr
%r=load i32,ptr %p,align 4
ret i32 %r}'''
    with font(tmp_path,source,function='compute',pointer_model='virtual',optimize=optimize) as machine:
        for raw in [0,1<<32,2<<32]:
            assert machine.invoke(42,raw,0)==42
            with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(42,raw,1)
            assert machine.invoke(42,raw,0)==42


@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('op,shape,counts',[
 ('transpose',(0,4),(4,)),('transpose',(-1,4),(4,)),('transpose',(2,3),(4,)),('transpose',(0x7fffffff,1),(1,)),
 ('multiply',(2,2,2),(3,4,4)),('multiply',(2,2,2),(4,3,4)),('multiply',(2,2,2),(4,4,3)),('multiply',(1,0,1),(1,1,1)),
])
def test_invalid_matrix_dimensions_are_rejected_before_optimization(op,shape,counts,optimize):
    source=transpose_source(rows=shape[0],columns=shape[1],count=counts[0]) if op=='transpose' else multiply_source(rows=shape[0],inner=shape[1],columns=shape[2],counts=counts)
    with pytest.raises(LLVMError):compile_ir(source,function='compute',optimize=optimize)


@pytest.mark.parametrize('op',['transpose','multiply'])
@pytest.mark.parametrize('optimize',[False,True])
def test_matrix_lane_cap_applies_before_optimization(op,optimize):
    source=transpose_source(rows=1,columns=17) if op=='transpose' else multiply_source(rows=1,inner=17,columns=1)
    with pytest.raises(ResourceLimit,match='16 lanes'):compile_ir(source,function='compute',optimize=optimize)


def test_matrix_expansion_and_gate_budgets():
    source=multiply_source(1,1,16,1).replace('<16 x i1> %a,<16 x i1> %b,i32', '<16 x i1> zeroinitializer,<16 x i1> zeroinitializer,i32')
    with pytest.raises(ResourceLimit,match='max_lowered_instructions'):
        compile_ir(source,function='compute',limits=Limits(max_lowered_instructions=8))
    with pytest.raises(ResourceLimit,match='max_gates'):
        compile_ir(multiply_source(32,2,2,2),function='compute',limits=Limits(max_gates=1024))


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_clang_matrix_frontend_and_native(level,binary,optimize,tmp_path):
    clang=shutil.which('clang')
    if not clang:pytest.skip('Clang unavailable')
    base=[clang,'-std=gnu11','-fenable-matrix',f'-O{level}','-Xclang','-disable-lifetime-markers',str(HERE/'examples/matrices.c')]
    path=tmp_path/('matrix.bc' if binary else 'matrix.ll')
    subprocess.run(base+['-Xclang','-disable-llvm-passes','-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'matrix.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library));rng=random.Random(581)
    for entry,arity in [('matrix_product',8),('matrix_transpose',6),('matrix_chain',6)]:
        reference=getattr(native,entry);reference.argtypes=[ctypes.c_uint32]*arity;reference.restype=ctypes.c_uint32
        with font(tmp_path,path,function=entry,optimize=optimize,limits=Limits(max_memory_bytes=128)) as machine:
            assert machine.manifest.get('matrix_intrinsics') or optimize
            for values in [[0]*arity,[255]*arity,[0xffffffff]*arity,list(range(1,arity+1))]+[[rng.getrandbits(32) for _ in range(arity)] for _ in range(5)]:
                assert machine.invoke(*values)==reference(*values),(entry,values)


MATRIX_DEMOS=[d for d in DEMOS if d[1] in ('matrices.ll','matrix-byte-copy.ll','clang-matrices.ll')]
@pytest.mark.parametrize('name,source,function,args,expected',MATRIX_DEMOS)
def test_matrix_bitcode_reproduces_bundled_fonts(name,source,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/source.replace('.ll','.bc'),function=function,**demo_options(source)) as machine:
        assert machine.invoke(*args)==expected
        bundled=HERE/'fonts'/(name+'.ttf')
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
        assert (tmp_path/'test.json').read_bytes()==bundled.with_suffix('.json').read_bytes()
