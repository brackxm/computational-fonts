# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Check closed LLVM type sets and Clang's checked virtual dispatch."""

import ctypes
import shutil
import subprocess

import pytest

from test_bits_hints import bitcode
from test_exception_ptr import llvm20_lifetime_ir
from test_exceptions import native_exception_library
from test_llvm import WasmTrap, font
from test_relative_vtables import DISPATCH, LIMITS, RELATIVE_FLAG


CHECKED_CALLBACK = r'''
using Operation = int (*)(int);
static int add(int value) { return value + 3; }
static int sub(int value) { return value - 5; }
__attribute__((noinline)) static int apply(Operation op, int value) { return op(value); }
extern "C" __attribute__((visibility("default"))) int compute(int choice, int value) {
    return apply(choice ? add : sub, value);
}
'''


@pytest.mark.parametrize('intrinsic', ['llvm.type.test', 'llvm.public.type.test'])
@pytest.mark.parametrize('pointer_model', ['opaque', 'virtual'])
def test_type_membership_uses_symbol_offset_and_metadata_identity(intrinsic, pointer_model, tmp_path):
    source = rf'''
@payload = constant [2 x i32] [i32 7, i32 11], !type !0, !type !1, !type !4
@alias = internal alias [2 x i32], ptr @payload
@other = constant [2 x i32] [i32 7, i32 11]
@unused = constant [8192 x i8] zeroinitializer, !type !0

declare i1 @{intrinsic}(ptr, metadata)
define i8 @compute(i1 %choose, i32 %offset) {{
    %object = select i1 %choose, ptr @alias, ptr @other
    %pointer = getelementptr i8, ptr %object, i32 %offset
    %string = call i1 @{intrinsic}(ptr %pointer, metadata !"element\20type")
    %node = call i1 @{intrinsic}(ptr %pointer, metadata !2)
    %distinct = call i1 @{intrinsic}(ptr %pointer, metadata !3)
    %unknown = call i1 @{intrinsic}(ptr %pointer, metadata !"unknown")
    %numeric = call i1 @{intrinsic}(ptr %pointer, metadata i64 83)
    %a = zext i1 %string to i8
    %b = select i1 %node, i8 2, i8 0
    %c = select i1 %distinct, i8 4, i8 0
    %d = select i1 %unknown, i8 8, i8 0
    %e = select i1 %numeric, i8 16, i8 0
    %ab = or i8 %a, %b
    %cd = or i8 %c, %d
    %bits = or i8 %ab, %cd
    %result = or i8 %bits, %e
    ret i8 %result
}}

!0 = !{{i32 4, !"element type"}}
!1 = !{{i64 0, !2}}
!2 = distinct !{{}}
!3 = distinct !{{}}
!4 = !{{i8 0, i64 83, i1 true}}
'''
    with font(tmp_path, bitcode(source), pointer_model=pointer_model, optimize=True) as machine:
        assert machine.manifest['type_metadata'] == 'closed-module'
        assert machine.invoke(1, 0) == 18
        assert machine.invoke(1, 4) == 1
        for choose, offset in ((0, 0), (0, 4), (1, 2), (1, 8), (1, 0xffffffff)):
            assert machine.invoke(choose, offset) == 0


def test_type_membership_for_functions_and_poison(tmp_path):
    source = r'''
declare i1 @llvm.type.test(ptr, metadata)

define internal i32 @first(i32 %value) !type !0 {
    ret i32 %value
}
define internal i32 @second(i32 %value) !type !1 {
    ret i32 %value
}
define i1 @compute(i32 %choice) {
    %which = icmp eq i32 %choice, 1
    %function = select i1 %which, ptr @first, ptr @second
    %bad = icmp eq i32 %choice, 2
    %pointer = select i1 %bad, ptr poison, ptr %function
    %result = call i1 @llvm.type.test(ptr %pointer, metadata !"accepted callback")
    ret i1 %result
}

!0 = !{i64 0, !"accepted callback"}
!1 = !{i64 0, !"other callback"}
'''
    with font(tmp_path, source, function='compute') as machine:
        assert machine.invoke(1) == 1
        assert machine.invoke(0) == 0
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(2)


def test_virtual_type_membership_uses_the_address(tmp_path):
    source = r'''
@tagged = constant i32 0, !type !0
declare i1 @llvm.type.test(ptr, metadata)
define i8 @compute(i64 %address) {
    %pointer = inttoptr i64 %address to ptr
    %equal = icmp eq ptr %pointer, @tagged
    %match = call i1 @llvm.type.test(ptr %pointer, metadata !"tag")
    %a = zext i1 %equal to i8
    %b = select i1 %match, i8 2, i8 0
    %result = or i8 %a, %b
    ret i8 %result
}
!0 = !{i64 0, !"tag"}
'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        address = 1 << machine.manifest['virtual_address_shift']
        assert machine.invoke(address) == 3
        assert machine.invoke(address + 1) == 0


def checked_load_ir(relative):
    name = 'llvm.type.checked.load' + ('.relative' if relative else '')
    element, size = ('i32', 4) if relative else ('ptr', 8)
    table_type = f'[3 x {element}]'
    address_point = f'getelementptr ({table_type}, ptr @table, i64 0, i64 1)'
    if relative:
        def entry(name):
            return (f'i32 trunc (i64 sub (i64 ptrtoint (ptr @{name} to i64), '
                    f'i64 ptrtoint (ptr {address_point} to i64)) to i32)')
        cells = f'{entry("minus")}, i32 0, {entry("plus")}'
    else:
        cells = 'ptr @minus, ptr null, ptr @plus'
    return f'''
@table = constant {table_type} [{cells}], !type !0
declare {{ ptr, i1 }} @{name}(ptr, i32, metadata)

define internal i32 @minus(i32 %value) {{
    %result = sub i32 %value, 7
    ret i32 %result
}}
define internal i32 @plus(i32 %value) {{
    %result = add i32 %value, 14
    ret i32 %result
}}
define i32 @compute(i32 %which, i32 %offset, i32 %value) {{
    %right = icmp eq i32 %which, 0
    %wrong = icmp eq i32 %which, 1
    %other = select i1 %wrong, ptr @table, ptr null
    %base = select i1 %right, ptr {address_point}, ptr %other
    %checked = call {{ ptr, i1 }} @{name}(ptr %base, i32 %offset, metadata !1)
    %passed = extractvalue {{ ptr, i1 }} %checked, 1
    br i1 %passed, label %dispatch, label %fallback
dispatch:
    %pointer = extractvalue {{ ptr, i1 }} %checked, 0
    %result = call i32 %pointer(i32 %value)
    ret i32 %result
fallback:
    ret i32 99
}}

!0 = !{{i64 {size}, !1}}
!1 = distinct !{{}}
'''


@pytest.mark.parametrize('relative', [False, True])
def test_checked_load_uses_signed_slot_and_skips_memory_on_type_mismatch(relative, tmp_path):
    source = checked_load_ir(relative)
    size = 4 if relative else 8
    model = 'virtual' if relative else 'opaque'
    with font(tmp_path, bitcode(source), function='compute', pointer_model=model, optimize=True) as machine:
        assert machine.invoke(0, 2**32 - size, 37) == 30
        assert machine.invoke(0, size, 37) == 51
        for which in (1, 2):
            for offset in (size, 2**32 - size, 1024):
                assert machine.invoke(which, offset, 37) == 99
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(0, 1024, 37)


@pytest.mark.parametrize('form,intrinsic', [('absolute', 'llvm.type.checked.load'),
                                             ('relative', 'llvm.type.checked.load.relative'),
                                             ('callback', 'llvm.type.test')])
def test_clang_lto_checked_calls_match_native(form, intrinsic, tmp_path):
    compiler = shutil.which('clang++')
    if compiler is None or shutil.which('ld.lld') is None:
        pytest.skip('Clang and LLD are required for the native LTO reference')
    path = tmp_path / 'dispatch.cc'
    options = ['-O1', '-std=c++17', '-flto=full', '-fvisibility=hidden', '-fno-sanitize-ignorelist', str(path)]
    if form == 'callback':
        path.write_text(CHECKED_CALLBACK)
        options.append('-fsanitize=cfi-icall')
    else:
        path.write_text(DISPATCH.replace('extern "C" int compute',
                                         'extern "C" __attribute__((visibility("default"))) int compute'))
        options.extend(('-fwhole-program-vtables', '-fsanitize=cfi-vcall'))
    if form == 'relative':
        options.append(RELATIVE_FLAG)
    result = subprocess.run([compiler, *options, '-S', '-emit-llvm', '-o', '-'],
                            capture_output=True, text=True)
    if result.returncode and any(error in result.stderr for error in ('unknown argument', "'typeinfo' file not found")):
        pytest.skip('Clang CFI, relative vtables or C++ headers unavailable')
    result.check_returncode()
    source = llvm20_lifetime_ir(result.stdout)
    assert f'@{intrinsic}(' in source and '@llvm.ubsantrap(' in source
    native = native_exception_library(tmp_path, [*options, '-fuse-ld=lld']).compute
    native.argtypes = (ctypes.c_int32, ctypes.c_int32)
    native.restype = ctypes.c_uint32
    model = 'virtual' if form == 'relative' else 'opaque'
    with font(tmp_path, bitcode(source), function='compute', limits=LIMITS, pointer_model=model,
              optimize=True) as machine:
        assert machine.manifest['ubsantrap_codes'] == [2]
        for which in range(4):
            for value in (40, -19):
                assert machine.invoke(which, value & 0xffffffff) == native(which, value)
