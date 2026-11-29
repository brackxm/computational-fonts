# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Fixed-vector searches against native LLVM and independent scalar C."""
import ctypes
import itertools
import random
import re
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


@pytest.fixture(scope='module')
def membership_reference(tmp_path_factory):
    clang=shutil.which('clang')
    if not clang:pytest.skip('Clang unavailable')
    path=tmp_path_factory.mktemp('search-membership')
    source=path/'reference.c'
    source.write_text('''#include <stdint.h>
#include <string.h>
uint32_t membership(const uint64_t *data,const uint64_t *needles,
                    uint32_t count,uint32_t other,uint32_t parts,uint32_t mask){
 uint32_t found=0;
 for(uint32_t i=0;i<count;++i)if(mask&(1u<<i))
  for(uint32_t j=0;j<other;++j)
   if(!memcmp(data+i*parts,needles+j*parts,parts*sizeof(uint64_t))){found|=1u<<i;break;}
 return found;
}''')
    library=path/'reference.so'
    subprocess.run([clang,'-O2','-shared','-fPIC',str(source),'-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library));execute=native.membership
    execute.argtypes=[ctypes.POINTER(ctypes.c_uint64)]*2+[ctypes.c_uint32]*4
    execute.restype=ctypes.c_uint32
    def invoke(a,b,width,mask):
        x=encode(a,width);y=encode(b,width)
        return execute((ctypes.c_uint64*len(x))(*x),(ctypes.c_uint64*len(y))(*y),len(a),len(b),(width+63)//64,mask)
    return invoke


def last_reference(source):
    """LLVM 20's host last-active selector stalls; use ctlz + extractelement.

    This native reference locates the highest set mask bit independently of the
    font's lane selection. First-search and match use the actual intrinsics.
    """
    with llvm.parse_assembly(source) as module:
        definitions=[]
        for function in module.functions:
            if not function.name.startswith('llvm.experimental.vector.extract.last.active.'): continue
            typ,mask,result=function.global_value_type.get_function_parameters()
            count=typ.element_count
            original=function.name; replacement=original.replace('llvm.experimental.','reference.')
            body=f'''define {result} @{replacement}({typ} %data,{mask} %mask,{result} %fallback){{
%bits=bitcast {mask} %mask to i{count}
%leading=call i{count} @llvm.ctlz.i{count}(i{count} %bits,i1 false)
%index=sub i{count} {count-1},%leading
%value=extractelement {typ} %data,i{count} %index
%any=icmp ne i{count} %bits,0
%r=select i1 %any,{result} %value,{result} %fallback
ret {result} %r}}'''
            definitions.append((original,replacement,body,count))
    for original,replacement,body,count in definitions:
        source=re.sub(r'^declare .*@'+re.escape(original)+r'\([^\n]*\)[^\n]*$',body,source,flags=re.M)
        source=source.replace('@'+original+'(', '@'+replacement+'(')
    for count in sorted({x[3] for x in definitions}):
        source+=f'\ndeclare i{count} @llvm.ctlz.i{count}(i{count},i1 immarg)\n'
    return source


def first_source(width=8,count=4,result=8,zero_poison=False):
    typ=f'<{count} x i{width}>'
    name=f'llvm.experimental.cttz.elts.i{result}.v{count}i{width}'
    return f'''declare i{result} @{name}({typ},i1 immarg)
define i{result} @compute({typ} %x){{%r=call i{result} @{name}({typ} %x,i1 {str(zero_poison).lower()})
ret i{result} %r}}'''


def replace_call(source, old, new):
    return new.join(source.rsplit(old,1))


@pytest.mark.parametrize('width',[1,8,33,65,128])
@pytest.mark.parametrize('count',[1,3,16])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_first_nonzero_lane_native(width,count,binary,optimize,tmp_path):
    source=first_source(width,count)
    with native_vector(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for index in range(count+1):
            data=[0]*count
            if index<count:data[index]=(1<<(width-1))
            args=encode(data,width)
            assert machine.invoke(*args)==native(*args)==index
        assert machine.manifest.get('vector_search_intrinsics') or optimize


@pytest.mark.parametrize('width',[1,8,65])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_first_search_prefers_lowest_of_multiple_nonzero_lanes_native(width,binary,optimize,tmp_path):
    source=first_source(width=width)
    high=1<<(width-1)
    cases=[[high,high,0,0],[0,high,high,0],[0,0,high,high],[high,high,high,high]]
    with native_vector(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for values in cases:
            args=encode(values,width)
            assert machine.invoke(*args)==native(*args)==next(i for i,x in enumerate(values) if x)


@pytest.mark.parametrize('result,count',[(1,1),(2,3),(5,16),(33,3),(65,3),(128,3)])
@pytest.mark.parametrize('zero_poison',[False,True])
def test_first_result_width_and_zero_contract_native(result,count,zero_poison,tmp_path):
    source=first_source(count=count,result=result,zero_poison=zero_poison)
    with native_vector(tmp_path,source) as native,font(tmp_path,source,function='compute') as machine:
        for i in range(count):
            args=[0]*count;args[i]=7
            expected=tuple(encode([i],result));expected=expected[0] if len(expected)==1 else expected
            assert machine.invoke(*args)==native(*args)==expected
        if zero_poison:
            with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(*([0]*count))
        else:
            expected=tuple(encode([count],result));expected=expected[0] if len(expected)==1 else expected
            assert machine.invoke(*([0]*count))==native(*([0]*count))==expected


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_first_search_propagates_poison_from_its_flag(binary,optimize,tmp_path):
    source = first_source().replace('i1 false)', 'i1 range(i1 1, 0) false)')
    data = bitcode(source) if binary else source
    if llvm.llvm_version_info>=(21,):
        with pytest.raises(LLVMError,match='immarg value 0 out of range'):
            compile_ir(data,optimize=optimize)
        return
    with font(tmp_path,data,optimize=optimize) as machine:
        for args in [(0,0,0,0),(7,0,0,0)]:
            with pytest.raises(WasmTrap,match='poison_result'):
                machine.invoke(*args)


def match_source(width=8,count=4,needles=2):
    a,b,m=f'<{count} x i{width}>',f'<{needles} x i{width}>',f'<{count} x i1>'
    name=f'llvm.experimental.vector.match.v{count}i{width}.v{needles}i{width}'
    return f'''declare {m} @{name}({a},{b},{m})
define {m} @compute({a} %a,{b} %b,{m} %mask){{%r=call {m} @{name}({a} %a,{b} %b,{m} %mask)
ret {m} %r}}'''


@pytest.mark.parametrize('width',[1,8,33,65,128])
@pytest.mark.parametrize('count,needles',[(1,1),(2,5),(3,2),(4,3),(16,1)])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_masked_membership_native(width,count,needles,binary,optimize,tmp_path,membership_reference):
    source=match_source(width,count,needles)
    rng=random.Random(803);limit=(1<<width)-1
    with font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        masks=range(1<<count) if count<=4 else [0,1,0xaaaa,0x8000,0xffff]
        for bits in masks:
            a=[rng.getrandbits(width) for _ in range(count)]
            b=[a[i%count] if i&1 else limit for i in range(needles)]
            mask=[bits>>i&1 for i in range(count)]
            args=encode(a+b,width)+mask
            expected=tuple(int(on and x in b) for on,x in zip(mask,a))
            expected=expected[0] if count==1 else expected
            reference=membership_reference(a,b,width,bits)
            actual=tuple(reference>>i&1 for i in range(count))
            actual=actual[0] if count==1 else actual
            assert machine.invoke(*args)==actual==expected


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_canonical_membership_uses_actual_native_llvm_intrinsic(binary,optimize,tmp_path):
    source=match_source(32,4,2)
    with native_vector(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for mask in itertools.product([0,1],repeat=4):
            args=[3,5,7,9,5,9,*mask]
            assert machine.invoke(*args)==native(*args)==tuple(int(on and x in (5,9)) for x,on in zip(args,mask))


def last_source(width=8,count=4):
    v,m=f'<{count} x i{width}>',f'<{count} x i1>'
    name=f'llvm.experimental.vector.extract.last.active.v{count}i{width}'
    return f'''declare i{width} @{name}({v},{m},i{width})
define i{width} @compute({v} %v,{m} %mask,i{width} %fallback){{%r=call i{width} @{name}({v} %v,{m} %mask,i{width} %fallback)
ret i{width} %r}}'''


@pytest.mark.parametrize('width',[1,8,33,65,128])
@pytest.mark.parametrize('count',[1,3,16])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_last_active_value_native(width,count,binary,optimize,tmp_path):
    source=last_source(width,count)
    data=[(i+1)&((1<<width)-1) for i in range(count)];fallback=(1<<width)-1
    with native_vector(tmp_path,last_reference(source)) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        masks=range(1<<count) if count<=4 else [0,1,0xaaaa,0x8000,0xffff]
        for bits in masks:
            mask=[bits>>i&1 for i in range(count)]
            value=data[bits.bit_length()-1] if bits else fallback
            args=encode(data,width)+mask+encode([fallback],width)
            expected=tuple(encode([value],width));expected=expected[0] if len(expected)==1 else expected
            assert machine.invoke(*args)==native(*args)==expected


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_last_active_callback_native(pointer_model,binary,optimize,tmp_path):
    source=(HERE/'examples/vector-search.ll').read_text()
    with native_vector(tmp_path,last_reference(source),function='search_callback') as native,font(tmp_path,bitcode(source) if binary else source,function='search_callback',pointer_model=pointer_model,optimize=optimize) as machine:
        for x,mask in itertools.product([0,10,0xffffffff],range(16)):
            expected=x if mask&8 or mask==0 else x*7 if mask&4 else x-5 if mask&2 else x+3
            assert machine.invoke(x,mask)==native(x,mask)==expected&0xffffffff


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_last_active_integer_bits_keep_selected_pointer_authority(binary,optimize,tmp_path):
    source=(HERE/'examples/vector-search-addresses.ll').read_text()
    with native_vector(tmp_path,last_reference(source),function='search_pointer_bits') as native,font(tmp_path,bitcode(source) if binary else source,function='search_pointer_bits',pointer_model='virtual',optimize=optimize) as machine:
        for x,y,mask in itertools.product([0,42,0xffffffff],[3,19],range(4)):
            assert machine.invoke(x,y,mask)==native(x,y,mask)==(y if mask&2 else x)


@pytest.mark.parametrize('optimize',[False,True])
def test_unselected_pointer_bits_cannot_authorize_a_raw_integer(optimize,tmp_path):
    source=(HERE/'examples/vector-search-addresses.ll').read_text()
    source=source.replace('i32 %mask){','i32 %mask,i64 %raw){').replace('i64 %bi,i32 1','i64 %raw,i32 1')
    with font(tmp_path,source,function='search_pointer_bits',pointer_model='virtual',optimize=optimize) as machine:
        for bits in [0,1<<32,2<<32]:
            assert machine.invoke(42,19,0,bits)==42
            assert machine.invoke(42,19,1,bits)==42
            with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(42,19,2,bits)
            assert machine.invoke(42,19,0,bits)==42


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_last_active_block_labels_remain_function_local_native(pointer_model,tmp_path):
    source='''declare ptr @llvm.experimental.vector.extract.last.active.v2p0(<2 x ptr>,<2 x i1>,ptr)
define i32 @compute(i1 %which){
%m0=insertelement <2 x i1> zeroinitializer,i1 %which,i32 1
%p=call ptr @llvm.experimental.vector.extract.last.active.v2p0(<2 x ptr> <ptr blockaddress(@compute,%a),ptr blockaddress(@compute,%b)>,<2 x i1> %m0,ptr blockaddress(@compute,%a))
indirectbr ptr %p,[label %a,label %b]
a:ret i32 11
b:ret i32 19}'''
    with native_vector(tmp_path,last_reference(source)) as native,font(tmp_path,source,function='compute',pointer_model=pointer_model) as machine:
        for which in [0,1]:assert machine.invoke(which)==native(which)==(19 if which else 11)


@pytest.mark.parametrize('optimize',[False,True])
def test_unobserved_or_frozen_zero_poison_results_are_allowed(optimize,tmp_path):
    source=first_source(zero_poison=True).replace('define i8 @compute(<4 x i8> %x)', 'define i8 @compute()')
    frozen='%frozen=freeze i8 %r\n%same=icmp eq i8 %frozen,%frozen\n%yes=zext i1 %same to i8\nret i8 %yes'
    source=source.replace('<4 x i8> %x,i1 true','<4 x i8> zeroinitializer,i1 true').replace('ret i8 %r',frozen)
    with font(tmp_path,source,function='compute',optimize=optimize) as machine:
        assert machine.invoke()==1
    source=source.replace(frozen,'ret i8 7')
    with font(tmp_path,source,function='compute',optimize=optimize) as machine:
        assert machine.invoke()==7


@pytest.mark.parametrize('op',['first','last','match'])
def test_search_poison_values_and_inactive_operands(op,tmp_path):
    if op=='first':
        source=first_source().replace('<4 x i8> %x,i1 false','<4 x i8> <i8 poison,i8 0,i8 0,i8 0>,i1 false')
        args=[0]*4
        with font(tmp_path,source,function='compute') as machine:
            with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(*args)
        return
    if op=='last':
        source=replace_call(last_source(),'<4 x i8> %v,<4 x i1> %mask,i8 %fallback',
                                    '<4 x i8> <i8 poison,i8 7,i8 poison,i8 poison>,<4 x i1> %mask,i8 poison')
        args=[0]*4
        with font(tmp_path,source,function='compute') as machine:
            assert machine.invoke(*args,0,1,0,0,0)==7
            with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(*args,1,0,0,0,0)
            with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(*args,0,0,0,0,0)
    else:
        source=replace_call(match_source(),'<4 x i8> %a,<2 x i8> %b,<4 x i1> %mask',
                                      '<4 x i8> poison,<2 x i8> poison,<4 x i1> %mask')
        args=[0]*6
        with font(tmp_path,source,function='compute') as machine:
            assert machine.invoke(*args,0,0,0,0)==(0,0,0,0)
            with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(*args,1,0,0,0)


@pytest.mark.parametrize('op',['last','match'])
def test_poison_search_masks_are_guarded_support_diagnostics(op,tmp_path):
    source=last_source() if op=='last' else match_source()
    source=source.replace('define i8 @compute(', 'define i8 @inner(').replace('define <4 x i1> @compute(', 'define <4 x i1> @inner(')
    if op=='last':
        signature='i8';arguments='<4 x i8> zeroinitializer,<4 x i1> poison,i8 7'
    else:
        signature='<4 x i1>';arguments='<4 x i8> zeroinitializer,<2 x i8> zeroinitializer,<4 x i1> poison'
    source+='''\ndefine i8 @compute(i1 %run){br i1 %run,label %search,label %done
search:'''+f'%r=call {signature} @inner({arguments})'+'''\nbr label %done
done:ret i8 7}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='unsupported_poison_mask'):machine.invoke(1)
        assert machine.invoke(0)==7


@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('result,count',[(1,2),(2,4),(4,16)])
def test_first_search_requires_room_for_full_lane_count(result,count,optimize):
    with pytest.raises(LLVMError,match='represent the source lane count'):
        compile_ir(first_source(count=count,result=result),function='compute',optimize=optimize)


@pytest.mark.parametrize('op',['first','last','match'])
@pytest.mark.parametrize('optimize',[False,True])
def test_search_lane_budgets_apply_before_optimization(op,optimize):
    source=first_source(count=17) if op=='first' else last_source(count=17) if op=='last' else match_source(needles=17)
    with pytest.raises(ResourceLimit,match='16 lanes'):compile_ir(source,function='compute',optimize=optimize)


@pytest.mark.parametrize('optimize',[False,True])
def test_membership_requires_matching_integer_elements(optimize):
    source=match_source().replace('v2i8','v2i16').replace('<2 x i8>','<2 x i16>')
    with pytest.raises(LLVMError,match='matching integer element types|same element type'):
        compile_ir(source,function='compute',optimize=optimize)


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_independent_scalar_c_search_oracles(level,binary,optimize,tmp_path):
    clang=shutil.which('clang')
    if not clang:pytest.skip('Clang unavailable')
    library=tmp_path/'search.so'
    subprocess.run([clang,f'-O{level}','-shared','-fPIC',str(HERE/'examples/vector-search-reference.c'),'-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library))
    source=(HERE/'examples/vector-search.ll').read_text()
    functions=[('search_first','reference_first',4),('search_last','reference_last',6),('search_match','reference_match',7),('search_callback','reference_callback',2)]
    for entry,reference,count in functions:
        ref=getattr(native,reference);ref.argtypes=[ctypes.c_uint32]*count;ref.restype=ctypes.c_uint32
        with font(tmp_path,bitcode(source) if binary else source,function=entry,optimize=optimize) as machine:
            if entry=='search_first':
                cases=itertools.product([0,1,255],repeat=4)
            elif entry=='search_last':
                cases=([3,5,7,9,mask,42] for mask in range(16))
            elif entry=='search_match':
                cases=([3,5,7,9,5,9,mask] for mask in range(16))
            else:cases=itertools.product([0,10,0xffffffff],range(16))
            for args in cases:assert machine.invoke(*args)==ref(*args)


SEARCH_DEMOS=[d for d in DEMOS if d[1] in ('vector-search.ll','vector-search-addresses.ll')]
@pytest.mark.parametrize('name,source,function,args,expected',SEARCH_DEMOS)
def test_search_bitcode_reproduces_bundled_fonts(name,source,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/source.replace('.ll','.bc'),function=function,**demo_options(source)) as machine:
        assert machine.invoke(*args)==expected
        assert (tmp_path/'test.ttf').read_bytes()==(HERE/'fonts'/(name+'.ttf')).read_bytes()
        assert (tmp_path/'test.json').read_bytes()==(HERE/'fonts'/(name+'.json')).read_bytes()
