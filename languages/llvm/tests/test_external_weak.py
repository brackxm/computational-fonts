# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Unresolved and prelinked extern_weak symbols in a closed module."""

import ctypes
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_llvm import WasmTrap, font


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_weak_addresses_remain_null_through_pointer_storage(tmp_path,pointer_model,binary,optimize):
    source='''
    @optional_data = extern_weak global i32
    @_ZSt7nothrow = extern_weak constant i8
    declare extern_weak i64 @strlen(ptr)
    @addresses = constant [3 x ptr] [ptr @optional_data, ptr @strlen, ptr @_ZSt7nothrow]
    define i1 @compute(i32 %index) {
      %entry = getelementptr inbounds [3 x ptr], ptr @addresses, i32 0, i32 %index
      %address = load ptr, ptr %entry
      %absent = icmp eq ptr %address, null
      ret i1 %absent
    }'''
    with font(tmp_path,bitcode(source) if binary else source,optimize=optimize,pointer_model=pointer_model) as machine:
        for index in range(3):
            assert machine.invoke(index)==1
        assert 'cxx_nothrow_object' not in machine.manifest
        assert 'function_addresses' not in machine.manifest


@pytest.mark.parametrize('operation,trap',[
    ('call','invalid_indirect_call'), ('invoke','invalid_indirect_call'),
    ('musttail','invalid_indirect_call'), ('load','invalid_memory'),
])
@pytest.mark.parametrize('optimize',[False,True])
def test_weak_traps_only_when_the_missing_symbol_is_used(tmp_path,operation,trap,optimize):
    source='''
    @data = extern_weak global i32
    declare extern_weak i32 @optional(i1)
    declare i32 @__gxx_personality_v0(...)
    '''
    personality=' personality ptr @__gxx_personality_v0' if operation=='invoke' else ''
    source+=f'''
    define i32 @compute(i1 %execute){personality} {{
      br i1 %execute, label %run, label %skip
    skip:
      ret i32 42
    run:
    '''
    source+=({
        'call': '%value = call i32 @optional(i1 %execute)\nret i32 %value',
        'invoke': '''%value = invoke i32 @optional(i1 %execute) to label %done unwind label %cleanup
        done: ret i32 %value
        cleanup: %exception = landingpad { ptr, i32 } cleanup
                 resume { ptr, i32 } %exception''',
        'musttail': '%value = musttail call i32 @optional(i1 %execute)\nret i32 %value',
        'load': '%value = load i32, ptr @data\nret i32 %value',
    }[operation]+'\n}')
    with font(tmp_path,source,optimize=optimize) as machine:
        assert machine.invoke(0)==42
        with pytest.raises(WasmTrap,match=trap): machine.invoke(1)


def test_weak_mapping_does_not_install_library_bodies(tmp_path):
    source='''
    declare extern_weak i32 @memcmp(ptr,ptr,i64)
    declare extern_weak i32 @__cxa_thread_atexit(ptr,ptr,ptr)
    define i32 @fallback(ptr %a, ptr %b, i64 %n) { ret i32 7 }
    define i32 @compute(i2 %which) {
      switch i2 %which, label %dispatch [i2 2, label %register i2 3, label %compare]
    dispatch:
      %normal = icmp eq i2 %which, 0
      %callback = select i1 %normal, ptr @fallback, ptr @memcmp
      %result = call i32 %callback(ptr null, ptr null, i64 0)
      ret i32 %result
    register:
      %registered = call i32 @__cxa_thread_atexit(ptr null, ptr null, ptr null)
      ret i32 %registered
    compare:
      %compared = call i32 @memcmp(ptr null, ptr null, i64 0)
      ret i32 %compared
    }'''
    with font(tmp_path,bitcode(source),function='compute',optimize=True) as machine:
        assert machine.manifest['optimization_skipped']['reason']=='unresolved-weak-symbols'
        assert machine.invoke(0)==7
        for which in (1,2,3):
            with pytest.raises(WasmTrap,match='invalid_indirect_call'): machine.invoke(which)


@pytest.mark.parametrize('resolved',[False,True],ids=['unresolved','prelinked'])
def test_clang_weak_symbol_guards_match_native_elf(tmp_path,resolved):
    clang=shutil.which('clang')
    if not clang or llvm.get_triple_parts(llvm.get_default_triple()).ObjectFormat!='ELF':
        pytest.skip('native ELF Clang unavailable')
    caller,provider=tmp_path/'caller.c',tmp_path/'provider.c'
    caller.write_text('''
    typedef unsigned U;
    extern U weak_probe(U) __attribute__((weak));
    extern const U weak_seed __attribute__((weak));
    U compute(U x) {
        U value = weak_probe ? weak_probe(x) : x + 11;
        return value + (&weak_seed ? weak_seed : 29);
    }
    ''')
    provider.write_text('''
    const unsigned weak_seed = 5;
    unsigned weak_probe(unsigned x) { return x + 3; }
    ''')
    paths=[str(caller),str(provider)] if resolved else [str(caller)]
    flags=[clang,'-O1']
    library=tmp_path/'reference.so'
    subprocess.run(flags+['-shared','-fPIC',*paths,'-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library)).compute
    native.argtypes=[ctypes.c_uint32];native.restype=ctypes.c_uint32
    src=[subprocess.run(flags+['-S','-emit-llvm',path,'-o','-'],check=True,capture_output=True,text=True).stdout
         for path in paths]
    with llvm.parse_assembly(src[0]) as module:
        assert module.get_function('weak_probe').linkage.name=='external_weak'
        assert module.get_global_variable('weak_seed').linkage.name=='external_weak'
        if resolved:
            with llvm.parse_assembly(src[1]) as definition:
                llvm.link_modules(module,definition)
        module.verify()
        source=module.as_bitcode()
    with font(tmp_path,source,function='compute',optimize=True) as machine:
        if resolved:
            assert machine.manifest['optimized']
        for x in (0,17,0xffffffff):
            assert machine.invoke(x)==native(x)==((x+(8 if resolved else 40))&0xffffffff)
