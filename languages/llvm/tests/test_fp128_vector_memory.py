# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Binary128 payloads through real LLVM 23 vector and memory instructions."""

import pytest

from test_fp128_numeric import INF, QNAN, SIGN, words
from test_llvm import HERE, Limits, WasmTrap, font


@pytest.mark.parametrize('extension',['ll','bc'])
def test_fp128_vector_memory_fixture(tmp_path,extension):
    source = HERE/'examples'/f'fp128-vector-memory.{extension}'
    limits = Limits(max_memory_bytes=128)
    with font(tmp_path,source,function='transpose',limits=limits,optimize=True) as machine:
        inputs = (*words(INF|1),*words(SIGN),*words(1),*words(SIGN|QNAN|23))
        expected = (*words(INF|1),*words(1),*words(SIGN),*words(SIGN|QNAN|23))
        assert machine.invoke(*inputs,3)==(*expected,51)
        assert machine.invoke(*inputs,2)==(*expected,1)
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(*inputs,1)
    with font(tmp_path,source,function='fault_first',limits=limits) as machine:
        assert machine.invoke(0)==(*words(SIGN),*words(INF|1),0,0,0,0,2)
        assert machine.invoke(1)==(*words(INF|1),0,0,0,0,0,0,1)
    with font(tmp_path,source,function='exchange',limits=limits) as machine:
        values = (*words(INF|1),*words(1))
        assert machine.invoke(*values)==(*words(SIGN),*words(SIGN|INF|0x42),*values)
