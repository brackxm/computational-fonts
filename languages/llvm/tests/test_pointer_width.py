# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Default-space 32-bit addresses, packed pointer storage and ILP32 frontends."""

import json
import shutil
import subprocess

import pytest
from llvmlite import binding as llvm

from test_bits_hints import bitcode
from test_llvm import LLVMError, Limits, WasmTrap, compile_ir, font


LAYOUT = 'target datalayout = "e-p:32:32-i64:64-n8:16:32"\n'


@pytest.mark.skipif(llvm.llvm_version_info<(22,),reason='named address-space layout requires LLVM 22')
def test_named_default_layout_is_honored():
    program = compile_ir('target datalayout = "e-p0(flat):32:32"\ndefine i8 @f() { ret i8 7 }')
    assert program.metadata['pointer_width']==32


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
@pytest.mark.parametrize('optimize',[False,True])
def test_four_byte_pointer_slots_and_callback_vectors(tmp_path,pointer_model,optimize):
    source = LAYOUT+'''%Slot = type { ptr, i8 }
@data = constant i8 13
@table = constant <2 x ptr> <ptr @left, ptr @right>, align 8
@source = constant %Slot { ptr @data, i8 7 }
declare void @llvm.memcpy.p0.p0.i32(ptr, ptr, i32, i1)
define i8 @left(i8 %v) { %r = add i8 %v, 5
  ret i8 %r }
define i8 @right(i8 %v) { %r = mul i8 %v, 3
  ret i8 %r }
define i8 @f(i1 %which, i8 %x) {
  %slot = alloca %Slot
  call void @llvm.memcpy.p0.p0.i32(ptr %slot, ptr @source, i32 8, i1 false)
  %payload = load ptr, ptr %slot, align 4
  %data = load i8, ptr %payload
  %byte = getelementptr %Slot, ptr %slot, i32 0, i32 1
  %added = load i8, ptr %byte
  %base = add i8 %x, %data
  %index = zext i1 %which to i32
  %function_slot = getelementptr <2 x ptr>, ptr @table, i32 0, i32 %index
  %function = load ptr, ptr %function_slot, align 4
  %out = call i8 %function(i8 %base)
  %result = add i8 %out, %added
  ret i8 %result
}'''
    with font(tmp_path,bitcode(source) if optimize else source,function='f',
              pointer_model=pointer_model,optimize=optimize) as machine:
        assert machine.manifest['pointer_width']==32
        assert machine.manifest['pointer_index_width']==32
        assert machine.manifest['indirect_calls'][0]['targets']==['left','right']
        assert machine.invoke(0,10)==35
        assert machine.invoke(1,10)==76


@pytest.mark.parametrize('index_width',[16,32])
def test_pointer_cast_gep_mask_and_signed_comparison_use_layout_width(tmp_path,index_width):
    source = f'target datalayout = "e-p:32:32:32:{index_width}"\n'+'''
declare ptr @llvm.ptrmask.p0.iWIDTH(ptr, iWIDTH)
define { i64, i1 } @f(i64 %bits, i64 %step) {
  %base = inttoptr i64 %bits to ptr
  %next = getelementptr i8, ptr %base, i64 %step
  %masked = call ptr @llvm.ptrmask.p0.iWIDTH(ptr %next, iWIDTH -4)
  %value = ptrtoint ptr %masked to i64
  %negative = icmp slt ptr %masked, null
  %r = insertvalue {i64, i1} poison, i64 %value, 0
  %out = insertvalue {i64, i1} %r, i1 %negative, 1
  ret {i64, i1} %out
}'''.replace('WIDTH',str(index_width))
    low = (1<<index_width)-1
    with font(tmp_path,source,function='f',pointer_model='virtual',optimize=True) as machine:
        for bits,step in ((0xa5a5ffffffff,5),(0xdeadbeef8000ffee,18),(0xffff7ffffffd,3)):
            expected = ((bits&0xffffffff&~low) | ((bits+step)&low))&~3
            assert machine.invoke(bits,step)==(expected,expected>>31)


def test_virtual_pointer_representation_retains_authority_and_alignment(tmp_path):
    source = LAYOUT+'''@data = global i8 41, align 16384
define i8 @f(i1 %trusted, i32 %raw) {
  %p = alloca ptr
  %number = ptrtoint ptr @data to i32
  store i32 %number, ptr %p, align 4
  %stored = load ptr, ptr %p, align 4
  %low = and i32 %number, 16383
  %aligned = icmp eq i32 %low, 0
  %external = inttoptr i32 %raw to ptr
  %selected = select i1 %trusted, ptr %stored, ptr %external
  %value = load i8, ptr %selected
  %answer = select i1 %aligned, i8 %value, i8 0
  ret i8 %answer
}'''
    with font(tmp_path,source,function='f',pointer_model='virtual') as machine:
        assert machine.manifest['virtual_address_shift']==14
        assert machine.invoke(1,0)==41
        with pytest.raises(WasmTrap,match='invalid_memory'): machine.invoke(0,16384)


@pytest.mark.parametrize('pointer_model',['opaque','virtual'])
def test_atomic_pointer_cells_use_four_byte_alignment(tmp_path,pointer_model):
    source = LAYOUT+'''@first = global i8 13
@second = global i8 31
define i8 @f(i1 %change) {
  %slot = alloca ptr, align 4
  store atomic ptr @first, ptr %slot monotonic, align 4
  %expected = select i1 %change, ptr @first, ptr null
  %pair = cmpxchg ptr %slot, ptr %expected, ptr @second monotonic monotonic, align 4
  %old = extractvalue {ptr, i1} %pair, 0
  %new = load atomic ptr, ptr %slot monotonic, align 4
  %a = load i8, ptr %old
  %b = load i8, ptr %new
  %result = add i8 %a, %b
  ret i8 %result
}'''
    with font(tmp_path,source,function='f',pointer_model=pointer_model) as machine:
        assert machine.invoke(0)==26
        assert machine.invoke(1)==44


@pytest.mark.parametrize('family',['masked','masked-pointer-alignment','vp'])
def test_predicated_pointer_vector_memory_uses_four_byte_lanes(tmp_path,family):
    header = LAYOUT+'''@first = constant i8 21
@second = constant i8 37
@table = constant <2 x ptr> <ptr @first, ptr @second>, align 8
'''
    if family=='vp':
        header += 'declare <2 x ptr> @llvm.vp.load.v2p0.p0(ptr, <2 x i1>, i32)\n'
        load = 'call <2 x ptr> @llvm.vp.load.v2p0.p0(ptr align 8 @table, <2 x i1> %mask, i32 2)'
    elif family=='masked-pointer-alignment':
        header += 'declare <2 x ptr> @llvm.masked.load.v2p0.p0(ptr, <2 x i1>, <2 x ptr>)\n'
        load = 'call <2 x ptr> @llvm.masked.load.v2p0.p0(ptr align 8 @table, <2 x i1> %mask, <2 x ptr> poison)'
    else:
        header += 'declare <2 x ptr> @llvm.masked.load.v2p0.p0(ptr, i32, <2 x i1>, <2 x ptr>)\n'
        load = 'call <2 x ptr> @llvm.masked.load.v2p0.p0(ptr @table, i32 8, <2 x i1> %mask, <2 x ptr> poison)'
    source = header+f'''define i8 @f(i1 %which) {{
  %other = xor i1 %which, true
  %m0 = insertelement <2 x i1> poison, i1 %other, i32 0
  %mask = insertelement <2 x i1> %m0, i1 %which, i32 1
  %loaded = {load}
  %ptr = extractelement <2 x ptr> %loaded, i1 %which
  %r = load i8, ptr %ptr
  ret i8 %r
}}'''
    with font(tmp_path,source,function='f') as machine:
        assert machine.invoke(0)==21
        assert machine.invoke(1)==37


def test_relative_relocation_keeps_its_32_bit_origin(tmp_path):
    source = LAYOUT+'''@data = constant i8 83
@slot = constant i32 trunc (i64 sub (i64 ptrtoint (ptr @data to i64),
                                    i64 ptrtoint (ptr @slot to i64)) to i32)
declare ptr @llvm.load.relative.i32(ptr, i32)
define i8 @f() {
  %p = call ptr @llvm.load.relative.i32(ptr @slot, i32 0)
  %r = load i8, ptr %p
  ret i8 %r
}'''
    with font(tmp_path,source,function='f',pointer_model='virtual') as machine:
        assert machine.invoke()==83


def test_c_library_sizes_follow_pointer_width_and_calloc_checks_32_bit_overflow(tmp_path):
    source = LAYOUT+'''@source = constant [4 x i8] [i8 65, i8 66, i8 67, i8 0]
declare ptr @calloc(i32, i32)
declare void @free(ptr)
declare ptr @__memcpy_chk(ptr, ptr, i32, i32)
declare i32 @strnlen(ptr, i32)
define i32 @f(i32 %count) {
  %p = call ptr @calloc(i32 %count, i32 4)
  %null = icmp eq ptr %p, null
  br i1 %null, label %empty, label %live
empty:
  ret i32 19
live:
  %ignored = call ptr @__memcpy_chk(ptr %p, ptr @source, i32 4, i32 4)
  %len = call i32 @strnlen(ptr %p, i32 4)
  call void @free(ptr %p)
  ret i32 %len
}'''
    with font(tmp_path,source,function='f',limits=Limits(max_heap_alloc_bytes=8)) as machine:
        assert machine.invoke(1)==machine.invoke(2)==3
        assert machine.invoke(0)==machine.invoke(0x40000001)==19
    with pytest.raises(LLVMError,match='size_t32'):
        compile_ir(source.replace('i32 @strnlen(ptr, i32)','i64 @strnlen(ptr, i32)')
                         .replace('%len = call i32 @strnlen','%bad = call i64 @strnlen')
                         .replace('ret i32 %len','%len = trunc i64 %bad to i32\n  ret i32 %len'),function='f')


def test_clang_win32_inalloca_from_cpp(tmp_path):
    clang = shutil.which('clang')
    if not clang: pytest.skip('Clang unavailable')
    source = tmp_path/'arguments.cpp'
    source.write_text('''struct Widget {
    unsigned value;
    Widget(unsigned x) : value(x) {}
    Widget(const Widget &other) : value(other.value + 2) {}
    ~Widget() {}
};
__declspec(noinline) static unsigned sum(Widget a, Widget b) {
    return a.value + b.value * 3;
}
extern "C" unsigned f(unsigned seed) {
    Widget a(seed);
    return sum(a, Widget(4));
}
''')
    output = subprocess.run([clang,'-target','i686-pc-windows-msvc','-fno-exceptions','-fno-rtti',
                             '-O0','-emit-llvm','-S',str(source),'-o','-'],check=True,capture_output=True,text=True)
    assert 'alloca inalloca' in output.stdout
    assert 'x86_thiscallcc' in output.stdout
    with font(tmp_path,output.stdout,function='f') as machine:
        for value in (0,31,0xffffffff):
            assert machine.invoke(value)==((value+14)&0xffffffff)


@pytest.mark.parametrize('target',['i386-unknown-linux-gnu','wasm32-unknown-unknown'])
def test_clang_32_bit_aggregate_and_callback_matches_c_reference(tmp_path,target):
    clang = shutil.which('clang')
    if not clang: pytest.skip('Clang unavailable')
    source = tmp_path/'aggregate.c'
    source.write_text('''struct Input { unsigned value; unsigned *target; };
struct Result { unsigned sum; unsigned width; };
__attribute__((noinline)) static unsigned increment(unsigned x) { return x + 3; }
__attribute__((noinline)) static unsigned multiply(unsigned x) { return x * 5; }
typedef unsigned (*Callback)(unsigned);
__attribute__((noinline)) static struct Result apply(struct Input in, Callback callback) {
    return (struct Result){callback(in.value) + *in.target, sizeof(void *)};
}
unsigned f(unsigned value, unsigned choose) {
    unsigned other = value ^ 11;
    struct Result result = apply((struct Input){value, &other}, choose ? increment : multiply);
    return result.sum + result.width;
}
''')
    command = [clang,'-target',target,'-O0','-ffreestanding']
    ir = subprocess.run(command+['-emit-llvm','-S',str(source),'-o','-'],check=True,capture_output=True,text=True)
    cases = [(0,0),(7,1),(31,0),(0xffffffff,1)]
    expected = [((x+3 if choose else 5*x)+(x^11)+4)&0xffffffff for x,choose in cases]
    with font(tmp_path,ir.stdout,function='f',optimize=True) as machine:
        assert [machine.invoke(*args) for args in cases]==expected
    node,linker = shutil.which('node'),shutil.which('wasm-ld')
    if target.startswith('wasm32') and node and linker:
        llvm.initialize_all_targets()
        llvm.initialize_all_asmprinters()
        with llvm.parse_assembly(ir.stdout) as module:
            module.verify()
            try: wasm = llvm.Target.from_triple(target)
            except RuntimeError: return
            obj = tmp_path/'reference.o'
            with wasm.create_target_machine() as backend:
                obj.write_bytes(backend.emit_object(module))
        binary = tmp_path/'reference.wasm'
        subprocess.run([linker,'--no-entry','--export=f',str(obj),'-o',str(binary)],check=True,capture_output=True)
        script = '''const fs = require("fs");
const i = new WebAssembly.Instance(new WebAssembly.Module(fs.readFileSync(process.argv[1])));
console.log(JSON.stringify(JSON.parse(process.argv[2]).map(a => i.exports.f(...a) >>> 0)));'''
        reference = subprocess.run([node,'-e',script,str(binary),json.dumps(cases)],check=True,capture_output=True,text=True)
        assert json.loads(reference.stdout)==expected
