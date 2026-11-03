# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Terminating checks, inert hints, pointer identities and strict C++ vtables."""
import ctypes
import os
import random
import re
import shutil
import signal
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_vectors import native_vector
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap


def driver(function,arity,signed=False):
    t='int' if signed else 'unsigned'
    args=','.join(f'({t})strtoull(v[{i+1}],0,10)' for i in range(arity))
    # Catch native trap/abort signals inside C, avoiding crash reports and core
    # dumps. A Python signal handler cannot safely catch synchronous C traps.
    return f'''#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
extern {t} {function}({','.join([t]*arity)});
static void stopped(int s){{_Exit(128+s);}}
int main(int n,char**v){{signal(SIGILL,stopped);signal(SIGTRAP,stopped);signal(SIGABRT,stopped);
printf("%u",(unsigned){function}({args}));return 0;}}
'''


def llvm_executable(tmp_path,source,function='compute',arity=1):
    compiler=shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    llvm.initialize_native_target();llvm.initialize_native_asmprinter()
    with llvm.parse_assembly(source) as module:
        module.verify();module.triple=llvm.get_default_triple()
        with llvm.Target.from_default_triple().create_target_machine(opt=0) as target:
            obj=tmp_path/'native.o';obj.write_bytes(target.emit_object(module))
    main=tmp_path/'driver.c';main.write_text(driver(function,arity))
    path=tmp_path/'native'
    subprocess.run([compiler,str(obj),str(main),'-o',str(path)],check=True,capture_output=True)
    return path


def invoke_native(path,args):
    p=subprocess.run([str(path),*map(str,args)],capture_output=True,text=True,timeout=5)
    if p.returncode==0: return int(p.stdout)
    assert p.returncode in [128+s for s in (signal.SIGILL,signal.SIGTRAP,signal.SIGABRT)],p
    assert not p.stdout
    return None


@pytest.mark.parametrize('kind',['trap','ubsantrap','abort'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_terminating_call_stops_callee_and_caller_native(kind,binary,optimize,tmp_path):
    name='abort' if kind=='abort' else 'llvm.'+kind
    params='i8' if kind=='ubsantrap' else '';arguments='i8 37' if params else ''
    text=f'''declare void @{name}({params})
define noundef i32 @inner(i1 %bad){{br i1 %bad,label %fail,label %ok
fail: call void @{name}({arguments})
store i32 0,ptr null
ret i32 poison
ok: ret i32 17}}
define noundef i32 @compute(i1 %bad){{%r=call noundef i32 @inner(i1 %bad)
%v=add i32 %r,1
ret i32 %v}}'''
    native=llvm_executable(tmp_path,text)
    with font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        assert machine.invoke(0)==invoke_native(native,[0])==18
        assert invoke_native(native,[1]) is None
        error={'trap':'explicit_trap','ubsantrap':'ubsantrap','abort':'abort'}[kind]
        with pytest.raises(WasmTrap,match=error): machine.invoke(1)
        assert machine.invoke(0)==18  # No termination state survives a shape.
    p=compile_ir(text,function='compute',optimize=optimize)
    assert evaluate(p,[1])[1]=={'trap.'+error}


@pytest.mark.parametrize('site',['indirect','constructor','sret','loop'])
@pytest.mark.parametrize('optimize',[False,True])
def test_halt_suppresses_post_trap_memory_contracts_and_limits(site,optimize,tmp_path):
    prefix='declare void @llvm.trap()\n'
    if site=='indirect':
        text=prefix+'''define noundef i32 @stop(i1 %bad){call void @llvm.trap()
ret i32 poison}
define i32 @okay(i1 %bad){ret i32 42}
define i32 @compute(i1 %bad){%f=select i1 %bad,ptr @stop,ptr @okay
%r=call noundef i32 %f(i1 %bad)
ret i32 %r}'''
    elif site=='constructor':
        text=prefix+'''@llvm.global_ctors=appending global [1 x {i32,ptr,ptr}] [{i32,ptr,ptr} {i32 65535,ptr @init,ptr null}]
define void @init(){call void @llvm.trap()
ret void}
define i32 @compute(i1 %bad){%x=load i32,ptr null
ret i32 %x}'''
    elif site=='sret':
        text=prefix+'''define void @compute(ptr sret(i32) %out,i1 %bad){br i1 %bad,label %fail,label %ok
fail: call void @llvm.trap()
ret void
ok: store i32 42,ptr %out
ret void}'''
    else:
        text=prefix+'''define i32 @compute(i1 %bad){br i1 %bad,label %fail,label %ok
fail: call void @llvm.trap()
br label %loop
loop: br label %loop
ok: ret i32 42}'''
    p=compile_ir(text,function='compute',optimize=optimize,limits=Limits(max_steps=2))
    assert evaluate(p,[1])[1]=={'trap.explicit_trap'}
    with font(tmp_path,text,function='compute',optimize=optimize,limits=Limits(max_steps=2)) as machine:
        with pytest.raises(WasmTrap,match='explicit_trap'): machine.invoke(1)
        if site!='constructor': assert machine.invoke(0)==42


@pytest.mark.parametrize('code',[0,1,20,127,128,255])
@pytest.mark.parametrize('binary',[False,True])
def test_ubsan_codes_are_recorded(code,binary,tmp_path):
    text=f'''declare void @llvm.ubsantrap(i8)
define i32 @compute(){{call void @llvm.ubsantrap(i8 {code})
unreachable}}'''
    with font(tmp_path,bitcode(text) if binary else text,function='compute') as machine:
        with pytest.raises(WasmTrap,match='ubsantrap'): machine.invoke()
        assert machine.manifest['ubsantrap_codes']==[code]


@pytest.mark.parametrize('rw,locality,cache',[(r,l,c) for r in [0,1] for l in range(4) for c in [0,1]])
@pytest.mark.parametrize('optimize',[False,True])
def test_prefetch_is_nonfaulting_hint_native(rw,locality,cache,optimize,tmp_path):
    text=f'''declare void @llvm.prefetch.p0(ptr,i32,i32,i32)
declare void @llvm.donothing()
define i32 @compute(i32 %x){{%p=alloca i32
store i32 %x,ptr %p
call void @llvm.prefetch.p0(ptr %p,i32 {rw},i32 {locality},i32 {cache})
call void @llvm.donothing()
%r=add i32 %x,7
ret i32 %r}}'''
    with native_vector(tmp_path,text) as native,font(tmp_path,text,function='compute',optimize=optimize) as machine:
        for x in [0,1,0xffffffff,0x80000000]: assert machine.invoke(x)==native(x)==(x+7)&0xffffffff
    # No memory access or pointer-UB flag is introduced by the hint itself.
    for pointer in ['null','poison']:
        invalid=text.replace('ptr %p,i32 '+str(rw),'ptr '+pointer+',i32 '+str(rw))
        with font(tmp_path,invalid,function='compute',optimize=optimize) as machine: assert machine.invoke(42)==49
    invalid=text.replace('call void @llvm.prefetch.p0(ptr %p,',
                         '%outside=getelementptr i8,ptr %p,i64 -1\ncall void @llvm.prefetch.p0(ptr %outside,')
    with font(tmp_path,invalid,function='compute',optimize=optimize) as machine: assert machine.invoke(42)==49


@pytest.mark.parametrize('name',['llvm.launder.invariant.group.p0','llvm.strip.invariant.group.p0','llvm.ssa.copy.p0'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_pointer_identity_preserves_aliases_callbacks_and_poison(name,binary,optimize,tmp_path):
    text=f'''@data=global i32 0
declare ptr @{name}(ptr)
define i32 @inc(i32 %x){{%r=add i32 %x,3
ret i32 %r}}
define i32 @compute(i32 %x){{%p=call ptr @{name}(ptr @data)
store i32 %x,ptr %p
%q=call ptr @{name}(ptr @inc)
%v=load i32,ptr @data
%r=call i32 %q(i32 %v)
ret i32 %r}}'''
    # SSA copy is a temporary optimizer intrinsic, not a native codegen API.
    reference=re.sub(r'call ptr @llvm\.ssa\.copy\.p0\(ptr ([^\n]+)\)',r'getelementptr i8,ptr \1,i64 0',text)
    with native_vector(tmp_path,reference) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for x in [0,7,0xffffffff,0x80000000]: assert machine.invoke(x)==native(x)==(x+3)&0xffffffff
    poisoned=f'''declare ptr @{name}(ptr)
define i1 @compute(){{%p=call ptr @{name}(ptr poison)
%r=icmp eq ptr %p,null
ret i1 %r}}'''
    with font(tmp_path,poisoned,function='compute',optimize=optimize) as machine:
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke()


@pytest.mark.parametrize('shape',['i1','i3','i8','i33','i65','i128','<4 x i8>','<2 x i65>'])
@pytest.mark.parametrize('optimize',[False,True])
def test_ssa_copy_values_native(shape,optimize,tmp_path):
    suffix=re.sub(r'<(\d+) x (i\d+)>',r'v\1\2',shape)
    text=f'''declare {shape} @llvm.ssa.copy.{suffix}({shape})
define {shape} @compute({shape} %x){{%r=call {shape} @llvm.ssa.copy.{suffix}({shape} %x)
ret {shape} %r}}'''
    reference=f'define {shape} @compute({shape} %x){{ret {shape} %x}}'
    count=(int(re.match(r'<(\d+)',shape)[1]) if shape.startswith('<') else 1)
    width=int(re.search(r'i(\d+)',shape)[1]);registers=count*((width+63)//64)
    args=[(1<<min(64,width))-1]*registers
    if width%64 and width>64:
        for i in range(1,registers,2):args[i]=(1<<(width-64))-1
    with native_vector(tmp_path,reference) as native,font(tmp_path,text,function='compute',optimize=optimize) as machine:
        assert machine.invoke(*args)==native(*args)


@pytest.mark.parametrize('bounds,index',[('-16, 8',16),('0, 24',0),('-8, 16',8)])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_constant_inrange_gep_address_calculation_native(bounds,index,binary,optimize,tmp_path):
    text=f'''@data=global [6 x i32] [i32 7,i32 11,i32 13,i32 17,i32 19,i32 23]
define i32 @compute(i32 %x){{%p=select i1 true,ptr getelementptr inbounds inrange({bounds}) (i8,ptr @data,i64 {index}),ptr null
%r=load i32,ptr %p,align 4
%v=add i32 %r,%x
ret i32 %v}}'''
    with native_vector(tmp_path,text) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for x in [0,42,0xffffffff]: assert machine.invoke(x)==native(x)


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_function_and_module_attribute_group_slots_can_differ(binary,optimize,tmp_path):
    text='''declare void @llvm.donothing()
define i8 @extra(){call void @llvm.donothing() cold
ret i8 0}
define i8 @a(i8 %x){ret i8 %x}
define i8 @b(i8 %x){%r=add i8 %x,1
ret i8 %r}
define i8 @compute(i1 %which,i8 %x){%p=select i1 %which,ptr @a,ptr @b
%r=call i8 %p(i8 %x) nounwind,!callees !0,!range !1
ret i8 %r}
!0=!{ptr @a,ptr @b}
!1=!{i8 0,i8 16}'''
    with llvm.parse_assembly(text) as module:
        call=next(i for b in module.get_function('compute').blocks for i in b.instructions if i.opcode=='call')
        module_call=next(line for line in str(module).splitlines() if '%r = call' in line)
        assert re.search(r'#\d+',str(call))[0]!=re.search(r'#\d+',module_call)[0]
    with native_vector(tmp_path,text) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for which in [0,1]:
            for x in range(8): assert machine.invoke(which,x)==native(which,x)
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(1,16)


@pytest.mark.parametrize('binary',[False,True])
def test_inrange_like_quoted_names_are_literal(binary,tmp_path):
    text='''@"inrange(-16, 8)"=constant [2 x i32] [i32 7,i32 11]
define i32 @compute(){%v=load i32,ptr getelementptr inbounds ([2 x i32],ptr @"inrange(-16, 8)",i64 0,i64 1)
ret i32 %v}'''
    with font(tmp_path,bitcode(text) if binary else text,function='compute') as machine:
        assert machine.invoke()==11
        assert 'inrange_gep' not in machine.manifest


@pytest.mark.parametrize('name',['abort','llvm.debugtrap','llvm.prefetch.p1','llvm.launder.invariant.group.p1'])
def test_unsupported_signatures_and_operations_are_explicit(name):
    text={'abort':'declare i32 @abort()\ndefine i8 @compute(){%r=call i32 @abort()\nret i8 7}',
          'llvm.debugtrap':'declare void @llvm.debugtrap()\ndefine i8 @compute(){call void @llvm.debugtrap()\nret i8 7}',
          'llvm.prefetch.p1':'declare void @llvm.prefetch.p1(ptr addrspace(1),i32,i32,i32)\ndefine i8 @compute(){call void @llvm.prefetch.p1(ptr addrspace(1) null,i32 0,i32 3,i32 1)\nret i8 7}',
          'llvm.launder.invariant.group.p1':'declare ptr addrspace(1) @llvm.launder.invariant.group.p1(ptr addrspace(1))\ndefine i8 @compute(){%p=call ptr addrspace(1) @llvm.launder.invariant.group.p1(ptr addrspace(1) null)\nret i8 7}'}[name]
    with pytest.raises(LLVMError): compile_ir(text,function='compute')


@pytest.mark.parametrize('hint',['i32 %x,i32 3,i32 1','i32 2,i32 3,i32 1','i32 0,i32 4,i32 1','i32 0,i32 3,i32 2'])
@pytest.mark.parametrize('optimize',[False,True])
def test_invalid_prefetch_hints_rejected_before_optimization(hint,optimize):
    text=f'declare void @llvm.prefetch.p0(ptr,i32,i32,i32)\ndefine i8 @compute(i32 %x){{call void @llvm.prefetch.p0(ptr null,{hint})\nret i8 7}}'
    with pytest.raises(LLVMError): compile_ir(text,function='compute',optimize=optimize)


@pytest.mark.parametrize('optimize',[False,True])
def test_defined_abort_uses_body_and_nobuiltin_declarations_reject(optimize,tmp_path):
    text='''@value=global i32 0
define void @abort(){store i32 42,ptr @value
ret void}
define i32 @compute(){call void @abort() nobuiltin
%r=load i32,ptr @value
ret i32 %r}'''
    with native_vector(tmp_path,text) as native,font(tmp_path,text,function='compute',optimize=optimize) as machine:
        assert machine.invoke()==native()==42
        assert 'termination_model' not in machine.manifest
    invalid='declare void @abort()\ndefine i8 @compute(){call void @abort() nobuiltin\nret i8 7}'
    with pytest.raises(LLVMError,match='nobuiltin'): compile_ir(invalid,function='compute',optimize=optimize)


SANITIZE=['-fsanitize=signed-integer-overflow,shift,integer-divide-by-zero','-fsanitize-trap=all']


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_clang_sanitizer_traps_prefetch_and_indirect_calls_native(level,binary,optimize,tmp_path):
    compiler=shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    base=[compiler,f'-O{level}',*SANITIZE,str(HERE/'examples/checks.c')]
    ir=tmp_path/('checks.bc' if binary else 'checks.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(ir)],check=True,capture_output=True)
    entries=[('checked_sum',2,True,[(7,35),(0x7fffffff,1),(0x80000000,0xffffffff),(0xffffffff,1)]),
             ('checked_shift',2,True,[(3,4),(1,31),(1,32),(1,0xffffffff),(0xffffffff,1)]),
             ('checked_divide',2,True,[(19,3),(0xfffffff9,3),(7,0),(0x80000000,0xffffffff)]),
             ('guarded_mix',2,False,[(7,10),(11,10),(0xffffffff,0xffffffff)]),
             ('abort_guard',2,False,[(7,10),(11,10),(0xffffffff,0xffffffff)]),
             ('checked_call',3,False,[(1,7,10),(1,11,10),(0,11,10),(0,0xffffffff,2)]),
             ('prefetched',2,False,[(i,0xfffffff9) for i in range(5)])]
    for name,arity,signed,cases in entries:
        main=tmp_path/(name+'.c');main.write_text(driver(name,arity,signed));native=tmp_path/name
        subprocess.run(base+[str(main),'-o',str(native)],check=True,capture_output=True)
        with font(tmp_path,ir,function=name,optimize=optimize,limits=Limits(max_steps=32)) as machine:
            for args in cases:
                expected=invoke_native(native,args)
                if expected is None:
                    error='ubsantrap' if name.startswith('checked_') and name!='checked_call' else 'abort' if name=='abort_guard' else 'explicit_trap'
                    with pytest.raises(WasmTrap,match=error): machine.invoke(*args)
                else: assert machine.invoke(*args)==expected,(name,args)


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_rust_ffi_abort_and_nested_calls_native(binary,optimize,tmp_path):
    rust=os.environ.get('RUSTC') or shutil.which('rustc');clang=shutil.which('clang')
    if not rust or not clang:pytest.skip('Rust and Clang required')
    base=[rust,'--edition=2021','-C','opt-level=1','-C','panic=abort',str(HERE/'examples/checks.rs')]
    obj=tmp_path/'checks.o';ir=tmp_path/('checks.bc' if binary else 'checks.ll')
    subprocess.run(base+['--crate-type=lib','--emit=obj','-o',str(obj)],check=True,capture_output=True)
    subprocess.run(base+['--crate-type=lib','--emit='+('llvm-bc' if binary else 'llvm-ir'),'-o',str(ir)],check=True,capture_output=True)
    for name,arity,cases in [('rust_abort_guard',2,[(7,10),(11,10),(0xffffffff,0xffffffff)]),('rust_checked_call',3,[(1,7,10),(1,11,10),(0,11,10)])]:
        main=tmp_path/(name+'.c');main.write_text(driver(name,arity));native=tmp_path/name
        subprocess.run([clang,str(obj),str(main),'-o',str(native)],check=True,capture_output=True)
        with font(tmp_path,ir,function=name,optimize=optimize,limits=Limits(max_steps=32)) as machine:
            for args in cases:
                expected=invoke_native(native,args)
                if expected is None:
                    with pytest.raises(WasmTrap,match='abort'):machine.invoke(*args)
                else: assert machine.invoke(*args)==expected


@pytest.mark.parametrize('elf',[False,True])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_cpp_strict_vtables_and_reconstruction_native(elf,binary,optimize,tmp_path):
    compiler=shutil.which('clang++')
    if not compiler:pytest.skip('Clang C++ unavailable')
    base=[compiler,'-std=c++17','-O1','-fstrict-vtable-pointers','-fno-exceptions','-fno-rtti',str(HERE/'examples/objects.cpp')]
    library=tmp_path/'objects.dylib';ir=tmp_path/('objects.bc' if binary else 'objects.ll')
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    subprocess.run(base+(['-target','x86_64-unknown-linux-gnu'] if elf else [])+['-emit-llvm','-c' if binary else '-S','-o',str(ir)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library));rng=random.Random(139)
    for name in ['virtual_dispatch','virtual_reconstruct']:
        reference=getattr(native,name);reference.argtypes=[ctypes.c_uint32]*3;reference.restype=ctypes.c_uint32
        with font(tmp_path,ir,function=name,optimize=optimize,limits=Limits(max_steps=32,max_memory_bytes=128)) as machine:
            for args in [(0,7,10),(1,7,10),(0xffffffff,0xffffffff,1)]+[tuple(rng.getrandbits(32) for _ in range(3)) for _ in range(20)]:
                assert machine.invoke(*args)==reference(*args)
            assert machine.manifest['inrange_gep']=='assumption-only'


@pytest.mark.parametrize('name,file,function,args,expected',[
    ('clang_ubsan_sum','clang-checks.bc','checked_sum',(7,35),42),
    ('clang_ubsan_shift','clang-checks.bc','checked_shift',(3,4),48),
    ('clang_guarded_mix','clang-checks.bc','guarded_mix',(7,10),28),
    ('clang_checked_call','clang-checks.bc','checked_call',(1,7,10),37),
    ('clang_prefetched','clang-checks.bc','prefetched',(2,100),107),
    ('rust_abort_guard','rust-checks.bc','rust_abort_guard',(7,10),31),
    ('rust_checked_call','rust-checks.bc','rust_checked_call',(1,7,10),40),
    ('cpp_virtual_dispatch','clang-objects.bc','virtual_dispatch',(1,7,10),17),
    ('cpp_virtual_reconstruct','clang-objects.bc','virtual_reconstruct',(7,3,10),26),
])
def test_bundled_checks_bitcode_reproduces_text_fonts(name,file,function,args,expected,tmp_path):
    path=HERE/'fonts'/(name+'.ttf')
    with font(tmp_path,HERE/'examples'/file,function=function,limits=Limits(max_steps=32,max_memory_bytes=128 if file=='clang-objects.bc' else 64)) as machine:
        assert machine.invoke(*args)==expected
        assert (tmp_path/'test.ttf').read_bytes()==path.read_bytes()
