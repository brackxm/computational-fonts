# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exercise mixed constrained binary16 IR emitted by Clang."""

import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_floating_integer import float_bits
from test_llvm import LLVMError, compile_ir, font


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


@pytest.mark.parametrize("level", [0, 1])
def test_clang_constrained_half_rint_uses_rounding_state_and_reports_flags(level, tmp_path):
    clang = shutil.which("clang")
    if clang is None:
        pytest.skip("Clang unavailable")

    frontend = subprocess.run(
        [
            clang, "--target=x86_64-unknown-linux-gnu", "-mavx512fp16", f"-O{level}",
            "-fno-math-errno", "-x", "c", "-S", "-emit-llvm", "-o", "-", "-",
        ],
        input="""#include <fenv.h>
        #pragma STDC FENV_ACCESS ON
        unsigned compute(unsigned short bits, int mode) {
            feclearexcept(FE_ALL_EXCEPT);
            fesetround(mode);
            _Float16 rounded = __builtin_rintf16(__builtin_bit_cast(_Float16, bits));
            unsigned flags = fetestexcept(FE_ALL_EXCEPT);
            return (flags << 16) | __builtin_bit_cast(unsigned short, rounded);
        }""",
        capture_output=True,
        text=True,
    )
    if frontend.returncode:
        pytest.skip(f"Clang with binary16 rint and fenv unavailable: {frontend.stderr.strip()}")

    source = frontend.stdout
    assert 'metadata !"round.dynamic", metadata !"fpexcept.strict"' in source
    with font(tmp_path, bitcode(source) if level else source, optimize=True) as machine:
        assert machine.manifest["floating_bit_intrinsics"] == ["llvm.experimental.constrained.rint.f16"]
        for raw, mode, rounded, flags in (
            (0x3800, 0x000, 0x0000, 32),  # +0.5 ties to even zero.
            (0x3800, 0x800, 0x3c00, 32),  # Upward rounds +0.5 to +1.
            (0xb800, 0xc00, 0x8000, 32),  # Toward zero preserves the sign.
            (0x8001, 0x400, 0xbc00, 32),  # Downward rounds a tiny negative to -1.
            (0x8000, 0x800, 0x8000, 0),
            (0x4000, 0x400, 0x4000, 0),
            (0x7c01, 0x000, 0x7e00, 1),
            (0x7e00, 0x000, 0x7e00, 0),
        ):
            assert machine.invoke(raw, mode) == (flags << 16) | rounded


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


@pytest.mark.parametrize("as_bitcode", [False, True])
def test_constrained_half_range_and_lane_proofs_compose(as_bitcode, tmp_path):
    source = '''
    declare half @llvm.experimental.constrained.sitofp.f16.i32(i32, metadata, metadata)
    declare half @llvm.experimental.constrained.rint.f16(half, metadata, metadata)
    declare i1 @llvm.experimental.constrained.fcmp.f16(half, half, metadata, metadata)
    declare i16 @llvm.experimental.constrained.fptosi.i16.f16(half, metadata)
    define i16 @compute(i32 range(i32 -2048, 2049) %integer, i16 %bits)
        strictfp "denormal-fp-math"="ieee,dynamic" {
      %converted = call half @llvm.experimental.constrained.sitofp.f16.i32(i32 %integer,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %unrelated = bitcast i16 %bits to half
      %v0 = insertelement <2 x half> poison, half %unrelated, i32 0
      %v1 = insertelement <2 x half> %v0, half %converted, i32 1
      %lane = extractelement <2 x half> %v1, i32 1
      %rounded = call half @llvm.experimental.constrained.rint.f16(half %lane,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %less = call i1 @llvm.experimental.constrained.fcmp.f16(half %rounded, half 0xH0000,
          metadata !"olt", metadata !"fpexcept.ignore") strictfp
      %selected = select i1 %less, {i16, i16} {i16 -1, i16 0}, {i16, i16} zeroinitializer
      %mask = extractvalue {i16, i16} %selected, 0
      %truncated = call i16 @llvm.experimental.constrained.fptosi.i16.f16(half %rounded,
          metadata !"fpexcept.ignore") strictfp
      %result = xor i16 %mask, %truncated
      ret i16 %result
    }
    '''
    with font(tmp_path, bitcode(source) if as_bitcode else source, optimize=as_bitcode) as machine:
        assert 'floating_exception_status' not in machine.manifest
        assert machine.invoke(2048, 0x7C01) == 2048
        assert machine.invoke(0xFFFFF800, 0x0001) == 2047
        assert machine.invoke(0xFFFFFFFF, 0x8001) == 0
        assert machine.invoke(0, 0x3E00) == 0


@pytest.mark.parametrize("as_bitcode", [False, True])
def test_constrained_half_shift_packed_comparison_and_nsz_rounding(as_bitcode, tmp_path):
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    declare half @llvm.experimental.constrained.uitofp.f16.i16(i16, metadata, metadata)
    declare half @llvm.experimental.constrained.nearbyint.f16(half, metadata, metadata)
    declare <2 x i1> @llvm.experimental.constrained.fcmps.v2f16(<2 x half>, <2 x half>, metadata, metadata)
    declare i32 @fetestexcept(i32)
    define {i16, i1, i16, i32} @compute(i8 %integer, i16 %compare_bits, i16 %round_bits)
        strictfp "denormal-fp-math"="ieee,dynamic" {
      %wide = zext i8 %integer to i16
      %scaled = shl i16 %wide, 5
      %converted = call half @llvm.experimental.constrained.uitofp.f16.i16(i16 %scaled,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %variable = bitcast i16 %compare_bits to half
      %v0 = insertelement <2 x half> poison, half %variable, i32 0
      %v1 = insertelement <2 x half> %v0, half %converted, i32 1
      %compared = call <2 x i1> @llvm.experimental.constrained.fcmps.v2f16(
          <2 x half> %v1, <2 x half> zeroinitializer, metadata !"ogt", metadata !"fpexcept.strict") strictfp
      %packed = bitcast <2 x i1> %compared to i2
      %masked = and i2 %packed, 2
      %kept = icmp ne i2 %masked, 0
      %round_input = bitcast i16 %round_bits to half
      %rounded = call nsz half @llvm.experimental.constrained.nearbyint.f16(half %round_input,
          metadata !"round.towardzero", metadata !"fpexcept.strict") strictfp
      %rounded_bits = bitcast half %rounded to i16
      %rounded_magnitude = and i16 %rounded_bits, 32767
      %converted_bits = bitcast half %converted to i16
      %flags = call i32 @fetestexcept(i32 41) strictfp
      %r0 = insertvalue {i16, i1, i16, i32} poison, i16 %converted_bits, 0
      %r1 = insertvalue {i16, i1, i16, i32} %r0, i1 %kept, 1
      %r2 = insertvalue {i16, i1, i16, i32} %r1, i16 %rounded_magnitude, 2
      %result = insertvalue {i16, i1, i16, i32} %r2, i32 %flags, 3
      ret {i16, i1, i16, i32} %result
    }
    '''
    with font(tmp_path, bitcode(source) if as_bitcode else source, optimize=as_bitcode) as machine:
        assert machine.invoke(255, 0x0001, 0x8001) == (float_bits(8160, 16), 1, 0, 0)
        assert machine.invoke(0, 0x8001, 0xBE00) == (0, 0, 0x3C00, 0)
        # The masked-off lane of fcmps still raises invalid for a quiet NaN.
        assert machine.invoke(1, 0x7E01, 0x4100) == (float_bits(32, 16), 1, 0x4000, 1)


def test_constrained_half_unused_lanes_and_sticky_status_compose(tmp_path):
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    declare void @llvm.set.rounding(i32)
    declare i32 @fetestexcept(i32)
    declare half @llvm.experimental.constrained.rint.f16(half, metadata, metadata)
    declare <2 x half> @llvm.experimental.constrained.nearbyint.v2f16(<2 x half>, metadata, metadata)
    declare <2 x i1> @llvm.experimental.constrained.fcmps.v2f16(<2 x half>, <2 x half>, metadata, metadata)
    declare i16 @llvm.experimental.constrained.fptosi.i16.f16(half, metadata)
    define {i16, i1, i16, i32} @compute(i16 %round_bits, i16 %compare_bits, i16 %cast_bits, i1 %negative)
        strictfp "denormal-fp-math"="ieee,dynamic" {
      call void @llvm.set.rounding(i32 2) strictfp
      %round_input = bitcast i16 %round_bits to half
      %known_normal = select i1 %negative, half 0xHBE00, half 0xH3E00
      %round0 = insertelement <2 x half> poison, half %round_input, i32 0
      %round1 = insertelement <2 x half> %round0, half %known_normal, i32 1
      %rounded = call <2 x half> @llvm.experimental.constrained.nearbyint.v2f16(<2 x half> %round1,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %round_swapped = shufflevector <2 x half> %rounded, <2 x half> poison, <2 x i32> <i32 1, i32 0>
      %kept_round = extractelement <2 x half> %round_swapped, i32 0
      %compare_input = bitcast i16 %compare_bits to half
      %compare0 = insertelement <2 x half> poison, half %compare_input, i32 0
      %compare1 = insertelement <2 x half> %compare0, half %kept_round, i32 1
      %compared = call <2 x i1> @llvm.experimental.constrained.fcmps.v2f16(
          <2 x half> %compare1, <2 x half> <half 0.0, half 2.0>, metadata !"oeq", metadata !"fpexcept.strict") strictfp
      %compare_swapped = shufflevector <2 x i1> %compared, <2 x i1> poison, <2 x i32> <i32 1, i32 0>
      %kept_compare = extractelement <2 x i1> %compare_swapped, i32 0
      %seed_inexact = call half @llvm.experimental.constrained.rint.f16(half 0xH3800,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %cast_input = bitcast i16 %cast_bits to half
      %cast = call i16 @llvm.experimental.constrained.fptosi.i16.f16(half %cast_input,
          metadata !"fpexcept.strict") strictfp
      %flags = call i32 @fetestexcept(i32 33) strictfp
      %round_result = bitcast half %kept_round to i16
      %r0 = insertvalue {i16, i1, i16, i32} poison, i16 %round_result, 0
      %r1 = insertvalue {i16, i1, i16, i32} %r0, i1 %kept_compare, 1
      %r2 = insertvalue {i16, i1, i16, i32} %r1, i16 %cast, 2
      %result = insertvalue {i16, i1, i16, i32} %r2, i32 %flags, 3
      ret {i16, i1, i16, i32} %result
    }
    '''
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        assert machine.invoke(0x0001, 0x0001, 0x8001, 0) == (0x4000, 1, 0, 32)
        assert machine.invoke(0x8001, 0x8001, 0x0001, 1) == (0xBC00, 0, 0, 32)
        assert machine.invoke(0x7C01, 0x0001, 0x3E00, 0) == (0x4000, 1, 1, 33)
        assert machine.invoke(0x7E01, 0x7E01, 0xBE00, 1) == (0xBC00, 0, 0xFFFF, 33)


def test_strict_half_mode_independent_denormals_compose(tmp_path):
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fesetround(i32)
    declare i32 @fetestexcept(i32)
    declare half @llvm.experimental.constrained.rint.f16(half, metadata, metadata)
    declare half @llvm.experimental.constrained.sitofp.f16.i32(i32, metadata, metadata)
    declare i1 @llvm.experimental.constrained.fcmps.f16(half, half, metadata, metadata)
    declare i16 @llvm.experimental.constrained.fptosi.i16.f16(half, metadata)
    define {i16, i1, i16, i32} @compute(half nofpclass(sub) %input, i32 %integer, i32 %mode)
        strictfp "denormal-fp-math"="dynamic" {
      call i32 @fesetround(i32 %mode) strictfp
      %rounded = call half @llvm.experimental.constrained.rint.f16(half %input,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %converted = call half @llvm.experimental.constrained.sitofp.f16.i32(i32 %integer,
          metadata !"round.dynamic", metadata !"fpexcept.strict") strictfp
      %greater = call i1 @llvm.experimental.constrained.fcmps.f16(half %converted, half %rounded,
          metadata !"ogt", metadata !"fpexcept.strict") strictfp
      %truncated = call i16 @llvm.experimental.constrained.fptosi.i16.f16(half %input,
          metadata !"fpexcept.strict") strictfp
      %flags = call i32 @fetestexcept(i32 33) strictfp
      %bits = bitcast half %rounded to i16
      %r0 = insertvalue {i16, i1, i16, i32} poison, i16 %bits, 0
      %r1 = insertvalue {i16, i1, i16, i32} %r0, i1 %greater, 1
      %r2 = insertvalue {i16, i1, i16, i32} %r1, i16 %truncated, 2
      %result = insertvalue {i16, i1, i16, i32} %r2, i32 %flags, 3
      ret {i16, i1, i16, i32} %result
    }
    '''
    with font(tmp_path, bitcode(source), float_entry=True, optimize=True) as machine:
        assert machine.invoke(0x6800, 2048, 0) == (0x6800, 0, 2048, 0)
        assert machine.invoke(0x6800, 2049, 0) == (0x6800, 0, 2048, 32)
        assert machine.invoke(0x6800, 2049, 0x800) == (0x6800, 1, 2048, 32)
        assert machine.invoke(0xBE00, 0, 0x400) == (0xC000, 1, 0xFFFF, 32)


@pytest.mark.parametrize("as_bitcode", [False, True])
def test_half_dynamic_denormal_proofs_compose_after_branch_merge(as_bitcode, tmp_path):
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    declare i1 @llvm.is.fpclass.f16(half, i32)
    declare void @llvm.set.rounding(i32)
    declare i32 @fetestexcept(i32)
    declare i1 @llvm.experimental.constrained.fcmp.f16(half, half, metadata, metadata)
    declare i16 @llvm.experimental.constrained.fptosi.i16.f16(half, metadata)
    declare i16 @llvm.experimental.constrained.lrint.i16.f16(half, metadata, metadata)
    define {i1, i16, i16, i32} @compute(i16 %bits, i16 %round_bits, i1 %choose)
        strictfp "denormal-fp-math"="dynamic,dynamic" {
    entry:
      %value = bitcast i16 %bits to half
      br i1 %choose, label %left, label %right
    left:
      %subnormal = call i1 @llvm.is.fpclass.f16(half %value, i32 144)
      br i1 %subnormal, label %skip, label %join
    right:
      %subnormal_or_infinite = call i1 @llvm.is.fpclass.f16(half %value, i32 660)
      br i1 %subnormal_or_infinite, label %skip, label %join
    join:
      %less = call i1 @llvm.experimental.constrained.fcmp.f16(half %value, half 0xH0000,
          metadata !"olt", metadata !"fpexcept.strict") strictfp
      %integer = call i16 @llvm.experimental.constrained.fptosi.i16.f16(half %value,
          metadata !"fpexcept.strict") strictfp
      call void @llvm.set.rounding(i32 0)
      %round_input = bitcast i16 %round_bits to half
      %rounded = call i16 @llvm.experimental.constrained.lrint.i16.f16(half %round_input,
          metadata !"round.dynamic", metadata !"fpexcept.ignore") strictfp
      %flags = call i32 @fetestexcept(i32 33) strictfp
      %r0 = insertvalue {i1, i16, i16, i32} poison, i1 %less, 0
      %r1 = insertvalue {i1, i16, i16, i32} %r0, i16 %integer, 1
      %r2 = insertvalue {i1, i16, i16, i32} %r1, i16 %rounded, 2
      %result = insertvalue {i1, i16, i16, i32} %r2, i32 %flags, 3
      ret {i1, i16, i16, i32} %result
    skip:
      ret {i1, i16, i16, i32} {i1 false, i16 0, i16 0, i32 -1}
    }
    '''
    with font(tmp_path, bitcode(source) if as_bitcode else source, optimize=as_bitcode) as machine:
        for choose in (0, 1):
            assert machine.invoke(0xBE00, 0x0001, choose) == (1, 0xFFFF, 0, 32)
            assert machine.invoke(0x3C00, 0x8001, choose) == (0, 1, 0, 0)
            assert machine.invoke(0x8000, 0xBE00, choose) == (0, 0, 0xFFFF, 0)
            assert machine.invoke(0x8001, 0x4000, choose) == (0, 0, 0, 0xFFFFFFFF)
            assert machine.invoke(0x0001, 0x4000, choose) == (0, 0, 0, 0xFFFFFFFF)


@pytest.mark.parametrize("as_bitcode", [False, True])
def test_constrained_half_class_facts_survive_control_flow_and_vector_lanes(as_bitcode, tmp_path):
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    declare i32 @fetestexcept(i32)
    declare half @llvm.experimental.constrained.floor.f16(half, metadata)
    declare i16 @llvm.experimental.constrained.fptosi.i16.f16(half, metadata)
    declare i1 @llvm.experimental.constrained.fcmps.f16(half, half, metadata, metadata)
    define {i16, i16, i1, i32} @compute(half nofpclass(sub) %a, half nofpclass(sub) %b,
        i16 %other_bits, i1 %branch, i1 %choose) strictfp "denormal-fp-math"="dynamic,dynamic" {
    entry:
      %other = bitcast i16 %other_bits to half
      %unrelated = insertelement <2 x half> <half 0xH8001, half poison>, half %other, i32 1
      br i1 %branch, label %left, label %right
    left:
      %selected = select i1 %choose, half %a, half 0xHB800
      br label %join
    right:
      br label %join
    join:
      %value = phi half [ %selected, %left ], [ %b, %right ]
      %vector = insertelement <2 x half> %unrelated, half %value, i32 0
      %swapped = shufflevector <2 x half> %unrelated, <2 x half> %vector, <2 x i32> <i32 1, i32 2>
      %lane = extractelement <2 x half> %swapped, i32 1
      %floor = call half @llvm.experimental.constrained.floor.f16(half %lane,
          metadata !"fpexcept.strict") strictfp
      %cast = call i16 @llvm.experimental.constrained.fptosi.i16.f16(half %lane,
          metadata !"fpexcept.strict") strictfp
      %less = call i1 @llvm.experimental.constrained.fcmps.f16(half %lane, half 0xH0000,
          metadata !"olt", metadata !"fpexcept.strict") strictfp
      %bits = bitcast half %floor to i16
      %flags = call i32 @fetestexcept(i32 33) strictfp
      %r0 = insertvalue {i16, i16, i1, i32} poison, i16 %bits, 0
      %r1 = insertvalue {i16, i16, i1, i32} %r0, i16 %cast, 1
      %r2 = insertvalue {i16, i16, i1, i32} %r1, i1 %less, 2
      %r3 = insertvalue {i16, i16, i1, i32} %r2, i32 %flags, 3
      ret {i16, i16, i1, i32} %r3
    }
    '''
    with font(tmp_path, bitcode(source) if as_bitcode else source, float_entry=True, optimize=as_bitcode) as machine:
        assert machine.invoke(0x3E00, 0xC200, 0x8001, 1, 1) == (0x3C00, 1, 0, 32)
        assert machine.invoke(0x3E00, 0xC200, 0x7C01, 1, 0) == (0xBC00, 0, 1, 32)
        assert machine.invoke(0x3E00, 0xC200, 0x0001, 0, 1) == (0xC200, 0xFFFD, 1, 0)
        assert machine.invoke(0x0001, 0xC200, 0x7E01, 0, 1) == (0xC200, 0xFFFD, 1, 0)
    unguarded = source.replace("%swapped, i32 1", "%swapped, i32 0")
    with pytest.raises(LLVMError, match="dynamic input denormal mode is unsupported"):
        compile_ir(bitcode(unguarded) if as_bitcode else unguarded, float_entry=True, optimize=as_bitcode)


@pytest.mark.parametrize("level", [0, 1])
@pytest.mark.parametrize(("arch", "fp16_flag", "round_up", "inexact"), [
    ("x86_64", "-mavx512fp16", 0x800, 32),
    ("aarch64", "-march=armv8.2-a+fp16", 0x400000, 16),
])
def test_clang_strict_half_operations_share_status_and_rounding(
    level, arch, fp16_flag, round_up, inexact, tmp_path
):
    clang = shutil.which("clang")
    if clang is None:
        pytest.skip("Clang unavailable")

    # The AArch64 GNU ABI can be exercised without a cross sysroot.
    fenv = "#include <fenv.h>\n" if arch == "x86_64" else """
        #define FE_ALL_EXCEPT 31
        int feclearexcept(int);
        int fetestexcept(int);
        int fesetround(int);
    """
    output_flag = "-c" if level else "-S"
    frontend = subprocess.run(
        [
            clang, f"--target={arch}-unknown-linux-gnu", fp16_flag, f"-O{level}",
            "-fno-math-errno", "-x", "c", output_flag, "-emit-llvm", "-o", "-", "-",
        ],
        input=(fenv + """
        #pragma STDC FENV_ACCESS ON
        unsigned long long compute(unsigned short round_bits, unsigned short compare_bits,
                                   unsigned short cast_bits, int integer, int mode) {
            feclearexcept(FE_ALL_EXCEPT);
            fesetround(mode);
            _Float16 rounded = __builtin_floorf16(__builtin_bit_cast(_Float16, round_bits));
            _Float16 converted = (_Float16)integer;
            int less = __builtin_bit_cast(_Float16, compare_bits) < converted;
            int truncated = (int)__builtin_bit_cast(_Float16, cast_bits);
            unsigned flags = fetestexcept(FE_ALL_EXCEPT);
            unsigned rounded_class = __builtin_bit_cast(unsigned short, rounded) & 0x7e00;
            return ((unsigned long long)flags << 48) | ((unsigned long long)rounded_class << 32)
                | ((unsigned)less << 31) | ((unsigned)truncated & 0xffff);
        }""").encode(),
        capture_output=True,
    )
    if frontend.returncode:
        pytest.skip(f"Clang with GNU {arch} binary16 and fenv unavailable: {frontend.stderr.decode().strip()}")
    source = frontend.stdout if level else frontend.stdout.decode()
    names = {"llvm.experimental.constrained." + name for name in (
        "floor.f16", "sitofp.f16.i32", "fcmps.f16", "fptosi.i32.f16",
    )}
    with font(tmp_path, source, optimize=True) as machine:
        assert set(machine.manifest["floating_bit_intrinsics"]) == names
        # The comparison distinguishes 2049 rounded to 2048 and to 2050.
        # Keep the NaN class and omit its unspecified payload bits.
        for args, (rounded, less, integer, flags) in (
            ((0x4200, 0x6800, 0xC400, 2050, 0), (0x4200, 1, -4, 0)),
            ((0x3E00, 0x6800, 0x3C00, 2049, 0), (0x3C00, 0, 1, inexact)),
            ((0x3E00, 0x6800, 0x3C00, 2049, round_up), (0x3C00, 1, 1, inexact)),
            ((0x4000, 0x7E01, 0xBE00, 0, 0), (0x4000, 0, -1, inexact | 1)),
            ((0x7C01, 0x3C00, 0x8000, 1, 0), (0x7E00, 0, 0, 1)),
            ((0x3E00, 0x3C00, 0x0001, 1, 0), (0x3C00, 0, 0, inexact)),
            ((0x3E00, 0x3C00, 0x3C00, 1, 0), (0x3C00, 0, 1, 0)),
        ):
            expected = (flags << 48) | (rounded << 32) | (less << 31) | (integer & 0xFFFF)
            assert machine.invoke(*args) == expected


@pytest.mark.parametrize("level", [0, 1])
def test_clang_strict_half_to_integer_with_dynamic_input_denormals(level, tmp_path):
    clang = shutil.which("clang")
    if clang is None:
        pytest.skip("Clang unavailable")

    frontend = subprocess.run(
        [
            clang, "--target=x86_64-unknown-linux-gnu", "-mavx512fp16", f"-O{level}",
            "-ffp-model=strict", "-fdenormal-fp-math=dynamic", "-x", "c",
            "-S", "-emit-llvm", "-o", "-", "-",
        ],
        input="""#include <fenv.h>
        #pragma STDC FENV_ACCESS ON
        unsigned compute(unsigned short a, unsigned short b) {
            feclearexcept(FE_ALL_EXCEPT);
            _Float16 first = __builtin_bit_cast(_Float16, (unsigned short)(a | 0x400u));
            _Float16 second = __builtin_bit_cast(_Float16, (unsigned short)(b | 0x400u));
            int si = (int)first;
            unsigned ui = (unsigned)second;
            return ((unsigned)fetestexcept(FE_ALL_EXCEPT) << 24)
                | (((unsigned)si & 255u) << 8) | (ui & 255u);
        }""",
        capture_output=True,
        text=True,
    )
    if frontend.returncode:
        pytest.skip(f"Clang with GNU x86 binary16 and fenv unavailable: {frontend.stderr.strip()}")
    source = frontend.stdout
    assert '"denormal-fp-math"="dynamic,dynamic"' in source
    names = {"llvm.experimental.constrained." + name for name in ("fptosi.i32.f16", "fptoui.i32.f16")}
    with font(tmp_path, bitcode(source) if level else source, optimize=True) as machine:
        assert set(machine.manifest["floating_bit_intrinsics"]) == names
        # The exponent mask turns raw zero and subnormals into small normals.
        assert machine.invoke(0, 1) == 32 << 24
        assert machine.invoke(0xbe00, 0x3e00) == (32 << 24) | (255 << 8) | 1
        assert machine.invoke(0xc400, 0x4400) == (252 << 8) | 4
