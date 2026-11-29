# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Fixed-vector structure and tail masks against native LLVM execution."""
import ctypes
import itertools
import json
import os
import random
import shutil
import struct
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_masked_memory import encode
from test_vectors import native_vector
from llvmfont import compile_ir, LLVMError, Limits
from llvmfont.compiler import parse
from fontcircuit.gsub.circuit import ResourceLimit
from fontcircuit.runtime import WasmTrap


def result(values):
    values = tuple(values)
    return values[0] if len(values)==1 else values


def directional_bitcode(source):
    with parse(source) as module:
        return module.as_bitcode()


def structure_ir(op, element, count=3, index=1):
    """Return an entry and its input/output lane shapes, without vector ABI assumptions."""
    typ = f'<{count} x {element}>'
    suffix = 'p0' if element=='ptr' else element
    shape = f'v{count}{suffix}'
    params = [typ]
    inputs = [count]
    result = typ
    name = f'llvm.vector.{op}.{shape}'
    arguments = [f'{typ} %a']
    signature = [typ]
    if op in ('splice','splice.left','splice.right'):
        params += [typ]; inputs += [count]
        signature += [typ,'i32']; arguments += [f'{typ} %b',f'i32 {index}']
    elif op.startswith('interleave'):
        factor = int(op[-1])
        params = signature = [typ]*factor
        inputs = [count]*factor
        result = f'<{factor*count} x {element}>'
        name = f'llvm.vector.{op}.v{factor*count}{suffix}'
        arguments = [f'{typ} %{arg}' for arg in 'abcdefgh'[:factor]]
    elif op.startswith('deinterleave'):
        factor = int(op[-1])
        wide = f'<{factor*count} x {element}>'
        params = signature = [wide]; inputs = [factor*count]
        arguments = [f'{wide} %a']; result = '{'+','.join([typ]*factor)+'}'
        name = f'llvm.vector.{op}.v{factor*count}{suffix}'
    elif op=='insert':
        wide = f'<{2*count} x {element}>'
        params = [wide,typ]; inputs = [2*count,count]; result = wide
        signature = [wide,typ,'i64']; arguments = [f'{wide} %a',f'{typ} %b',f'i64 {index}']
        name = f'llvm.vector.{op}.v{2*count}{suffix}.{shape}'
    elif op=='extract':
        wide = f'<{2*count} x {element}>'
        params = [wide]; inputs = [2*count]
        signature = [wide,'i64']; arguments = [f'{wide} %a',f'i64 {index}']
        name = f'llvm.vector.{op}.{shape}.v{2*count}{suffix}'
    source = (f'declare {result} @{name}('+','.join(signature)+')\n'
              f'define {result} @compute('+','.join(f'{p} %{arg}' for p,arg in zip(params,'abcdefgh'))+') {\n'
              f'%r=call {result} @{name}('+','.join(arguments)+f')\nret {result} %r\n}}')
    return source, inputs, result


@pytest.mark.parametrize('op',['reverse','splice','interleave2','deinterleave2','insert','extract'])
@pytest.mark.parametrize('width',[1,3,8,33,65,128])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_structure_native(op,width,binary,optimize,tmp_path):
    source,inputs,_ = structure_ir(op,f'i{width}',index=3 if op in ('insert','extract') else -1)
    rng = random.Random(817);mask = (1<<width)-1
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        cases = [[i&mask for i in range(sum(inputs))]]
        cases += [[rng.getrandbits(width) for _ in range(sum(inputs))] for _ in range(8)]
        for values in cases:
            a = values[:inputs[0]];b = values[inputs[0]:]
            expected = (a[::-1] if op=='reverse' else (a+b)[2:5] if op=='splice' else
                        [x for pair in zip(a,b) for x in pair] if op=='interleave2' else
                        a[::2]+a[1::2] if op=='deinterleave2' else a[:3]+b if op=='insert' else a[3:6])
            assert machine.invoke(*encode(values,width))==native(*encode(values,width))==result(encode(expected,width))


@pytest.mark.parametrize('factor', range(3,9))
@pytest.mark.parametrize('op', ['interleave','deinterleave'])
@pytest.mark.parametrize('binary', [False,True])
def test_wider_interleave_lane_order(factor,op,binary,tmp_path):
    name = f'{op}{factor}'
    source,_,_ = structure_ir(name,'i17',count=2)
    values = tuple(0x1ffff-i*0x103 for i in range(2*factor))
    if op=='interleave':
        order = [group*2+lane for lane in range(2) for group in range(factor)]
    else:
        order = [lane*factor+group for group in range(factor) for lane in range(2)]
    with font(tmp_path,bitcode(source) if binary else source,optimize=binary) as machine:
        assert machine.invoke(*values)==tuple(values[i] for i in order)
        if not binary:
            assert machine.manifest['vector_structure_intrinsics']==[f'llvm.vector.{name}.v{2*factor}i17']


@pytest.mark.parametrize('declaration', [
    'declare <7 x i8> @llvm.vector.interleave3.v7i8(<2 x i8>, <2 x i8>, <2 x i8>)',
    'declare <6 x i8> @llvm.vector.interleave3.v6i8(<2 x i8>, <2 x i8>, <2 x i16>)',
    'declare {<2 x i8>, <2 x i8>} @llvm.vector.deinterleave3.v6i8(<6 x i8>)',
])
def test_interleave_rejects_mismatched_vector_shapes(declaration):
    with pytest.raises(LLVMError, match='requires matching vectors with the specified lane ratio'):
        compile_ir(declaration+'\ndefine i8 @compute() { ret i8 0 }')


def test_interleave3_against_native_shuffles(tmp_path):
    source,_,_ = structure_ir('interleave3','i8',count=2)
    reference = '''define <6 x i8> @compute(<2 x i8> %a, <2 x i8> %b, <2 x i8> %c) {
  %ab = shufflevector <2 x i8> %a, <2 x i8> %b, <6 x i32> <i32 0, i32 2, i32 poison, i32 1, i32 3, i32 poison>
  %cc = shufflevector <2 x i8> %c, <2 x i8> poison, <6 x i32> <i32 0, i32 1, i32 poison, i32 poison, i32 poison, i32 poison>
  %out = shufflevector <6 x i8> %ab, <6 x i8> %cc, <6 x i32> <i32 0, i32 1, i32 6, i32 3, i32 4, i32 7>
  ret <6 x i8> %out
}'''
    args = (10,11,20,21,30,31)
    # The native target cannot lower the wider intrinsic directly.
    with native_vector(tmp_path,reference,optimize=True) as native, font(tmp_path,source) as machine:
        assert machine.invoke(*args)==native(*args)


@pytest.mark.parametrize('count',[1,3,4,7,16])
def test_splice_every_positive_and_negative_index(count,tmp_path):
    for index in range(-count,count):
        source,_,_ = structure_ir('splice','i8',count,index)
        # Distinct paths avoid the native loader caching a prior shared library.
        path = tmp_path/str(index);path.mkdir()
        values = list(range(2*count))
        with native_vector(path,source,optimize=True) as native, font(path,source,function='compute') as machine:
            start = index%count
            assert machine.invoke(*values)==native(*values)==result(values[start:start+count])


@pytest.mark.parametrize('op,index,start',[
    ('splice.left',0,0),('splice.left',3,3),
    ('splice.right',0,4),('splice.right',1,3),('splice.right',4,0),
])
@pytest.mark.parametrize('binary',[False,True])
def test_directional_splice_fixed_boundaries(tmp_path,op,index,start,binary):
    source,_,_ = structure_ir(op,'i8',count=4,index=index)
    values = (10,11,12,13,20,21,22,23)
    with font(tmp_path,directional_bitcode(source) if binary else source,function='compute',
              optimize=binary) as machine:
        assert machine.invoke(*values)==values[start:start+4]
        assert machine.manifest['vector_structure_intrinsics']==[f'llvm.vector.{op}.v4i8']


@pytest.mark.parametrize('spelling', ['llvm.vector.splice.right', 'llvm.vector.splice.right.v2i8',
                                     r'"llvm.vector.\73plice.right.v4i8"'])
def test_directional_splice_canonicalizes_its_overload(spelling,tmp_path):
    source,_,_ = structure_ir('splice.right','i8',count=4,index=0)
    source = source.replace('llvm.vector.splice.right.v4i8',spelling)
    with font(tmp_path,source) as machine:
        assert machine.invoke(10,11,12,13,20,21,22,23)==(20,21,22,23)
        assert machine.manifest['vector_structure_intrinsics']==['llvm.vector.splice.right.v4i8']


def test_directional_splice_declarations_can_share_an_overload(tmp_path):
    source = '''
    declare <4 x i8> @llvm.vector.splice.right(<4 x i8>, <4 x i8>, i32)
    declare <4 x i8> @llvm.vector.splice.right.v4i8(<4 x i8>, <4 x i8>, i32)
    define <4 x i8> @compute(<4 x i8> %a, <4 x i8> %b) {
      %x = call <4 x i8> @llvm.vector.splice.right(<4 x i8> %a, <4 x i8> %b, i32 1)
      %y = call <4 x i8> @llvm.vector.splice.right.v4i8(<4 x i8> %a, <4 x i8> %x, i32 0)
      ret <4 x i8> %y
    }'''
    with font(tmp_path,directional_bitcode(source),optimize=True) as machine:
        assert machine.invoke(10,11,12,13,20,21,22,23)==(13,20,21,22)
        assert machine.manifest['vector_structure_intrinsics']==['llvm.vector.splice.right.v4i8']


@pytest.mark.parametrize('operation,index', [('splice.left','4'), ('splice.right','5'),
                                             ('splice.left','-1'), ('splice.right','-1')])
def test_directional_splice_checks_its_unsigned_index(operation,index):
    source,_,_ = structure_ir(operation,'i8',count=4,index=index)
    with pytest.raises(LLVMError,match=r'vector splice\.(?:left|right) index must be in|splice index exceeds the range'):
        compile_ir(source)


def test_directional_splice_requires_an_immediate():
    source,_,_ = structure_ir('splice.right','i8',count=4,index='%index')
    source = source.replace('%b) {','%b, i32 %index) {')
    with pytest.raises(LLVMError,match='constant i32 index|immarg'):
        compile_ir(source)


def test_directional_splice_cannot_be_used_as_a_callback():
    source,_,_ = structure_ir('splice.right','i8',count=4,index=0)
    source += '\n@callback = global ptr @llvm.vector.splice.right.v4i8'
    with pytest.raises(LLVMError,match='direct intrinsic calls|Invalid user of intrinsic'):
        compile_ir(source)


@pytest.mark.parametrize('wrapped',[False,True])
def test_directional_splices_from_bitcode_keep_both_directions(wrapped,tmp_path):
    source = '''
    $llvm.vector.splice.right.v4f16 = comdat any
    @shared = linkonce_odr global i8 42, comdat($llvm.vector.splice.right.v4f16),
        partition "llvm.vector.splice.right.v4f16"
    declare <4 x half> @fixture.splice.left.v4f16(<4 x half>, <4 x half>, i32 immarg)
    declare <4 x half> @fixture.splice.right.v4f16(<4 x half>, <4 x half>, i32 immarg)
    define <4 x i16> @compute(<4 x i16> %a, <4 x i16> %b) {
      %left = bitcast <4 x i16> %a to <4 x half>
      %right = bitcast <4 x i16> %b to <4 x half>
      %first = call <4 x half> @fixture.splice.right.v4f16(<4 x half> %left, <4 x half> %right, i32 0)
      %window = call <4 x half> @fixture.splice.left.v4f16(<4 x half> %first, <4 x half> %left, i32 1)
      %out = bitcast <4 x half> %window to <4 x i16>
      ret <4 x i16> %out
    }'''
    # Write the intrinsic names into bitcode without invoking the reader's auto-upgrade.
    with llvm.parse_assembly(source) as module:
        for direction in ('left','right'):
            module.get_function(f'fixture.splice.{direction}.v4f16').name = f'llvm.vector.splice.{direction}.v4f16'
        data = module.as_bitcode()
    if wrapped:
        data = struct.pack('<IIIII',0x0B17C0DE,0,20,len(data),0)+data
    with parse(data) as module:
        assert '$llvm.vector.splice.right.v4f16 = comdat any' in str(module)
        assert 'partition "llvm.vector.splice.right.v4f16"' in str(module.get_global_variable('shared'))
    with font(tmp_path,data,optimize=True) as machine:
        assert machine.invoke(0x8000,1,0x7e01,0x3c00,0x7c00,0xfc00,0x7c01,0x7e02)==(
            0xfc00,0x7c01,0x7e02,0x8000)
        assert machine.manifest['vector_structure_intrinsics']==[
            'llvm.vector.splice.left.v4f16','llvm.vector.splice.right.v4f16']


def test_legacy_splice_quoted_symbol_and_unrelated_text(tmp_path):
    source,_,_ = structure_ir('splice','i8',count=4,index=-1)
    source = source.replace('@llvm.vector.splice.v4i8',r'@"llvm.vector.\73plice.v4i8"')
    message = '@llvm.vector.splice.right.v4i8'
    source = f'; {message}\n@message = private constant [{len(message)} x i8] c"{message}"\n'+source
    with font(tmp_path,source.encode('utf-8'),function='compute') as machine:
        assert machine.invoke(10,11,12,13,20,21,22,23)==(13,20,21,22)


@pytest.mark.parametrize('width,count',[(w,n) for w in (8,17,64,128) for n in (1,3,16) if (w,n)!=(128,1)]+[(128,2)])
def test_stepvector_native(width,count,tmp_path):
    typ = f'<{count} x i{width}>'
    source = f'''declare {typ} @llvm.stepvector.v{count}i{width}()
define {typ} @compute({typ} %input) {{
 %s=call {typ} @llvm.stepvector.v{count}i{width}()
 %r=add {typ} %s,%input
 ret {typ} %r}}'''
    values = [(1<<width)-1]*count
    # Use the documented constant sequence as an independent native oracle,
    # avoiding host fixed-stepvector and optimized wide-vector selector limits.
    constant = '<'+','.join(f'i{width} {i}' for i in range(count))+'>'
    reference = source.replace(f'call {typ} @llvm.stepvector.v{count}i{width}()',f'add {typ} zeroinitializer,{constant}')
    with native_vector(tmp_path,reference) as native, font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(*encode(values,width))==native(*encode(values,width))==result(encode([(v+i)&((1<<width)-1) for i,v in enumerate(values)],width))


def mask_ir(width,count=4):
    typ = f'<{count} x i1>'
    name = f'llvm.get.active.lane.mask.v{count}i1.i{width}'
    return f'''declare {typ} @{name}(i{width},i{width})
define {typ} @compute(i{width} %base,i{width} %n) {{
 %r=call {typ} @{name}(i{width} %base,i{width} %n)
 ret {typ} %r}}'''


def mask_reference(width,count):
    # Standard i32/i64 overloads exercise LLVM's intrinsic directly. For tiny
    # and i128 indices, use independently widened scalar arithmetic to avoid
    # host instruction-selection limits on non-machine integer overloads.
    if width in (32,64): return mask_ir(width,count)
    wide = max(width+1,count.bit_length()+1)
    typ = f'<{count} x i1>'
    source = f'define {typ} @compute(i{width} %base,i{width} %n) {{\n'
    source += f'%b=zext i{width} %base to i{wide}\n%e=zext i{width} %n to i{wide}\n'
    previous = 'poison'
    for i in range(count):
        source += f'%i{i}=add i{wide} %b,{i}\n%c{i}=icmp ult i{wide} %i{i},%e\n'
        source += f'%v{i}=insertelement {typ} {previous},i1 %c{i},i32 {i}\n'
        previous = f'%v{i}'
    return source+f'ret {typ} {previous}\n}}'


@pytest.mark.parametrize('width',[1,3,8,32,64,128])
@pytest.mark.parametrize('count',[1,3,16])
@pytest.mark.parametrize('optimize',[False,True])
def test_active_lane_mask_native_no_wrapping(width,count,optimize,tmp_path):
    source = mask_ir(width,count);mask = (1<<width)-1
    rng = random.Random(39)
    cases = [(0,1),(0,mask),(mask,mask),(max(0,mask-1),mask)]
    cases += [(rng.getrandbits(width),rng.randrange(1,1<<width)) for _ in range(16)]
    with native_vector(tmp_path,mask_reference(width,count),optimize=width in (32,64)) as native, font(tmp_path,bitcode(source),function='compute',optimize=optimize) as machine:
        for base,end in cases:
            args = encode([base,end],width)
            assert machine.invoke(*args)==native(*args)==result(int(base+i<end) for i in range(count))
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(*encode([0,0],width))


def test_active_lane_mask_exhaustive_small_width():
    for width in (1,2,3,4):
        program = compile_ir(mask_ir(width,16))
        for base,end in itertools.product(range(1<<width),repeat=2):
            values,flags = evaluate(program,[base,end])
            assert ('trap.poison_result' in flags)==(end==0)
            if end: assert values==tuple(int(base+i<end) for i in range(16))


@pytest.mark.parametrize('op',['reverse','splice','interleave2','deinterleave2','insert','extract'])
def test_structure_keeps_lane_poison_local(op,tmp_path):
    source,inputs,result = structure_ir(op,'i8',count=2,index=2 if op in ('insert','extract') else 1)
    first = f'<{inputs[0]} x i8> %a'
    literal = '<'+','.join('i8 poison' if i==1 else f'i8 {i+10}' for i in range(inputs[0]))+'>'
    # Poison is injected into just one call operand, without a poison entry ABI.
    call_start = source.index('%r=call')
    source = source[:call_start]+source[call_start:].replace(first,f'<{inputs[0]} x i8> {literal}')
    program = compile_ir(source,function='compute')
    args = list(range(sum(inputs)))
    _,flags = evaluate(program,args)
    # Extraction takes the upper half and drops the poisoned source lane.
    assert ('trap.poison_result' in flags)==(op!='extract')
    frozen = source.replace(f'ret {result} %r',f'%f=freeze {result} %r\nret {result} %f')
    a = [0 if i==1 else i+10 for i in range(inputs[0])];b = args[inputs[0]:]
    expected = (a[::-1] if op=='reverse' else (a+b)[1:3] if op=='splice' else
                [x for pair in zip(a,b) for x in pair] if op=='interleave2' else
                a[::2]+a[1::2] if op=='deinterleave2' else a[:2]+b if op=='insert' else a[2:4])
    with font(tmp_path,frozen,function='compute') as machine:
        assert machine.invoke(*args)==tuple(expected)


@pytest.mark.parametrize('optimize',[False,True])
def test_subvector_overwrite_discards_poison_native(optimize,tmp_path):
    source = '''declare <6 x i8> @llvm.vector.insert.v6i8.v3i8(<6 x i8>,<3 x i8>,i64)
declare <3 x i8> @llvm.vector.extract.v3i8.v6i8(<6 x i8>,i64)
define <3 x i8> @compute(<3 x i8> %x) {
 %big=call <6 x i8> @llvm.vector.insert.v6i8.v3i8(<6 x i8> poison,<3 x i8> %x,i64 3)
 %small=call <3 x i8> @llvm.vector.extract.v3i8.v6i8(<6 x i8> %big,i64 3)
 ret <3 x i8> %small}'''
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,source,function='compute',optimize=optimize) as machine:
        assert machine.invoke(7,11,13)==native(7,11,13)==(7,11,13)


@pytest.mark.parametrize('index',[-3,0])
@pytest.mark.parametrize('optimize',[False,True])
def test_splice_unused_poison_vector_native(index,optimize,tmp_path):
    source,_,_ = structure_ir('splice','i8',count=3,index=index)
    start = source.index('%r=call')
    source = source[:start]+source[start:].replace('<3 x i8> %b','<3 x i8> poison')
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,source,function='compute',optimize=optimize) as machine:
        assert machine.invoke(7,11,13,0,0,0)==native(7,11,13,0,0,0)==(7,11,13)


@pytest.mark.parametrize('op',['reverse','splice','interleave2','deinterleave2','insert','extract'])
@pytest.mark.parametrize('optimize',[False,True])
def test_pointer_structure_memory_and_indirect_calls_native(op,optimize,tmp_path):
    source,inputs,returned = structure_ir(op,'ptr',index=3 if op in ('insert','extract') else -1)
    source = source.replace('@compute(', '@permute(')
    n = sum(inputs)
    for i in range(n):
        source += f'\n@g{i}=constant i8 {i+1}\n'
        source += f'define i32 @f{i}(i32 %x) {{ %v=add i32 %x,{i+10}\nret i32 %v }}\n'
    output_count = 6 if op=='interleave2' or op=='insert' else 3
    vector = f'<{output_count} x ptr>'
    source += 'declare void @llvm.memcpy.p0.p0.i64(ptr,ptr,i64,i1)\n'
    source += 'define i32 @compute(i32 %x,i32 %slot) {\n'
    for tag in ('g','f'):
        index = 0;arguments = []
        for count in inputs:
            literal = '<'+','.join(f'ptr @{tag}{i}' for i in range(index,index+count))+'>'
            arguments.append(f'<{count} x ptr> {literal}');index += count
        source += f'%{tag}r=call {returned} @permute('+','.join(arguments)+')\n'
        if op=='deinterleave2': source += f'%{tag}v=extractvalue {returned} %{tag}r,1\n'
        else: source += f'%{tag}v=freeze {vector} %{tag}r\n'
    source += f'''%index=urem i32 %slot,{output_count}
 %storage=alloca {vector},align 8
 store {vector} %gv,ptr %storage,align 8
 %loaded=load {vector},ptr %storage,align 8
 %p=extractelement {vector} %loaded,i32 %index
 %byte=load i8,ptr %p
 %wide=zext i8 %byte to i32
 %callee=extractelement {vector} %fv,i32 %index
 %from=alloca ptr,align 8
 %to=alloca ptr,align 8
 store ptr %callee,ptr %from,align 8
 call void @llvm.memcpy.p0.p0.i64(ptr %to,ptr %from,i64 8,i1 false)
 %copied=load ptr,ptr %to,align 8
 %answer=call i32 %copied(i32 %x)
 %result=add i32 %answer,%wide
 ret i32 %result
 }}'''
    order = ([2,1,0] if op=='reverse' else [2,3,4] if op=='splice' else
             [0,3,1,4,2,5] if op=='interleave2' else [1,3,5] if op=='deinterleave2' else
             [0,1,2,6,7,8] if op=='insert' else [3,4,5])
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,bitcode(source),function='compute',optimize=optimize,limits=Limits(max_memory_bytes=128)) as machine:
        for x,slot in itertools.product([0,7,0xffffffff],range(2*output_count)):
            expected = (x+2*order[slot%output_count]+11)&0xffffffff
            assert machine.invoke(x,slot)==native(x,slot)==expected


@pytest.mark.parametrize('pointer_model', ['opaque','virtual'])
def test_interleave3_moves_pointer_lanes_through_memory(pointer_model,tmp_path):
    source = '''declare <6 x ptr> @llvm.vector.interleave3.v6p0(<2 x ptr>, <2 x ptr>, <2 x ptr>)
declare {<2 x ptr>, <2 x ptr>, <2 x ptr>} @llvm.vector.deinterleave3.v6p0(<6 x ptr>)
define i32 @compute(i32 %x, i32 %y, i1 %lane) {
  %a = alloca i32
  %b = alloca i32
  store i32 %x, ptr %a
  store i32 %y, ptr %b
  %first = insertelement <2 x ptr> poison, ptr %a, i32 0
  %pair = insertelement <2 x ptr> %first, ptr %b, i32 1
  %combined = call <6 x ptr> @llvm.vector.interleave3.v6p0(
      <2 x ptr> %pair, <2 x ptr> poison, <2 x ptr> zeroinitializer)
  %storage = alloca <6 x ptr>
  store <6 x ptr> %combined, ptr %storage
  %loaded = load <6 x ptr>, ptr %storage
  %groups = call {<2 x ptr>, <2 x ptr>, <2 x ptr>} @llvm.vector.deinterleave3.v6p0(<6 x ptr> %loaded)
  %kept = extractvalue {<2 x ptr>, <2 x ptr>, <2 x ptr>} %groups, 0
  %pointer = extractelement <2 x ptr> %kept, i1 %lane
  %value = load i32, ptr %pointer
  ret i32 %value
}
'''
    with font(tmp_path,bitcode(source),pointer_model=pointer_model,limits=Limits(max_memory_bytes=128)) as machine:
        assert machine.invoke(23,91,0)==23
        assert machine.invoke(23,91,1)==91


@pytest.mark.parametrize('operand',['i8 poison,i8 1','i8 0,i8 poison'])
def test_active_lane_mask_poison_operands(operand,tmp_path):
    source = mask_ir(8)
    start = source.index('%r=call')
    source = source[:start]+source[start:].replace('i8 %base,i8 %n)',operand+')')
    with font(tmp_path,source,function='compute') as machine:
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(0,1)


@pytest.mark.parametrize('op,index',[
    ('splice',4),('splice',-5),('splice','%index'),
    ('insert',1),('insert',8),('insert',-4),('insert','%index'),
    ('extract',1),('extract',8),('extract',-4),('extract','%index'),
])
@pytest.mark.parametrize('optimize',[False,True])
def test_invalid_static_indices_rejected(op,index,optimize):
    source,_,_ = structure_ir(op,'i8',count=4,index=index)
    if index=='%index':
        bits = 32 if op=='splice' else 64
        pos = source.index(') {')
        source = source[:pos]+f',i{bits} %index'+source[pos:]
    with pytest.raises(LLVMError,match='verification|index|immarg'):
        compile_ir(source,function='compute',optimize=optimize)


@pytest.mark.parametrize('width',[1,3,7])
def test_stepvector_rejects_too_small_elements(width):
    source = f'''declare <4 x i{width}> @llvm.stepvector.v4i{width}()
define <4 x i{width}> @compute() {{ %r=call <4 x i{width}> @llvm.stepvector.v4i{width}()
ret <4 x i{width}> %r }}'''
    with pytest.raises(LLVMError,match='at least 8|verification'): compile_ir(source)


def test_structure_retains_lane_resource_limits():
    for op,count in (('interleave2',9),('interleave7',3),('deinterleave8',3)):
        source,_,_ = structure_ir(op,'i8',count=count)
        with pytest.raises(ResourceLimit,match='16 lanes'): compile_ir(source)
    source = mask_ir(32,17)
    with pytest.raises(ResourceLimit,match='16 lanes'): compile_ir(source)


def test_scalable_structure_remains_explicitly_unsupported():
    source = '''declare <vscale x 4 x i8> @llvm.vector.reverse.nxv4i8(<vscale x 4 x i8>)
define <vscale x 4 x i8> @compute(<vscale x 4 x i8> %v) {
%r=call <vscale x 4 x i8> @llvm.vector.reverse.nxv4i8(<vscale x 4 x i8> %v)
ret <vscale x 4 x i8> %r}'''
    with pytest.raises(LLVMError,match='fixed-length|unsupported'): compile_ir(source)


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_clang_vector_structure_frontend_native(level,binary,optimize,tmp_path):
    compiler = shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    base = [compiler,f'-O{level}','-Xclang','-disable-O0-optnone',str(HERE/'examples/vector-structure.c')]
    path = tmp_path/('clang.bc' if binary else 'clang.ll')
    # AArch64 keeps two-lane i32 vectors as vectors in C calls. The x86 SysV
    # ABI coerces them to double, invalidating these named intrinsic signatures.
    subprocess.run(base+['-target','aarch64-unknown-linux-gnu','-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library_path = tmp_path/'clang.dylib'
    subprocess.run(base+['-DNATIVE_REFERENCE','-shared','-fPIC','-o',str(library_path)],check=True,capture_output=True)
    library = ctypes.CDLL(str(library_path));native = library.shape_mix
    native.argtypes = [ctypes.c_uint32]*4;native.restype = ctypes.c_uint32
    if level==0:
        program = compile_ir(path,function='shape_mix',limits=Limits(max_memory_bytes=128))
        assert len(program.metadata['vector_structure_intrinsics'])==5
    rng = random.Random(359)
    with font(tmp_path,path,function='shape_mix',optimize=optimize,limits=Limits(max_memory_bytes=128)) as machine:
        for values in [(0,0,0,0),(1,2,3,4),(0xffffffff,)*4]+[tuple(rng.getrandbits(32) for _ in range(4)) for _ in range(32)]:
            a,b,c,d = values
            assert machine.invoke(*values)==native(*values)==(13*a+4*b+5*c+7*d)&0xffffffff


@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_rust_vector_structure_frontend_and_ir_native(binary,optimize,tmp_path):
    compiler = os.environ.get('RUSTC') or shutil.which('rustc')
    if not compiler: pytest.skip('Rust unavailable')
    base = [compiler,'--edition=2021','-C','opt-level=1','-C','panic=abort',str(HERE/'examples/vector-structure.rs')]
    library_path = tmp_path/'rust.dylib';path = tmp_path/('rust.bc' if binary else 'rust.ll')
    subprocess.run(base+['--crate-type=cdylib','--cfg','native_reference','-o',str(library_path)],check=True,capture_output=True)
    subprocess.run(base+['--crate-type=lib','--emit='+('llvm-bc' if binary else 'llvm-ir'),'-o',str(path)],check=True,capture_output=True)
    library = ctypes.CDLL(str(library_path));rng = random.Random(194)
    for name,count,bits in [('shape_mix',4,32),('active_tail_sum',5,32),('window_checksum',2,8)]:
        native = getattr(library,'rust_'+name);native.argtypes = [ctypes.c_uint32]*count
        native.restype = ctypes.c_uint8 if bits==8 else ctypes.c_uint32
        cases = [tuple(rng.getrandbits(32) for _ in range(count)) for _ in range(32)]
        if name=='active_tail_sum': cases += [(2,3,5,7,n) for n in range(10)]
        with font(tmp_path,path,function='rust_'+name,optimize=optimize,limits=Limits(max_steps=32)) as machine:
            for args in cases: assert machine.invoke(*args)==native(*args),(name,args)
        # These portable Rust routines also independently execute the semantics
        # of the hand-written intrinsic programs, without using those intrinsics.
        if name!='shape_mix':
            ir = HERE/'examples/vector-structure.ll'
            with font(tmp_path,ir,function=name,optimize=optimize) as machine:
                for args in cases: assert machine.invoke(*args)==native(*args),(name,args)


@pytest.mark.parametrize('source,name,function,args,expected',[
    ('vector-structure','vector_active_tail','active_tail_sum',(2,3,5,7,3),13),
    ('vector-structure','vector_window_checksum','window_checksum',(0x04030201,0x08070605),85),
    ('clang-vector-structure','clang_shape_mix','shape_mix',(1,2,3,4),64),
    ('rust-vector-structure','rust_shape_mix','rust_shape_mix',(1,2,3,4),64),
    ('rust-vector-structure','rust_active_tail','rust_active_tail_sum',(2,3,5,7,3),13),
    ('rust-vector-structure','rust_window_checksum','rust_window_checksum',(0x04030201,0x08070605),85),
])
def test_bundled_vector_structure_bitcodes(source,name,function,args,expected,tmp_path):
    limits = Limits(max_steps=32,max_memory_bytes=128 if source.startswith('clang-') else 64)
    with font(tmp_path,HERE/'examples'/(source+'.bc'),function=function,limits=limits) as machine:
        assert machine.invoke(*args)==expected
        bundled = HERE/'fonts'/(name+'.ttf')
        producer = json.loads(bundled.with_suffix('.json').read_text())['llvm_version']
        if machine.manifest['llvm_version']==producer:
            assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
