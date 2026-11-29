# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""LLVM 22 linker-only relocations in the font execution model."""

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_llvm import LLVMError, compile_ir, font


pytestmark = pytest.mark.skipif(llvm.llvm_version_info < (22,), reason='reloc.none requires LLVM 22')


@pytest.mark.parametrize('binary,optimize', [(False, False), (True, True)])
def test_relocation_symbols_are_recorded_without_executing_them(binary, optimize, tmp_path):
    source = r'''
    declare void @llvm.reloc.none(metadata)
    define i8 @compute(i8 %x, i1 %take) {
        call void @llvm.reloc.none(metadata !"comma\22 symbol")
        br i1 %take, label %branch, label %done
    branch:
        call void @llvm.reloc.none(metadata !"archive_member")
        call void @llvm.reloc.none(metadata !"archive_member")
        %next = add i8 %x, 1
        ret i8 %next
    done:
        ret i8 %x
    }
    define internal void @other() {
        call void @llvm.reloc.none(metadata !"unused_symbol")
        ret void
    }'''
    with font(tmp_path, bitcode(source) if binary else source, function='compute', optimize=optimize) as machine:
        assert machine.invoke(19, 0) == 19
        assert machine.invoke(19, 1) == 20
        assert machine.manifest['linker_relocation_symbols'] == ['archive_member', r'comma\22 symbol']


def test_relocation_rejects_non_string_metadata():
    source = '''
    declare void @llvm.reloc.none(metadata)
    define void @compute() {
        call void @llvm.reloc.none(metadata !0)
        ret void
    }
    !0 = !{!"archive_member"}'''
    with pytest.raises(LLVMError, match='metadata string'):
        compile_ir(source, optimize=True)
