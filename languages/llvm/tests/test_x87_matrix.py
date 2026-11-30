# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Extended-precision matrix arithmetic and x87 column memory layout."""

import pytest

from test_llvm import HERE, compile_ir, evaluate, font
from test_x87_arithmetic import HALF_ULP_AT_ONE, THREE, TWO
from test_x87_numeric import INF, INTEGER_BIT, ONE, QNAN, SIGN, words


EXAMPLE = HERE/'examples'/'x87-matrix.bc'
DOT_CASES = ((THREE,TWO,ONE),(TWO,THREE,SIGN|ONE),(SIGN,0,SIGN),(0,0,0),
             (ONE,SIGN|HALF_ULP_AT_ONE,ONE),(1,0,1),(INTEGER_BIT,0,(1<<64)|INTEGER_BIT),
             (INF,INF,QNAN),(INF|1,2,QNAN))
COLUMN_CASES = ((0,SIGN),(INF|3,SIGN|QNAN|7),(1,INTEGER_BIT),(THREE,SIGN|TWO))


def test_x87_matrix_dot_product_shapes(tmp_path):
    with font(tmp_path,EXAMPLE,function='dot',optimize=True) as machine:
        for left,right,expected in DOT_CASES:
            assert machine.invoke(*words(left),*words(right))==words(expected)


def test_x87_matrix_columns_shape(tmp_path):
    with font(tmp_path,EXAMPLE.with_suffix('.ll'),function='columns',optimize=True) as machine:
        for left,right in COLUMN_CASES:
            assert machine.invoke(*words(left),*words(right))==(*words(left),*words(right),93)


@pytest.mark.parametrize('endian',['e','E'])
def test_x87_matrix_memory_uses_packed_rows_and_padded_scalar_column_stride(endian):
    source = EXAMPLE.with_suffix('.ll').read_text().replace('= "e-',f'= "{endian}-')
    source = source.replace('@columns(i80 %raw_a, i80 %raw_b)',
                            '@columns(i80 %raw_a, i80 %raw_b, i32 %stride)')
    source = source.replace('ptr align 16 %memory, i32 2','ptr align 16 %memory, i32 %stride')
    program = compile_ir(source,function='columns')
    for left,right in COLUMN_CASES:
        assert evaluate(program,(*words(left),*words(right),2))==((*words(left),*words(right),93),set())
    assert 'trap.undefined_behavior' in evaluate(program,(*words(ONE),*words(TWO),1))[1]
    assert 'trap.invalid_memory' in evaluate(program,(*words(ONE),*words(TWO),100))[1]


def test_nonsquare_x87_transpose_only_moves_its_operand_payloads():
    program = compile_ir('''
    declare <6 x x86_fp80> @llvm.matrix.transpose.v6f80(<6 x x86_fp80>,i32,i32)
    define i80 @compute(i80 %raw,i32 %index) {
      %value = bitcast i80 %raw to x86_fp80
      %input = insertelement <6 x x86_fp80> poison, x86_fp80 %value, i32 4
      %result = call <6 x x86_fp80> @llvm.matrix.transpose.v6f80(<6 x x86_fp80> %input,i32 2,i32 3)
      %lane = extractelement <6 x x86_fp80> %result, i32 %index
      %bits = bitcast x86_fp80 %lane to i80
      ret i80 %bits
    }''')
    assert evaluate(program,(*words(INF|5),2))==(words(INF|5),set())
    assert evaluate(program,(*words(ONE),4))[1]=={'trap.poison_result'}
