# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""PowerPC double-double vector wiring and payload-preserving memory."""

from itertools import product

import pytest

from test_llvm import HERE, compile_ir, evaluate, font
from test_ppc_double_compare import HALF_ULP, ONE, SIGN, SNAN, words


EXAMPLE = HERE/'examples'/'ppc-double-lanes.bc'
PAYLOADS = ((SIGN|SNAN,7),(ONE,SIGN|HALF_ULP))
MASKS = tuple(product(range(2),repeat=2))


def registers(pairs,endian):
    return tuple(word for pair in pairs for word in words(pair,endian))


def wire_cases(endian):
    for mask in MASKS:
        selected = tuple(pair for pair,on in zip(reversed(PAYLOADS),mask) if on)
        last = selected[-1] if selected else (SIGN,0)
        suffix = ((0,0),)*(2-len(selected))
        yield (*registers(PAYLOADS,endian),*mask), registers((*selected,*suffix,last),endian)


def column_cases(endian):
    for a,b in (PAYLOADS,PAYLOADS[::-1],((SIGN,SIGN),(1,0))):
        yield (*words(a,endian),*words(b,endian)),(*words(b,endian),a[0])


@pytest.mark.parametrize('entry,cases',[('wire',wire_cases),('columns',column_cases)])
def test_double_double_lane_and_matrix_fonts(entry,cases,tmp_path):
    source = EXAMPLE if entry=='wire' else EXAMPLE.with_suffix('.ll')
    with font(tmp_path,source,function=entry,optimize=True) as machine:
        for args,expected in cases('E'):
            assert machine.invoke(*args)==expected


def test_double_double_lane_and_matrix_layout_in_little_endian():
    source = EXAMPLE.with_suffix('.ll').read_text().replace('E-p:64:64','e-p:64:64')
    for entry,cases in (('wire',wire_cases),('columns',column_cases)):
        program = compile_ir(source,function=entry)
        for args,expected in cases('e'):
            assert evaluate(program,args)==(expected,set())


@pytest.mark.parametrize('family',['masked','legacy','packed','vp','strided'])
@pytest.mark.parametrize('endian',['e','E'])
def test_double_double_masked_memory_preserves_both_components(family,endian):
    vector,mask = '<2 x ppc_fp128>','<2 x i1>'
    category = 'llvm.experimental.vp.strided' if family=='strided' else 'llvm.vp' if family=='vp' else 'llvm.masked'
    load,store = ('expandload','compressstore') if family=='packed' else ('load','store')
    suffix = '.v2ppcf128'+('' if family=='packed' else '.p0.i64' if family=='strided' else '.p0')
    load,store = f'@{category}.{load}{suffix}', f'@{category}.{store}{suffix}'
    vp = family in ('vp','strided')
    load_suffix = ',i32' if vp else f',{vector}'
    store_suffix = ',i32' if vp else ''
    load_control = ',i32 %evl' if vp else f',{vector} zeroinitializer'
    store_control = ',i32 %evl' if vp else ''
    tail_pointer,tail_value = ('','')
    if family=='strided':
        tail_pointer,tail_value = ',i64',',i64 16'
    if family=='legacy':
        tail_pointer,tail_value = ',i32',',i32 16'
    program = compile_ir(f'''
    target datalayout = "{endian}-p:64:64-f128:128-v256:128"
    declare {vector} {load}(ptr{tail_pointer},{mask}{load_suffix})
    declare void {store}({vector},ptr{tail_pointer},{mask}{store_suffix})
    define {{ <2 x i128>, <2 x i128> }} @compute(<2 x i128> %raw,{mask} %mask,i32 %evl) {{
      %memory = alloca [32 x i8], align 16
      store <2 x i128> zeroinitializer, ptr %memory, align 16
      %value = bitcast <2 x i128> %raw to {vector}
      call void {store}({vector} %value,ptr align 16 %memory{tail_value},{mask} %mask{store_control})
      %loaded = call {vector} {load}(ptr align 16 %memory{tail_value},{mask} %mask{load_control})
      %bits = bitcast {vector} %loaded to <2 x i128>
      %observed = freeze <2 x i128> %bits
      %bytes = load <2 x i128>, ptr %memory, align 16
      %first = insertvalue {{ <2 x i128>, <2 x i128> }} poison, <2 x i128> %observed, 0
      %result = insertvalue {{ <2 x i128>, <2 x i128> }} %first, <2 x i128> %bytes, 1
      ret {{ <2 x i128>, <2 x i128> }} %result
    }}''')
    for mask_values,evl in product(MASKS,range(3)):
        enabled = tuple(on and (not vp or i<evl) for i,on in enumerate(mask_values))
        restored = tuple(pair if on else (0,0) for pair,on in zip(PAYLOADS,enabled))
        packed = tuple(pair for pair,on in zip(PAYLOADS,enabled) if on)
        physical = (*packed,*(((0,0),)*(2-len(packed)))) if family=='packed' else restored
        args = (*registers(PAYLOADS,endian),*mask_values,evl)
        assert evaluate(program,args)==(registers((*restored,*physical),endian),set())


@pytest.mark.parametrize('vp',[False,True])
def test_double_double_gather_and_scatter_skip_inactive_addresses(vp):
    vector,mask = '<2 x ppc_fp128>','<2 x i1>'
    category = 'llvm.vp' if vp else 'llvm.masked'
    gather = f'@{category}.gather.v2ppcf128.v2p0'
    scatter = f'@{category}.scatter.v2ppcf128.v2p0'
    gather_type = 'i32' if vp else vector
    gather_arg = 'i32 %evl' if vp else f'{vector} zeroinitializer'
    scatter_type,scatter_arg = (',i32',',i32 %evl') if vp else ('','')
    program = compile_ir(f'''
    target datalayout = "E-p:64:64-f128:128"
    declare {vector} {gather}(<2 x ptr>,{mask},{gather_type})
    declare void {scatter}({vector},<2 x ptr>,{mask}{scatter_type})
    define {{i128,i64}} @compute(i128 %raw,i1 %enabled,i32 %evl) {{
      %memory = alloca [2 x ppc_fp128], align 16
      %second = getelementptr ppc_fp128, ptr %memory, i32 1
      store i128 0, ptr %second, align 16
      %addresses = insertelement <2 x ptr> zeroinitializer, ptr %second, i32 1
      %value = bitcast i128 %raw to ppc_fp128
      %values = insertelement {vector} poison, ppc_fp128 %value, i32 1
      %mask = insertelement {mask} zeroinitializer, i1 %enabled, i32 1
      call void {scatter}({vector} %values,<2 x ptr> %addresses,{mask} %mask{scatter_arg})
      %loaded = call {vector} {gather}(<2 x ptr> %addresses,{mask} %mask,{gather_arg})
      %lane = extractelement {vector} %loaded, i32 1
      %bits = bitcast ppc_fp128 %lane to i128
      %defined = freeze i128 %bits
      %word = load i64, ptr %second, align 16
      %first = insertvalue {{i128,i64}} poison, i128 %defined, 0
      %result = insertvalue {{i128,i64}} %first, i64 %word, 1
      ret {{i128,i64}} %result
    }}''')
    pair = PAYLOADS[0]
    for on,evl in product(range(2),range(3)):
        expected = (*words(pair,'E'),pair[0]) if on and (not vp or evl==2) else (0,0,0)
        assert evaluate(program,(*words(pair,'E'),on,evl))==(expected,set())


def test_scalable_double_double_vp_lanes_keep_poison_local():
    program = compile_ir('''
    target datalayout = "E-p:64:64"
    declare <vscale x 1 x ppc_fp128> @llvm.experimental.vp.splat.nxv1ppcf128(
        ppc_fp128,<vscale x 1 x i1>,i32)
    declare <vscale x 1 x ppc_fp128> @llvm.experimental.vp.reverse.nxv1ppcf128(
        <vscale x 1 x ppc_fp128>,<vscale x 1 x i1>,i32)
    define i128 @compute(i128 %bits,i32 %evl) vscale_range(2,2) {
      %value = bitcast i128 %bits to ppc_fp128
      %splat = call <vscale x 1 x ppc_fp128> @llvm.experimental.vp.splat.nxv1ppcf128(
          ppc_fp128 %value,<vscale x 1 x i1> splat (i1 true),i32 %evl)
      %rev = call <vscale x 1 x ppc_fp128> @llvm.experimental.vp.reverse.nxv1ppcf128(
          <vscale x 1 x ppc_fp128> %splat,<vscale x 1 x i1> splat (i1 true),i32 %evl)
      %lane = extractelement <vscale x 1 x ppc_fp128> %rev,i32 1
      %r = bitcast ppc_fp128 %lane to i128
      ret i128 %r
    }''')
    raw = words(PAYLOADS[0],'E')
    assert evaluate(program,(*raw,2))==(raw,set())
    assert evaluate(program,(*raw,1))[1]=={'trap.poison_result'}
