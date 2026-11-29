# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exercise mixed constrained binary16 IR emitted by Clang."""

import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_floating_integer import float_bits
from test_llvm import font


@pytest.mark.parametrize("level", [0, 1])
def test_clang_constrained_half_comparison_conversion_and_rounding(level, tmp_path):
    clang = shutil.which("clang")
    if clang is None:
        pytest.skip("Clang unavailable")

    frontend = subprocess.run(
        [
            clang, "--target=x86_64-unknown-linux-gnu", "-mavx512fp16", f"-O{level}",
            "-frounding-math", "-ffp-exception-behavior=ignore", "-x", "c",
            "-S", "-emit-llvm", "-o", "-", "-",
        ],
        input="""unsigned compute(_Float16 a, _Float16 b, signed char i) {
            _Float16 low = __builtin_floorf16(a);
            _Float16 converted = (_Float16)i;
            int integer = (int)b;
            return (low < converted ? 0x80000000u : 0u) ^ (unsigned)integer;
        }""",
        capture_output=True,
        text=True,
    )
    if frontend.returncode:
        pytest.skip(f"Clang with x86 binary16 support unavailable: {frontend.stderr.strip()}")

    source = frontend.stdout
    prefix = "llvm.experimental.constrained."
    intrinsics = {prefix + overload for overload in (
        "fcmps.f16", "floor.f16", "fptosi.i32.f16", "sitofp.f16.i8",
    )}
    assert "round.dynamic" in source
    with font(tmp_path, bitcode(source) if level else source, float_entry=True, optimize=True) as machine:
        assert set(machine.manifest["floating_bit_intrinsics"]) == intrinsics
        for left, right, integer, result in (
            (-0.25, -1.75, 0, 0x7fffffff),
            (1.75, 7.75, 1, 7),
            (1.75, 7.75, 2, 0x80000007),
            (128.0, -128.75, 127, 0xffffff80),
            (-127.25, 0.0, -127, 0x80000000),
            (-128.0, 65504.0, -128, 65504),
            (float("nan"), 4.75, 127, 4),
            (-2**-24, -0.0, 0, 0x80000000),
        ):
            assert machine.invoke(float_bits(left, 16), float_bits(right, 16), integer & 0xff) == result


def test_constrained_half_closed_fp_proofs_compose(tmp_path):
    source = '''
    declare half @llvm.experimental.constrained.sitofp.f16.i8(i8, metadata, metadata)
    declare i8 @llvm.experimental.constrained.lrint.i8.f16(half, metadata, metadata)
    declare i1 @llvm.experimental.constrained.fcmp.f16(half, half, metadata, metadata)
    define i16 @compute(i8 %integer, i16 %bits) strictfp "denormal-fp-math"="dynamic" {
      %converted = call half @llvm.experimental.constrained.sitofp.f16.i8(i8 %integer,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %rounded = call i8 @llvm.experimental.constrained.lrint.i8.f16(half %converted,
          metadata !"round.dynamic", metadata !"fpexcept.maytrap") strictfp
      %value = bitcast i16 %bits to half
      %less = call i1 @llvm.experimental.constrained.fcmp.f16(half %value, half 0xH3C00,
          metadata !"olt", metadata !"fpexcept.ignore") strictfp
      %low = zext i8 %rounded to i16
      %high = zext i1 %less to i16
      %flag = shl i16 %high, 8
      %result = or i16 %flag, %low
      ret i16 %result
    }
    '''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(0x80, 0x8001) == 0x180
        assert machine.invoke(0x7F, 0x0001) == 0x17F
        assert machine.invoke(0xFF, 0x3C00) == 0x0FF
        assert machine.invoke(0x81, 0x7C01) == 0x081
