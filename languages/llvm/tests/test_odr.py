# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Closed-module ODR definitions, aliases and retained COMDAT constructors."""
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


@pytest.mark.parametrize('linkage',['linkonce_odr','weak_odr'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_odr_aliases_functions_mutable_globals_and_callbacks_native(linkage,binary,optimize,tmp_path):
    source=f'''@value={linkage} global i32 7
@cell={linkage} alias i32,ptr @value
@callback={linkage} alias i32(i32),ptr @increment
@table=constant [2 x ptr] [ptr @callback,ptr @increment]
define {linkage} i32 @increment(i32 %x){{%old=load i32,ptr @cell
%r=add i32 %old,%x
store i32 %r,ptr @value
ret i32 %r}}
define i32 @compute(i32 %x,i1 %which){{store i32 7,ptr @value
%index=zext i1 %which to i64
%p=getelementptr [2 x ptr],ptr @table,i64 0,i64 %index
%fn=load ptr,ptr %p
%a=call i32 %fn(i32 %x)
%b=call i32 @callback(i32 %a)
ret i32 %b}}'''
    # Mach-O cannot emit weak aliases. Equivalent strong alias names leave
    # the ODR definitions and runtime alias/callback semantics intact.
    reference=source.replace(f'={linkage} alias','=alias')
    with native_vector(tmp_path,reference) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        rng=random.Random(97)
        for _ in range(25):
            x=rng.getrandbits(32)
            for which in [0,1]: assert machine.invoke(x,which)==native(x,which)==(14+2*x)&0xffffffff
        assert len(machine.manifest['function_addresses'])==1
    with font(tmp_path,bitcode(source) if binary else source,function='callback',optimize=optimize) as machine:
        assert machine.invoke(5)==12
        assert machine.manifest['odr_definitions']['callback']==linkage


def comdat_source(kind='any',linkage='linkonce_odr',group='$group'):
    return f'''{group}=comdat {kind}
@value={linkage} global i32 0,comdat({group})
@guard={linkage} global i8 0,comdat({group})
@llvm.global_ctors=appending global [1 x {{i32,ptr,ptr}}] [{{i32,ptr,ptr}} {{i32 65535,ptr @init,ptr @value}}]
define internal void @init() comdat({group}){{%g=load i8,ptr @guard
%first=icmp eq i8 %g,0
br i1 %first,label %yes,label %done
yes: store i8 1,ptr @guard
store i32 17,ptr @value
br label %done
done: ret void}}
define i32 @compute(i32 %x){{%v=load i32,ptr @value
%r=add i32 %v,%x
ret i32 %r}}'''


@pytest.mark.parametrize('kind',['any','nodeduplicate'])
@pytest.mark.parametrize('linkage',['linkonce_odr','weak_odr'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_retained_comdat_associated_constructors_native(kind,linkage,binary,optimize,tmp_path):
    source=comdat_source(kind,linkage)
    # Native ARM Mach-O has no COMDAT representation. Compare the identical
    # single retained module with group decorations removed; initialize
    # explicitly in the native wrapper, keeping a fresh-invocation guard.
    reference='\n'.join(line for line in source.splitlines() if not line.startswith(('$','@llvm.global_ctors')))
    reference=reference.replace(',comdat($group)','').replace(' comdat($group)','')
    reference=reference.replace('define i32 @compute(i32 %x){','define i32 @compute(i32 %x){store i8 0,ptr @guard\ncall void @init()\n')
    with native_vector(tmp_path,reference) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize,limits=Limits(max_steps=32)) as machine:
        for x in [0,1,0xffffffff,0x80000000]: assert machine.invoke(x)==native(x)==(x+17)&0xffffffff
        assert machine.manifest['comdats']=={'$group':kind}


@pytest.mark.parametrize('group',['$"comma, space"','$"quoted\\22name"','$"comdat($fake)"'])
@pytest.mark.parametrize('binary',[False,True])
def test_quoted_comdat_keys_and_keyword_like_names(group,binary,tmp_path):
    source=comdat_source(group=group)
    with font(tmp_path,bitcode(source) if binary else source,function='compute',limits=Limits(max_steps=32)) as machine:
        assert machine.invoke(5)==22
        assert len(machine.manifest['comdats'])==1
    source='''@comdat=constant [22 x i8] c"comdat($bad) comdat!!\\00"
define i8 @compute(){%v=load i8,ptr @comdat
ret i8 %v}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke()==ord('c')
        assert 'comdats' not in machine.manifest


@pytest.mark.parametrize('kind',['largest','samesize','exactmatch'])
@pytest.mark.parametrize('optimize',[False,True])
def test_unsupported_comdat_selection_is_rejected_before_optimization(kind,optimize):
    with pytest.raises(LLVMError,match='COMDAT selection'):
        compile_ir(comdat_source(kind=kind),function='compute',optimize=optimize)


@pytest.mark.parametrize('linkage',['weak','linkonce','available_externally'])
@pytest.mark.parametrize('target',['global','function'])
@pytest.mark.parametrize('optimize',[False,True])
def test_unsupported_replaceable_definitions_are_rejected(linkage,target,optimize):
    source=(f'@g={linkage} global i32 7\ndefine i32 @compute(){{%r=load i32,ptr @g\nret i32 %r}}' if target=='global' else
            f'define {linkage} i32 @helper(){{ret i32 7}}\ndefine i32 @compute(){{%r=call i32 @helper()\nret i32 %r}}')
    with pytest.raises(LLVMError,match='definition linkage'): compile_ir(source,function='compute',optimize=optimize)


def test_extern_weak_builtin_declarations_are_rejected():
    source='''declare extern_weak i32 @memcmp(ptr,ptr,i64)
define i32 @compute(){%r=call i32 @memcmp(ptr null,ptr null,i64 0)
ret i32 %r}'''
    with pytest.raises(LLVMError,match='declaration linkage'): compile_ir(source,function='compute')


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('elf',[False,True])
def test_clang_cpp_templates_and_inline_constructors_native(binary,optimize,level,elf,tmp_path):
    compiler=shutil.which('clang++')
    if not compiler: pytest.skip('Clang C++ unavailable')
    src=HERE/'examples/templates.cpp';lib=tmp_path/'templates.dylib'
    base=[compiler,'-std=c++17',f'-O{level}','-fno-exceptions','-fno-rtti','-fno-threadsafe-statics',str(src)]
    subprocess.run(base+['-shared','-fPIC','-o',str(lib)],check=True,capture_output=True)
    path=tmp_path/('templates.bc' if binary else 'templates.ll')
    subprocess.run(base+(['-target','x86_64-unknown-linux-gnu'] if elf else [])+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    with (llvm.parse_bitcode(path.read_bytes()) if binary else llvm.parse_assembly(path.read_text())) as module:
        assert any(v.linkage.name in ('linkonce_odr','weak_odr') for v in module.global_variables)
        if elf: assert 'comdat any' in str(module)
    library=ctypes.CDLL(str(lib));rng=random.Random(101)
    for name,arity in [('template_max',2),('initialized_value',1),('template_dispatch',2),('template_state',1)]:
        reference=getattr(library,name);reference.argtypes=[ctypes.c_uint32]*arity;reference.restype=ctypes.c_uint32
        with font(tmp_path,path,function=name,optimize=optimize,limits=Limits(max_steps=32)) as machine:
            cases=[[0]*arity,[0xffffffff]*arity]+[[rng.getrandbits(32) for _ in range(arity)] for _ in range(20)]
            for values in cases: assert machine.invoke(*values)==reference(*values)


def test_cpp_default_guard_constructor_against_native(tmp_path):
    compiler=shutil.which('clang++')
    if not compiler: pytest.skip('Clang C++ unavailable')
    path=tmp_path/'threadsafe.ll'
    subprocess.run([compiler,'-std=c++17','-O0','-fno-exceptions','-fno-rtti','-emit-llvm','-S',str(HERE/'examples/templates.cpp'),'-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'guarded.dylib'
    subprocess.run([compiler,'-std=c++17','-O0','-fno-exceptions','-fno-rtti','-shared','-fPIC',str(HERE/'examples/templates.cpp'),'-o',str(library)],check=True,capture_output=True)
    reference=ctypes.CDLL(str(library)).initialized_value
    reference.argtypes=[ctypes.c_uint32];reference.restype=ctypes.c_uint32
    with font(tmp_path,path,function='initialized_value',limits=Limits(max_steps=32)) as machine:
        for x in [0,5,0xffffffff,0x80000000]: assert machine.invoke(x)==reference(x)
        assert machine.manifest['cxx_guard_runtime']=='single-thread-guard64'


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('default_guards',[False,True])
def test_prelinked_cpp_translation_units_share_odr_state_and_initialize_once(binary,optimize,default_guards,tmp_path):
    compiler=shutil.which('clang++')
    if not compiler: pytest.skip('Clang C++ unavailable')
    header='''namespace odr_link_test {
using U=unsigned;
inline U seed_calls=0;
__attribute__((noinline)) inline U seed(){++seed_calls;return 17;}
inline U state=seed();
template<class T> __attribute__((noinline)) T step(T x){state+=x;return state;}
}
'''
    a=tmp_path/'a.cpp';b=tmp_path/'b.cpp'
    a.write_text(header+'''extern "C" unsigned odr_linked_other(unsigned);
extern "C" unsigned odr_linked_compute(unsigned x){
 odr_link_test::state=17;
 unsigned a=odr_link_test::step(x);
 return odr_linked_other(a)+odr_link_test::seed_calls;
}''')
    b.write_text(header+'''extern "C" unsigned odr_linked_other(unsigned x){return odr_link_test::step(x);}''')
    flags=[compiler,'-std=c++17','-O0','-fno-exceptions','-fno-rtti']+([] if default_guards else ['-fno-threadsafe-statics'])
    lib=tmp_path/'linked.dylib'
    subprocess.run(flags+[str(a),str(b),'-shared','-fPIC','-o',str(lib)],check=True,capture_output=True)
    modules=[]
    try:
        for source in [a,b]:
            ir=source.with_suffix('.ll')
            subprocess.run(flags+['-target','x86_64-unknown-linux-gnu','-emit-llvm','-S',str(source),'-o',str(ir)],check=True,capture_output=True)
            modules.append(llvm.parse_assembly(ir.read_text()))
        # Linking and duplicate selection are LLVM's job. The font compiler
        # receives one already linked module, exactly as its input contract says.
        llvm.link_modules(modules[0],modules[1]);modules[0].verify()
        source=modules[0].as_bitcode() if binary else str(modules[0])
        reference=ctypes.CDLL(str(lib)).odr_linked_compute
        reference.argtypes=[ctypes.c_uint32];reference.restype=ctypes.c_uint32
        with font(tmp_path,source,function='odr_linked_compute',optimize=optimize,limits=Limits(max_steps=32)) as machine:
            rng=random.Random(103)
            for x in [0,1,0xffffffff]+[rng.getrandbits(32) for _ in range(25)]:
                assert machine.invoke(x)==reference(x)==(35+2*x)&0xffffffff
    finally:
        for module in modules: module.close()
