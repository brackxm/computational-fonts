# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Column-major matrix memory against actual LLVM and Clang builtin lowering."""
import ctypes
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_matrices import native_matrix
from test_masked_memory import encode
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit
from build_examples import DEMOS, demo_options


def memory_source(op='load',width=8,rows=2,columns=2,*,stride_width=64,
                  constant=None,alignment='align 1',size=64,bounded=False):
    count=rows*columns;typ=f'<{count} x i{width}>';array=f'[{size} x i8]'
    name=f'llvm.matrix.column.major.{op}.v{count}i{width}.i{stride_width}'
    signature=f'ptr,i{stride_width},i1 immarg,i32 immarg,i32 immarg'
    arguments=f'ptr {alignment} %p,i{stride_width} '+('%stride' if constant is None else str(constant))+f',i1 false,i32 {rows},i32 {columns}'
    initial='['+','.join(f'i8 {i%256}' for i in range(size))+']'
    if op=='store':signature=typ+','+signature;arguments=typ+' %values,'+arguments
    result=typ if op=='load' else array
    restrict=(f'%low=and i{stride_width} %raw_stride,1\n%stride=or i{stride_width} %low,{rows}\n'
              '%offset=and i32 %raw_offset,1\n') if bounded else ''
    return f'''@data=global {array} {initial},align 16
declare {typ if op=='load' else 'void'} @{name}({signature})
define {result} @compute({typ} %values,i{stride_width} %{'raw_stride' if bounded else 'stride'},i32 %{'raw_offset' if bounded else 'offset'}){{
{restrict}
store {array} {initial},ptr @data,align 16
%p=getelementptr i8,ptr @data,i32 %offset
'''+(f'%r=call {typ} @{name}({arguments})' if op=='load' else
       f'call void @{name}({arguments})\n%r=load {array},ptr @data,align 1')+f'\nret {result} %r}}'


def expected_memory(op,width,rows,columns,stride,offset,size,values,stride_width=64):
    # Scalar GEP allocation stride separates columns; vector rows are packed.
    element_bytes=(width+7)//8
    allocation_bytes=1<<(element_bytes-1).bit_length()
    column_bytes=(rows*width+7)//8
    mask=(1<<width)-1
    memory=list(range(size));loaded=[]
    for column in range(columns):
        index=(column*stride)&((1<<stride_width)-1)
        if index>>(stride_width-1):index-=1<<stride_width
        index&=(1<<64)-1
        if index>>63:index-=1<<64
        start=offset+index*allocation_bytes
        if op=='load':
            packed=int.from_bytes(bytes(memory[start:start+column_bytes]),'little')
            loaded.extend((packed>>(row*width))&mask for row in range(rows))
        else:
            packed=sum(values[column*rows+row]<<(row*width) for row in range(rows))
            memory[start:start+column_bytes]=packed.to_bytes(column_bytes,'little')
    return tuple(encode(loaded,width)) if op=='load' else tuple(memory)


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('width,rows',[(3,8),(9,8),(8,2),(16,2),(24,2),(40,2),(64,2),(128,2)])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_matrix_memory_native_padded_columns(op,width,rows,binary,optimize,tmp_path):
    allocation=1<<(((width+7)//8)-1).bit_length()
    size=(rows+1)*allocation+(rows*width+7)//8+1;columns=2
    source=memory_source(op,width,rows,columns,size=size,bounded=True)
    mask=(1<<width)-1
    values=[mask^(i&mask) for i in range(rows*columns)]
    with native_matrix(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize,limits=Limits(max_memory_bytes=128)) as machine:
        for stride,offset in [(rows,0),(rows+1,0),(rows+1,1)]:
            args=encode(values,width)+[stride,offset]
            assert machine.invoke(*args)==native(*args)==expected_memory(op,width,rows,columns,stride,offset,size,values)


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('optimize',[False,True])
def test_volatile_matrix_memory_matches_native(op,optimize,tmp_path):
    source = memory_source(op,16,size=16,bounded=True).replace('i1 false,','i1 true,')
    values = [0x8811,0x3172,0x5521,0xfeaa]
    data = bitcode(source) if optimize else source
    with native_matrix(tmp_path,source) as native,font(tmp_path,data,optimize=optimize) as machine:
        for stride,offset in [(2,0),(3,1)]:
            args = values+[stride,offset]
            assert machine.invoke(*args)==native(*args)==expected_memory(op,16,2,2,stride,offset,16,values)


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('width',[8,24,40,128])
def test_constant_stride_alignment_and_scalar_gep_layout(op,width,tmp_path):
    source=memory_source(op,width,constant=3,alignment='align 16',size=96,bounded=True)
    values=[1,2,3,4]
    with native_matrix(tmp_path,source) as native,font(tmp_path,source,function='compute',limits=Limits(max_memory_bytes=128)) as machine:
        args=encode(values,width)+[0,0]
        assert machine.invoke(*args)==native(*args)==expected_memory(op,width,2,2,3,0,96,values)
        with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(*(encode(values,width)+[0,1]))
        assert machine.invoke(*args)==native(*args)


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('stride_width,stride,offset,columns',[(1,1,1,2),(3,4,4,3),(32,2,1,3),(64,2,1,3),(128,(1<<127)+1,0,2)])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_stride_multiplies_then_sign_extends_or_truncates(op,stride_width,stride,offset,columns,binary,optimize,tmp_path):
    source=memory_source(op,8,1,columns,stride_width=stride_width,size=8)
    values=list(range(91,91+columns))
    with native_matrix(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        args=values+encode([stride],stride_width)+[offset]
        assert machine.invoke(*args)==native(*args)==expected_memory(op,8,1,columns,stride,offset,8,values,stride_width)


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('optimize',[False,True])
def test_stride_bounds_and_fresh_invocation(op,optimize,tmp_path):
    source=(HERE/'examples/matrix-memory.ll').read_text()
    name='matrix_column_'+op
    values=list(range(1,13)) if op=='load' else list(range(1,7))
    with font(tmp_path,source,function=name,optimize=optimize) as machine:
        for stride in [0,1]:
            with pytest.raises(WasmTrap,match='^undefined_behavior$'):machine.invoke(*(values+[stride]))
        for stride in [6,(1<<64)-1,1<<63]:
            with pytest.raises(WasmTrap,match='^invalid_memory$'):machine.invoke(*(values+[stride]))
        for stride in [2,3,5]:
            if op=='load':expected=tuple(values[c*stride+r] for c in range(3) for r in range(2))
            else:
                expected=[99]*12
                for c in range(3):expected[c*stride:c*stride+2]=values[c*2:c*2+2]
                expected=tuple(expected)
            assert machine.invoke(*(values+[stride]))==expected


@pytest.mark.parametrize('op',['load','store'])
def test_default_alignment_is_scalar_abi_not_vector_abi(op,tmp_path):
    source=memory_source(op,16,alignment='',size=16)
    with native_matrix(tmp_path,source) as native,font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(1,2,3,4,2,2)==native(1,2,3,4,2,2)
        with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(1,2,3,4,2,1)


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_matrix_memory_pointer_bytes_and_opaque_views(binary,optimize,tmp_path):
    source=(HERE/'examples/matrix-memory-addresses.ll').read_text()
    data=bitcode(source) if binary else source
    with native_matrix(tmp_path,source,function='matrix_memory_pointer_bytes') as native,font(tmp_path,data,function='matrix_memory_pointer_bytes',pointer_model='virtual',optimize=optimize) as machine:
        for value in [0,42,0xffffffff]:assert machine.invoke(value)==native(value)==value
    _,flags=evaluate(compile_ir(data,function='matrix_memory_pointer_bytes',optimize=optimize),[42])
    assert 'trap.pointer_as_integer' in flags


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('optimize',[False,True])
@pytest.mark.parametrize('invalid',['stride','dynamic_volatile','zero','shape','dynamic','abi'])
def test_malformed_matrix_memory_rejected_before_optimization(op,optimize,invalid):
    source=memory_source(op,constant=1 if invalid=='stride' else 2,size=16)
    if invalid=='dynamic_volatile':source=source.replace('i1 false','i1 %flag').replace('i32 %offset){','i32 %offset,i1 %flag){')
    if invalid=='zero':source=source.replace('i32 2,i32 2','i32 0,i32 2')
    if invalid=='shape':source=source.replace('i32 2,i32 2','i32 1,i32 2')
    if invalid=='dynamic':source=source.replace('i32 2,i32 2','i32 %offset,i32 2')
    if invalid=='abi':source=source.replace('ptr align 1 %p','ptr byval(i8) align 1 %p')
    with pytest.raises(LLVMError):compile_ir(source,function='compute',optimize=optimize)


@pytest.mark.parametrize('op',['load','store'])
def test_matrix_memory_expansion_budget(op):
    with pytest.raises(ResourceLimit,match='max_lowered_instructions'):
        compile_ir(memory_source(op,rows=4,columns=4,size=32),function='compute',limits=Limits(max_lowered_instructions=12))


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('optimize',[False,True])
def test_matrix_memory_lane_cap_before_optimization(op,optimize):
    with pytest.raises(ResourceLimit,match='16 lanes'):
        compile_ir(memory_source(op,rows=2,columns=9),function='compute',optimize=optimize)


@pytest.mark.parametrize('op',['load','store'])
def test_runtime_invalid_stride_suppresses_poison_pointer_and_writes(op,tmp_path):
    name=f'llvm.matrix.column.major.{op}.v4i8.i64'
    signature='ptr,i64,i1 immarg,i32 immarg,i32 immarg'
    arguments='ptr poison,i64 %stride,i1 false,i32 2,i32 2'
    if op=='store':
        signature='<4 x i8>,'+signature
        arguments='<4 x i8> <i8 91,i8 92,i8 93,i8 94>,'+arguments
    source=f'''@data=global i8 11
declare {'<4 x i8>' if op=='load' else 'void'} @{name}({signature})
define i8 @compute(i1 %run,i64 %stride){{
entry:br i1 %run,label %access,label %done
access:
{'%discard=call <4 x i8>' if op=='load' else 'call void'} @{name}({arguments})
br label %done
done:
%r=load i8,ptr @data
ret i8 %r}}'''
    program=compile_ir(source,function='compute')
    for stride in [0,1,2]:assert evaluate(program,[0,stride])==((11,),set())
    for stride in [0,1]:assert evaluate(program,[1,stride])==((11,),{'trap.undefined_behavior'})
    assert evaluate(program,[1,2])==((11,),{'trap.invalid_memory'})
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0,0)==11
        with pytest.raises(WasmTrap,match='^undefined_behavior$'):machine.invoke(1,1)
        with pytest.raises(WasmTrap,match='^invalid_memory$'):machine.invoke(1,2)
        assert machine.invoke(0,1)==11


@pytest.mark.parametrize('binary',[False,True])
def test_matrix_load_noundef_contract_checks_discarded_payload(binary,tmp_path):
    source='''@data=global [2 x i8] [i8 11,i8 poison]
declare <2 x i8> @llvm.matrix.column.major.load.v2i8.i64(ptr,i64,i1 immarg,i32 immarg,i32 immarg)
define i8 @compute(i1 %run){
entry:br i1 %run,label %access,label %done
access:
%discard=call noundef <2 x i8> @llvm.matrix.column.major.load.v2i8.i64(ptr @data,i64 1,i1 false,i32 1,i32 2)
br label %done
done:ret i8 7}'''
    # Optional LLVM optimization may refine UB by deleting this unused load.
    with font(tmp_path,bitcode(source) if binary else source,function='compute') as machine:
        assert machine.invoke(0)==7
        with pytest.raises(WasmTrap,match='^undefined_behavior$'):machine.invoke(1)
        assert machine.invoke(0)==7


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('control',['stride','volatile','rows','columns','pointer'])
@pytest.mark.parametrize('binary',[False,True])
def test_poison_controls_are_predicated_and_suppress_memory_effects(op,control,binary,tmp_path):
    name=f'llvm.matrix.column.major.{op}.v4i8.i64'
    signature='ptr,i64,i1 immarg,i32 immarg,i32 immarg'
    controls=['ptr @data','i64 2','i1 false','i32 2','i32 2']
    index={'pointer':0,'stride':1,'volatile':2,'rows':3,'columns':4}[control]
    if control=='pointer':controls[0]='ptr poison'
    else:
        typ,value=controls[index].split()
        bounds='1, 0' if control=='volatile' else '0, 2'
        controls[index]=f'{typ} range({typ} {bounds}) {value}'
    arguments=','.join(controls)
    if op=='store':
        signature='<4 x i8>,'+signature
        arguments='<4 x i8> <i8 91,i8 92,i8 93,i8 94>,'+arguments
    source=f'''@data=global [4 x i8] [i8 11,i8 22,i8 33,i8 44],align 4
declare {'<4 x i8>' if op=='load' else 'void'} @{name}({signature})
define i8 @compute(i1 %run){{
entry:br i1 %run,label %access,label %done
access:
{'%discard=call <4 x i8>' if op=='load' else 'call void'} @{name}({arguments})
br label %done
done:
%r=load i8,ptr @data,align 1
ret i8 %r}}'''
    data=bitcode(source) if binary else source
    if llvm.llvm_version_info >= (21,) and control in ('volatile','rows','columns'):
        with pytest.raises(LLVMError,match=r'immarg value .* out of range'):
            compile_ir(data,function='compute')
        return
    program=compile_ir(data,function='compute')
    flag='trap.invalid_memory' if control=='pointer' else 'trap.undefined_behavior'
    assert evaluate(program,[0])==((11,),set())
    assert evaluate(program,[1])==((11,),{flag})
    with font(tmp_path,data,function='compute') as machine:
        assert machine.invoke(0)==11
        with pytest.raises(WasmTrap,match='^'+flag[5:]+'$'):machine.invoke(1)
        assert machine.invoke(0)==11


@pytest.mark.parametrize('op',['load','store'])
def test_narrow_runtime_stride_cannot_satisfy_larger_row_count(op):
    source=memory_source(op,stride_width=1,size=4)
    program=compile_ir(source,function='compute')
    for stride in [0,1]:assert evaluate(program,[1,2,3,4,stride,0])[1]=={'trap.undefined_behavior'}


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_matrix_memory_payload_poison_is_lane_local(op,binary,optimize,tmp_path):
    source=memory_source(op,size=4,constant=2)
    if op=='load':source=source.replace('i8 1,','i8 poison,')
    else:source=source.replace('<4 x i8> %values,ptr','<4 x i8> <i8 0,i8 poison,i8 2,i8 3>,ptr')
    if op=='store':source=source.replace('%r=load [4 x i8]','%r=load <4 x i8>')
    source=source.replace('define [4 x i8]','define <4 x i8>')
    source=source.replace('i32 %offset){','i32 %offset,i32 %lane){')
    source=source.replace('ret <4 x i8> %r','%lane_value=extractelement <4 x i8> %r,i32 %lane\nret i8 %lane_value').replace('ret [4 x i8] %r','%lane_value=extractelement <4 x i8> %r,i32 %lane\nret i8 %lane_value')
    source=source.replace('define <4 x i8> @compute','define i8 @compute')
    with native_matrix(tmp_path,source) as native,font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for lane in [0,2,3]:assert machine.invoke(7,8,9,10,2,0,lane)==native(7,8,9,10,2,0,lane)==lane
        with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(7,8,9,10,2,0,1)
        assert machine.invoke(7,8,9,10,2,0,0)==0


@pytest.mark.parametrize('op',['load','store'])
@pytest.mark.parametrize('optimize',[False,True])
def test_matrix_storage_address_and_other_lanes_do_not_grant_pointer_authority(op,optimize,tmp_path):
    name=f'llvm.matrix.column.major.{op}.v2i64.i64'
    signature='ptr,i64,i1 immarg,i32 immarg,i32 immarg'
    if op=='load':
        transfer=f'store <2 x i64> %v,ptr %slots,align 8\n%m=call <2 x i64> @{name}(ptr %slots,i64 1,i1 false,i32 1,i32 2)'
    else:
        signature='<2 x i64>,'+signature
        transfer=f'call void @{name}(<2 x i64> %v,ptr %slots,i64 1,i1 false,i32 1,i32 2)\n%m=load <2 x i64>,ptr %slots,align 8'
    source=f'''declare {'<2 x i64>' if op=='load' else 'void'} @{name}({signature})
define i32 @compute(i32 %x,i64 %raw,i1 %use_raw){{
%a=alloca i32,align 4
%slots=alloca [2 x i64],align 8
store i32 %x,ptr %a,align 4
%address=ptrtoint ptr %a to i64
%v0=insertelement <2 x i64> poison,i64 %address,i32 0
%v=insertelement <2 x i64> %v0,i64 %raw,i32 1
{transfer}
%good=extractelement <2 x i64> %m,i32 0
%bad=extractelement <2 x i64> %m,i32 1
%bits=select i1 %use_raw,i64 %bad,i64 %good
%p=inttoptr i64 %bits to ptr
%r=load i32,ptr %p,align 4
ret i32 %r}}'''
    with font(tmp_path,source,function='compute',pointer_model='virtual',optimize=optimize) as machine:
        for raw in [0,1<<32,2<<32]:
            assert machine.invoke(42,raw,0)==42
            with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(42,raw,1)
            assert machine.invoke(42,raw,0)==42


@pytest.mark.parametrize('width,alignment,size,stride,offset',[(8,'align 1',8,4,4),(24,'',24,2,1)])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_invalid_matrix_store_preserves_all_columns(width,alignment,size,stride,offset,binary,optimize,tmp_path):
    source = memory_source('store',width,alignment=alignment,size=size)
    data = bitcode(source) if binary else source
    program = compile_ir(data,optimize=optimize)
    values = [90,91,92,93]
    assert evaluate(program,(*values,stride,offset))==(tuple(range(size)),{'trap.invalid_memory'})
    expected = expected_memory('store',width,2,2,stride,0,size,values)
    with font(tmp_path,data,optimize=optimize) as machine:
        with pytest.raises(WasmTrap,match='^invalid_memory$'):
            machine.invoke(*values,stride,offset)
        assert machine.invoke(*values,stride,0)==expected


def test_matrix_stores_preserve_readonly_memory(tmp_path):
    source=memory_source('store',size=8,constant=2).replace('@data=global','@data=constant')
    source='\n'.join(line for line in source.splitlines() if not line.startswith('store [8 x i8]'))
    program=compile_ir(source,function='compute')
    assert evaluate(program,[91,92,93,94,2,0])==(tuple(range(8)),{'trap.readonly_memory'})
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='readonly_memory'):machine.invoke(91,92,93,94,2,0)


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_clang_matrix_memory_builtins(level,binary,optimize,tmp_path):
    clang=shutil.which('clang')
    if not clang:pytest.skip('Clang unavailable')
    base=[clang,'-std=gnu11','-fenable-matrix',f'-O{level}','-Xclang','-disable-lifetime-markers',str(HERE/'examples/matrix-memory.c')]
    path=tmp_path/('matrix.bc' if binary else 'matrix.ll')
    subprocess.run(base+['-Xclang','-disable-llvm-passes','-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library=tmp_path/'matrix.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library));rng=random.Random(841)
    for entry,arity in [('matrix_padded_load',7),('matrix_padded_store',6),('matrix_memory_pipeline',6)]:
        reference=getattr(native,entry);reference.argtypes=[ctypes.c_uint32]*arity;reference.restype=ctypes.c_uint32
        with font(tmp_path,path,function=entry,optimize=optimize,limits=Limits(max_memory_bytes=128)) as machine:
            assert machine.manifest.get('matrix_intrinsics') or optimize
            for values in [[0]*arity,[255]*arity,[0xffffffff]*arity,list(range(1,arity+1))]+[[rng.getrandbits(32) for _ in range(arity)] for _ in range(3)]:
                assert machine.invoke(*values)==reference(*values),(entry,values)


MEMORY_DEMOS=[d for d in DEMOS if d[1] in ('matrix-memory.ll','matrix-memory-addresses.ll','clang-matrix-memory.ll')]
@pytest.mark.parametrize('name,source,function,args,expected',MEMORY_DEMOS)
def test_matrix_memory_bitcode_reproduces_bundled_fonts(name,source,function,args,expected,tmp_path):
    with font(tmp_path,HERE/'examples'/source.replace('.ll','.bc'),function=function,**demo_options(source)) as machine:
        assert machine.invoke(*args)==expected
        bundled=HERE/'fonts'/(name+'.ttf')
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
        assert (tmp_path/'test.json').read_bytes()==bundled.with_suffix('.json').read_bytes()
