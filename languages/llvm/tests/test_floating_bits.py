# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Exact IEEE payload operations behind the existing integer register ABI."""
import ctypes
import json
import random
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_llvm import HERE, font, evaluate
from test_bits_hints import bitcode
from test_vectors import native_vector
from llvmfont import compile_ir, LLVMError
from fontcircuit.runtime import WasmTrap
from build_examples import DEMOS, demo_options


IEEE_FIELDS = {16: (10, 5), 32: (23, 8), 64: (52, 11)}


def ieee_class(bits,width):
    fraction_width,exponent_width=IEEE_FIELDS[width]
    sign=bits>>(width-1)
    fraction=bits&((1<<fraction_width)-1)
    exponent=(bits>>fraction_width)&((1<<exponent_width)-1)
    if exponent==(1<<exponent_width)-1:
        if fraction:return 2 if fraction>>(fraction_width-1) else 1
        return 4 if sign else 512
    if exponent:return 8 if sign else 256
    if fraction:return 16 if sign else 128
    return 32 if sign else 64


def payloads(width):
    f,e=IEEE_FIELDS[width]
    top=((1<<e)-1)<<f
    positive=[0,1,(1<<f)-1,1<<f,(1<<f)+1,top-1,top,top|1,top|(1<<(f-1)),top|(1<<(f-1))|0x42]
    return positive+[x|(1<<(width-1)) for x in positive]


@pytest.mark.parametrize('width',[32,64])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_signs_and_all_ieee_classes_native(width,binary,optimize,tmp_path):
    text=(HERE/'examples/floating-bits.ll').read_text();rng=random.Random(882)
    with native_vector(tmp_path,text,function=f'floating_bits{width}',optimize=optimize) as native,font(tmp_path,bitcode(text) if binary else text,function=f'floating_bits{width}',optimize=optimize) as machine:
        signbit=1<<(width-1)
        for x in payloads(width)+[rng.getrandbits(width) for _ in range(15)]:
            for sign in [0,signbit|1]:
                expected=(x&(signbit-1),(x&(signbit-1))|(sign&signbit),x^signbit,ieee_class(x,width))
                assert machine.invoke(x,sign)==native(x,sign)==expected
        assert machine.manifest['floating_bits_model']=='ieee-binary32-64-integer-entry-v1'
        if optimize:
            assert not machine.manifest['optimized']
            assert machine.manifest['optimization_skipped']['reason']=='floating-bit-operations'


@pytest.mark.parametrize('width',[32,64])
@pytest.mark.parametrize('mask',[0,3,96,144,264,297,516,582,1023])
def test_combined_class_masks_native(width,mask,tmp_path):
    typ='float' if width==32 else 'double'
    text=f'''declare i1 @llvm.is.fpclass.f{width}({typ},i32 immarg)
define i1 @compute(i{width} %bits){{%x=bitcast i{width} %bits to {typ}
%r=call i1 @llvm.is.fpclass.f{width}({typ} %x,i32 {mask})
ret i1 %r}}'''
    with native_vector(tmp_path,text) as native,font(tmp_path,text,function='compute') as machine:
        for x in payloads(width):assert machine.invoke(x)==native(x)==int(bool(ieee_class(x,width)&mask))


@pytest.mark.parametrize('width,lanes,mask,binary', [
    (16, 1, 912, False),
    (16, 3, 19, True),
    (32, 2, 19, False),
    (32, 3, 0, True),
    (64, 1, 19, True),
    (64, 3, 1023, False),
    (64, 16, 912, True),
])
def test_float_bit_intrinsics_match_native_per_lane(width, lanes, mask, binary, tmp_path):
    source = (HERE / 'examples/floating-vector-bits.ll').read_text()
    typ = {16: 'half', 32: 'float', 64: 'double'}[width]
    source = source.replace('v2f32', f'v{lanes}f{width}').replace('<2 x ', f'<{lanes} x ')
    source = source.replace('x i32>', f'x i{width}>').replace('x float>', f'x {typ}>')
    source = source.replace('i32 19)', f'i32 {mask})')
    function = 'floating_vector_bits'
    inputs = payloads(width)
    sign = 1 << (width - 1)
    with native_vector(tmp_path, source, function=function, link_flags=('-lm',)) as native, font(
        tmp_path, bitcode(source) if binary else source, function=function, optimize=binary
    ) as machine:
        for offset in range(len(inputs)):
            magnitudes = tuple(inputs[(offset + lane) % len(inputs)] for lane in range(lanes))
            donors = tuple(inputs[(offset + 7 * lane + 1) % len(inputs)] for lane in range(lanes))
            absolute = tuple(value & (sign - 1) for value in magnitudes)
            signed = tuple(value | (donor & sign) for value, donor in zip(absolute, donors))
            classes = tuple(int(bool(ieee_class(value, width) & mask)) for value in magnitudes)
            args = magnitudes + donors
            assert machine.invoke(*args) == absolute + signed + classes
            native_result = native(*args)
            assert native_result[2 * lanes:] == classes
            for lane, value in enumerate(magnitudes):
                # Targets that promote half sign operations can quiet signaling NaNs.
                if width != 16 or ieee_class(value, width) != 1:
                    assert native_result[lane] == absolute[lane]
                    assert native_result[lanes + lane] == signed[lane]


@pytest.mark.parametrize('operation', ['fneg', 'fabs', 'copysign', 'fpclass'])
@pytest.mark.parametrize('width,typ,one', [(16, 'half', 0x3c00), (32, 'float', 0x3f800000)])
def test_vector_sign_and_classification_keep_poison_in_the_selected_lane(operation, width, typ, one, tmp_path):
    floats = f'<2 x {typ}>'
    suffix = f'v2f{width}'
    sign = 1 << (width - 1)
    if operation == 'fpclass':
        declaration = f'declare <2 x i1> @llvm.is.fpclass.{suffix}({floats}, i32 immarg)'
        instruction = f'call <2 x i1> @llvm.is.fpclass.{suffix}({floats} <{typ} 1.0, {typ} poison>, i32 0)'
        vector, lane, cast, expected = '<2 x i1>', 'i1', 'zext', 0
    else:
        vector, lane, cast = floats, typ, 'bitcast'
        if operation == 'fneg':
            declaration = ''
            instruction = f'fneg {vector} <{typ} 1.0, {typ} poison>'
            expected = sign | one
        elif operation == 'fabs':
            declaration = f'declare {vector} @llvm.fabs.{suffix}({vector})'
            instruction = f'call {vector} @llvm.fabs.{suffix}({vector} <{typ} -1.0, {typ} poison>)'
            expected = one
        else:
            declaration = f'declare {vector} @llvm.copysign.{suffix}({vector}, {vector})'
            instruction = (f'call {vector} @llvm.copysign.{suffix}({vector} <{typ} 1.0, {typ} 1.0>,'
                           f' {vector} <{typ} -0.0, {typ} poison>)')
            expected = sign | one
    source = f'''{declaration}
    define i{width} @compute(i1 %index) {{
        %values = {instruction}
        %selected = extractelement {vector} %values, i1 %index
        %result = {cast} {lane} %selected to i{width}
        ret i{width} %result
    }}'''
    with font(tmp_path, source) as machine:
        assert machine.invoke(0) == expected
        with pytest.raises(WasmTrap, match='poison_result'):
            machine.invoke(1)


def test_vector_copysign_preserves_only_each_magnitude_origin(tmp_path):
    source = '''declare <2 x double> @llvm.copysign.v2f64(<2 x double>, <2 x double>)
    define i32 @compute(i64 %raw, i32 %value, i1 %lane) {
        %p = alloca i32
        store i32 %value, ptr %p
        %address = ptrtoint ptr %p to i64
        %from_pointer = bitcast i64 %address to double
        %from_integer = bitcast i64 %raw to double
        %first = insertelement <2 x double> poison, double %from_pointer, i32 0
        %magnitudes = insertelement <2 x double> %first, double %from_integer, i32 1
        %signs = insertelement <2 x double> zeroinitializer, double %from_pointer, i32 1
        %signed = call <2 x double> @llvm.copysign.v2f64(<2 x double> %magnitudes, <2 x double> %signs)
        %bits = bitcast <2 x double> %signed to <2 x i64>
        %selected = extractelement <2 x i64> %bits, i1 %lane
        %target = inttoptr i64 %selected to ptr
        %result = load i32, ptr %target
        ret i32 %result
    }'''
    with font(tmp_path, source, pointer_model='virtual') as machine:
        assert machine.invoke(1 << 32, 42, 0) == 42
        with pytest.raises(WasmTrap, match='invalid_memory'):
            machine.invoke(1 << 32, 42, 1)


@pytest.mark.parametrize('mode',['ieee','preserve-sign','positive-zero','dynamic'])
def test_classification_ignores_denormal_environment(mode,tmp_path):
    text=f'''declare i1 @llvm.is.fpclass.f64(double,i32 immarg)
define i1 @compute(i64 %bits) "denormal-fp-math"="{mode},{mode}" "denormal-fp-math-f32"="{mode}" {{
%x=bitcast i64 %bits to double
%r=call i1 @llvm.is.fpclass.f64(double %x,i32 144)
ret i1 %r}}'''
    with native_vector(tmp_path,text) as native,font(tmp_path,text,function='compute',optimize=True) as machine:
        for x in payloads(64):assert machine.invoke(x)==native(x)==int(bool(ieee_class(x,64)&144))


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_float_vector_storage_and_reshaping_native(pointer_model,binary,optimize,tmp_path):
    text=(HERE/'examples/floating-bits.ll').read_text()
    with native_vector(tmp_path,text,function='floating_storage') as native,font(tmp_path,bitcode(text) if binary else text,function='floating_storage',pointer_model=pointer_model,optimize=optimize) as machine:
        for x in payloads(64)+[0xff8000017fc00042,0xffffffff00000001]:
            for flip in [0,1]:assert machine.invoke(x,flip)==native(x,flip)==x^(0x8000000080000000 if flip else 0)


@pytest.mark.parametrize('width',[32,64])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_literal_signaling_nan_constants_and_internal_aggregate_calls(width,binary,optimize,tmp_path):
    typ='float' if width==32 else 'double';bits=payloads(width)[-3]  # Negative signaling NaN.
    text=f'''@g=internal constant {{ {typ},i8 }} {{ {typ} bitcast (i{width} {bits} to {typ}),i8 7 }}
define internal {{ {typ},i8 }} @copy({{ {typ},i8 }} %x){{ret {{ {typ},i8 }} %x}}
define i{width} @compute(i1 %choose){{%loaded=load {{ {typ},i8 }},ptr @g
%copy=call {{ {typ},i8 }} @copy({{ {typ},i8 }} %loaded)
%value=extractvalue {{ {typ},i8 }} %copy,0
%selected=select i1 %choose,{typ} %value,{typ} -0.0
%r=bitcast {typ} %selected to i{width}
ret i{width} %r}}'''
    with native_vector(tmp_path,text) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        assert machine.invoke(1)==native(1)==bits
        assert machine.invoke(0)==native(0)==1<<(width-1)


@pytest.mark.parametrize('operation',['fabs','copysign','classify','fneg'])
@pytest.mark.parametrize('freeze',[False,True])
def test_poison_in_selected_path_and_freeze(operation,freeze,tmp_path):
    declarations='declare float @llvm.fabs.f32(float)\ndeclare float @llvm.copysign.f32(float,float)\ndeclare i1 @llvm.is.fpclass.f32(float,i32 immarg)\n'
    if operation=='classify':compute='%test=call i1 @llvm.is.fpclass.f32(float poison,i32 0)\n%value=zext i1 %test to i32'
    else:
        call={'fabs':'call float @llvm.fabs.f32(float poison)',
              'copysign':'call float @llvm.copysign.f32(float 1.0,float poison)',
              'fneg':'fneg float poison'}[operation]
        compute=f'%bits={call}\n%value=bitcast float %bits to i32'
    text=declarations+'define i32 @compute(i1 %run){'+compute+'\n'+('%fixed=freeze i32 %value\n' if freeze else '')+'%r=select i1 %run,i32 '+('%fixed' if freeze else '%value')+',i32 7\nret i32 %r}'
    with font(tmp_path,text,function='compute') as machine:
        assert machine.invoke(0)==7
        if freeze:assert isinstance(machine.invoke(1),int)
        else:
            with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(1)
        assert machine.invoke(0)==7


@pytest.mark.parametrize('contract',['call','declaration'])
def test_retained_noundef_float_contract_is_enforced(contract,tmp_path):
    decl='declare float @llvm.fabs.f32(float'+(' noundef' if contract=='declaration' else '')+')\n'
    call='call float @llvm.fabs.f32(float'+(' noundef' if contract=='call' else '')+' poison)'
    text=decl+'define i32 @compute(i1 %run){br i1 %run,label %use,label %done\nuse:%r='+call+'\nbr label %done\ndone:ret i32 7}'
    with font(tmp_path,text,function='compute') as machine:
        assert machine.invoke(0)==7
        if contract=='call':
            with pytest.raises(WasmTrap,match='undefined_behavior'):machine.invoke(1)
        else:
            # LLVM 20 resets intrinsic declaration attributes during parsing.
            assert machine.invoke(1)==7


@pytest.mark.parametrize('contract,trap', [('', 'poison_result'), ('noundef ', 'undefined_behavior')])
def test_fpclass_propagates_poison_from_the_mask(contract, trap, tmp_path):
    source = f'''declare i1 @llvm.is.fpclass.f32(float, i32 immarg)
    define i1 @compute(i1 %run, i32 %bits) {{
        entry:
            br i1 %run, label %classify, label %skip
        classify:
            %value = bitcast i32 %bits to float
            %match = call {contract}i1 @llvm.is.fpclass.f32(float %value, i32 range(i32 0, 1) 64)
            ret i1 %match
        skip:
            ret i1 false
    }}'''
    if llvm.llvm_version_info >= (21,):
        with pytest.raises(LLVMError, match='immarg value 64 out of range'):
            compile_ir(source)
        return
    with font(tmp_path, source) as machine:
        assert machine.invoke(0, 0) == 0
        with pytest.raises(WasmTrap, match=trap):
            machine.invoke(1, 0)


@pytest.mark.parametrize('operation',['fabs','copysign','fneg'])
def test_magnitude_pointer_authority_survives_float_storage(operation,tmp_path):
    declaration='declare double @llvm.fabs.f64(double)\ndeclare double @llvm.copysign.f64(double,double)\n'
    call={'fabs':'call double @llvm.fabs.f64(double %loaded)',
          'copysign':'call double @llvm.copysign.f64(double %loaded,double 0.0)',
          'fneg':'fneg double %loaded'}[operation]
    text=declaration+'''define i32 @compute(i32 %x){%p=alloca i32
%q=alloca double
store i32 %x,ptr %p
%address=ptrtoint ptr %p to i64
%f=bitcast i64 %address to double
store double %f,ptr %q
%loaded=load double,ptr %q
%changed='''+call+('\n%restored=fneg double %changed' if operation=='fneg' else '')+'\n%bits=bitcast double '+('%restored' if operation=='fneg' else '%changed')+' to i64\n%ptr=inttoptr i64 %bits to ptr\n%r=load i32,ptr %ptr\nret i32 %r}'
    with font(tmp_path,text,function='compute',pointer_model='virtual',optimize=True) as machine:
        for x in [0,42,0xffffffff]:assert machine.invoke(x)==x


@pytest.mark.parametrize('donor',['sign','classify'])
def test_sign_and_predicate_cannot_donate_pointer_authority(donor,tmp_path):
    declaration='declare double @llvm.copysign.f64(double,double)\ndeclare i1 @llvm.is.fpclass.f64(double,i32 immarg)\n'
    compute=('%result=call double @llvm.copysign.f64(double %forged,double %f)\n%bits=bitcast double %result to i64' if donor=='sign' else
             '%test=call i1 @llvm.is.fpclass.f64(double %f,i32 264)\n%extra=zext i1 %test to i64\n%bits=or i64 %raw,%extra')
    text=declaration+'''define i32 @compute(i64 %raw,i32 %x){%p=alloca i32
store i32 %x,ptr %p
%address=ptrtoint ptr %p to i64
%f=bitcast i64 %address to double
%forged=bitcast i64 %raw to double
'''+compute+'\n%ptr=inttoptr i64 %bits to ptr\n%r=load i32,ptr %ptr\nret i32 %r}'
    with font(tmp_path,text,function='compute',pointer_model='virtual',optimize=True) as machine:
        with pytest.raises(WasmTrap,match='invalid_memory'):machine.invoke(1<<32,42)


def test_opaque_pointer_storage_cannot_be_read_as_float(tmp_path):
    text='''define i64 @compute(){%p=alloca ptr
%object=alloca i8
store ptr %object,ptr %p
%f=load double,ptr %p
%r=bitcast double %f to i64
ret i64 %r}'''
    with font(tmp_path,text) as machine:
        with pytest.raises(WasmTrap,match='pointer_as_integer'):machine.invoke()


@pytest.mark.parametrize('invalid',[
    'define float @compute(){ret float 1.0}',
    'define i32 @compute(float %x){%r=bitcast float %x to i32\nret i32 %r}',
    'define {float} @compute(){ret {float} {float 1.0}}',
    'define i64 @compute(i64 %bits){%x=bitcast i64 %bits to double\n%f=frem double 1.0,%x\n%r=bitcast double %f to i64\nret i64 %r}',
    'define i1 @compute(){%r=fcmp oeq ppc_fp128 poison,undef\nret i1 %r}',
    'define i128 @compute(i128 %bits){%x=bitcast i128 %bits to fp128\n%a=frem fp128 2.0,%x\n%r=bitcast fp128 %a to i128\nret i128 %r}',
    'declare <2 x i1> @llvm.is.fpclass.v2ppcf128(<2 x ppc_fp128>,i32 immarg)\ndefine <2 x i1> @compute(){%r=call <2 x i1> @llvm.is.fpclass.v2ppcf128(<2 x ppc_fp128> zeroinitializer,i32 1)\nret <2 x i1> %r}',
    'declare <2 x i1> @llvm.is.fpclass.v2f32(<2 x float>, i32 immarg)\ndefine <2 x i1> @compute(){%r=call <2 x i1> @llvm.is.fpclass.v2f32(<2 x float> zeroinitializer, i32 1024)\nret <2 x i1> %r}',
    'declare i1 @llvm.is.fpclass.f32(float,i32 immarg)\ndefine i1 @compute(i32 %mask){%r=call i1 @llvm.is.fpclass.f32(float 1.0,i32 %mask)\nret i1 %r}',
    'declare i1 @llvm.is.fpclass.f32(float,i32 immarg)\ndefine i1 @compute(){%r=call i1 @llvm.is.fpclass.f32(float 1.0,i32 1024)\nret i1 %r}',
    'declare float @llvm.fabs.f32(float)\ndefine i32 @compute(i32 %x){%f=bitcast i32 %x to float\n%r=call nofpclass(nan) float @llvm.fabs.f32(float %f)\n%b=bitcast float %r to i32\nret i32 %b}',
])
@pytest.mark.parametrize('optimize',[False,True])
def test_unsupported_floating_profiles_rejected_before_normalization(invalid,optimize):
    with pytest.raises(LLVMError):compile_ir(invalid,function='compute',optimize=optimize)


@pytest.mark.parametrize('flag',['fast','nnan reassoc','arcp','contract','afn','reassoc'])
def test_fast_math_flags_remain_rejected(flag):
    with pytest.raises(LLVMError,match='fast-math'):
        compile_ir(f'define i32 @compute(i32 %x){{%f=bitcast i32 %x to float\n%v=fneg {flag} float %f\n%r=bitcast float %v to i32\nret i32 %r}}',optimize=True)


def test_fast_math_flag_on_tail_call_is_still_rejected():
    source = '''declare float @llvm.fabs.f32(float)
    define i32 @compute(i32 %bits) {
        %x = bitcast i32 %bits to float
        %abs = tail call nnan float @llvm.fabs.f32(float %x)
        %result = bitcast float %abs to i32
        ret i32 %result
    }'''
    with pytest.raises(LLVMError, match='fast-math'):
        compile_ir(source, optimize=True)


@pytest.mark.parametrize('level',[0,1])
@pytest.mark.parametrize('binary',[False,True])
def test_actual_clang_bit_wrappers_native(level,binary,tmp_path):
    compiler=shutil.which('clang')
    if not compiler:pytest.skip('Clang unavailable')
    source=HERE/'examples/floating-bits.c';path=tmp_path/('source.bc' if binary else 'source.ll')
    base=[compiler,f'-O{level}',str(source)]
    subprocess.run(base+['-emit-llvm','-c' if binary else '-S','-o',str(path)],check=True,capture_output=True)
    library_path=tmp_path/'frontend.so'
    subprocess.run(base+['-shared','-fPIC','-o',str(library_path)],check=True,capture_output=True)
    library=ctypes.CDLL(str(library_path))
    for name in ['floating_sign','floating_class']:
        native=getattr(library,name);native.restype=ctypes.c_uint32
        native.argtypes=[ctypes.c_uint32,ctypes.c_uint32] if name=='floating_sign' else [ctypes.c_uint64]
        with font(tmp_path,path,function=name,optimize=True) as machine:
            for x in payloads(32 if name=='floating_sign' else 64):
                if name=='floating_sign':
                    for sign in [0,0x80000000]:assert machine.invoke(x,sign)==native(x,sign)==(x&0x7fffffff)|sign
                else:
                    cls=ieee_class(x,64);expected=1 if cls&297 else 2 if cls&144 else 4
                    assert machine.invoke(x)==native(x)==expected


@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_float_phi_internal_call_and_bit_constants(binary,optimize,tmp_path):
    text='''define internal double @negate(double %x){%r=fneg double %x
ret double %r}
define i64 @compute(i64 %bits,i1 %choose){%x=bitcast i64 %bits to double
br i1 %choose,label %yes,label %no
yes:%neg=call double @negate(double %x)
br label %done
no:br label %done
done:%p=phi double [%neg,%yes],[0x7FF0000000000042,%no]
%r=bitcast double %p to i64
ret i64 %r}'''
    with native_vector(tmp_path,text) as native,font(tmp_path,bitcode(text) if binary else text,function='compute',optimize=optimize) as machine:
        for x in payloads(64):
            for choose in [0,1]:assert machine.invoke(x,choose)==native(x,choose)==(x^(1<<63) if choose else 0x7ff0000000000042)


@pytest.mark.parametrize('index',[0,1])
def test_vector_bitcasts_keep_lane_poison_local(index,tmp_path):
    text=f'''define i32 @compute(i32 %bits){{%f=bitcast i32 %bits to float
%v=insertelement <2 x float> poison,float %f,i32 0
%n=fneg <2 x float> %v
%words=bitcast <2 x float> %n to <2 x i32>
%r=extractelement <2 x i32> %words,i32 {index}
ret i32 %r}}'''
    with font(tmp_path,text) as machine:
        if index==0:assert machine.invoke(0x7f800001)==0xff800001
        else:
            with pytest.raises(WasmTrap,match='poison_result'):machine.invoke(0x7f800001)


def test_float_constants_and_fake_use_follow_structural_value_rules(tmp_path):
    text='''declare i1 @llvm.is.constant.f32(float)
declare void @llvm.fake.use(...)
define i1 @compute(i32 %bits){%f=bitcast i32 %bits to float
call void (...) @llvm.fake.use(float %f)
%yes=call i1 @llvm.is.constant.f32(float 1.5)
%no=call i1 @llvm.is.constant.f32(float %f)
%r=xor i1 %yes,%no
ret i1 %r}'''
    with font(tmp_path,text) as machine:
        for x in payloads(32):assert machine.invoke(x)==1


@pytest.mark.parametrize('demo', [
    demo for demo in DEMOS if demo[1] in ('floating-bits.ll', 'clang-floating-bits.ll', 'floating-vector-bits.ll')
], ids=lambda demo: demo[0])
def test_floating_bitcode_bundles(demo,tmp_path):
    name,source,function,args,expected=demo
    with font(tmp_path,HERE/'examples'/source.replace('.ll','.bc'),function=function,**demo_options(source)) as machine:
        assert machine.invoke(*args)==expected
        bundled = json.loads((HERE/'fonts'/f'{name}.json').read_text())
        assert machine.manifest == {**bundled, 'llvm_version': list(llvm.llvm_version_info)}
