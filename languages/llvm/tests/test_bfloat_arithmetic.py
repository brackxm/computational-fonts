# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Ordinary, constrained, and vector-predicated LLVM bfloat arithmetic."""

import pytest

from test_llvm import HERE, WasmTrap, compile_ir, evaluate, font


@pytest.mark.parametrize('extension',['ll','bc'])
def test_bfloat_arithmetic_text_and_native_bitcode(tmp_path,extension):
    source = HERE/'examples'/f'bfloat-arithmetic.{extension}'
    with font(tmp_path,source,function='compute',optimize=True) as machine:
        assert machine.invoke(0x4000,0x4040,0xbf80)==(0x40a0,0x3fb5,0x40a0)
        # (1+1/128)*(1-1/128)-1 retains the exact product's low bits.
        assert machine.invoke(0x3f81,0x3f7e,0xbf80)==(0x4000,0x3f80,0xb880)
    with font(tmp_path,source,function='divide_down') as machine:
        assert machine.invoke(0x3f80,0x4040)==0x3eaa
        assert machine.invoke(0xbf80,0x4040)==0xbeab
    with font(tmp_path,source,function='predicated') as machine:
        assert machine.invoke(0x4000,0x3f80,0x4000,0x4110,1,1,2,0)==0x4000
        assert machine.invoke(0x4000,0x3f80,0x4000,0x4110,1,1,2,1)==0x4040
        for controls in ((1,0,2,1),(1,1,1,1)):
            with pytest.raises(WasmTrap,match='poison_result'):
                machine.invoke(0x4000,0x3f80,0x4000,0x4110,*controls)
    with font(tmp_path,source,function='atomic_update') as machine:
        assert machine.invoke(0x3b80,0x3f80)==(0x3f80,0x3f80,0)
        assert machine.invoke(0x3b81,0x3f80)==(0x3f80,0x3f81,0x3c00)


def arithmetic_ir(operation, *, rounding=None, exceptions='ignore', attributes='', report_status=False):
    arity = 1 if operation=='sqrt' else 3 if operation in ('fma','fmuladd') else 2
    inputs = ', '.join(f'i16 %in{i}' for i in range(arity))
    operands = [f'%x{i}' for i in range(arity)]
    casts = '\n'.join(f'{operand} = bitcast i16 %in{i} to bfloat' for i,operand in enumerate(operands))
    declarations = []
    if rounding is not None or operation in ('sqrt','fma','fmuladd'):
        namespace = 'llvm.' if rounding is None else 'llvm.experimental.constrained.'
        name = f'{namespace}{operation}.bf16'
        args = [f'bfloat {operand}' for operand in operands]
        parameter_types = ['bfloat']*arity
        if rounding is not None:
            attributes = 'strictfp '+attributes
            parameter_types += ['metadata','metadata']
            args += [f'metadata !"round.{rounding}"',f'metadata !"fpexcept.{exceptions}"']
        declarations.append(f'declare bfloat @{name}({", ".join(parameter_types)})')
        instruction = f'call bfloat @{name}({", ".join(args)})'
    else:
        instruction = f'{operation} bfloat '+', '.join(operands)
    if report_status:
        prefix = 'target triple = "x86_64-unknown-linux-gnu"\ndeclare i32 @fetestexcept(i32)\n'
        result_type = '{i16, i32}'
        tail = f'''
        %flags = call i32 @fetestexcept(i32 -1)
        %a = insertvalue {result_type} poison, i16 %bits, 0
        %out = insertvalue {result_type} %a, i32 %flags, 1
        ret {result_type} %out'''
    else:
        prefix,result_type,tail = '', 'i16', 'ret i16 %bits'
    return prefix+'\n'.join(declarations)+f'''
    define {result_type} @compute({inputs}) {attributes} {{
      {casts}
      %value = {instruction}
      %bits = bitcast bfloat %value to i16
      {tail}
    }}'''


@pytest.mark.parametrize('op,cases',[
    ('fadd', [((0x007f,1),0x0080), ((0x7f7f,0x7f7f),0x7f80), ((0x8000,0),0), ((0x7f81,1),0x7fc0)]),
    ('fsub', [((0x0080,0x007f),1), ((0x8000,0),0x8000), ((0x7f80,0x7f80),0x7fc0)]),
    ('fmul', [((0x0080,0x3f00),0x0040), ((0x8001,0x3f00),0x8000), ((0,0x7f80),0x7fc0)]),
    ('fdiv', [((0x0080,0x4000),0x0040), ((0,0),0x7fc0), ((0xbf80,0),0xff80)]),
    ('frem', [((3,2),1), ((0xc0b0,0x4000),0xbfc0), ((0x7f7f,0x4040),0), ((0xbf80,0),0x7fc0)]),
    ('sqrt', [((1,),0x1e35), ((0x8000,),0x8000), ((0xbf80,),0x7fc0), ((0x7f80,),0x7f80)]),
    ('fma', [((0x3f81,0x3f7e,0xbf80),0xb880), ((0x7f7f,0x4000,0xff7f),0x7f7f)]),
    ('fmuladd', [((0x3f81,0x3f7e,0xbf80),0xb880), ((0,0x7f80,0),0x7fc0)]),
])
def test_bfloat_arithmetic_range_and_special_values(op,cases):
    program = compile_ir(arithmetic_ir(op))
    for values,expected in cases:
        assert evaluate(program,values)==((expected,),set())


@pytest.mark.parametrize('op,operands,lower,upper,nearest_upper,tie',[
    ('fadd',(0x3f80,0x3b80),0x3f80,0x3f81,False,True),
    ('fsub',(0x3f80,0xbb80),0x3f80,0x3f81,False,True),
    ('fmul',(0x3fc0,0x3f83),0x3fc4,0x3fc5,False,True),
    ('fdiv',(0x3f80,0x4040),0x3eaa,0x3eab,True,False),
    ('sqrt',(0x4000,),0x3fb5,0x3fb6,False,False),
    ('fma',(0x3f80,0x3f80,0x3b80),0x3f80,0x3f81,False,True),
    ('fmuladd',(0x3f80,0x3f80,0x3b80),0x3f80,0x3f81,False,True),
])
def test_constrained_bfloat_arithmetic_rounding_modes(op,operands,lower,upper,nearest_upper,tie):
    for mode in ('tonearest','tonearestaway','upward','downward','towardzero'):
        program = compile_ir(arithmetic_ir(op,rounding=mode))
        nearest = mode in ('tonearest','tonearestaway')
        choose_high = mode=='upward' or nearest and (nearest_upper or tie and mode=='tonearestaway')
        assert evaluate(program,operands)==((upper if choose_high else lower,),set())
        if op!='sqrt':
            negative = tuple(n^0x8000 if i==0 or op in ('fadd','fsub') or i==2 else n
                             for i,n in enumerate(operands))
            choose_high = mode=='downward' or nearest and (nearest_upper or tie and mode=='tonearestaway')
            assert evaluate(program,negative)==(((upper if choose_high else lower)|0x8000,),set())


@pytest.mark.parametrize('op,operands,result,flags',[
    ('fadd',(0x7f7f,0x7f7f),0x7f80,40),
    ('fsub',(0x0080,0x007f),1,0),
    ('fmul',(0x8001,0x3f00),0x8000,48),
    ('fdiv',(0x3f80,0),0x7f80,4),
    ('frem',(0xc0b0,0x4000),0xbfc0,0),
    ('frem',(0x3f80,0),0x7fc0,1),
    ('sqrt',(0x7f81,),0x7fc0,1),
    ('sqrt',(0x4000,),0x3fb5,32),
    ('fma',(0x3f81,0x3f7e,0xbf80),0xb880,0),
])
def test_constrained_bfloat_arithmetic_exception_flags(op,operands,result,flags):
    program = compile_ir(arithmetic_ir(op,rounding='tonearest',exceptions='strict',report_status=True))
    assert evaluate(program,operands)==((result,flags),set())


def test_bfloat_arithmetic_denormal_modes_and_fast_math():
    attrs = '"denormal-fp-math"="preserve-sign,ieee" "denormal-fp-math-f32"="ieee"'
    program = compile_ir(arithmetic_ir('fmul',attributes=attrs))
    assert evaluate(program,(0x8080,0x3f00))==((0x8000,),set())
    input_flush = compile_ir(arithmetic_ir('fadd',attributes='"denormal-fp-math"="ieee,positive-zero"'))
    assert evaluate(input_flush,(0x8001,0x8000))==((0,),set())
    ninf = compile_ir(arithmetic_ir('fadd').replace('fadd bfloat','fadd ninf bfloat'))
    assert evaluate(ninf,(0x7c00,0))==((0x7c00,),set())
    assert 'trap.poison_result' in evaluate(ninf,(0x7f7f,0x7f7f))[1]


def test_bfloat_vector_poison_is_lane_local(tmp_path):
    source = '''
    define i16 @compute(i16 %bits, i1 %lane) {
      %value = bitcast i16 %bits to bfloat
      %input = insertelement <2 x bfloat> poison, bfloat %value, i32 0
      %sum = fadd <2 x bfloat> %input, <bfloat 1.0, bfloat 1.0>
      %result = extractelement <2 x bfloat> %sum, i1 %lane
      %out = bitcast bfloat %result to i16
      ret i16 %out
    }'''
    with font(tmp_path,source) as machine:
        assert machine.invoke(0x3f80,0)==0x4000
        with pytest.raises(WasmTrap,match='poison_result'):
            machine.invoke(0x3f80,1)
