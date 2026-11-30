# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0

"""Dynamic MXCSR denormal handling for LLVM extrema and vector operations."""

import itertools

import pytest

from test_bits_hints import bitcode
from test_floating_integer import float_bits
from test_llvm import compile_ir, evaluate
from test_x86_dynamic_conversions import DYNAMIC, FLOAT_TYPES, MODES
from test_x86_mxcsr import GNU_X86, MXCSR


LOAD_MODE = '''
      %slot = alloca i32,align 4
      store i32 %mode,ptr %slot,align 4
      call void @llvm.x86.sse.ldmxcsr(ptr %slot)
'''


@pytest.mark.parametrize('op,constrained', [
    ('minimum',False), ('maximum',False), ('minimumnum',False), ('maximumnum',False),
    ('minimum',True), ('maximum',True), ('minnum',True), ('maxnum',True),
])
@pytest.mark.parametrize('width', [32,64])
def test_dynamic_x86_extrema_use_daz_and_keep_selected_subnormals_with_ftz(op,constrained,width):
    fp = FLOAT_TYPES[width]
    prefix = 'llvm.experimental.constrained' if constrained else 'llvm'
    name = f'{prefix}.{op}.f{width}'
    parameter = ',metadata' if constrained else ''
    metadata = ',metadata !"fpexcept.strict"' if constrained else ''
    strict = 'strictfp' if constrained else ''
    source = GNU_X86 + MXCSR + f'''
    declare {fp} @{name}({fp},{fp}{parameter})
    define {{i{width},i32}} @compute(i32 %mode,i{width} %a,i{width} %b) {strict} {DYNAMIC} {{
      {LOAD_MODE}
      %left = bitcast i{width} %a to {fp}
      %right = bitcast i{width} %b to {fp}
      %value = call {fp} @{name}({fp} %left,{fp} %right{metadata}) {strict}
      %bits = bitcast {fp} %value to i{width}
      call void @llvm.x86.sse.stmxcsr(ptr %slot)
      %status = load i32,ptr %slot,align 4
      %r0 = insertvalue {{i{width},i32}} poison,i{width} %bits,0
      %r = insertvalue {{i{width},i32}} %r0,i32 %status,1
      ret {{i{width},i32}} %r
    }}'''
    program = compile_ir(bitcode(source),optimize=True)
    sign = 1<<(width-1)
    bound = float_bits(1.0 if op.startswith('min') else -1.0,width)
    for mode,polarity in itertools.product(MODES,(0,sign)):
        expected = polarity if mode&0x40 else polarity|1
        denormal = 2 if constrained and not mode&0x40 else 0
        assert evaluate(program,(mode,polarity|1,bound)) == ((expected,mode|denormal),set())


@pytest.mark.parametrize('op,src,dst,operands,expected', [
    ('fadd','f32','f32',(1,0),(1,0,0,0)),
    ('fsub','f32','f32',(0x00800001,0x00800000),(1,1,0,0)),
    ('fmul','f64','f64',(0x0010000000000000,0x3fe0000000000000),
     (0x0008000000000000,0x0008000000000000,0,0)),
    ('fdiv','f32','f32',(0x00800000,0x40000000),(0x00400000,0x00400000,0,0)),
    ('fma','f32','f32',(0x00800001,0x3f800000,0x80800000),(1,1,0,0)),
    ('fmuladd','f32','f32',(1,0x3f800000,0),(1,0,0,0)),
    ('sqrt','f32','f32',(0x80000001,),(0x7fc00000,0x80000000,0x7fc00000,0x80000000)),
    ('floor','f32','f32',(0x80000001,),(0xbf800000,0x80000000,0xbf800000,0x80000000)),
    ('fcmp','f32','i1',(0x80000001,0),(1,0,1,0)),
    ('minnum','f32','f32',(1,0x3f800000),(1,0,1,0)),
    ('maximum','f64','f64',(0x8000000000000001,0xbff0000000000000),
     (0x8000000000000001,0x8000000000000000,0x8000000000000001,0x8000000000000000)),
    ('fpext','f32','f64',(0x80000001,),
     (0xb6a0000000000000,0x8000000000000000,0xb6a0000000000000,0x8000000000000000)),
    ('fptrunc','f64','f32',(0x380fffffe0000000,),(0x00800000,0x00800000,0,0)),
])
@pytest.mark.parametrize('scalable', [False,True])
def test_dynamic_x86_vp_evaluates_only_active_lanes(op,src,dst,operands,expected,scalable):
    source_width,result_width = int(src[1:]),int(dst[1:])
    shape,overload = ('vscale x 1','nxv1') if scalable else ('2','v2')
    attrib = 'vscale_range(2) ' if scalable else ''
    fp = f'<{shape} x {FLOAT_TYPES[source_width]}>'
    result_type = f'<{shape} x {FLOAT_TYPES.get(result_width,dst)}>'
    raw_input,raw_result,mask = (f'<{shape} x {typ}>' for typ in (f'i{source_width}',f'i{result_width}','i1'))
    name = f'llvm.vp.{op}.{overload}{src}'
    if op in ('fpext','fptrunc'): name = f'llvm.vp.{op}.{overload}{dst}.{overload}{src}'
    signature = [fp]*len(operands)
    parameters = ', '.join(f'{raw_input} %raw{i}' for i in range(len(operands)))
    casts = '\n'.join(f'      %fp{i} = bitcast {raw_input} %raw{i} to {fp}' for i in range(len(operands)))
    values = [f'{fp} %fp{i}' for i in range(len(operands))]
    if op=='fcmp':
        signature.append('metadata')
        values.append('metadata !"olt"')
    signature.extend((mask,'i32'))
    values.extend((f'{mask} %mask','i32 %evl'))
    source = GNU_X86 + MXCSR + f'''
    declare {result_type} @{name}({', '.join(signature)})
    define i{result_width} @compute(i32 %mode,{parameters},{mask} %mask,i32 %evl,i1 %lane) {attrib}{DYNAMIC} {{
      {LOAD_MODE}
{casts}
      %result = call {result_type} @{name}({', '.join(values)})
      %bits = bitcast {result_type} %result to {raw_result}
      %selected = extractelement {raw_result} %bits,i1 %lane
      ret i{result_width} %selected
    }}'''
    program = compile_ir(bitcode(source),optimize=True)
    inputs = tuple(bits for operand in operands for bits in (operand,operand))
    for mode,value in zip(MODES,expected):
        assert evaluate(program,(mode,*inputs,1,0,2,0)) == ((value,),set())
        assert evaluate(program,(mode,*inputs,1,0,2,1))[1] == {'trap.poison_result'}
        assert evaluate(program,(mode,*inputs,1,1,1,1))[1] == {'trap.poison_result'}
        assert evaluate(program,(mode,*inputs,1,1,3,0))[1] == {'trap.undefined_behavior'}


@pytest.mark.parametrize('op', ['fadd','fmul','fmin','fmaximum'])
@pytest.mark.parametrize('vp', [False,True])
def test_dynamic_x86_reductions_preserve_step_order_and_empty_vp_starts(op,vp):
    name = f'llvm.{"vp" if vp else "vector"}.reduce.{op}.v2f32'
    arithmetic = op in ('fadd','fmul')
    parameters = 'float,' if vp or arithmetic else ''
    start = 'float %start,' if vp or arithmetic else ''
    control = ',<2 x i1> %mask,i32 %evl' if vp else ''
    source = GNU_X86 + MXCSR + f'''
    declare float @{name}({parameters}<2 x float>{',<2 x i1>,i32' if vp else ''})
    define i32 @compute(i32 %mode,i32 %initial,<2 x i32> %bits,<2 x i1> %mask,i32 %evl) {DYNAMIC} {{
      {LOAD_MODE}
      %start = bitcast i32 %initial to float
      %values = bitcast <2 x i32> %bits to <2 x float>
      %result = call float @{name}({start}<2 x float> %values{control})
      %payload = bitcast float %result to i32
      ret i32 %payload
    }}'''
    program = compile_ir(source,optimize=True)
    cases = {
        'fadd': (0x00800001,0x80800000,1,1,2),
        'fmul': (0x00800000,0x3f000000,0x40000000,0x00400000,0x00800000),
        'fmin': (1,1,0x3f800000,1,1),
        'fmaximum': (0x80000001,0x80000001,0xbf800000,0x80000001,0x80000001),
    }
    initial,left,right,one_lane,both_lanes = cases[op]
    for mode in MODES:
        expected_one = one_lane
        expected_both = both_lanes
        if arithmetic:
            if mode&0x8000: expected_one = 0
            if mode&0x8040: expected_both = 0
        elif mode&0x40:
            expected_one = expected_both = one_lane&0x80000000
        assert evaluate(program,(mode,initial,left,right,1,1,2)) == ((expected_both,),set())
        if vp:
            assert evaluate(program,(mode,initial,left,right,1,1,1)) == ((expected_one,),set())
            assert evaluate(program,(mode,initial,left,right,0,0,2)) == ((initial,),set())
            assert evaluate(program,(mode,initial,left,right,1,1,0)) == ((initial,),set())


@pytest.mark.parametrize('op,operation,expected', [
    ('matrix.multiply',
     '<2 x float> <float 0x3810000000000000,float 0.0>,<2 x float> <float 0.5,float 1.0>,i32 1,i32 2,i32 1',
     (0x00400000,0,0,0)),
    ('vector.partial.reduce.fadd',
     '<1 x float> <float 0x3810000020000000>,<2 x float> <float 0xB810000000000000,float 0x36A0000000000000>',
     (2,0,0,0)),
])
def test_dynamic_x86_vector_dot_products_and_partial_sums_apply_modes_at_each_step(op,operation,expected):
    if op=='matrix.multiply':
        name = 'llvm.matrix.multiply.v1f32.v2f32.v2f32'
        signature = '<2 x float>,<2 x float>,i32,i32,i32'
    else:
        name = 'llvm.vector.partial.reduce.fadd.v1f32.v2f32'
        signature = '<1 x float>,<2 x float>'
    source = GNU_X86 + MXCSR + f'''
    declare <1 x float> @{name}({signature})
    define i32 @compute(i32 %mode) {DYNAMIC} {{
      {LOAD_MODE}
      %result = call <1 x float> @{name}({operation})
      %first = extractelement <1 x float> %result,i32 0
      %bits = bitcast float %first to i32
      ret i32 %bits
    }}'''
    program = compile_ir(bitcode(source),optimize=True)
    for mode,value in zip(MODES,expected):
        assert evaluate(program,(mode,)) == ((value,),set())


@pytest.mark.parametrize('op,operand,results', [
    ('fadd','0.0',((1,2),(0,0),(0,50),(0,0))),
    ('fsub','0.0',((1,2),(0,0),(0,50),(0,0))),
    ('fmin','1.0',((1,2),(0,0),(1,2),(0,0))),
    ('fmax','-1.0',((1,2),(0,0),(1,2),(0,0))),
    ('fminimumnum','1.0',((1,2),(0,0),(1,2),(0,0))),
    ('fmaximumnum','-1.0',((1,2),(0,0),(1,2),(0,0))),
])
def test_dynamic_x86_strict_atomic_rmw_preserves_old_value_and_reports_flags(op,operand,results):
    source = GNU_X86 + MXCSR + f'''
    define {{i32,i32,i32}} @compute(i32 %mode) strictfp {DYNAMIC} {{
      {LOAD_MODE}
      %memory = alloca i32,align 4
      store i32 1,ptr %memory,align 4
      %before = atomicrmw {op} ptr %memory,float {operand} seq_cst,align 4
      %old = bitcast float %before to i32
      %updated = load atomic i32,ptr %memory seq_cst,align 4
      call void @llvm.x86.sse.stmxcsr(ptr %slot)
      %status = load i32,ptr %slot,align 4
      %r0 = insertvalue {{i32,i32,i32}} poison,i32 %old,0
      %r1 = insertvalue {{i32,i32,i32}} %r0,i32 %updated,1
      %r = insertvalue {{i32,i32,i32}} %r1,i32 %status,2
      ret {{i32,i32,i32}} %r
    }}'''
    imported = source if op.endswith('num') else bitcode(source)
    program = compile_ir(imported,optimize=True,pointer_model='virtual')
    for mode,(updated,flags) in zip(MODES,results):
        assert evaluate(program,(mode,)) == ((1,updated,mode|flags),set())


@pytest.mark.parametrize('op', ['fptosi','fptoui','lrint','llrint'])
def test_dynamic_x86_vp_integer_conversion_drops_only_daz_flushed_origins(op):
    name = f'llvm.vp.{op}.v2i64.v2f32'
    source = GNU_X86 + MXCSR + f'''
    declare <2 x i64> @{name}(<2 x float>,<2 x i1>,i32)
    define i32 @compute(i32 %mode,i32 %word,i32 %evl) {DYNAMIC} {{
      %base = alloca i32
      store i32 %word,ptr %base
      {LOAD_MODE}
      %raw = ptrtoint ptr %base to i32
      %nonzero = or i32 %raw,1
      %input = bitcast i32 %nonzero to float
      %values = insertelement <2 x float> poison,float %input,i32 0
      %converted = call <2 x i64> @{name}(<2 x float> %values,<2 x i1> <i1 true,i1 false>,i32 %evl)
      %lane = extractelement <2 x i64> %converted,i32 0
      %frozen = freeze i64 %lane
      %address = add i64 %frozen,4294967296
      %pointer = inttoptr i64 %address to ptr
      %result = load i32,ptr %pointer
      ret i32 %result
    }}'''
    program = compile_ir(bitcode(source),pointer_model='virtual',optimize=True)
    assert evaluate(program,(0x9f80,42,1)) == ((42,),set())
    assert evaluate(program,(0x9fc0,42,1))[1] == {'trap.invalid_memory'}
    assert evaluate(program,(0x9f80,42,0))[1] == {'trap.invalid_memory'}
