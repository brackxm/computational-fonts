# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Rejected code pointers must not enable work in their destination blocks."""
import pytest

from test_llvm import font, evaluate
from test_bits_hints import bitcode
from llvmfont import compile_ir, Limits
from fontcircuit.runtime import WasmTrap


def poisoned_label_source(route, effect):
    transport=''
    target='%bad'
    if route=='last_active':
        transport='''%v=insertelement <2 x ptr> zeroinitializer,ptr %bad,i32 0
%target=call ptr @llvm.experimental.vector.extract.last.active.v2p0(<2 x ptr> %v,<2 x i1> <i1 true,i1 false>,ptr blockaddress(@compute,%a))'''
        target='%target'
    body={'loop':'''%vloop=phi i128 [%x,%dispatch],[%product,%b]
%product=mul i128 %vloop,%y
br label %b''',
          'abort':'call void @abort()\nret i128 19',
          'store':'store i128 %x,ptr @readonly,align 16\nret i128 19'}[effect]
    return f'''@readonly=constant i128 0,align 16
declare void @abort()
declare ptr @llvm.experimental.vector.extract.last.active.v2p0(<2 x ptr>,<2 x i1>,ptr)
define i128 @compute(i128 %x,i128 %y,i1 %run){{
br i1 %run,label %dispatch,label %done
dispatch:
%bad=select i1 poison,ptr blockaddress(@compute,%a),ptr blockaddress(@compute,%b)
{transport}
indirectbr ptr {target},[label %a,label %b]
a:ret i128 11
b:{body}
done:ret i128 %x}}'''


@pytest.mark.parametrize('route',['direct','last_active'])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('binary',[False,True])
def test_poisoned_label_cannot_spend_destination_gate_budget(route,pointer_model,binary,tmp_path):
    source=poisoned_label_source(route,'loop')
    # Before the fix the rejected edge expanded this loop past 24,000 gates,
    # preventing the valid run=false input from compiling at the default cap.
    limits=Limits(max_gates=1024)
    with font(tmp_path,bitcode(source) if binary else source,function='compute',pointer_model=pointer_model,limits=limits) as machine:
        assert machine.invoke(7,1,3,0,0)==(7,1)
        with pytest.raises(WasmTrap,match='^invalid_indirect_branch$'):
            machine.invoke(7,1,3,0,1)
        assert machine.invoke(7,1,3,0,0)==(7,1)


@pytest.mark.parametrize('route',['direct','last_active'])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('effect',['abort','store'])
def test_poisoned_label_cannot_enable_destination_effects(route,pointer_model,effect):
    program=compile_ir(poisoned_label_source(route,effect),function='compute',pointer_model=pointer_model)
    assert evaluate(program,[7,1,3,0,0])==((7,1),set())
    _,flags=evaluate(program,[7,1,3,0,1])
    assert flags=={'trap.invalid_indirect_branch'}


@pytest.mark.parametrize('route',['direct','last_active'])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('binary',[False,True])
def test_dynamic_poison_keeps_valid_dispatch_and_suppresses_rejected_effects(route,pointer_model,binary,tmp_path):
    source=poisoned_label_source(route,'abort').replace('i1 %run){','i1 %run,i1 %clean){')
    source=source.replace('%bad=select i1 poison,ptr blockaddress(@compute,%a),ptr blockaddress(@compute,%b)',
                          '%poisoned=select i1 poison,ptr blockaddress(@compute,%a),ptr blockaddress(@compute,%b)\n'
                          '%bad=select i1 %clean,ptr blockaddress(@compute,%b),ptr %poisoned')
    source=source.replace('b:call void @abort()\nret i128 19',
                          'b:br i1 %clean,label %good,label %side_effect\n'
                          'side_effect:call void @abort()\nret i128 19\ngood:ret i128 19')
    data=bitcode(source) if binary else source
    program=compile_ir(data,function='compute',pointer_model=pointer_model)
    assert evaluate(program,[7,1,3,0,1,1])==((19,0),set())
    assert evaluate(program,[7,1,3,0,1,0])[1]=={'trap.invalid_indirect_branch'}
    with font(tmp_path,data,function='compute',pointer_model=pointer_model) as machine:
        assert machine.invoke(7,1,3,0,1,1)==(19,0)
        with pytest.raises(WasmTrap,match='^invalid_indirect_branch$'):
            machine.invoke(7,1,3,0,1,0)
        for clean in [0,1]:assert machine.invoke(7,1,3,0,0,clean)==(7,1)
        assert machine.invoke(7,1,3,0,1,1)==(19,0)
