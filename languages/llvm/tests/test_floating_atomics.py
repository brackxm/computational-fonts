# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Floating atomic read-modify-write, memory ordering, and exception flags."""

import ctypes
import shutil
import struct
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_constrained_directed_arithmetic import reference as arithmetic
from test_floating_integer import FLOATS, float_bits
from test_floating_minmax import reference as extrema
from test_llvm import HERE, LLVMError, WasmTrap, compile_ir, evaluate, font
from llvmfont.compiler import parse


EXTREMA = {'fmin': 'minnum', 'fmax': 'maxnum', 'fminimum': 'minimum', 'fmaximum': 'maximum',
           'fminimumnum': 'minimumnum', 'fmaximumnum': 'maximumnum'}
OPERATIONS = ('xchg', 'fadd', 'fsub', 'fmin', 'fmax')


def atomic_bitcode(source):
    with parse(source) as module:
        return module.as_bitcode()


def atomic_ir(operation, width, *, lanes=0, attributes='', alignment=None):
    floating = FLOATS[width][0]
    integer = f'i{width}'
    if lanes:
        floating, integer = f'<{lanes} x {floating}>', f'<{lanes} x {integer}>'
    paired = f'{{{integer},{integer}}}'
    size = (lanes or 1) * width // 8
    if alignment is None:
        alignment = size
    return f'''
    @cell = global {floating} zeroinitializer,align {size}
    define {paired} @compute({integer} %left,{integer} %right) {attributes} {{
        %a = bitcast {integer} %left to {floating}
        %b = bitcast {integer} %right to {floating}
        store atomic {floating} %a,ptr @cell release,align {size}
        %old = atomicrmw {operation} ptr @cell,{floating} %b syncscope("singlethread") acq_rel,align {alignment}
        %now = load atomic {floating},ptr @cell acquire,align {size}
        %old_bits = bitcast {floating} %old to {integer}
        %now_bits = bitcast {floating} %now to {integer}
        %r0 = insertvalue {paired} poison,{integer} %old_bits,0
        %r = insertvalue {paired} %r0,{integer} %now_bits,1
        ret {paired} %r
    }}'''


def reference(operation, left, right, width):
    if operation == 'xchg':
        return right
    if operation in EXTREMA:
        return extrema(EXTREMA[operation], left, right, width)
    return arithmetic(operation, left, right, width, 'tonearest')


def interesting_words(width):
    inf = float_bits(float('inf'), width)
    sign = 1 << (width - 1)
    return (0, sign, 1, sign | 1, inf, sign | inf, inf | 1, float_bits(float('nan'), width),
            float_bits(1.5, width), float_bits(-7.0, width), inf - 1)


@pytest.mark.parametrize('operation', (*OPERATIONS, 'fminimum', 'fmaximum', 'fminimumnum', 'fmaximumnum'))
@pytest.mark.parametrize('width', [16, 32, 64])
def test_floating_atomic_rmw_returns_raw_old_value_and_updates_memory(operation, width):
    source = atomic_ir(operation, width)
    program = compile_ir(atomic_bitcode(source) if width != 32 else source, optimize=True)
    assert program.metadata['atomic_memory_model'] == 'single-thread-per-shape'
    for left in interesting_words(width):
        for right in interesting_words(width):
            assert evaluate(program, (left, right)) == ((left, reference(operation, left, right, width)), set())


@pytest.mark.parametrize('operation,width,lanes', [
    ('fadd', 16, 8), ('fsub', 32, 2), ('fmin', 64, 2), ('fmax', 16, 16),
    ('fminimum', 16, 4), ('fmaximum', 64, 2), ('fminimumnum', 32, 2), ('fmaximumnum', 64, 2),
])
def test_fixed_vector_atomic_rmw_updates_every_lane(operation, width, lanes):
    program = compile_ir(atomic_bitcode(atomic_ir(operation, width, lanes=lanes)), optimize=True)
    values = interesting_words(width)
    for start in range(len(values)):
        left = tuple(values[(start + i) % len(values)] for i in range(lanes))
        right = tuple(values[(start + 3 * i + 1) % len(values)] for i in range(lanes))
        expected = tuple(reference(operation, a, b, width) for a, b in zip(left, right))
        assert evaluate(program, left + right) == (left + expected, set())


@pytest.mark.parametrize('as_bitcode', [False, True])
def test_ordinary_and_ieee_atomic_extrema_are_distinct(as_bitcode):
    source = '''
    source_filename = "atomicrmw fmaximum"
    @ordinary = global half 0xH7E00, align 2
    @ieee = global half 0xH7E00, align 2
    define internal void @update(half %value) {
        %old = atomicrmw fmax ptr @ordinary, half %value monotonic, align 2
        ret void
    }
    define {i16,i16} @compute(i16 %value) {
        %number = bitcast i16 %value to half
        call void @update(half %number)
        %"atomicrmw fminimum" = atomicrmw ; fmaximum in a comment
            volatile fmaximum ptr @ieee, half %number monotonic, align 2
        %x = load half, ptr @ordinary, align 2
        %y = load half, ptr @ieee, align 2
        %a = bitcast half %x to i16
        %b = bitcast half %y to i16
        %first = insertvalue {i16,i16} poison, i16 %a, 0
        %both = insertvalue {i16,i16} %first, i16 %b, 1
        ret {i16,i16} %both
    }
    '''
    program = compile_ir(atomic_bitcode(source) if as_bitcode else source, function='compute')
    assert evaluate(program, (0x3C00,)) == ((0x3C00, 0x7E00), set())


@pytest.mark.parametrize('format_', ['ll','bc','wrapped'])
def test_llvm23_atomic_number_extrema_fixture_preserves_old_bits_and_strict_flags(format_,tmp_path):
    extension = 'bc' if format_=='wrapped' else format_
    source = (HERE/'examples'/f'atomic-number-extrema.{extension}').read_bytes()
    if format_=='wrapped':
        source = struct.pack('<5I',0x0b17c0de,0,20,len(source),0)+source
    maximum = compile_ir(source,function='maximum',optimize=True)
    assert evaluate(maximum,(0x7c01,0x3c00)) == ((0x7c01,0x3c00),set())
    assert evaluate(maximum,(0x8000,0)) == ((0x8000,0),set())
    with font(tmp_path,source,function='elementwise_minimum',optimize=True) as machine:
        assert machine.invoke(0x7c01,0,0x3c00,0x8000) == (0x7c01,0,0x3c00,0x8000,1)
        assert machine.invoke(0x7e11,0xfc01,0x3c00,0x7e01) == (0x7e11,0xfc01,0x3c00,0x7e00,1)
        assert machine.invoke(0x7e11,0x8000,0x3c00,0) == (0x7e11,0x8000,0x3c00,0x8000,0)


@pytest.mark.parametrize('source,match', [
    (atomic_ir('elementwise fmax',16),'a fixed vector'),
    (atomic_ir('elementwise fmax',16,lanes=2).replace(' acq_rel',' seq_cst'),
     'cannot use seq_cst|cannot be sequentially consistent'),
    (atomic_ir('elementwise fmax',16,lanes=2,alignment=1),'natural alignment'),
])
def test_elementwise_float_atomic_checks_original_instruction_constraints(source,match):
    with pytest.raises(LLVMError,match=match):
        compile_ir(source)


def test_elementwise_strict_float_atomic_tracks_loongarch_cause_per_lane():
    source = '''
    target triple = "loongarch64-unknown-linux-gnu"
    @pair = global <2 x half> <half 0xH7c01,half 1.0>,align 4
    declare i32 @llvm.loongarch.movfcsr2gr(i32 immarg)
    define i32 @compute() strictfp {
      %old = atomicrmw ELEMENTWISE fmaximumnum ptr @pair,<2 x half> <half 1.0,half 2.0> monotonic,align 4
      %status = call i32 @llvm.loongarch.movfcsr2gr(i32 2)
      ret i32 %status
    }
    '''
    whole = compile_ir(source.replace('ELEMENTWISE ',''))
    lanes = compile_ir(atomic_bitcode(source.replace('ELEMENTWISE','elementwise')))
    assert evaluate(whole,()) == ((0x10100000,),set())
    assert evaluate(lanes,()) == ((0x00100000,),set())


def test_atomic_subtraction_preserves_raw_old_value_with_output_denormal_flushing():
    source = atomic_ir('fsub', 16, attributes='"denormal-fp-math"="preserve-sign,ieee"')
    program = compile_ir(source)
    assert evaluate(program, (0x8400, 0x83ff)) == ((0x8400, 0x8000), set())


def test_strict_atomic_exchange_copies_a_signaling_nan_verbatim():
    source = atomic_ir('xchg', 16, attributes='strictfp "denormal-fp-math"="dynamic"')
    program = compile_ir(source)
    assert evaluate(program, (0x0001, 0xfc12)) == ((0x0001, 0xfc12), set())


@pytest.mark.parametrize('attributes,message', [
    ('"denormal-fp-math"="dynamic,ieee"', 'dynamic output denormal mode'),
    ('"denormal-fp-math"="ieee,dynamic"', 'dynamic input denormal mode'),
    ('strictfp "denormal-fp-math"="preserve-sign,ieee"', 'require IEEE output denormals'),
])
def test_floating_atomic_rmw_rejects_unmodeled_denormal_modes(attributes, message):
    with pytest.raises(LLVMError, match=message):
        compile_ir(atomic_ir('fadd', 16, attributes=attributes), optimize=True)


def test_fixed_vector_atomic_rmw_enforces_alignment_of_full_value(tmp_path):
    with pytest.raises(LLVMError, match='natural alignment'):
        compile_ir(atomic_ir('fadd', 16, lanes=4, alignment=2), optimize=True)
    source = '''
    @cell = global [16 x i8] zeroinitializer,align 8
    define i8 @compute(i64 %offset,i1 %run) {
        br i1 %run,label %rmw,label %skip
    rmw:
        %pointer = getelementptr i8,ptr @cell,i64 %offset
        %old = atomicrmw volatile fadd ptr %pointer,<4 x half> zeroinitializer monotonic,align 8
        ret i8 7
    skip:
        ret i8 9
    }'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0, 1) == machine.invoke(8, 1) == 7
        for offset in (1, 2, 16):
            assert machine.invoke(offset, 0) == 9
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(offset, 1)


def test_poison_in_one_floating_atomic_lane_is_checked_only_when_executed(tmp_path):
    source = '''
    @cell = global <2 x half> <half 0.0,half poison>,align 4
    define i8 @compute(i1 %run) {
        br i1 %run,label %rmw,label %skip
    rmw:
        %old = atomicrmw fmax ptr @cell,<2 x half> zeroinitializer monotonic,align 4
        ret i8 7
    skip:
        ret i8 9
    }'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0) == 9
        with pytest.raises(WasmTrap, match='unsupported_poison_atomic'):
            machine.invoke(1)


def test_strict_vector_atomic_rmw_accumulates_flags_only_on_taken_branch(tmp_path):
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    @cell = global <4 x half> zeroinitializer,align 8
    declare void @llvm.set.rounding(i32)
    declare i32 @fetestexcept(i32)
    define {<4 x i16>,i32} @compute(<4 x i16> %left,<4 x i16> %right,i1 %run,i32 %rounding) strictfp {
        call void @llvm.set.rounding(i32 %rounding)
        %a = bitcast <4 x i16> %left to <4 x half>
        %b = bitcast <4 x i16> %right to <4 x half>
        store <4 x half> %a,ptr @cell,align 8
        br i1 %run,label %rmw,label %read
    rmw:
        %unused = atomicrmw fadd ptr @cell,<4 x half> %b acq_rel,align 8
        br label %read
    read:
        %now = load <4 x half>,ptr @cell,align 8
        %bits = bitcast <4 x half> %now to <4 x i16>
        %flags = call i32 @fetestexcept(i32 -1)
        %values = insertvalue {<4 x i16>,i32} poison,<4 x i16> %bits,0
        %result = insertvalue {<4 x i16>,i32} %values,i32 %flags,1
        ret {<4 x i16>,i32} %result
    }'''
    left = (0x7c00, 0x3c00, 0x7bff, 0xbc00)
    right = (0xfc00, 0x1000, 0x7bff, 0x3c00)
    with font(tmp_path, bitcode(source), optimize=True) as machine:
        for mode, expected in enumerate((
            (0x7e00, 0x3c00, 0x7bff, 0, 41),
            (0x7e00, 0x3c00, 0x7c00, 0, 41),
            (0x7e00, 0x3c01, 0x7c00, 0, 41),
            (0x7e00, 0x3c00, 0x7bff, 0x8000, 41),
            (0x7e00, 0x3c01, 0x7c00, 0, 41),
        )):
            assert machine.invoke(*(left + right), 0, mode) == (*left, 0)
            assert machine.invoke(*(left + right), 1, mode) == expected


def test_strict_clang_atomic_float_updates_match_native_rounding_and_status(tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    source = '''
    #include <fenv.h>
    #pragma STDC FENV_ACCESS ON
    static volatile _Atomic(float) cell;
    unsigned long long compute(unsigned left, unsigned right, int mode, unsigned op) {
        int original = fegetround();
        fexcept_t saved;
        fegetexceptflag(&saved, FE_ALL_EXCEPT);
        fesetround(mode);
        feclearexcept(FE_ALL_EXCEPT);
        __c11_atomic_store(&cell, __builtin_bit_cast(float, left), __ATOMIC_RELEASE);
        float value = __builtin_bit_cast(float, right);
        switch (op) {
        case 0: __c11_atomic_fetch_add(&cell, value, __ATOMIC_ACQ_REL); break;
        case 1: __c11_atomic_fetch_sub(&cell, value, __ATOMIC_ACQ_REL); break;
        case 2: __c11_atomic_fetch_min(&cell, value, __ATOMIC_ACQ_REL); break;
        default: __c11_atomic_fetch_max(&cell, value, __ATOMIC_ACQ_REL); break;
        }
        unsigned flags = fetestexcept(FE_ALL_EXCEPT);
        float result = __c11_atomic_load(&cell, __ATOMIC_ACQUIRE);
        fesetround(original);
        fesetexceptflag(&saved, FE_ALL_EXCEPT);
        return ((unsigned long long)flags << 32) | __builtin_bit_cast(unsigned, result);
    }
    '''
    options = [clang, '-O1', '-x', 'c', '-']
    frontend = subprocess.run(options + ['-S', '-emit-llvm', '-o', '-'], input=source, text=True, capture_output=True)
    if frontend.returncode and ('file not found' in frontend.stderr or 'atomic' in frontend.stderr):
        pytest.skip(f'Clang with floating atomics and fenv unavailable: {frontend.stderr.strip()}')
    assert frontend.returncode == 0, frontend.stderr
    ir = frontend.stdout
    with llvm.parse_assembly(ir) as module:
        triple = llvm.get_triple_parts(module.triple)
    if (triple.Arch, triple.OS, triple.Env) != ('x86_64', 'linux', 'gnu'):
        pytest.skip('native x86-64 glibc status ABI required')
    for operation in OPERATIONS[1:]:
        assert f'atomicrmw volatile {operation}' in ir
    library = tmp_path / 'atomic.so'
    subprocess.run(options + ['-shared', '-fPIC', '-lm', '-o', str(library)],
                   input=source, text=True, capture_output=True, check=True)
    native = ctypes.CDLL(str(library)).compute
    native.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
    native.restype = ctypes.c_uint64

    with font(tmp_path, bitcode(ir), optimize=True) as machine:
        assert machine.manifest['floating_exception_status'] == 'ieee-sticky-masked-v1'
        for mode in (0, 0x400, 0x800, 0xc00):
            for operation in range(4):
                for left, right in ((0x3f800000, 0x33800000), (0x80000000, 0), (0x7f7fffff, 0x7f7fffff),
                                    (0x7f800001, 0x3f800000), (0x7fc00001, 0x3f800000)):
                    result = native(left, right, mode, operation)
                    actual = machine.invoke(left, right, mode, operation)
                    flags, bits = result >> 32, result & 0xffffffff
                    actual_bits = actual & 0xffffffff
                    assert actual >> 32 == flags, (mode, operation, left, right)
                    if operation >= 2 and ((left | right) & 0x7fffffff) == 0:
                        # The extrema may choose either sign when the zero inputs compare equal.
                        assert actual_bits & 0x7fffffff == 0
                        continue
                    if (bits & 0x7fffffff) > 0x7f800000:
                        bits = 0x7fc00000
                    assert actual_bits == bits, (mode, operation, left, right)


@pytest.mark.parametrize('wrapped', [False, True])
def test_strict_ieee_extrema_from_clang22_bitcode(wrapped, tmp_path):
    clang = shutil.which('clang')
    if clang is None:
        pytest.skip('Clang unavailable')
    source = '''
    target triple = "x86_64-unknown-linux-gnu"
    @cell = global float 0.0,align 4
    declare i32 @fegetexceptflag(ptr,i32)
    declare i32 @fesetexceptflag(ptr,i32)
    declare i32 @feclearexcept(i32)
    declare i32 @fetestexcept(i32)
    define i64 @compute(i32 %left,i32 %right,i1 %max) strictfp {
        %saved = alloca i16,align 2
        call i32 @fegetexceptflag(ptr %saved,i32 61)
        call i32 @feclearexcept(i32 61)
        br label %initialize
    maximum:
        %old_max = atomicrmw volatile fmaximum ptr %pointer,float %b acq_rel,align 4
        br label %read
    minimum:
        %old_min = atomicrmw volatile fminimum ptr %pointer,float %b acq_rel,align 4
        br label %read
    read:
        %value = load atomic float,ptr @cell acquire,align 4
        %flags = call i32 @fetestexcept(i32 61)
        call i32 @fesetexceptflag(ptr %saved,i32 61)
        %raw = bitcast float %value to i32
        %bits = zext i32 %raw to i64
        %extended = zext i32 %flags to i64
        %high = shl i64 %extended,32
        %packed = or i64 %bits,%high
        ret i64 %packed
    initialize:
        %a = bitcast i32 %left to float
        %b = bitcast i32 %right to float
        %pointer = getelementptr float,ptr @cell,i64 0
        store atomic float %a,ptr %pointer release,align 4
        br i1 %max,label %maximum,label %minimum
    }'''
    bitcode_path = tmp_path / 'extrema.bc'
    options = [clang, '--target=x86_64-unknown-linux-gnu', '-x', 'ir', '-']
    compiled = subprocess.run(options + ['-c', '-emit-llvm', '-o', str(bitcode_path)],
                              input=source, text=True, capture_output=True)
    if compiled.returncode and 'expected binary operation' in compiled.stderr:
        pytest.skip('Clang LLVM reader lacks the new atomic extrema')
    assert compiled.returncode == 0, compiled.stderr
    if wrapped:
        data = bitcode_path.read_bytes()
        bitcode_path.write_bytes(struct.pack('<IIIII', 0x0B17C0DE, 0, 20, len(data), 0) + data)

    native = None
    triple = llvm.get_triple_parts(llvm.get_default_triple())
    if (triple.Arch, triple.OS, triple.Env) == ('x86_64', 'linux', 'gnu'):
        libm = ctypes.CDLL('libm.so.6')
        if hasattr(libm, 'fminimumf') and hasattr(libm, 'fmaximumf'):
            # Use libm's IEEE operations as the flag reference. Clang's x86
            # atomic expansion can also raise invalid for quiet NaNs.
            reference_source = '''
            #include <fenv.h>
            extern float fminimumf(float, float), fmaximumf(float, float);
            unsigned long long compute(unsigned left, unsigned right, _Bool max) {
                fexcept_t saved;
                fegetexceptflag(&saved, FE_ALL_EXCEPT);
                feclearexcept(FE_ALL_EXCEPT);
                float a = __builtin_bit_cast(float, left), b = __builtin_bit_cast(float, right);
                float result = max ? fmaximumf(a, b) : fminimumf(a, b);
                unsigned flags = fetestexcept(FE_ALL_EXCEPT);
                fesetexceptflag(&saved, FE_ALL_EXCEPT);
                return ((unsigned long long)flags << 32) | __builtin_bit_cast(unsigned, result);
            }
            '''
            library = tmp_path / 'extrema.so'
            subprocess.run([clang, '-x', 'c', '-', '-shared', '-fPIC', '-fno-builtin', '-lm', '-o', str(library)],
                           input=reference_source, text=True, capture_output=True, check=True)
            native = ctypes.CDLL(str(library)).compute
            native.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_bool]
            native.restype = ctypes.c_uint64
    with font(tmp_path, bitcode_path, optimize=True) as machine:
        assert machine.manifest['floating_exception_status'] == 'ieee-sticky-masked-v1'
        for maximum, operation in ((0, 'minimum'), (1, 'maximum')):
            for a, b, invalid in ((0x7fc00001, 0x3f800000, 0), (0x3f800000, 0xff800001, 1),
                                  (0x7f800001, 0x7fc00001, 1), (0x80000000, 0, 0),
                                  (0xc0000000, 0x3f800000, 0)):
                expected = (invalid << 32) | extrema(operation, a, b, 32)
                assert machine.invoke(a, b, maximum) == expected
                if native is not None:
                    result = native(a, b, maximum)
                    if (result & 0x7fffffff) > 0x7f800000:
                        result = (result & ~0xffffffff) | 0x7fc00000
                    assert result == expected, (operation, a, b)
