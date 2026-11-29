# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Bounded, caller-allocated outgoing LLVM argument frames."""

import pytest

from test_bits_hints import bitcode
from test_llvm import font
from fontcircuit.runtime import WasmTrap
from llvmfont import LLVMError, Limits, compile_ir


STACK = '''declare ptr @llvm.stacksave.p0()
declare void @llvm.stackrestore.p0(ptr)
'''

READ = '''define i32 @read(ptr inalloca(i32) %p) {
  %value = load i32, ptr %p
  ret i32 %value
}
'''


@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_nested_argument_allocations_restore_and_pass_pointer_fields(tmp_path,optimize,pointer_model):
    source = STACK+'''%Args = type { i32, ptr }
define i32 @read(ptr inalloca(%Args) %p) {
  %target_slot = getelementptr %Args, ptr %p, i64 0, i32 1
  %target = load ptr, ptr %target_slot
  %value = load i32, ptr %p
  store i32 %value, ptr %target
  ret i32 %value
}
define i32 @f(i32 %x) {
  %result = alloca i32
  %entry = call ptr @llvm.stacksave.p0()
  %outer = alloca inalloca %Args
  %outer_slot = getelementptr %Args, ptr %outer, i64 0, i32 1
  store ptr %result, ptr %outer_slot
  %before_inner = call ptr @llvm.stacksave.p0()
  %inner = alloca inalloca %Args
  %inner_slot = getelementptr %Args, ptr %inner, i64 0, i32 1
  store ptr %outer, ptr %inner_slot
  store i32 %x, ptr %inner
  %ignored = call i32 @read(ptr inalloca(%Args) %inner)
  call void @llvm.stackrestore.p0(ptr %before_inner)
  %identity = getelementptr i32, ptr %outer, i64 0
  %value = call i32 @read(ptr inalloca(%Args) %identity)
  call void @llvm.stackrestore.p0(ptr %entry)
  %written = load i32, ptr %result
  %sum = add i32 %value, %written
  ret i32 %sum
}'''
    with font(tmp_path,bitcode(source) if optimize else source,function='f',
              optimize=optimize,pointer_model=pointer_model) as machine:
        if optimize: assert machine.manifest['optimization_skipped']['reason']=='inalloca-stack-order'
        for value in (0,31,0xffffffff): assert machine.invoke(value)==((value*2)&0xffffffff)


def test_argument_allocation_is_single_use_and_clobber_is_guarded(tmp_path):
    source = READ+'''define i32 @f(i1 %consume, i1 %repeat, i32 %x) {
  %p = alloca inalloca i32
  store i32 %x, ptr %p
  br i1 %consume, label %first, label %join
first:
  %sent = call i32 @read(ptr inalloca(i32) %p)
  br label %join
join:
  br i1 %repeat, label %second, label %out
second:
  %again = call i32 @read(ptr inalloca(i32) %p)
  ret i32 %again
out:
  %remaining = load i32, ptr %p
  ret i32 %remaining
}'''
    with font(tmp_path,source,function='f') as machine:
        assert machine.invoke(0,0,51)==51
        assert machine.invoke(0,1,51)==51
        assert machine.invoke(1,0,51)==0
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1,1,51)


def test_branch_allocations_can_share_a_join_call(tmp_path):
    source = STACK+READ+'''define i32 @f(i1 %first, i32 %x) {
  %save = call ptr @llvm.stacksave.p0()
  br i1 %first, label %left, label %right
left:
  %a = alloca inalloca i32
  store i32 %x, ptr %a
  br label %join
right:
  %b = alloca inalloca i32
  store i32 53, ptr %b
  br label %join
join:
  %slot = phi ptr [ %a, %left ], [ %b, %right ]
  %value = call i32 @read(ptr inalloca(i32) %slot)
  call void @llvm.stackrestore.p0(ptr %save)
  ret i32 %value
}'''
    with font(tmp_path,source,function='f') as machine:
        assert machine.invoke(0,21)==53
        assert machine.invoke(1,21)==21


@pytest.mark.parametrize('case',['ordinary','offset','poison','small','newer','restored','outside_frame'])
def test_argument_allocation_validity_checks_the_active_call(tmp_path,case):
    before,allocation,after,target = '', '%slot = alloca inalloca i32', '', '%slot'
    if case=='ordinary':
        allocation = '%marked = alloca inalloca i32\n  %ordinary = alloca i32, i2 %count'
        after = '%slot = select i1 %run, ptr %ordinary, ptr %marked'
    if case=='offset':
        allocation = '%slot = alloca inalloca [8 x i8]'
        after = '%offset = getelementptr i8, ptr %slot, i64 4'
        target = '%offset'
    if case=='poison': target = 'poison'
    if case=='small': allocation = '%slot = alloca inalloca i8'
    if case=='newer': after = '%newer = alloca i8, i2 %count'
    if case=='restored':
        before = '%save = call ptr @llvm.stacksave.p0()'
        after = 'call void @llvm.stackrestore.p0(ptr %save)'
    extra = ''
    call = f'%r = call i32 @read(ptr inalloca(i32) {target})'
    if case=='outside_frame':
        extra = f'define i32 @foreign(ptr %slot) {{ {call} ret i32 %r }}'
        call = '%r = call i32 @foreign(ptr %slot)'
    source = STACK+READ+extra+f'''
define i32 @f(i1 %run, i2 %count) {{
  {before}
  {allocation}
  {after}
  br i1 %run, label %bad, label %good
bad:
  {call}
  ret i32 %r
good:
  ret i32 33
}}'''
    with font(tmp_path,source,function='f',optimize=True) as machine:
        assert machine.invoke(0,1)==33
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1,1)


def test_dynamic_argument_extent_and_indirect_musttail_forwarding(tmp_path):
    source = STACK+'''define i32 @read(i1 %bad, ptr inalloca(i32) %p) {
  %value = load i32, ptr %p
  ret i32 %value
}
define i32 @forward(i1 %bad, ptr inalloca(i32) %p) {
  %other = alloca inalloca i32
  %selected = select i1 %bad, ptr %other, ptr %p
  %r = musttail call i32 @read(i1 %bad, ptr inalloca(i32) %selected)
  ret i32 %r
}
define i32 @incompatible(i1 %bad, ptr %p) { ret i32 0 }
define i32 @f(i2 %count, i1 %bad, i1 %compatible, i32 %x) {
  %save = call ptr @llvm.stacksave.p0()
  %p = alloca inalloca i32, i2 %count
  %fits = icmp ne i2 %count, 0
  br i1 %fits, label %init, label %call
init:
  store i8 29, ptr %p
  br label %call
call:
  %target = select i1 %compatible, ptr @forward, ptr @incompatible
  %value = call i32 %target(i1 %bad, ptr inalloca(i32) %p)
  call void @llvm.stackrestore.p0(ptr %save)
  %sum = add i32 %value, %x
  ret i32 %sum
}'''
    with font(tmp_path,source,function='f',limits=Limits(max_call_depth=2)) as machine:
        assert machine.manifest['indirect_calls'][0]['targets']==['forward']
        assert machine.invoke(2,0,1,13)==42
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(0,0,1,13)
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1,1,1,13)
        with pytest.raises(WasmTrap,match='invalid_indirect_call'): machine.invoke(2,0,0,13)


def test_fixed_argument_slot_size_and_clobber_extent(tmp_path):
    source = READ+'''define i32 @f(i32 %x) {
  %slot = alloca inalloca [32 x i8], align 4
  %sentinel = getelementptr i8, ptr %slot, i64 4
  store i32 59, ptr %sentinel
  store i32 %x, ptr %slot
  %r = call i32 @read(ptr inalloca(i32) %slot)
  %unchanged = load i32, ptr %sentinel
  %sum = add i32 %r, %unchanged
  ret i32 %sum
}'''
    with font(tmp_path,source,function='f',limits=Limits(max_memory_bytes=32,max_dynamic_alloca_bytes=1)) as machine:
        assert machine.invoke(17)==76


def test_invoke_restores_caller_stack_on_normal_and_unwind_edges(tmp_path):
    source = STACK+READ+'''@_ZTIi = external constant ptr
declare i32 @__gxx_personality_v0(...)
declare ptr @__cxa_allocate_exception(i64)
declare void @__cxa_throw(ptr, ptr, ptr)
declare ptr @__cxa_begin_catch(ptr)
declare void @__cxa_end_catch()
define void @worker(i1 %throw, ptr inalloca(i32) %slot) {
  br i1 %throw, label %raise, label %done
raise:
  %value = call ptr @__cxa_allocate_exception(i64 4)
  %data = load i32, ptr %slot
  store i32 %data, ptr %value
  call void @__cxa_throw(ptr %value, ptr @_ZTIi, ptr null)
  unreachable
done:
  ret void
}
define i32 @f(i1 %throw, i32 %x) personality ptr @__gxx_personality_v0 {
  %outer = alloca inalloca i32
  store i32 %x, ptr %outer
  %save = call ptr @llvm.stacksave.p0()
  %inner = alloca inalloca i32
  store i32 7, ptr %inner
  invoke void @worker(i1 %throw, ptr inalloca(i32) %inner) to label %normal unwind label %catch
normal:
  br label %done
catch:
  %exception = landingpad { ptr, i32 } catch ptr @_ZTIi
  %token = extractvalue { ptr, i32 } %exception, 0
  %payload = call ptr @__cxa_begin_catch(ptr %token)
  %message = load i32, ptr %payload
  call void @__cxa_end_catch()
  br label %done
done:
  %addition = phi i32 [ 0, %normal ], [ %message, %catch ]
  call void @llvm.stackrestore.p0(ptr %save)
  %value = call i32 @read(ptr inalloca(i32) %outer)
  %sum = add i32 %value, %addition
  ret i32 %sum
}'''
    with font(tmp_path,source,function='f') as machine:
        assert machine.invoke(0,16)==16
        assert machine.invoke(1,16)==23


def test_call_and_entry_abi_validation():
    with pytest.raises(LLVMError,match='caller stack allocation'):
        compile_ir(READ,function='read')
    with pytest.raises(LLVMError,match='signature mismatch'):
        compile_ir(READ+'''define i32 @f() {
          %p = alloca inalloca i32
          %r = call i32 @read(ptr inalloca(i8) %p)
          ret i32 %r
        }''',function='f')
