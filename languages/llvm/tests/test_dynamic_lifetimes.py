# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Whole-object lifetimes for bounded dynamic and non-entry stack allocations."""
import ctypes
import random
import shutil
import subprocess

import pytest

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_vectors import native_vector
from test_masked_memory import encode
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap, ExecutionBoundExceeded
from fontcircuit.gsub.circuit import ResourceLimit
from build_examples import DEMOS, demo_options


MARKERS='''declare void @llvm.lifetime.start.p0(i64 immarg,ptr nocapture)
declare void @llvm.lifetime.end.p0(i64 immarg,ptr nocapture)
'''


def dynamic_source(body,typ='i8'):
    return MARKERS+f'define {typ} @compute(i32 %count){{%p=alloca {typ},i32 %count\n'+body+'}'


@pytest.mark.parametrize('width',[3,8,16,32,64,128])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_dynamic_lifetime_extent_native(width,binary,optimize,tmp_path):
    text=MARKERS+f'''define i{width} @compute(i32 %count,i{width} %value){{
%p=alloca i{width},i32 %count
call void @llvm.lifetime.start.p0(i64 -1,ptr %p)
%last=sub i32 %count,1
%q=getelementptr i{width},ptr %p,i32 %last
store i{width} %value,ptr %q
%r=load i{width},ptr %q
call void @llvm.lifetime.end.p0(i64 -1,ptr %p)
ret i{width} %r}}'''
    with native_vector(tmp_path,text,optimize=optimize) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for count in [1] if width==128 else [1,2]:
            for value in [0,(1<<width)-1,1<<(width-1)]:
                args=(count,*encode([value],width))
                assert machine.invoke(*args)==native(*args)


@pytest.mark.parametrize('name,count',[('branch_lifetime',2),('loop_lifetime_sum',2),('dynamic_lifetime_last',2)])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_branch_loop_and_vla_lifetimes_native(name,count,pointer_model,binary,optimize,tmp_path):
    text=(HERE/'examples/dynamic-lifetimes.ll').read_text();rng=random.Random(615)
    with native_vector(tmp_path,text,function=name,optimize=optimize) as native,font(tmp_path,bitcode(text) if binary else text,function=name,pointer_model=pointer_model,optimize=optimize,limits=Limits(max_steps=6)) as machine:
        for _ in range(10):
            args=(rng.getrandbits(32),rng.getrandbits(1 if name=='branch_lifetime' else 32))
            assert machine.invoke(*args)==native(*args)
        assert machine.manifest.get('dynamic_lifetime_model')=='whole-object-bounded-stack-v1' or optimize


@pytest.mark.parametrize('mode',['before','after','restart','double','repeat_end','end_only'])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_dynamic_dead_storage_restart_and_poison(mode,pointer_model,tmp_path):
    start='call void @llvm.lifetime.start.p0(i64 -1,ptr %p)\n'
    end='call void @llvm.lifetime.end.p0(i64 -1,ptr %p)\n'
    if mode=='before':body='%r=load i8,ptr %p\n'+start+'ret i8 %r'
    elif mode=='end_only':
        body='store i8 19,ptr %p\n%r=load i8,ptr %p\n%z=getelementptr i8,ptr %p,i32 0\n'+end.replace('%p','%z')+'ret i8 %r'
    else:
        body=start+'store i8 19,ptr %p\n'
        body+=end if mode=='after' else end+start if mode=='restart' else start if mode=='double' else end+end+start+'store i8 42,ptr %p\n'
        body+='%r=load i8,ptr %p\nret i8 %r'
    with font(tmp_path,dynamic_source(body),function='compute',pointer_model=pointer_model) as machine:
        if mode in ('before','after','double'):
            with pytest.raises(WasmTrap,match='poison_result' if mode=='double' else 'invalid_memory'):machine.invoke(1)
        else:assert machine.invoke(1)==(0 if mode=='restart' else 19 if mode=='end_only' else 42)


@pytest.mark.parametrize('pointer_model', ['opaque', 'virtual'])
@pytest.mark.parametrize('optimize', [False, True])
def test_sizeless_lifetimes_reset_live_storage_and_poison_dead_loads(pointer_model, optimize):
    source = '''
declare void @llvm.lifetime.start.p0(ptr)
declare void @llvm.lifetime.end.p0(ptr)
define i8 @compute(i2 %count, i1 %freeze, i1 %test_dead) {
    %p = alloca i8, i2 %count
    call void @llvm.lifetime.start.p0(ptr %p)
    store i8 19, ptr %p
    call void @llvm.lifetime.end.p0(ptr poison)
    %live = load i8, ptr %p
    call void @llvm.lifetime.start.p0(ptr %p)
    %reset = load i8, ptr %p
    call void @llvm.lifetime.end.p0(ptr %p)
    call void @llvm.lifetime.start.p0(ptr poison)
    %dead = load i8, ptr %p
    %defined = freeze i8 %dead
    %dead_result = select i1 %freeze, i8 %defined, i8 %dead
    %sum = add i8 %live, %reset
    %result = select i1 %test_dead, i8 %dead_result, i8 %sum
    ret i8 %result
}
'''
    program = compile_ir(source, pointer_model=pointer_model, optimize=optimize)
    assert evaluate(program, [2, 0, 0]) == ((19,), set())
    assert evaluate(program, [2, 1, 1]) == ((0,), set())
    assert evaluate(program, [2, 0, 1])[1] == {'trap.poison_result'}


def test_sizeless_lifetime_rejects_nonalloca_operand():
    source = '''
declare void @llvm.lifetime.start.p0(ptr)
@global = global i8 0
define i8 @compute() {
    call void @llvm.lifetime.start.p0(ptr @global)
    ret i8 0
}
'''
    with pytest.raises(LLVMError, match='local alloca|alloca or poison'):
        compile_ir(source)


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_restart_clears_pointer_payload_and_authority(pointer_model,tmp_path):
    text=MARKERS+'''@g=global i8 7
define i1 @compute(i32 %count){%p=alloca ptr,i32 %count
call void @llvm.lifetime.start.p0(i64 -1,ptr %p)
store ptr @g,ptr %p
call void @llvm.lifetime.end.p0(i64 -1,ptr %p)
call void @llvm.lifetime.start.p0(i64 -1,ptr %p)
%q=load ptr,ptr %p
%r=icmp eq ptr %q,null
ret i1 %r}'''
    with font(tmp_path,text,function='compute',pointer_model=pointer_model) as machine:
        assert machine.invoke(1)==1


@pytest.mark.parametrize('marker',['start','end'])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_lifetime_markers_cannot_resurrect_released_stack_storage(marker,pointer_model,tmp_path):
    text=MARKERS+'''declare ptr @llvm.stacksave.p0()
declare void @llvm.stackrestore.p0(ptr)
define i8 @compute(i32 %count,i1 %release){%s=call ptr @llvm.stacksave.p0()
%p=alloca i8,i32 %count
call void @llvm.lifetime.start.p0(i64 -1,ptr %p)
store i8 42,ptr %p
br i1 %release,label %restore,label %done
restore:call void @llvm.stackrestore.p0(ptr %s)
call void @llvm.lifetime.'''+marker+'''.p0(i64 -1,ptr %p)
br label %done
done:ret i8 7}'''
    with font(tmp_path,text,function='compute',pointer_model=pointer_model) as machine:
        assert machine.invoke(1,0)==7
        with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(1,1)
        assert machine.invoke(1,0)==7


@pytest.mark.parametrize('marker',['start','end'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_poisoned_marker_size_preserves_storage(marker,binary,optimize,tmp_path):
    source = MARKERS + f'''define i8 @compute(i32 %count, i1 %run) {{
        %p = alloca i8, i32 %count
        call void @llvm.lifetime.start.p0(i64 -1, ptr %p)
        store i8 42, ptr %p
        br i1 %run, label %mark, label %done
    mark:
        call void @llvm.lifetime.{marker}.p0(i64 range(i64 0, 1) -1, ptr %p)
        br label %done
    done:
        %result = load i8, ptr %p
        ret i8 %result
    }}'''
    source = bitcode(source) if binary else source
    program = compile_ir(source,optimize=optimize)
    assert evaluate(program,(1,0)) == ((42,),set())
    assert evaluate(program,(1,1)) == ((42,),{'trap.unsupported_poison_lifetime'})
    with font(tmp_path,source,optimize=optimize) as machine:
        assert machine.invoke(1,0)==42
        with pytest.raises(WasmTrap,match='unsupported_poison_lifetime'):
            machine.invoke(1,1)


@pytest.mark.parametrize('optimize',[False,True])
def test_predication_size_extent_and_resource_limits(optimize,tmp_path):
    text=(HERE/'examples/dynamic-lifetimes.ll').read_text()
    with font(tmp_path,text,function='dynamic_lifetime_access',optimize=optimize) as machine:
        for count in [1,2,3,4]:assert machine.invoke(count,42,0)==42
        if not optimize:
            with pytest.raises(ExecutionBoundExceeded,match='dynamic_alloca_bytes'):machine.invoke(5,42,0)
            with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(0,42,0)
            with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(1,42,1)
        assert machine.invoke(1,19,0)==19
    with pytest.raises(ResourceLimit):compile_ir(text,function='dynamic_lifetime_access',limits=Limits(max_memory_bytes=8))


def test_loop_lifetimes_preserve_step_and_bank_budgets(tmp_path):
    text=(HERE/'examples/dynamic-lifetimes.ll').read_text()
    with font(tmp_path,text,function='loop_lifetime_sum',limits=Limits(max_steps=4)) as machine:
        assert machine.invoke(10,0)==10
        with pytest.raises(ExecutionBoundExceeded,match='steps'):machine.invoke(10,3)
    with pytest.raises(ResourceLimit):compile_ir(text,function='loop_lifetime_sum',limits=Limits(max_steps=6,max_memory_bytes=8))


@pytest.mark.parametrize('invalid',['variable_size','partial','nonentry_partial','nonzero','select','global','argument'])
@pytest.mark.parametrize('optimize',[False,True])
def test_lifetime_profiles_keep_proven_base_and_whole_object_rules(invalid,optimize):
    if invalid=='variable_size':text=dynamic_source('call void @llvm.lifetime.start.p0(i64 1,ptr %p)\nret i8 7')
    elif invalid=='partial':text=MARKERS+'define i8 @compute(){%p=alloca i32\ncall void @llvm.lifetime.start.p0(i64 2,ptr %p)\nret i8 7}'
    elif invalid=='nonentry_partial':text=MARKERS+'define i8 @compute(){br label %other\nother:%p=alloca i32\ncall void @llvm.lifetime.start.p0(i64 2,ptr %p)\nret i8 7}'
    elif invalid=='nonzero':text=dynamic_source('%q=getelementptr i8,ptr %p,i32 1\ncall void @llvm.lifetime.start.p0(i64 -1,ptr %q)\nret i8 7')
    elif invalid=='select':text=dynamic_source('%q=select i1 true,ptr %p,ptr %p\ncall void @llvm.lifetime.start.p0(i64 -1,ptr %q)\nret i8 7')
    elif invalid=='global':text=MARKERS+'@g=global i8 7\ndefine i8 @compute(){call void @llvm.lifetime.start.p0(i64 1,ptr @g)\nret i8 7}'
    else:text=MARKERS+'define i8 @compute(ptr %p){call void @llvm.lifetime.start.p0(i64 -1,ptr %p)\nret i8 7}'
    with pytest.raises(LLVMError):compile_ir(text,function='compute',optimize=optimize)


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_independent_clang_vla_references(level,binary,optimize,tmp_path):
    compiler=shutil.which('clang')
    if not compiler:pytest.skip('Clang unavailable')
    base=[compiler,'-std=c11',f'-O{level}',str(HERE/'examples/dynamic-lifetimes-reference.c')]
    path=tmp_path/('source.bc' if binary else 'source.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'native.so';subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library));rng=random.Random(407)
    for name in ['lifetime_last_reference','lifetime_loop_reference']:
        reference=getattr(native,name);reference.argtypes=[ctypes.c_uint32]*2;reference.restype=ctypes.c_uint32
        with font(tmp_path,path,function=name,optimize=optimize,limits=Limits(max_steps=16,max_memory_bytes=128)) as machine:
            for _ in range(10):
                args=(rng.getrandbits(32),rng.getrandbits(32))
                assert machine.invoke(*args)==reference(*args)


LIFETIME_DEMOS=[d for d in DEMOS if 'dynamic-lifetimes' in d[1]]
@pytest.mark.parametrize('name,path,function,args,expected',LIFETIME_DEMOS)
def test_dynamic_lifetime_bitcode_reproduces_bundled_fonts(name,path,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/path.replace('.ll','.bc'),function=function,**demo_options(path)) as machine:
        assert machine.invoke(*args)==expected
        assert (tmp_path/'test.ttf').read_bytes()==(HERE/'fonts'/(name+'.ttf')).read_bytes()
        assert (tmp_path/'test.json').read_bytes()==(HERE/'fonts'/(name+'.json')).read_bytes()
