# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Closed variadic calls with x86-32 and WebAssembly stack cursors."""

import json
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_llvm import LLVMError, Limits, WasmTrap, compile_ir, font


WASM_TARGETS = ('wasm32-unknown-unknown','wasm64-unknown-unknown')
TARGETS = ('i386-unknown-linux-gnu','i686-pc-windows-msvc')+WASM_TARGETS
DECLARATIONS = '''declare void @llvm.va_start.p0(ptr)
declare void @llvm.va_copy.p0(ptr,ptr)
declare void @llvm.va_end.p0(ptr)
'''


def target_source(target):
    triple = f'target triple = "{target}"\n'
    return triple if target.startswith('wasm64') else triple+'target datalayout = "e-p:32:32-i64:64-n32-S128"\n'


def frontend_ir(tmp_path, source, target, level='0', *, flags=()):
    clang = shutil.which('clang')
    if not clang: pytest.skip('Clang unavailable')
    path = tmp_path/'variadic.c'
    path.write_text(source)
    command = [clang,'-target',target,'-O'+level,*flags,'-ffreestanding','-emit-llvm','-S',str(path),'-o','-']
    return subprocess.run(command,check=True,capture_output=True,text=True).stdout


FRONTEND = '''typedef __builtin_va_list Va;
typedef struct { unsigned char bytes[3]; unsigned *referent; } Record;
__attribute__((noinline)) static unsigned read_args(unsigned fixed, ...) {
    Va ap, cp;
    __builtin_va_start(ap, fixed);
    unsigned first = __builtin_va_arg(ap, unsigned);
    __builtin_va_copy(cp, ap);
    double wide = __builtin_va_arg(ap, double);
    Record value = __builtin_va_arg(ap, Record);
    unsigned last = *__builtin_va_arg(ap, unsigned *);
    unsigned again = (unsigned)__builtin_va_arg(cp, double);
    __builtin_va_end(cp);
    __builtin_va_end(ap);
    return fixed + first + (unsigned)wide + value.bytes[2] + *value.referent + last + again;
}
unsigned f(unsigned x) {
    unsigned y = 3;
    return read_args(1U, x, 11.0, (Record){{1, 39, 2}, &y}, &y);
}
'''


@pytest.mark.parametrize('target',TARGETS)
@pytest.mark.parametrize('level',['0','1'])
def test_clang_stack_variadic_arguments_and_copies(tmp_path,target,level):
    source = frontend_ir(tmp_path,FRONTEND,target,level)
    assert 'llvm.va_start' in source and 'llvm.va_copy' in source
    assert 'byval(' in source
    pointer_model = 'virtual' if 'llvm.ptrmask' in source or level=='1' else 'opaque'
    with font(tmp_path,bitcode(source) if level=='1' else source,function='f',
              pointer_model=pointer_model,optimize=True,limits=Limits(max_memory_bytes=128)) as machine:
        assert machine.manifest['optimization_skipped']['reason']=='variadic-calls'
        for value in (0,7,0xffffffff):
            assert machine.invoke(value)==((value+31)&0xffffffff)


def wasm_results(tmp_path, target, source, values):
    node,linker = shutil.which('node'),shutil.which('wasm-ld')
    if not node or not linker: pytest.skip('Node and wasm-ld required')
    memory64 = target.startswith('wasm64')
    llvm.initialize_all_targets()
    llvm.initialize_all_asmprinters()
    try: wasm = llvm.Target.from_triple(target)
    except RuntimeError: pytest.skip('LLVM WebAssembly backend unavailable')
    obj,binary = tmp_path/'reference.o',tmp_path/'reference.wasm'
    with llvm.parse_assembly(source) as module, wasm.create_target_machine() as backend:
        if not module.data_layout: module.data_layout = str(backend.target_data)
        module.verify()
        obj.write_bytes(backend.emit_object(module))
    linker_flags = ['-m','wasm64'] if memory64 else []
    subprocess.run([linker,*linker_flags,'--no-entry','--export=f',str(obj),'-o',str(binary)],
                   check=True,capture_output=True)
    script = '''const fs = require("fs");
const i = new WebAssembly.Instance(new WebAssembly.Module(fs.readFileSync(process.argv[1])));
console.log(JSON.stringify(JSON.parse(process.argv[2]).map(x => i.exports.f(x) >>> 0)));'''
    node_flags = []
    if memory64:
        options = subprocess.run([node,'--v8-options'],check=True,capture_output=True,text=True).stdout
        if '--experimental-wasm-memory64 ' in options:
            node_flags.append('--experimental-wasm-memory64')
    native = subprocess.run([node,*node_flags,'-e',script,str(binary),json.dumps(values)],
                            check=True,capture_output=True,text=True)
    return json.loads(native.stdout)


@pytest.mark.parametrize('target',WASM_TARGETS)
def test_clang_variadics_match_executed_wasm(tmp_path,target):
    source = frontend_ir(tmp_path,FRONTEND,target)
    values = [0,7,0xffffffff]
    reference = wasm_results(tmp_path,target,source,values)
    with font(tmp_path,source,function='f',pointer_model='virtual',limits=Limits(max_memory_bytes=128)) as machine:
        assert [machine.invoke(value) for value in values]==reference


@pytest.mark.parametrize('target',WASM_TARGETS)
def test_wasm_aligned_i128_and_simd128_arguments(tmp_path,target):
    source = frontend_ir(tmp_path,'''typedef unsigned __int128 Wide;
typedef unsigned V4 __attribute__((vector_size(16)));
__attribute__((noinline)) static unsigned read_args(unsigned fixed, ...) {
    __builtin_va_list list;
    __builtin_va_start(list, fixed);
    unsigned first = __builtin_va_arg(list, unsigned);
    Wide wide = __builtin_va_arg(list, Wide);
    unsigned middle = __builtin_va_arg(list, unsigned);
    V4 vector = __builtin_va_arg(list, V4);
    unsigned last = __builtin_va_arg(list, unsigned);
    __builtin_va_end(list);
    return fixed + first + (unsigned)wide + (unsigned)(wide >> 64) + middle + vector[2] + last;
}
unsigned f(unsigned x) {
    return read_args(3u, x ^ 17u, (Wide)x << 64 | 6u, 23u, (V4){1u, 2u, x+1u, 4u}, 47u);
}
''',target,'1',flags=('-msimd128',))
    assert 'load i128' in source and 'load <4 x i32>' in source
    values = [0,7,0xffffffff]
    expected = [((value ^ 17) + 2*value + 80)&0xffffffff for value in values]
    with font(tmp_path,bitcode(source),function='f',pointer_model='virtual',
              limits=Limits(max_memory_bytes=128)) as machine:
        assert [machine.invoke(value) for value in values]==expected
    assert wasm_results(tmp_path,target,source,values)==expected
    with pytest.raises(LLVMError,match=r'require \+simd128'):
        compile_ir(source.replace('+simd128','-simd128'),function='f',pointer_model='virtual')


@pytest.mark.parametrize('target',WASM_TARGETS)
@pytest.mark.parametrize('width',[65,127])
def test_wasm_legalized_argument_slots(tmp_path,target,width):
    # The i32 after the pointer starts at byte 12 on wasm32 or 16 on wasm64.
    # The split integer starts at the next sixteen-byte boundary.
    wide_offset = 32 if target.startswith('wasm64') else 16
    source = f'target triple = "{target}"\n'+DECLARATIONS+f'''define i32 @read(i32 %named, ...) {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %base = load ptr, ptr %list
  %first = load i32, ptr %base
  %float_slot = getelementptr i8, ptr %base, i32 4
  %real = load float, ptr %float_slot
  %float_bits = bitcast float %real to i32
  %pointer_slot = getelementptr i8, ptr %base, i32 8
  %pointer = load ptr, ptr %pointer_slot
  %referent = load i32, ptr %pointer
  %middle_slot = getelementptr ptr, ptr %pointer_slot, i32 1
  %middle = load i32, ptr %middle_slot
  %wide_slot = getelementptr i8, ptr %base, i32 {wide_offset}
  %wide = load i{width}, ptr %wide_slot
  %lo = trunc i{width} %wide to i32
  %shifted = lshr i{width} %wide, 64
  %hi = trunc i{width} %shifted to i32
  %tail_slot = getelementptr i8, ptr %wide_slot, i32 16
  %tail = load i32, ptr %tail_slot
  call void @llvm.va_end.p0(ptr %list)
  %a = add i32 %first, %float_bits
  %b = add i32 %referent, %lo
  %c = add i32 %hi, %tail
  %d = add i32 %middle, %a
  %e = add i32 %b, %c
  %result = add i32 %d, %e
  ret i32 %result
}}
define i32 @f(i32 %x) {{
  %referent = alloca i32
  store i32 %x, ptr %referent
  %low = zext i32 %x to i{width}
  %arg = or i{width} %low, 18446744073709551616
  %r = call i32 (i32, ...) @read(i32 99, i32 3, float 1.5, ptr %referent, i32 5, i{width} %arg, i32 7)
  ret i32 %r
}}'''
    values = [0,7,0xffffffff]
    expected = [(0x3fc00000+16+2*value)&0xffffffff for value in values]
    with font(tmp_path,source,function='f',limits=Limits(max_memory_bytes=96)) as machine:
        assert [machine.invoke(value) for value in values]==expected
    assert wasm_results(tmp_path,target,source,values)==expected


@pytest.mark.parametrize('target',TARGETS[:2])
def test_clang_x86_32_stack_vectors_use_the_target_alignment(tmp_path,target):
    source = frontend_ir(tmp_path,'''typedef int V4 __attribute__((vector_size(16)));
__attribute__((noinline)) static int read_vector(int named, ...) {
    __builtin_va_list ap;
    __builtin_va_start(ap, named);
    V4 v = __builtin_va_arg(ap, V4);
    int end = __builtin_va_arg(ap, int);
    __builtin_va_end(ap);
    return named + v[2] + end;
}
int f(int x) { return read_vector(9, (V4){21, 19, x, 12}, 4); }
''',target)
    pointer_model = 'virtual' if 'llvm.ptrmask' in source else 'opaque'
    with font(tmp_path,source,function='f',pointer_model=pointer_model,limits=Limits(max_memory_bytes=128)) as machine:
        assert machine.invoke(17)==30


@pytest.mark.parametrize('target',TARGETS[:2])
def test_x86_32_wide_integer_result_consumes_a_named_stack_slot(tmp_path,target):
    source = target_source(target)+DECLARATIONS+'''define i128 @read(i32 %fixed, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %p = load ptr, ptr %list
  %address = ptrtoint ptr %p to i32
  %lowbits = and i32 %address, 15
  %tag = zext i32 %lowbits to i128
  %arg = va_arg ptr %list, i128
  %result = add i128 %tag, %arg
  ret i128 %result
}
define i64 @f(i64 %x) {
  %arg = zext i64 %x to i128
  %r = call i128 (i32, ...) @read(i32 0, i128 %arg)
  %result = trunc i128 %r to i64
  ret i64 %result
}'''
    with font(tmp_path,source,function='f',pointer_model='virtual') as machine:
        assert machine.invoke(39)==47


@pytest.mark.parametrize('target',TARGETS)
def test_stack_narrow_integer_carriers_honor_extension_attributes(tmp_path,target):
    source = f'target triple = "{target}"\n'+DECLARATIONS+'''define { i32, i32 } @read(i32 %fixed, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %first = va_arg ptr %list, i32
  %second = va_arg ptr %list, i32
  %pair = insertvalue { i32, i32 } poison, i32 %first, 0
  %result = insertvalue { i32, i32 } %pair, i32 %second, 1
  ret { i32, i32 } %result
}
define { i32, i32 } @f(i8 %x) {
  %r = call { i32, i32 } (i32, ...) @read(i32 0, i8 signext %x, i8 zeroext %x)
  ret { i32, i32 } %r
}'''
    with font(tmp_path,source,function='f') as machine:
        assert machine.manifest.get('pointer_width',64)==(64 if target.startswith('wasm64') else 32)
        assert machine.invoke(128)==(0xffffff80,128)
        assert machine.invoke(127)==(127,127)


@pytest.mark.parametrize('target',TARGETS)
def test_raw_va_arg_in_helper_after_musttail_forwarding(tmp_path,target):
    source = target_source(target)+DECLARATIONS+'''define i64 @consume(ptr %list) {
  %small = va_arg ptr %list, i8
  %wide = va_arg ptr %list, i64
  %first = zext i8 %small to i64
  %result = add i64 %first, %wide
  ret i64 %result
}
define i64 @read(i32 %named, ...) {
  %list = alloca ptr
  %copy = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  call void @llvm.va_copy.p0(ptr %copy, ptr %list)
  %a = call i64 @consume(ptr %list)
  %b = call i64 @consume(ptr %copy)
  call void @llvm.va_end.p0(ptr %copy)
  call void @llvm.va_end.p0(ptr %list)
  %sum = add i64 %a, %b
  ret i64 %sum
}
define i64 @forward(i32 %named, ...) {
  %r = musttail call i64 (i32, ...) @read(i32 %named, ...)
  ret i64 %r
}
define i64 @f(i1 %indirect, i8 %x, i64 %y) {
  %target = select i1 %indirect, ptr @forward, ptr @read
  %r = call i64 (i32, ...) %target(i32 1, i8 %x, i64 %y)
  ret i64 %r
}'''
    with font(tmp_path,bitcode(source),function='f',limits=Limits(max_call_depth=3)) as machine:
        assert machine.invoke(0,9,23)==machine.invoke(1,9,23)==64


@pytest.mark.parametrize('target',TARGETS)
def test_stack_byval_payloads_are_copies_after_tail_forwarding(tmp_path,target):
    copy_pointer = '  %copy = load ptr, ptr %slot\n' if target in WASM_TARGETS else ''
    dest = '%copy' if copy_pointer else '%slot'
    source = target_source(target)+DECLARATIONS+f'''%Record = type {{ i32, ptr }}
@data = global i32 7
define i32 @read(ptr %original, ...) {{
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %slot = load ptr, ptr %list
{copy_pointer}  store i32 11, ptr {dest}
  %record = va_arg ptr %list, %Record
  %number = extractvalue %Record %record, 0
  %referent = extractvalue %Record %record, 1
  %value = load i32, ptr %referent
  %last = va_arg ptr %list, i32
  %uncopied = load i32, ptr %original
  %a = add i32 %number, %value
  %b = add i32 %last, %uncopied
  %result = add i32 %a, %b
  ret i32 %result
}}
define i32 @forward(ptr %original, ...) {{
  %r = musttail call i32 (ptr, ...) @read(ptr %original, ...)
  ret i32 %r
}}
define i32 @f(i1 %tail, i32 %x) {{
  %record = alloca %Record
  store i32 %x, ptr %record
  %field = getelementptr %Record, ptr %record, i32 0, i32 1
  store ptr @data, ptr %field
  %target = select i1 %tail, ptr @forward, ptr @read
  %r = call i32 (ptr, ...) %target(ptr %record, ptr byval(%Record) %record, i32 3)
  ret i32 %r
}}'''
    with font(tmp_path,source,function='f',limits=Limits(max_call_depth=3,max_memory_bytes=128)) as machine:
        assert machine.invoke(0,17)==machine.invoke(1,17)==38


@pytest.mark.parametrize('target',TARGETS)
def test_empty_variadic_area_does_not_supply_a_readable_slot(tmp_path,target):
    source = target_source(target)+DECLARATIONS+'''define i32 @read(i1 %read, ...) {
entry:
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  br i1 %read, label %consume, label %observe
consume:
  %bad = va_arg ptr %list, i8
  %result = zext i8 %bad to i32
  ret i32 %result
observe:
  %ptr = load ptr, ptr %list
  %null = icmp eq ptr %ptr, null
  %which = zext i1 %null to i32
  call void @llvm.va_end.p0(ptr %list)
  ret i32 %which
}
define i32 @f(i1 %take) {
  %r = call i32 (i1, ...) @read(i1 %take)
  ret i32 %r
}'''
    with font(tmp_path,source,function='f') as machine:
        assert machine.invoke(0)==int(target in WASM_TARGETS)
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(1)


@pytest.mark.parametrize('target',TARGETS)
def test_unnamed_carriers_expire_when_the_variadic_frame_returns(tmp_path,target):
    source = target_source(target)+DECLARATIONS+'''define ptr @escape(i32 %named, ...) {
  %list = alloca ptr
  call void @llvm.va_start.p0(ptr %list)
  %p = load ptr, ptr %list
  call void @llvm.va_end.p0(ptr %list)
  ret ptr %p
}
define i32 @f(i32 %value) {
  %p = call ptr (i32, ...) @escape(i32 0, i32 %value)
  %r = load i32, ptr %p
  ret i32 %r
}'''
    with font(tmp_path,source,function='f') as machine:
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(23)
