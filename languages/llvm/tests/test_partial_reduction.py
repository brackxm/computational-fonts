# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Strided integer partial sums checked against actual native LLVM and scalar C."""
import ctypes
from contextlib import nullcontext
import itertools
import json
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


def source(width=32,count=2,factor=2):
    a,b=f'<{count} x i{width}>',f'<{count*factor} x i{width}>'
    name=f'llvm.experimental.vector.partial.reduce.add.v{count}i{width}.v{count*factor}i{width}'
    return f'''declare {a} @{name}({a},{b})
define {a} @compute({a} %start,{b} %values){{
%r=call {a} @{name}({a} %start,{b} %values)
ret {a} %r}}'''


@pytest.mark.parametrize('width',[1,3,8,33,65,128])
@pytest.mark.parametrize('count,factor',[(1,1),(1,16),(2,2),(3,3),(4,4),(16,1)])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_integer_partial_reduction_matches_strided_oracle(width,count,factor,binary,optimize,tmp_path):
    text=source(width,count,factor);rng=random.Random(101+width+count);mask=(1<<width)-1
    # The promoted LLVM 22 intrinsic allows other groupings, and its native
    # backend cannot legalize every width. The original intrinsic is the
    # native oracle for the strided grouping.
    reference = native_vector(tmp_path,text) if llvm.llvm_version_info<(22,) else nullcontext()
    with reference as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        cases=[([0]*count,[0]*(count*factor)),([mask]*count,[mask]*(count*factor)),
               (list(range(count)),list(range(count*factor)))]
        cases += [([rng.getrandbits(width) for _ in range(count)],[rng.getrandbits(width) for _ in range(count*factor)]) for _ in range(4)]
        for start,values in cases:
            start=[x&mask for x in start];values=[x&mask for x in values]
            args=encode(start+values,width)
            expected=tuple(encode([(a+sum(values[i::count]))&mask for i,a in enumerate(start)],width))
            expected = expected[0] if len(expected)==1 else expected
            assert machine.invoke(*args)==expected
            if native is not None:
                assert native(*args)==expected
        assert machine.manifest.get('partial_reduction_intrinsics') or optimize


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
@pytest.mark.parametrize('poisoned',['start0','start1','value0','value1','value2','value3'])
def test_partial_poison_is_confined_to_contributing_lanes(poisoned,binary,optimize,tmp_path):
    start=['3','5'];values=['7','11','13','17']
    if poisoned.startswith('start'):start[int(poisoned[-1])]='poison'
    else:values[int(poisoned[-1])]='poison'
    text=source()
    # Replace only the call, keeping the function's parameter names intact.
    arguments='<2 x i32> <'+','.join('i32 '+x for x in start)+'>,<4 x i32> <'+','.join('i32 '+x for x in values)+'>'
    text=(arguments+')').join(text.rsplit('<2 x i32> %start,<4 x i32> %values)',1))
    text=text.replace('ret <2 x i32> %r}', '''%lane=extractelement <2 x i32> %r,i32 %which
ret i32 %lane}''').replace('define <2 x i32> @compute(<2 x i32> %start,<4 x i32> %values)',
                                             'define i32 @compute(<2 x i32> %start,<4 x i32> %values,i32 %which)')
    bad=int(poisoned[-1])%2
    with font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for which in [0,1]:
            if which==bad:
                with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(*([0]*6),which)
            else:assert machine.invoke(*([0]*6),which)==(23 if which==0 else 33)


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
@pytest.mark.parametrize('position',['accumulator','source'])
def test_partial_pointer_authority_native(position,binary,optimize,tmp_path):
    text=(HERE/'examples/partial-reduction-addresses.ll').read_text()
    if position=='source':
        text=text.replace('i64 %ai,i32 0','i64 0,i32 0').replace('i64 %bi,i32 1','i64 0,i32 1')
        text=text.replace(' %r=call', ''' %v0=insertelement <4 x i64> zeroinitializer,i64 %ai,i32 2
 %values=insertelement <4 x i64> %v0,i64 %bi,i32 3
 %r=call''').replace('<4 x i64> zeroinitializer)', '<4 x i64> %values)')
    with native_vector(tmp_path,text,function='partial_pointer') as native,font(tmp_path,bitcode(text) if binary else text,function='partial_pointer',pointer_model='virtual',optimize=optimize) as machine:
        for x,y,which in itertools.product([0,42,0xffffffff],[3,19],[0,1]):
            assert machine.invoke(x,y,which)==native(x,y,which)==(x if which==0 else y)


@pytest.mark.parametrize('position',['accumulator','source'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_unrelated_lanes_cannot_lend_pointer_authority(position,binary,optimize,tmp_path):
    text=(HERE/'examples/partial-reduction-addresses.ll').read_text()
    text=text.replace('i32 %which){','i32 %which,i64 %raw){')
    if position=='accumulator':text=text.replace('i64 %bi,i32 1','i64 %raw,i32 1')
    else:
        text=text.replace(' %r=call', ''' %values=insertelement <4 x i64> zeroinitializer,i64 %raw,i32 3
 %r=call''').replace('i64 %bi,i32 1','i64 0,i32 1').replace('<4 x i64> zeroinitializer)', '<4 x i64> %values)')
    with font(tmp_path,bitcode(text) if binary else text,function='partial_pointer',pointer_model='virtual',optimize=optimize) as machine:
        for raw in [0,1<<32,2<<32]:
            assert machine.invoke(42,19,0,raw)==42
            with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(42,19,1,raw)


@pytest.mark.parametrize('optimize',[False,True])
def test_partial_unused_and_frozen_poison(optimize,tmp_path):
    text='''declare <2 x i32> @llvm.experimental.vector.partial.reduce.add.v2i32.v4i32(<2 x i32>,<4 x i32>)
define i32 @compute(){
%r=call <2 x i32> @llvm.experimental.vector.partial.reduce.add.v2i32.v4i32(<2 x i32> poison,<4 x i32> poison)
ret i32 7}'''
    with font(tmp_path,text,function='compute',optimize=optimize) as machine:assert machine.invoke()==7
    text=text.replace('ret i32 7}', '''%f=freeze <2 x i32> %r
%x=extractelement <2 x i32> %f,i32 0
%same=icmp eq i32 %x,%x
%result=zext i1 %same to i32
ret i32 %result}''')
    with font(tmp_path,text,function='compute',optimize=optimize) as machine:assert machine.invoke()==1


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_partial_call_contracts_and_inactive_calls(binary,optimize,tmp_path):
    text=source().replace('@compute(', '@inner(')
    text=('<2 x i32> noundef %start,<4 x i32> %values)').join(text.rsplit('<2 x i32> %start,<4 x i32> %values)',1))
    args='<2 x i32> poison,<4 x i32> zeroinitializer'
    text+='''\ndefine i32 @compute(i1 %run){br i1 %run,label %reduce,label %done
reduce:%r=call <2 x i32> @inner('''+args+''')
br label %done
done:ret i32 7}'''
    with font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'):machine.invoke(1)


@pytest.mark.parametrize('invalid',['not_multiple','smaller','width','result','pointer','float','scalable','too_many'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_partial_invalid_shapes_reject_before_optimization(invalid,binary,optimize):
    text=source()
    if invalid in ('not_multiple','smaller'):
        n=3 if invalid=='not_multiple' else 1
        text=text.replace('v4i32',f'v{n}i32').replace('<4 x i32>',f'<{n} x i32>')
    elif invalid=='width':text=text.replace('v4i32','v4i8').replace('<4 x i32>','<4 x i8>')
    elif invalid=='result':text=text.replace('define <2 x i32>','define <1 x i32>').replace('%r=call <2 x i32>','%r=call <1 x i32>').replace('ret <2 x i32>','ret <1 x i32>')
    elif invalid=='pointer':text=text.replace('i32','ptr').replace('v2ptr','v2p0').replace('v4ptr','v4p0')
    elif invalid=='float':text=text.replace('i32','float').replace('v2float','v2f32').replace('v4float','v4f32')
    elif invalid=='scalable':text=text.replace('<2 x','<vscale x 2 x').replace('<4 x','<vscale x 4 x').replace('.v2i32','.nxv2i32').replace('.v4i32','.nxv4i32')
    else:text=source(count=1,factor=17)
    # Some illegal intrinsic signatures fail LLVM verification itself.
    with pytest.raises((LLVMError,ResourceLimit,RuntimeError)):
        compile_ir(bitcode(text) if binary else text,function='compute',optimize=optimize)


def test_partial_gate_and_expansion_budgets():
    with pytest.raises(ResourceLimit,match='max_gates'):
        compile_ir(source(),function='compute',limits=Limits(max_gates=16))
    with pytest.raises(ResourceLimit,match='max_lowered_instructions'):
        compile_ir(source(),function='compute',limits=Limits(max_lowered_instructions=4))


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_independent_clang_scalar_partial_sums(level,binary,optimize,tmp_path):
    clang=shutil.which('clang')
    if not clang:pytest.skip('Clang unavailable')
    path=tmp_path/('reference.bc' if binary else 'reference.ll')
    base=[clang,'-std=c11',f'-O{level}',str(HERE/'examples/partial-reduction-reference.c')]
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'reference.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library)).partial_reference
    native.argtypes=[ctypes.c_uint32]*6;native.restype=ctypes.c_uint32
    text=source()+'''\ndefine i32 @checksum(i32 %a,i32 %b,i32 %x0,i32 %x1,i32 %x2,i32 %x3){
%s0=insertelement <2 x i32> poison,i32 %a,i32 0
%start=insertelement <2 x i32> %s0,i32 %b,i32 1
%v0=insertelement <4 x i32> poison,i32 %x0,i32 0
%v1=insertelement <4 x i32> %v0,i32 %x1,i32 1
%v2=insertelement <4 x i32> %v1,i32 %x2,i32 2
%values=insertelement <4 x i32> %v2,i32 %x3,i32 3
%r=call <2 x i32> @compute(<2 x i32> %start,<4 x i32> %values)
%lo=extractelement <2 x i32> %r,i32 0
%hi=extractelement <2 x i32> %r,i32 1
%result=xor i32 %lo,%hi
ret i32 %result}'''
    rng=random.Random(927)
    with font(tmp_path,bitcode(text) if binary else text,function='checksum',optimize=optimize) as predicated,font(tmp_path,path,function='partial_reference',optimize=optimize) as scalar:
        for args in [[0]*6,[0xffffffff]*6,[100,200,1,2,4,8]]+[[rng.getrandbits(32) for _ in range(6)] for _ in range(12)]:
            assert predicated.invoke(*args)==scalar.invoke(*args)==native(*args)


PARTIAL_DEMOS=[d for d in DEMOS if 'partial-reduction' in d[1]]
@pytest.mark.parametrize('name,path,function,args,expected',PARTIAL_DEMOS)
def test_partial_bitcode_reproduces_bundled_fonts(name,path,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/path.replace('.ll','.bc'),function=function,**demo_options(path)) as machine:
        assert machine.invoke(*args)==expected
        assert (tmp_path/'test.ttf').read_bytes()==(HERE/'fonts'/(name+'.ttf')).read_bytes()
        expected_manifest = json.loads((HERE/'fonts'/(name+'.json')).read_text())
        expected_manifest['llvm_version'] = list(llvm.llvm_version_info)
        if llvm.llvm_version_info>=(22,) and 'partial_reduction_intrinsics' in expected_manifest:
            expected_manifest['partial_reduction_intrinsics'] = [
                intrinsic.replace('llvm.experimental.','llvm.',1)
                for intrinsic in expected_manifest['partial_reduction_intrinsics']
            ]
        assert machine.manifest==expected_manifest
