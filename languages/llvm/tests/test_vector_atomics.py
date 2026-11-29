# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Fixed-vector atomic loads and stores."""

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_llvm import LLVMError, WasmTrap, compile_ir, font
from test_vectors import native_vector


def roundtrip(element, lanes, width, *, scalar_atomics=False):
    typ, integer = f'<{lanes} x {element}>', f'i{width}'
    alignment = width // 8
    atomic_type = integer if scalar_atomics else typ
    old = '%old_bits' if scalar_atomics else '%old'
    update = '%next' if scalar_atomics else '%update'
    casts = '' if scalar_atomics else f'%old_bits = bitcast {typ} %old to {integer}'
    return f'''
    @object = global {typ} zeroinitializer, align {alignment}
    define {{{integer}, {integer}}} @compute({integer} %initial, {integer} %next) {{
        %value = bitcast {integer} %initial to {typ}
        store {typ} %value, ptr @object, align {alignment}
        {old} = load atomic {atomic_type}, ptr @object acquire, align {alignment}
        %update = bitcast {integer} %next to {typ}
        store atomic {atomic_type} {update}, ptr @object syncscope("singlethread") release, align {alignment}
        %now = load {typ}, ptr @object, align {alignment}
        {casts}
        %new_bits = bitcast {typ} %now to {integer}
        %first = insertvalue {{{integer}, {integer}}} poison, {integer} %old_bits, 0
        %pair = insertvalue {{{integer}, {integer}}} %first, {integer} %new_bits, 1
        ret {{{integer}, {integer}}} %pair
    }}'''


@pytest.mark.parametrize('element,lanes,width,binary', [
    ('i1', 8, 8, False), ('i2', 16, 32, True), ('i4', 16, 64, True), ('i32', 2, 64, False),
    ('half', 4, 64, True), ('float', 2, 64, False), ('double', 2, 128, True),
])
def test_atomic_vector_load_and_store_preserve_the_whole_value(element, lanes, width, binary, tmp_path):
    source = roundtrip(element, lanes, width)
    parts = [0x80000000fc121357, 0x3c007f800001ffff, 0xfff0000000000001, 1]
    if width <= 64:
        parts = [part & ((1 << width) - 1) for part in parts[:2]]
    with font(tmp_path, bitcode(source) if binary else source, optimize=True) as machine:
        assert machine.invoke(*parts) == tuple(parts)
        assert machine.manifest['atomic_memory_model'] == 'single-thread-per-shape'
        if llvm.llvm_version_info < (22,):
            assert machine.manifest['optimization_skipped']['reason']=='vector-atomic-verification'


@pytest.mark.parametrize('element,lanes,width', [('i1', 8, 8), ('i16', 4, 64), ('half', 4, 64)])
def test_atomic_vector_load_and_store_match_native_scalar_atomics(element, lanes, width, tmp_path):
    source = roundtrip(element, lanes, width)
    # Use equivalent scalar atomics for the native comparison. LLVM 22 accepts
    # vector atomics in IR even when the target cannot select the vector form.
    reference = roundtrip(element, lanes, width, scalar_atomics=True)
    mask = (1 << width) - 1
    with native_vector(tmp_path, reference) as native, font(tmp_path, source) as machine:
        for first, second in ((0x42, 0x81), (0xfff0000101234567, 0x80007f8000010001)):
            args = first & mask, second & mask
            assert machine.invoke(*args) == native(*args)


@pytest.mark.parametrize('pointer_model', ['opaque', 'virtual'])
@pytest.mark.parametrize('pointer_width', [32, 64])
def test_atomic_pointer_vector_retains_data_and_function_addresses(pointer_model, pointer_width, tmp_path):
    source = f'target datalayout="e-p:{pointer_width}:{pointer_width}"\n' + '''
    @data = constant [2 x i8] [i8 7, i8 41]
    @cell = global <2 x ptr> zeroinitializer, align 16
    define internal i8 @increment(i8 %x) {
        %out = add i8 %x, 1
        ret i8 %out
    }
    define i8 @compute(i1 %first) {
        %data = select i1 %first, ptr @data, ptr getelementptr (i8, ptr @data, i64 1)
        %set = insertelement <2 x ptr> <ptr null, ptr @increment>, ptr %data, i32 0
        store atomic <2 x ptr> %set, ptr @cell release, align 16
        %old = load atomic <2 x ptr>, ptr @cell acquire, align 16
        %element = extractelement <2 x ptr> %old, i32 0
        %function = extractelement <2 x ptr> %old, i32 1
        %value = load i8, ptr %element
        %result = call i8 %function(i8 %value)
        ret i8 %result
    }'''
    if pointer_width==32:
        source = source.replace('align 16','align 8')
    with font(tmp_path, bitcode(source), pointer_model=pointer_model, optimize=True, function='compute') as machine:
        assert machine.invoke(0) == 42
        assert machine.invoke(1) == 8


@pytest.mark.parametrize('operation', ['load', 'store'])
def test_volatile_vector_atomics_use_full_alignment_and_only_check_active_paths(operation, tmp_path):
    value = ('%value = load atomic volatile <4 x i16>, ptr %address monotonic, align 8'
             if operation == 'load'
             else 'store atomic volatile <4 x i16> zeroinitializer, ptr %address monotonic, align 8')
    source = f'''
    @storage = global [16 x i8] zeroinitializer, align 8
    define i8 @compute(i1 %execute, i64 %offset) {{
        br i1 %execute, label %access, label %done
    access:
        %address = getelementptr i8, ptr @storage, i64 %offset
        {value}
        ret i8 23
    done:
        ret i8 71
    }}'''
    with pytest.raises(LLVMError, match='natural alignment'):
        compile_ir(source.replace('monotonic, align 8', 'monotonic, align 2'), optimize=True)
    with font(tmp_path, source, optimize=True) as machine:
        assert machine.invoke(1, 8) == 23
        for offset in (1, 2, 16):
            assert machine.invoke(0, offset) == 71
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(1, offset)


@pytest.mark.parametrize('operation', ['load', 'store'])
def test_packed_atomic_payload_diagnoses_a_poison_lane_when_executed(operation, tmp_path):
    poison = '<i2 1, i2 poison, i2 2, i2 3>'
    initial = poison if operation == 'load' else 'zeroinitializer'
    access = ('%value = load atomic <4 x i2>, ptr @storage acquire, align 1' if operation == 'load'
              else f'store atomic <4 x i2> {poison}, ptr @storage release, align 1')
    source = f'''
    @storage = internal global <4 x i2> {initial}
    define i8 @compute(i1 %execute) {{
        br i1 %execute, label %access, label %done
    access:
        {access}
        br label %done
    done:
        ret i8 77
    }}'''
    with font(tmp_path, bitcode(source)) as machine:
        assert machine.invoke(0) == 77
        with pytest.raises(WasmTrap, match='unsupported_poison_atomic'):
            machine.invoke(1)


@pytest.mark.parametrize('binary', [False, True])
def test_atomic_vector_load_retains_lane_range_metadata(binary, tmp_path):
    source = '''
    @"storage acquire, align 1" = constant <2 x i8> <i8 7, i8 9>, align 2
    define i8 @compute(i1 %lane) {
        %"read atomic bits" = load atomic <2 x i8>, ptr @"storage acquire, align 1"
            syncscope("singlethread") acquire, align 2, !range !0
        %result = extractelement <2 x i8> %"read atomic bits", i1 %lane
        ret i8 %result
    }
    !0 = !{i8 0, i8 8}
    '''
    with font(tmp_path, bitcode(source) if binary else source) as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


@pytest.mark.parametrize('typ', ['<4 x i1>', '<3 x i8>'])
def test_invalid_vector_atomic_width_is_rejected_in_an_unused_function(typ):
    source = f'''
    @storage = global {typ} zeroinitializer, align 4
    define void @unused() {{
        store atomic {typ} zeroinitializer, ptr @storage release, align 4
        ret void
    }}
    define i8 @compute() {{ ret i8 7 }}
    '''
    with pytest.raises(LLVMError, match='power-of-two|byte-sized'):
        compile_ir(bitcode(source), function='compute')


def test_vector_atomic_module_still_verifies_ssa_dominance():
    source = '''
    @storage = global <4 x i8> zeroinitializer, align 4
    define <4 x i8> @compute(i1 %take) {
        br i1 %take, label %access, label %done
    access:
        %value = load atomic <4 x i8>, ptr @storage acquire, align 4
        br label %done
    done:
        ret <4 x i8> %value
    }
    '''
    with pytest.raises(LLVMError, match='does not dominate'):
        compile_ir(source)
