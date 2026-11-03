# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""LLVM signed/unsigned three-way comparisons with independent native results."""
import itertools
import random

import pytest

from test_llvm import font
from test_bits_hints import bitcode
from test_vectors import native_vector
from test_masked_memory import encode
from llvmfont import compile_ir, LLVMError
from fontcircuit.runtime import WasmTrap


def threeway_source(op,width,result,lanes=0):
    shape=lambda w:f'v{lanes}i{w}' if lanes else f'i{w}'
    typ=lambda w:f'<{lanes} x i{w}>' if lanes else f'i{w}'
    name=f'llvm.{op}.{shape(result)}.{shape(width)}'
    return f'''declare {typ(result)} @{name}({typ(width)},{typ(width)})
define {typ(result)} @compute({typ(width)} %a,{typ(width)} %b){{
 %r=call {typ(result)} @{name}({typ(width)} %a,{typ(width)} %b)
 ret {typ(result)} %r}}'''


def expected(op,width,result,a,b):
    signed=lambda n:n-(1<<width) if n>>(width-1) else n
    if op=='scmp': a,b=signed(a),signed(b)
    return ((a>b)-(a<b))&((1<<result)-1)


@pytest.mark.parametrize('op',['scmp','ucmp'])
@pytest.mark.parametrize('width,result',[(1,2),(3,8),(8,32),(32,8),(64,2),(65,64),(128,128)])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_scalar_threeway_native(op,width,result,binary,optimize,tmp_path):
    source=threeway_source(op,width,result); rng=random.Random(79)
    pairs=list(itertools.product(range(1<<width),repeat=2)) if width<=3 else list(itertools.product([0,1,(1<<(width-1))-1,1<<(width-1),(1<<width)-1],repeat=2))
    pairs += [(rng.getrandbits(width),rng.getrandbits(width)) for _ in range(25)]
    with native_vector(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for a,b in pairs:
            args=encode([a,b],width); out=encode([expected(op,width,result,a,b)],result)
            want=out[0] if len(out)==1 else tuple(out)
            assert machine.invoke(*args)==native(*args)==want


@pytest.mark.parametrize('op',['scmp','ucmp'])
@pytest.mark.parametrize('width,result',[(8,2),(33,8),(128,65)])
@pytest.mark.parametrize('binary',[False,True])
def test_vector_threeway_native(op,width,result,binary,tmp_path):
    source=threeway_source(op,width,result,4); rng=random.Random(83)
    with native_vector(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute') as machine:
        for _ in range(25):
            a,b=([rng.getrandbits(width) for _ in range(4)] for _ in range(2)); b[0]=a[0]
            args=encode(a+b,width); want=tuple(encode([expected(op,width,result,x,y) for x,y in zip(a,b)],result))
            assert machine.invoke(*args)==native(*args)==want


@pytest.mark.parametrize('op',['scmp','ucmp'])
@pytest.mark.parametrize('vector',[False,True])
def test_threeway_poison_is_preserved_and_freeze_refines(op,vector,tmp_path):
    source=threeway_source(op,8,32,4 if vector else 0)
    typ='<4 x i32>' if vector else 'i32'
    # Keep the declaration/entry signature intact; replace only the call.
    source='\n'.join(line.replace('<4 x i8> %a','<4 x i8> poison').replace('i8 %a','i8 poison') if 'call ' in line else line for line in source.splitlines())
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(*([0]*8 if vector else [0,0]))
    source=source.replace(f'ret {typ} %r',f'%f=freeze {typ} %r\nret {typ} %f')
    with font(tmp_path,source,function='compute') as machine: assert machine.invoke(*([0]*8 if vector else [0,0]))==((0,0,0,0) if vector else 0)
    if vector:
        source=source.replace('<4 x i8> poison','<4 x i8> <i8 0,i8 poison,i8 255,i8 2>')
        with font(tmp_path,source,function='compute') as machine:
            assert machine.invoke(*([0]*8))==(0,0,0xffffffff if op=='scmp' else 1,1)


def test_threeway_invalid_result_width_is_rejected():
    with pytest.raises(LLVMError): compile_ir(threeway_source('scmp',8,1),function='compute')
