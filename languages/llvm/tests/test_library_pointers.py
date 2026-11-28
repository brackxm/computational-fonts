# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Closed indirect dispatch to supported font-runtime library implementations."""
import ctypes
import os
import random
import re
import shutil
import subprocess
import sys

import pytest

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_vectors import native_vector
from test_byte_library import comparison_source, search_source
from test_objectsize import checked_source
from test_checks import llvm_executable, invoke_native
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap, ExecutionBoundExceeded
from fontcircuit.gsub.circuit import ResourceLimit


def indirect(text,name,function='compute'):
    """Keep a real two-target call site, including a definition and a library."""
    match=re.search(r'declare (\w+) @'+re.escape(name)+r'\(([^)]*)\)',text)
    result,signature=match.groups();types=signature.split(',') if signature else []
    parameters=','.join(t+f' %a{i}' for i,t in enumerate(types))
    arguments=','.join(t+f' %a{i}' for i,t in enumerate(types))
    text=re.sub(r'(define [^\n]+ @'+re.escape(function)+r'\()','\\1i1 %which,',text)
    call=re.search(r'(%[-\w.]+=call '+re.escape(result)+r' )@'+re.escape(name)+r'\(',text)
    assert call
    text=text[:call.start()]+'''%index=zext i1 %which to i64
%cell=getelementptr [2 x ptr],ptr @callbacks,i64 0,i64 %index
%callback=load ptr,ptr %cell
'''+call[1]+'%callback('+text[call.end():]
    return text+f'''
@callbacks=constant [2 x ptr] [ptr @{name},ptr @forward]
define {result} @forward({parameters}){{%v=call {result} @{name}({arguments})
ret {result} %v}}'''


@pytest.mark.parametrize('name',['memcmp','bcmp','strcmp','strncmp','memchr','strlen','strnlen'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_library_comparison_search_callbacks_native(name,binary,optimize,tmp_path):
    compare=name in ('memcmp','bcmp','strcmp','strncmp')
    text=indirect(comparison_source(name) if compare else search_source(name),name)
    rng=random.Random(149)
    with native_vector(tmp_path,text) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for which in [0,1]:
            for n in [0,1,4,8,9]:
                for _ in range(4):
                    args=(which,rng.getrandbits(64),rng.getrandbits(64) if compare else rng.getrandbits(32),n)
                    assert machine.invoke(*args)==native(*args)
        assert machine.manifest['library_function_addresses']==[name]
        assert set(machine.manifest['indirect_calls'][0]['targets'])=={name,'forward'}


@pytest.mark.parametrize('op',['memcpy','memmove','memset'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_library_copy_fill_callbacks_and_pointer_results_native(op,binary,optimize,tmp_path):
    text=f'''declare ptr @{op}(ptr,{'i32' if op=='memset' else 'ptr'},i64)
define i64 @compute(i64 %x,i32 %byte,i64 %n){{%a=alloca i64
%b=alloca i64
store i64 %x,ptr %a
store i64 0,ptr %b
%r=call ptr @{op}(ptr %b,{'i32 %byte' if op=='memset' else 'ptr %a'},i64 %n)
%okay=icmp eq ptr %r,%b
%v=load i64,ptr %b
%out=select i1 %okay,i64 %v,i64 -1
ret i64 %out}}'''
    text=indirect(text,op)
    with native_vector(tmp_path,text) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for which in [0,1]:
            for n in range(9):
                for byte in [0,255,256,0xffffffff]:
                    args=(which,0x0102030405060708,byte,n)
                    assert machine.invoke(*args)==native(*args)
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(0,0,0,9)


@pytest.mark.parametrize('op',['memcpy','memmove','memset'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_fortified_library_callbacks_native_and_bounds(op,binary,optimize,tmp_path):
    name='__'+op+'_chk';text=indirect(checked_source(op),name,function='f')
    # checked_source returns the first two destination bytes after the call.
    with native_vector(tmp_path,text,function='f') as native,font(tmp_path,bitcode(text) if binary else text,function='f',optimize=optimize) as machine:
        for which in [0,1]:
            for n in range(8 if op=='memmove' else 9): assert machine.invoke(which,n,42)==native(which,n,42)
        with pytest.raises(WasmTrap,match='buffer_overflow'): machine.invoke(0,8 if op=='memmove' else 9,42)


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_guard_runtime_function_pointer_table_native(binary,optimize,tmp_path):
    text='''declare i32 @__cxa_guard_acquire(ptr)
declare void @__cxa_guard_release(ptr)
declare void @__cxa_guard_abort(ptr)
@actions=constant [2 x ptr] [ptr @__cxa_guard_release,ptr @__cxa_guard_abort]
define i32 @compute(i1 %retry){%guard=alloca i64,align 8
store i64 0,ptr %guard
%acquire=select i1 %retry,ptr @__cxa_guard_acquire,ptr @__cxa_guard_acquire
%first=call i32 %acquire(ptr %guard)
%index=zext i1 %retry to i64
%p=getelementptr [2 x ptr],ptr @actions,i64 0,i64 %index
%action=load ptr,ptr %p
call void %action(ptr %guard)
%again=call i32 %acquire(ptr %guard)
%needs=icmp ne i32 %again,0
br i1 %needs,label %finish,label %done
finish: call void @__cxa_guard_release(ptr %guard)
br label %done
done: %byte=load i8,ptr %guard
%complete=icmp ne i8 %byte,0
%d=zext i1 %complete to i32
%ds=shl i32 %d,8
%s=shl i32 %again,1
%r0=or i32 %first,%s
%r=or i32 %r0,%ds
ret i32 %r}'''
    flags=('-lc++',) if sys.platform=='darwin' else ('-lstdc++',)
    with native_vector(tmp_path,text,link_flags=flags) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for retry in [0,1]: assert machine.invoke(retry)==native(retry)==257+2*retry
        assert machine.manifest['cxx_guard_runtime']=='single-thread-guard64'


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_indirect_abort_stops_caller_native(binary,optimize,tmp_path):
    text='''declare void @abort()
@state=global i32 0
@callbacks=constant [2 x ptr] [ptr @okay,ptr @abort]
define void @okay(){store i32 42,ptr @state
ret void}
define i32 @compute(i1 %bad){store i32 0,ptr @state
%i=zext i1 %bad to i64
%p=getelementptr [2 x ptr],ptr @callbacks,i64 0,i64 %i
%f=load ptr,ptr %p
call void %f()
%out=select i1 %bad,ptr null,ptr @state
%v=load i32,ptr %out
ret i32 %v}'''
    native=llvm_executable(tmp_path,text)
    with font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        assert machine.invoke(0)==invoke_native(native,[0])==42
        assert invoke_native(native,[1]) is None
        with pytest.raises(WasmTrap,match='abort'): machine.invoke(1)
        assert evaluate(compile_ir(text,function='compute',optimize=optimize),[1])[1]=={'trap.abort'}


@pytest.mark.parametrize('mode',['global','memory','atomic','phi'])
@pytest.mark.parametrize('optimize',[False,True])
def test_library_pointer_identity_provenance_and_selection_native(mode,optimize,tmp_path):
    selection={'global':'%f=load ptr,ptr @chosen',
               'memory':'%cell=alloca ptr\n%from=alloca ptr\nstore ptr @strlen,ptr %from\ncall void @llvm.memcpy.p0.p0.i64(ptr %cell,ptr %from,i64 8,i1 false)\n%f=load ptr,ptr %cell',
               'atomic':'%f=atomicrmw xchg ptr @chosen,ptr @strlen seq_cst,align 8',
               'phi':'br i1 %which,label %yes,label %no\nyes: br label %done\nno: br label %done\ndone: %f=phi ptr [@strlen,%yes],[@strlen,%no]'}[mode]
    text=f'''declare i64 @strlen(ptr)
declare void @llvm.memcpy.p0.p0.i64(ptr,ptr,i64,i1)
@chosen=global ptr @strlen,align 8
@text=constant [4 x i8] c"abc\\00"
define i64 @compute(i1 %which){{{selection}
%same=icmp eq ptr %f,@strlen
%r=call i64 %f(ptr @text)
%out=select i1 %same,i64 %r,i64 -1
ret i64 %out}}'''
    with native_vector(tmp_path,text) as native,font(tmp_path,text,function='compute',optimize=optimize) as machine:
        for which in [0,1]: assert machine.invoke(which)==native(which)==3


@pytest.mark.parametrize('attribute',['nobuiltin','"no-builtins"','"no-builtin-strlen"'])
@pytest.mark.parametrize('optimize',[False,True])
def test_indirect_library_builtin_controls(attribute,optimize):
    body=(' '+attribute if attribute!='nobuiltin' else '')
    call=(' nobuiltin' if attribute=='nobuiltin' else '')
    text=f'''declare i64 @strlen(ptr)
define i64 @custom(ptr %p){{ret i64 42}}
define i64 @compute(i1 %which){body}{{%f=select i1 %which,ptr @strlen,ptr @custom
%r=call i64 %f(ptr null){call}
ret i64 %r}}'''
    with pytest.raises(LLVMError,match='nobuiltin'): compile_ir(text,function='compute',optimize=optimize)


@pytest.mark.parametrize('optimize',[False,True])
def test_callees_can_exclude_disabled_library_implementation(optimize,tmp_path):
    text='''declare i64 @strlen(ptr) nobuiltin
define i64 @custom(ptr %p){ret i64 42}
define i64 @compute(i1 %which){%f=select i1 %which,ptr @strlen,ptr @custom
%r=call i64 %f(ptr null),!callees !0
ret i64 %r}
!0=!{ptr @custom}'''
    with font(tmp_path,text,function='compute',optimize=optimize) as machine:
        assert machine.invoke(0)==42
        with pytest.raises(WasmTrap,match='invalid_indirect_call'): machine.invoke(1)


@pytest.mark.parametrize('declaration,name',[
    ('declare i64 @strlen(ptr,i32)','strlen'),
    ('declare fastcc i64 @strlen(ptr)','strlen'),
    ('declare ptr @memcpy(ptr,ptr,i32)','memcpy'),
    ('declare extern_weak i64 @strlen(ptr)','strlen'),
    ('declare i32 @abort()','abort'),
    ('declare i64 @strlen(ptr) addrspace(1)','strlen'),
    ('declare i64 @unknown(ptr)','unknown'),
])
@pytest.mark.parametrize('optimize',[False,True])
def test_unsupported_library_addresses_are_rejected_before_optimization(declaration,name,optimize):
    text=declaration+f'\n@cell=constant ptr @{name}\ndefine i1 @compute(){{%f=load ptr,ptr @cell\n%r=icmp eq ptr %f,null\nret i1 %r}}'
    with pytest.raises(LLVMError): compile_ir(text,function='compute',optimize=optimize)
    if declaration=='declare i64 @strlen(ptr,i32)':
        for attribute in ['nest','inreg','byref(i8)','inalloca(i8)']:
            bad=text.replace(declaration,f'declare i64 @strlen(ptr {attribute})')
            with pytest.raises(LLVMError,match='standard ccc signature'): compile_ir(bad,function='compute',optimize=optimize)


@pytest.mark.parametrize('which',[0,1])
def test_library_declaration_attributes_are_selected(which,tmp_path):
    text='''declare i64 @strnlen(ptr noundef,i64)
define i64 @safe(ptr %p,i64 %n){ret i64 42}
define i64 @compute(i1 %which){%f=select i1 %which,ptr @strnlen,ptr @safe
%r=call i64 %f(ptr poison,i64 0)
ret i64 %r}'''
    with font(tmp_path,text,function='compute') as machine:
        if which:
            with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(which)
        else: assert machine.invoke(which)==42


@pytest.mark.parametrize('target',['null','poison','data','offset'])
def test_invalid_library_callback_targets_are_diagnostics(target,tmp_path):
    pointer={'null':'null','poison':'poison','data':'@s','offset':'%off'}[target]
    text=f'''declare i64 @strlen(ptr)
@s=constant [4 x i8] c"abc\\00"
define i64 @compute(i1 %bad){{%off=getelementptr i8,ptr @strlen,i64 1
%f=select i1 %bad,ptr {pointer},ptr @strlen
%r=call i64 %f(ptr @s)
ret i64 %r}}'''
    with font(tmp_path,text,function='compute') as machine:
        assert machine.invoke(0)==3
        with pytest.raises(WasmTrap,match='invalid_indirect_call'): machine.invoke(1)


@pytest.mark.parametrize('contract',['readonly','return'])
def test_unselected_library_effects_and_return_contracts_are_suppressed(contract,tmp_path):
    text=('''declare ptr @memset(ptr,i32,i64)
define ptr @safe(ptr %p,i32 %b,i64 %n){ret ptr %p}
@s=constant [8 x i8] zeroinitializer
define i8 @compute(i1 %which){%f=select i1 %which,ptr @memset,ptr @safe
%r=call ptr %f(ptr @s,i32 42,i64 8)
ret i8 7}''' if contract=='readonly' else '''declare nonnull noundef ptr @memchr(ptr,i32,i64)
define ptr @safe(ptr %p,i32 %b,i64 %n){ret ptr null}
@s=constant i8 7
define i8 @compute(i1 %which){%f=select i1 %which,ptr @memchr,ptr @safe
%r=call ptr %f(ptr @s,i32 0,i64 1)
ret i8 7}''')
    with font(tmp_path,text,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='readonly_memory' if contract=='readonly' else 'undefined_behavior'): machine.invoke(1)


@pytest.mark.parametrize('optimize',[False,True])
def test_defined_library_callbacks_keep_custom_bodies_native(optimize,tmp_path):
    text='''define i64 @strlen(ptr %p){ret i64 42}
define i64 @other(ptr %p){ret i64 99}
define i64 @compute(i1 %which){%f=select i1 %which,ptr @strlen,ptr @other
%r=call i64 %f(ptr null) nobuiltin
ret i64 %r}'''
    with native_vector(tmp_path,text) as native,font(tmp_path,text,function='compute',optimize=optimize) as machine:
        assert machine.invoke(1)==native(1)==42
        assert machine.invoke(0)==native(0)==99
        assert 'library_function_addresses' not in machine.manifest
        if optimize: assert machine.manifest['optimization_skipped']['functions']==['strlen']


def test_library_targets_count_toward_limits_and_keep_call_frames_bounded(tmp_path):
    text='''declare i64 @strlen(ptr)
define i64 @custom(ptr %p){ret i64 42}
@s=constant [2 x i8] c"a\\00"
define i64 @compute(i1 %which){%f=select i1 %which,ptr @custom,ptr @strlen
%r=call i64 %f(ptr @s)
ret i64 %r}'''
    with pytest.raises(ResourceLimit,match='max_indirect_targets'): compile_ir(text,function='compute',limits=Limits(max_indirect_targets=1))
    with font(tmp_path,text,function='compute',limits=Limits(max_call_depth=1)) as machine:
        assert machine.invoke(0)==1
        with pytest.raises(ExecutionBoundExceeded,match='call_depth'): machine.invoke(1)


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_inert_personality_native_and_real_eh_rejected(binary,optimize,tmp_path):
    text='''define i32 @personality(...){ret i32 0}
define i32 @compute(i32 %x) personality ptr @personality {%r=add i32 %x,7
ret i32 %r}'''
    with native_vector(tmp_path,text) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for x in [0,1,0xffffffff]: assert machine.invoke(x)==native(x)==(x+7)&0xffffffff
        assert machine.manifest['inert_personality_functions']==['compute']
    exceptional='''declare i32 @personality(...)
define i32 @callee(){ret i32 7}
define i32 @compute() personality ptr @personality {%r=invoke i32 @callee() to label %ok unwind label %fail
ok: ret i32 %r
fail: %e=landingpad {ptr,i32} cleanup
resume {ptr,i32} %e}'''
    with pytest.raises(LLVMError,match='unsupported exception personality'):
        compile_ir(bitcode(exceptional) if binary else exceptional,function='compute',optimize=optimize)


@pytest.mark.parametrize('language,level',[('clang',0),('clang',1),('rust',1)])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_frontend_library_function_tables_native(language,level,binary,optimize,tmp_path):
    rust=language=='rust';compiler=(os.environ.get('RUSTC') or shutil.which('rustc')) if rust else shutil.which('clang')
    if not compiler: pytest.skip(language+' unavailable')
    base=([compiler,'--edition=2021','-C','opt-level=1','-C','panic=abort',str(HERE/'examples/library-pointers.rs')] if rust
          else [compiler,f'-O{level}',str(HERE/'examples/library-pointers.c')])
    library=tmp_path/'callbacks.dylib';ir=tmp_path/('callbacks.bc' if binary else 'callbacks.ll')
    subprocess.run(base+(['--crate-type=cdylib','--cfg','native_reference'] if rust else ['-shared','-fPIC'])+['-o',str(library)],check=True,capture_output=True)
    subprocess.run(base+(['--crate-type=lib','--emit='+('llvm-bc' if binary else 'llvm-ir')] if rust else ['-emit-llvm','-c' if binary else '-S'])+['-o',str(ir)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library));rng=random.Random(151)
    entries=[('library_copy',[32,64,32],64),('library_equal',[32,64,64,32],32),('library_length',[32,64],64),('library_fill',[32,64,32,32],64)]
    for name,widths,result in entries:
        function=('rust_' if rust else '')+name;f=getattr(native,function)
        f.argtypes=[ctypes.c_uint64 if w==64 else ctypes.c_uint32 for w in widths];f.restype=ctypes.c_uint64 if result==64 else ctypes.c_uint32
        with font(tmp_path,ir,function=function,optimize=optimize,limits=Limits(max_steps=32,max_memory_bytes=128 if level==0 else 64)) as machine:
            cases=[[rng.getrandbits(w) for w in widths] for _ in range(25)]
            for which in range(4):
                for n in range(10):
                    cases.append([which,0x0102030405060708,n] if name=='library_copy' else [which,0xffff,0xffff,n] if name=='library_equal' else [which,0x0102030405060708] if name=='library_length' else [which,0,42,n])
            for args in cases: assert machine.invoke(*args)==f(*args),(function,args)


@pytest.mark.parametrize('language',['clang','rust'])
@pytest.mark.parametrize('name,args,expected',[
    ('library_copy',(3,0x0102030405060708,4),0x05060708),
    ('library_equal',(1,0x0102030405060708,0x0102030405060708,8),1),
    ('library_length',(0,0x010203),3),
    ('library_fill',(1,0,42,3),0x7f7f7f),
])
def test_bundled_library_pointer_bitcode_reproduces_text_fonts(language,name,args,expected,tmp_path):
    path=HERE/'fonts'/(language+'_'+name+'.ttf')
    function=('rust_' if language=='rust' else '')+name
    with font(tmp_path,HERE/'examples'/(language+'-library-pointers.bc'),function=function,limits=Limits(max_steps=32)) as machine:
        assert machine.invoke(*args)==expected
        assert (tmp_path/'test.ttf').read_bytes()==path.read_bytes()
