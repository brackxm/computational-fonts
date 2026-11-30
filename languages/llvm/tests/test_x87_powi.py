# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""x87 integer powers with scalar exponents and observable rounding."""

import pytest

from test_floating_powi import powi_ir, powi_status_ir
from test_llvm import HERE, compile_ir, evaluate, font
from test_x87_arithmetic import MAX_FINITE, MODES, ONE_THIRD_LOW, THREE, TWO
from test_x87_numeric import INF, INTEGER_BIT, ONE, QNAN, SIGN, words
from test_x86_fpenv import INITIAL, register_chunks


EXAMPLE = HERE/'examples'/'x87-powi.bc'


def power_of_two(exponent):
    if exponent < -16382:
        return 1<<(exponent+16445)
    return ((exponent+16383)<<64)|INTEGER_BIT


SQUARES = ((ONE+1,ONE+2),(SIGN,0),(SIGN|TWO,power_of_two(2)),(power_of_two(-8222),2),
           (power_of_two(-8223),0),(MAX_FINITE,INF),(SIGN|INF,INF),(INF|1,QNAN))
RECIPROCALS = ((THREE,ONE_THIRD_LOW+1),(SIGN|THREE,SIGN|(ONE_THIRD_LOW+1)),(SIGN,SIGN|INF),
               (ONE,ONE),(SIGN|INF,SIGN),(INF|1,QNAN),(1,INF))
EXPONENTS = ((0,ONE),(3,SIGN|power_of_two(3)),(-2,power_of_two(-2)),(-16383,SIGN|power_of_two(-16383)),
             (16383,SIGN|power_of_two(16383)),(-16384,0),(16384,INF),(-(1<<31),0),((1<<31)-1,SIGN|INF))


def test_x87_square_shapes_from_bitcode(tmp_path):
    with font(tmp_path,EXAMPLE,function='square',optimize=True) as machine:
        for base,expected in SQUARES:
            assert machine.invoke(*words(base))==words(expected)


def test_x87_conditional_reciprocal_shapes_from_text(tmp_path):
    with font(tmp_path,EXAMPLE.with_suffix('.ll'),function='conditional_reciprocal',optimize=True) as machine:
        for base,expected in RECIPROCALS:
            assert machine.invoke(*words(base),0)==words(ONE)
            assert machine.invoke(*words(base),1)==words(expected)


def test_x87_power_of_two_shapes_across_the_i32_range(tmp_path):
    with font(tmp_path,EXAMPLE,function='power_of_two',optimize=True) as machine:
        for exponent,expected in EXPONENTS:
            assert machine.invoke(exponent)==words(expected)


@pytest.mark.parametrize('mode',MODES)
@pytest.mark.parametrize('behavior',['strict','ignore'])
def test_constrained_x87_integer_powers_round_and_raise_flags(mode,behavior):
    square = compile_ir(powi_status_ir(2,width=80,rounding='round.'+mode,behavior=behavior))
    flags = 0x20 if behavior=='strict' else 0
    assert evaluate(square,words(ONE+1))==((*words(ONE+2+int(mode=='upward')),flags),set())
    tiny = int(mode in ('upward','tonearestaway'))
    assert evaluate(square,words(power_of_two(-8223)))==((*words(tiny),0x30 if behavior=='strict' else 0),set())
    reciprocal = compile_ir(powi_status_ir('%exponent',width=80,extension=('sext',1),
                                         rounding='round.'+mode,behavior=behavior))
    for sign in (0,SIGN):
        expected = ONE_THIRD_LOW+int(mode.startswith('tonearest') or mode==('downward' if sign else 'upward'))
        assert evaluate(reciprocal,(*words(sign|THREE),1))==((*words(sign|expected),flags),set())
    assert evaluate(reciprocal,(*words(INF|1),0))==((*words(ONE),0),set())
    assert evaluate(reciprocal,(*words(INF|1),1))==((*words(QNAN),int(behavior=='strict')),set())


@pytest.mark.parametrize('mode',['tonearest','tonearestaway'])
def test_x87_power_of_two_underflow_at_a_midpoint_square(mode):
    literal = f'0xK{SIGN|power_of_two(-8223):020X}'
    source = powi_status_ir('%exponent',width=80,base=literal,rounding='round.'+mode)
    program = compile_ir(source)
    midpoint = int(mode=='tonearestaway')
    flags = 0x38 if midpoint else 0x34
    cases = ((0,ONE,0),(1,SIGN|power_of_two(-8223),0),(-1,SIGN|power_of_two(8223),0),
             (2,midpoint,0x30),(-2,INF,flags),(3,SIGN,0x30),(-3,SIGN|INF,0x34),
             (4,0,0x30),(-4,INF,0x34))
    for exponent,expected,status in cases:
        assert evaluate(program,(0,0,exponent&0xffffffff))==((*words(expected),status),set()),exponent


def test_x87_power_of_two_supports_a_wide_signed_exponent():
    source = powi_ir(80,'%exponent',base='-2.0',exponent_width=128)
    program = compile_ir(source)
    for exponent,expected in ((-(1<<127),0),((1<<127)-1,SIGN|INF),(-7,SIGN|power_of_two(-7)),(4,power_of_two(4))):
        args = (0,0,exponent&((1<<64)-1),(exponent>>64)&((1<<64)-1))
        assert evaluate(program,args)==(words(expected),set())


@pytest.mark.parametrize('scalable',[False,True])
def test_x87_vector_powi_shares_a_scalar_exponent_and_keeps_lane_poison(scalable):
    shape,count,attrs = ('nxv1','vscale x 1','vscale_range(2,2)') if scalable else ('v2','2','')
    vector = f'<{count} x x86_fp80>'
    name = f'@llvm.powi.{shape}f80.i32'
    program = compile_ir(f'''
    declare {vector} {name}({vector},i32)
    define i80 @compute(i80 %raw,i1 %index,i1 %enabled) {attrs} {{
      %value = bitcast i80 %raw to x86_fp80
      %values = insertelement {vector} poison, x86_fp80 %value, i32 1
      %exponent = zext i1 %enabled to i32
      %r = call {vector} {name}({vector} %values,i32 %exponent)
      %lane = extractelement {vector} %r, i1 %index
      %bits = bitcast x86_fp80 %lane to i80
      ret i80 %bits
    }}''')
    assert evaluate(program,(*words(THREE),0,0))==(words(ONE),set())
    assert evaluate(program,(*words(THREE),1,1))==(words(THREE),set())
    assert evaluate(program,(*words(THREE),0,1))[1]=={'trap.poison_result'}


def test_dynamic_x87_powi_uses_x87_rounding_and_controls():
    source = powi_status_ir('%exponent',width=80,extension=('sext',1),rounding='round.dynamic')
    source = source.replace('declare i32 @fetestexcept', 'declare void @llvm.set.fpenv.i256(i256)\ndeclare i32 @fetestexcept')
    source = source.replace('@compute(i80 %bits, i1 %power) strictfp  {',
                            '@compute(i256 %initial,i80 %bits,i1 %power) strictfp {\n'
                            '  call void @llvm.set.fpenv.i256(i256 %initial) strictfp')
    program = compile_ir(source)
    for control,mxcsr,expected in ((0xffff0b7f,0x3f80,ONE_THIRD_LOW+1),(0xffff077f,0x5f80,ONE_THIRD_LOW)):
        initial = register_chunks((control,*INITIAL[1:7],mxcsr))
        assert evaluate(program,(*initial,*words(THREE),1))==((*words(expected),0x20),set())
    reduced = register_chunks((0xffff0a7f,*INITIAL[1:7],0x3f80))
    assert evaluate(program,(*reduced,*words(THREE),1))[1]=={'trap.unsupported_fp_control'}
    assert evaluate(program,(*reduced,*words(THREE),0))==((*words(ONE),0),set())
