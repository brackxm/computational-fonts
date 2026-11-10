# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Matrix shape immediates retain poison introduced by call-site contracts."""
import pytest

from test_llvm import font, evaluate
from test_bits_hints import bitcode
from test_matrices import native_matrix
from llvmfont import compile_ir
from fontcircuit.runtime import WasmTrap


SHAPES=[('transpose',i) for i in range(2)]+[('multiply',i) for i in range(3)]


def contract_source(op, dimension=0, *, valid=False, mode='consume', noundef=False):
    count=2 if op=='transpose' else 3
    dims=['i32 2']*count
    for i in (range(count) if valid else [dimension]):
        dims[i]='i32 range(i32 '+('1, 3' if valid else '0, 2')+') 2'
    name=('llvm.matrix.transpose.v4i8' if op=='transpose' else 'llvm.matrix.multiply.v4i8.v4i8.v4i8')
    signature='<4 x i8>,'+('<4 x i8>,' if op=='multiply' else '')+','.join(['i32 immarg']*count)
    arguments='<4 x i8> <i8 1,i8 2,i8 3,i8 4>,'
    if op=='multiply':arguments+='<4 x i8> <i8 1,i8 0,i8 0,i8 1>,'
    arguments+=','.join(dims)
    before=''
    if mode=='freeze':
        before='%frozen=freeze <4 x i8> %m\n%zeros=xor <4 x i8> %frozen,%frozen\n'
    observe=(' %value=add i8 9,0' if mode=='discard' else
             '%index=and i32 %lane,3\n%value=extractelement <4 x i8> '+('%zeros' if mode=='freeze' else '%m')+',i32 %index')
    return f'''declare <4 x i8> @{name}({signature})
define i8 @compute(i1 %run,i32 %lane){{
entry:br i1 %run,label %matrix,label %done
matrix:
%m=call {'noundef ' if noundef else ''}<4 x i8> @{name}({arguments})
{before}{observe}
br label %done
done:
%result=phi i8 [7,%entry],[%value,%matrix]
ret i8 %result}}'''


@pytest.mark.parametrize('op,dimension',SHAPES)
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_poisoned_matrix_dimensions_taint_every_output(op,dimension,binary,pointer_model,tmp_path):
    source=contract_source(op,dimension)
    data=bitcode(source) if binary else source
    program=compile_ir(data,function='compute',pointer_model=pointer_model)
    assert evaluate(program,[0,0])==((7,),set())
    for lane in range(4):assert evaluate(program,[1,lane])[1]=={'trap.poison_result'}
    with font(tmp_path,data,function='compute',pointer_model=pointer_model) as machine:
        assert machine.invoke(0,0)==7
        for lane in range(4):
            with pytest.raises(WasmTrap,match='^poison_result$'):machine.invoke(1,lane)
        assert machine.invoke(0,3)==7


@pytest.mark.parametrize('op,dimension',SHAPES)
@pytest.mark.parametrize('binary',[False,True])
def test_poisoned_dimensions_violate_noundef_even_if_result_is_discarded(op,dimension,binary,tmp_path):
    source=contract_source(op,dimension,mode='discard',noundef=True)
    with font(tmp_path,bitcode(source) if binary else source,function='compute') as machine:
        assert machine.invoke(0,0)==7
        with pytest.raises(WasmTrap,match='^undefined_behavior$'):machine.invoke(1,0)
        assert machine.invoke(0,0)==7


@pytest.mark.parametrize('op,dimension',SHAPES)
@pytest.mark.parametrize('mode',['discard','freeze'])
@pytest.mark.parametrize('binary',[False,True])
def test_shape_poison_can_be_discarded_or_frozen(op,dimension,mode,binary,tmp_path):
    source=contract_source(op,dimension,mode=mode)
    with font(tmp_path,bitcode(source) if binary else source,function='compute') as machine:
        for lane in range(4):
            assert machine.invoke(0,lane)==7
            assert machine.invoke(1,lane)==(9 if mode=='discard' else 0)


@pytest.mark.parametrize('op',['transpose','multiply'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_valid_dimension_contracts_match_native_and_keep_noundef_results(op,binary,optimize,tmp_path):
    source=contract_source(op,valid=True,noundef=True)
    expected=[1,3,2,4] if op=='transpose' else [1,2,3,4]
    with native_matrix(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for lane,value in enumerate(expected):
            assert machine.invoke(0,lane)==native(0,lane)==7
            assert machine.invoke(1,lane)==native(1,lane)==value
