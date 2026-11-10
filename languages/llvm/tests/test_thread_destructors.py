# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Thread exit before module cleanup, checked with fresh native processes."""
import ctypes
import itertools
import shutil
import subprocess

import pytest

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_checks import driver, invoke_native
from test_new_delete import CPP_LINK
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap, ExecutionBoundExceeded
from build_examples import DEMOS, demo_options

LIMITS=Limits(max_steps=16,max_call_depth=6)
HOOKS=['__cxa_thread_atexit','__cxa_thread_atexit_impl']


def native_module(tmp_path,text,function,arity):
    clang=shutil.which('clang')
    if not clang:pytest.skip('Clang unavailable')
    if not hasattr(ctypes.CDLL(None),'__cxa_thread_atexit_impl'):
        pytest.skip('native GNU TLS destruction runtime unavailable')
    source=tmp_path/'module.ll';source.write_text(text)
    main=tmp_path/'driver.c';main.write_text(driver(function,arity))
    path=tmp_path/'native'
    subprocess.run([clang,'-O0','-fuse-init-array',str(source),str(main),*CPP_LINK,'-o',str(path)],check=True,capture_output=True)
    return path


@pytest.mark.parametrize('function,arity',[('tls_exit_order',2),('tls_finalize_scope',1),('tls_nested_registration',1)])
@pytest.mark.parametrize('hook',HOOKS)
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_thread_order_finalize_scope_and_new_registrations_native(function,arity,hook,binary,optimize,pointer_model,tmp_path):
    text=(HERE/'examples/thread-destructors.ll').read_text()
    other=HOOKS[1-HOOKS.index(hook)]
    # Keep both declarations while using the chosen hook for every registration.
    text=text.replace('call i32 @'+other+'(', 'call i32 @'+hook+'(')
    native=native_module(tmp_path,text,function,arity)
    with font(tmp_path,bitcode(text) if binary else text,function=function,optimize=optimize,pointer_model=pointer_model,limits=LIMITS) as machine:
        for x in [0,3,0xffffffff,5,3]:
            for choose in ([0,1] if arity==2 else [0]):
                args=[x,choose] if arity==2 else [x]
                expected=(x+7)&0xffffffff if arity==2 else 0 if function=='tls_finalize_scope' else x
                assert machine.invoke(*args)==invoke_native(native,args)==expected
        assert machine.manifest['thread_destructor_runtime']=='bounded-shape-local-v1'
        assert machine.manifest['destructor_order']=='thread-local-then-reverse-registration-then-module-priority'


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_indirect_registration_hooks_native(binary,optimize,tmp_path):
    text=(HERE/'examples/thread-destructors.ll').read_text()
    text=text.replace(' %r0=call i32 @__cxa_thread_atexit_impl(ptr @record,ptr @a,ptr @dso)',
      ' %hook=select i1 %with_second,ptr @__cxa_thread_atexit,ptr @__cxa_thread_atexit_impl\n %r0=call i32 %hook(ptr @record,ptr @a,ptr @dso)',1)
    native=native_module(tmp_path,text,'tls_exit_order',2)
    with font(tmp_path,bitcode(text) if binary else text,function='tls_exit_order',optimize=optimize,limits=LIMITS) as machine:
        for x,choose in itertools.product([0,3,0xffffffff],[0,1]):
            assert machine.invoke(x,choose)==invoke_native(native,[x,choose])==(x+7)&0xffffffff


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_nested_explicit_finalize_does_not_consume_tls_entries_native(binary,optimize,tmp_path):
    text=(HERE/'examples/thread-destructors.ll').read_text()+'\n@other=global i8 0\n'
    text=text.replace(' call void @record(ptr %p)\n %r=call', ' call void @record(ptr %p)\n call void @__cxa_finalize(ptr @other)\n %r=call')
    before,body=text.split('define i32 @tls_nested_registration',1)
    body=body.replace('ptr @a,ptr @dso','ptr @a,ptr @other').replace('ptr @b,ptr @dso','ptr @b,ptr @other')
    text=before+'define i32 @tls_nested_registration'+body
    native=native_module(tmp_path,text,'tls_nested_registration',1)
    with font(tmp_path,bitcode(text) if binary else text,function='tls_nested_registration',optimize=optimize,limits=LIMITS) as machine:
        for x in [0,3,0xffffffff]:assert machine.invoke(x)==invoke_native(native,[x])==x


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_null_finalize_leaves_thread_callbacks_pending_native(binary,optimize,tmp_path):
    text=(HERE/'examples/thread-destructors.ll').read_text().replace('call void @__cxa_finalize(ptr @dso)', 'call void @__cxa_finalize(ptr null)')
    native=native_module(tmp_path,text,'tls_finalize_scope',1)
    with font(tmp_path,bitcode(text) if binary else text,function='tls_finalize_scope',optimize=optimize,limits=LIMITS) as machine:
        for x in [0,3,0xffffffff]:assert machine.invoke(x)==invoke_native(native,[x])==0


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_tls_callback_can_register_ordinary_cleanup_for_the_later_phase_native(binary,optimize,tmp_path):
    text=(HERE/'examples/thread-destructors.ll').read_text()+'\n@called=global i1 false\n'
    text=text.replace(' br i1 %same,label %ok,label %bad', '%marked=load i1,ptr @called\n %ready=and i1 %same,%marked\n br i1 %ready,label %ok,label %bad')
    text=text.replace(' %r=call i32 @__cxa_thread_atexit_impl(ptr @record,ptr @c,ptr @dso)',
                      ' %r=call i32 @__cxa_thread_atexit_impl(ptr @record,ptr @c,ptr @dso)\n %ordinary=call i32 @__cxa_atexit(ptr @mark,ptr null,ptr @dso)')
    text+='''define internal void @mark(ptr %p){store i1 true,ptr @called
call void @check(ptr null)
ret void}'''
    native=native_module(tmp_path,text,'tls_nested_registration',1)
    with font(tmp_path,bitcode(text) if binary else text,function='tls_nested_registration',optimize=optimize,limits=LIMITS) as machine:
        for x in [0,3,0xffffffff]:assert machine.invoke(x)==invoke_native(native,[x])==x


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_tls_cleanup_precedes_module_destructors_native(binary,optimize,tmp_path):
    text=(HERE/'examples/thread-destructors.ll').read_text()
    text=text.replace(' %v=call i32 @__cxa_atexit(ptr @check,ptr null,ptr @dso)','')
    text+='''\n@llvm.global_dtors=appending global [1 x {i32,ptr,ptr}] [{i32,ptr,ptr} {i32 65535,ptr @module_check,ptr null}]
define internal void @module_check(){call void @check(ptr null)
ret void}'''
    native=native_module(tmp_path,text,'tls_nested_registration',1)
    with font(tmp_path,bitcode(text) if binary else text,function='tls_nested_registration',optimize=optimize,limits=LIMITS) as machine:
        for x in [0,3,0xffffffff]:assert machine.invoke(x)==invoke_native(native,[x])==x


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_constructor_can_register_the_current_tls_instance_native(binary,optimize,tmp_path):
    text='''@value=thread_local global i32 7,align 4
@dso=global i8 0
@llvm.global_ctors=appending global [1 x {i32,ptr,ptr}] [{i32,ptr,ptr} {i32 65535,ptr @initialize,ptr null}]
declare i32 @__cxa_thread_atexit_impl(ptr,ptr,ptr)
declare void @llvm.trap()
define internal void @destroy(ptr %p){%x=load i32,ptr %p
%good=icmp eq i32 %x,11
br i1 %good,label %ok,label %bad
bad:call void @llvm.trap()
unreachable
ok:ret void}
define internal void @initialize(){%r=call i32 @__cxa_thread_atexit_impl(ptr @destroy,ptr @value,ptr @dso)
ret void}
define i32 @compute(i32 %x){store i32 %x,ptr @value
ret i32 %x}'''
    native=native_module(tmp_path,text,'compute',1)
    with font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize,limits=LIMITS) as machine:
        assert machine.invoke(11)==invoke_native(native,[11])==11
        assert invoke_native(native,[3]) is None
        with pytest.raises(WasmTrap,match='explicit_trap'):machine.invoke(3)
        assert machine.invoke(11)==11


def simple_registration(hook='__cxa_thread_atexit_impl'):
    return f'''declare i32 @{hook}(ptr,ptr,ptr)
define void @noop(ptr %p){{ret void}}
define i32 @compute(){{%r=call i32 @{hook}(ptr @noop,ptr null,ptr null)
ret i32 7}}'''


@pytest.mark.parametrize('hook',HOOKS)
@pytest.mark.parametrize('bad',['null','poison','data','signature'])
def test_invalid_thread_callback_diagnostics(hook,bad,tmp_path):
    text=simple_registration(hook)
    if bad in ('null','poison'):text=text.replace('ptr @noop,ptr null',f'ptr {bad},ptr null')
    elif bad=='data':text='@data=global i32 0\n'+text.replace('ptr @noop,ptr null','ptr @data,ptr null')
    else:text=text.replace('define void @noop(ptr %p){ret void}','define i32 @noop(ptr %p){ret i32 0}')
    with font(tmp_path,text,function='compute') as machine:
        with pytest.raises(WasmTrap,match='invalid_destructor'):machine.invoke()


@pytest.mark.parametrize('hook',HOOKS)
@pytest.mark.parametrize('bad',['result','arity','cc','weak','nobuiltin'])
@pytest.mark.parametrize('optimize',[False,True])
def test_thread_hooks_require_standard_builtin_signatures(hook,bad,optimize):
    text=simple_registration(hook)
    if bad=='result':text=text.replace('declare i32 @','declare i64 @').replace('%r=call i32 @','%r=call i64 @')
    elif bad=='arity':text=text.replace('(ptr,ptr,ptr)','(ptr,ptr)').replace('ptr @noop,ptr null,ptr null','ptr @noop,ptr null')
    elif bad=='cc':text=text.replace('declare i32 @','declare fastcc i32 @').replace('%r=call i32 @','%r=call fastcc i32 @')
    elif bad=='weak':text=text.replace('declare i32 @','declare extern_weak i32 @')
    else:text=text.replace('(ptr,ptr,ptr)', '(ptr,ptr,ptr) nobuiltin')
    with pytest.raises(LLVMError):compile_ir(text,function='compute',optimize=optimize)


def test_thread_and_module_cleanup_share_pending_budget(tmp_path):
    text=simple_registration().replace('define void @noop','declare i32 @__cxa_atexit(ptr,ptr,ptr)\ndefine void @noop')
    text=text.replace('ret i32 7}', '%s=call i32 @__cxa_atexit(ptr @noop,ptr null,ptr null)\nret i32 7}')
    with font(tmp_path,text,function='compute',limits=Limits(max_destructors=1)) as machine:
        with pytest.raises(ExecutionBoundExceeded,match='destructors'):machine.invoke()
    with font(tmp_path,text,function='compute',limits=Limits(max_destructors=2)) as machine:assert machine.invoke()==7


def test_thread_finalizer_step_bound_and_recursive_registrations(tmp_path):
    text=simple_registration().replace('ret i32 7}', '%s=call i32 @__cxa_thread_atexit_impl(ptr @noop,ptr null,ptr null)\nret i32 7}')
    with font(tmp_path,text,function='compute',limits=Limits(max_finalizer_steps=1)) as machine:
        with pytest.raises(ExecutionBoundExceeded,match='finalizer_steps'):machine.invoke()
    text=simple_registration().replace('define void @noop(ptr %p){ret void}', '''define void @noop(ptr %p){
%r=call i32 @__cxa_thread_atexit_impl(ptr @noop,ptr null,ptr null)
ret void}''')
    with font(tmp_path,text,function='compute',limits=Limits(max_finalizer_steps=2)) as machine:
        with pytest.raises(ExecutionBoundExceeded,match='finalizer_steps'):machine.invoke()


@pytest.mark.parametrize('optimize',[False,True])
def test_registration_after_tls_phase_is_guarded_support_diagnostic(optimize,tmp_path):
    text=simple_registration().replace('define void @noop','declare i32 @__cxa_atexit(ptr,ptr,ptr)\ndefine void @noop')
    text=text[:text.index('define i32 @compute')]+'''define void @late(ptr %p){
%r=call i32 @__cxa_thread_atexit_impl(ptr @noop,ptr null,ptr null)
ret void}
define i32 @compute(i1 %run){br i1 %run,label %register,label %done
register:%r=call i32 @__cxa_atexit(ptr @late,ptr null,ptr null)
br label %done
done:ret i32 7}'''
    with font(tmp_path,text,function='compute',optimize=optimize,limits=LIMITS) as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='late_thread_destructor'):machine.invoke(1)
        assert machine.invoke(0)==7


def test_termination_skips_tls_callbacks():
    text=simple_registration().replace('define void @noop(ptr %p){ret void}', 'define void @noop(ptr %p){store i32 0,ptr null\nret void}')
    text='declare void @llvm.trap()\n'+text.replace('ret i32 7}', 'call void @llvm.trap()\nret i32 7}')
    assert evaluate(compile_ir(text,function='compute'),[])[1]=={'trap.explicit_trap'}


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_actual_clang_cpp_tls_guards_and_exit_callbacks(level,binary,optimize,tmp_path):
    compiler=shutil.which('clang++')
    if not compiler:pytest.skip('Clang C++ unavailable')
    source=HERE/'examples/thread-destructors.cpp'
    base=[compiler,'-std=c++17',f'-O{level}','-fno-exceptions','-fno-rtti','-Xclang','-disable-lifetime-markers',str(source)]
    path=tmp_path/('thread.bc' if binary else 'thread.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    main=tmp_path/'main.cpp'
    main.write_text('''#include <cstdio>
#include <cstdlib>
#include <csignal>
extern "C" unsigned tls_cpp_order(unsigned,unsigned),tls_cpp_shared(unsigned),tls_cpp_trap(unsigned);
static void stopped(int s){_Exit(128+s);}
int main(int,char**v){signal(SIGILL,stopped);signal(SIGTRAP,stopped);signal(SIGABRT,stopped);
unsigned x=strtoul(v[2],nullptr,10),which=strtoul(v[3],nullptr,10);
unsigned r=v[1][0]=='o'?tls_cpp_order(x,which):v[1][0]=='s'?tls_cpp_shared(x):tls_cpp_trap(x);
printf("%u",r);}
''')
    native=tmp_path/'native';subprocess.run(base+[str(main),'-o',str(native)],check=True,capture_output=True)
    for name,code in [('tls_cpp_order','o'),('tls_cpp_shared','s'),('tls_cpp_trap','t')]:
        with font(tmp_path,path,function=name,optimize=optimize,limits=Limits(max_steps=16,max_call_depth=6,max_memory_bytes=128 if level==0 else 64)) as machine:
            for x,which in itertools.product([0,3,5,13,0xffffffff],[0,1]):
                args=[x,which] if code=='o' else [x]
                expected=invoke_native(native,[code,x,which])
                if expected is None:
                    with pytest.raises(WasmTrap,match='explicit_trap'):machine.invoke(*args)
                else:assert machine.invoke(*args)==expected


THREAD_DEMOS=[d for d in DEMOS if d[1] in ('thread-destructors.ll','clang-thread-destructors.ll')]
@pytest.mark.parametrize('name,path,function,args,expected',THREAD_DEMOS)
def test_thread_cleanup_bitcode_reproduces_bundled_fonts(name,path,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/path.replace('.ll','.bc'),function=function,**demo_options(path)) as machine:
        assert machine.invoke(*args)==expected
        assert (tmp_path/'test.ttf').read_bytes()==(HERE/'fonts'/(name+'.ttf')).read_bytes()
        assert (tmp_path/'test.json').read_bytes()==(HERE/'fonts'/(name+'.json')).read_bytes()
