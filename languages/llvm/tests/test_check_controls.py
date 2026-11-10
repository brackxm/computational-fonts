# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Optional check policy and widenable conditions against native Clang LLVM."""
import ctypes
import random
import shutil
import subprocess

import pytest

from test_llvm import HERE, font
from test_bits_hints import bitcode
from test_checks import driver, invoke_native
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap, ExecutionBoundExceeded
from build_examples import DEMOS, demo_options


RUNTIME='llvm.allow.runtime.check'
UBSAN='llvm.allow.ubsan.check'
WIDENABLE='llvm.experimental.widenable.condition'
QUERIES=[(RUNTIME,'metadata',label) for label in ['!"bounds"','!""','!"@volatile(noundef)"','!"nul\\00byte"','!"quote\\22slash\\5C\\FF"']]+[(UBSAN,'i8',str(kind)) for kind in [0,5,127,255]]+[(WIDENABLE,'','')]


def query_source(name,typ,operand):
    return f'''declare i1 @{name}({typ})
define i32 @compute(i32 %x){{%q=call i1 @{name}({typ} {operand})
%z=zext i1 %q to i32
%r=add i32 %x,%z
ret i32 %r}}'''


def compiler():
    result=shutil.which('clang')
    if not result:pytest.skip('Clang required for native check-control references')
    return result


def native_library(tmp_path,text,level=0):
    source=tmp_path/'native.ll';source.write_text(text)
    path=tmp_path/'native.so'
    # Clang's -O0 x86 backend cannot legalize an unlowered widenable i1.
    # Its normal optimized pipeline performs the required true lowering.
    subprocess.run([compiler(),f'-O{max(1,level)}','-shared','-fPIC',str(source),'-o',str(path)],check=True,capture_output=True)
    return ctypes.CDLL(str(path))


def native_function(library,name,count):
    function=getattr(library,name);function.argtypes=[ctypes.c_uint32]*count;function.restype=ctypes.c_uint32
    return function


def native_executable(tmp_path,text,name,count,level=0):
    source=tmp_path/'native.ll';source.write_text(text)
    main=tmp_path/'driver.c';main.write_text(driver(name,count))
    path=tmp_path/'native'
    subprocess.run([compiler(),f'-O{max(1,level)}',str(source),str(main),'-o',str(path)],check=True,capture_output=True)
    return path


@pytest.mark.parametrize('name,typ,operand',QUERIES)
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_queries_enable_checks_and_choose_default_native(name,typ,operand,binary,optimize,tmp_path):
    text=query_source(name,typ,operand)
    reference=native_function(native_library(tmp_path,text,int(optimize)),'compute',1)
    with font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for x in [0,42,0xffffffff]:assert machine.invoke(x)==reference(x)==(x+1)&0xffffffff
        assert machine.manifest['check_control_policy']=='enable-checks-widenable-true'
        assert machine.manifest['check_control_intrinsics']==[name]
        if name==RUNTIME:assert machine.manifest['runtime_check_kinds']==[operand.replace(r'\5C',r'\\')]
        if name==UBSAN:assert machine.manifest['ubsan_check_kinds']==[int(operand)]


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_composed_control_flags_and_equivalent_paths_native(binary,optimize,tmp_path):
    text=(HERE/'examples/check-controls.ll').read_text()
    library=native_library(tmp_path,text,int(optimize));rng=random.Random(903)
    for name,count in [('check_control_flags',1),('widenable_sum',2)]:
        reference=native_function(library,name,count)
        with font(tmp_path,bitcode(text) if binary else text,function=name,optimize=optimize) as machine:
            for _ in range(10):
                args=tuple(rng.getrandbits(32) for _ in range(count))
                assert machine.invoke(*args)==reference(*args)


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_enabled_ubsan_checks_trap_and_recover_native(binary,optimize,tmp_path):
    text=(HERE/'examples/check-controls.ll').read_text()
    native=native_executable(tmp_path,text,'allowed_ubsan_shift',2,int(optimize))
    with font(tmp_path,bitcode(text) if binary else text,function='allowed_ubsan_shift',optimize=optimize) as machine:
        for args in [(1,3),(42,0),(3,31)]:assert machine.invoke(*args)==invoke_native(native,args)
        for shift in [32,255,0xffffffff]:
            assert invoke_native(native,[1,shift]) is None
            with pytest.raises(WasmTrap,match='ubsantrap'):machine.invoke(1,shift)
        assert machine.invoke(1,3)==8
        assert machine.manifest['ubsan_check_kinds']==[20]
        assert machine.manifest['ubsantrap_codes']==[20]


@pytest.mark.parametrize('optimize',[False,True])
def test_selected_control_paths_keep_memory_checks(optimize,tmp_path):
    text='''declare i1 @llvm.allow.runtime.check(metadata)
define i32 @compute(i1 %run){br i1 %run,label %check,label %done
check:%q=call i1 @llvm.allow.runtime.check(metadata !"load")
br i1 %q,label %load,label %done
load:%v=load i32,ptr null
ret i32 %v
done:ret i32 7}'''
    # LLVM may refine the invalid load when optimizing undefined behavior.
    # Keep this diagnostic test in the unnormalized circuit when it remains.
    program=compile_ir(text,function='compute',optimize=optimize)
    with font(tmp_path,text,function='compute',optimize=optimize) as machine:
        assert machine.invoke(0)==7
        if 'trap.invalid_memory' in program.flags:
            with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(1)
        assert machine.invoke(0)==7


@pytest.mark.parametrize('optimize',[False,True])
def test_widenable_marked_loops_keep_step_budget(optimize,tmp_path):
    text='''declare i1 @llvm.experimental.widenable.condition()
define i32 @compute(i1 %run){br i1 %run,label %loop,label %done
loop:%q=call i1 @llvm.experimental.widenable.condition()
br i1 %q,label %loop,label %done
done:ret i32 7}'''
    with font(tmp_path,text,function='compute',optimize=optimize,limits=Limits(max_steps=4)) as machine:
        assert machine.invoke(0)==7
        with pytest.raises(ExecutionBoundExceeded,match='steps'):machine.invoke(1)
        assert machine.invoke(0)==7


@pytest.mark.parametrize('invalid',['node','value','dynamic_ubsan','kind_width','return','varargs','overload','bundle','indirect'])
@pytest.mark.parametrize('optimize',[False,True])
def test_invalid_check_control_profiles(invalid,optimize):
    if invalid=='node':text=query_source(RUNTIME,'metadata','!0')+'\n!0=!{!"bounds"}'
    elif invalid=='value':text=query_source(RUNTIME,'metadata','i32 %x')
    elif invalid=='dynamic_ubsan':text=query_source(UBSAN,'i8','%k').replace('i32 %x)','i32 %x,i8 %k)')
    elif invalid=='kind_width':text=query_source(UBSAN,'i32','5')
    elif invalid=='return':text=query_source(WIDENABLE,'','').replace('i1 @','i8 @')
    elif invalid=='varargs':text=query_source(UBSAN,'i8','5').replace('check(i8)','check(i8,...)').replace('call i1 @','call i1 (i8,...) @')
    elif invalid=='overload':text=query_source(RUNTIME+'.test','metadata','!"bounds"')
    elif invalid=='bundle':text=query_source(WIDENABLE,'','').replace('condition( )','condition( ) ["deopt"(i32 0)]')
    else:text='''declare i1 @llvm.experimental.widenable.condition()
define i32 @compute(){%p=select i1 true,ptr @llvm.experimental.widenable.condition,ptr null
%q=call i1 %p()
%r=zext i1 %q to i32
ret i32 %r}'''
    with pytest.raises(LLVMError):compile_ir(text,function='compute',optimize=optimize)


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_actual_clang_builtin_runtime_checks(level,binary,optimize,tmp_path):
    base=[compiler(),'-std=c11',f'-O{level}',str(HERE/'examples/check-controls.c')]
    path=tmp_path/('source.bc' if binary else 'source.ll')
    subprocess.run(base+['-Xclang','-disable-llvm-passes','-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'native-c.so';subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library))
    for name in ['allowed_check','allowed_query']:
        reference=native_function(native,name,1)
        with font(tmp_path,path,function=name,optimize=optimize) as machine:
            for x in range(8):assert machine.invoke(x)==reference(x)
            assert machine.manifest['check_control_policy']=='enable-checks-widenable-true'
            if name=='allowed_check':
                for x in [8,255,0xffffffff]:
                    with pytest.raises(WasmTrap,match='explicit_trap'):machine.invoke(x)
                assert machine.invoke(5)==8


CONTROL_DEMOS=[d for d in DEMOS if 'check-controls' in d[1]]
@pytest.mark.parametrize('name,path,function,args,expected',CONTROL_DEMOS)
def test_control_bitcode_reproduces_bundled_fonts(name,path,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/path.replace('.ll','.bc'),function=function,**demo_options(path)) as machine:
        assert machine.invoke(*args)==expected
        assert (tmp_path/'test.ttf').read_bytes()==(HERE/'fonts'/(name+'.ttf')).read_bytes()
        assert (tmp_path/'test.json').read_bytes()==(HERE/'fonts'/(name+'.json')).read_bytes()
