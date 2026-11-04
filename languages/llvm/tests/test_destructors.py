# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Shape-local C/C++ cleanup, compared with fresh native processes."""
import itertools
import json
import shutil
import subprocess

import pytest

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_checks import llvm_executable, invoke_native, driver
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap, ExecutionBoundExceeded
from fontcircuit.gsub.circuit import ResourceLimit


DECLS = '''declare i32 @__cxa_atexit(ptr,ptr,ptr)
declare void @__cxa_finalize(ptr)
declare i32 @atexit(ptr)
@state=global i32 0
@a=global i32 0
@b=global i32 0
@dso_a=global i8 0
@dso_b=global i8 0
define void @record(ptr %p){%x=load i32,ptr %p
%old=load i32,ptr @state
%shift=mul i32 %old,10
%next=add i32 %shift,%x
store i32 %next,ptr @state
ret void}
'''


def native_module(tmp_path,source):
    # llvmlite's target defaults to legacy .ctors/.dtors on ELF. This host's
    # startup objects use init/fini arrays; let Clang configure that native ABI.
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    path = tmp_path/'module.ll'; path.write_text(source)
    main = tmp_path/'driver.c'; main.write_text(driver('compute',1))
    native = tmp_path/'native'
    subprocess.run([compiler,'-O0','-fuse-init-array',str(path),str(main),'-o',str(native)],check=True,capture_output=True)
    return native


def runtime_source(mode):
    registrations = '''%r0=call i32 @__cxa_atexit(ptr @record,ptr @a,ptr @dso_a)
%r1=call i32 @__cxa_atexit(ptr @record,ptr @b,ptr @dso_b)'''
    finish = 'call void @__cxa_finalize(ptr null)'
    if mode=='selected': finish = '''%d=select i1 %which,ptr @dso_a,ptr @dso_b
call void @__cxa_finalize(ptr %d)'''
    if mode=='repeat': finish += '\ncall void @__cxa_finalize(ptr null)'
    if mode=='conditional':
        registrations = '''%r0=call i32 @__cxa_atexit(ptr @record,ptr @a,ptr @dso_a)
br i1 %which,label %yes,label %join
yes: %r1=call i32 @__cxa_atexit(ptr @record,ptr @b,ptr @dso_b)
br label %join
join:; continue'''
    if mode=='plain':
        registrations = '%r0=call i32 @atexit(ptr @plain_a)\n%r1=call i32 @atexit(ptr @plain_b)'
    extra = '''define void @plain_a(){call void @record(ptr @a)
ret void}
define void @plain_b(){call void @record(ptr @b)
ret void}
''' if mode=='plain' else ''
    return DECLS+extra+f'''define i32 @compute(i32 %x,i32 %y,i32 %choose){{
%which=icmp ne i32 %choose,0
store i32 %x,ptr @a
store i32 %y,ptr @b
{registrations}
{finish}
%v=load i32,ptr @state
ret i32 %v}}'''


@pytest.mark.parametrize('mode',['all','selected','repeat','conditional','plain'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_reverse_order_dso_filter_once_and_predication_native(mode,binary,optimize,tmp_path):
    source = runtime_source(mode)
    reference = llvm_executable(tmp_path,source,arity=3)
    with font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize,
              limits=Limits(max_call_depth=4)) as machine:
        for x,y,choose in itertools.product([0,3,0xffffffff],[2,7],[0,1]):
            expected = (x if choose else y) if mode=='selected' else x if mode=='conditional' and not choose else (10*y+x)&0xffffffff
            assert machine.invoke(x,y,choose)==invoke_native(reference,[x,y,choose])==expected
        assert machine.manifest['destructor_runtime']=='bounded-shape-local-v1'


@pytest.mark.parametrize('reentrant',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_callbacks_register_new_cleanup_and_nested_finalize_native(reentrant,optimize,tmp_path):
    nested = 'call void @__cxa_finalize(ptr null)' if reentrant else ''
    source = DECLS+f'''define void @outer(ptr %p){{
call void @record(ptr %p)
%r=call i32 @__cxa_atexit(ptr @record,ptr @b,ptr @dso_b)
{nested}
ret void}}
define i32 @compute(i32 %x,i32 %y){{
store i32 %x,ptr @a
store i32 %y,ptr @b
%r0=call i32 @__cxa_atexit(ptr @record,ptr @a,ptr @dso_a)
%r1=call i32 @__cxa_atexit(ptr @outer,ptr @a,ptr @dso_a)
call void @__cxa_finalize(ptr null)
call void @__cxa_finalize(ptr null)
%v=load i32,ptr @state
ret i32 %v}}'''
    reference = llvm_executable(tmp_path,source,arity=2)
    with font(tmp_path,source,function='compute',optimize=optimize,limits=Limits(max_call_depth=5)) as machine:
        for x,y in [(1,2),(3,7),(0xffffffff,2)]:
            assert machine.invoke(x,y)==invoke_native(reference,[x,y])==(101*x+10*y)&0xffffffff


@pytest.mark.parametrize('kind',['registered','plain','module','section'])
@pytest.mark.parametrize('optimize',[False,True])
def test_automatic_cleanup_termination_and_fresh_return_snapshot_native(kind,optimize,tmp_path):
    declarations = 'declare void @abort()\n'
    body = 'define void @stop(){call void @abort()\nret void}\n'
    entry = ''
    if kind=='registered':
        declarations += 'declare i32 @__cxa_atexit(ptr,ptr,ptr)\n'
        body += 'define void @stop_arg(ptr %p){call void @stop()\nret void}\n'
        entry = '%r=call i32 @__cxa_atexit(ptr @stop_arg,ptr null,ptr null)'
    elif kind=='plain':
        declarations += 'declare i32 @atexit(ptr)\n'
        entry = '%r=call i32 @atexit(ptr @stop)'
    elif kind=='module':
        declarations += '@llvm.global_dtors=appending global [1 x {i32,ptr,ptr}] [{i32,ptr,ptr} {i32 101,ptr @stop,ptr null}]\n'
    else: declarations += '@fini=constant ptr @stop,section ".fini_array.00101"\n'
    source = declarations+body+f'''define i32 @compute(i32 %run){{
%yes=icmp ne i32 %run,0
br i1 %yes,label %cleanup,label %done
cleanup: {entry}
br label %done
done: ret i32 42}}'''
    reference = native_module(tmp_path,source) if kind in ('module','section') else llvm_executable(tmp_path,source)
    with font(tmp_path,source,function='compute',optimize=optimize) as machine:
        if kind in ('registered','plain'):
            assert machine.invoke(0)==invoke_native(reference,[0])==42
        assert invoke_native(reference,[1]) is None
        with pytest.raises(WasmTrap,match='abort'): machine.invoke(1)
        if kind in ('registered','plain'): assert machine.invoke(0)==42


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_module_dtor_priority_alias_and_ctors_native(binary,optimize,tmp_path):
    source = '''declare void @llvm.trap()
@state=global i32 0
@alias=alias void(),ptr @second
@llvm.global_ctors=appending global [1 x {i32,ptr,ptr}] [{i32,ptr,ptr} {i32 101,ptr @ctor,ptr null}]
@llvm.global_dtors=appending global [3 x {i32,ptr,ptr}] [
 {i32,ptr,ptr} {i32 101,ptr @verify,ptr null},
 {i32,ptr,ptr} {i32 202,ptr @alias,ptr null},
 {i32,ptr,ptr} {i32 303,ptr @first,ptr null}]
define void @ctor(){store i32 1,ptr @state
ret void}
define void @first(){%x=load i32,ptr @state
%y=mul i32 %x,10
%z=add i32 %y,3
store i32 %z,ptr @state
ret void}
define void @second(){%x=load i32,ptr @state
%y=mul i32 %x,10
%z=add i32 %y,2
store i32 %z,ptr @state
ret void}
define void @verify(){%x=load i32,ptr @state
%ok=icmp eq i32 %x,132
br i1 %ok,label %done,label %bad
bad: call void @llvm.trap()
br label %done
done: ret void}
define i32 @compute(i32 %x){%v=load i32,ptr @state
%r=add i32 %v,%x
ret i32 %r}'''
    reference = native_module(tmp_path,source)
    with font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for x in [0,7,0xffffffff]: assert machine.invoke(x)==invoke_native(reference,[x])==(x+1)&0xffffffff
        assert [x['priority'] for x in machine.manifest['destructors']]==[303,202,101]


@pytest.mark.parametrize('section',['.fini_array','__DATA,__mod_term_func','__DATA_CONST,__mod_term_func'])
def test_fini_arrays_execute_backwards(section,tmp_path):
    source = f'''declare void @llvm.trap()
@state=global i8 0
@fini=constant [3 x ptr] [ptr @verify,ptr @second,ptr @first],section "{section}",align 8
define void @first(){{store i8 3,ptr @state
ret void}}
define void @second(){{%a=load i8,ptr @state
%b=mul i8 %a,10
%c=add i8 %b,2
store i8 %c,ptr @state
ret void}}
define void @verify(){{%v=load i8,ptr @state
%ok=icmp eq i8 %v,32
br i1 %ok,label %done,label %bad
bad: call void @llvm.trap()
br label %done
done: ret void}}
define i32 @compute(i32 %x){{ret i32 %x}}'''
    reference = native_module(tmp_path,source.replace(section,'.fini_array'))
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(7)==invoke_native(reference,[7])==7


def test_sret_is_captured_before_cleanup_and_termination_skips_cleanup(tmp_path):
    source = '''@saved=global ptr null
@llvm.global_dtors=appending global [1 x {i32,ptr,ptr}] [{i32,ptr,ptr} {i32 101,ptr @clobber,ptr null}]
define void @clobber(){%p=load ptr,ptr @saved
store i32 77,ptr %p
ret void}
define void @compute(ptr sret(i32) %out){store ptr %out,ptr @saved
store i32 42,ptr %out
ret void}'''
    with font(tmp_path,source,function='compute') as machine: assert machine.invoke()==42
    source = source.replace('define void @compute(ptr sret(i32) %out){',
                            'declare void @abort()\ndefine void @compute(ptr sret(i32) %out){call void @abort()\n')
    assert evaluate(compile_ir(source,function='compute'),[])[1]=={'trap.abort'}


@pytest.mark.parametrize('bad',['null','poison','data','offset','wrong_signature','external'])
def test_invalid_callbacks_are_diagnosed_when_registered(bad,tmp_path):
    callback = {'null':'null','poison':'poison','data':'@a','offset':'getelementptr (i8,ptr @record,i64 1)',
                'wrong_signature':'@wrong','external':'@__cxa_finalize'}[bad]
    source = DECLS+f'''define i32 @wrong(ptr %p){{ret i32 7}}
define i32 @compute(i32 %run){{
%yes=icmp ne i32 %run,0
br i1 %yes,label %reg,label %done
reg: %r=call i32 @__cxa_atexit(ptr {callback},ptr @a,ptr null)
br label %done
done: ret i32 7}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='invalid_destructor'): machine.invoke(1)


def test_pending_capacity_reuse_finalizer_steps_and_call_depth(tmp_path):
    source = runtime_source('all')
    with font(tmp_path,source,function='compute',limits=Limits(max_destructors=1)) as machine:
        with pytest.raises(ExecutionBoundExceeded,match='destructors'): machine.invoke(1,2,0)
    with font(tmp_path,source,function='compute',limits=Limits(max_finalizer_steps=1)) as machine:
        with pytest.raises(ExecutionBoundExceeded,match='finalizer_steps'): machine.invoke(1,2,0)
    reused = source.replace('%r1=call i32 @__cxa_atexit',
                            'call void @__cxa_finalize(ptr null)\n%r1=call i32 @__cxa_atexit')
    with font(tmp_path,reused,function='compute',limits=Limits(max_destructors=1)) as machine:
        assert machine.invoke(1,2,0)==12
    with font(tmp_path,source,function='compute',limits=Limits(max_call_depth=1)) as machine:
        with pytest.raises(ExecutionBoundExceeded,match='call_depth'): machine.invoke(1,2,0)


@pytest.mark.parametrize('nested',[False,True])
def test_unbounded_cleanup_registration_is_diagnosed(nested,tmp_path):
    source = DECLS+f'''define void @again(ptr %p){{
%r=call i32 @__cxa_atexit(ptr @again,ptr null,ptr null)
{'call void @__cxa_finalize(ptr null)' if nested else ''}
ret void}}
define i32 @compute(){{%r=call i32 @__cxa_atexit(ptr @again,ptr null,ptr null)
call void @__cxa_finalize(ptr null)
ret i32 7}}'''
    expected = 'call_depth' if nested else 'finalizer_steps'
    with font(tmp_path,source,function='compute',limits=Limits(max_finalizer_steps=3)) as machine:
        with pytest.raises(ExecutionBoundExceeded,match=expected): machine.invoke()


@pytest.mark.parametrize('registered',[False,True])
def test_poison_finalization_handle_is_guarded_even_on_empty_lists(registered,tmp_path):
    register = '%r=call i32 @__cxa_atexit(ptr @record,ptr @a,ptr null)' if registered else ''
    source = DECLS+f'''define i32 @compute(i32 %run){{
{register}
%yes=icmp ne i32 %run,0
br i1 %yes,label %bad,label %done
bad: call void @__cxa_finalize(ptr poison)
br label %done
done: ret i32 7}}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1)


def test_cleanup_cannot_read_an_expired_registration_argument(tmp_path):
    source = DECLS+'''define void @register_local(){%p=alloca i32
store i32 3,ptr %p
%r=call i32 @__cxa_atexit(ptr @record,ptr %p,ptr null)
ret void}
define i32 @compute(){call void @register_local()
ret i32 7}'''
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke()


def test_new_callbacks_for_other_dsos_wait_for_matching_finalization_native(tmp_path):
    source = DECLS+'''define void @outer(ptr %p){call void @record(ptr %p)
%r=call i32 @__cxa_atexit(ptr @record,ptr @b,ptr @dso_b)
call void @__cxa_finalize(ptr @dso_a)
ret void}
define i32 @compute(i32 %x,i32 %y){store i32 %x,ptr @a
store i32 %y,ptr @b
%r0=call i32 @__cxa_atexit(ptr @record,ptr @a,ptr @dso_a)
%r1=call i32 @__cxa_atexit(ptr @outer,ptr @a,ptr @dso_a)
call void @__cxa_finalize(ptr @dso_a)
%v=load i32,ptr @state
ret i32 %v}'''
    reference = llvm_executable(tmp_path,source,arity=2)
    with font(tmp_path,source,function='compute') as machine:
        for x,y in [(3,7),(0xffffffff,2)]:
            assert machine.invoke(x,y)==invoke_native(reference,[x,y])==(11*x)&0xffffffff


@pytest.mark.parametrize('name',['__cxa_atexit','__cxa_finalize','atexit'])
@pytest.mark.parametrize('optimize',[False,True])
def test_runtime_signatures_builtin_controls_and_custom_bodies(name,optimize,tmp_path):
    result,parameters,arguments,body = {
        '__cxa_atexit':('i32','ptr,ptr,ptr','ptr null,ptr null,ptr null','ret i32 42'),
        '__cxa_finalize':('void','ptr','ptr null','ret void'),
        'atexit':('i32','ptr','ptr null','ret i32 42'),
    }[name]
    source = f'declare {result} @{name}({parameters})\ndefine i32 @compute(){{%r=call {result} @{name}({arguments})\nret i32 7}}'
    if result=='void': source = source.replace('%r=call','call')
    with pytest.raises(LLVMError,match='nobuiltin'):
        compile_ir(source.replace('\ndefine ',' nobuiltin\ndefine ',1),function='compute',optimize=optimize)
    with pytest.raises(LLVMError,match='standard ccc signature'):
        compile_ir(source.replace('declare ','declare fastcc ',1).replace('call ','call fastcc ',1),function='compute',optimize=optimize)
    parameters = ','.join(t+f' %p{i}' for i,t in enumerate(parameters.split(',')))
    source = source.replace(f'declare {result} @{name}('+','.join(['ptr']*len(arguments.split(',')))+')',
                            f'define {result} @{name}({parameters}){{{body}}}')
    program = compile_ir(source,function='compute',optimize=optimize)
    assert evaluate(program,[])==((7,),set())
    assert 'destructor_runtime' not in program.metadata
    if optimize: assert program.metadata['optimization_skipped']['functions']==[name]


@pytest.mark.parametrize('storage',['external global i32','external thread_local global i8','external global i8, !absolute_symbol !0'])
def test_dso_handle_declarations_remain_narrow(storage):
    source = DECLS+f'''@__dso_handle={storage}
define i32 @compute(){{%r=call i32 @__cxa_atexit(ptr @record,ptr @a,ptr @__dso_handle)
ret i32 7}}
!0=!{{i64 0,i64 1}}'''
    with pytest.raises(LLVMError,match='__dso_handle'): compile_ir(source,function='compute')


def test_static_destructor_budget_and_validation_include_uncalled_cleanup():
    source = '''@llvm.global_dtors=appending global [2 x {i32,ptr,ptr}] [
{i32,ptr,ptr} {i32 101,ptr @d,ptr null},{i32,ptr,ptr} {i32 202,ptr @d,ptr null}]
define void @d(){ret void}
define i32 @compute(){ret i32 7}'''
    with pytest.raises(ResourceLimit,match='max_destructors'):
        compile_ir(source,function='compute',limits=Limits(max_destructors=1))
    with pytest.raises(LLVMError,match='unsupported instruction'):
        compile_ir(source.replace('define void @d(){ret void}',
                                  'define void @d(){%x=ptrtoint ptr null to i64\nret void}'),function='compute')


@pytest.mark.parametrize('plain',[False,True])
def test_registration_success_returns_zero_native(plain,tmp_path):
    declaration = 'declare i32 @atexit(ptr)' if plain else 'declare i32 @__cxa_atexit(ptr,ptr,ptr)'
    callback = 'define void @cleanup(){ret void}' if plain else 'define void @cleanup(ptr %p){ret void}'
    call = 'call i32 @atexit(ptr @cleanup)' if plain else 'call i32 @__cxa_atexit(ptr @cleanup,ptr null,ptr null)'
    source = declaration+'\n'+callback+f'\ndefine i32 @compute(i32 %unused){{%r={call}\nret i32 %r}}'
    reference = llvm_executable(tmp_path,source)
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==invoke_native(reference,[0])==0


def test_startup_function_address_space_is_checked():
    source = '''@fini=constant ptr addrspace(1) @cleanup,section ".fini_array"
define void @cleanup() addrspace(1){ret void}
define i32 @compute(){ret i32 7}'''
    with pytest.raises(LLVMError,match='default-space'): compile_ir(source,function='compute')


def test_module_teardown_registration_is_drained_before_exit_native(tmp_path):
    source = '''declare i32 @__cxa_atexit(ptr,ptr,ptr)
declare void @llvm.trap()
@bad=global i32 0
@llvm.global_dtors=appending global [1 x {i32,ptr,ptr}] [{i32,ptr,ptr} {i32 101,ptr @register,ptr null}]
define void @cleanup(ptr %p){%v=load i32,ptr %p
%ok=icmp eq i32 %v,0
br i1 %ok,label %done,label %fail
fail: call void @llvm.trap()
br label %done
done: ret void}
define void @register(){%r=call i32 @__cxa_atexit(ptr @cleanup,ptr @bad,ptr null)
ret void}
define i32 @compute(i32 %x){store i32 %x,ptr @bad
ret i32 7}'''
    reference = native_module(tmp_path,source)
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==invoke_native(reference,[0])==7
        assert invoke_native(reference,[1]) is None
        with pytest.raises(WasmTrap,match='explicit_trap'): machine.invoke(1)
        assert machine.invoke(0)==7


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_clang_cpp_destructors_match_fresh_native_processes(level,binary,optimize,tmp_path):
    compiler = shutil.which('clang++')
    if not compiler: pytest.skip('Clang C++ unavailable')
    source = HERE/'examples/destructors.cpp'
    base = [compiler,'-std=c++17',f'-O{level}','-fno-exceptions','-fno-rtti',
            '-Xclang','-disable-lifetime-markers',str(source)]
    path = tmp_path/('destructors.bc' if binary else 'destructors.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    main = tmp_path/'driver.cpp'
    main.write_text('''#include <cstdio>
#include <cstdlib>
#include <csignal>
extern "C" unsigned local_cleanup(unsigned,unsigned),conditional_cleanup(unsigned,unsigned,unsigned);
extern "C" unsigned scoped_cleanup(unsigned,unsigned,unsigned),nested_cleanup(unsigned,unsigned),automatic_cleanup(unsigned);
static void stopped(int s){_Exit(128+s);}
int main(int,char**v){signal(SIGILL,stopped);signal(SIGTRAP,stopped);signal(SIGABRT,stopped);
unsigned a=strtoul(v[2],nullptr,10),b=strtoul(v[3],nullptr,10),which=strtoul(v[4],nullptr,10);
unsigned r=v[1][0]=='l'?local_cleanup(a,b):v[1][0]=='c'?conditional_cleanup(which,a,b):
 v[1][0]=='s'?scoped_cleanup(which,a,b):v[1][0]=='n'?nested_cleanup(a,b):automatic_cleanup(a);
printf("%u",r);}
''')
    reference = tmp_path/'native'
    subprocess.run(base+[str(main),'-o',str(reference)],check=True,capture_output=True)
    for name,code in [('local_cleanup','l'),('conditional_cleanup','c'),('scoped_cleanup','s'),
                      ('nested_cleanup','n'),('automatic_cleanup','a')]:
        limits = Limits(max_steps=32,max_call_depth=6,max_memory_bytes=128 if level==0 else 64)
        with font(tmp_path,path,function=name,optimize=optimize,limits=limits) as machine:
            for a,b,which in itertools.product([0,3,0xffffffff],[2,7],[0,1]):
                args = (which,a,b) if code in ('c','s') else (a,) if code=='a' else (a,b)
                expected = invoke_native(reference,[code,a,b,which])
                if expected is None:
                    with pytest.raises(WasmTrap,match='explicit_trap'): machine.invoke(*args)
                else: assert machine.invoke(*args)==expected,(name,args)
            if code!='s': assert machine.manifest['dso_handle']=='shape-local-token'


@pytest.mark.parametrize('source,function,args,expected',[
    ('clang-destructors','local_cleanup',(3,7),73),
    ('clang-destructors','conditional_cleanup',(0,3,7),3),
    ('clang-destructors','scoped_cleanup',(1,3,7),3),
    ('clang-destructors','nested_cleanup',(3,7),373),
    ('clang-destructors','automatic_cleanup',(3,),4),
    ('module-destructors','dtor_order',(7,),8),
    ('atexit','exit_order',(3,7),73),
    ('destructor-dispatch','register_cleanup',(1,7),7),
])
def test_bundled_cleanup_bitcode_reproduces_text_fonts(source,function,args,expected,tmp_path):
    prefix = 'cpp_' if source=='clang-destructors' else 'llvm_'
    with font(tmp_path,HERE/'examples'/(source+'.bc'),function=function,
              limits=Limits(max_steps=32,max_call_depth=6)) as machine:
        assert machine.invoke(*args)==expected
        bundled = HERE/'fonts'/(prefix+function+'.ttf')
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
        assert machine.manifest==json.loads(bundled.with_suffix('.json').read_text())


@pytest.mark.parametrize('optimize',[False,True])
def test_runtime_library_callback_dispatch_native(optimize,tmp_path):
    source = (HERE/'examples/destructor-dispatch.ll').read_text().replace('@register_cleanup(','@compute(')
    reference = llvm_executable(tmp_path,source,arity=2)
    with font(tmp_path,source,function='compute',optimize=optimize) as machine:
        for which,x in itertools.product([0,1],[0,7,0xffffffff]):
            assert machine.invoke(which,x)==invoke_native(reference,[which,x])==(x if which else 0)
        assert machine.manifest['library_function_addresses']==['__cxa_atexit']
