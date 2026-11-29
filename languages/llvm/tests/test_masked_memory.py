# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Masked memory and vector compaction against independent native execution."""
from contextlib import contextmanager
import ctypes
import itertools
import os
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font
from test_bits_hints import bitcode
from test_vectors import native_vector
from llvmfont import build, compile_ir, LLVMError, Limits
from llvmfont.compiler import parse
from fontcircuit.runtime import NativeFont, WasmTrap

@contextmanager
def native_compress(tmp_path,width):
    # LLVM 20's native ARM code generator cannot lower this experimental
    # intrinsic. Use an independent C lane-copy loop as the native oracle.
    compiler=shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    source=tmp_path/'compact.c'
    source.write_text("""#include <stdint.h>
void compact(const uint64_t *input,uint64_t *output,unsigned parts){
 const uint64_t *mask=input+4*parts,*pass=mask+4;
 unsigned next=0;
 for(unsigned i=0;i<4;i++) if(mask[i]){
  for(unsigned k=0;k<parts;k++)output[next*parts+k]=input[i*parts+k];
  next++;
 }
 for(unsigned i=next;i<4;i++)for(unsigned k=0;k<parts;k++)output[i*parts+k]=pass[i*parts+k];
}
""")
    library_path=tmp_path/'compact.dylib'
    subprocess.run([compiler,'-O2','-shared','-fPIC',str(source),'-o',str(library_path)],check=True,capture_output=True)
    library=ctypes.CDLL(str(library_path)); compact=library.compact
    compact.argtypes=[ctypes.POINTER(ctypes.c_uint64),ctypes.POINTER(ctypes.c_uint64),ctypes.c_uint32]
    compact.restype=None
    parts=(width+63)//64
    def invoke(*args):
        input_=(ctypes.c_uint64*len(args))(*args); output=(ctypes.c_uint64*(4*parts))()
        compact(input_,output,parts)
        return tuple(output)
    yield invoke


OPS=['load','store','expandload','compressstore']


def legacy_masked_bitcode(source, name):
    # Prevent the producing LLVM from upgrading the call before serialization.
    fixture = 'fixture.masked'
    with llvm.parse_assembly(source.replace(name+'(','@'+fixture+'(')) as module:
        module.get_function(fixture).name = name[1:]
        return module.as_bitcode()


def encode(values,width):
    return [part for value in values for part in ([value] if width<=64 else [value&((1<<64)-1),value>>64])]


def masked_source(op,width=32,slots=4,alignment=1):
    typ=f'<4 x i{width}>'; load=op in ('load','expandload'); packed=op in ('expandload','compressstore')
    name=f'llvm.masked.{op}.v4i{width}'+('' if packed else '.p0')
    signature=(f'ptr,<4 x i1>,{typ}' if packed and load else f'{typ},ptr,<4 x i1>' if packed else
               f'ptr,i32,<4 x i1>,{typ}' if load else f'{typ},ptr,i32,<4 x i1>')
    returned=typ if load else f'<{slots} x i{width}>'
    data='['+','.join(f'i{width} {value}' for value in [7,11,13,17][:slots])+']'
    source=f'@g={"constant" if load else "global"} [{slots} x i{width}] {data},align {max(16,alignment)}\n'
    source+=f'declare {typ if load else "void"} @{name}({signature})\n'
    source+=f'define {returned} @compute(<4 x i1> %mask,i8 %offset,{typ} %values){{\n'
    if not load: source+=f'store [{slots} x i{width}] {data},ptr @g,align 1\n'
    source+=f'%p=getelementptr i{width},ptr @g,i8 %offset\n'
    args=(f'ptr %p,<4 x i1> %mask,{typ} %values' if packed and load else
          f'{typ} %values,ptr %p,<4 x i1> %mask' if packed else
          f'ptr %p,i32 {alignment},<4 x i1> %mask,{typ} %values' if load else
          f'{typ} %values,ptr %p,i32 {alignment},<4 x i1> %mask')
    source+=(f'%r=call {typ} @{name}({args})' if load else
             f'call void @{name}({args})\n%r=load {returned},ptr @g,align 1')
    return source+f'\nret {returned} %r}}'


@pytest.mark.parametrize('op',OPS)
@pytest.mark.parametrize('width',[8,16,32,64,128])
@pytest.mark.parametrize('binary',[False,True])
def test_masked_memory_all_masks_and_offsets_native(op,width,binary,tmp_path):
    source=masked_source(op,width)
    values=[(1<<width)-1,1<<(width-1),2,3]
    with native_vector(tmp_path,source) as native, font(tmp_path,bitcode(source) if binary else source,function='compute') as machine:
        for mask in itertools.product(range(2),repeat=4):
            for offset in [-1,0,1,3,4]:
                args=list(mask)+[offset&255]+encode(values,width)
                positions=[]; j=0
                for i,enabled in enumerate(mask):
                    if enabled:
                        positions.append(offset+(j if op in ('expandload','compressstore') else i));j+=1
                if any(p<0 or p>=4 for p in positions):
                    with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(*args)
                    continue
                expected=[7,11,13,17]
                if op in ('load','expandload'):
                    it=iter(positions)
                    expected=[expected[next(it)] if enabled else value for enabled,value in zip(mask,values)]
                else:
                    for p,value in zip(positions,[value for value,on in zip(values,mask) if on]): expected[p]=value
                result=tuple(encode(expected,width))
                assert machine.invoke(*args)==native(*args)==result


@pytest.mark.parametrize('op',OPS)
@pytest.mark.parametrize('optimize',[False,True])
def test_masked_off_lanes_outside_short_allocation_native(op,optimize,tmp_path):
    source=masked_source(op,32,slots=2)
    masks=[(1,1,0,0),(0,0,0,0)] if op in ('load','store') else [(1,0,0,1),(0,0,0,0)]
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute',optimize=optimize) as machine:
        for mask in masks:
            args=list(mask)+[0,100,200,300,400]
            assert machine.invoke(*args)==native(*args)


@pytest.mark.parametrize('op',OPS)
@pytest.mark.parametrize('pointer',['null','poison'])
def test_all_off_masks_do_not_access_invalid_pointer(op,pointer,tmp_path):
    source=masked_source(op,8)
    source=source.replace('ptr %p,',f'ptr {pointer},')
    if op in ('store','compressstore'): source=source.replace('ptr %p)',f'ptr {pointer})')
    with font(tmp_path,source,function='compute') as machine:
        expected=(100,101,102,103) if op in ('load','expandload') else (7,11,13,17)
        assert machine.invoke(0,0,0,0,0,100,101,102,103)==expected
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(1,0,0,0,0,100,101,102,103)


@pytest.mark.parametrize('op',['load','store'])
def test_masked_alignment_applies_to_base_not_each_lane(op,tmp_path):
    source=masked_source(op,32,alignment=16)
    with native_vector(tmp_path,source) as native, font(tmp_path,source,function='compute') as machine:
        args=[0,1,0,0,0,100,200,300,400]
        assert machine.invoke(*args)==native(*args)
        # A misaligned base is invalid even if the selected lane is aligned.
        with pytest.raises(WasmTrap,match='invalid_memory'):
            machine.invoke(0,0,0,1,253,100,200,300,400)
        assert machine.invoke(0,0,0,0,1,100,200,300,400)==((100,200,300,400) if op=='load' else (7,11,13,17))


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('binary',[False,True])
def test_legacy_masked_alignment_only_applies_to_enabled_accesses(op,binary,tmp_path):
    source = masked_source(op,32,alignment=16).replace('ptr %p,i32 16','ptr noundef %p,i32 16')
    original = f'@llvm.masked.{op}.v4i32.p0'
    quoted = r'@"llvm.\6dasked.'+op+'.v4i32.p0"'
    source = 'source_filename = "'+original+'"\n'+source
    source = legacy_masked_bitcode(source,original) if binary else source.replace(original+'(',quoted+'(')
    with parse(source) as module:
        assert module.source_file==original
    values = (100,200,300,400)
    with font(tmp_path,source,optimize=binary) as machine:
        assert machine.invoke(0,0,0,0,1,*values)==(values if op=='load' else (7,11,13,17))
        with pytest.raises(WasmTrap,match='invalid_memory'):
            machine.invoke(1,0,0,0,1,*values)


@pytest.mark.parametrize('encoding',['text','bitcode','mixed bitcode','same overload bitcode'])
def test_current_masked_pointer_alignment_remains_a_call_contract(encoding,tmp_path):
    source = masked_source('load',32,alignment=16)
    source = source.replace('ptr,i32,','ptr,').replace('ptr %p,i32 16,','ptr noundef align 16 %p,')
    if encoding=='bitcode':
        source = bitcode(source)
    elif encoding=='mixed bitcode':
        legacy = '@llvm.masked.load.v2i32.p0'
        source += f'\ndeclare <2 x i32> {legacy}(ptr, i32 immarg, <2 x i1>, <2 x i32>)'
        source = legacy_masked_bitcode(source,legacy)
    elif encoding=='same overload bitcode':
        source += '\ndeclare <4 x i32> @llvm.fontcircuit.masked.load.v4i32.p0(ptr, i32 immarg, <4 x i1>, <4 x i32>)'
        source = bitcode(source)
    if encoding in ('mixed bitcode','same overload bitcode'):
        with parse(source) as module:
            arities = sorted(len(function.global_value_type.get_function_parameters())
                             for function in module.functions if function.is_declaration)
            assert arities==[3,4]
    with font(tmp_path,source,optimize=True) as machine:
        values = (100,200,300,400)
        assert machine.invoke(1,0,0,0,0,*values)==(7,200,300,400)
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(0,0,0,0,1,*values)


@pytest.mark.parametrize('binary',[False,True])
def test_masked_pointer_alignment_requires_matching_mask_width(binary):
    source = masked_source('load',32)
    source = source.replace('ptr,i32,','ptr,').replace('ptr %p,i32 1,','ptr %p,').replace('<4 x i1>','<2 x i1>')
    with pytest.raises(LLVMError,match='signature|argument type'):
        compile_ir(bitcode(source) if binary else source)


@pytest.mark.parametrize('op',OPS)
def test_memory_mask_poison_is_explicitly_rejected_and_guarded(op,tmp_path):
    source=masked_source(op,8).replace('(<4 x i1> %mask,i8 %offset,','(i1 %take,i8 %offset,')
    source=source.replace('ptr %p,<4 x i1> %mask', 'ptr %p,<4 x i1> <i1 poison,i1 false,i1 false,i1 false>')
    source=source.replace('<4 x i1> %mask,','<4 x i1> <i1 poison,i1 false,i1 false,i1 false>,')
    source=source.replace('<4 x i1> %mask)','<4 x i1> <i1 poison,i1 false,i1 false,i1 false>)')
    # Keep initialization in entry and guard the actual intrinsic.
    where=source.index('%r=call' if op in ('load','expandload') else 'call void')
    source=source[:where]+'br i1 %take,label %yes,label %no\nyes:\n'+source[where:]
    source=source[:-1]+'\nno: ret <4 x i8> zeroinitializer}'
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0,0,100,101,102,103)==(0,0,0,0)
        with pytest.raises(WasmTrap,match='unsupported_poison_mask'): machine.invoke(1,0,100,101,102,103)
    literal='<4 x i1> <i1 poison,i1 false,i1 false,i1 false>'
    frozen=source.replace(literal,'<4 x i1> %frozen')
    frozen=frozen.replace('yes:\n','yes:\n%frozen=freeze '+literal+'\n')
    with font(tmp_path,frozen,function='compute') as machine:
        expected=(100,101,102,103) if op in ('load','expandload') else (7,11,13,17)
        assert machine.invoke(1,0,100,101,102,103)==expected



@pytest.mark.parametrize('op',['load','expandload'])
def test_masked_load_ignores_poison_passthrough_in_enabled_lanes(op,tmp_path):
    source='<4 x i8> poison)'.join(masked_source(op,8).rsplit('<4 x i8> %values)',1))
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(1,1,1,1,0,0,0,0,0)==(7,11,13,17)
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(1,0,1,0,0,0,0,0,0)


@pytest.mark.parametrize('op',['store','compressstore'])
def test_masked_store_does_not_copy_poison_from_disabled_lanes(op,tmp_path):
    source=masked_source(op,8).replace('<4 x i8> %values,ptr %p', '<4 x i8> <i8 100,i8 poison,i8 102,i8 poison>,ptr %p')
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(1,0,1,0,0,0,0,0,0)==((100,102,13,17) if op=='compressstore' else (100,11,102,17))
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(1,1,1,1,0,0,0,0,0)


@pytest.mark.parametrize('width',[1,3,8,33,65,128])
@pytest.mark.parametrize('binary',[False,True])
def test_pure_vector_compress_all_masks_native(width,binary,tmp_path):
    typ=f'<4 x i{width}>'
    source=f'''declare {typ} @llvm.experimental.vector.compress.v4i{width}({typ},<4 x i1>,{typ})
define {typ} @compute({typ} %data,<4 x i1> %mask,{typ} %pass){{
 %r=call {typ} @llvm.experimental.vector.compress.v4i{width}({typ} %data,<4 x i1> %mask,{typ} %pass)
 ret {typ} %r}}'''
    mask_=(1<<width)-1; values=[v&mask_ for v in [1,1<<(width-1),mask_,3]]; fallback=[v&mask_ for v in [mask_-1,2,mask_-3,5]]
    with native_compress(tmp_path,width) as native, font(tmp_path,bitcode(source) if binary else source,function='compute') as machine:
        for mask in itertools.product(range(2),repeat=4):
            args=encode(values,width)+list(mask)+encode(fallback,width)
            selected=[v for v,on in zip(values,mask) if on]
            expected=selected+fallback[len(selected):]
            assert machine.invoke(*args)==native(*args)==tuple(encode(expected,width))


def test_vector_compress_mask_poison_and_unselected_data(tmp_path):
    source='''declare <4 x i8> @llvm.experimental.vector.compress.v4i8(<4 x i8>,<4 x i1>,<4 x i8>)
define <4 x i8> @compute(){
 %r=call <4 x i8> @llvm.experimental.vector.compress.v4i8(<4 x i8> <i8 7,i8 poison,i8 9,i8 poison>,<4 x i1> <i1 true,i1 false,i1 true,i1 false>,<4 x i8> zeroinitializer)
 ret <4 x i8> %r}'''
    with font(tmp_path,source,function='compute') as machine: assert machine.invoke()==(7,9,0,0)
    source=source.replace('i1 false,i1 true','i1 poison,i1 true').replace('ret <4 x i8> %r','%f=freeze <4 x i8> %r\nret <4 x i8> %f')
    with font(tmp_path,source,function='compute') as machine: assert machine.invoke()==(0,0,0,0)


@pytest.mark.parametrize('op',OPS)
@pytest.mark.parametrize('width',[1,24,33])
def test_unsupported_masked_lane_widths_are_rejected(op,width):
    with pytest.raises(LLVMError,match='masked memory requires'): compile_ir(masked_source(op,width),function='compute')


@pytest.mark.parametrize('alignment',[0,3,6,None])
@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('binary',[False,True])
def test_invalid_masked_alignment_is_rejected(alignment,op,binary):
    source = masked_source(op,32,alignment=1 if alignment is None else alignment)
    if alignment is None:
        source = source.replace('%values){','%values,i32 %alignment){').replace('ptr %p,i32 1,','ptr %p,i32 %alignment,')
    if binary:
        source = legacy_masked_bitcode(source,f'@llvm.masked.{op}.v4i32.p0')
    with pytest.raises(LLVMError,match='alignment|immarg operand has non-immediate parameter'):
        compile_ir(source,function='compute')


@pytest.mark.parametrize('op',OPS)
def test_padded_scalar_layout_is_rejected_for_masked_memory(op):
    source='target datalayout="e-p:64:64-i32:64"\n'+masked_source(op,32)
    with pytest.raises(LLVMError,match='allocation padding'): compile_ir(source,function='compute')


@pytest.mark.parametrize('site',['argument','return'])
@pytest.mark.parametrize('intrinsic',['llvm.masked.load.v4i8.p0','llvm.ctpop.v4i8'])
def test_intrinsic_callsite_noundef_is_checked_even_if_unused(site,intrinsic,tmp_path):
    returned='noundef ' if site=='return' else ''
    argument='noundef ' if site=='argument' else ''
    if intrinsic.startswith('llvm.masked'):
        source=f'''declare <4 x i8> @{intrinsic}(ptr,i32,<4 x i1>,<4 x i8>)
define i8 @compute(){{%v=call {returned}<4 x i8> @{intrinsic}(ptr {argument}poison,i32 1,<4 x i1> zeroinitializer,<4 x i8> {'poison' if site=='return' else 'zeroinitializer'})
ret i8 7}}'''
    else:
        source=f'''declare <4 x i8> @{intrinsic}(<4 x i8>)
define i8 @compute(){{%v=call {returned}<4 x i8> @{intrinsic}(<4 x i8> {argument}poison)
ret i8 7}}'''
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke()


@pytest.mark.parametrize('op',['load','store','gather','scatter'])
@pytest.mark.parametrize('serialization',['text','compiler bitcode','legacy bitcode'])
@pytest.mark.parametrize('optimize',[False,True])
def test_legacy_masked_calls_keep_guarded_contracts(op,serialization,optimize,tmp_path):
    data,mask = '<2 x i8>','<2 x i1>'
    indexed = op in ('gather','scatter')
    pointers = '<2 x ptr>' if indexed else 'ptr'
    name = f'@llvm.masked.{op}.v2i8.{"v2" if indexed else ""}p0'
    if op in ('load','gather'):
        declaration = f'declare {data} {name}({pointers}, i32 immarg, {mask}, {data})'
        call = f'%value = call noundef {data} {name}({pointers} poison, i32 1, {mask} zeroinitializer, {data} poison)'
    else:
        declaration = f'declare void {name}({data}, {pointers}, i32 immarg, {mask})'
        call = f'call void {name}({data} zeroinitializer, {pointers} noundef poison, i32 1, {mask} zeroinitializer)'
    source = f'''{declaration}
define i8 @compute(i1 %run) {{
  br i1 %run, label %masked, label %done
masked:
  {call}
  br label %done
done:
  ret i8 7
}}'''
    if serialization=='compiler bitcode':
        with parse(source) as module:
            source = module.as_bitcode()
    elif serialization=='legacy bitcode':
        source = legacy_masked_bitcode(source,name)
    with font(tmp_path,source,optimize=optimize) as machine:
        if optimize:
            assert machine.manifest['optimization_skipped']['reason']=='masked-memory-call-contracts'
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke(1)


def test_masked_dereferenceability_survives_optimization(tmp_path):
    name = '@llvm.masked.load.v2i8.p0'
    source = f'''declare <2 x i8> {name}(ptr, i32 immarg, <2 x i1>, <2 x i8>)
define i8 @compute() {{
  %value = call <2 x i8> {name}(ptr dereferenceable(1) null, i32 1,
      <2 x i1> zeroinitializer, <2 x i8> zeroinitializer)
  ret i8 7
}}'''
    with font(tmp_path,legacy_masked_bitcode(source,name),optimize=True) as machine:
        with pytest.raises(WasmTrap,match='undefined_behavior'):
            machine.invoke()


@pytest.mark.parametrize('op',['gather','scatter'])
@pytest.mark.parametrize('serialization',['text','compiler bitcode','legacy bitcode','LLVM bitcode'])
def test_legacy_indexed_zero_alignment_uses_scalar_abi(op,serialization,tmp_path):
    if op=='gather':
        declaration = 'declare <2 x i32> @llvm.masked.gather.v2i32.v2p0(<2 x ptr>, i32 immarg, <2 x i1>, <2 x i32>)'
        body = '''store i32 %value, ptr %address, align 1
  %lanes = call <2 x i32> @llvm.masked.gather.v2i32.v2p0(
      <2 x ptr> %pointers, i32 0, <2 x i1> %mask, <2 x i32> <i32 67, i32 67>)
  %result = extractelement <2 x i32> %lanes, i32 0'''
    else:
        declaration = 'declare void @llvm.masked.scatter.v2i32.v2p0(<2 x i32>, <2 x ptr>, i32 immarg, <2 x i1>)'
        body = '''store i32 67, ptr %address, align 1
  %lanes = insertelement <2 x i32> zeroinitializer, i32 %value, i32 0
  call void @llvm.masked.scatter.v2i32.v2p0(
      <2 x i32> %lanes, <2 x ptr> %pointers, i32 0, <2 x i1> %mask)
  %result = load i32, ptr %address, align 1'''
    source = f'''target datalayout = "e-p:64:64-i32:64"
{declaration}
define i32 @compute(i32 %value, i8 %offset, i1 %enabled) {{
  %storage = alloca [16 x i8], align 8
  %address = getelementptr i8, ptr %storage, i8 %offset
  %pointers = insertelement <2 x ptr> poison, ptr %address, i32 0
  %mask = insertelement <2 x i1> zeroinitializer, i1 %enabled, i32 0
  {body}
  ret i32 %result
}}'''
    if serialization=='compiler bitcode':
        with parse(source) as module:
            source = module.as_bitcode()
    elif serialization=='legacy bitcode':
        source = legacy_masked_bitcode(source,f'@llvm.masked.{op}.v2i32.v2p0')
    elif serialization=='LLVM bitcode':
        source = bitcode(source)
    with font(tmp_path,source) as machine:
        assert machine.invoke(999,8,1)==999
        assert machine.invoke(999,4,0)==67
        with pytest.raises(WasmTrap,match='invalid_memory'):
            machine.invoke(999,4,1)


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_clang_predicated_tail_against_native(binary,optimize,tmp_path):
    compiler=shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    src=HERE/'examples/masked.c'; path=tmp_path/('masked.bc' if binary else 'masked.ll')
    command=[compiler,'-O2','-target','x86_64-unknown-linux-gnu','-mavx2','-emit-llvm','-c' if binary else '-S',str(src),'-o',str(path)]
    subprocess.run(command,check=True,capture_output=True)
    with (llvm.parse_bitcode(path.read_bytes()) if binary else llvm.parse_assembly(path.read_text())) as module:
        assert 'llvm.masked.load.v4i32.p0' in str(module)
    library_path=tmp_path/'masked.dylib'
    subprocess.run([compiler,'-O2','-shared','-fPIC',str(src),'-o',str(library_path)],check=True,capture_output=True)
    library=ctypes.CDLL(str(library_path)); reference=library.masked_sum
    reference.argtypes=[ctypes.c_uint32]*5; reference.restype=ctypes.c_uint32
    rng=random.Random(43)
    with font(tmp_path,path,function='masked_sum',optimize=optimize,limits=Limits(max_steps=32)) as machine:
        for _ in range(20):
            values=[rng.getrandbits(32) for _ in range(5)]
            assert machine.invoke(*values)==reference(*values)


@pytest.mark.parametrize('language',['clang','rust'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_packing_programs_and_intrinsic_fonts_against_native(language,binary,optimize,tmp_path):
    rust=language=='rust'
    compiler=(os.environ.get('RUSTC') or shutil.which('rustc')) if rust else shutil.which('clang')
    if not compiler: pytest.skip(language+' unavailable')
    src=HERE/'examples'/('masked.rs' if rust else 'masked.c')
    base=([compiler,'--edition=2021','-C','opt-level=3','-C','panic=abort',str(src)] if rust else [compiler,'-O2',str(src)])
    library_path=tmp_path/'packed.dylib'
    subprocess.run(base+(['--crate-type=cdylib','--cfg','native_reference'] if rust else ['-shared','-fPIC'])+['-o',str(library_path)],check=True,capture_output=True)
    path=tmp_path/('packed.bc' if binary else 'packed.ll')
    command=base+(['--crate-type=lib','--emit='+('llvm-bc' if binary else 'llvm-ir')] if rust else ['-emit-llvm','-c' if binary else '-S'])
    subprocess.run(command+['-o',str(path)],check=True,capture_output=True)
    library=ctypes.CDLL(str(library_path)); rng=random.Random(55)
    ir=(HERE/'examples/masked.ll').read_text()
    for name,arity in [('packed_word',2),('expanded_word',3)]:
        symbol=('rust_' if rust else '')+name
        reference=getattr(library,symbol); reference.restype=ctypes.c_uint32; reference.argtypes=[ctypes.c_uint32]*arity
        with font(tmp_path,path,function=symbol,optimize=optimize,limits=Limits(max_steps=32)) as frontend:
            # The intrinsic font uses predicated byte memory, while the native
            # C/Rust reference is ordinary source with a scalar packing loop.
            intrinsic_path=tmp_path/'intrinsic.ttf'
            build(bitcode(ir) if binary else ir,intrinsic_path,function=name,optimize=optimize,limits=Limits(max_steps=32))
            with NativeFont(intrinsic_path) as intrinsic:
                for mask in range(32):
                    values=[rng.getrandbits(32),mask]+([rng.getrandbits(32)] if arity==3 else [])
                    assert frontend.invoke(*values)==intrinsic.invoke(*values)==reference(*values)


@pytest.mark.parametrize('op',['store','compressstore'])
def test_masked_off_stores_do_not_write_readonly_memory(op,tmp_path):
    source=masked_source(op,8).replace('@g=global','@g=constant')
    source='\n'.join(line for line in source.splitlines() if not line.startswith('store ['))
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0,0,0,0,0,100,101,102,103)==(7,11,13,17)
        with pytest.raises(WasmTrap,match='readonly_memory'): machine.invoke(1,0,0,0,0,100,101,102,103)
