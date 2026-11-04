# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Block addresses, computed goto and bounded function-local dispatch."""
import ctypes
import itertools
import json
import shutil
import subprocess

import pytest

from test_llvm import HERE, font
from test_bits_hints import bitcode
from test_vectors import native_vector
from llvmfont import compile_ir, Limits, LLVMError
from fontcircuit.runtime import WasmTrap, ExecutionBoundExceeded
from fontcircuit.gsub.circuit import ResourceLimit
from build_examples import DEMOS, demo_options


def dispatch_source(route='direct'):
    transfer=''
    target='%p'
    if route=='memory':
        transfer='%slot=alloca ptr,align 8\nstore ptr %p,ptr %slot\n%target=load ptr,ptr %slot'
        target='%target'
    if route=='copy':
        transfer='''%slot=alloca ptr,align 8
%copy=alloca ptr,align 8
store ptr %p,ptr %slot
call void @llvm.memcpy.p0.p0.i64(ptr %copy,ptr %slot,i64 8,i1 false)
%target=load ptr,ptr %copy'''
        target='%target'
    if route=='vector':
        transfer='''%slot=alloca <2 x ptr>,align 8
%v0=insertelement <2 x ptr> poison,ptr %p,i32 0
%v=insertelement <2 x ptr> %v0,ptr blockaddress(@compute,%d),i32 1
store <2 x ptr> %v,ptr %slot,align 8
%loaded=load <2 x ptr>,ptr %slot,align 8
%lane=and i32 %which,1
%target=extractelement <2 x ptr> %loaded,i32 %lane'''
        target='%target'
    return f'''@labels=constant [4 x ptr] [ptr blockaddress(@compute,%a),ptr blockaddress(@compute,%b),ptr blockaddress(@compute,%c),ptr blockaddress(@compute,%d)],align 8
declare void @llvm.memcpy.p0.p0.i64(ptr,ptr,i64,i1)
define i32 @compute(i32 %x,i32 %which){{
%index=and i32 %which,3
%cell=getelementptr [4 x ptr],ptr @labels,i64 0,i32 %index
%p=load ptr,ptr %cell
{transfer}
indirectbr ptr {target},[label %a,label %b,label %c,label %d]
a: %a0=add i32 %x,3
ret i32 %a0
b: %b0=xor i32 %x,5
ret i32 %b0
c: %c0=mul i32 %x,7
ret i32 %c0
d: %d0=sub i32 %x,4
ret i32 %d0}}'''


@pytest.mark.parametrize('route',['direct','memory','copy','vector'])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_computed_dispatch_and_pointer_transport_native(route,pointer_model,binary,optimize,tmp_path):
    source=dispatch_source(route)
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,
            function='compute',pointer_model=pointer_model,optimize=optimize) as machine:
        for x,which in itertools.product([0,10,0xffffffff],range(4)):
            index=3 if route=='vector' and which&1 else which
            expected=[x+3,x^5,x*7,x-4][index]&0xffffffff
            assert machine.invoke(x,which)==native(x,which)==expected
        if not optimize: assert machine.manifest['block_address_model']=='function-local-labels-v1'


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('entry',['indirect_phi','indirect_loop'])
def test_indirect_edges_preserve_phi_and_loop_state_native(pointer_model,binary,optimize,entry,tmp_path):
    source=(HERE/'examples/indirect-branch.ll').read_text()
    with native_vector(tmp_path,source,function=entry) as native, font(tmp_path,bitcode(source) if binary else source,
            function=entry,pointer_model=pointer_model,optimize=optimize,limits=Limits(max_steps=32)) as machine:
        if entry=='indirect_phi':
            for x,y,which in itertools.product([0,11,0xffffffff],[7,20],[0,1]):
                assert machine.invoke(x,y,which)==native(x,y,which)==((x+7 if which else y^5)&0xffffffff)
        else:
            for count in range(7): assert machine.invoke(count)==native(count)==count*(count-1)//2


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_virtual_label_bits_are_restored_before_branching_native(binary,optimize,tmp_path):
    source=(HERE/'examples/indirect-label-bits.ll').read_text()
    with native_vector(tmp_path,source,function='indirect_label_bits') as native, font(tmp_path,bitcode(source) if binary else source,
            function='indirect_label_bits',pointer_model='virtual',optimize=optimize) as machine:
        for x,which in itertools.product([0,10,0xffffffff],[0,1]):
            assert machine.invoke(x,which)==native(x,which)==((x+7 if which else x^5)&0xffffffff)


@pytest.mark.parametrize('bad',['null','poison','data','function','foreign','unlisted','offset','frozen_poison'])
@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_invalid_indirect_targets_are_guarded(bad,pointer_model,tmp_path):
    setup=''
    target={'null':'null','poison':'poison','data':'%data','function':'@other',
            'foreign':'blockaddress(@other,%far)','unlisted':'blockaddress(@compute,%unlisted)',
            'offset':'%changed','frozen_poison':'%frozen'}[bad]
    if bad=='offset': setup='%changed=getelementptr i8,ptr blockaddress(@compute,%a),i64 1'
    if bad=='frozen_poison': setup='%frozen=freeze ptr poison'
    source=f'''define i32 @other(){{br label %far
far:ret i32 0}}
define i32 @compute(i1 %run){{%data=alloca i32
br i1 %run,label %dispatch,label %done
dispatch:{setup}
indirectbr ptr {target},[label %a,label %b]
a:ret i32 11
b:ret i32 19
unlisted:ret i32 23
done:ret i32 7}}'''
    with font(tmp_path,source,function='compute',pointer_model=pointer_model) as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='invalid_indirect_branch'): machine.invoke(1)
        assert machine.invoke(0)==7


def test_raw_integer_cannot_forge_even_a_matching_label_address(tmp_path):
    source='''define i32 @compute(i64 %bits){%target=inttoptr i64 %bits to ptr
indirectbr ptr %target,[label %a,label %b]
a:ret i32 11
b:ret i32 19}'''
    with font(tmp_path,source,function='compute',pointer_model='virtual') as machine:
        addresses=machine.manifest['block_addresses']['compute']
        for bits in [0,*[identity<<32 for identity in addresses.values()]]:
            with pytest.raises(WasmTrap,match='invalid_indirect_branch'): machine.invoke(bits)


def test_integer_arithmetic_cannot_acquire_another_label_origin(tmp_path):
    source='''define i32 @compute(){%bits=ptrtoint ptr blockaddress(@compute,%a) to i64
%other=add i64 %bits,4294967296
%target=inttoptr i64 %other to ptr
indirectbr ptr %target,[label %a,label %b]
a:ret i32 11
b:ret i32 19}'''
    with font(tmp_path,source,function='compute',pointer_model='virtual') as machine:
        with pytest.raises(WasmTrap,match='invalid_indirect_branch'): machine.invoke()


@pytest.mark.parametrize('optimize',[False,True])
def test_label_address_is_nonnull_without_executing_its_function_native(optimize,tmp_path):
    source='''define i32 @other(){br label %target
target:ret i32 19}
define i1 @compute(){%r=icmp ne ptr blockaddress(@other,%target),null
ret i1 %r}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute',optimize=optimize) as machine:
        assert machine.invoke()==native()==1


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_numeric_and_quoted_label_names_remain_distinct_native(binary,optimize,tmp_path):
    source='''define i32 @compute(i32 %0){br label %2
2: %3=icmp eq i32 %0,0
%4=select i1 %3,ptr blockaddress(@compute,%5),ptr blockaddress(@compute,%"5")
indirectbr ptr %4,[label %5,label %"5"]
5:ret i32 11
"5":ret i32 19}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,
            function='compute',optimize=optimize) as machine:
        for which in [0,1]: assert machine.invoke(which)==native(which)==(11 if which==0 else 19)


@pytest.mark.parametrize('binary',[False,True])
def test_quoted_function_and_comma_label_names_native(binary,tmp_path):
    source='''define i32 @"jump function"(i1 %which){
%p=select i1 %which,ptr blockaddress(@"jump function",%"label, one"),ptr blockaddress(@"jump function",%"label two")
indirectbr ptr %p,[label %"label, one",label %"label two"]
"label, one":ret i32 11
"label two":ret i32 19}
define i32 @compute(i1 %which){%r=call i32 @"jump function"(i1 %which)
ret i32 %r}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,function='compute') as machine:
        for which in [0,1]: assert machine.invoke(which)==native(which)==(11 if which else 19)


@pytest.mark.parametrize('optimize',[False,True])
def test_function_alias_entry_keeps_block_ownership_native(optimize,tmp_path):
    source='''@alias=alias i32 (i32,i32),ptr @compute
'''+dispatch_source()+'''\ndefine i32 @driver(i32 %x,i32 %which){%r=call i32 @alias(i32 %x,i32 %which)
ret i32 %r}'''
    with native_vector(tmp_path,source,function='driver') as native, font(tmp_path,source,function='alias',optimize=optimize) as machine:
        for x,which in itertools.product([0,10,0xffffffff],range(4)): assert machine.invoke(x,which)==native(x,which)


def target_source(count=17,duplicate=False):
    targets=','.join('label %b0' if duplicate else f'label %b{i}' for i in range(count))
    blocks='b0:ret i32 7' if duplicate else '\n'.join(f'b{i}:ret i32 {i}' for i in range(count))
    return f'define i32 @compute(){{indirectbr ptr blockaddress(@compute,%b0),[{targets}]\n{blocks}}}'


@pytest.mark.parametrize('optimize',[False,True])
def test_target_count_limit_is_checked_before_optimization(optimize,tmp_path):
    source=target_source()
    with pytest.raises(ResourceLimit,match='max_indirect_targets'):
        compile_ir(source,function='compute',optimize=optimize)
    with font(tmp_path,source,function='compute',limits=Limits(max_indirect_targets=17),optimize=optimize) as machine:
        assert machine.invoke()==0


def test_duplicate_destination_labels_do_not_consume_extra_targets_native(tmp_path):
    source=target_source(20,duplicate=True)
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        assert machine.invoke()==native()==7


def test_empty_destination_list_is_an_invalid_executed_branch(tmp_path):
    source='define i32 @compute(){indirectbr ptr null,[]}'
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='invalid_indirect_branch'): machine.invoke()


def test_basic_block_and_lowering_budgets_apply(tmp_path):
    source=(HERE/'examples/indirect-branch.ll').read_text()
    with font(tmp_path,source,function='indirect_loop',limits=Limits(max_steps=8)) as machine:
        assert machine.invoke(2)==1
        with pytest.raises(ExecutionBoundExceeded,match='block_steps'): machine.invoke(9)
        assert machine.invoke(2)==1
    with pytest.raises(ResourceLimit,match='max_lowered_instructions'):
        compile_ir(dispatch_source(),function='compute',limits=Limits(max_lowered_instructions=5))


@pytest.mark.parametrize('use',['load','call','free'])
def test_block_addresses_are_neither_data_nor_function_pointers(use,tmp_path):
    action={'load':'%r=load i8,ptr blockaddress(@compute,%a)',
            'call':'%target=select i1 true,ptr blockaddress(@compute,%a),ptr null\ncall void %target()',
            'free':'call void @free(ptr blockaddress(@compute,%a))'}[use]
    source='declare void @free(ptr)\ndefine void @compute(){'+action+'\nret void\na:ret void}'
    with font(tmp_path,source,function='compute') as machine:
        expected={'load':'invalid_memory','call':'invalid_indirect_call','free':'invalid_free'}[use]
        with pytest.raises(WasmTrap,match=expected): machine.invoke()


@pytest.mark.parametrize('level',[0,1],ids=['O0','O1'])
@pytest.mark.parametrize('binary',[False,True],ids=['text','bitcode'])
@pytest.mark.parametrize('optimize',[False,True],ids=['plain','optimized'])
def test_clang_computed_goto_frontend_native(level,binary,optimize,tmp_path):
    compiler=shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    base=[compiler,'-std=gnu11',f'-O{level}','-Xclang','-disable-lifetime-markers',str(HERE/'examples/computed-goto.c')]
    path=tmp_path/('computed.bc' if binary else 'computed.ll')
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'computed.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library))
    for entry in ('computed_table','computed_copy','computed_transfer','threaded_code'):
        reference=getattr(native,entry);reference.restype=ctypes.c_uint32
        reference.argtypes=[ctypes.c_uint32]*(3 if entry=='threaded_code' else 2)
        with font(tmp_path,path,function=entry,optimize=optimize,
                  limits=Limits(max_steps=32,max_call_depth=4,max_memory_bytes=256)) as machine:
            if entry=='threaded_code':
                for value,code,count in itertools.product([0,10,0xffffffff],[0,36,0xaaaaaaaa,3],range(4)):
                    assert machine.invoke(value,code,count)==reference(value,code,count),(value,code,count)
            else:
                for value,which in itertools.product([0,10,0xffffffff],range(4)):
                    assert machine.invoke(value,which)==reference(value,which),(entry,value,which)


BRANCH_DEMOS=[demo for demo in DEMOS if demo[1] in ('clang-computed-goto.ll','indirect-branch.ll','indirect-label-bits.ll')]
@pytest.mark.parametrize('name,source,function,args,expected',BRANCH_DEMOS)
def test_bundled_indirect_branch_bitcode_reproduces_fonts(name,source,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/source.replace('.ll','.bc'),function=function,**demo_options(source)) as machine:
        assert machine.invoke(*args)==expected
        bundled=HERE/'fonts'/(name+'.ttf')
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
        assert machine.manifest==json.loads(bundled.with_suffix('.json').read_text())
