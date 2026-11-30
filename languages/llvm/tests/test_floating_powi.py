# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Check ordinary and constrained integer powers in the font runtime."""

import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_constrained_arithmetic import canonical_nan
from test_floating_integer import FLOATS, float_bits
from test_llvm import LLVMError, Limits, ResourceLimit, WasmTrap, compile_ir, evaluate, font
from test_vectors import native_vector


def powi_ir(width, exponent, *, constrained=False, lanes=0, attributes='', call_attributes='',
            base='%base', rounding='round.tonearest', exceptions='fpexcept.ignore', extension=None,
            bfloat=False, exponent_width=32):
    element = 'bfloat' if bfloat else 'x86_fp80' if width==80 else 'fp128' if width==128 else FLOATS[width][0]
    suffix = 'bf16' if bfloat else f'f{width}'
    floating, integer, overload = element, f'i{width}', suffix
    if lanes:
        floating, integer, overload = f'<{lanes} x {element}>', f'<{lanes} x i{width}>', f'v{lanes}{suffix}'
    exponent_type = f'i{exponent_width}'
    name = f'llvm.powi.{overload}.{exponent_type}'
    metadata, controls = '', ''
    if constrained:
        name = f'llvm.experimental.constrained.powi.{overload}'
        metadata = ', metadata, metadata'
        controls = f', metadata !"{rounding}", metadata !"{exceptions}"'
        attributes = f'strictfp {attributes}'
        call_attributes = f'strictfp {call_attributes}'
    parameters = f'{integer} %bits'
    setup = ''
    if extension:
        opcode, source_width = extension
        parameters += f', i{source_width} %power'
        setup = f'  %exponent = {opcode} i{source_width} %power to {exponent_type}\n'
    elif exponent == '%exponent':
        parameters += f', {exponent_type} %exponent'
    return f'''declare {floating} @{name}({floating}, {exponent_type}{metadata})
define {integer} @compute({parameters}) {attributes} {{
  %base = bitcast {integer} %bits to {floating}
{setup}  %result = call {floating} @{name}({floating} {base}, {exponent_type} {exponent}{controls}) {call_attributes}
  %result_bits = bitcast {floating} %result to {integer}
  ret {integer} %result_bits
}}'''


@pytest.mark.parametrize('constrained', [False, True])
@pytest.mark.parametrize('width', [32, 64])
@pytest.mark.parametrize('exponent', [-3, 3])
def test_scalar_powi_matches_native(constrained, width, exponent, tmp_path):
    source = powi_ir(width, exponent, constrained=constrained)
    limits = Limits(max_gates=32000) if width == 64 and exponent < 0 else Limits()
    program = compile_ir(bitcode(source) if width == 64 else source, limits=limits, optimize=True)
    assert program.metadata['optimization_skipped']['reason'] == 'floating-bit-operations'
    assert len(program.metadata['floating_bit_intrinsics']) == 1
    cases = (-2.0, -1.0, -0.0, 0.0, 0.5, 1.0, 2.0, float('-inf'), float('inf'), float('nan'))
    if exponent > 0:
        cases += (-7.0, -1.5, 7.0)
    with native_vector(tmp_path, source) as native:
        for value in cases:
            bits = float_bits(value, width)
            expected = canonical_nan(native(bits), width)
            assert evaluate(program, (bits,)) == ((expected,), set()), value
    if exponent < 0:
        # LLVM permits a native target to take the reciprocal earlier. The
        # font backend divides once after forming the exact integer cube.
        assert evaluate(program, (float_bits(-7.0, width),)) == ((float_bits(-1/343, width),), set())


@pytest.mark.parametrize('constrained', [False, True])
@pytest.mark.parametrize('width,lanes', [(16, 3), (32, 3), (64, 2)])
def test_fixed_vectors_use_a_shared_scalar_exponent(constrained, width, lanes):
    program = compile_ir(bitcode(powi_ir(width, 2, constrained=constrained, lanes=lanes)))
    inputs = tuple(float_bits(value, width) for value in (-3.0, -0.0, 2.0)[:lanes])
    expected = tuple(float_bits(value, width) for value in (9.0, 0.0, 4.0)[:lanes])
    assert evaluate(program, inputs) == (expected, set())


@pytest.mark.parametrize('constrained', [False, True])
@pytest.mark.parametrize('width', [16, 32])
def test_powi_executes_in_harfbuzz(constrained, width, tmp_path):
    source = powi_ir(width, -1, constrained=constrained)
    with font(tmp_path, bitcode(source) if constrained else source) as machine:
        assert machine.invoke(float_bits(-3.0, width)) == float_bits(-1/3, width)
        assert machine.invoke(1 << (width - 1)) == float_bits(float('-inf'), width)
        assert machine.invoke(float_bits(float('-inf'), width)) == 1 << (width - 1)


@pytest.mark.parametrize('constrained', [False, True])
def test_negative_power_takes_the_reciprocal_after_squaring(constrained):
    program = compile_ir(powi_ir(32, -2, constrained=constrained))
    # The square overflows. Taking the reciprocal first would return 2**-128.
    for value in (2.0**64, -2.0**64):
        assert evaluate(program, (float_bits(value, 32),)) == ((0,), set())


@pytest.mark.parametrize('constrained', [False, True])
@pytest.mark.parametrize('value,expected', [('-1.0', 1.0), ('-2.0', 0.0), ('-0.0', float('inf'))])
def test_minimum_signed_exponent(constrained, value, expected):
    program = compile_ir(powi_ir(64, -(1 << 31), constrained=constrained, base=value))
    assert evaluate(program, (0,)) == ((float_bits(expected, 64),), set())


@pytest.mark.parametrize('constrained', [False, True])
@pytest.mark.parametrize('exponent', ['0', 'undef'])
def test_zero_power_does_not_consume_poison_base(constrained, exponent):
    program = compile_ir(powi_ir(32, exponent, constrained=constrained, lanes=2, base='poison'))
    assert evaluate(program, (0, 0)) == ((0x3f800000, 0x3f800000), set())


@pytest.mark.parametrize('constrained', [False, True])
def test_powi_preserves_lane_poison_and_propagates_poison_exponent(constrained, tmp_path):
    source = powi_ir(32, 2, constrained=constrained, lanes=2, base='<float 2.0, float poison>')
    source = source.replace('define <2 x i32> @compute(<2 x i32> %bits)',
                            'define i32 @compute(<2 x i32> %bits, i1 %lane)')
    source = source.replace('ret <2 x i32> %result_bits',
                            '%selected = extractelement <2 x i32> %result_bits, i1 %lane\n  ret i32 %selected')
    with font(tmp_path, source) as machine:
        assert machine.invoke(0, 0, 0) == 0x40800000
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(0, 0, 1)
    poisoned_exponent = compile_ir(powi_ir(32, 'poison', constrained=constrained, lanes=2))
    assert evaluate(poisoned_exponent, (0, 0))[1] == {'trap.poison_result'}


@pytest.mark.parametrize('mode,expected', [
    ('ieee', 0x80000001),
    ('ieee,preserve-sign', 0x80000000),
    ('positive-zero,ieee', 0),
])
def test_powi_applies_static_denormal_modes(mode, expected):
    program = compile_ir(powi_ir(32, 1, constrained=True, attributes=f'"denormal-fp-math-f32"="{mode}"'))
    assert evaluate(program, (0x80000001,)) == ((expected,), set())


@pytest.mark.parametrize('exponent,options,message', [
    (2, {'constrained': True, 'exceptions': 'fpexcept.strict',
         'attributes': '"denormal-fp-math"="preserve-sign,ieee"'}, 'requires IEEE output denormals'),
    (2, {'attributes': 'strictfp'}, 'strictfp powi'),
    (2, {'call_attributes': 'strictfp'}, 'strictfp powi'),
    (2, {'constrained': True, 'attributes': '"denormal-fp-math"="dynamic,ieee"'}, 'dynamic output denormal'),
    (2, {'attributes': '"denormal-fp-math"="ieee,dynamic"'}, 'dynamic input denormal'),
])
def test_powi_rejects_unsupported_profiles(exponent, options, message):
    with pytest.raises(LLVMError, match=message):
        compile_ir(powi_ir(32, exponent, **options), optimize=True)


def test_large_dynamic_base_power_obeys_the_gate_budget():
    with pytest.raises(ResourceLimit, match='max_gates=2000'):
        compile_ir(powi_ir(32, -(1 << 31)), limits=Limits(max_gates=2000))


@pytest.mark.parametrize('width,lanes,source_width', [(16, 2, 2), (32, 0, 2), (32, 2, 2), (64, 0, 2), (64, 2, 1)])
@pytest.mark.parametrize('opcode', ['zext', 'sext'])
@pytest.mark.parametrize('constrained', [False, True])
def test_runtime_exponent_matches_literal_order(width, lanes, source_width, opcode, constrained):
    options = dict(lanes=lanes, constrained=constrained)
    if width == 32 and lanes:
        options['attributes'] = '"denormal-fp-math"="positive-zero,ieee"'
    source = powi_ir(width, '%exponent', extension=(opcode, source_width), **options)
    program = compile_ir(bitcode(source) if constrained else source, optimize=True)
    cases = [float_bits(value, width) for value in (0.0, -0.0, -7.0, 1.5, 2.0, float('inf'), float('nan'))]
    cases += [(1 << (width - 1)) | 1, float_bits(2.0**{16: 8, 32: 64, 64: 512}[width], width)]
    for power in range(1 << source_width):
        exponent = power
        if opcode == 'sext' and power & (1 << (source_width - 1)):
            exponent -= 1 << source_width
        literal = compile_ir(powi_ir(width, exponent, **options))
        for index, value in enumerate(cases):
            inputs = (value, cases[(index + 1) % len(cases)]) if lanes else (value,)
            assert evaluate(program, (*inputs, power)) == evaluate(literal, inputs)


@pytest.mark.parametrize('opcode,expected', [
    ('zext', (1.0, -2.0, 4.0, -8.0)),
    ('sext', (1.0, -2.0, 0.25, -0.5)),
])
@pytest.mark.parametrize('width', [16, 32])
def test_runtime_two_bit_exponent_executes_in_harfbuzz(opcode, expected, width, tmp_path):
    source = powi_ir(width, '%exponent', extension=(opcode, 2), constrained=opcode == 'sext')
    with font(tmp_path, bitcode(source)) as machine:
        for power, result in enumerate(expected):
            assert machine.invoke(float_bits(-2.0, width), power) == float_bits(result, width)


def test_runtime_exponent_poison_and_zero_power_refinement():
    source = powi_ir(32, '%exponent', extension=('sext', 2), base='poison')
    program = compile_ir(source)
    assert evaluate(program, (0, 0)) == ((0x3f800000,), set())
    for power in (1, 2, 3):
        assert evaluate(program, (0, power))[1] == {'trap.poison_result'}
    source = powi_ir(32, '%exponent', extension=('zext', 2)).replace('zext i2 %power', 'zext nneg i2 %power')
    program = compile_ir(source)
    assert evaluate(program, (0x40000000, 0)) == ((0x3f800000,), set())
    assert evaluate(program, (0x40000000, 2))[1] == {'trap.poison_result'}


@pytest.mark.parametrize('source_width', [3, 4])
@pytest.mark.parametrize('opcode', ['zext', 'sext'])
def test_runtime_four_bit_or_smaller_exponents_fit_binary32(source_width, opcode):
    source = powi_ir(32, '%exponent', extension=(opcode, source_width), constrained=opcode == 'sext')
    program = compile_ir(bitcode(source))
    for power in range(1 << source_width):
        exponent = power
        if opcode == 'sext' and power & (1 << (source_width - 1)):
            exponent -= 1 << source_width
        assert evaluate(program, (0xc0000000, power)) == ((float_bits((-2.0)**exponent, 32),), set())


def test_nested_extensions_omit_known_zero_power_bits():
    source = powi_ir(32, '%exponent', extension=('zext', 2))
    program = compile_ir(source)
    nested = source.replace('zext i2 %power to i32', 'zext i16 %narrow to i32').replace(
        '  %exponent =', '  %narrow = zext i2 %power to i16\n  %exponent =')
    widened = compile_ir(nested)
    assert widened.circuit.gate_count == program.circuit.gate_count
    assert evaluate(widened, (0xc0000000, 3)) == ((float_bits(-8.0, 32),), set())


def test_runtime_exponent_obeys_the_existing_gate_budget():
    source = powi_ir(64, '%exponent', extension=('sext', 3))
    with pytest.raises(ResourceLimit, match='max_gates=24000'):
        compile_ir(source)


def powi_status_ir(exponent, *, behavior='strict', width=16, **options):
    source = powi_ir(width, exponent, constrained=True, exceptions=f'fpexcept.{behavior}', **options)
    source = source.replace(f'define i{width} @compute', f'define {{i{width},i32}} @compute')
    source = source.replace(f'ret i{width} %result_bits', f'''%flags = call i32 @fetestexcept(i32 -1)
        %bits_pair = insertvalue {{i{width},i32}} poison,i{width} %result_bits,0
        %pair = insertvalue {{i{width},i32}} %bits_pair,i32 %flags,1
        ret {{i{width},i32}} %pair''')
    return 'target triple = "x86_64-unknown-linux-gnu"\ndeclare i32 @fetestexcept(i32)\n' + source


@pytest.mark.parametrize('constrained',[False,True])
def test_bfloat_vector_powi_shares_runtime_exponent(constrained,tmp_path):
    source = powi_ir(16, '%exponent', constrained=constrained, lanes=2, extension=('sext', 2), bfloat=True)
    with font(tmp_path,bitcode(source) if constrained else source,optimize=True) as machine:
        assert machine.invoke(0xff81,0x8000,0)==(0x3f80,0x3f80)
        assert machine.invoke(0xff81,0x8000,1)==(0x7fc0,0x8000)
        assert machine.invoke(0xc000,0x8000,2)==(0x3e80,0x7f80)
        assert machine.invoke(0xc000,0x8000,3)==(0xbf00,0xff80)


@pytest.mark.parametrize('rounding,positive,negative', [
    ('tonearest',0x3eab,0xbeab), ('tonearestaway',0x3eab,0xbeab),
    ('towardzero',0x3eaa,0xbeaa), ('upward',0x3eab,0xbeaa), ('downward',0x3eaa,0xbeab),
])
def test_constrained_bfloat_power_uses_static_rounding(rounding,positive,negative):
    program = compile_ir(powi_status_ir(-1,rounding='round.'+rounding,bfloat=True))
    assert evaluate(program,(0x4040,))==((positive,32),set())
    assert evaluate(program,(0xc040,))==((negative,32),set())
    assert evaluate(program,(0x8000,))==((0xff80,4),set())


def test_bfloat_runtime_power_collects_only_executed_exceptions():
    source = powi_status_ir('%exponent',extension=('sext',3),bfloat=True)
    program = compile_ir(bitcode(source),optimize=True)
    for base,power,result,flags in (
        (0x7f81,0,0x3f80,0),
        (0x5f80,1,0x5f80,0),
        (0x5f80,2,0x7f80,40),
        (0x5f80,-2,0,40),
        (1,-2,0x7f80,52),
        (0x7f81,1,0x7fc0,1),
    ):
        assert evaluate(program,(base,power & 7))==((result,flags),set())


@pytest.mark.parametrize('behavior', ['strict', 'maytrap', 'ignore'])
def test_observable_runtime_power_raises_only_flags_from_selected_arithmetic(behavior):
    source = powi_status_ir('%exponent', extension=('sext', 3), behavior=behavior)
    program = compile_ir(bitcode(source), optimize=True)
    for base, exponent, result, flags in (
        (0x7c01, 0, 0x3c00, 0),
        (0x5c00, 1, 0x5c00, 0),             # The unused square of 256 would overflow.
        (0x5c00, 2, 0x7c00, 40),
        (0x5c00, -2, 0, 40),                # Reciprocal of the overflowing square.
        (0x8000, -1, 0xfc00, 4),
        (0x0001, -2, 0x7c00, 52),           # Underflow, inexact, then division by zero.
        (0x4200, -1, 0x3555, 32),
        (0x7c01, 1, 0x7e00, 1),
        (0x4000, -4, 0x2c00, 0),
    ):
        expected = result, flags if behavior != 'ignore' else 0
        assert evaluate(program, (base, exponent & 7)) == (expected, set())
        literal = compile_ir(powi_status_ir(exponent, behavior=behavior))
        assert evaluate(literal, (base,)) == (expected, set())


def test_power_flags_are_suppressed_by_a_poison_exponent():
    source = powi_status_ir('%exponent', extension=('zext', 2))
    source = source.replace('zext i2 %power', 'zext nneg i2 %power')
    source = source.replace('define {i16,i32}', 'define i32').replace('ret {i16,i32} %pair', 'ret i32 %flags')
    program = compile_ir(bitcode(source))
    assert evaluate(program, (0x7c01, 1)) == ((1,), set())
    assert evaluate(program, (0x7c01, 2)) == ((0,), set())


def test_general_signed_i32_exponent_with_constant_base():
    source = powi_status_ir('%exponent', base='2.0')
    program = compile_ir(bitcode(source), optimize=True)
    for power, value, flags in ((0, 0x3c00, 0), (3, 0x4800, 0), (-3, 0x3000, 0),
                                (-(1 << 31), 0, 40), ((1 << 31) - 1, 0x7c00, 40)):
        assert evaluate(program, (0, power & 0xffffffff)) == ((value, flags), set())


@pytest.mark.parametrize('constrained', [False, True])
@pytest.mark.parametrize('signed', [False, True])
def test_integer_operations_can_bound_the_runtime_exponent(constrained, signed):
    source = powi_ir(32, '%exponent', constrained=constrained)
    if signed:
        bound = '  %shifted = shl i32 %exponent, 30\n  %bounded = ashr i32 %shifted, 30\n'
        cases = (1., -2., 0.25, -0.5)
    else:
        bound = '  %bounded = and i32 %exponent, 3\n'
        cases = (1., -2., 4., -8.)
    source = source.replace('  %result =', bound + '  %result =')
    source = source.replace('float %base, i32 %exponent', 'float %base, i32 %bounded')
    program = compile_ir(bitcode(source), optimize=True)
    for power in (0, 1, 234, 0xffffffff):
        expected = float_bits(cases[power & 3], 32)
        assert evaluate(program, (float_bits(-2., 32), power)) == ((expected,), set())


@pytest.mark.parametrize('width,exponent,expected', [(1, -1, 0x3800), (16, -3, 0x3000),
                                                   (64, -3, 0x3000), (128, -(1 << 100), 0)])
def test_ordinary_powi_overloads_the_signed_exponent_width(width, exponent, expected):
    source = powi_ir(16, exponent, base='2.0').replace('.i32', f'.i{width}').replace(', i32', f', i{width}')
    assert evaluate(compile_ir(bitcode(source)), (0,)) == ((expected,), set())


def test_observable_runtime_division_tracks_dynamic_rounding():
    source = powi_status_ir('%exponent', extension=('sext', 2), rounding='round.dynamic')
    source = source.replace('i2 %power)', 'i2 %power,i32 %mode)')
    source = source.replace('  %base =', '  call void @llvm.set.rounding(i32 %mode)\n  %base =')
    source += '\ndeclare void @llvm.set.rounding(i32)'
    program = compile_ir(bitcode(source), optimize=True)
    for mode in range(5):
        expected = (0x3556 if mode == 2 else 0x3555), 32
        assert evaluate(program, (0x4200, 3, mode)) == (expected, set())


def test_clang_strict_runtime_power_matches_native_flags(tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    source = '''
    #include <fenv.h>
    #pragma STDC FENV_ACCESS ON
    unsigned long long compute(unsigned input, unsigned power, int rounding) {
        int mode = fegetround();
        fexcept_t saved;
        fegetexceptflag(&saved, FE_ALL_EXCEPT);
        fesetround(rounding);
        feclearexcept(FE_ALL_EXCEPT);
        int exponent = (int)(power << 29) >> 29;
        float result = __builtin_powif(__builtin_bit_cast(float, input), exponent);
        unsigned flags = fetestexcept(FE_ALL_EXCEPT);
        fesetround(mode);
        fesetexceptflag(&saved, FE_ALL_EXCEPT);
        return ((unsigned long long)flags << 32) | __builtin_bit_cast(unsigned, result);
    }
    '''
    frontend = subprocess.run([clang, '-O1', '-fno-math-errno', '-emit-llvm', '-S', '-x', 'c', '-', '-o', '-'],
                              input=source, text=True, capture_output=True)
    if frontend.returncode and ('file not found' in frontend.stderr or 'FENV_ACCESS' in frontend.stderr):
        pytest.skip('Clang strict floating-point environment unavailable')
    assert frontend.returncode == 0, frontend.stderr
    ir = frontend.stdout
    with llvm.parse_assembly(ir) as module:
        target = llvm.get_triple_parts(module.triple)
    if (target.Arch, target.OS, target.Env) != ('x86_64', 'linux', 'gnu'):
        pytest.skip('native GNU x86-64 status ABI required')
    with native_vector(tmp_path, ir, link_flags=('-lm',)) as native, font(
        tmp_path, bitcode(ir), optimize=True,
    ) as machine:
        assert machine.manifest['floating_bit_intrinsics'] == ['llvm.experimental.constrained.powi.f32']
        # Native libgcc may return its input directly for exponent one, including a signaling NaN.
        cases = ((0, 7), (0x80000000, 7), (1, 6), (0x00800000, 2), (0x3f800000, 4), (0x40400000, 7),
                 (0x5f800000, 1), (0x5f800000, 2), (0xff800000, 3), (0x7fc00001, 2),
                 (0x7f800001, 0), (0x7f800001, 2))
        for mode in (0, 0x400, 0x800, 0xc00):
            for payload, power in cases:
                expected = native(payload, power, mode)
                flags, bits = expected >> 32, expected & 0xffffffff
                normalized = (flags << 32) | canonical_nan(bits, 32)
                assert machine.invoke(payload, power, mode) == normalized, (mode, power, hex(payload))
