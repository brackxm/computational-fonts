# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""LLVM preallocated argument bundles, lifetime, and tail forwarding."""

import pytest

from test_bits_hints import bitcode
from test_llvm import font
from fontcircuit.runtime import WasmTrap
from llvmfont import LLVMError, Limits, compile_ir


DECLARATIONS = '''declare token @llvm.call.preallocated.setup(i32)
declare ptr @llvm.call.preallocated.arg(token, i32)
declare void @llvm.call.preallocated.teardown(token)
'''

READ = '''define i32 @read(ptr preallocated(i32) %p) {
  %value = load i32, ptr %p
  ret i32 %value
}
'''


@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_preallocated_slot_order_and_pointer_fields(tmp_path,optimize,pointer_model):
    source = DECLARATIONS+'''%Args = type { i32, ptr }
define i32 @update(ptr preallocated(%Args) %first, i32 %x, ptr preallocated(i64) %second) {
  %slot = getelementptr %Args, ptr %first, i64 0, i32 1
  %target = load ptr, ptr %slot
  %input = load i32, ptr %first
  %wide = load i64, ptr %second
  %low = trunc i64 %wide to i32
  %sum = add i32 %input, %low
  store i32 %sum, ptr %target
  ret i32 %x
}
define i32 @f(i32 %x) {
  %out = alloca i32
  %setup = call token @llvm.call.preallocated.setup(i32 2)
  %second = call ptr @llvm.call.preallocated.arg(token %setup, i32 1) preallocated(i64)
  %first = call ptr @llvm.call.preallocated.arg(token %setup, i32 0) preallocated(%Args)
  %first_again = call ptr @llvm.call.preallocated.arg(token %setup, i32 0) preallocated(%Args)
  %slot = getelementptr %Args, ptr %first, i64 0, i32 1
  store ptr %out, ptr %slot
  store i32 %x, ptr %first
  store i64 7, ptr %second
  %value = call i32 @update(ptr preallocated(%Args) %first_again, i32 %x, ptr preallocated(i64) %second)
    ["preallocated"(token %setup)]
  %written = load i32, ptr %out
  %sum = add i32 %value, %written
  ret i32 %sum
}'''
    if optimize:
        source = ('target triple = "x86_64-pc-windows-msvc"\n'+
                  source.replace('define i32 @update','define win64cc i32 @update')
                        .replace('call i32 @update','call win64cc i32 @update'))
    with font(tmp_path,bitcode(source) if optimize else source,function='f',
              optimize=optimize,pointer_model=pointer_model) as machine:
        if optimize: assert machine.manifest['optimization_skipped']['reason']=='preallocated-arguments'
        for value in (0,17,0xffffffff):
            assert machine.invoke(value)==((2*value+7)&0xffffffff)


def test_nested_setups_and_teardown_cannot_pop_an_outer_slot(tmp_path):
    source = DECLARATIONS+READ+'''define i32 @f(i2 %action, i32 %x) {
  %outer = call token @llvm.call.preallocated.setup(i32 1)
  %arg = call ptr @llvm.call.preallocated.arg(token %outer, i32 0) preallocated(i32)
  store i32 %x, ptr %arg
  %inner = call token @llvm.call.preallocated.setup(i32 1)
  %inner_arg = call ptr @llvm.call.preallocated.arg(token %inner, i32 0) preallocated(i32)
  store i32 19, ptr %inner_arg
  switch i2 %action, label %pop [ i2 1, label %wrong_arg i2 2, label %wrong_pop i2 3, label %call ]
pop:
  call void @llvm.call.preallocated.teardown(token %inner)
  br label %call
wrong_arg:
  %ignored = call ptr @llvm.call.preallocated.arg(token %outer, i32 0) preallocated(i32)
  ret i32 0
wrong_pop:
  call void @llvm.call.preallocated.teardown(token %outer)
  ret i32 0
call:
  %value = call i32 @read(ptr preallocated(i32) %arg) ["preallocated"(token %outer)]
  ret i32 %value
}'''
    with font(tmp_path,source,function='f') as machine:
        assert machine.invoke(0,43)==43
        for action in (1,2,3):
            with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(action,43)


@pytest.mark.parametrize('case',['foreign_slot','offset','poison','double_pop','use_after_pop'])
def test_slot_identity_and_one_shot_scope(tmp_path,case):
    prefix = ''
    suffix = ''
    operand = '%p'
    if case=='foreign_slot':
        prefix = '%foreign = alloca i32'
        operand = '%foreign'
    if case=='offset':
        prefix = '%offset = getelementptr i8, ptr %p, i64 1'
        operand = '%offset'
    if case=='poison': operand = 'poison'
    if case=='double_pop': suffix = 'call void @llvm.call.preallocated.teardown(token %setup)'
    if case=='use_after_pop':
        suffix = '%unused = call ptr @llvm.call.preallocated.arg(token %setup, i32 0) preallocated(i32)'
    source = DECLARATIONS+READ+f'''define i32 @f(i1 %run) {{
  %setup = call token @llvm.call.preallocated.setup(i32 1)
  %p = call ptr @llvm.call.preallocated.arg(token %setup, i32 0) preallocated(i32)
  {prefix}
  br i1 %run, label %bad, label %good
bad:
  %answer = call i32 @read(ptr preallocated(i32) {operand}) ["preallocated"(token %setup)]
  {suffix}
  ret i32 %answer
good:
  call void @llvm.call.preallocated.teardown(token %setup)
  ret i32 11
}}'''
    with font(tmp_path,source,function='f') as machine:
        assert machine.invoke(0)==11
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1)


def test_indirect_dispatch_and_musttail_forward_only_the_incoming_slot(tmp_path):
    source = DECLARATIONS+'''define i32 @read(i1 %bad, ptr preallocated(i32) %p) {
  %value = load i32, ptr %p
  ret i32 %value
}
define i32 @forward(i1 %bad, ptr preallocated(i32) %p) {
  %other = alloca i32
  %selected = select i1 %bad, ptr %other, ptr %p
  %answer = musttail call i32 @read(i1 %bad, ptr preallocated(i32) %selected)
  ret i32 %answer
}
define i32 @incompatible(i1 %unused, ptr %p) { ret i32 0 }
define i32 @f(i1 %bad, i1 %compatible, i32 %x) {
  %setup = call token @llvm.call.preallocated.setup(i32 1)
  %arg = call ptr @llvm.call.preallocated.arg(token %setup, i32 0) preallocated(i32)
  store i32 %x, ptr %arg
  %target = select i1 %compatible, ptr @forward, ptr @incompatible
  %value = call i32 %target(i1 %bad, ptr preallocated(i32) %arg) ["preallocated"(token %setup)]
  ret i32 %value
}'''
    with font(tmp_path,source,function='f',limits=Limits(max_call_depth=2)) as machine:
        assert machine.manifest['indirect_calls'][0]['targets']==['forward']
        assert machine.invoke(0,1,41)==41
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1,1,41)
        with pytest.raises(WasmTrap,match='invalid_indirect_call'): machine.invoke(0,0,41)


@pytest.mark.parametrize('end',['call','teardown'])
def test_storage_is_dead_after_call_or_teardown(tmp_path,end):
    cleanup = {'call':'%unused = call i32 @read(ptr preallocated(i32) %p) ["preallocated"(token %setup)]',
               'teardown':'call void @llvm.call.preallocated.teardown(token %setup)'}[end]
    source = DECLARATIONS+READ+f'''define i32 @f(i32 %x) {{
  %setup = call token @llvm.call.preallocated.setup(i32 1)
  %p = call ptr @llvm.call.preallocated.arg(token %setup, i32 0) preallocated(i32)
  store i32 %x, ptr %p
  {cleanup}
  %value = load i32, ptr %p
  ret i32 %value
}}'''
    with font(tmp_path,source,function='f') as machine:
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(9)


def test_setup_reexecutes_in_a_loop(tmp_path):
    source = DECLARATIONS+READ+'''define i32 @f(i32 %x) {
entry:
  br label %loop
loop:
  %i = phi i2 [0, %entry], [%next, %loop]
  %total = phi i32 [0, %entry], [%sum, %loop]
  %setup = call token @llvm.call.preallocated.setup(i32 1)
  %p = call ptr @llvm.call.preallocated.arg(token %setup, i32 0) preallocated(i32)
  store i32 %x, ptr %p
  %value = call i32 @read(ptr preallocated(i32) %p) ["preallocated"(token %setup)]
  %sum = add i32 %total, %value
  %next = add i2 %i, 1
  %done = icmp eq i2 %next, 3
  br i1 %done, label %end, label %loop
end:
  ret i32 %sum
}'''
    with font(tmp_path,source,function='f',limits=Limits(max_memory_bytes=4)) as machine:
        assert machine.invoke(5)==15


@pytest.mark.parametrize('site',['constructor','bundled_invoke'])
def test_unwind_can_teardown_or_consume_the_inner_scope(tmp_path,site):
    parameter = 'ptr preallocated(i32)' if site=='bundled_invoke' else 'ptr'
    bundle = ' ["preallocated"(token %inner)]' if site=='bundled_invoke' else ''
    setup_cleanup = 'call void @llvm.call.preallocated.teardown(token %inner)' if site=='constructor' else ''
    source = DECLARATIONS+READ+f'''@_ZTIi = external constant ptr
declare i32 @__gxx_personality_v0(...)
declare ptr @__cxa_allocate_exception(i64)
declare void @__cxa_throw(ptr, ptr, ptr)
declare ptr @__cxa_begin_catch(ptr)
declare void @__cxa_end_catch()
define void @initialize(i1 %throw, {parameter} %slot) {{
  br i1 %throw, label %raise, label %done
raise:
  %exception = call ptr @__cxa_allocate_exception(i64 4)
  %value = load i32, ptr %slot
  store i32 %value, ptr %exception
  call void @__cxa_throw(ptr %exception, ptr @_ZTIi, ptr null)
  unreachable
done:
  ret void
}}
define i32 @f(i1 %throw, i32 %x) personality ptr @__gxx_personality_v0 {{
  %outer = call token @llvm.call.preallocated.setup(i32 1)
  %a = call ptr @llvm.call.preallocated.arg(token %outer, i32 0) preallocated(i32)
  store i32 %x, ptr %a
  %inner = call token @llvm.call.preallocated.setup(i32 1)
  %b = call ptr @llvm.call.preallocated.arg(token %inner, i32 0) preallocated(i32)
  store i32 7, ptr %b
  invoke void @initialize(i1 %throw, {parameter} %b){bundle}
    to label %normal unwind label %catch
normal:
  {setup_cleanup}
  br label %join
catch:
  %exception = landingpad {{ ptr, i32 }} catch ptr @_ZTIi
  %exception_token = extractvalue {{ ptr, i32 }} %exception, 0
  %caught = call ptr @__cxa_begin_catch(ptr %exception_token)
  %message = load i32, ptr %caught
  call void @__cxa_end_catch()
  {setup_cleanup}
  br label %join
join:
  %addition = phi i32 [ 0, %normal ], [ %message, %catch ]
  %value = call i32 @read(ptr preallocated(i32) %a) ["preallocated"(token %outer)]
  %sum = add i32 %value, %addition
  ret i32 %sum
}}'''
    with font(tmp_path,source,function='f') as machine:
        assert machine.invoke(0,41)==41
        assert machine.invoke(1,41)==48


def test_preallocated_type_mismatch_and_entry_validation():
    source = DECLARATIONS+READ+'''define i32 @f() {
  %setup = call token @llvm.call.preallocated.setup(i32 1)
  %arg = call ptr @llvm.call.preallocated.arg(token %setup, i32 0) preallocated(i16)
  %value = call i32 @read(ptr preallocated(i32) %arg) ["preallocated"(token %setup)]
  ret i32 %value
}'''
    with pytest.raises(LLVMError,match='slot type must agree'): compile_ir(source,function='f')
    with pytest.raises(LLVMError,match='caller argument setup'): compile_ir(source,function='read')
