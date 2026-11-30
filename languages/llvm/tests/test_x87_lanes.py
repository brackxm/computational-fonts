# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Bit-exact x87 lanes, masks, compaction, and vector memory."""

from itertools import product

import pytest

from test_llvm import HERE, compile_ir, evaluate, font
from test_x87_numeric import INF, INTEGER_BIT, SIGN, words


EXAMPLE = HERE/'examples'/'x87-lanes.bc'
PAYLOADS = (SIGN|INF|7,INTEGER_BIT|5)
MASKS = tuple(product((0,1),repeat=2))


def payload_words(values):
    return tuple(word for value in values for word in words(value))


def wire_cases():
    left,right = PAYLOADS
    for index,expected in enumerate((left,right,right,left)):
        yield (*payload_words(PAYLOADS),index), words(expected)


def selection_cases():
    for mask in MASKS:
        selected = tuple(value for value,on in zip(PAYLOADS,mask) if on)
        compacted = (*selected,*((SIGN,)*(2-len(selected))))
        last = selected[-1] if selected else SIGN
        yield (*payload_words(PAYLOADS),*mask), payload_words((*compacted,last))


def masked_cases(packed=False):
    for mask in MASKS:
        selected = tuple(value for value,on in zip(PAYLOADS,mask) if on)
        physical = ((*selected,*((0,)*(2-len(selected)))) if packed else
                    tuple(value if on else 0 for value,on in zip(PAYLOADS,mask)))
        logical = tuple(value if on else SIGN for value,on in zip(PAYLOADS,mask))
        yield (*payload_words(PAYLOADS),*mask), (*payload_words((*physical,*logical)),91)


@pytest.mark.parametrize('entry,cases',[('wire',wire_cases),('select_lanes',selection_cases),('masked',masked_cases)])
def test_x87_lane_and_memory_fonts(entry,cases,tmp_path):
    source = EXAMPLE if entry!='select_lanes' else EXAMPLE.with_suffix('.ll')
    with font(tmp_path,source,function=entry,optimize=True) as machine:
        for args,expected in cases():
            assert machine.invoke(*args)==expected


@pytest.mark.parametrize('endian',['e','E'])
@pytest.mark.parametrize('packed',[False,True])
def test_masked_x87_memory_matches_packed_vector_store_span(endian,packed):
    source = EXAMPLE.with_suffix('.ll').read_text().replace('= "e-',f'= "{endian}-')
    if packed:
        source = source.replace('llvm.masked.store.v2f80.p0','llvm.masked.compressstore.v2f80')
        source = source.replace('llvm.masked.load.v2f80.p0','llvm.masked.expandload.v2f80')
    program = compile_ir(source,function='masked')
    for args,expected in masked_cases(packed):
        assert evaluate(program,args)==(expected,set())


def test_contiguous_x87_vp_memory_uses_evl_and_ten_byte_lanes():
    program = compile_ir('''
    target datalayout = "e-p:64:64-f80:128-v160:128"
    declare <2 x x86_fp80> @llvm.vp.load.v2f80.p0(ptr,<2 x i1>,i32)
    declare void @llvm.vp.store.v2f80.p0(<2 x x86_fp80>,ptr,<2 x i1>,i32)
    define { <2 x i80>, <2 x i80> } @compute(<2 x i80> %raw,<2 x i1> %mask,i32 %evl) {
      %memory = alloca [20 x i8], align 8
      store <2 x i80> zeroinitializer, ptr %memory, align 8
      %values = bitcast <2 x i80> %raw to <2 x x86_fp80>
      call void @llvm.vp.store.v2f80.p0(<2 x x86_fp80> %values,ptr align 8 %memory,<2 x i1> %mask,i32 %evl)
      %loaded = call <2 x x86_fp80> @llvm.vp.load.v2f80.p0(ptr align 8 %memory,<2 x i1> %mask,i32 %evl)
      %raw_loaded = bitcast <2 x x86_fp80> %loaded to <2 x i80>
      %logical = freeze <2 x i80> %raw_loaded
      %physical = load <2 x i80>, ptr %memory, align 8
      %first = insertvalue { <2 x i80>, <2 x i80> } poison, <2 x i80> %logical, 0
      %result = insertvalue { <2 x i80>, <2 x i80> } %first, <2 x i80> %physical, 1
      ret { <2 x i80>, <2 x i80> } %result
    }''')
    for mask,evl in product(MASKS,range(3)):
        selected = tuple(value if on and index<evl else 0 for index,(value,on) in enumerate(zip(PAYLOADS,mask)))
        args = (*payload_words(PAYLOADS),*mask,evl)
        assert evaluate(program,args)==(payload_words(selected)*2,set())


@pytest.mark.parametrize('family',['masked','vp','strided'])
def test_indexed_and_strided_x87_memory_follow_the_supplied_addresses(family):
    vector,mask = '<2 x x86_fp80>','<2 x i1>'
    addresses = ''
    if family=='strided':
        load,store = (f'@llvm.experimental.vp.strided.{op}.v2f80.p0.i64' for op in ('load','store'))
        address,parameter = 'ptr align 16 %second,i64 -16','ptr,i64'
    else:
        load,store = (f'@llvm.{family}.{op}.v2f80.v2p0' for op in ('gather','scatter'))
        address,parameter = '<2 x ptr> %addresses','<2 x ptr>'
        addresses = '''
      %first_address = insertelement <2 x ptr> poison, ptr %second, i32 0
      %addresses = insertelement <2 x ptr> %first_address, ptr %memory, i32 1'''
    load_type = f',{vector}' if family=='masked' else ',i32'
    load_arg = f',{vector} zeroinitializer' if family=='masked' else ',i32 %evl'
    store_type = '' if family=='masked' else ',i32'
    store_arg = '' if family=='masked' else ',i32 %evl'
    program = compile_ir(f'''
    target datalayout = "e-p:64:64-f80:128"
    declare {vector} {load}({parameter},{mask}{load_type})
    declare void {store}({vector},{parameter},{mask}{store_type})
    define {{ <2 x i80>, i80, i8 }} @compute(<2 x i80> %raw,{mask} %mask,i32 %evl) {{
      %memory = alloca [2 x x86_fp80], align 16
      store x86_fp80 0.0, ptr %memory, align 16
      %second = getelementptr x86_fp80, ptr %memory, i32 1
      store x86_fp80 0.0, ptr %second, align 16
      %tail = getelementptr i8, ptr %second, i32 10
      store i8 113, ptr %tail, align 1
      {addresses}
      %values = bitcast <2 x i80> %raw to {vector}
      call void {store}({vector} %values,{address},{mask} %mask{store_arg})
      %loaded = call {vector} {load}({address},{mask} %mask{load_arg})
      %bits = bitcast {vector} %loaded to <2 x i80>
      %logical = freeze <2 x i80> %bits
      %physical = load i80, ptr %second, align 16
      %marker = load i8, ptr %tail, align 1
      %a = insertvalue {{ <2 x i80>, i80, i8 }} poison, <2 x i80> %logical, 0
      %b = insertvalue {{ <2 x i80>, i80, i8 }} %a, i80 %physical, 1
      %result = insertvalue {{ <2 x i80>, i80, i8 }} %b, i8 %marker, 2
      ret {{ <2 x i80>, i80, i8 }} %result
    }}''')
    for mask_values,evl in product(MASKS,range(3)):
        enabled = tuple(on and (family=='masked' or i<evl) for i,on in enumerate(mask_values))
        selected = tuple(value if on else 0 for value,on in zip(PAYLOADS,enabled))
        args = (*payload_words(PAYLOADS),*mask_values,evl)
        assert evaluate(program,args)==((*payload_words((*selected,selected[0])),113),set())


def test_fault_only_first_x87_memory_stops_after_one_ten_byte_lane():
    program = compile_ir('''
    target datalayout = "e-p:64:64-f80:128-v160:128"
    declare { <2 x x86_fp80>, i32 } @llvm.vp.load.ff.v2f80.p0(ptr,<2 x i1>,i32)
    define { i80, i32 } @compute(i80 %raw,i32 %evl) {
      %memory = alloca [10 x i8], align 8
      store i80 %raw, ptr %memory, align 8
      %loaded = call { <2 x x86_fp80>, i32 } @llvm.vp.load.ff.v2f80.p0(
          ptr align 8 %memory, <2 x i1> <i1 true,i1 true>, i32 %evl)
      %values = extractvalue { <2 x x86_fp80>, i32 } %loaded, 0
      %len = extractvalue { <2 x x86_fp80>, i32 } %loaded, 1
      %lane = extractelement <2 x x86_fp80> %values, i32 0
      %word = bitcast x86_fp80 %lane to i80
      %bits = freeze i80 %word
      %a = insertvalue { i80, i32 } poison, i80 %bits, 0
      %result = insertvalue { i80, i32 } %a, i32 %len, 1
      ret { i80, i32 } %result
    }''')
    for evl in range(3):
        expected = (*words(PAYLOADS[0]),1) if evl else (0,0,0)
        assert evaluate(program,(*words(PAYLOADS[0]),evl))==(expected,set())


def test_scalable_x87_compaction_moves_bits_across_a_subvector_boundary():
    program = compile_ir('''
    declare <vscale x 2 x x86_fp80> @llvm.vector.insert.nxv2f80.v2f80(
        <vscale x 2 x x86_fp80>,<2 x x86_fp80>,i64)
    declare <2 x x86_fp80> @llvm.vector.extract.v2f80.nxv2f80(<vscale x 2 x x86_fp80>,i64)
    declare <vscale x 2 x x86_fp80> @llvm.experimental.vector.compress.nxv2f80(
        <vscale x 2 x x86_fp80>,<vscale x 2 x i1>,<vscale x 2 x x86_fp80>)
    define i80 @compute(i80 %raw,i1 %enabled) vscale_range(2,2) {
      %value = bitcast i80 %raw to x86_fp80
      %pair = insertelement <2 x x86_fp80> poison,x86_fp80 %value,i32 1
      %values = call <vscale x 2 x x86_fp80> @llvm.vector.insert.nxv2f80.v2f80(
          <vscale x 2 x x86_fp80> poison,<2 x x86_fp80> %pair,i64 2)
      %mask = insertelement <vscale x 2 x i1> zeroinitializer,i1 %enabled,i32 3
      %compact = call <vscale x 2 x x86_fp80> @llvm.experimental.vector.compress.nxv2f80(
          <vscale x 2 x x86_fp80> %values,<vscale x 2 x i1> %mask,<vscale x 2 x x86_fp80> zeroinitializer)
      %result = call <2 x x86_fp80> @llvm.vector.extract.v2f80.nxv2f80(
          <vscale x 2 x x86_fp80> %compact,i64 0)
      %lane = extractelement <2 x x86_fp80> %result,i32 0
      %bits = bitcast x86_fp80 %lane to i80
      ret i80 %bits
    }''')
    assert evaluate(program,(*words(PAYLOADS[0]),1))==(words(PAYLOADS[0]),set())
    assert evaluate(program,(*words(PAYLOADS[0]),0))==(words(0),set())


@pytest.mark.parametrize('scalable',[False,True])
def test_x87_vp_structure_preserves_raw_bits_and_disabled_poison(scalable):
    count,shape,attribute = ('vscale x 1','nxv1','vscale_range(2,2)') if scalable else ('2','v2','')
    vector,mask = f'<{count} x x86_fp80>',f'<{count} x i1>'
    program = compile_ir(f'''
    declare {vector} @llvm.experimental.vp.splat.{shape}f80(x86_fp80,{mask},i32)
    declare {vector} @llvm.experimental.vp.reverse.{shape}f80({vector},{mask},i32)
    define i80 @compute(i80 %raw,i32 %evl) {attribute} {{
      %value = bitcast i80 %raw to x86_fp80
      %repeated = call {vector} @llvm.experimental.vp.splat.{shape}f80(
          x86_fp80 %value,{mask} splat (i1 true),i32 %evl)
      %reversed = call {vector} @llvm.experimental.vp.reverse.{shape}f80(
          {vector} %repeated,{mask} splat (i1 true),i32 %evl)
      %lane = extractelement {vector} %reversed, i32 1
      %bits = bitcast x86_fp80 %lane to i80
      ret i80 %bits
    }}''')
    assert evaluate(program,(*words(PAYLOADS[0]),2))==(words(PAYLOADS[0]),set())
    assert evaluate(program,(*words(PAYLOADS[0]),1))[1]=={'trap.poison_result'}
