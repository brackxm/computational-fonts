# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Precision casts between PowerPC double-double and LLVM's smaller formats."""

import pytest

from test_llvm import HERE, compile_ir, evaluate, font
from test_ppc_double_compare import HALF_ULP, INF, ONE, QNAN, SIGN, SNAN, words
from test_x87_arithmetic import MODES


EXAMPLE = HERE/'examples'/'ppc-double-convert.bc'
MIDPOINT = ONE|(1<<28)
X87_INTEGER = 1<<63
X87_SIGN = 1<<79
X87_BIAS = 16383
X87_INFINITY = (0x7fff<<64)|X87_INTEGER
X87_QNAN = X87_INFINITY|(1<<62)


def x87_normal(exponent,fraction=0):
    return ((X87_BIAS+exponent)<<64)|X87_INTEGER|fraction


def x87_words(value):
    return value&((1<<64)-1),value>>64


EXTENSIONS = (
    (0,(0,0)),(X87_SIGN,(SIGN,0)),(1,(0,0)),(x87_normal(0),(ONE,0)),
    (x87_normal(0,1),(ONE,0x3c00000000000000)),
    (x87_normal(0,1024),(ONE,HALF_ULP)),
    (x87_normal(0,1025),(ONE|1,0xbc9ff80000000000)),
    (x87_normal(-1075),(0,0)),(x87_normal(-1075,1),(1,0)),
    (X87_SIGN|x87_normal(-1075,1),(SIGN|1,0)),
    (x87_normal(-1011,1),(0x00c0000000000000,1)),
    (x87_normal(1024),(INF,0)),(X87_SIGN|X87_INFINITY,(SIGN|INF,0)),
    (X87_INFINITY|1,(QNAN,0)),
)
NARROWINGS = (
    ((ONE,HALF_ULP),(0x3f800000,ONE,x87_normal(0))),
    ((MIDPOINT,1),(0x3f800000,MIDPOINT,x87_normal(0,1<<39))),
    ((SIGN,SNAN),(0x80000000,SIGN,X87_SIGN)),
    ((INF,SIGN|ONE),(0x7f800000,INF,X87_INFINITY)),
    ((SNAN,ONE),(0x7fc00000,QNAN,X87_QNAN)),
    ((1,0),(0,1,x87_normal(-1074))),
)


def test_ppc_double_x87_extension_shapes(tmp_path):
    with font(tmp_path,EXAMPLE,function='extend_x87',optimize=True) as machine:
        for raw,expected in EXTENSIONS:
            assert machine.invoke(*x87_words(raw))==words(expected,'E'),hex(raw)


def test_ppc_double_narrowing_shapes(tmp_path):
    with font(tmp_path,EXAMPLE.with_suffix('.ll'),function='narrow',optimize=True) as machine:
        for raw,(single,double,extended) in NARROWINGS:
            assert machine.invoke(*words(raw,'E'))==(single,double,*x87_words(extended))


def test_ppc_double_casts_apply_ninf_to_the_result_and_keep_signed_zero():
    source = EXAMPLE.with_suffix('.ll').read_text().replace('fpext x86_fp80','fpext ninf x86_fp80')
    program = compile_ir(source,function='extend_x87')
    assert evaluate(program,x87_words(x87_normal(1024)))[1]=={'trap.poison_result'}
    assert evaluate(program,x87_words(X87_SIGN))==(words((SIGN,0),'E'),set())
    source = source.replace('fptrunc ppc_fp128','fptrunc nsz ppc_fp128')
    program = compile_ir(source,function='narrow')
    assert evaluate(program,words((SIGN,0),'E'))==((0x80000000,SIGN,*x87_words(X87_SIGN)),set())


@pytest.mark.parametrize('kind,width,bits',[
    ('half',16,0x3c00),('bfloat',16,0x3f80),('float',32,0x3f800000),('double',64,ONE),
])
def test_exact_ppc_double_widening_and_high_component_narrowing(kind,width,bits):
    source = f'''
    define {{i128,i{width}}} @compute(i{width} %raw,i128 %pair) {{
      %x = bitcast i{width} %raw to {kind}
      %a = fpext {kind} %x to ppc_fp128
      %a_bits = bitcast ppc_fp128 %a to i128
      %y = bitcast i128 %pair to ppc_fp128
      %b = fptrunc ppc_fp128 %y to {kind}
      %b_bits = bitcast {kind} %b to i{width}
      %first = insertvalue {{i128,i{width}}} poison,i128 %a_bits,0
      %result = insertvalue {{i128,i{width}}} %first,i{width} %b_bits,1
      ret {{i128,i{width}}} %result
    }}'''
    program = compile_ir(source)
    for sign in (0,1):
        high = ONE|(SIGN if sign else 0)
        payload = bits|(sign<<(width-1))
        assert evaluate(program,(payload,*words((high,SNAN))))==((*words((high,0)),payload),set())


@pytest.mark.parametrize('mode',MODES)
@pytest.mark.parametrize('constrained',[False,True])
def test_ppc_double_explicit_narrowing_uses_the_selected_rounding_mode(mode,constrained):
    name = 'llvm.experimental.constrained.fptrunc.f32.ppcf128' if constrained else 'llvm.fptrunc.round.f32.ppcf128'
    strict = 'strictfp' if constrained else ''
    exception_type = ',metadata' if constrained else ''
    behavior = ',metadata !"fpexcept.ignore"' if constrained else ''
    program = compile_ir(f'''
    declare float @{name}(ppc_fp128,metadata{exception_type})
    define i32 @compute(i128 %raw) {strict} {{
      %value = bitcast i128 %raw to ppc_fp128
      %narrow = call float @{name}(ppc_fp128 %value,metadata !"round.{mode}"{behavior}) {strict}
      %bits = bitcast float %narrow to i32
      ret i32 %bits
    }}''')
    for sign in (0,SIGN):
        away = mode==('downward' if sign else 'upward') or mode=='tonearestaway'
        expected = (sign>>32)|(0x3f800000+int(away))
        for low in (0,1,SIGN|1):
            assert evaluate(program,words((sign|MIDPOINT,low)))==((expected,),set())


@pytest.mark.parametrize('behavior',['strict','ignore'])
def test_constrained_ppc_double_x87_extension_observes_range_and_invalid(behavior):
    program = compile_ir(f'''
    target triple = "x86_64-unknown-linux-gnu"
    declare ppc_fp128 @llvm.experimental.constrained.fpext.ppcf128.f80(x86_fp80,metadata)
    declare i32 @fetestexcept(i32)
    define {{i128,i32}} @compute(i80 %raw) strictfp {{
      %value = bitcast i80 %raw to x86_fp80
      %extended = call ppc_fp128 @llvm.experimental.constrained.fpext.ppcf128.f80(
          x86_fp80 %value, metadata !"fpexcept.{behavior}") strictfp
      %bits = bitcast ppc_fp128 %extended to i128
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {{i128,i32}} poison,i128 %bits,0
      %result = insertvalue {{i128,i32}} %first,i32 %flags,1
      ret {{i128,i32}} %result
    }}''')
    cases = ((x87_normal(0,1),(ONE,0x3c00000000000000),0), (x87_normal(-1074),(1,0),0),
             (x87_normal(-1075),(0,0),0x30),(x87_normal(1024),(INF,0),0x28),
             (X87_INFINITY|1,(QNAN,0),1),(X87_INFINITY,(INF,0),0))
    for raw,expected,flags in cases:
        assert evaluate(program,x87_words(raw))==((*words(expected),flags if behavior=='strict' else 0),set())


def test_constrained_ppc_double_narrowing_uses_dynamic_rounding_and_flags():
    program = compile_ir('''
    target triple = "x86_64-unknown-linux-gnu"
    declare void @llvm.set.rounding(i32)
    declare float @llvm.experimental.constrained.fptrunc.f32.ppcf128(ppc_fp128,metadata,metadata)
    declare i32 @fetestexcept(i32)
    define {i32,i32} @compute(i128 %raw,i32 %mode) strictfp {
      call void @llvm.set.rounding(i32 %mode) strictfp
      %value = bitcast i128 %raw to ppc_fp128
      %exact = call float @llvm.experimental.constrained.fptrunc.f32.ppcf128(ppc_fp128 %value,
          metadata !"round.dynamic",metadata !"fpexcept.strict") strictfp
      %bits = bitcast float %exact to i32
      %flags = call i32 @fetestexcept(i32 -1)
      %first = insertvalue {i32,i32} poison,i32 %bits,0
      %result = insertvalue {i32,i32} %first,i32 %flags,1
      ret {i32,i32} %result
    }''')
    for mode,expected in ((0,0x3f800000),(1,0x3f800000),(2,0x3f800001),(3,0x3f800000),(4,0x3f800001)):
        assert evaluate(program,(*words((MIDPOINT,0)),mode))==((expected,0x20),set())
    assert evaluate(program,(*words((ONE,SNAN)),2))==((0x3f800000,0),set())
    assert evaluate(program,(*words((SNAN,0)),2))==((0x7fc00000,1),set())


def test_ppc_double_conversion_respects_input_and_output_denormal_modes():
    program = compile_ir('''
    define {i128,i64} @compute(i64 %raw,i128 %pair) "denormal-fp-math"="preserve-sign,ieee" {
      %value = bitcast i64 %raw to double
      %wide = fpext double %value to ppc_fp128
      %a = bitcast ppc_fp128 %wide to i128
      %source = bitcast i128 %pair to ppc_fp128
      %narrow = fptrunc ppc_fp128 %source to double
      %b = bitcast double %narrow to i64
      %first = insertvalue {i128,i64} poison,i128 %a,0
      %result = insertvalue {i128,i64} %first,i64 %b,1
      ret {i128,i64} %result
    }''')
    assert evaluate(program,(SIGN|1,*words((SIGN|1,0))))==((*words((SIGN,0)),SIGN),set())
    source = EXAMPLE.with_suffix('.ll').read_text().replace(
        '@narrow(i128 %raw) {','@narrow(i128 %raw) "denormal-fp-math"="ieee,positive-zero" {')
    program = compile_ir(source,function='narrow')
    assert evaluate(program,words((SIGN|ONE,SIGN|1),'E'))==((0,0,0,0),set())


@pytest.mark.parametrize('scalable',[False,True])
def test_ppc_double_vp_precision_casts_preserve_mask_and_length(scalable):
    shape,count,attrs = ('nxv1','vscale x 1','vscale_range(2,2)') if scalable else ('v2','2','')
    wide,narrow,mask = (f'<{count} x {typ}>' for typ in ('ppc_fp128','float','i1'))
    extend = f'@llvm.vp.fpext.{shape}ppcf128.{shape}f32'
    truncate = f'@llvm.vp.fptrunc.{shape}f32.{shape}ppcf128'
    program = compile_ir(f'''
    declare {wide} {extend}({narrow},{mask},i32)
    declare {narrow} {truncate}({wide},{mask},i32)
    define i32 @compute(i32 %raw,i1 %enabled,i32 %evl) {attrs} {{
      %value = bitcast i32 %raw to float
      %input = insertelement {narrow} poison,float %value,i32 1
      %mask = insertelement {mask} zeroinitializer,i1 %enabled,i32 1
      %a = call {wide} {extend}({narrow} %input,{mask} %mask,i32 %evl)
      %b = call {narrow} {truncate}({wide} %a,{mask} %mask,i32 %evl)
      %lane = extractelement {narrow} %b,i32 1
      %r = bitcast float %lane to i32
      ret i32 %r
    }}''')
    assert evaluate(program,(0x80000001,1,2))==((0x80000001,),set())
    assert evaluate(program,(0x3f800000,1,1))[1]=={'trap.poison_result'}
    assert evaluate(program,(0x3f800000,0,2))[1]=={'trap.poison_result'}
