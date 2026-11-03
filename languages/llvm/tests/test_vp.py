# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Vector predication: native LLVM execution and bounded GSUB computation."""
import ctypes
import itertools
import os
import random
import shutil
import subprocess

import pytest

from test_llvm import HERE, font, evaluate, reference, signed
from test_bits_hints import bitcode
from test_masked_memory import encode
from test_vectors import native_vector
from llvmfont import compile_ir, LLVMError, Limits
from fontcircuit.runtime import WasmTrap
from fontcircuit.gsub.circuit import ResourceLimit


BINARY = ['add','sub','mul','and','or','xor','shl','lshr','ashr','udiv','sdiv','urem','srem']
SCALAR = {'abs':2,'smin':2,'smax':2,'umin':2,'umax':2,'bswap':1,'bitreverse':1,'ctpop':1,'ctlz':2,'cttz':2,
          'fshl':3,'fshr':3,'sadd.sat':2,'uadd.sat':2,'ssub.sat':2,'usub.sat':2}
REDUCTIONS = ['add','mul','and','or','xor','smin','smax','umin','umax']


def vp_source(op,width=8,count=3,*,target=None,predicate='slt',sanitize=True):
    typ = f'<{count} x i{width}>';mask = f'<{count} x i1>';shape = f'v{count}i{width}'
    result = f'<{count} x i{target}>' if target else mask if op=='icmp' else f'i{width}' if op.startswith('reduce.') else typ
    name = f'llvm.vp.{op}.'+(f'v{count}i{target}.' if target else '')+shape
    if op in ('select','merge'):
        parameters = [(mask,'condition'),(typ,'a'),(typ,'b'),('i32','evl')]
    elif op.startswith('reduce.'):
        parameters = [(f'i{width}','start'),(typ,'a'),(mask,'mask'),('i32','evl')]
    elif target:
        parameters = [(typ,'a'),(mask,'mask'),('i32','evl')]
    elif op in ('ctlz','cttz'):
        parameters = [(typ,'a'),(mask,'mask'),('i32','evl')]
    else:
        arity = SCALAR.get(op,2)
        parameters = [(typ,chr(97+i)) for i in range(arity)]
        if op=='abs': parameters[1] = ('i1','flag')
        parameters += [(mask,'mask'),('i32','evl')]
    arguments = [f'{t} %{n}' for t,n in parameters];signature = [t for t,n in parameters]
    if op=='icmp':
        arguments.insert(2,f'metadata !"{predicate}"');signature.insert(2,'metadata')
    if op in ('ctlz','cttz'):
        arguments.insert(1,'i1 false');signature.insert(1,'i1')
    source = f'declare {result} @{name}('+','.join(signature)+')\n'
    source += f'define {result} @compute('+','.join(f'{t} %{n}' for t,n in parameters)+') {\n'
    source += f'%r=call {result} @{name}('+','.join(arguments)+')\n'
    if sanitize and not op.startswith('reduce.') and op!='merge':
        source += f'%l0=insertelement <{count} x i32> poison,i32 %evl,i32 0\n'
        source += f'%ls=shufflevector <{count} x i32> %l0,<{count} x i32> poison,<{count} x i32> zeroinitializer\n'
        indices = '<'+','.join(f'i32 {i}' for i in range(count))+'>'
        source += f'%within=icmp ult <{count} x i32> {indices},%ls\n'
        if op=='select': enabled = '%within'
        else:
            source += f'%enabled=and {mask} %within,%mask\n';enabled = '%enabled'
        source += f'%safe=select {mask} {enabled},{result} %r,{result} zeroinitializer\n'
        returned = '%safe'
    else: returned = '%r'
    return source+f'ret {result} {returned}\n}}'


def packed(values,width):
    out = encode(values,width)
    return out[0] if len(out)==1 else tuple(out)


def select_reference(op,typ,count=3):
    """Independent ordinary selects avoid ARM's missing VP select/merge lowering."""
    mask = f'<{count} x i1>';indices = '<'+','.join(f'i32 {i}' for i in range(count))+'>'
    return f'''define {typ} @compute({mask} %condition,{typ} %a,{typ} %b,i32 %evl) {{
 %s0=insertelement <{count} x i32> poison,i32 %evl,i32 0
 %s=shufflevector <{count} x i32> %s0,<{count} x i32> poison,<{count} x i32> zeroinitializer
 %within=icmp ult <{count} x i32> {indices},%s
 %chosen=select {mask} %condition,{typ} %a,{typ} %b
 %r=select {mask} %within,{typ} %chosen,{typ} {'%b' if op=='merge' else 'zeroinitializer'}
 ret {typ} %r
 }}'''


@pytest.mark.parametrize('op',BINARY)
@pytest.mark.parametrize('width',[3,8,32])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_vp_binary_native(op,width,binary,optimize,tmp_path):
    source = vp_source(op,width);rng = random.Random(827);maximum = (1<<width)-1
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for evl in range(4):
            for mask in itertools.product(range(2),repeat=3):
                a = [rng.getrandbits(width) for _ in range(3)]
                b = [rng.randrange(width) if op in ('shl','lshr','ashr') else rng.randrange(1,1<<width) for _ in range(3)]
                if op in ('sdiv','srem'):
                    b = [1 if x==1<<(width-1) and y==maximum else y for x,y in zip(a,b)]
                # A disabled zero divisor must not execute. The returned scalar
                # reference is evaluated only for lanes enabled by both controls.
                if op.endswith(('div','rem')):
                    b = [value if mask[i] and i<evl else 0 for i,value in enumerate(b)]
                args = encode(a,width)+encode(b,width)+list(mask)+[evl]
                expected = [reference(op,x,y,width) if mask[i] and i<evl else 0 for i,(x,y) in enumerate(zip(a,b))]
                assert machine.invoke(*args)==native(*args)==packed(expected,width),(op,args)


@pytest.mark.parametrize('op',list(SCALAR))
@pytest.mark.parametrize('binary,optimize',[(False,True),(True,False)])
def test_vp_integer_intrinsics_native(op,binary,optimize,tmp_path):
    width = 16 if op=='bswap' else 8;maximum = (1<<width)-1
    source = vp_source(op,width);rng = random.Random(714)
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for evl in range(4):
            for mask in itertools.product(range(2),repeat=3):
                a = [rng.getrandbits(width) for _ in range(3)]
                if op=='abs': data = a+[0]
                elif op in ('ctlz','cttz'): data = a
                else:
                    data = a+[rng.getrandbits(width) for _ in range(3*(SCALAR[op]-1))]
                args = data+list(mask)+[evl]
                assert machine.invoke(*args)==native(*args),(op,args)


@pytest.mark.parametrize('op',REDUCTIONS)
@pytest.mark.parametrize('width',[1,8,33,65])
def test_vp_reductions_native(op,width,tmp_path):
    source = vp_source('reduce.'+op,width);rng = random.Random(914)
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,source,function='compute') as machine:
        for evl in range(4):
            for mask in itertools.product(range(2),repeat=3):
                values = [rng.getrandbits(width) for _ in range(4)]
                args = encode(values,width)+list(mask)+[evl]
                assert machine.invoke(*args)==native(*args),(op,args)


@pytest.mark.parametrize('predicate',['eq','ne','ugt','uge','ult','ule','sgt','sge','slt','sle'])
@pytest.mark.parametrize('binary,optimize',[(False,False),(True,True)])
def test_vp_comparisons_native(predicate,binary,optimize,tmp_path):
    source = vp_source('icmp',32,predicate=predicate);rng = random.Random(193)
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,bitcode(source) if binary else source,function='compute',optimize=optimize) as machine:
        for evl in range(4):
            for mask in itertools.product(range(2),repeat=3):
                a = [rng.getrandbits(32) for _ in range(3)];b = a if evl==0 else [rng.getrandbits(32) for _ in range(3)]
                args = a+b+list(mask)+[evl]
                assert machine.invoke(*args)==native(*args)


@pytest.mark.parametrize('op,source,target',[('trunc',65,3),('trunc',32,8),('zext',3,33),('zext',8,64),('sext',1,32),('sext',8,128)])
@pytest.mark.parametrize('optimize',[False,True])
def test_vp_conversions_native(op,source,target,optimize,tmp_path):
    ir = vp_source(op,source,target=target)
    values = [0,1<<(source-1),(1<<source)-1]
    with native_vector(tmp_path,ir,optimize=True) as native, font(tmp_path,bitcode(ir),function='compute',optimize=optimize) as machine:
        for evl in range(4):
            for mask in itertools.product(range(2),repeat=3):
                expected = [(signed(v,source) if op=='sext' else v)&((1<<target)-1) if i<evl and mask[i] else 0 for i,v in enumerate(values)]
                args = encode(values,source)+list(mask)+[evl]
                assert machine.invoke(*args)==native(*args)==packed(expected,target)


@pytest.mark.parametrize('op',['select','merge'])
@pytest.mark.parametrize('width',[1,8,64,128])
@pytest.mark.parametrize('optimize',[False,True])
def test_vp_select_merge_native(op,width,optimize,tmp_path):
    source = vp_source(op,width);maximum = (1<<width)-1
    a = [0,maximum,1];b = [maximum,1,maximum-1]
    with native_vector(tmp_path,select_reference(op,f'<3 x i{width}>'),optimize=True) as native, font(tmp_path,source,function='compute',optimize=optimize) as machine:
        for evl in range(4):
            for condition in itertools.product(range(2),repeat=3):
                expected = [a[i] if i<evl and condition[i] else b[i] if i<evl or op=='merge' else 0 for i in range(3)]
                args = list(condition)+encode(a,width)+encode(b,width)+[evl]
                assert machine.invoke(*args)==native(*args)==packed(expected,width)


@pytest.mark.parametrize('op',['add','udiv','sdiv','urem','srem','shl','lshr','ashr'])
@pytest.mark.parametrize('optimize',[False,True])
def test_vp_invalid_arithmetic_only_executes_on_enabled_lanes(op,optimize,tmp_path):
    source = vp_source(op,8)
    b = 8 if op in ('shl','lshr','ashr') else 0
    with font(tmp_path,source,function='compute',optimize=optimize) as machine:
        assert machine.invoke(7,9,11,b,b,b,0,0,0,3)==(0,0,0)
        assert machine.invoke(7,9,11,b,b,b,1,1,1,0)==(0,0,0)
        if op=='add': assert machine.invoke(7,9,11,b,b,b,1,0,0,1)==(7,0,0)
        else:
            with pytest.raises(WasmTrap,match='poison_result' if op in ('shl','lshr','ashr') else 'undefined_behavior'):
                machine.invoke(7,9,11,b,b,b,1,0,0,1)


@pytest.mark.parametrize('op',['add','icmp','trunc','reduce.add','select','merge'])
@pytest.mark.parametrize('optimize',[False,True])
def test_vp_invalid_lengths_and_poison_control(op,optimize,tmp_path):
    source = vp_source(op,8,target=3 if op=='trunc' else None)
    program = compile_ir(source,function='compute',optimize=optimize)
    args = [0]*sum((int(t[1:])+63)//64 for t in program.parameter_types)
    for evl in (4,0xffffffff):
        _,flags = evaluate(program,args[:-1]+[evl])
        assert ('trap.unsupported_vp_pivot' if op=='merge' else 'trap.undefined_behavior') in flags
    source = source.replace('i32 %evl)\n','i32 poison)\n')
    program = compile_ir(source,function='compute',optimize=optimize)
    _,flags = evaluate(program,args)
    assert 'trap.unsupported_poison_vp_control' in flags


def test_vp_resource_limits_and_unknown_operations_reject():
    with pytest.raises(ResourceLimit,match='16 lanes'): compile_ir(vp_source('add',8,17))
    for source in [vp_source('not_supported_integer_op',8),vp_source('add',8,sanitize=False).replace('v3i8','nxv3i8').replace('<3 x','<vscale x 3 x')]:
        with pytest.raises(LLVMError,match='unsupported|fixed-length'): compile_ir(source)


@pytest.mark.parametrize('op,source,target',[('trunc',8,8),('trunc',8,16),('zext',8,3),('sext',8,8)])
@pytest.mark.parametrize('optimize',[False,True])
def test_vp_invalid_integer_conversions_reject_before_optimization(op,source,target,optimize):
    with pytest.raises(LLVMError,match='verification|conversion'):
        compile_ir(vp_source(op,source,target=target),optimize=optimize)


@pytest.mark.parametrize('optimize',[False,True])
def test_vp_nondefault_memory_space_is_unsupported(optimize):
    source = '''declare <3 x i8> @llvm.vp.load.v3i8.p1(ptr addrspace(1),<3 x i1>,i32)
define <3 x i8> @compute(<3 x i1> %m,i32 %evl) {
 %v=call <3 x i8> @llvm.vp.load.v3i8.p1(ptr addrspace(1) null,<3 x i1> %m,i32 %evl)
 ret <3 x i8> %v}'''
    with pytest.raises(LLVMError,match='unsupported'): compile_ir(source,optimize=optimize)


@pytest.mark.parametrize('op',BINARY)
def test_vp_binary_exhaustive_i3(op):
    program = compile_ir(vp_source(op,3,count=1,sanitize=False))
    for a,b,mask,evl in itertools.product(range(8),range(8),range(2),range(2)):
        values,flags = evaluate(program,[a,b,mask,evl])
        if not (mask and evl):
            assert flags=={'trap.poison_result'}
        elif op in ('shl','lshr','ashr') and b>=3:
            assert 'trap.poison_result' in flags
        elif op in ('udiv','urem','sdiv','srem') and (b==0 or op[0]=='s' and a==4 and b==7):
            assert 'trap.undefined_behavior' in flags
        else: assert (values,flags)==((reference(op,a,b,3),),set()),(op,a,b,mask,evl)


@pytest.mark.parametrize('op',['add','udiv','shl','reduce.add'])
@pytest.mark.parametrize('optimize',[False,True])
def test_vp_poison_mask_profile_and_inactive_tail(op,optimize,tmp_path):
    source = vp_source(op,8)
    start = source.index('%r=call')
    source = source[:start]+source[start:].replace('<3 x i1> %mask','<3 x i1> <i1 false,i1 false,i1 poison>')
    program = compile_ir(source,function='compute',optimize=optimize)
    args = [0]*len(program.parameter_types)
    for evl in (0,1,2,3):
        _,flags = evaluate(program,args[:-1]+[evl])
        assert ('trap.unsupported_poison_vp_control' in flags)==(evl==3)
        assert 'trap.undefined_behavior' not in flags


@pytest.mark.parametrize('op',['add','udiv','reduce.add'])
@pytest.mark.parametrize('optimize',[False,True])
def test_vp_poison_data_only_propagates_from_selected_lanes(op,optimize,tmp_path):
    source = vp_source(op,8)
    start = source.index('%r=call')
    source = source[:start]+source[start:].replace('<3 x i8> %a','<3 x i8> <i8 7,i8 poison,i8 11>')
    program = compile_ir(source,function='compute',optimize=optimize)
    args = [1]*len(program.parameter_types)
    assert not evaluate(program,args[:-1]+[1])[1]
    assert 'trap.poison_result' in evaluate(program,args[:-1]+[2])[1]


@pytest.mark.parametrize('op',['select','merge'])
@pytest.mark.parametrize('optimize',[False,True])
def test_vp_poison_selection_is_local(op,optimize,tmp_path):
    source = vp_source(op,8)
    start = source.index('%r=call')
    source = source[:start]+source[start:].replace('<3 x i1> %condition','<3 x i1> <i1 true,i1 false,i1 poison>')
    # Poison false-side lane zero and true-side lane one are both unselected.
    start = source.index('%r=call')
    source = source[:start]+source[start:].replace('<3 x i8> %a','<3 x i8> <i8 7,i8 poison,i8 11>').replace('<3 x i8> %b','<3 x i8> <i8 poison,i8 13,i8 17>')
    with font(tmp_path,source,function='compute',optimize=optimize) as machine:
        assert machine.invoke(0,0,0,0,0,0,0,0,0,2)==(7,13,17 if op=='merge' else 0)
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(0,0,0,0,0,0,0,0,0,3)


@pytest.mark.parametrize('op',['select','merge'])
@pytest.mark.parametrize('optimize',[False,True])
def test_vp_pointer_selection_memory_and_calls_native(op,optimize,tmp_path):
    name = f'llvm.vp.{op}.v3p0';typ = '<3 x ptr>';mask = '<3 x i1>'
    declaration = f'declare {typ} @{name}({mask},{typ},{typ},i32)\n'
    source = '''@a=constant i8 7
@b=constant i8 11
define i32 @fa(i32 %x) { %r=add i32 %x,3
ret i32 %r }
define i32 @fb(i32 %x) { %r=xor i32 %x,5
ret i32 %r }
'''+declaration
    source += f'''define i32 @compute(i32 %x,{mask} %m,i32 %evl,i32 %index) {{
 %p=call {typ} @{name}({mask} %m,{typ} <ptr @a,ptr @a,ptr @a>,{typ} <ptr @b,ptr @b,ptr @b>,i32 %evl)
 %f=call {typ} @{name}({mask} %m,{typ} <ptr @fa,ptr @fa,ptr @fa>,{typ} <ptr @fb,ptr @fb,ptr @fb>,i32 %evl)
 %slot=urem i32 %index,3
'''
    if op=='select':
        source += '''%skip=icmp uge i32 %slot,%evl
 br i1 %skip,label %zero,label %work
zero:
 ret i32 0
work:
'''
    source += f'''%pointer=extractelement {typ} %p,i32 %slot
 %callee=extractelement {typ} %f,i32 %slot
 %storage=alloca ptr
 store ptr %callee,ptr %storage
 %loaded=load ptr,ptr %storage
 %byte=load i8,ptr %pointer
 %wide=zext i8 %byte to i32
 %answer=call i32 %loaded(i32 %x)
 %result=add i32 %answer,%wide
 ret i32 %result
 }}'''
    helper = select_reference(op,typ).replace('@compute(', '@pick(')
    native_source = source.replace(declaration,helper+'\n').replace('@'+name+'(', '@pick(')
    with native_vector(tmp_path,native_source,optimize=True) as native, font(tmp_path,bitcode(source),function='compute',optimize=optimize) as machine:
        for condition,evl,slot,x in itertools.product(itertools.product(range(2),repeat=3),range(4),range(3),[7,0xffffffff]):
            expected = ((x+10) if condition[slot] and slot<evl else (x^5)+11)&0xffffffff
            if op=='select' and slot>=evl: expected = 0
            args = [x,*condition,evl,slot]
            assert machine.invoke(*args)==native(*args)==expected


@pytest.mark.parametrize('op',['ctlz','cttz'])
def test_vp_zero_count_poison_flag_only_on_enabled_lanes(op,tmp_path):
    source = vp_source(op,8).replace('i1 false','i1 true')
    with font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(0,0,0,0,0,0,3)==(0,0,0)
        assert machine.invoke(0,0,0,1,1,1,0)==(0,0,0)
        with pytest.raises(WasmTrap,match='poison_result'): machine.invoke(0,0,0,1,0,0,1)


@pytest.mark.parametrize('width',[64,128])
@pytest.mark.parametrize('op',['add','sub','smax','bitreverse'])
def test_wide_vp_integer_lanes_native(op,width,tmp_path):
    source = vp_source(op,width);mask = (1<<width)-1
    a = [mask,1<<(width-1),0];b = [1,mask,7]
    args = encode(a,width)+(encode(b,width) if op!='bitreverse' else [])+[1,1,0,2]
    with native_vector(tmp_path,source,optimize=True) as native, font(tmp_path,source,function='compute') as machine:
        assert machine.invoke(*args)==native(*args)


@pytest.mark.parametrize('op',['sdiv','srem'])
@pytest.mark.parametrize('optimize',[False,True])
def test_vp_signed_overflow_is_predicated(op,optimize,tmp_path):
    source = vp_source(op,8)
    with font(tmp_path,source,function='compute',optimize=optimize) as machine:
        assert machine.invoke(128,7,9,255,1,1,0,1,1,3)==((0,7,9) if op=='sdiv' else (0,0,0))
        assert machine.invoke(128,7,9,255,1,1,1,1,1,0)==(0,0,0)
        with pytest.raises(WasmTrap,match='undefined_behavior'): machine.invoke(128,7,9,255,1,1,1,0,0,1)


@pytest.mark.parametrize('language',['clang','rust'])
@pytest.mark.parametrize('binary',[False,True])
@pytest.mark.parametrize('optimize',[False,True])
def test_frontend_and_vp_programs_match_native(language,binary,optimize,tmp_path):
    rust = language=='rust'
    compiler = (os.environ.get('RUSTC') or shutil.which('rustc')) if rust else shutil.which('clang')
    if not compiler: pytest.skip(language+' unavailable')
    base = ([compiler,'--edition=2021','-C','opt-level=2','-C','panic=abort',str(HERE/'examples/vp.rs')] if rust
            else [compiler,'-O2',str(HERE/'examples/vp.c')])
    library_path = tmp_path/'vp.dylib';ir = tmp_path/('vp.bc' if binary else 'vp.ll')
    subprocess.run(base+(['--crate-type=cdylib','--cfg','native_reference'] if rust else ['-shared','-fPIC'])+['-o',str(library_path)],check=True,capture_output=True)
    subprocess.run(base+(['--crate-type=lib','--emit='+('llvm-bc' if binary else 'llvm-ir')] if rust else ['-emit-llvm','-c' if binary else '-S'])+['-o',str(ir)],check=True,capture_output=True)
    library = ctypes.CDLL(str(library_path));rng = random.Random(116)
    for name,count in [('dot',5),('divsum',5),('choose',4)]:
        function = ('rust_' if rust else '')+name
        native = getattr(library,function);native.argtypes = [ctypes.c_uint32]*count;native.restype = ctypes.c_uint32
        cases = [[rng.getrandbits(32) for _ in range(count)] for _ in range(24)]
        if name=='divsum':
            for args in cases: args[1] |= 0x01010101
            cases += [[0x281e140a,0,0,4,7],[0x281e140a,0,15,0,7],[0x281e140a,0x00030002,5,4,7]]
        for mask,evl in itertools.product((0,1,5,15),(0,1,2,3,4)):
            cases.append([0x04030201,0x08070605,mask,evl]+([0xffffffff] if count==5 else []))
        for path,entry in [(ir,function),(HERE/'examples/vp.bc' if binary else HERE/'examples/vp.ll','vp_'+name)]:
            with font(tmp_path,path,function=entry,optimize=optimize,limits=Limits(max_steps=32)) as machine:
                for args in cases: assert machine.invoke(*args)==native(*args),(language,name,entry,args)


@pytest.mark.parametrize('language',['vp','clang-vp','rust-vp'])
@pytest.mark.parametrize('name,args,expected',[
    ('dot',(0x04030201,0x08070605,5,4,7),33),
    ('divsum',(0x281e140a,0x00030002,5,4,7),22),
    ('choose',(0x04030201,0x08070605,5,3),0x08030601),
])
def test_bundled_vp_bitcodes_reproduce_fonts(language,name,args,expected,tmp_path):
    function = ('vp_' if language=='vp' else 'rust_' if language=='rust-vp' else '')+name
    demo = language.replace('-','_')+'_'+name
    with font(tmp_path,HERE/'examples'/(language+'.bc'),function=function,limits=Limits(max_steps=32)) as machine:
        assert machine.invoke(*args)==expected
        assert (tmp_path/'test.ttf').read_bytes()==(HERE/'fonts'/(demo+'.ttf')).read_bytes()
