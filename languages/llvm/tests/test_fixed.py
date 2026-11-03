# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Scaled integer circuits, native LLVM and Clang fixed-point C execution."""
import ctypes
import itertools
import random
import shutil
import subprocess

import pytest

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_vectors import native_vector
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit

OPS=[s+op+'.fix'+sat for s in ['s','u'] for op in ['mul','div'] for sat in ['', '.sat']]


def source(op,width=8,scale=3,lanes=None):
    t=f'i{width}' if lanes is None else f'<{lanes} x i{width}>'
    suffix=f'i{width}' if lanes is None else f'v{lanes}i{width}'
    return f'''declare {t} @llvm.{op}.{suffix}({t},{t},i32)
define {t} @compute({t} %a,{t} %b){{%r=call {t} @llvm.{op}.{suffix}({t} %a,{t} %b,i32 {scale})
ret {t} %r}}'''


def arithmetic(op,a,b,width,scale):
    signed=op[0]=='s';mask=(1<<width)-1
    if signed:
        a=a-(1<<width) if a>>(width-1) else a
        b=b-(1<<width) if b>>(width-1) else b
    if 'div' in op and b==0: return None
    numerator,denominator=(a*b,1<<scale) if 'mul' in op else (a*(1<<scale),b)
    floor=numerator//denominator
    ceil=-((-numerator)//denominator)
    chosen=floor if 'mul' in op else (abs(numerator)//abs(denominator))*(-1 if numerator*denominator<0 else 1)
    low,high=(-(1<<(width-1)),(1<<(width-1))-1) if signed else (0,mask)
    sat='.sat' in op
    clamp=lambda x:max(low,min(high,x)) if sat else x
    # Both adjacent rounding choices must fit before invoking an unsaturated
    # native operation. Inexact overflow-boundary cases have no native oracle.
    native_safe=sat or (low<=floor<=high and low<=ceil<=high)
    return clamp(chosen)&mask,{clamp(x)&mask for x in (floor,ceil)},native_safe,sat or low<=chosen<=high


@pytest.mark.parametrize('op',OPS)
@pytest.mark.parametrize('scale',[0,1,2])
@pytest.mark.parametrize('binary',[False,True])
def test_exhaustive_i3_fixed_native_and_harfbuzz(op,scale,binary,tmp_path):
    text=source(op,3,scale)
    with native_vector(tmp_path,text) as native,font(tmp_path,bitcode(text) if binary else text,function='compute') as machine:
        assert machine.manifest['fixed_point_model']=='scaled-integer-v1'
        for a,b in itertools.product(range(8),repeat=2):
            model=arithmetic(op,a,b,3,scale)
            if model is None:
                with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(a,b)
                continue
            chosen,allowed,native_safe,defined=model
            if not defined:
                with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(a,b)
            else: assert machine.invoke(a,b)==chosen
            if native_safe:
                result=native(a,b)
                assert result in allowed
                if len(allowed)==1: assert result==chosen


@pytest.mark.parametrize('op',OPS)
@pytest.mark.parametrize('width',[8,16,32,64])
def test_random_fixed_native_widths(op,width,tmp_path):
    scale=width//2;text=source(op,width,scale);rng=random.Random(131)
    boundary=[0,1,(1<<(width-1))-1,1<<(width-1),(1<<width)-1]
    pairs=list(itertools.product(boundary,repeat=2))+[(rng.getrandbits(width),rng.getrandbits(width)) for _ in range(10)]
    for _ in range(32):
        # Broad random operands otherwise almost always overflow unsaturated
        # multiplication. These independent pairs guarantee native-safe ranges.
        a=rng.getrandbits(width-2 if op[0]=='s' else width)
        b=rng.getrandbits(scale)
        if 'div' in op: b+=1<<scale
        if op[0]=='s':
            if rng.getrandbits(1): a=-a
            if rng.getrandbits(1): b=-b
        pairs.append((a&((1<<width)-1),b&((1<<width)-1)))
    program=compile_ir(text,function='compute')
    with native_vector(tmp_path,text) as native,font(tmp_path,text,function='compute') as machine:
        for a,b in pairs:
            model=arithmetic(op,a,b,width,scale)
            if model is None: continue
            chosen,allowed,native_safe,defined=model
            result,flags=evaluate(program,[a,b])
            if defined: assert result==(chosen,) and not flags
            else: assert 'trap.undefined_behavior' in flags
            if width<=16 or (a,b) in [(0,1),((1<<width)-1,1),((1<<width)-1,(1<<width)-1)]:
                if defined: assert machine.invoke(a,b)==chosen
                else:
                    with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(a,b)
            if native_safe: assert native(a,b) in allowed


@pytest.mark.parametrize('op',OPS)
@pytest.mark.parametrize('width',[1,7])
def test_fixed_endpoint_scales_and_one_bit_native(op,width,tmp_path):
    scale=width-int(op[0]=='s');text=source(op,width,scale)
    pairs=itertools.product(range(1<<width),repeat=2) if width==1 else [(a,b) for a in [0,1,63,64,127] for b in [0,1,63,64,127]]
    with native_vector(tmp_path,text) as native,font(tmp_path,text,function='compute') as machine:
        for a,b in pairs:
            model=arithmetic(op,a,b,width,scale)
            if model is None: continue
            chosen,allowed,native_safe,defined=model
            if defined: assert machine.invoke(a,b)==chosen
            else:
                with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(a,b)
            if native_safe: assert native(a,b) in allowed


@pytest.mark.parametrize('op',OPS)
@pytest.mark.parametrize('optimize',[False,True])
def test_fixed_vector_native_and_lane_poison(op,optimize,tmp_path):
    text=source(op,8,3,lanes=4)
    with native_vector(tmp_path,text) as native,font(tmp_path,text,function='compute',optimize=optimize) as machine:
        values=([8,16,24,32],[8,8,8,8])
        args=values[0]+values[1]
        assert machine.invoke(*args)==native(*args)
    # A frozen poison lane must not taint the three independently defined lanes.
    poisoned=text.replace('(<4 x i8> %a,<4 x i8> %b,i32 3)',
                            '(<4 x i8> <i8 poison,i8 8,i8 16,i8 24>,<4 x i8> <i8 8,i8 8,i8 8,i8 8>,i32 3)')
    poisoned=poisoned.replace('ret <4 x i8> %r','%f=freeze <4 x i8> %r\nret <4 x i8> %f')
    with font(tmp_path,poisoned,function='compute',optimize=optimize) as machine:
        assert machine.invoke(*args)[1:]==(8,16,24)


@pytest.mark.parametrize('op',OPS)
@pytest.mark.parametrize('optimize',[False,True])
def test_fixed_invalid_arithmetic_is_predicated(op,optimize,tmp_path):
    text=source(op).replace('{%r=','{entry: br i1 %run,label %yes,label %done\nyes: %r=')
    text=text.replace('i8 %b){','i8 %b,i1 %run){').replace('ret i8 %r}',
        'br label %done\ndone: %out=phi i8 [%r,%yes],[7,%entry]\nret i8 %out}')
    with font(tmp_path,text,function='compute',optimize=optimize) as machine:
        assert machine.invoke(127,0,0)==7
        if 'div' in op:
            with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(127,0,1)
        elif '.sat' not in op:
            with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(127,127,1)


@pytest.mark.parametrize('op',OPS)
@pytest.mark.parametrize('optimize',[False,True])
def test_fixed_scalar_poison_and_freeze(op,optimize,tmp_path):
    text=source(op).replace('i8 %a,i8 %b,i32 3)','i8 poison,i8 8,i32 3)')
    with font(tmp_path,text,function='compute',optimize=optimize) as machine:
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(0,0)
    text=text.replace('ret i8 %r','%f=freeze i8 %r\nret i8 %f')
    with font(tmp_path,text,function='compute',optimize=optimize) as machine: machine.invoke(0,0)


@pytest.mark.parametrize('scale',['-1','9','%scale','poison'])
@pytest.mark.parametrize('optimize',[False,True])
def test_invalid_fixed_scale_rejected_before_optimization(scale,optimize):
    text=source('umul.fix',8,scale).replace('i8 %b){','i8 %b,i32 %scale){')
    with pytest.raises(LLVMError): compile_ir(text,function='compute',optimize=optimize)


@pytest.mark.parametrize('op',OPS)
def test_fixed_i128_specialized_arithmetic_native(op,tmp_path):
    # LLVM 20 ARM aborts while legalizing fixed-point i128 division. Use an
    # independent native integer widening reference whose numerator fits i128.
    division='div' in op;scale=31 if division else 7
    signed=op[0]=='s';cast='sext' if signed else 'zext'
    text=f'''declare i128 @llvm.{op}.i128(i128,i128,i32)
define i128 @compute(i64 %a){{%x={cast} i64 %a to i128
%r=call i128 @llvm.{op}.i128(i128 %x,i128 13,i32 {scale})
ret i128 %r}}'''
    # Inputs occupy only 64 bits, so neither reference operation can overflow.
    operation=(f'%scaled=mul i128 %x,{1<<scale}\n%r={"sdiv" if signed else "udiv"} i128 %scaled,13'
               if division else f'%product=mul i128 %x,13\n%r={"ashr" if signed else "lshr"} i128 %product,{scale}')
    reference=text.replace(f'%r=call i128 @llvm.{op}.i128(i128 %x,i128 13,i32 {scale})',operation)
    with native_vector(tmp_path,reference) as native,font(tmp_path,text,function='compute') as machine:
        for a in [0,1,7,(1<<63)-1,1<<63,(1<<64)-1]: assert machine.invoke(a)==native(a)


@pytest.mark.parametrize('op',OPS)
@pytest.mark.parametrize('width',[33,65])
def test_fixed_odd_wide_specialized_native(op,width,tmp_path):
    signed=op[0]=='s';cast='sext' if signed else 'zext'
    text=f'''declare i{width} @llvm.{op}.i{width}(i{width},i{width},i32)
define i{width} @compute(i16 %a){{%x={cast} i16 %a to i{width}
%r=call i{width} @llvm.{op}.i{width}(i{width} %x,i{width} 13,i32 7)
ret i{width} %r}}'''
    # The scaled numerator and product fit the narrow native result type.
    operation=(f'%scaled=mul i{width} %x,128\n%r={"sdiv" if signed else "udiv"} i{width} %scaled,13'
               if 'div' in op else f'%product=mul i{width} %x,13\n%r={"ashr" if signed else "lshr"} i{width} %product,7')
    reference=text.replace(f'%r=call i{width} @llvm.{op}.i{width}(i{width} %x,i{width} 13,i32 7)',operation)
    with native_vector(tmp_path,reference) as native,font(tmp_path,text,function='compute') as machine:
        for a in [0,1,7,0x7fff,0x8000,0xffff]: assert machine.invoke(a)==native(a)


@pytest.mark.parametrize('op',OPS)
def test_fully_dynamic_fixed_i128_has_explicit_gate_limit(op):
    with pytest.raises(ResourceLimit,match='max_gates'): compile_ir(source(op,128,64),function='compute',limits=Limits(max_gates=32000))


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_clang_fixed_point_c_native(level,binary,optimize,tmp_path):
    compiler=shutil.which('clang')
    if not compiler: pytest.skip('Clang unavailable')
    base=[compiler,'-ffixed-point',f'-O{level}',str(HERE/'examples/fixed.c')]
    library=tmp_path/'fixed.dylib';path=tmp_path/('fixed.bc' if binary else 'fixed.ll')
    subprocess.run(base+['-shared','-fPIC','-o',str(library)],check=True,capture_output=True)
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    native=ctypes.CDLL(str(library));rng=random.Random(137)
    entries=[('fixed_mul','smul.fix',16,7),('fixed_div','sdiv.fix',16,7),
             ('fixed_sat_mul','smul.fix.sat',16,7),('fixed_sat_div','sdiv.fix.sat',16,7),
             ('fixed_unsigned_mul','umul.fix',16,8),('fixed_unsigned_div','udiv.fix',16,8),
             ('fixed_unsigned_sat_mul','umul.fix.sat',16,8),('fixed_unsigned_sat_div','udiv.fix.sat',16,8),
             ('fixed_fraction_mul','smul.fix',8,7),('fixed_unsigned_fraction_mul','umul.fix',8,8)]
    for name,op,width,scale in entries:
        f=getattr(native,name);t=ctypes.c_uint16 if width==16 else ctypes.c_uint8;f.argtypes=[t,t];f.restype=t
        with font(tmp_path,path,function=name,optimize=optimize,limits=Limits(max_steps=32)) as machine:
            pairs=[(0,1),(1,1),((1<<width)-1,1),(1<<(width-1),1)]+[(rng.getrandbits(width),rng.getrandbits(width)) for _ in range(8)]
            for a,b in pairs:
                model=arithmetic(op,a,b,width,scale)
                if model is None: continue
                chosen,allowed,native_safe,defined=model
                if defined: assert machine.invoke(a,b)==chosen,(name,a,b)
                if native_safe: assert f(a,b) in allowed,(name,a,b,f(a,b),allowed)


@pytest.mark.parametrize('file,name',[
    ('clang-fixed.bc','clang_fixed_mul'),('clang-fixed.bc','clang_fixed_div'),
    ('clang-fixed.bc','clang_fixed_sat_mul'),('clang-fixed.bc','clang_fixed_sat_div'),
    ('clang-fixed.bc','clang_fixed_fraction_mul'),('clang-fixed.bc','clang_fixed_unsigned_fraction_mul'),
    ('fixed.bc','fixed_vector'),('fixed.bc','fixed_wide_div'),
])
def test_bundled_fixed_bitcode_reproduces_text_fonts(file,name,tmp_path):
    import json
    bundled=HERE/'fonts'/(name+'.ttf');manifest=json.loads(bundled.with_suffix('.json').read_text())
    with font(tmp_path,HERE/'examples'/file,function=manifest['function'],limits=Limits(max_steps=32)) as machine:
        assert (tmp_path/'test.ttf').read_bytes()==bundled.read_bytes()
        assert machine.manifest['fixed_point_model']=='scaled-integer-v1'
