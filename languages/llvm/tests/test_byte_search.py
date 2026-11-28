# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Bounded byte and substring searches compared with linked libc."""
import ctypes
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import font
from llvmfont import compile_ir, Limits, LLVMError
from fontcircuit.gsub.circuit import ResourceLimit
from fontcircuit.runtime import WasmTrap


SEARCHES = {
    'memrchr': ('const void *, int, size_t', 'data, (int)key, data_size % 6'),
    'strchrnul': ('const char *, int', 'data, (int)key'),
    'strstr': ('const char *, const char *', 'data, needle'),
    'memmem': ('const void *, size_t, const void *, size_t',
               'data, data_size % 6, needle, needle_size % 6'),
}


@pytest.mark.parametrize('name', SEARCHES)
@pytest.mark.parametrize('binary,optimize', [(False, False), (True, True)])
def test_byte_searches_clang_and_libc(name, binary, optimize, tmp_path):
    clang = shutil.which('clang')
    if not clang:
        pytest.skip('Clang unavailable')
    if not hasattr(ctypes.CDLL(None), name):
        pytest.skip(f'Native {name} unavailable')
    signature, arguments = SEARCHES[name]
    result_type = 'void *' if name.startswith('mem') else 'char *'
    source = tmp_path / 'search.c'
    source.write_text(f'''
typedef __SIZE_TYPE__ size_t;
extern {result_type}{name}({signature});
unsigned search(unsigned word, unsigned key, unsigned data_size, unsigned needle_size) {{
    char data[5] = {{word, word >> 8, word >> 16, word >> 24, 0}};
    char needle[5] = {{key, key >> 8, key >> 16, key >> 24, 0}};
    const char *match = {name}({arguments});
    return match ? (unsigned)(match - data) : (unsigned)-1;
}}
''')
    library = tmp_path / 'search.dylib'
    assembly = tmp_path / 'search.ll'
    subprocess.run([clang, '-O1', '-shared', '-fPIC', str(source), '-o', str(library)],
                   check=True, capture_output=True)
    subprocess.run([clang, '-O1', '-S', '-emit-llvm', str(source), '-o', str(assembly)],
                   check=True, capture_output=True)
    assert f'@{name}(' in assembly.read_text()
    native = ctypes.CDLL(str(library)).search
    native.argtypes = [ctypes.c_uint32] * 4
    native.restype = ctypes.c_uint32
    data = assembly
    if binary:
        with llvm.create_context() as context, llvm.parse_assembly(assembly.read_text(), context=context) as module:
            module.verify()
            data = module.as_bitcode()

    cases = [
        (0x41424142, 0x4142, 4, 2),
        (0x41424142, 0x42, 4, 1),
        (0xff80ff80, 0x80, 4, 1),
        (0xff80ff80, 0x80ff, 4, 2),
        (0x80ff0041, 0x80ff00, 4, 3),
        (0, 0, 0, 0),
        (0, 0x142, 5, 2),
        (0x41414141, 0, 5, 1),
        (0x41414141, 0, 1, 0),
    ]
    rng = random.Random(121)
    for _ in range(30):
        word = rng.getrandbits(32)
        key = rng.choice((word >> (rng.randrange(4) * 8), rng.getrandbits(32)))
        cases.append((word, key, rng.randrange(6), rng.randrange(6)))
    with font(tmp_path, data, function='search', optimize=optimize, pointer_model='virtual') as machine:
        for inputs in cases:
            assert machine.invoke(*inputs) == native(*inputs), (name, inputs)


def test_memrchr_checks_full_span_and_skips_earlier_poison(tmp_path):
    source = '''
@bytes = constant [2 x i8] [i8 poison, i8 -128]
declare ptr @memrchr(ptr,i32,i64)
define i1 @compute(i64 %length) {
  %result = call ptr @memrchr(ptr @bytes, i32 384, i64 %length)
  %last = getelementptr i8, ptr @bytes, i64 1
  %found = icmp eq ptr %result, %last
  ret i1 %found
}
'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 0
        with pytest.raises(WasmTrap, match='unsupported_poison_bytes'):
            machine.invoke(1)
        assert machine.invoke(2) == 1
        for length in (3, (1 << 64) - 1):
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(length)


def test_strchrnul_matches_or_returns_nul_through_indirect_call(tmp_path):
    source = '''
@word = private constant [3 x i8] [i8 65, i8 0, i8 poison]
declare ptr @strchr(ptr,i32)
declare ptr @strchrnul(ptr,i32)
define i2 @compute(i1 %returns_nul, i32 %key) {
  %search = select i1 %returns_nul, ptr @strchrnul, ptr @strchr
  %result = call ptr %search(ptr @word, i32 %key)
  %found = icmp eq ptr %result, @word
  %end = getelementptr i8, ptr @word, i64 1
  %at_end = icmp eq ptr %result, %end
  %index = select i1 %at_end, i2 2, i2 0
  %answer = select i1 %found, i2 1, i2 %index
  ret i2 %answer
}
'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0, 66) == 0
        assert machine.invoke(1, 66) == 2
        assert machine.invoke(1, 321) == 1
        assert machine.invoke(1, 256) == 2


def test_strchrnul_checks_terminator_after_match(tmp_path):
    source = '''
@unterminated = constant i8 65
declare ptr @strchrnul(ptr,i32)
define i1 @compute(i1 %run) {
entry:
  br i1 %run, label %call, label %skip
call:
  %result = call ptr @strchrnul(ptr @unterminated, i32 65)
  %found = icmp eq ptr %result, @unterminated
  ret i1 %found
skip:
  ret i1 false
}
'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 0
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(1)


def test_strstr_stops_reads_at_match_or_haystack_nul(tmp_path):
    source = r'''
@needle = constant [3 x i8] c"AB\00"
declare ptr @strstr(ptr,ptr)
define i1 @compute(i16 %prefix) {
  %bytes = alloca [3 x i8]
  store i16 %prefix, ptr %bytes, align 1
  %poison = getelementptr i8, ptr %bytes, i64 2
  store i8 poison, ptr %poison
  %result = call ptr @strstr(ptr %bytes, ptr @needle)
  %found = icmp eq ptr %result, %bytes
  ret i1 %found
}
'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0x4241) == 1
        assert machine.invoke(0x0041) == 0
        assert machine.invoke(0x4100) == 0
        with pytest.raises(WasmTrap, match='unsupported_poison_bytes'):
            machine.invoke(0x4341)


def test_strstr_rejects_unterminated_needle_and_keeps_empty_match_base(tmp_path):
    source = '''
@bytes = constant i8 poison
@empty = constant i8 0
@unterminated = constant i8 65
declare ptr @strstr(ptr,ptr)
define i1 @compute(i1 %has_empty_needle) {
  %needle = select i1 %has_empty_needle, ptr @empty, ptr @unterminated
  %result = call ptr @strstr(ptr @bytes, ptr %needle)
  %found = icmp eq ptr %result, @bytes
  ret i1 %found
}
'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(1) == 1
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(0)


def test_memmem_checks_spans_but_skips_unneeded_probes(tmp_path):
    source = '''
@bytes = constant [3 x i8] [i8 65, i8 66, i8 poison]
declare ptr @memmem(ptr,i64,ptr,i64)
define i1 @compute(i8 %first, i64 %haystack_length, i64 %needle_length) {
  %needle = alloca [2 x i8]
  store i8 %first, ptr %needle, align 1
  %tail = getelementptr i8, ptr %needle, i64 1
  store i8 poison, ptr %tail
  %result = call ptr @memmem(ptr @bytes, i64 %haystack_length, ptr %needle, i64 %needle_length)
  %found = icmp eq ptr %result, @bytes
  ret i1 %found
}
'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(65, 3, 1) == 1
        assert machine.invoke(63, 3, 0) == 1
        assert machine.invoke(63, 3, 2) == 0
        assert machine.invoke(65, 1, 2) == 0
        with pytest.raises(WasmTrap, match='unsupported_poison_bytes'):
            machine.invoke(65, 3, 2)
        for spans in ((4, 1), (4, 0), (3, 3), (0, 3)):
            with pytest.raises(WasmTrap, match='invalid_memory'):
                machine.invoke(65, *spans)


def test_memmem_ignores_null_zero_spans_and_rejects_poison_length(tmp_path):
    source = '''
declare ptr @memmem(ptr,i64,ptr,i64)
define i1 @compute(i1 %poison_length) {
  %length = select i1 %poison_length, i64 poison, i64 0
  %result = call ptr @memmem(ptr null, i64 0, ptr poison, i64 %length)
  %empty = icmp eq ptr %result, null
  ret i1 %empty
}
'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == 1
        with pytest.raises(WasmTrap, match='undefined_behavior'):
            machine.invoke(1)


def test_strstr_result_preserves_virtual_provenance(tmp_path):
    source = r'''
@first = private constant [5 x i8] c"AAAX\00"
@second = private constant [5 x i8] c"BBAY\00"
@needle = private constant [2 x i8] c"A\00"
declare ptr @strstr(ptr,ptr)
define i8 @compute(i1 %select_first) {
  %object = select i1 %select_first, ptr @first, ptr @second
  %start = getelementptr i8, ptr %object, i64 1
  %found = call ptr @strstr(ptr %start, ptr @needle)
  %address = ptrtoint ptr %found to i64
  %restored = inttoptr i64 %address to ptr
  %next = getelementptr i8, ptr %restored, i64 1
  %value = load i8, ptr %next
  ret i8 %value
}
'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(0) == ord('Y')
        assert machine.invoke(1) == ord('A')


def test_memmem_requires_standard_signature_and_budgets_expanded_probes():
    source = '''
declare ptr @memmem(ptr,i64,ptr,i64)
define i1 @compute(i64 %word, i64 %pattern, i64 %length) {
  %haystack = alloca i64
  %needle = alloca i64
  store i64 %word, ptr %haystack
  store i64 %pattern, ptr %needle
  %matched = call ptr @memmem(ptr %haystack, i64 %length, ptr %needle, i64 4)
  %found = icmp ne ptr %matched, null
  ret i1 %found
}
'''
    invalid = source.replace('i64,ptr,i64)', 'i64,ptr,i32)').replace('i64 4)', 'i32 4)')
    with pytest.raises(LLVMError, match='standard ccc signature'):
        compile_ir(invalid)
    with pytest.raises(ResourceLimit, match='max_lowered_instructions'):
        compile_ir(source, limits=Limits(max_lowered_instructions=25))
