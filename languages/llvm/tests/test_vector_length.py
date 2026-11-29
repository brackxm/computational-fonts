# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Fixed and scalable chunk lengths and complete VP tail loops."""
import ctypes
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font
from test_bits_hints import bitcode
from test_vectors import native_vector
from test_masked_memory import encode
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit
from build_examples import DEMOS, demo_options


def source(width=32,factor=4,*,scalable=False,attributes=''):
    name=f'llvm.experimental.get.vector.length.i{width}'
    return f'''declare i32 @{name}(i{width},i32 immarg,i1 immarg)
define i32 @compute(i{width} %count){attributes}{{
%r=call i32 @{name}(i{width} %count,i32 {factor},i1 {str(scalable).lower()})
ret i32 %r}}'''


def assert_legal_length(count,factor,result):
    if not count:assert result==0;return
    iterations=(count+factor-1)//factor
    lower=(count+iterations-1)//iterations
    assert lower<=result<=min(count,factor)


@pytest.mark.parametrize('width',[1,3,8,32,33,64,65,128])
@pytest.mark.parametrize('factor',[1,3,4,16])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_fixed_length_native_and_specification_bounds(width,factor,binary,optimize,tmp_path):
    text=source(width,factor);mask=(1<<width)-1;rng=random.Random(712+width+factor)
    with native_vector(tmp_path,text) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        counts=[0,1,factor-1,factor,factor+1,2*factor-1,2*factor,mask]+[rng.getrandbits(width) for _ in range(8)]
        for count in sorted({n&mask for n in counts}):
            args=encode([count],width)
            actual=machine.invoke(*args);reference=native(*args)
            assert actual==min(count,factor)
            # Other hardware may choose a smaller balanced chunk. Both choices
            # must satisfy LLVM's specified bounds; no target choice is assumed.
            assert_legal_length(count,factor,actual)
            assert_legal_length(count,factor,reference)
        assert machine.manifest.get('vector_length_policy')=='min-count-vf' or optimize
        assert machine.manifest.get('vector_length_intrinsics') or optimize


@pytest.mark.parametrize('width,scale', [(1,1),(1,4),(3,4),(32,8),(64,16)])
@pytest.mark.parametrize('binary', [False,True])
def test_vscale_result_and_overflow_poison(width,scale,binary,tmp_path):
    text = f'''declare i{width} @llvm.vscale.i{width}()
define i{width} @compute() vscale_range({scale}) {{
  %scale = call i{width} @llvm.vscale.i{width}()
  ret i{width} %scale
}}'''
    with font(tmp_path, bitcode(text) if binary else text, optimize=binary) as machine:
        if scale < 1<<width:
            assert machine.invoke()==scale
            if not binary: assert machine.manifest['vscale_values']==[scale]
        else:
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke()
            if binary:
                assert machine.manifest['optimization_skipped']['reason']=='vscale-overflow-poison'


@pytest.mark.parametrize('entry_attributes,callee_attributes', [
    (' vscale_range(4)',''),
    (' vscale_range(2,4)',' vscale_range(4,8)'),
    ('',' vscale_range(4)'),
])
@pytest.mark.parametrize('optimize', [False,True])
def test_vscale_and_scalable_chunk_share_the_same_proof(entry_attributes,callee_attributes,optimize,tmp_path):
    text = source(64,3,scalable=True,attributes=callee_attributes).replace('@compute(', '@chunk(')
    text = text.replace('ret i32 %r}', '''%scale = call i32 @llvm.vscale.i32()
%length_and_scale = add i32 %r, %scale
ret i32 %length_and_scale}''')
    text += f'''
declare i32 @llvm.vscale.i32()
define i32 @compute(i64 %count){entry_attributes} {{
  %result = call i32 @chunk(i64 %count)
  ret i32 %result
}}'''
    with font(tmp_path, bitcode(text) if optimize else text, function='compute', optimize=optimize) as machine:
        for count in (0,1,11,12,13,(1<<64)-1):
            assert machine.invoke(count)==min(count,12)+4
        if not optimize: assert machine.manifest['vector_length_policy']=='min-count-scaled-vf'


@pytest.mark.parametrize('width,factor,attributes', [(1,3,''),(3,4,' vscale_range(2,0)')])
def test_scalable_length_returns_small_counts_without_an_exact_scale(width,factor,attributes,tmp_path):
    text = source(width,factor,scalable=True,attributes=attributes)
    with font(tmp_path,text) as machine:
        for count in range(1<<width):
            assert machine.invoke(count)==count


@pytest.mark.parametrize('count', ['3','undef','poison'])
def test_scalable_length_accepts_small_and_undefined_constant_counts(count,tmp_path):
    text = source(64,4,scalable=True).replace('i64 %count,i32 4',f'i64 {count},i32 4')
    with font(tmp_path,text) as machine:
        if count=='poison':
            with pytest.raises(WasmTrap,match='poison_result'):
                machine.invoke(0)
        else:
            assert machine.invoke(0)==(3 if count=='3' else 0)


@pytest.mark.parametrize('optimize', [False,True])
def test_scalable_length_overflow_poisons_the_chosen_length(optimize,tmp_path):
    text = source(64,8,scalable=True,attributes=' vscale_range(1073741824)')
    with font(tmp_path,bitcode(text) if optimize else text,optimize=optimize) as machine:
        assert machine.invoke(0)==0
        assert machine.invoke((1<<32)-1)==(1<<32)-1
        for count in (1<<32,1<<33,(1<<64)-1):
            with pytest.raises(WasmTrap, match='poison_result'):
                machine.invoke(count)


def test_vscale_rejects_conflicting_and_unknown_bounds():
    text = '''declare i32 @llvm.vscale.i32()
define i32 @callee() vscale_range(2) {
  %v = call i32 @llvm.vscale.i32()
  ret i32 %v
}
define i32 @compute() vscale_range(4) {
  %v = call i32 @callee()
  ret i32 %v
}'''
    with pytest.raises(LLVMError, match='conflicts with the entry vscale_range'):
        compile_ir(text,function='compute')
    text = text.replace('vscale_range(2)','"example"="vscale_range(2,2)"').replace('vscale_range(4)','vscale_range(2,4)')
    with pytest.raises(LLVMError, match='requires an exact vscale_range'):
        compile_ir(text,function='compute')


@pytest.mark.parametrize('factor',[1,3,4,16])
def test_exhaustive_small_counts_and_monotone_chunk_sequences(factor,tmp_path):
    text=source(8,factor)
    with native_vector(tmp_path,text) as native,font(tmp_path,text,function='compute') as machine:
        lengths=[machine.invoke(count) for count in range(256)]
        for count in range(256):
            remaining=count;previous=factor;steps=0
            while remaining:
                length=lengths[remaining]
                assert_legal_length(remaining,factor,length)
                assert 0<length<=previous
                previous=length;remaining-=length;steps+=1
            assert steps==(count+factor-1)//factor
            assert lengths[count]==min(count,factor)
            assert_legal_length(count,factor,native(count))


@pytest.mark.parametrize('control',['count','factor','scalable'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_length_poison_and_call_site_range_promises(control,binary,optimize,tmp_path):
    text=source()
    if control=='count':text=text.replace('i32 %count,i32 4','i32 poison,i32 4')
    if control=='factor':text=text.replace('i32 4,i1 false','i32 range(i32 0,4) 4,i1 false')
    if control=='scalable':text=text.replace('i1 false)', 'i1 range(i1 1,0) false)')
    data = bitcode(text) if binary else text
    if control in ('factor','scalable') and llvm.llvm_version_info>=(22,):
        with pytest.raises(LLVMError,match='immarg value .* out of range'):
            compile_ir(data,function='compute',optimize=optimize)
        return
    with font(tmp_path,data,function='compute',optimize=optimize) as machine:
        with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(7)


@pytest.mark.parametrize('optimize',[False,True])
def test_unused_and_frozen_length_poison(optimize,tmp_path):
    text=source().replace('i32 %count,i32 4','i32 poison,i32 4').replace('ret i32 %r}', 'ret i32 7}')
    with font(tmp_path,text,function='compute',optimize=optimize) as machine:assert machine.invoke(0)==7
    text=text.replace('ret i32 7}', '%f=freeze i32 %r\n%same=icmp eq i32 %f,%f\n%out=zext i1 %same to i32\nret i32 %out}')
    with font(tmp_path,text,function='compute',optimize=optimize) as machine:assert machine.invoke(0)==1


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_noundef_contracts_are_guarded_even_if_length_is_unused(binary,optimize,tmp_path):
    text=source().replace('@compute(', '@inner(')
    text=('i32 noundef %count,i32 4').join(text.rsplit('i32 %count,i32 4',1))
    text+='''\ndefine i32 @compute(i1 %run){br i1 %run,label %use,label %done
use:%r=call i32 @inner(i32 poison)
br label %done
done:ret i32 7}'''
    with font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'):machine.invoke(1)
        assert machine.invoke(0)==7


@pytest.mark.parametrize('invalid',['zero','too_large','negative','scalable','dynamic_factor','dynamic_scalable','poison_factor','poison_scalable','too_wide'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_invalid_vector_length_profiles_reject_before_optimization(invalid,binary,optimize):
    text=source()
    if invalid in ('zero','too_large','negative'):
        text=text.replace('i32 4,i1 false','i32 '+{'zero':'0','too_large':'17','negative':'-1'}[invalid]+',i1 false')
    elif invalid=='scalable':text=text.replace('i1 false)','i1 true)')
    elif invalid=='dynamic_factor':text=text.replace('i32 4,i1 false','i32 %count,i1 false')
    elif invalid=='dynamic_scalable':
        text=text.replace('i32 %count){','i32 %count,i1 %flag){').replace('i1 false)','i1 %flag)')
    elif invalid=='poison_factor':text=text.replace('i32 4,i1 false','i32 poison,i1 false')
    elif invalid=='poison_scalable':text=text.replace('i1 false)','i1 poison)')
    else:text=source(129)
    # Even a discarded result must not bypass the supported-profile check.
    text=text.replace('ret i32 %r}', 'ret i32 7}')
    with pytest.raises((LLVMError,RuntimeError)):
        compile_ir(bitcode(text) if binary else text,function='compute',optimize=optimize)


def test_length_gate_limit():
    with pytest.raises(ResourceLimit,match='max_gates'):
        compile_ir(source(128),function='compute',limits=Limits(max_gates=8))


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
@pytest.mark.parametrize('scalable', [False,True])
def test_length_drives_native_vp_load_reduction_and_tail_loops(binary,optimize,scalable,tmp_path):
    text=(HERE/'examples/vector-length.ll').read_text();rng=random.Random(610)
    reference = text
    if scalable:
        text = text.replace('%count){\nentry:', '%count) vscale_range(2){\nentry:')
        text = text.replace('i32 %left,i32 4,i1 false','i32 %left,i32 2,i1 true')
    with native_vector(tmp_path,reference,function='vector_length_sum') as native,font(tmp_path,bitcode(text) if binary else text,function='vector_length_sum',optimize=optimize,limits=Limits(max_steps=4)) as machine:
        for count in [*range(10),0xffffffff]:
            for values in [list(range(1,9)),[0xffffffff]*8,[rng.getrandbits(32) for _ in range(8)]]:
                expected=sum(values[:min(count,8)])&0xffffffff
                assert machine.invoke(*values,count)==native(*values,count)==expected


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_independent_clang_length_and_loop_oracles(level,binary,optimize,tmp_path):
    clang=shutil.which('clang')
    if not clang:pytest.skip('Clang unavailable')
    path=tmp_path/('reference.bc' if binary else 'reference.ll')
    base=[clang,'-std=c11',f'-O{level}',str(HERE/'examples/vector-length-reference.c')]
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'reference.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library));text=(HERE/'examples/vector-length.ll').read_text();data=bitcode(text) if binary else text
    for entry,ref,arity,types in [('vector_length32','length_reference32',1,[ctypes.c_uint32]),('vector_length128','length_reference128',2,[ctypes.c_uint64]*2)]:
        reference=getattr(native,ref);reference.argtypes=types;reference.restype=ctypes.c_uint32
        with font(tmp_path,data,function=entry,optimize=optimize) as length,font(tmp_path,path,function=ref,optimize=optimize) as scalar:
            cases=[(x,) for x in [0,1,3,4,17,0xffffffff]] if arity==1 else [(0,0),(15,0),(16,0),(1<<32,0),(0,1),(0xffffffffffffffff,0xffffffffffffffff)]
            for args in cases:assert length.invoke(*args)==scalar.invoke(*args)==reference(*args)
    reference=native.length_reference_sum;reference.argtypes=[ctypes.c_uint32]*9;reference.restype=ctypes.c_uint32
    with font(tmp_path,data,function='vector_length_sum',optimize=optimize,limits=Limits(max_steps=4)) as length:
        for count in [*range(10),0xffffffff]:
            values=list(range(1,9));assert length.invoke(*values,count)==reference(*values,count)


LENGTH_DEMOS=[d for d in DEMOS if 'vector-length' in d[1]]
@pytest.mark.parametrize('name,path,function,args,expected',LENGTH_DEMOS)
def test_vector_length_bitcode_reproduces_bundled_fonts(name,path,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/path.replace('.ll','.bc'),function=function,**demo_options(path)) as machine:
        assert machine.invoke(*args)==expected
        assert (tmp_path/'test.ttf').read_bytes()==(HERE/'fonts'/(name+'.ttf')).read_bytes()
        assert (tmp_path/'test.json').read_bytes()==(HERE/'fonts'/(name+'.json')).read_bytes()
