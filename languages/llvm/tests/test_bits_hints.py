# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Bit permutations, optimizer hints and same-sign comparisons in real GSUB."""
from contextlib import contextmanager
import ctypes
import itertools
import os
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font, evaluate
from llvmfont import compile_ir, LLVMError
from fontcircuit.runtime import WasmTrap

TYPES = {1:ctypes.c_uint8,8:ctypes.c_uint8,16:ctypes.c_uint16,
         32:ctypes.c_uint32,64:ctypes.c_uint64}


@contextmanager
def native(source,result,parameters,*,codegen_opt=2):
    llvm.initialize_native_target(); llvm.initialize_native_asmprinter()
    module = llvm.parse_assembly(source)
    module.verify(); module.triple = llvm.get_default_triple()
    target = llvm.Target.from_default_triple()
    with llvm.create_mcjit_compiler(module,target.create_target_machine(opt=codegen_opt)) as engine:
        engine.finalize_object()
        yield ctypes.CFUNCTYPE(TYPES[result],*(TYPES[w] for w in parameters))(
            engine.get_function_address('f'))


def bitcode(source):
    with llvm.parse_assembly(source) as module: return module.as_bitcode()


PERMUTATIONS = [('bitreverse',w) for w in (1,8,16,32,64)]+[('bswap',w) for w in (16,32,64)]


@pytest.mark.parametrize('op,width',PERMUTATIONS)
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_permutations_native_and_harfbuzz(op,width,binary,optimize,tmp_path):
    source = f'''declare i{width} @llvm.{op}.i{width}(i{width})
define i{width} @f(i{width} %x) {{
 %r=call i{width} @llvm.{op}.i{width}(i{width} %x)
 ret i{width} %r}}'''
    data = bitcode(source) if binary else source
    # Wiring permutations use output-copy GSUB stages, with no operation table.
    assert compile_ir(data,optimize=optimize).circuit.gate_count==0
    rng = random.Random(321+width)
    cases = list(range(1<<width)) if width<=8 else [0,(1<<width)-1,1,1<<(width-1)]
    cases += [rng.getrandbits(width) for _ in range(64)]
    with native(source,width,[width]) as reference, font(tmp_path,data,optimize=optimize) as machine:
        assert machine.manifest['metrics']['gates']<3*width+4
        for x in cases:
            expected = (int(f'{x:0{width}b}'[::-1],2) if op=='bitreverse' else
                        int.from_bytes(x.to_bytes(width//8,'little'),'big'))
            assert machine.invoke(x)==reference(x)&((1<<width)-1)==expected
        assert machine.shaper.shape(machine.encode([cases[-1]]))!=machine.encode([cases[-1]])


def test_bswap_exhaustive_i16():
    source = '''declare i16 @llvm.bswap.i16(i16)
define i16 @f(i16 %x){%r=call i16 @llvm.bswap.i16(i16 %x)
ret i16 %r}'''
    program = compile_ir(source)
    for x in range(65536): assert evaluate(program,[x])==(((x>>8)|((x&255)<<8),),set())


@pytest.mark.parametrize('op,width',[('bitreverse',8),('bswap',32)])
@pytest.mark.parametrize('use',['return','freeze','select'])
def test_permutation_poison_and_unchosen_values(op,width,use,tmp_path):
    tail = {'return':f'ret i{width} %r',
            'freeze':f'%v=freeze i{width} %r\nret i{width} %v',
            'select':f'%v=select i1 false,i{width} %r,i{width} 7\nret i{width} %v'}[use]
    source = f'''declare i{width} @llvm.{op}.i{width}(i{width})
define i{width} @f(){{%r=call i{width} @llvm.{op}.i{width}(i{width} poison)
{tail}}}'''
    with font(tmp_path,source) as machine:
        if use=='return':
            with pytest.raises(WasmTrap,match='poison_result'): machine.invoke()
        else: assert machine.invoke()==(0 if use=='freeze' else 7)


@pytest.mark.parametrize('probability',[False,True])
@pytest.mark.parametrize('width',[1,8,16,32,64])
@pytest.mark.parametrize('binary',[False,True])
def test_expect_preserves_runtime_value_native(probability,width,binary,tmp_path):
    suffix = 'expect.with.probability' if probability else 'expect'
    hint_type = ',double' if probability else ''
    hint = ',double 0.75' if probability else ''
    source = f'''declare i{width} @llvm.{suffix}.i{width}(i{width},i{width}{hint_type})
define i{width} @f(i{width} %x,i{width} %expected){{
 %r=call i{width} @llvm.{suffix}.i{width}(i{width} %x,i{width} %expected{hint})
 ret i{width} %r}}'''
    rng = random.Random(width)
    mask = (1<<width)-1
    with native(source,width,[width,width]) as reference, font(tmp_path,bitcode(source) if binary else source) as machine:
        for x,y in [(0,mask),(mask,0)]+[tuple(rng.getrandbits(width) for _ in range(2)) for _ in range(30)]:
            assert machine.invoke(x,y)==reference(x,y)&mask==x


@pytest.mark.parametrize('probability',[False,True])
@pytest.mark.parametrize('poison_value',[False,True])
def test_expect_poison_is_from_value_not_hint(probability,poison_value,tmp_path):
    suffix = 'expect.with.probability' if probability else 'expect'
    hint_type = ',double' if probability else ''
    hint = ',double 0.5' if probability else ''
    source = f'''declare i8 @llvm.{suffix}.i8(i8,i8{hint_type})
define i8 @f(i8 %x){{%r=call i8 @llvm.{suffix}.i8(i8 {'poison' if poison_value else '%x'},i8 poison{hint})
ret i8 %r}}'''
    with font(tmp_path,source) as machine:
        if poison_value:
            with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(42)
        else:
            with native(source,8,[8]) as reference: assert machine.invoke(42)==reference(42)==42


@pytest.mark.parametrize('optimize',[False,True])
def test_assume_is_predicated_across_calls_native(optimize,tmp_path):
    source = '''declare void @llvm.assume(i1)
define i8 @check(i1 %condition,i8 %x){
 call void @llvm.assume(i1 %condition)
 %r=add i8 %x,1
 ret i8 %r}
define i8 @f(i1 %take,i1 %condition,i8 %x){
 br i1 %take,label %yes,label %no
yes:
 %v=call i8 @check(i1 %condition,i8 %x)
 ret i8 %v
no: ret i8 %x}'''
    with native(source,8,[1,1,8]) as reference, font(tmp_path,source,function='f',optimize=optimize) as machine:
        for take,condition in [(0,0),(0,1),(1,1)]:
            for x in range(256): assert machine.invoke(take,condition,x)==reference(take,condition,x)
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1,0,42)


@pytest.mark.parametrize('condition',['false','poison','undef'])
def test_assume_bad_condition_only_faults_when_executed(condition,tmp_path):
    source = f'''declare void @llvm.assume(i1)
define i8 @f(i1 %take){{
 br i1 %take,label %yes,label %no
yes: call void @llvm.assume(i1 {condition})
 ret i8 8
no: ret i8 7}}'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1)


PREDICATES = ['eq','ne','ult','ule','ugt','uge','slt','sle','sgt','sge']


@pytest.mark.parametrize('predicate',PREDICATES)
@pytest.mark.parametrize('width',[1,8,32,64])
def test_icmp_samesign_native_and_poison(predicate,width,tmp_path):
    source = f'''define i1 @f(i{width} %x,i{width} %y){{
 %r=icmp samesign {predicate} i{width} %x,%y
 ret i1 %r}}'''
    rng = random.Random(width)
    mask = (1<<width)-1
    cases = [(0,0),(mask,mask),(0,mask),(mask,0),(1<<(width-1),mask)]
    cases += [tuple(rng.getrandbits(width) for _ in range(2)) for _ in range(40)]
    with native(source,1,[width,width]) as reference, font(tmp_path,source) as machine:
        for x,y in cases:
            if (x^y)>>(width-1):
                with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(x,y)
            else: assert machine.invoke(x,y)==reference(x,y)&1


def test_icmp_samesign_exhaustive_i8_and_selection(tmp_path):
    source = '''define i1 @f(i8 %x,i8 %y){%r=icmp samesign ult i8 %x,%y
ret i1 %r}'''
    program = compile_ir(source)
    for x,y in itertools.product(range(256),repeat=2):
        result,flags = evaluate(program,[x,y])
        if (x^y)&128: assert flags=={'trap.poison_result'}
        else: assert (result,flags)==((int(x<y),),set())
    source = '''define {i1,i1} @f(i1 %take,i8 %x,i8 %y){
 %r=icmp samesign eq i8 %x,%y
 %v=select i1 %take,i1 %r,i1 true
 %f=freeze i1 %r
 %a=insertvalue {i1,i1} zeroinitializer,i1 %v,0
 %b=insertvalue {i1,i1} %a,i1 %f,1
 ret {i1,i1} %b}'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(0,128,0)==(1,0)
        assert machine.invoke(1,128,128)==(1,1)
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(1,128,0)


@pytest.mark.parametrize('probability',['0.0','1.0'])
def test_probability_boundaries_preserve_value(probability,tmp_path):
    source = f'''declare i8 @llvm.expect.with.probability.i8(i8,i8,double)
define i8 @f(i8 %x){{%r=call i8 @llvm.expect.with.probability.i8(i8 %x,i8 7,double {probability})
ret i8 %r}}'''
    with native(source,8,[8]) as reference, font(tmp_path,source,optimize=True) as machine:
        for x in range(256): assert machine.invoke(x)==reference(x)==x


@pytest.mark.parametrize('probability',['-0.1','1.1','0x7FF8000000000000','poison','undef'])
def test_invalid_probability_is_rejected(probability):
    source = f'''declare i8 @llvm.expect.with.probability.i8(i8,i8,double)
define i8 @f(i8 %x){{%r=call i8 @llvm.expect.with.probability.i8(i8 %x,i8 0,double {probability})
ret i8 %r}}'''
    with pytest.raises(LLVMError): compile_ir(source)


def test_unsupported_assume_bundles_and_runtime_floating_point_remain_rejected():
    source = '''declare void @llvm.assume(i1)
define i8 @f(){call void @llvm.assume(i1 true) ["separate_storage"(ptr null,ptr null)]
ret i8 7}'''
    with pytest.raises(LLVMError,match='operand bundle'): compile_ir(source)
    with pytest.raises(LLVMError,match='unsupported integer type'):
        compile_ir('define double @f(double %x){ret double %x}')


@pytest.mark.parametrize('language',['clang','clang_raw','rust'])
def test_frontend_bits_programs_against_native(language,tmp_path):
    rust = language=='rust'
    compiler = (os.environ.get('RUSTC') or shutil.which('rustc')) if rust else shutil.which('clang')
    if not compiler: pytest.skip(language+' compiler unavailable')
    source = HERE/'examples'/('bits.rs' if rust else 'bits.c')
    library_path = tmp_path/'bits.dylib'
    if rust:
        base = [compiler,'--edition=2021','-C','opt-level=1','-C','panic=abort',str(source)]
        subprocess.run(base+['--crate-type=cdylib','--cfg','native_reference','-o',str(library_path)],check=True,capture_output=True)
    else:
        base = [compiler,'-O1','-fno-vectorize','-fno-slp-vectorize',str(source)]
        subprocess.run(base+['-shared','-fPIC','-o',str(library_path)],check=True,capture_output=True)
    library = ctypes.CDLL(str(library_path))
    for suffix,mode in [('ll','llvm-ir' if rust else '-S'),('bc','llvm-bc' if rust else '-c')]:
        path = tmp_path/('bits.'+suffix)
        command = (base+['--crate-type=lib','--emit='+mode] if rust else
                   base+['-emit-llvm',mode]+(['-Xclang','-disable-llvm-passes'] if language=='clang_raw' else []))
        subprocess.run(command+['-o',str(path)],check=True,capture_output=True)
        with (llvm.parse_bitcode(path.read_bytes()) if suffix=='bc' else llvm.parse_assembly(path.read_text())) as module:
            spelling = str(module)
        assert 'llvm.bswap.i32' in spelling and 'llvm.bitreverse.i32' in spelling
        assert 'llvm.assume' in spelling
        if language=='clang_raw': assert 'llvm.expect.with.probability' in spelling
        for name,width in [('swap32',32),('swap64',64),('reverse8',8),('reverse32',32),('assumed_mix32',32),('hinted_mix32',32)]:
            symbol = ('rust_' if rust else '')+name
            reference = getattr(library,symbol); reference.argtypes=[TYPES[width]]; reference.restype=TYPES[width]
            rng = random.Random(width)
            cases = [0,1,(1<<width)-1,1<<(width-1)]+[rng.getrandbits(width) for _ in range(24)]
            with font(tmp_path,path,function=symbol) as machine:
                for x in cases:
                    if name=='assumed_mix32' and not x: continue
                    assert machine.invoke(x)==reference(x),(language,symbol,x)
