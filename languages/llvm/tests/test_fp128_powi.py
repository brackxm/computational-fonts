# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Integer powers in binary128, including bounded runtime exponents."""

import pytest

from test_floating_powi import powi_ir, powi_status_ir
from test_fp128_divide import BIAS, HALF, MAX_FINITE, THREE, TWO, divide_reference
from test_fp128_numeric import INF, ONE, QNAN, SIGN, words
from test_llvm import HERE, Limits, compile_ir, evaluate, font


EXAMPLE = HERE/'examples'/'fp128-powi.bc'
LARGE_CIRCUIT = Limits(max_gates=32000)


def exact_power_of_two(exponent):
    if exponent<1-BIAS:
        return 1<<(exponent+BIAS+111)
    return (exponent+BIAS)<<112


def test_binary128_fourth_power_shapes_two_rounded_squares(tmp_path):
    tiny = exact_power_of_two(-8247)
    cases = ((ONE+1,ONE+4),(SIGN,0),(SIGN|TWO,exact_power_of_two(4)),
             (tiny,0),(MAX_FINITE,INF),(SIGN|INF,INF),(INF|1,QNAN))
    with font(tmp_path,EXAMPLE,function='fourth',limits=LARGE_CIRCUIT,optimize=True) as machine:
        for base,expected in cases:
            assert machine.invoke(*words(base))==words(expected),hex(base)


def test_binary128_runtime_reciprocal_shapes_and_can_skip_the_base(tmp_path):
    with font(tmp_path,EXAMPLE.with_suffix('.ll'),function='conditional_reciprocal',limits=LARGE_CIRCUIT) as machine:
        for base in (THREE,SIGN|THREE,SIGN,INF,INF|1,1,MAX_FINITE):
            assert machine.invoke(*words(base),0)==words(ONE)
            expected,_ = divide_reference(ONE,base)
            assert machine.invoke(*words(base),1)==words(expected),hex(base)


def test_binary128_runtime_power_of_two_shapes_the_full_signed_i32_range(tmp_path):
    with font(tmp_path,EXAMPLE,function='power_of_two',optimize=True) as machine:
        for exponent,expected in ((0,ONE),(3,SIGN|exact_power_of_two(3)),(-2,exact_power_of_two(-2)),
                                  (-16383,SIGN|exact_power_of_two(-16383)),(16383,SIGN|exact_power_of_two(16383)),
                                  (-16384,0),(16384,INF),(-(1<<31),0),((1<<31)-1,SIGN|INF)):
            assert machine.invoke(exponent)==words(expected),exponent


def test_binary128_runtime_fractional_power_of_two_shapes(tmp_path):
    with font(tmp_path,EXAMPLE,function='fractional_power_of_two') as machine:
        for exponent,expected in ((16494,1),(16495,SIGN),(-16494,INF),(-16495,SIGN|INF),
                                  (-(1<<31),INF),((1<<31)-1,SIGN)):
            assert machine.invoke(exponent)==words(expected),exponent


@pytest.mark.parametrize('mode',['tonearest','tonearestaway','upward','downward','towardzero'])
def test_constrained_binary128_power_reciprocal_uses_each_static_mode(mode):
    source = powi_status_ir('%exponent',width=128,extension=('sext',1),rounding='round.'+mode)
    program = compile_ir(source,limits=LARGE_CIRCUIT)
    for base in (THREE,SIGN|THREE,SIGN,INF,INF|1,1,MAX_FINITE):
        assert evaluate(program,(*words(base),0))==((*words(ONE),0),set())
        expected,flags = divide_reference(ONE,base,mode)
        assert evaluate(program,(*words(base),1))==((*words(expected),flags),set()),hex(base)


@pytest.mark.parametrize('mode,behavior',[('tonearest','strict'),('tonearestaway','strict'),('tonearest','ignore')])
def test_constrained_power_of_two_reports_overflow_from_positive_phase(mode,behavior):
    source = powi_status_ir('%exponent',width=128,base='-8.0',rounding='round.'+mode,behavior=behavior)
    program = compile_ir(source)
    overflow = 0x28 if behavior=='strict' else 0
    for exponent,expected,flags in ((0,ONE,0),(1,SIGN|exact_power_of_two(3),0),(-1,SIGN|exact_power_of_two(-3),0),
                                    (5461,SIGN|exact_power_of_two(16383),0),(-5461,SIGN|exact_power_of_two(-16383),0),
                                    (5462,INF,overflow),(-5462,0,overflow),(-5463,SIGN,overflow),
                                    (-(1<<31),0,overflow)):
        assert evaluate(program,(0,0,exponent&0xffffffff))==((*words(expected),flags),set()),exponent


@pytest.mark.parametrize('mode',['tonearest','tonearestaway'])
def test_constrained_fractional_power_of_two_distinguishes_reciprocal_exceptions(mode):
    source = powi_status_ir('%exponent',width=128,base='-0.5',rounding='round.'+mode)
    program = compile_ir(source)
    ties_away = mode=='tonearestaway'
    cases = ((1,SIGN|HALF,0),(-1,SIGN|TWO,0),(16494,1,0),(16495,SIGN|int(ties_away),0x30),
             (16496,0,0x30),(-16383,SIGN|exact_power_of_two(16383),0),(-16384,INF,0x28),
             (-16494,INF,0x28),(-16495,SIGN|INF,0x38 if ties_away else 0x34),(-16496,INF,0x34),
             (-(1<<31),INF,0x34))
    for exponent,expected,flags in cases:
        assert evaluate(program,(0,0,exponent&0xffffffff))==((*words(expected),flags),set()),exponent


def test_subnormal_power_of_two_base_keeps_the_first_factor_exact():
    source = powi_status_ir('%exponent',width=128,base='f0x00000000000000000000000000000001')
    program = compile_ir(source)
    for exponent,expected,flags in ((0,ONE,0),(1,1,0),(-1,INF,0x28),(2,0,0x30),(-2,INF,0x34)):
        assert evaluate(program,(0,0,exponent&0xffffffff))==((*words(expected),flags),set()),exponent


def test_literal_power_of_two_accepts_a_full_signed_i128_exponent():
    source = powi_ir(128,'%exponent',base='-2.0',exponent_width=128)
    program = compile_ir(source)
    mask = (1<<128)-1
    for exponent,expected in ((-(1<<127),0),((1<<127)-1,SIGN|INF),(-16383,SIGN|exact_power_of_two(-16383)),
                              (16384,INF),(0,ONE)):
        assert evaluate(program,(0,0,*words(exponent&mask)))==(words(expected),set())


def test_binary128_power_preserves_shared_exponent_and_lane_poison():
    source = powi_ir(128,'%exponent',lanes=2,extension=('zext',1),base='<fp128 -2.0, fp128 poison>')
    source = source.replace('define <2 x i128> @compute(<2 x i128> %bits, i1 %power)',
                            'define i128 @compute(i1 %power, i1 %lane)')
    source = source.replace('  %base = bitcast <2 x i128> %bits to <2 x fp128>\n','')
    source = source.replace('ret <2 x i128> %result_bits',
                            '%selected = extractelement <2 x i128> %result_bits, i1 %lane\n  ret i128 %selected')
    program = compile_ir(source)
    assert evaluate(program,(0,0))==(words(ONE),set())
    assert evaluate(program,(0,1))==(words(ONE),set())
    assert evaluate(program,(1,0))==(words(SIGN|TWO),set())
    assert evaluate(program,(1,1))[1]=={'trap.poison_result'}


def test_binary128_scalable_power_uses_one_scalar_exponent():
    program = compile_ir('''
    declare <vscale x 1 x fp128> @llvm.powi.nxv1f128.i32(<vscale x 1 x fp128>,i32)
    define i128 @compute(i128 %bits, i1 %lane) vscale_range(2,2) {
      %base = bitcast i128 %bits to fp128
      %head = insertelement <vscale x 1 x fp128> poison, fp128 %base, i32 0
      %pair = insertelement <vscale x 1 x fp128> %head, fp128 -2.0, i32 1
      %squares = call <vscale x 1 x fp128> @llvm.powi.nxv1f128.i32(<vscale x 1 x fp128> %pair,i32 2)
      %value = extractelement <vscale x 1 x fp128> %squares, i1 %lane
      %result = bitcast fp128 %value to i128
      ret i128 %result
    }''')
    assert evaluate(program,(*words(TWO+1),0))==(words(exact_power_of_two(2)+2),set())
    assert evaluate(program,(*words(INF|1),1))==(words(exact_power_of_two(2)),set())


def test_binary128_square_keeps_subnormal_and_rounding_bits_at_default_limits():
    program = compile_ir(EXAMPLE.with_suffix('.ll'),function='square')
    cases = ((ONE+1,ONE+2),(exact_power_of_two(-8247),1),(SIGN|TWO,exact_power_of_two(2)),(HALF,exact_power_of_two(-2)))
    for base,expected in cases:
        assert evaluate(program,words(base))==(words(expected),set()),hex(base)
