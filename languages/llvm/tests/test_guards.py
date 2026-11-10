# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Itanium guard64, native C++ local statics and real GSUB state transitions."""
import ctypes
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font
from test_bits_hints import bitcode
from test_vectors import native_vector
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap


def clangxx():
    compiler=shutil.which('clang++')
    if not compiler: pytest.skip('Clang C++ unavailable')
    return compiler


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('elf',[False,True])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_clang_default_local_statics_native_fresh_process(level,elf,binary,optimize,tmp_path):
    compiler=clangxx();src=HERE/'examples/guards.cpp'
    base=[compiler,'-std=c++17',f'-O{level}','-fno-exceptions','-fno-rtti',str(src)]
    driver=tmp_path/'driver.cpp'
    driver.write_text('''#include <cstdio>
#include <cstdlib>
extern "C" unsigned long long local_once(unsigned,unsigned),local_nested(unsigned,unsigned);
extern "C" unsigned local_conditional(unsigned,unsigned,unsigned),local_counts(unsigned,unsigned);
int main(int,char**v){unsigned a=strtoul(v[2],nullptr,10),b=strtoul(v[3],nullptr,10);
unsigned long long r=v[1][0]=='o'?local_once(a,b):v[1][0]=='n'?local_nested(a,b):v[1][0]=='c'?local_counts(a,b):local_conditional(strtoul(v[4],nullptr,10),a,b);
printf("%llu",r);}
''')
    executable=tmp_path/'native'
    subprocess.run(base+[str(driver),'-o',str(executable)],check=True,capture_output=True)
    path=tmp_path/('guards.bc' if binary else 'guards.ll')
    subprocess.run(base+(['-target','x86_64-unknown-linux-gnu'] if elf else [])+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    rng=random.Random(127)
    pairs=[(0,1),(7,99),(0xffffffff,0x80000000)]+[(rng.getrandbits(32),rng.getrandbits(32)) for _ in range(6)]
    for name,code in [('local_once','o'),('local_conditional','b'),('local_counts','c'),('local_nested','n')]:
        with font(tmp_path,path,function=name,optimize=optimize,limits=Limits(max_steps=32)) as machine:
            for a,b in pairs:
                for which in ([0,1] if code=='b' else [0]):
                    # A fresh process is essential: native function statics persist,
                    # whereas every shaping invocation starts with fresh globals.
                    expected=int(subprocess.check_output([str(executable),code,str(a),str(b),str(which)]))
                    values=(which,a,b) if code=='b' else (a,b)
                    assert machine.invoke(*values)==expected,(name,values)
            assert machine.manifest['cxx_guard_runtime']=='single-thread-guard64'


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_guard_acquire_release_abort_selected_storage_native(binary,optimize,tmp_path):
    source=(HERE/'examples/guards.ll').read_text()
    reference=tmp_path/'reference.cpp';library=tmp_path/'reference.dylib'
    reference.write_text('''extern "C" int __cxa_guard_acquire(long long*);
extern "C" void __cxa_guard_release(long long*),__cxa_guard_abort(long long*);
extern "C" unsigned check(unsigned which,unsigned retry){
alignas(8) long long guards[2]={};long long*p=&guards[which&1],*q=&guards[(which&1)^1];
unsigned first=__cxa_guard_acquire(p),during=*(unsigned char*)p;
if(retry) __cxa_guard_abort(p);else __cxa_guard_release(p);
unsigned second=__cxa_guard_acquire(p);if(second)__cxa_guard_release(p);
unsigned third=__cxa_guard_acquire(q);__cxa_guard_release(q);
unsigned fourth=__cxa_guard_acquire(p);
return first|(second<<1)|(third<<2)|(fourth<<3)|(during<<8)|(unsigned(*(unsigned char*)p)<<16)|(unsigned(*(unsigned char*)q)<<24);}
''')
    subprocess.run([clangxx(),'-O1','-shared','-fPIC',str(reference),'-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library)).check
    native.argtypes=[ctypes.c_uint32,ctypes.c_uint32];native.restype=ctypes.c_uint32
    # Also execute this very LLVM program linked with the native ABI runtime.
    # Each process gets fresh IR globals, matching the font invocation model.
    llvm.initialize_native_target();llvm.initialize_native_asmprinter()
    with llvm.parse_assembly(source) as module:
        module.triple=llvm.get_default_triple();module.verify()
        # Native executables may default to PIE, so the LLVM object must be PIC.
        with llvm.Target.from_default_triple().create_target_machine(opt=0,reloc='pic') as target:
            obj=tmp_path/'guard.o';obj.write_bytes(target.emit_object(module))
    driver=tmp_path/'driver.cpp';executable=tmp_path/'native'
    driver.write_text('''#include <cstdio>
extern "C" unsigned guard_retry(bool,bool);
int main(int,char**v){printf("%u",guard_retry(v[1][0]=='1',v[2][0]=='1'));}
''')
    subprocess.run([clangxx(),str(obj),str(driver),'-o',str(executable)],check=True,capture_output=True)
    with font(tmp_path,bitcode(source) if binary else source,function='guard_retry',optimize=optimize,limits=Limits(max_steps=32)) as machine:
        for which in [0,1]:
            for retry in [0,1]:
                llvm_result=int(subprocess.check_output([str(executable),str(which),str(retry)]))
                assert machine.invoke(which,retry)==native(which,retry)==llvm_result==0x01010005+2*retry


DECLS='''declare i32 @__cxa_guard_acquire(ptr)
declare void @__cxa_guard_release(ptr)
declare void @__cxa_guard_abort(ptr)
'''


@pytest.mark.parametrize('initial,body,error',[
    ('0','call void @__cxa_guard_release(ptr @g)','invalid_guard_transition'),
    ('0','call void @__cxa_guard_abort(ptr @g)','invalid_guard_transition'),
    ('1','call void @__cxa_guard_release(ptr @g)','invalid_guard_transition'),
    ('0','%a=call i32 @__cxa_guard_acquire(ptr @g)\n%b=call i32 @__cxa_guard_acquire(ptr @g)','recursive_static_initialization'),
    ('0','%a=call i32 @__cxa_guard_acquire(ptr @g)\ncall void @__cxa_guard_release(ptr @g)\ncall void @__cxa_guard_release(ptr @g)','invalid_guard_transition'),
    ('2','%a=call i32 @__cxa_guard_acquire(ptr @g)','unsupported_guard_state'),
    ('65536','%a=call i32 @__cxa_guard_acquire(ptr @g)','unsupported_guard_state'),
    ('poison','%a=call i32 @__cxa_guard_acquire(ptr @g)','unsupported_poison_guard'),
])
@pytest.mark.parametrize('optimize',[False,True])
def test_invalid_guard_states_are_predicated(initial,body,error,optimize,tmp_path):
    source=f'''@g=global i64 {initial},align 8
{DECLS}
define i8 @compute(i1 %run){{br i1 %run,label %yes,label %done
yes: {body}
br label %done
done: ret i8 7}}'''
    with font(tmp_path,source,function='compute',optimize=optimize) as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match=error): machine.invoke(1)


@pytest.mark.parametrize('storage,pointer,error',[
    ('@g=constant i64 0,align 8','@g','readonly_memory'),
    ('@g=constant i64 1,align 8','@g','readonly_memory'),
    ('@g=global i32 0,align 8','@g','invalid_memory'),
    ('@g=global [16 x i8] zeroinitializer,align 8','getelementptr (i8,ptr @g,i64 1)','invalid_memory'),
    ('','null','invalid_memory'),
    ('','poison','invalid_memory'),
])
@pytest.mark.parametrize('optimize',[False,True])
def test_guard_storage_validation(storage,pointer,error,optimize,tmp_path):
    source=f'''{storage}
{DECLS}
define i8 @compute(i1 %run){{br i1 %run,label %yes,label %done
yes: %a=call i32 @__cxa_guard_acquire(ptr {pointer})
br label %done
done: ret i8 7}}'''
    with font(tmp_path,source,function='compute',optimize=optimize) as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match=error): machine.invoke(1)


@pytest.mark.parametrize('declaration,call',[
    ('i64 @__cxa_guard_acquire(ptr)','i64 @__cxa_guard_acquire(ptr null)'),
    ('i32 @__cxa_guard_acquire(ptr,...)','i32 (ptr,...) @__cxa_guard_acquire(ptr null)'),
    ('fastcc i32 @__cxa_guard_acquire(ptr)','fastcc i32 @__cxa_guard_acquire(ptr null)'),
    ('i32 @__cxa_guard_release(ptr)','i32 @__cxa_guard_release(ptr null)'),
    ('void @__cxa_guard_abort(i64)','void @__cxa_guard_abort(i64 0)'),
])
@pytest.mark.parametrize('optimize',[False,True])
def test_bad_guard_signatures_rejected_before_optimization(declaration,call,optimize):
    source=f'declare {declaration}\ndefine i8 @compute(){{call {call}\nret i8 7}}'
    with pytest.raises(LLVMError,match='guard64 signature|variadic call sites'): compile_ir(source,function='compute',optimize=optimize)


@pytest.mark.parametrize('attribute',['nobuiltin','"no-builtins"','"no-builtin-__cxa_guard_acquire"'])
@pytest.mark.parametrize('optimize',[False,True])
def test_guard_nobuiltin_controls(attribute,optimize):
    source='declare i32 @__cxa_guard_acquire(ptr)\ndefine i8 @compute()'+(' '+attribute if attribute!='nobuiltin' else '')+'{\n%r=call i32 @__cxa_guard_acquire(ptr null)'+(' nobuiltin' if attribute=='nobuiltin' else '')+'\nret i8 7}'
    with pytest.raises(LLVMError,match='nobuiltin'): compile_ir(source,function='compute',optimize=optimize)


@pytest.mark.parametrize('kind',['declaration','call','expired','pointer_bytes'])
@pytest.mark.parametrize('optimize',[False,True])
def test_guard_contracts_lifetimes_and_opaque_pointer_memory(kind,optimize,tmp_path):
    if kind in ('declaration','call'):
        source='declare i32 @__cxa_guard_acquire(ptr'+(' noundef' if kind=='declaration' else '')+')\ndefine i8 @compute(){%r=call i32 @__cxa_guard_acquire(ptr '+('noundef ' if kind=='call' else '')+'poison)\nret i8 7}'
        error='undefined_behavior'
    elif kind=='expired':
        source=DECLS+'''declare void @llvm.lifetime.end.p0(i64,ptr)
define i8 @compute(){%p=alloca i64,align 8
store i64 0,ptr %p
call void @llvm.lifetime.end.p0(i64 8,ptr %p)
%r=call i32 @__cxa_guard_acquire(ptr %p)
ret i8 7}'''
        error='invalid_memory'
    else:
        source='@g=global ptr null,align 8\n'+DECLS+'''define i8 @compute(){%r=call i32 @__cxa_guard_acquire(ptr @g)
ret i8 7}'''
        error='pointer_as_integer'
    with font(tmp_path,source,function='compute',optimize=optimize) as machine:
        with pytest.raises(WasmTrap,match=error): machine.invoke()


@pytest.mark.parametrize('source,name,args,expected',[
    ('clang-templates-default.bc','cpp_guarded_constructor',(5,),22),
    ('clang-templates-default.bc','cpp_guarded_dispatch',(1,10),19),
    ('clang-guards.bc','cpp_local_once',(7,99),(28<<32)|28),
    ('clang-guards.bc','cpp_local_conditional',(0,7,99),304),
    ('clang-guards.bc','cpp_local_counts',(7,99),1),
    ('clang-guards.bc','cpp_local_nested',(7,99),(39<<32)|39),
])
def test_bundled_guard_bitcode_reproduces_text_fonts(source,name,args,expected,tmp_path):
    import json
    bundled=HERE/'fonts'/(name+'.ttf')
    function=json.loads(bundled.with_suffix('.json').read_text())['function']
    with font(tmp_path,HERE/'examples'/source,function=function,limits=Limits(max_steps=32)) as machine:
        assert machine.invoke(*args)==expected
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()


@pytest.mark.parametrize('name,result,value',[
    ('__cxa_guard_acquire','i32','ret i32 42'),
    ('__cxa_guard_release','void','store i32 42,ptr @value\nret void'),
    ('__cxa_guard_abort','void','store i32 42,ptr @value\nret void'),
])
@pytest.mark.parametrize('optimize',[False,True])
def test_defined_guard_names_execute_their_bodies_native(name,result,value,optimize,tmp_path):
    source=f'''@value=global i32 0
define {result} @{name}(ptr %p){{{value}}}
define i32 @compute(){{store i32 0,ptr @value
%dummy=add i32 0,0
{'%r=' if result=='i32' else ''}call {result} @{name}(ptr null)
%v=load i32,ptr @value
ret i32 {'%r' if result=='i32' else '%v'}}}'''
    with native_vector(tmp_path,source) as native,font(tmp_path,source,function='compute',optimize=optimize) as machine:
        assert machine.invoke()==native()==42
        assert 'cxx_guard_runtime' not in machine.manifest
        if optimize: assert machine.manifest['optimization_skipped']['functions']==[name]
