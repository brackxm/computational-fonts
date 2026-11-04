# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Fixed integer vectors: native ABI-independent references and actual shaping."""
from contextlib import contextmanager
import ctypes
import itertools
import os
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font, evaluate, reference
from test_bits_hints import bitcode
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit


@contextmanager
def native_vector(tmp_path,source,function='compute',*,link_flags=(),optimize=False):
    """LLVM-generated i64-array shims avoid assuming any host vector ABI."""
    compiler=shutil.which('clang')
    if not compiler: pytest.skip('Clang required to link native vector reference')
    llvm.initialize_native_target(); llvm.initialize_native_asmprinter()
    lines=[]; inputs=0; outputs=0; serial=0
    def emit(instruction):
        nonlocal serial
        name=f'%t{serial}'; serial+=1; lines.append(name+'='+instruction); return name
    def children(t):
        return list(t.elements)*t.element_count if t.is_vector or t.is_array else list(t.elements)
    def argument(t):
        nonlocal inputs
        if t.is_vector or t.is_array or t.is_struct:
            value='poison'
            for i,element in enumerate(children(t)):
                lane=argument(element)
                instruction=(f'insertelement {t} {value},{element} {lane},i32 {i}' if t.is_vector else
                             f'insertvalue {t} {value},{element} {lane},{i}')
                value=emit(instruction)
            return value
        width=int(str(t)[1:]); parts=[]
        for offset in range(0,width,64):
            pointer=emit(f'getelementptr i64,ptr %inputs,i64 {inputs}'); inputs+=1
            part=emit(f'load i64,ptr {pointer}')
            if width!=64: part=emit(f'{"trunc" if width<64 else "zext"} i64 {part} to {t}')
            if offset: part=emit(f'shl {t} {part},{offset}')
            parts.append(part)
        return parts[0] if len(parts)==1 else emit(f'or {t} {parts[0]},{parts[1]}')
    def result(t,value):
        nonlocal outputs
        if str(t)=='void': return
        if t.is_vector or t.is_array or t.is_struct:
            for i,element in enumerate(children(t)):
                lane=emit(f'extractelement {t} {value},i32 {i}' if t.is_vector else f'extractvalue {t} {value},{i}')
                result(element,lane)
            return
        width=int(str(t)[1:])
        for offset in range(0,width,64):
            part=emit(f'lshr {t} {value},{offset}') if offset else value
            if width!=64: part=emit(f'{"zext" if width<64 else "trunc"} {t} {part} to i64')
            pointer=emit(f'getelementptr i64,ptr %outputs,i64 {outputs}'); outputs+=1
            lines.append(f'store i64 {part},ptr {pointer}')
    with llvm.parse_assembly(source) as module:
        entry=module.get_function(function)
        parameters=list(entry.global_value_type.get_function_parameters())
        returned=entry.global_value_type.get_function_return()
        values=[argument(t) for t in parameters]
        call=f'call {returned} @{function}('+','.join(f'{t} {v}' for t,v in zip(parameters,values))+')'
        value=emit(call) if str(returned)!='void' else None
        if value is None: lines.append(call)
        result(returned,value)
    source+='\ndefine void @__llvmfont_vector_reference(ptr %inputs,ptr %outputs){\n'+'\n'.join(lines)+'\nret void}\n'
    with llvm.parse_assembly(source) as module:
        module.verify(); module.triple=llvm.get_default_triple()
        # The reference is one closed module. Bind its supplied bodies locally
        # rather than interposing a host libc symbol with the same name on ELF.
        for function in module.functions:
            if (not function.is_declaration and function.linkage.name not in ('internal','private')
                    and function.name!='__llvmfont_vector_reference'):
                function.visibility='hidden'
        with llvm.Target.from_default_triple().create_target_machine(opt=0,reloc='pic') as machine:
            if optimize:
                # LLVM's fixed subvector intrinsics need canonicalization to
                # shuffles before ARM instruction selection for unusual widths.
                with llvm.create_pipeline_tuning_options(speed_level=2) as tuning:
                    with llvm.create_pass_builder(machine,tuning) as builder:
                        with builder.getModulePassManager() as passes: passes.run(module,builder)
            obj=tmp_path/'native.o'; obj.write_bytes(machine.emit_object(module))
    path=tmp_path/'native.dylib'
    subprocess.run([compiler,'-shared',str(obj),*link_flags,'-o',str(path)],check=True,capture_output=True)
    library=ctypes.CDLL(str(path))
    execute=library.__llvmfont_vector_reference
    execute.argtypes=[ctypes.POINTER(ctypes.c_uint64)]*2; execute.restype=None
    def invoke(*args):
        assert len(args)==inputs
        input_=(ctypes.c_uint64*inputs)(*args); output=(ctypes.c_uint64*outputs)()
        execute(input_,output)
        return output[0] if outputs==1 else tuple(output)
    yield invoke


@pytest.mark.parametrize('width',[3,8,33,65])
@pytest.mark.parametrize('operation',['add','sub','mul','and','or','xor','shl','lshr','ashr','udiv','sdiv','urem','srem'])
def test_vector_arithmetic_native(width,operation,tmp_path):
    source=f'define <3 x i{width}> @compute(<3 x i{width}> %a,<3 x i{width}> %b){{%r={operation} <3 x i{width}> %a,%b\nret <3 x i{width}> %r}}'
    rng=random.Random(width); mask=(1<<width)-1
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        for _ in range(8):
            a=[rng.getrandbits(width) for _ in range(3)]
            b=[rng.randrange(width) if operation in ('shl','lshr','ashr') else rng.randrange(1,1<<width) for _ in range(3)]
            if operation[0]=='s' and operation.endswith(('div','rem')):
                b=[1 if x==1<<(width-1) and y==mask else y for x,y in zip(a,b)]
            def encode(values): return [part for value in values for part in ([value] if width<=64 else [value&((1<<64)-1),value>>64])]
            args=encode(a)+encode(b)
            expected=tuple(encode([reference(operation,x,y,width) for x,y in zip(a,b)]))
            assert machine.invoke(*args)==native(*args)==expected


@pytest.mark.parametrize('predicate',['eq','ne','ugt','uge','ult','ule','sgt','sge','slt','sle'])
@pytest.mark.parametrize('binary',[False,True])
def test_vector_comparison_and_select_native(predicate,binary,tmp_path):
    source=f'''define <4 x i8> @compute(<4 x i8> %a,<4 x i8> %b){{
 %c=icmp {predicate} <4 x i8> %a,%b
 %r=select <4 x i1> %c,<4 x i8> %a,<4 x i8> %b
 ret <4 x i8> %r}}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,function='compute') as machine:
        for values in [(0,127,128,255,255,128,127,0),(1,1,1,1,1,1,1,1)]:
            assert machine.invoke(*values)==native(*values)


@pytest.mark.parametrize('operation,original,target',[('trunc',33,7),('zext',7,33),('sext',7,65)])
def test_vector_conversions_native(operation,original,target,tmp_path):
    source=f'''define <3 x i{target}> @compute(<3 x i{original}> %v){{
 %r={operation} <3 x i{original}> %v to <3 x i{target}>
 ret <3 x i{target}> %r}}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        values=[0,(1<<(original-1)),(1<<original)-1]
        assert machine.invoke(*values)==native(*values)


@pytest.mark.parametrize('operation',['add','mul','and','or','xor','smin','smax','umin','umax'])
@pytest.mark.parametrize('width',[1,8,33])
def test_integer_reductions_native(operation,width,tmp_path):
    source=f'''declare i{width} @llvm.vector.reduce.{operation}.v4i{width}(<4 x i{width}>)
define i{width} @compute(<4 x i{width}> %v){{
 %r=call i{width} @llvm.vector.reduce.{operation}.v4i{width}(<4 x i{width}> %v)
 ret i{width} %r}}'''
    rng=random.Random(33)
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        for values in [[0,1,(1<<(width-1)),(1<<width)-1]]+[[rng.getrandbits(width) for _ in range(4)] for _ in range(8)]:
            assert machine.invoke(*values)==native(*values)


@pytest.mark.parametrize('operation',['ctpop','ctlz','cttz','abs','fshl','fshr','bitreverse','bswap','smin','umax','uadd.sat','sshl.sat','uadd.with.overflow'])
def test_vector_intrinsics_native(operation,tmp_path):
    signature='<4 x i8>,i1' if operation in ('ctlz','cttz','abs') else '<4 x i8>,<4 x i8>,<4 x i8>' if operation in ('fshl','fshr') else '<4 x i8>' if operation in ('ctpop','bitreverse','bswap') else '<4 x i8>,<4 x i8>'
    width=16 if operation=='bswap' else 8
    signature=signature.replace('i8','i'+str(width))
    result=f'{{<4 x i{width}>,<4 x i1>}}' if operation.endswith('overflow') else f'<4 x i{width}>'
    call=signature.replace(f'<4 x i{width}>',f'<4 x i{width}> %a',1)
    if ',<4' in call: call=call.replace(f',<4 x i{width}>',f',<4 x i{width}> %b',1)
    if ',<4' in call.split('%b')[-1]: call=call.rsplit(',',1)[0]+f',<4 x i{width}> %b'
    call=call.replace(',i1',',i1 false')
    source=f'''declare {result} @llvm.{operation}.v4i{width}({signature})
define {result} @compute(<4 x i{width}> %a,<4 x i{width}> %b){{
 %r=call {result} @llvm.{operation}.v4i{width}({call})
 ret {result} %r}}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        values=[0,1,1<<(width-1),(1<<width)-1,0,1,3,7]
        assert machine.invoke(*values)==native(*values)


@pytest.mark.parametrize('index_width',[1,3,8,65,128])
@pytest.mark.parametrize('insert',[False,True])
def test_dynamic_lane_access_native_and_poison(index_width,insert,tmp_path):
    operation=f'%v=insertelement <4 x i8> %a,i8 99,i{index_width} %index' if insert else f'%v=extractelement <4 x i8> %a,i{index_width} %index'
    result='<4 x i8>' if insert else 'i8'
    source=f'define {result} @compute(<4 x i8> %a,i{index_width} %index){{{operation}\nret {result} %v}}'
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        for index in [0,1,2,3,4,7,(1<<index_width)-1]:
            if index>=1<<index_width: continue
            args=[10,20,30,40]+([index] if index_width<=64 else [index&((1<<64)-1),index>>64])
            if index<4: assert machine.invoke(*args)==native(*args)
            else:
                with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(*args)


def test_shuffle_poison_and_lane_freeze(tmp_path):
    source='''define <4 x i8> @compute(<4 x i8> %a){
 %v=shufflevector <4 x i8> %a,<4 x i8> poison,<4 x i32> <i32 3,i32 poison,i32 0,i32 undef>
 %r=freeze <4 x i8> %v
 ret <4 x i8> %r}'''
    with font(tmp_path,source,function='compute') as machine: assert machine.invoke(10,20,30,40)==(40,0,10,0)
    source=source.replace('%r=freeze <4 x i8> %v','%r=add <4 x i8> %v,zeroinitializer')
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(10,20,30,40)


@pytest.mark.parametrize('source_type,target_type,args',[
    ('i32','<4 x i8>',[0x12345678]),('<4 x i8>','i32',[0x78,0x56,0x34,0x12]),
    ('<4 x i3>','<3 x i4>',[1,2,3,4]),('<2 x i64>','i128',[1,2]),
    ('i128','<2 x i64>',[1,2]),('<3 x i16>','<2 x i24>',[1,2,3])])
def test_integer_vector_bitcasts_native(source_type,target_type,args,tmp_path):
    source=f'define {target_type} @compute({source_type} %a){{%r=bitcast {source_type} %a to {target_type}\nret {target_type} %r}}'
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(*args)==native(*args)


def test_bitcast_poison_only_affects_overlapping_lanes(tmp_path):
    source='''define <4 x i8> @compute(){
 %v=bitcast <2 x i16> <i16 258,i16 poison> to <4 x i8>
 %r=freeze <4 x i8> %v
 ret <4 x i8> %r}'''
    with font(tmp_path,source,function='compute') as machine: assert machine.invoke()==(2,1,0,0)


@pytest.mark.parametrize('width,count',[(8,4),(16,3),(24,3),(32,4),(64,2),(128,2)])
def test_vector_memory_globals_and_padding_native(width,count,tmp_path):
    typ=f'<{count} x i{width}>'
    source=f'''@g=constant {typ} <'''+','.join(f'i{width} {i+1}' for i in range(count))+f'''>
define {typ} @compute({typ} %a){{
 %p=alloca {typ}
 store {typ} %a,ptr %p
 %v=load {typ},ptr %p
 %g=load {typ},ptr @g
 %r=add {typ} %v,%g
 ret {typ} %r}}'''
    values=[part for i in range(count) for part in ([i*10] if width<=64 else [i*10,1])]
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(*values)==native(*values)


def test_vector_memory_preserves_lane_poison(tmp_path):
    source='''define i16 @compute(){%p=alloca <3 x i16>
 store <3 x i16> <i16 7,i16 poison,i16 9>,ptr %p
 %v=load <3 x i16>,ptr %p
 %r=extractelement <3 x i16> %v,i32 2
 ret i16 %r}'''
    with font(tmp_path,source,function='compute') as machine: assert machine.invoke()==9


@pytest.mark.parametrize('site',['attribute','metadata'])
def test_vector_range_contracts_are_per_lane(site,tmp_path):
    if site=='attribute':
        source='''define <4 x i8> @compute(<4 x i8> range(i8 0,4) %v){%r=freeze <4 x i8> %v
ret <4 x i8> %r}'''
    else:
        source='''define <4 x i8> @compute(<4 x i8> %v){%p=alloca <4 x i8>
store <4 x i8> %v,ptr %p
%r=load <4 x i8>,ptr %p,!range !0
%f=freeze <4 x i8> %r
ret <4 x i8> %f}
!0=!{i8 0,i8 4}'''
    with font(tmp_path,source,function='compute') as machine: assert machine.invoke(0,3,4,255)==(0,3,0,0)


def test_vector_calls_branches_phi_and_byval_sret(tmp_path):
    source='''%S=type {<4 x i8>,i8}
define <4 x i8> @first(<4 x i8> %a){%r=add <4 x i8> %a,<i8 1,i8 2,i8 3,i8 4>
ret <4 x i8> %r}
define <4 x i8> @second(<4 x i8> %a){ret <4 x i8> %a}
define <4 x i8> @compute(i1 %choose,<4 x i8> %a){
 br i1 %choose,label %yes,label %no
yes: %x=call <4 x i8> @first(<4 x i8> %a)
 br label %join
no: br label %join
join: %p=phi ptr [@first,%yes],[@second,%no]
 %v=phi <4 x i8> [%x,%yes],[%a,%no]
 %r=call <4 x i8> %p(<4 x i8> %v)
 ret <4 x i8> %r}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        for choose in [0,1]: assert machine.invoke(choose,1,2,3,4)==native(choose,1,2,3,4)
    source='''%S=type {<4 x i8>,i8}
define void @compute(ptr sret(%S) %out,ptr byval(%S) %in){%v=load %S,ptr %in
store %S %v,ptr %out
ret void}'''
    with font(tmp_path,source,function='compute') as machine: assert machine.invoke(1,2,3,4,9)==(1,2,3,4,9)


@pytest.mark.parametrize('source',[
    'define <vscale x 4 x i32> @f(<vscale x 4 x i32> %v){ret <vscale x 4 x i32> %v}',
    'define <4 x float> @f(<4 x float> %v){ret <4 x float> %v}',
    'define <4 x ptr> @f(<4 x ptr> %v){ret <4 x ptr> %v}',
    'define <4 x i3> @f(){%p=alloca <4 x i3>\n%v=load <4 x i3>,ptr %p\nret <4 x i3> %v}',
    'define i64 @f(ptr %p){%v=ptrtoint ptr %p to i64\nret i64 %v}',
    'define i64 @f(ptr %p){%v=bitcast ptr %p to i64\nret i64 %v}',
])
def test_unsupported_vector_and_pointer_forms_are_explicit(source):
    with pytest.raises(LLVMError): compile_ir(source)


def test_vector_lane_limit():
    with pytest.raises(ResourceLimit,match='16 lanes'):
        compile_ir('define <17 x i8> @f(<17 x i8> %v){ret <17 x i8> %v}')


@pytest.mark.parametrize('language',['clang','rust'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_frontend_vector_programs_against_native(language,binary,optimize,tmp_path):
    rust=language=='rust'
    compiler=(os.environ.get('RUSTC') or shutil.which('rustc')) if rust else shutil.which('clang')
    if not compiler: pytest.skip(language+' unavailable')
    source=HERE/'examples'/('vectors.rs' if rust else 'vectors.c')
    path=tmp_path/('vectors.bc' if binary else 'vectors.ll')
    base=([compiler,'--edition=2021','-C','opt-level=3','-C','panic=abort',str(source)] if rust else [compiler,'-O2',str(source)])
    command=base+(['--crate-type=lib','--emit='+('llvm-bc' if binary else 'llvm-ir')] if rust else ['-emit-llvm','-c' if binary else '-S'])
    subprocess.run(command+['-o',str(path)],check=True,capture_output=True)
    with (llvm.parse_bitcode(path.read_bytes()) if binary else llvm.parse_assembly(path.read_text())) as module:
        text=str(module)
    assert ('<8 x i32>' if rust else '<4 x i32>') in text and 'llvm.vector.reduce.add.' in text
    library_path=tmp_path/'vectors.dylib'
    command=base+(['--crate-type=cdylib','--cfg','native_reference'] if rust else ['-shared','-fPIC'])
    subprocess.run(command+['-o',str(library_path)],check=True,capture_output=True)
    library=ctypes.CDLL(str(library_path)); rng=random.Random(11)
    functions=[('rust_vector_map',5),('rust_vector_sum',4)] if rust else [('vector_mix',5),('vector_reduce',4),('vector_loop',4)]
    for name,arity in functions:
        reference=getattr(library,name); reference.argtypes=[ctypes.c_uint32]*arity; reference.restype=ctypes.c_uint32
        with font(tmp_path,path,function=name,optimize=optimize,limits=Limits(max_steps=32)) as machine:
            for _ in range(20):
                values=[rng.getrandbits(32) for _ in range(arity)]
                assert machine.invoke(*values)==reference(*values)


@pytest.mark.parametrize('instruction,arguments,expected',[
    ('add nsw <4 x i8> %a,<i8 1,i8 1,i8 1,i8 1>',[127,128,1,255],(0,129,2,0)),
    ('add nuw <4 x i8> %a,<i8 1,i8 1,i8 1,i8 1>',[127,128,1,255],(128,129,2,0)),
    ('or disjoint <4 x i8> %a,<i8 1,i8 1,i8 1,i8 1>',[0,1,2,3],(1,0,3,0)),
    ('shl nsw <4 x i8> %a,<i8 1,i8 1,i8 1,i8 8>',[64,128,1,0],(0,0,2,0)),
    ('lshr exact <4 x i8> %a,<i8 1,i8 1,i8 1,i8 8>',[2,3,4,0],(1,0,2,0)),
])
def test_vector_lane_poison_flags(instruction,arguments,expected,tmp_path):
    source=f'''define <4 x i8> @compute(<4 x i8> %a){{%v={instruction}
 %r=freeze <4 x i8> %v
 ret <4 x i8> %r}}'''
    with font(tmp_path,source,function='compute') as machine: assert machine.invoke(*arguments)==expected


@pytest.mark.parametrize('operation,source_width,target_width,values,expected',[
    ('zext nneg',8,16,[0,127,128,255],(0,127,0,0)),
    ('trunc nsw',16,8,[127,128,65535,0],(127,0,255,0)),
    ('trunc nuw',16,8,[255,256,65535,0],(255,0,0,0)),
])
def test_vector_conversion_poison(operation,source_width,target_width,values,expected,tmp_path):
    source=f'''define <4 x i{target_width}> @compute(<4 x i{source_width}> %a){{
 %v={operation} <4 x i{source_width}> %a to <4 x i{target_width}>
 %r=freeze <4 x i{target_width}> %v
 ret <4 x i{target_width}> %r}}'''
    with font(tmp_path,source,function='compute') as machine: assert machine.invoke(*values)==expected


def test_vector_select_masks_only_chosen_lane_poison(tmp_path):
    source='''define <4 x i8> @compute(){
 %r=select <4 x i1> <i1 true,i1 false,i1 true,i1 false>,<4 x i8> <i8 1,i8 poison,i8 3,i8 poison>,<4 x i8> <i8 poison,i8 2,i8 poison,i8 4>
 ret <4 x i8> %r}'''
    with font(tmp_path,source,function='compute') as machine: assert machine.invoke()==(1,2,3,4)


def test_vector_division_fault_in_an_unused_lane_is_guarded(tmp_path):
    source='''define i8 @compute(i1 %take){
 br i1 %take,label %yes,label %no
yes:
 %v=udiv <4 x i8> <i8 7,i8 8,i8 9,i8 10>,<i8 0,i8 2,i8 3,i8 5>
 %r=extractelement <4 x i8> %v,i32 1
 ret i8 %r
no: ret i8 7}'''
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(1)


@pytest.mark.parametrize('where',['alloca','gep'])
def test_scalable_source_types_are_rejected_before_llvm_layout(where,tmp_path):
    import sys
    instruction=('%p=alloca <vscale x 4 x i32>' if where=='alloca' else
                 '%p=getelementptr <vscale x 4 x i32>,ptr null,i64 1')
    source='define i8 @f(){'+instruction+'\nret i8 7}'
    # A regression must fail this test instead of aborting the entire runner
    # inside LLVM's fixed-size layout API.
    code='import sys; sys.path.insert(0,'+repr(str(HERE))+'); from llvmfont import compile_ir,LLVMError\ntry: compile_ir('+repr(source)+')\nexcept LLVMError: pass\nelse: raise AssertionError("scalable source was accepted")'
    process=subprocess.run([sys.executable,'-c',code],capture_output=True,text=True)
    assert process.returncode==0,process.stderr


@pytest.mark.parametrize('operation',['add nsw','sub nuw','lshr exact'])
def test_exhaustive_i3_vector_lane_poison_refinement(operation,tmp_path):
    source=f'''define <2 x i3> @compute(<2 x i3> %a){{
 %v={operation} <2 x i3> %a,<i3 1,i3 1>
 %r=freeze <2 x i3> %v
 ret <2 x i3> %r}}'''
    def expected(value):
        if operation=='add nsw': return 0 if value==3 else (value+1)&7
        if operation=='sub nuw': return 0 if value==0 else value-1
        return 0 if value&1 else value>>1
    program=compile_ir(source,function='compute')
    with font(tmp_path,source,function='compute') as machine:
        for a,b in itertools.product(range(8),repeat=2):
            result=(expected(a),expected(b))
            assert evaluate(program,[a,b])==(result,set())
            assert machine.invoke(a,b)==result


@pytest.mark.parametrize('mask',[[0,3,2,1],[1,1,1,1],[0,2]])
def test_shuffle_changes_lane_count_and_handles_splat_masks(mask,tmp_path):
    n=len(mask)
    source=f'''define <{n} x i8> @compute(<2 x i8> %a,<2 x i8> %b){{
 %r=shufflevector <2 x i8> %a,<2 x i8> %b,<{n} x i32> <'''+','.join(f'i32 {i}' for i in mask)+f'''>
 ret <{n} x i8> %r}}'''
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(10,20,30,40)==native(10,20,30,40)==tuple([10,20,30,40][i] for i in mask)
