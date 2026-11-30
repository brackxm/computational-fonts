# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Canonical encoding preserves IEEE payloads while quieting signaling NaNs."""

import json
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, evaluate, font
from build_examples import demo_options
from test_bits_hints import bitcode
from test_floating_bits import IEEE_FIELDS, payloads
from test_floating_integer import FLOATS, float_bits
from test_vectors import native_vector


def canonicalize_ir(width, *, lanes=0, attributes='', call=''):
    floating, integer = FLOATS[width][0], f'i{width}'
    shape = f'v{lanes}' if lanes else ''
    if lanes:
        floating, integer = (f'<{lanes} x {typ}>' for typ in (floating, integer))
    intrinsic = f'@llvm.canonicalize.{shape}f{width}'
    return f'''declare {floating} {intrinsic}({floating})
    define {integer} @compute({integer} %bits) {attributes} {{
        %value = bitcast {integer} %bits to {floating}
        %canonical = call {floating} {intrinsic}({floating} %value) {call}
        %result = bitcast {floating} %canonical to {integer}
        ret {integer} %result
    }}'''


@pytest.mark.parametrize('width', [16, 32, 64])
@pytest.mark.parametrize('binary', [False, True])
def test_canonicalize_matches_native_ieee_values(width, binary, tmp_path):
    source = canonicalize_ir(width)
    sign = 1 << (width - 1)
    infinity = float_bits(float('inf'), width)
    quiet_bit = 1 << (IEEE_FIELDS[width][0] - 1)
    rng = random.Random(258 + width)
    values = payloads(width) + [rng.getrandbits(width) for _ in range(32)]
    with native_vector(tmp_path, source) as native, font(
        tmp_path, bitcode(source) if binary else source, optimize=binary
    ) as machine:
        for bits in values:
            is_nan = (bits & (sign - 1)) > infinity
            expected = bits | quiet_bit if is_nan else bits
            assert machine.invoke(bits) == expected, hex(bits)
            result = native(bits)
            if is_nan:
                # LLVM also supports targets with a single canonical NaN.
                assert (result & (sign - 1)) >= (infinity | quiet_bit), hex(bits)
            else:
                assert result == expected, hex(bits)


@pytest.mark.parametrize('width', [16, 32, 64])
@pytest.mark.parametrize('mode,negative', [
    ('ieee', 'subnormal'),
    ('ieee,preserve-sign', 'negative zero'),
    ('preserve-sign,ieee', 'negative zero'),
    ('ieee,positive-zero', 'positive zero'),
    ('positive-zero,ieee', 'positive zero'),
    ('preserve-sign,positive-zero', 'positive zero'),
    ('positive-zero,preserve-sign', 'negative zero'),
])
def test_canonicalize_obeys_both_denormal_modes(width, mode, negative):
    program = compile_ir(canonicalize_ir(width, attributes=f'"denormal-fp-math"="{mode}"'))
    sign = 1 << (width - 1)
    result = {'subnormal': sign | 1, 'negative zero': sign, 'positive zero': 0}[negative]
    assert evaluate(program, (sign | 1,)) == ((result,), set())
    assert evaluate(program, (sign,)) == ((sign,), set())
    normal = float_bits(-1.25, width)
    assert evaluate(program, (normal,)) == ((normal,), set())


@pytest.mark.parametrize('width', [16, 32, 64])
def test_canonicalize_f32_denormal_override(width):
    attrs = '"denormal-fp-math"="positive-zero" "denormal-fp-math-f32"="ieee"'
    program = compile_ir(canonicalize_ir(width, attributes=attrs))
    negative_subnormal = (1 << (width - 1)) | 1
    expected = negative_subnormal if width == 32 else 0
    assert evaluate(program, (negative_subnormal,)) == ((expected,), set())


@pytest.mark.parametrize('width', [16, 32, 64])
def test_vector_canonicalize_preserves_each_lane(width, tmp_path):
    sign = 1 << (width - 1)
    infinity = float_bits(float('inf'), width)
    quiet_bit = 1 << (IEEE_FIELDS[width][0] - 1)
    args = (sign | infinity | 5, sign | 1, sign)
    expected = (sign | infinity | quiet_bit | 5, sign, sign)
    source = canonicalize_ir(width, lanes=3, attributes='"denormal-fp-math"="preserve-sign"')
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(*args) == expected


@pytest.mark.parametrize('width', [16, 32])
def test_vector_canonicalize_propagates_lane_poison(tmp_path, width):
    floating = FLOATS[width][0]
    vector = f'<2 x {floating}>'
    source = f'''declare {vector} @llvm.canonicalize.v2f{width}({vector})
    define i{width} @compute(i1 %index) {{
        %values = call {vector} @llvm.canonicalize.v2f{width}({vector} <{floating} -0.0, {floating} poison>)
        %lane = extractelement {vector} %values, i1 %index
        %result = bitcast {floating} %lane to i{width}
        ret i{width} %result
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 1 << (width - 1)
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


def test_canonicalize_retains_virtual_pointer_origin_in_ieee_mode(tmp_path):
    source = '''declare double @llvm.canonicalize.f64(double)
    define i32 @compute(i32 %input) {
        %p = alloca i32
        store i32 %input, ptr %p
        %address = ptrtoint ptr %p to i64
        %value = bitcast i64 %address to double
        %canonical = call double @llvm.canonicalize.f64(double %value)
        %bits = bitcast double %canonical to i64
        %q = inttoptr i64 %bits to ptr
        %result = load i32, ptr %q
        ret i32 %result
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(19) == 19


@pytest.mark.parametrize('mode', ['ieee', 'positive-zero'])
def test_half_canonicalize_virtual_pointer_origin_depends_on_flushing(tmp_path, mode):
    source = f'''declare half @llvm.canonicalize.f16(half)
    define i32 @compute(i32 %input) "denormal-fp-math"="{mode}" {{
        %base = alloca [2 x i32]
        store i32 42, ptr %base
        %p = getelementptr [2 x i32], ptr %base, i32 0, i32 1
        store i32 %input, ptr %p
        %offset = ptrtoint ptr %p to i16
        %value = bitcast i16 %offset to half
        %canonical = call half @llvm.canonicalize.f16(half %value)
        %bits = bitcast half %canonical to i16
        %relative = zext i16 %bits to i64
        %address = add i64 %relative, 4294967296
        %q = inttoptr i64 %address to ptr
        %result = load i32, ptr %q
        ret i32 %result
    }}'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        if mode == 'ieee':
            assert machine.invoke(19) == 19
        else:
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(19)


@pytest.mark.parametrize('width', [16, 64])
@pytest.mark.parametrize('options,message', [
    ({'attributes': '"denormal-fp-math"="ieee,dynamic"'}, 'dynamic input denormal mode'),
    ({'attributes': '"denormal-fp-math"="dynamic,ieee"'}, 'dynamic output denormal mode'),
    ({'attributes': 'strictfp'}, 'strictfp'),
    ({'call': 'strictfp'}, 'strictfp'),
])
def test_canonicalize_rejects_unmodeled_environments(options, message, width):
    with pytest.raises(LLVMError, match=message):
        compile_ir(canonicalize_ir(width, **options), optimize=True)


def test_actual_clang_canonicalize_bits(tmp_path):
    clang = shutil.which('clang')
    if not clang:
        pytest.skip('Clang is required to compile the C example')
    ir = subprocess.run(
        [clang, '-O1', '-S', '-emit-llvm', str(HERE / 'examples/floating-canonicalize.c'), '-o', '-'],
        capture_output=True, check=True, text=True,
    ).stdout
    with font(tmp_path, ir, function='floating_canonicalize') as machine:
        assert machine.invoke(0xff800001) == 0xffc00001
        assert machine.invoke(0x80000000) == 0x80000000


def test_clang_canonicalize_bitcode_reproduces_font(tmp_path):
    path = HERE / 'examples/clang-floating-canonicalize.bc'
    bundled = HERE / 'fonts/clang_floating_canonicalize.ttf'
    with font(tmp_path, path, function='floating_canonicalize', **demo_options(path.with_suffix('.ll').name)) as machine:
        assert (tmp_path / 'test.ttf').read_bytes() == bundled.read_bytes()
        manifest = json.loads(bundled.with_suffix('.json').read_text())
        assert machine.manifest == {**manifest, 'llvm_version': list(llvm.llvm_version_info)}
        assert machine.invoke(1) == 1
