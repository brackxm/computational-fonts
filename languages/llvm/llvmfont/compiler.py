# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Verified LLVM -> predicated, bounded SSA -> shared Boolean circuits -> GSUB.

Runtime arguments never enter this module. Every dynamic operation produces
wires, including control, poison, memory addressing and execution-limit flags.
"""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from itertools import chain
from pathlib import Path
import re
import shutil
import subprocess
import time
from collections import Counter
from tempfile import TemporaryFile
from typing import NamedTuple

from llvmlite import binding as llvm
from fontcircuit.gsub.circuit import Circuit, Value, ResourceLimit, emit_font

from . import inline_asm
from .bitcode import (
    BYTE_TYPE_BASE, BitcodeError, CAST_FAST_MATH_FLAGS, DENORMAL_ATTR_NAMES, DENORMAL_MODES, DIRECTIONAL_SPLICE,
    LIFETIME_NAMES, MASKED_WITH_ALIGNMENT, MAX_BYTE_WIDTH, MODERN_ATTRIBUTE_KINDS, NativeByteBitcodeRequired,
    function_attribute_markers,
    normalize_null_pointer_layout, preserve_byte_types_bitcode, preserve_intrinsic_names,
    preserve_modern_function_attributes_bitcode,
    preserve_newer_instructions, preserve_null_pointer_layout_bitcode, temporary_intrinsic_name,
)
from .floating_literals import FORMATS as FLOAT_LITERAL_FORMATS, FloatingLiteralError, normalize_floating_literals


class LLVMError(ValueError):
    """Invalid LLVM or an explicitly unsupported construct."""


MAX_SOURCE_BYTES = 1 << 20
MAX_ENTRY_INPUT_BITS = (65535-3)//2  # At least two glyphs per argument bit.


@dataclass(frozen=True)
class Limits:
    max_steps: int = 16  # basic-block transitions per invocation, including entry
    max_call_depth: int = 3
    max_memory_bytes: int = 64
    max_dynamic_alloca_bytes: int = 16
    max_heap_alloc_bytes: int = 16
    max_gates: int = 24000
    max_lowered_instructions: int = 20000
    max_indirect_targets: int = 16
    max_initializers: int = 32
    max_destructors: int = 16
    max_finalizer_steps: int = 16
    max_tail_calls: int = 16

    def __post_init__(self):
        for name, maximum in [('max_steps', 128), ('max_call_depth', 8),
                              ('max_memory_bytes', 4096), ('max_dynamic_alloca_bytes',4096),
                              ('max_heap_alloc_bytes',4096), ('max_gates', 32000),
                              ('max_lowered_instructions', 1000000), ('max_indirect_targets',256),
                              ('max_initializers',256), ('max_destructors',128), ('max_finalizer_steps',128),
                              ('max_tail_calls',128)]:
            value = getattr(self, name)
            if type(value) is not int or not 1 <= value <= maximum:
                raise LLVMError(f'{name} must be between 1 and {maximum}')


@dataclass(frozen=True)
class Scalar:
    value: Value
    poison: int = 0
    provenance: PointerByte | None = None
    origins: tuple[PointerOrigin,...] = ()
    byte_parts: tuple[Scalar,...] = ()  # Per-bit state for bytes shared by packed lanes.
    raw_bytes: tuple[Scalar,...] = ()  # Low bytes first, with a partial final byte for odd widths.


@dataclass(frozen=True)
class Pointer:
    object: Value  # finite allocation identity; zero carries no allocation
    offset: Value  # signed, 64-bit byte offset
    poison: int = 0
    origins: tuple[PointerOrigin,...] = ()


@dataclass(frozen=True)
class PointerOrigin:
    """Allocation authority carried alongside virtual address bits."""
    object: Value
    valid: int = 1


@dataclass(frozen=True)
class PointerByte:
    """Pointer payload stored as a byte or a bit at its original position."""
    pointer: Pointer
    lane: Value
    valid: int = 1
    bit: Value | None = None


def split_top(text):
    """Split canonical LLVM syntax at commas outside nested types/values."""
    parts, start, depth, quoted, escape = [], 0, 0, False, False
    for i, char in enumerate(text):
        if quoted:
            if escape: escape = False
            elif char == '\\': escape = True
            elif char == '"': quoted = False
        elif char == '"': quoted = True
        elif char in '[{(<': depth += 1
        elif char in ']})>': depth -= 1
        elif char == ',' and depth == 0:
            parts.append(text[start:i].strip()); start = i+1
    parts.append(text[start:].strip())
    return parts


def integer_width(typ):
    match = re.fullmatch(r'i([1-9][0-9]*)', str(typ))
    width = int(match[1]) if match else 0
    if not (1<=width<=128 or width==256): raise LLVMError(f'unsupported integer type: {typ}')
    return width


FLOAT_BIT_WIDTHS = {'half':16,'float':32,'double':64}
FLOAT_STORAGE_WIDTHS = {name:fmt[0] for name,fmt in FLOAT_LITERAL_FORMATS.items()} | {'ppc_fp128':128}
EXTENDED_FLOAT_TYPES = FLOAT_STORAGE_WIDTHS.keys()-FLOAT_BIT_WIDTHS.keys()
BYTE_TYPES_METADATA = '!fontcircuit.byte.types'
BYTE_CAST_METADATA = '!fontcircuit.byte.cast'
BYTE_CARRIER = re.compile(r'i([1-9][0-9]{3})')
INTEGER_RANGE_ATTRIBUTE = re.compile(r'\brange\(i([1-9][0-9]*) (-?\d+), (-?\d+)\)')
CONSTANT_SCALAR_BITS = r'(?:i[1-9][0-9]*|'+'|'.join(FLOAT_STORAGE_WIDTHS)+')'
CONSTANT_ELEMENT_TYPE = rf'(?:ptr|{CONSTANT_SCALAR_BITS})'
CONSTANT_VALUE_TYPE = rf'(?:<(?:vscale x )?[1-9][0-9]* x {CONSTANT_ELEMENT_TYPE}>|{CONSTANT_ELEMENT_TYPE})'


def bit_width(typ):
    """Scalar storage width, including exact floating-point encodings."""
    return FLOAT_STORAGE_WIDTHS.get(str(typ)) or byte_width(typ) or integer_width(typ)


def byte_width(typ):
    carrier = BYTE_CARRIER.fullmatch(str(typ))
    width = int(carrier[1])-BYTE_TYPE_BASE if carrier else 0
    return width if 1<=width<=MAX_BYTE_WIDTH else 0


def is_byte_value_type(typ):
    return bool(byte_width(next(iter(typ.elements)) if typ.is_vector else typ))


def named_symbol_key(name):
    """Keep ordinary names concise; quote names that could collide with slots."""
    if re.fullmatch(r'[-a-zA-Z$._][-a-zA-Z$._0-9]*',name): return name
    escaped = ''.join(chr(b) if 32<=b<127 and b not in (34,92) else f'\\{b:02X}' for b in name.encode('utf-8'))
    return '@"'+escaped+'"'


def symbol_spelling(key):
    return key if key.startswith('@') else '@'+key


def array_length(typ):
    # llvmlite 0.46's element_count uses LLVMGetArrayLength, which truncates
    # LLVM's 64-bit array lengths to 32 bits. Read the verified type spelling.
    return int(re.match(r'\[(\d+) x ',str(typ))[1])


def callee_span(text):
    tokens = r'[@%](?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+)|"(?:[^"\\]|\\.)*"|\b(?:null|poison|undef)\b'
    for token in re.finditer(tokens,text):
        if token[0].startswith('"'): continue
        opening = re.match(r'\s*\(',text[token.end():])
        if not opening: continue
        # A named result type can precede an explicit function parameter list.
        suffix = mask_strings(text[token.end():])
        if token[0].startswith('%') and re.match(r'\s*\([^()]*\)\s*(?:[@%]|(?:null|poison|undef)\b)',suffix):
            continue
        return token.start(),token.end()+opening.end()
    raise LLVMError('unsupported call syntax')


def call_parts(inst, *, text=None):
    if text is None: text = rhs_text(inst)
    callee_start,start = callee_span(text)
    depth,quoted,escape = 1,False,False
    for end in range(start,len(text)):
        if quoted:
            if escape: escape = False
            elif text[end]=='\\': escape = True
            elif text[end]=='"': quoted = False
            continue
        if text[end]=='"': quoted = True
        elif text[end]=='(': depth += 1
        elif text[end]==')': depth -= 1
        if depth==0:
            bundles = []
            tail = text[end+1:]
            opening = re.search(r'\[',mask_strings(tail))
            if opening:
                callee = list(inst.operands)[-1]
                depth,quoted,escape = 1,False,False
                for close in range(opening.end(),len(tail)):
                    char = tail[close]
                    if quoted:
                        if escape: escape = False
                        elif char=='\\': escape = True
                        elif char=='"': quoted = False
                    elif char=='"': quoted = True
                    elif char=='[': depth += 1
                    elif char==']': depth -= 1
                    if depth==0: break
                if depth: raise LLVMError('unterminated call operand bundles')
                for bundle in split_top(tail[opening.end():close]):
                    match = re.fullmatch(r'"((?:[^"\\]|\\.)*)"\((.*)\)',bundle,re.S)
                    if not match: raise LLVMError('unsupported call operand bundle syntax')
                    bundles.append((match[1],split_top(match[2]) if match[2].strip() else []))
                if (callee.value_kind.name!='function' or callee.name!='llvm.assume') and not (
                        len(bundles)==1 and bundles[0][0]=='preallocated' and len(bundles[0][1])==1):
                    raise LLVMError('call operand bundles are supported only on llvm.assume or preallocated calls')
            return text[:callee_start],split_top(text[start:end]) if text[start:end].strip() else [],bundles
    raise LLVMError('unsupported call syntax')


def call_operands(inst):
    operands = list(inst.operands)
    if inst.opcode=='invoke': operands = operands[:-3]+operands[-1:]
    if len(operands)>1 and str(operands[-2].type)=='token':
        _,_,bundles = call_parts(inst)
        if bundles and bundles[0][0]=='preallocated': return operands[:-2]+operands[-1:]
    return operands


def syntax_text(text):
    """Identifiers may legally be named %volatile, %noundef, @range, etc."""
    text = re.sub(r'[%@](?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+)','',text)
    return mask_strings(text)


def nofpclass_mask(attributes):
    if 'nofpclass' not in attributes: return 0
    match = re.search(r'\bnofpclass\(([^)]+)\)',attributes)
    if not match: return 0
    mask = 0
    for token in match[1].split():
        mask |= int(token) if token.isdecimal() else FLOAT_CLASS_MASKS[token]
    return mask


def mask_strings(text):
    """Hide string contents while preserving offsets into canonical LLVM text."""
    return re.sub(r'"(?:[^"\\]|\\.)*"',lambda match:' '*len(match[0]),text)


DENORMAL_FPENV_ATTR = re.compile(r'(?<![-a-zA-Z0-9$._%@!])denormal_fpenv\s*\(([^()]*)\)',re.ASCII)
FUNCTION_FLAG_SPELLINGS = {'nooutline':'nooutline','noipa':'llvmfont.noipa',
                           'nocreateundeforpoison':'llvmfont.nocreateundeforpoison'}
MODERN_FUNCTION_FLAG = re.compile(
    r'(?<![-a-zA-Z0-9$._%@!])('+'|'.join(FUNCTION_FLAG_SPELLINGS)+r')(?![-a-zA-Z0-9$._]|\s*:)')
STRING_ATTRIBUTES = re.compile(r'"((?:[^"\\]|\\.)*)"(?:="((?:[^"\\]|\\.)*)")?')
DENORMAL_FPENV_MODES = dict(zip(('ieee','preservesign','positivezero','dynamic'),DENORMAL_MODES))
DENORMAL_MODE_PAIR = r'(ieee|preservesign|positivezero|dynamic)(?:\s*\|\s*(ieee|preservesign|positivezero|dynamic))?'
DENORMAL_FPENV_BODY = re.compile(
    rf'\s*(?:{DENORMAL_MODE_PAIR}\s*(?:,\s*(?:float\s*:\s*{DENORMAL_MODE_PAIR})?)?'
    rf'|float\s*:\s*{DENORMAL_MODE_PAIR})\s*',re.ASCII)


def denormal_fpenv_modes(body):
    match = DENORMAL_FPENV_BODY.fullmatch(body)
    if not match: raise LLVMError('invalid denormal_fpenv attribute')
    output,input_,float_output,float_input,only_output,only_input = match.groups()
    output = output or 'ieee'
    generic = (DENORMAL_FPENV_MODES[output],DENORMAL_FPENV_MODES[input_ or output])
    float_output,float_input = float_output or only_output,float_input or only_input
    if float_output is None: return generic,generic
    return generic,(DENORMAL_FPENV_MODES[float_output],DENORMAL_FPENV_MODES[float_input or float_output])


def preserve_modern_function_attributes_text(source):
    """Carry first-class attributes through an LLVM reader predating them."""
    if not any(name in source for name in ('denormal_fpenv',*FUNCTION_FLAG_SPELLINGS)): return source,{}
    quoted = []

    def hide(match):
        spelling = match[0]
        if spelling.startswith(';'): return ' '*len(spelling)
        quoted.append(spelling[1:-1])
        # Quotes inside or between attribute tokens are invalid syntax.
        return '\0'*len(spelling)

    syntax = re.sub(r'"(?:[^"\\]|\\.)*"|;[^\n\r]*',hide,source)
    matches = sorted((*DENORMAL_FPENV_ATTR.finditer(syntax),*MODERN_FUNCTION_FLAG.finditer(syntax)),key=lambda m:m.start())
    if not matches: return source,{}
    occupied = {re.sub(r'\\([a-fA-F0-9]{2})',lambda match: chr(int(match[1],16)),value)
                for value in quoted}
    markers = function_attribute_markers(occupied)
    pieces,position = [],0
    for match in matches:
        if match.re is DENORMAL_FPENV_ATTR:
            name = 'denormal_fpenv'
            generic,f32 = denormal_fpenv_modes(match[1])
            value = ','.join((*generic,*f32))
        else:
            name,value = match[1],'1'
        pieces.extend((source[position:match.start()],f'"{markers[name]}"="{value}"'))
        position = match.end()
    return ''.join((*pieces,source[position:])),markers


def restore_modern_function_attributes_text(module, markers, *, upgrade_legacy=False):
    """Validate placement and replace placeholders with the reader's supported attributes."""
    denormal_groups = set()

    def group(match):
        strings = dict(STRING_ATTRIBUTES.findall(match[2]))
        selected = {name:strings[marker] for name,marker in markers.items() if marker in strings}
        if not selected: return match[0]
        replaced = {markers[name] for name in selected}
        attrs = []
        for name,spelling in FUNCTION_FLAG_SPELLINGS.items():
            if name in selected:
                replaced.add(spelling)
                attrs.append(f'"{spelling}"')
        if 'denormal_fpenv' in selected:
            denormal_groups.add(match[1])
            replaced.update(DENORMAL_ATTR_NAMES)
            modes = selected['denormal_fpenv'].split(',')
            generic,f32 = ','.join(modes[:2]),','.join(modes[2:])
            if upgrade_legacy: generic,f32 = upgrade_denormal_settings(strings,generic,f32)
            attrs.append(f'"{DENORMAL_ATTR_NAMES[0]}"="{generic}"')
            if f32!=generic: attrs.append(f'"{DENORMAL_ATTR_NAMES[1]}"="{f32}"')
        retained = STRING_ATTRIBUTES.sub(lambda item: '' if item[1] in replaced else item[0],match[2]).strip()
        return f'attributes #{match[1]} = {{ {" ".join(filter(None,(retained,*attrs)))} }}'

    text = re.sub(r'^attributes #(\d+) = \{(.*)\}$',group,str(module),flags=re.M)
    names = {marker:name for name,marker in markers.items()}
    for match in STRING_ATTRIBUTES.finditer(text):
        if match[2] is not None and match[1] in names:
            raise LLVMError(f'{names[match[1]]} requires a function attribute position')
    if denormal_groups:
        for line in text.splitlines():
            if '#' not in line or line.lstrip().startswith((';','define ','declare ','attributes ')): continue
            if any(slot in denormal_groups for slot in re.findall(r'\s#(\d+)\b',mask_strings(line))):
                raise LLVMError('denormal_fpenv attribute may only apply to function declarations and definitions')
    return text


def upgrade_denormal_settings(strings, generic, f32):
    # LLVM 23 upgrades valid legacy strings on bitcode import, even if
    # the bitcode also contains the new attribute.
    legacy = []
    for key in DENORMAL_ATTR_NAMES:
        if key not in strings:
            legacy.append(None)
            continue
        output,_,input_ = strings[key].partition(',')
        output = DENORMAL_FPENV_MODES.get(output or 'ieee',output)
        input_ = DENORMAL_FPENV_MODES.get(input_,input_) or output
        legacy.append(f'{output},{input_}' if output in DENORMAL_MODES and input_ in DENORMAL_MODES else None)
    if any(legacy):
        generic = legacy[0] or 'ieee,ieee'
        f32 = legacy[1] or generic
    return generic,f32


def rhs_text(inst):
    return re.sub(r'^\s*%(?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+)\s*=\s*','',str(inst)).strip()


def aggregate_indices(inst):
    first_index = 2 if inst.opcode=='insertvalue' else 1
    return tuple(int(part) for part in split_top(rhs_text(inst))[first_index:] if not part.startswith('!'))


def integer_flags(inst):
    modifiers = re.match(r'\w+((?:\s+(?:nsw|nuw|exact|disjoint)\b)*)',rhs_text(inst))[1]
    return frozenset(modifiers.split())


def metadata_tags(inst):
    return {part.split()[0] for part in split_top(rhs_text(inst)) if part.startswith('!')}


ARM32_AAPCS_CONVENTIONS = frozenset(('arm_aapcscc','arm_aapcs_vfpcc'))
ARM32_AAPCS_ENVS = frozenset(('eabi','eabihf','gnueabi','gnueabihf','gnueabihft64','musleabi','musleabihf','android'))
CLOSED_CALLING_CONVENTIONS = ARM32_AAPCS_CONVENTIONS | {
    'ccc', 'fastcc', 'coldcc', 'ghccc', 'preserve_mostcc', 'preserve_allcc', 'preserve_nonecc',
    'cxx_fast_tlscc', 'swiftcc', 'tailcc', 'swifttailcc', 'x86_64_sysvcc', 'win64cc', 'x86_vectorcallcc', 'x86_regcallcc',
    'x86_stdcallcc', 'x86_fastcallcc', 'x86_thiscallcc',
    'aarch64_vector_pcs', 'aarch64_sve_vector_pcs',
}
X86_64_VARIADIC_CONVENTIONS = {'x86_64_sysvcc':'sysv', 'win64cc':'win64'}
WASM_VA_LIST_ABIS = frozenset(('wasm32','wasm64'))
MIPS_VA_LIST_ABIS = frozenset(('mips_o32','mips_n32','mips_n64'))
HEXAGON_VA_LIST_ABIS = frozenset(('hexagon','hexagon_musl'))
SPARC_VA_LIST_ABIS = frozenset(('sparc32','sparcv9'))
STACK_VA_LIST_ABIS = WASM_VA_LIST_ABIS | MIPS_VA_LIST_ABIS | SPARC_VA_LIST_ABIS | {
    'i386','win32','aapcs32','lanai','m68k','ppc64'}
RISCV_VA_LIST_ABIS = frozenset(('riscv32','riscv64'))
LOONGARCH_VA_LIST_ABIS = frozenset(('loongarch32','loongarch64'))
REGISTER_SAVE_VA_LIST_ABIS = RISCV_VA_LIST_ABIS | LOONGARCH_VA_LIST_ABIS
VARIADIC_BYVAL_ABIS = STACK_VA_LIST_ABIS | REGISTER_SAVE_VA_LIST_ABIS | HEXAGON_VA_LIST_ABIS | {
    'ppc32','sysv','systemz','windows_arm64'}
POINTER_VA_LIST_ABIS = STACK_VA_LIST_ABIS | REGISTER_SAVE_VA_LIST_ABIS | {'win64','darwin_arm64','windows_arm64','hexagon'}
BIG_ENDIAN_TARGETS = frozenset(('aarch64_be','armeb','thumbeb','bpfeb','lanai','m68k','mips','mips64',
                                'powerpc','powerpc64','riscv32be','riscv64be','s390x','sparc','sparcv9','tce'))


def calling_convention(text):
    syntax = syntax_text(text)
    match = re.search(r'\b(?:cc\s*\d+|[A-Za-z_][A-Za-z_0-9]*cc|(?:amdgpu|ptx|spir|spirv|aarch64|riscv|wasm)_[A-Za-z_0-9]+)\b',syntax)
    convention = match[0] if match else 'ccc'
    convention = {'cc0':'ccc','cc8':'fastcc'}.get(convention.replace(' ',''),convention)
    if convention not in CLOSED_CALLING_CONVENTIONS:
        raise LLVMError(f'unsupported calling convention: {convention}')
    return convention


VP_BINARY = frozenset(('add','sub','mul','and','or','xor','shl','lshr','ashr','udiv','sdiv','urem','srem'))
VP_SCALAR = {'abs':2,'smin':2,'smax':2,'umin':2,'umax':2,'bswap':1,'bitreverse':1,'ctpop':1,'ctlz':2,'cttz':2,
             'fshl':3,'fshr':3,'sadd.sat':2,'uadd.sat':2,'ssub.sat':2,'usub.sat':2}
VP_REDUCTIONS = frozenset(('add','mul','and','or','xor','smin','smax','umin','umax'))
VECTOR_SPLICES = frozenset(('splice','splice.left','splice.right'))
VECTOR_INTERLEAVE = re.compile(r'llvm\.vector\.(interleave|deinterleave)([2-8])(?:\.|$)')
VECTOR_OVERLOAD = r'(?:nx)?v[1-9][0-9]*'
INTEGER_VECTOR_OVERLOAD = VECTOR_OVERLOAD+r'i[1-9][0-9]*'
VECTOR_SHAPE = VECTOR_OVERLOAD+r'(?:i[1-9][0-9]*|p0|bf16|f(?:16|32|64|80|128)|ppcf128)'
VECTOR_OVERLOAD_SUFFIXES = {'ptr':'p0','half':'f16','bfloat':'bf16','float':'f32','double':'f64',
                            'x86_fp80':'f80','fp128':'f128','ppc_fp128':'ppcf128'}
VECTOR_WIRING = re.compile(r'llvm\.vector\.(reverse|splice(?:\.(?:left|right))?|(?:de)?interleave[2-8]|insert|extract)\.')
DIRECTIONAL_SPLICE_COMPAT = 'llvm.fontcircuit.vector.splice.'
MASKED_ALIGNMENT_COMPAT = 'llvm.fontcircuit.masked.'
MASKED_POINTER_ALIGNMENT_SUFFIX = '.align'
VP_FAULT_FIRST = 'llvm.vp.load.ff.'
VP_FAULT_FIRST_COMPAT = 'llvm.fontcircuit.vp.load.ff.'
LOOP_DEPENDENCE_MASK = re.compile(rf'llvm\.(?:fontcircuit\.)?loop\.dependence\.(raw|war)\.mask\.({VECTOR_OVERLOAD}i1)(?:\.(i[1-9][0-9]*))?')
MEMSET_PATTERN = 'llvm.experimental.memset.pattern.'
MEMSET_PATTERN_COMPAT = 'llvm.fontcircuit.experimental.memset.pattern.'
VP_FCMP_PREDICATES = frozenset('oeq ogt oge olt ole one ord uno ueq ugt uge ult ule une'.split())
FLOAT_ADD_SUB = frozenset(('fadd','fsub'))
FLOAT_BINARY = FLOAT_ADD_SUB | {'fmul','fdiv'}
FLOAT_MATH_OPS = FLOAT_BINARY | {'fneg','frem'}
FLOAT_CLASS_MASKS = {'snan':1,'qnan':2,'ninf':4,'nnorm':8,'nsub':16,'nzero':32,'pzero':64,
                     'psub':128,'pnorm':256,'pinf':512,'nan':3,'inf':516,'norm':264,'sub':144,'zero':96,'all':1023}
# Preserve the computed sign of zero, an allowed choice for nsz.
FLOAT_MATH_FLAGS = {'nnan':FLOAT_CLASS_MASKS['nan'],'ninf':FLOAT_CLASS_MASKS['inf'],'nsz':0}
FAST_MATH_FLAGS = re.compile(r'(?:(?:tail|musttail|notail)\s+)?\w+\s+((?:(?:fast|nnan|ninf|nsz|arcp|contract|afn|reassoc)\s+)+)')
GEP_PREFIX = re.compile(r'^getelementptr\s+((?:(?:inbounds|nuw|nusw)\s+)*)')
ICMP_PREDICATE = re.compile(r'\bicmp\s+(samesign\s+)?(\w+)')
FLOAT_FUSED = frozenset(('fma','fmuladd'))
FP128_ARITHMETIC = FLOAT_ADD_SUB | FLOAT_FUSED | {'fmul','fdiv','frem','sqrt'}
CONSTRAINED_ARITHMETIC = FLOAT_BINARY | FLOAT_FUSED | {'sqrt','frem'}
FLOAT_METADATA_CONTROLS = frozenset(('float_fptrunc_round','constrained_arithmetic','constrained_compare',
                                     'constrained_fpext','constrained_fptrunc','constrained_cast','constrained_round',
                                     'constrained_integer_round','constrained_minmax','constrained_ldexp',
                                     'constrained_powi'))
NOFPCLASS_INTRINSICS = frozenset(('constrained_cast','constrained_compare','constrained_round',
                                 'constrained_integer_round'))
FLOAT_ELEMENT_OVERLOAD = r'f(?:16|32|64)'
FLOAT_ELEMENT_WITH_BFLOAT = rf'(?:{FLOAT_ELEMENT_OVERLOAD}|bf16)'
FLOAT_OVERLOAD_WITH_BFLOAT = rf'(?:{VECTOR_OVERLOAD})?{FLOAT_ELEMENT_WITH_BFLOAT}'
FLOAT_IEEE_ELEMENT_OVERLOAD = rf'(?:{FLOAT_ELEMENT_WITH_BFLOAT}|f128)'
FLOAT_WITH_X87_ELEMENT = rf'(?:{FLOAT_IEEE_ELEMENT_OVERLOAD}|f80)'
FLOAT_WITH_X87 = rf'(?:{VECTOR_OVERLOAD})?{FLOAT_WITH_X87_ELEMENT}'
FLOAT_PAYLOAD_ELEMENT = rf'(?:{FLOAT_WITH_X87_ELEMENT}|ppcf128)'
FLOAT_PAYLOAD_OVERLOAD = rf'(?:{VECTOR_OVERLOAD})?{FLOAT_PAYLOAD_ELEMENT}'
FLOAT_NARROW_OVERLOADS = (rf'({VECTOR_OVERLOAD}|)(?:(?:f16|bf16)\.\1f(?:32|64|80|128)|'
                          r'f32\.\1f(?:64|80|128)|f64\.\1f(?:80|128)|f80\.\1f128)')
FLOAT_WIDEN_OVERLOADS = (rf'({VECTOR_OVERLOAD}|)(?:f(?:32|64)\.\1(?:f16|bf16)|f64\.\1f32|'
                         rf'f80\.\1{FLOAT_ELEMENT_WITH_BFLOAT}|f128\.\1(?:{FLOAT_ELEMENT_WITH_BFLOAT}|f80))')
VP_FLOAT_MINMAX = frozenset(('minimum','maximum','minnum','maxnum'))
VP_FLOAT_BINARY = FLOAT_BINARY | VP_FLOAT_MINMAX | {'frem'}
VP_FLOAT_PAYLOAD_OPS = frozenset(('fneg','fabs','fcmp','is.fpclass','copysign','select','merge'))
VP_FLOAT_ROUND = {'ceil':'ceil','floor':'floor','rint':'roundeven','nearbyint':'roundeven',
                  'round':'round','roundeven':'roundeven','roundtozero':'trunc'}
VP_FLOAT_INTEGER_ROUND = frozenset(('lrint','llrint'))
FLOAT_PRECISION_CASTS = frozenset(('fpext','fptrunc'))
FLOAT_MATH_FLAG_OPS = FLOAT_MATH_OPS | FLOAT_PRECISION_CASTS | {'fcmp'}
INT_TO_FLOAT_CASTS = frozenset(('sitofp','uitofp'))
INT_FLOAT_CASTS = INT_TO_FLOAT_CASTS | {'fptosi','fptoui'}
INT_TO_FLOAT_FLAGS = frozenset((*CAST_FAST_MATH_FLAGS,'fast'))
X87_STORAGE_WIDTH = 80
X87_FRACTION_WIDTH = 63
X87_IMPLICIT_WIDTH = X87_STORAGE_WIDTH-1
FLOAT_FRACTION_WIDTHS = {16:10,32:23,64:52,X87_IMPLICIT_WIDTH:X87_FRACTION_WIDTH,128:112}
BFLOAT_FRACTION_WIDTH = 7
BFLOAT_ONE_BITS = 0x3f80
FLOAT_ONE_BITS = {16:0x3c00,32:0x3f800000,64:0x3ff0000000000000,X87_IMPLICIT_WIDTH:0x3fff<<63,128:0x3fff<<112}
STATIC_IEEE_ROUNDING_MODE = re.compile(r'!"round\.(tonearest|tonearestaway|downward|upward|towardzero)"')
IEEE_ROUNDING_MODES = ('towardzero','tonearest','upward','downward','tonearestaway')
FP_ROUNDING_INTRINSICS = {
    'llvm.get.rounding':('i32',()), 'llvm.set.rounding':('void',('i32',)),
    'llvm.reset.fpenv':('void',()), 'llvm.reset.fpmode':('void',()),
}
X86_MXCSR_INTRINSICS = frozenset(('llvm.x86.sse.ldmxcsr','llvm.x86.sse.stmxcsr'))
X86_MXCSR_MASKED = 0x1f80
# Sticky flags, DAZ, rounding control and FTZ. Trap masks must stay set.
X86_MXCSR_MODELED_FIELDS = 0xe07f
X86_FP_STATUS_POSITIONS = (0,2,3,4,5)
X86_X87_DEFAULT_CONTROL = 0x037f
X86_X87_PRECISION_CONTROL = 0x0300
X86_X87_CONTROL_CONTEXT = 0x1000 | X86_X87_PRECISION_CONTROL
X86_X87_STATUS_CONTEXT = 0x7f42
# The seven x87 dwords of FNSTENV. LLVM and x86-64 glibc append MXCSR.
X86_X87_ENV_FIELDS = '{ i16, i16 }, { i16, i16 }, { i16, i16 }, i32, { i16, i16 }, i32, { i16, i16 }'
X86_32_C_FP_ENV_TYPE = '{ '+X86_X87_ENV_FIELDS+' }'
X86_FP_ENV_TYPE = '{ '+X86_X87_ENV_FIELDS+', i32 }'
X86_CPUS_WITHOUT_SSE = frozenset((
    'i386','i486','i586','i686','pentium','pentium-mmx','pentium_mmx',
    'pentiumpro','pentium_pro','pentium2','pentium_ii',
    'winchip-c6','winchip2','c3','k6','k6-2','k6-3','athlon','athlon-tbird','geode','lakemont',
))
X86_CPUS_WITH_SSE1 = frozenset((
    'pentium3','pentium3m','pentium_iii','pentium_iii_no_xmm_regs','c3-2',
    'athlon-4','athlon-xp','athlon-mp',
))
X86_SSE2_ENABLE = re.compile(
    r'\+(?:sse(?:2|3|4\.[12]|4a)|ssse3|avx\w*|avx10\.[12](?:-256|-512)?|'
    r'aes|pclmul|sha|sha512|sm3|sm4|gfni|vaes|vpclmulqdq|fma4?|f16c|xop)'
)
X86_FP_MODE_LIBRARY = frozenset(('fegetmode','fesetmode'))
LOONGARCH_FCSR_INTRINSICS = {
    'llvm.loongarch.movfcsr2gr':('i32',('i32',)),
    'llvm.loongarch.movgr2fcsr':('void',('i32','i32')),
}
ARM_FP_REGISTER_INTRINSICS = {
    f'llvm.{arch}.{op}.{register}': (typ,()) if op=='get' else ('void',(typ,))
    for arch,register,typ in (('arm','fpscr','i32'), ('aarch64','fpcr','i64'), ('aarch64','fpsr','i64'))
    for op in ('get','set')
}
AARCH64_FP_SYSREG_INTRINSICS = {
    'llvm.read_register.i64':('i64',('metadata',)),
    'llvm.read_volatile_register.i64':('i64',('metadata',)),
    'llvm.write_register.i64':('void',('metadata','i64')),
}
AARCH64_FP_SYSREG_NAMES = {
    'fpcr':'fpcr','s3_3_c4_c4_0':'fpcr','3:3:4:4:0':'fpcr',
    'fpsr':'fpsr','s3_3_c4_c4_1':'fpsr','3:3:4:4:1':'fpsr',
}
FP_ENVIRONMENT_INTRINSIC = re.compile(r'llvm\.(get|set)\.fp(env|mode)\.i([1-9][0-9]*)')
RISCV_FP_STATUS_POSITIONS = (4,3,2,1,0)
LOONGARCH_FP_STATUS_POSITIONS = (20,19,18,17,16)
LOONGARCH_FP_CAUSE_POSITIONS = (28,27,26,25,24)
LOONGARCH_FE_NOMASK_ENV = -257
# Arm status fields shared by FPSCR and FPSR outside the five C exception flags.
ARM_FP_STATUS_CONTEXT = (0x1f<<27) | (1<<7)
ARM_FP_EXCEPTION_ENABLES = 0x1f00
AARCH64_FZ16_BIT = 19
AARCH64_FZ16 = 1<<AARCH64_FZ16_BIT
# AArch32 context in FPCR and the parts of each register glibc preserves.
AARCH64_FPCR_CONTEXT = (3<<20) | (7<<16)
AARCH64_FPCR_DEFAULT_PRESERVE = (AARCH64_FPCR_CONTEXT | AARCH64_FZ16) & 0xfe0fe0f8
AARCH64_FPSR_DEFAULT_PRESERVE = ARM_FP_STATUS_CONTEXT & 0x0fffffe0
# Alternate half precision, default NaN, flush controls and optional alternate
# handling, merging and extended BF16 controls affect execution.
AARCH64_FPCR_UNSUPPORTED = (7<<24) | AARCH64_FZ16 | (1<<13) | 7
ARM_FPSCR_NZCV = 0xf0000000
ARM_FPSCR_STATUS = ARM_FP_STATUS_CONTEXT | 0x1f
# Alternate half precision, default NaN, flushing and legacy vector controls.
ARM_FPSCR_UNSUPPORTED = (7<<24) | (3<<20) | (1<<19) | (7<<16)
ARM_C_ROUNDING_ABI = ((0xc00000,0,0x400000,0x800000),1,-1)
X86_C_ROUNDING_ABI = ((0xc00,0,0x800,0x400),1,-1)
C_ROUNDING_LIBRARY = {'fegetround':('i32',()), 'fesetround':('i32',('i32',))}
# C FE_* values in LLVM mode order, followed by the failure return and the
# getter's representation of ties-away. None means return the rejected input.
LINUX_C_ROUNDING_ABIS = {
    ('i386','gnu'):X86_C_ROUNDING_ABI,
    ('x86_64','gnu'):X86_C_ROUNDING_ABI,
    ('x86_64','gnux32'):X86_C_ROUNDING_ABI,
    ('x86_64','musl'):((0xc00,0,0x800,0x400),-1,-1),
    ('aarch64','gnu'):ARM_C_ROUNDING_ABI,
    ('arm','gnueabihf'):ARM_C_ROUNDING_ABI,
    ('riscv32','gnu'):((1,0,3,2),None,4),
    ('riscv64','gnu'):((1,0,3,2),None,4),
    ('loongarch64','gnu'):((0x100,0,0x200,0x300),1,-1),
}
FP_STATUS_WIDTH = 5
FP_INVALID,FP_DIVBYZERO,FP_OVERFLOW,FP_UNDERFLOW,FP_INEXACT = range(FP_STATUS_WIDTH)
FP_OBSERVABLE_EXCEPTIONS = frozenset(('!"fpexcept.strict"','!"fpexcept.maytrap"'))
C_FP_STATUS_LIBRARY = {
    **{name:('i32',('i32',)) for name in ('feclearexcept','fetestexcept','feraiseexcept','fesetexcept')},
    **{name:('i32',('ptr','i32')) for name in ('fegetexceptflag','fesetexceptflag','fetestexceptflag')},
}
C_FP_ENVIRONMENT_LIBRARY = {name:('i32',('ptr',)) for name in
                            ('fegetenv','fesetenv','feholdexcept','feupdateenv','fegetmode','fesetmode')}
# Bit positions in invalid, divide-by-zero, overflow, underflow, and inexact
# order, the width of fexcept_t, and whether feraiseexcept raises extra inexact.
GLIBC_FP_STATUS_ABIS = {
    'i386':(X86_FP_STATUS_POSITIONS,16,False),
    'x86_64':(X86_FP_STATUS_POSITIONS,16,False),
    'aarch64':((0,1,2,3,4),32,True),
    'arm':((0,1,2,3,4),32,True),
    'riscv32':(RISCV_FP_STATUS_POSITIONS,32,False),
    'riscv64':(RISCV_FP_STATUS_POSITIONS,32,False),
    'loongarch64':(LOONGARCH_FP_STATUS_POSITIONS,32,True),
}
INTEGRAL_ROUNDING_POLICIES = {'tonearest':'roundeven','tonearestaway':'round',
                              'downward':'floor','upward':'ceil','towardzero':'trunc'}
INTEGRAL_ROUNDING_MODES = {policy:mode for mode,policy in INTEGRAL_ROUNDING_POLICIES.items()}
VP_FLOAT_CASTS = FLOAT_PRECISION_CASTS | INT_FLOAT_CASTS
VP_FLOAT_CONVERSIONS = VP_FLOAT_CASTS | VP_FLOAT_INTEGER_ROUND
FLOAT_EXTREMA_REDUCTIONS = {'fmin':'minnum','fmax':'maxnum','fminimum':'minimum','fmaximum':'maximum'}
FLOAT_REDUCTIONS = frozenset(('fadd','fmul')) | frozenset(FLOAT_EXTREMA_REDUCTIONS)
SYSV_GP_LIMIT = 48
SYSV_SSE_LIMIT = 176
SYSV_VA_LIST_TYPE = '{ i32, i32, ptr, ptr }'
WIN64_VA_SLOT_SIZE = 8
WINDOWS_ARM64_VA_REGISTER_BYTES = 64
AAPCS64_VA_LIST_TYPE = '{ ptr, ptr, ptr, i32, i32 }'
PPC32_VA_LIST_TYPE = '{ i8, i8, i16, ptr, ptr }'
PPC32_REGISTER_LIMITS = {'gp':8, 'fp':8, 'vector':12}
SYSTEMZ_VA_LIST_TYPE = '{ i64, i64, ptr, ptr }'
SYSTEMZ_REGISTER_LIMITS = {'gp':5, 'fp':4, 'vector':8}
SYSTEMZ_SAVE_OFFSETS = {'gp':16, 'fp':128}
HEXAGON_MUSL_VA_LIST_TYPE = '{ ptr, ptr, ptr }'
AAPCS64_REGISTER_LIMITS = {'gr':64,'vr':128}
AARCH64_STACK_ALIGNMENT = re.compile(r'\balignstack\(([0-9]+)\)')
RISCV_ABI_FLOAT_WIDTHS = {'riscv32':{'ilp32':0,'ilp32f':32,'ilp32d':64,'ilp32e':0},
                          'riscv64':{'lp64':0,'lp64f':32,'lp64d':64}}
LOONGARCH_ABI_NAMES = {'loongarch32':('ilp32s','ilp32f','ilp32d'),
                       'loongarch64':('lp64s','lp64f','lp64d')}
REGISTER_SAVE_ABI_NAMES = RISCV_ABI_FLOAT_WIDTHS | LOONGARCH_ABI_NAMES


def vp_memory_parts(name):
    if name.startswith((VP_FAULT_FIRST,VP_FAULT_FIRST_COMPAT)):
        return 'load.ff',name.rsplit('.',2)[-2],False
    parts = name.split('.')
    strided = parts[1]=='experimental'
    return parts[4 if strided else 2],parts[5 if strided else 3],strided


def overloaded_type(overload):
    scalable,lanes,element = re.fullmatch(r'(?:(nx)?v([1-9][0-9]*))?([ifp][0-9]+|bf16|ppcf128)',overload).groups()
    element = {'f16':'half','bf16':'bfloat','f32':'float','f64':'double','f80':'x86_fp80','f128':'fp128',
               'ppcf128':'ppc_fp128','p0':'ptr'}.get(element,element)
    return f'<{"vscale x " if scalable else ""}{lanes} x {element}>' if lanes else element


TYPE_METADATA_INTRINSICS = {'llvm.type.test':'type_test', 'llvm.public.type.test':'type_test',
                            'llvm.type.checked.load':'type_checked_load',
                            'llvm.type.checked.load.relative':'type_checked_load'}


PREALLOCATED_INTRINSICS = {
    'llvm.call.preallocated.setup':('token',('i32',)),
    'llvm.call.preallocated.arg':('ptr',('token','i32')),
    'llvm.call.preallocated.teardown':('void',('token',)),
}


def vector_wiring_name(name):
    if not name.startswith(DIRECTIONAL_SPLICE_COMPAT): return name
    suffix = re.sub(r'\.[1-9][0-9]*$', '',name.removeprefix(DIRECTIONAL_SPLICE_COMPAT))
    return 'llvm.vector.splice.'+suffix


def intrinsic_kind(name):
    if name in PREALLOCATED_INTRINSICS: return 'preallocated'
    if name=='llvm.swift.async.context.addr': return 'swift_async_context'
    if name=='llvm.eh.typeid.for.p0': return 'eh_typeid'
    if name in TYPE_METADATA_INTRINSICS: return TYPE_METADATA_INTRINSICS[name]
    if re.fullmatch(r'llvm\.load\.relative\.i[1-9][0-9]*',name): return 'load_relative'
    if re.fullmatch(r'llvm\.experimental\.constrained\.fcmps?\.'+FLOAT_PAYLOAD_OVERLOAD,name):
        return 'constrained_compare'
    if re.fullmatch(r'llvm\.experimental\.constrained\.fpext\.'+FLOAT_WIDEN_OVERLOADS,name):
        return 'constrained_fpext'
    if re.fullmatch(r'llvm\.experimental\.constrained\.fptrunc\.'+FLOAT_NARROW_OVERLOADS,name):
        return 'constrained_fptrunc'
    if (re.fullmatch(rf'llvm\.experimental\.constrained\.fpto[su]i\.({VECTOR_OVERLOAD}|)i[1-9][0-9]*\.\1{FLOAT_WITH_X87_ELEMENT}',name) or
            re.fullmatch(rf'llvm\.experimental\.constrained\.[su]itofp\.({VECTOR_OVERLOAD}|){FLOAT_WITH_X87_ELEMENT}\.\1i[1-9][0-9]*',name)):
        return 'constrained_cast'
    if (re.fullmatch(r'llvm\.(?:fabs|copysign)\.'+FLOAT_PAYLOAD_OVERLOAD,name) or
            re.fullmatch(r'llvm\.is\.fpclass\.'+FLOAT_PAYLOAD_OVERLOAD,name)):
        return 'float_bits'
    if re.fullmatch(r'llvm\.fptrunc\.round\.'+FLOAT_NARROW_OVERLOADS,name):
        return 'float_fptrunc_round'
    if re.fullmatch(r'llvm\.convert\.(?:to|from)\.fp16\.f(?:32|64)',name):
        return 'float_half_conversion'
    if re.fullmatch(r'llvm\.(?:fma|fmuladd)\.'+FLOAT_WITH_X87,name): return 'float_fma'
    if re.fullmatch(rf'llvm\.powi\.{FLOAT_WITH_X87}\.i[1-9][0-9]*',name): return 'float_powi'
    if re.fullmatch(r'llvm\.experimental\.constrained\.powi\.'+FLOAT_WITH_X87,name):
        return 'constrained_powi'
    if re.fullmatch(rf'llvm\.ldexp\.({VECTOR_OVERLOAD}|){FLOAT_WITH_X87_ELEMENT}\.\1i[1-9][0-9]*',name): return 'float_ldexp'
    if re.fullmatch(rf'llvm\.frexp\.({VECTOR_OVERLOAD}|){FLOAT_WITH_X87_ELEMENT}\.\1i[1-9][0-9]*',name): return 'float_frexp'
    if re.fullmatch(r'llvm\.sqrt\.'+FLOAT_WITH_X87,name): return 'float_sqrt'
    if re.fullmatch(r'llvm\.canonicalize\.'+FLOAT_WITH_X87,name): return 'float_canonicalize'
    constrained = re.fullmatch(r'llvm\.experimental\.constrained\.([a-z]+)\.'+FLOAT_PAYLOAD_OVERLOAD,name)
    if constrained:
        operation = constrained[1]
        if (operation in CONSTRAINED_ARITHMETIC and not name.endswith('ppcf128') and
                (operation in FP128_ARITHMETIC or not name.endswith('f128'))):
            return 'constrained_arithmetic'
        if operation in VP_FLOAT_MINMAX:
            return 'constrained_minmax'
    if re.fullmatch(rf'llvm\.experimental\.constrained\.ldexp\.({VECTOR_OVERLOAD}|){FLOAT_WITH_X87_ELEMENT}\.\1i[1-9][0-9]*',name):
        return 'constrained_ldexp'
    if re.fullmatch(r'llvm\.(?:floor|ceil|trunc|round|roundeven|rint|nearbyint)\.'+FLOAT_WITH_X87,name):
        return 'float_round'
    if re.fullmatch(rf'llvm\.ll?(?:round|rint)\.({VECTOR_OVERLOAD}|)i[1-9][0-9]*\.\1{FLOAT_WITH_X87_ELEMENT}',name):
        return 'float_integer_round'
    if re.fullmatch(r'llvm\.experimental\.constrained\.(?:floor|ceil|trunc|round|roundeven|rint|nearbyint)\.'+
                    FLOAT_WITH_X87,name):
        return 'constrained_round'
    if re.fullmatch(rf'llvm\.experimental\.constrained\.ll?(?:round|rint)\.i[1-9][0-9]*\.{FLOAT_WITH_X87_ELEMENT}',name):
        return 'constrained_integer_round'
    if re.fullmatch(rf'llvm\.fpto[su]i\.sat\.(?:{VECTOR_OVERLOAD})?i[1-9][0-9]*\.{FLOAT_WITH_X87}',name):
        return 'float_saturating'
    if re.fullmatch(r'llvm\.(?:minnum|maxnum|minimum|maximum|minimumnum|maximumnum)\.'+
                    FLOAT_PAYLOAD_OVERLOAD,name):
        return 'float_minmax'
    reduction = re.fullmatch(rf'llvm\.vector\.reduce\.(f[a-z]+)\.{VECTOR_OVERLOAD}({FLOAT_PAYLOAD_ELEMENT})',name)
    if reduction:
        op,element = reduction.groups()
        if op in FLOAT_EXTREMA_REDUCTIONS or (element!='ppcf128' and op in ('fadd','fmul')):
            return 'float_reduce'
    if name in ('llvm.invariant.start.p0','llvm.invariant.end.p0'): return 'invariant'
    if name=='llvm.experimental.noalias.scope.decl': return 'noalias_scope'
    if name in ('llvm.va_start.p0','llvm.va_end.p0','llvm.va_copy.p0'): return 'va_list'
    if (name in FP_ROUNDING_INTRINSICS or name in LOONGARCH_FCSR_INTRINSICS or
            name in ARM_FP_REGISTER_INTRINSICS or name in AARCH64_FP_SYSREG_INTRINSICS or
            name in X86_MXCSR_INTRINSICS or
            FP_ENVIRONMENT_INTRINSIC.fullmatch(name)):
        return 'fp_rounding_state'
    if name in ('llvm.var.annotation.p0.p0','llvm.ptr.annotation.p0.p0') or re.fullmatch(r'llvm\.annotation\.i[1-9][0-9]*\.p0',name): return 'annotation'
    if name in ('llvm.allow.runtime.check','llvm.allow.ubsan.check','llvm.experimental.widenable.condition'): return 'check_control'
    if name.startswith('llvm.is.constant.'): return 'constant_query'
    if re.fullmatch(r'llvm\.vscale\.i[1-9][0-9]*',name): return 'vscale'
    if re.fullmatch(r'llvm\.experimental\.get\.vector\.length\.i[1-9][0-9]*',name): return 'vector_length'
    if re.fullmatch(rf'llvm\.(?:experimental\.)?vector\.partial\.reduce\.add\.({INTEGER_VECTOR_OVERLOAD})(?:\.\1)?\.{INTEGER_VECTOR_OVERLOAD}',name):
        return 'partial_reduction'
    if re.fullmatch(r'llvm\.vector\.partial\.reduce\.fadd\.'
                    rf'{VECTOR_OVERLOAD}{FLOAT_WITH_X87_ELEMENT}\.{VECTOR_OVERLOAD}{FLOAT_WITH_X87_ELEMENT}',name):
        return 'partial_reduction'
    if re.fullmatch(r'llvm\.vp\.cttz\.elts\.i[1-9][0-9]*\.'+INTEGER_VECTOR_OVERLOAD,name): return 'vp_search'
    if re.fullmatch(r'llvm\.(?:memcpy|memmove)\.element\.unordered\.atomic\.p0\.p0\.i[1-9][0-9]*',name): return 'atomic_memory'
    if re.fullmatch(r'llvm\.memset\.element\.unordered\.atomic\.p0\.i[1-9][0-9]*',name): return 'atomic_memory'
    if VECTOR_ATOMIC_RMW.fullmatch(name): return 'atomic_vector_rmw'
    if re.fullmatch(rf'llvm\.experimental\.vector\.histogram\.(?:add|uadd\.sat|umax|umin)\.{VECTOR_OVERLOAD}p0\.i[1-9][0-9]*',name):
        return 'histogram'
    matrix_shape = rf'v[1-9][0-9]*(?:i[1-9][0-9]*|{FLOAT_WITH_X87_ELEMENT})'
    matrix_storage_shape = rf'(?:{matrix_shape}|v[1-9][0-9]*ppcf128)'
    if re.fullmatch(r'llvm\.matrix\.column\.major\.(?:load|store)\.'+matrix_storage_shape+r'\.i[1-9][0-9]*',name):
        return 'matrix_memory'
    if re.fullmatch(r'llvm\.matrix\.(?:transpose\.'+matrix_storage_shape+
                    r'|multiply\.'+matrix_shape+r'(?:\.'+matrix_shape+r'){2})',name):
        return 'float_matrix' if re.search(FLOAT_PAYLOAD_ELEMENT+r'$',name.split('.')[3]) else 'matrix'
    if re.fullmatch(r'llvm\.experimental\.cttz\.elts\.i[1-9][0-9]*\.'+INTEGER_VECTOR_OVERLOAD,name): return 'vector_search'
    if re.fullmatch(r'llvm\.experimental\.vector\.extract\.last\.active\.'+VECTOR_SHAPE,name): return 'vector_search'
    if re.fullmatch(rf'llvm\.experimental\.vector\.match\.{INTEGER_VECTOR_OVERLOAD}\.v[1-9][0-9]*i[1-9][0-9]*',name):
        return 'vector_search'
    if re.fullmatch(rf'llvm\.ptrmask\.(?:p0\.i[1-9][0-9]*|{VECTOR_OVERLOAD}p0\.{INTEGER_VECTOR_OVERLOAD})',name): return 'ptrmask'
    memory_payload = VECTOR_SHAPE
    pointer_vector = r'\.(?:nx)?v[1-9][0-9]*p0'
    if re.fullmatch(r'llvm\.experimental\.vp\.strided\.(?:load|store)\.'+memory_payload+r'\.p0\.i[1-9][0-9]*',name): return 'vp_memory'
    if re.fullmatch(r'llvm\.vp\.(?:load|store)\.'+memory_payload+r'\.p0',name): return 'vp_memory'
    if re.fullmatch(r'llvm\.(?:fontcircuit\.)?vp\.load\.ff\.'+memory_payload+r'\.p0',name): return 'vp_memory'
    if re.fullmatch(r'llvm\.vp\.(?:gather|scatter)\.'+memory_payload+pointer_vector,name): return 'vp_memory'
    vp_float = re.fullmatch(rf'llvm\.vp\.(.+)\.{VECTOR_OVERLOAD}({FLOAT_PAYLOAD_ELEMENT})',name)
    if vp_float:
        op,element = vp_float.groups()
        reduction_op = op[7:] if op.startswith('reduce.') else None
        if (op in VP_FLOAT_PAYLOAD_OPS or op in VP_FLOAT_MINMAX or reduction_op in FLOAT_EXTREMA_REDUCTIONS or
                element!='ppcf128' and (op in VP_FLOAT_ROUND or op in CONSTRAINED_ARITHMETIC or
                                        reduction_op in ('fadd','fmul'))):
            return 'vp_float'
    cast_overload = rf'{VECTOR_OVERLOAD}(?:{FLOAT_WITH_X87_ELEMENT}|i[1-9][0-9]*)'
    vp_cast = re.fullmatch(rf'llvm\.vp\.([a-z]+)\.{cast_overload}\.{cast_overload}',name)
    if vp_cast and vp_cast[1] in VP_FLOAT_CASTS: return 'vp_float'
    if re.fullmatch(rf'llvm\.vp\.ll?rint\.{INTEGER_VECTOR_OVERLOAD}\.{VECTOR_OVERLOAD}{FLOAT_WITH_X87_ELEMENT}',name):
        return 'vp_float'
    vp = re.fullmatch(r'llvm\.vp\.(.+)\.(?:nx)?v[1-9][0-9]*(?:i[1-9][0-9]*|p0)',name)
    if vp and (vp[1] in VP_BINARY or vp[1] in VP_SCALAR or vp[1] in ('select','merge','icmp') or
               vp[1].startswith('reduce.') and vp[1][7:] in VP_REDUCTIONS): return 'vp'
    if re.fullmatch(r'llvm\.vp\.(?:trunc|zext|sext)\.(?:nx)?v[1-9][0-9]*i[1-9][0-9]*\.(?:nx)?v[1-9][0-9]*i[1-9][0-9]*',name): return 'vp'
    if re.fullmatch(r'llvm\.vp\.ptrtoint\.(?:nx)?v[1-9][0-9]*i[1-9][0-9]*\.(?:nx)?v[1-9][0-9]*p0',name): return 'vp'
    if re.fullmatch(r'llvm\.vp\.inttoptr\.(?:nx)?v[1-9][0-9]*p0\.(?:nx)?v[1-9][0-9]*i[1-9][0-9]*',name): return 'vp'
    shape = VECTOR_SHAPE
    if re.fullmatch(r'llvm\.experimental\.vp\.(?:splat|reverse|splice)\.'+shape,name): return 'vp_structure'
    wiring_name = vector_wiring_name(name)
    wiring = VECTOR_WIRING.match(wiring_name)
    if wiring:
        types = shape+r'\.'+shape if wiring[1] in ('insert','extract') else shape
        if re.fullmatch(types,wiring_name[wiring.end():]): return 'vector_shape'
    if re.fullmatch(r'llvm\.stepvector\.(?:nx)?v[1-9][0-9]*i[1-9][0-9]*',name): return 'stepvector'
    if re.fullmatch(r'llvm\.get\.active\.lane\.mask\.(?:nx)?v[1-9][0-9]*i1\.i[1-9][0-9]*',name): return 'active_mask'
    if LOOP_DEPENDENCE_MASK.fullmatch(name): return 'dependence_mask'
    if name in ('llvm.trap','llvm.ubsantrap'): return 'terminate'
    if name in ('llvm.launder.invariant.group.p0','llvm.strip.invariant.group.p0'): return 'copy'
    if name.startswith('llvm.ssa.copy.'): return 'copy'
    if name=='llvm.prefetch.p0': return 'prefetch'
    if name in ('llvm.donothing','llvm.sideeffect','llvm.fake.use','llvm.reloc.none'): return 'noop'
    if name=='llvm.threadlocal.address.p0': return 'threadlocal'
    fixed = re.fullmatch(rf'llvm\.[su](?:mul|div)\.fix(?:\.sat)?\.(?:{VECTOR_OVERLOAD})?i([1-9][0-9]*)',name)
    if fixed and 1<=int(fixed[1])<=128: return 'fixed'
    if re.fullmatch(rf'llvm\.[su]cmp\.({VECTOR_OVERLOAD}|)i[1-9][0-9]*\.\1i[1-9][0-9]*',name):
        return 'threeway'
    if name.startswith(MASKED_ALIGNMENT_COMPAT):
        original = 'llvm.masked.'+name.removeprefix(MASKED_ALIGNMENT_COMPAT)
        original = original.removesuffix(MASKED_POINTER_ALIGNMENT_SUFFIX)
        return intrinsic_kind(original) if MASKED_WITH_ALIGNMENT.match(original) else None
    if re.fullmatch(r'llvm\.masked\.(?:gather|scatter)\.'+memory_payload+pointer_vector,name): return 'masked_memory'
    if re.fullmatch(r'llvm\.masked\.(?:load|store)\.'+memory_payload+r'\.p0',name): return 'masked_memory'
    if re.fullmatch(r'llvm\.masked\.(?:expandload|compressstore)\.'+memory_payload,name): return 'masked_memory'
    if re.fullmatch(r'llvm\.experimental\.vector\.compress\.'+shape,name): return 'compress'
    scalar = re.fullmatch(r'llvm\.([su](?:min|max)|ctpop|ctlz|cttz|abs|clmul|fshl|fshr|bitreverse|bswap|expect|expect\.with\.probability)\.i([1-9][0-9]*)',name)
    if scalar and 1<=int(scalar[2])<=128:
        if scalar[1]=='bswap' and int(scalar[2])%16: return None
        return {'expect':'expect','expect.with.probability':'expect_probability'}.get(scalar[1],'scalar')
    vector = re.fullmatch(r'llvm\.(.+)\.(?:nx)?v([1-9][0-9]*)i([1-9][0-9]*)',name)
    if vector:
        stem,count,width = vector.groups()
        if stem in ('vector.reduce.add','vector.reduce.mul','vector.reduce.and','vector.reduce.or',
                    'vector.reduce.xor','vector.reduce.smin','vector.reduce.smax','vector.reduce.umin','vector.reduce.umax'):
            return 'reduction'
        if intrinsic_kind('llvm.'+stem+'.i'+width) in ('scalar','overflow','saturation'): return 'vector'
    if name=='llvm.assume': return 'assume'
    if name in ('llvm.stacksave.p0','llvm.stackrestore.p0'): return 'stack'
    if re.fullmatch(r'llvm\.objectsize\.i(?:32|64)\.p0',name): return 'objectsize'
    overflow = re.fullmatch(r'llvm\.[su](?:add|sub|mul)\.with\.overflow\.i([1-9][0-9]*)',name)
    if overflow and 1<=int(overflow[1])<=128: return 'overflow'
    saturation = re.fullmatch(r'llvm\.[su](?:add|sub|shl)\.sat\.i([1-9][0-9]*)',name)
    if saturation and 1<=int(saturation[1])<=128: return 'saturation'
    if re.fullmatch(r'llvm\.(?:fontcircuit\.)?lifetime\.(?:start|end)\.p0',name): return 'lifetime'
    if re.fullmatch(r'llvm\.(?:memcpy(?:\.inline)?|memmove)\.p0\.p0\.i[1-9][0-9]*',name): return 'memory'
    if re.fullmatch(r'llvm\.memset(?:\.inline)?\.p0\.i[1-9][0-9]*',name): return 'memory'
    if name.startswith((MEMSET_PATTERN+'p0.',MEMSET_PATTERN_COMPAT+'p0.')): return 'pattern_memory'
    return None


CHECKED_MEMORY = {'__memcpy_chk':'memcpy','__memmove_chk':'memmove','__memset_chk':'memset'}
CHECKED_STRINGS = {'__'+name+'_chk':name for name in ('strcpy','stpcpy','strncpy','stpncpy','strcat','strncat')}
BYTE_LIBRARY = {
    'memcpy': ('ptr',('ptr','ptr','i64')),
    'memmove': ('ptr',('ptr','ptr','i64')),
    'memset': ('ptr',('ptr','i32','i64')),
    'memcmp': ('i32',('ptr','ptr','i64')),
    'bcmp': ('i32',('ptr','ptr','i64')),
    'memchr': ('ptr',('ptr','i32','i64')),
    'memrchr': ('ptr',('ptr','i32','i64')),
    'memmem': ('ptr',('ptr','i64','ptr','i64')),
    'strlen': ('i64',('ptr',)),
    'strnlen': ('i64',('ptr','i64')),
    'strcmp': ('i32',('ptr','ptr')),
    'strncmp': ('i32',('ptr','ptr','i64')),
    'strchr': ('ptr',('ptr','i32')),
    'strchrnul': ('ptr',('ptr','i32')),
    'strrchr': ('ptr',('ptr','i32')),
    'strstr': ('ptr',('ptr','ptr')),
    'strspn': ('i64',('ptr','ptr')),
    'strcspn': ('i64',('ptr','ptr')),
    'strpbrk': ('ptr',('ptr','ptr')),
    'strcpy': ('ptr',('ptr','ptr')),
    'stpcpy': ('ptr',('ptr','ptr')),
    'strncpy': ('ptr',('ptr','ptr','i64')),
    'stpncpy': ('ptr',('ptr','ptr','i64')),
    'strcat': ('ptr',('ptr','ptr')),
    'strncat': ('ptr',('ptr','ptr','i64')),
}
GUARD_LIBRARY = {'__cxa_guard_acquire':'i32','__cxa_guard_release':'void','__cxa_guard_abort':'void'}
THREAD_DESTRUCTOR_LIBRARY = ('__cxa_thread_atexit','__cxa_thread_atexit_impl')
DESTRUCTOR_LIBRARY = {**{name:('i32',('ptr','ptr','ptr')) for name in THREAD_DESTRUCTOR_LIBRARY},
                      '__cxa_atexit':('i32',('ptr','ptr','ptr')),
                      '__cxa_finalize':('void',('ptr',)), 'atexit':('i32',('ptr',))}
VIRTUAL_FAILURES = {'__cxa_pure_virtual':'pure_virtual','__cxa_deleted_virtual':'deleted_virtual'}
GLIBCXX_ASSERT_FAIL = '_ZSt21__glibcxx_assert_failPKciS0_S0_'
TERMINATION_LIBRARY = {'abort',GLIBCXX_ASSERT_FAIL,*VIRTUAL_FAILURES}
TERMINATION_DIAGNOSTICS = {'abort':'abort','llvm.trap':'explicit_trap','llvm.ubsantrap':'ubsantrap',
                           GLIBCXX_ASSERT_FAIL:'glibcxx_assert_fail',**VIRTUAL_FAILURES}
HEAP_LIBRARY = {'malloc':('ptr',('i64',)), 'calloc':('ptr',('i64','i64')),
                'realloc':('ptr',('ptr','i64')), 'free':('void',('ptr',))}
# Itanium ABI, 64-bit size_t: (allocate, array, sized, aligned, nothrow).
CXX_HEAP = {
    '_Znwm':(True,False,False,False,False), '_Znam':(True,True,False,False,False),
    '_ZdlPv':(False,False,False,False,False), '_ZdaPv':(False,True,False,False,False),
    '_ZdlPvm':(False,False,True,False,False), '_ZdaPvm':(False,True,True,False,False),
    '_ZnwmSt11align_val_t':(True,False,False,True,False), '_ZnamSt11align_val_t':(True,True,False,True,False),
    '_ZdlPvSt11align_val_t':(False,False,False,True,False), '_ZdaPvSt11align_val_t':(False,True,False,True,False),
    '_ZdlPvmSt11align_val_t':(False,False,True,True,False), '_ZdaPvmSt11align_val_t':(False,True,True,True,False),
    '_ZnwmRKSt9nothrow_t':(True,False,False,False,True), '_ZnamRKSt9nothrow_t':(True,True,False,False,True),
    '_ZnwmSt11align_val_tRKSt9nothrow_t':(True,False,False,True,True),
    '_ZnamSt11align_val_tRKSt9nothrow_t':(True,True,False,True,True),
    '_ZdlPvRKSt9nothrow_t':(False,False,False,False,True), '_ZdaPvRKSt9nothrow_t':(False,True,False,False,True),
    '_ZdlPvSt11align_val_tRKSt9nothrow_t':(False,False,False,True,True),
    '_ZdaPvSt11align_val_tRKSt9nothrow_t':(False,True,False,True,True),
}
CXX_THROWING_NEW = frozenset(name for name,(allocate,_,_,_,nothrow) in CXX_HEAP.items() if allocate and not nothrow)
CXX_PLACEMENT = {'_ZnwmPv':('ptr',('i64','ptr')), '_ZnamPv':('ptr',('i64','ptr')),
                 '_ZdlPvS_':('void',('ptr','ptr')), '_ZdaPvS_':('void',('ptr','ptr'))}
EXCEPTION_PTR_METHODS = {
    '_ZNSt15__exception_ptr13exception_ptr9_M_addrefEv':('retain','void',('ptr',)),
    '_ZNSt15__exception_ptr13exception_ptr10_M_releaseEv':('release','void',('ptr',)),
    '_ZNSt15__exception_ptr13exception_ptrC1EPv':('from_primary','void',('ptr','ptr')),
    '_ZNSt13exception_ptr31__from_native_exception_pointerEPv':('from_primary','void',('ptr','ptr')),
    **{f'_ZNSt15__exception_ptr13exception_ptrC{n}Ev':('empty','void',('ptr',)) for n in (1,2)},
    **{f'_ZNSt15__exception_ptr13exception_ptrC{n}ERKS0_':('copy','void',('ptr','ptr')) for n in (1,2)},
    **{f'_ZNSt13exception_ptrC{n}ERKS_':('copy','void',('ptr','ptr')) for n in (1,2)},
    **{f'_ZNSt15__exception_ptr13exception_ptrD{n}Ev':('release','void',('ptr',)) for n in (1,2)},
    **{f'_ZNSt13exception_ptrD{n}Ev':('destroy','void',('ptr',)) for n in (1,2)},
    '_ZNSt15__exception_ptr13exception_ptraSERKS0_':('assign_gnu','ptr',('ptr','ptr')),
    '_ZNSt13exception_ptraSERKS_':('assign','ptr',('ptr','ptr')),
}
EXCEPTION_PTR_SRET = frozenset(('_ZSt17current_exceptionv',
                                '_ZNSt13exception_ptr31__from_native_exception_pointerEPv'))
EXCEPTION_PTR_RETHROW = frozenset(('_ZSt17rethrow_exceptionNSt15__exception_ptr13exception_ptrE',
                                   '_ZSt17rethrow_exceptionSt13exception_ptr'))
EXCEPTION_INITIALIZERS = frozenset(('__cxa_throw','__cxa_init_primary_exception'))
EH_STD_EXCEPTION = '_ZTISt9exception'
EH_BAD_EXCEPTION = '_ZTISt13bad_exception'
EH_BAD_CAST = '_ZTISt8bad_cast'
EH_BAD_TYPEID = '_ZTISt10bad_typeid'
EH_BAD_ALLOC = '_ZTISt9bad_alloc'
EH_BAD_ARRAY_LENGTH = '_ZTISt20bad_array_new_length'
EH_LOGIC_ERROR = '_ZTISt11logic_error'
EH_RUNTIME_ERROR = '_ZTISt13runtime_error'
EH_LENGTH_ERROR = '_ZTISt12length_error'
EH_MESSAGE_CLASSES = {
    EH_LOGIC_ERROR:EH_STD_EXCEPTION, EH_RUNTIME_ERROR:EH_STD_EXCEPTION,
    '_ZTISt12domain_error':EH_LOGIC_ERROR, '_ZTISt16invalid_argument':EH_LOGIC_ERROR,
    EH_LENGTH_ERROR:EH_LOGIC_ERROR, '_ZTISt12out_of_range':EH_LOGIC_ERROR,
    '_ZTISt11range_error':EH_RUNTIME_ERROR, '_ZTISt14overflow_error':EH_RUNTIME_ERROR,
    '_ZTISt15underflow_error':EH_RUNTIME_ERROR,
}
EH_MESSAGE_THROWS = {
    f'_ZSt{len(helper)}{helper}PKc':name
    for name in EH_MESSAGE_CLASSES
    for helper in ('__throw_'+re.sub(r'^St\d+','',name[4:]),)
}
EH_IMPLICIT_THROWS = {
    '__cxa_bad_cast':EH_BAD_CAST, '__cxa_bad_typeid':EH_BAD_TYPEID,
    '__cxa_throw_bad_array_new_length':EH_BAD_ARRAY_LENGTH,
    '_ZSt17__throw_bad_allocv':EH_BAD_ALLOC, '_ZSt28__throw_bad_array_new_lengthv':EH_BAD_ARRAY_LENGTH,
    '_ZSt16__throw_bad_castv':EH_BAD_CAST, '_ZSt18__throw_bad_typeidv':EH_BAD_TYPEID,
    '_ZSt21__throw_bad_exceptionv':EH_BAD_EXCEPTION,
}
EH_WHAT_TARGETS = {name:0x50000001+index for index,name in enumerate(
    (EH_BAD_EXCEPTION,EH_BAD_CAST,EH_BAD_TYPEID,EH_BAD_ALLOC,EH_BAD_ARRAY_LENGTH,EH_STD_EXCEPTION,
     *EH_MESSAGE_CLASSES))}
EH_STANDARD_VTABLES = {'_ZTV'+name[4:]:name for name in EH_WHAT_TARGETS}
EH_STANDARD_DESTRUCTORS = {f'_ZN{name[4:]}D{variant}Ev':name
                           for name in EH_WHAT_TARGETS for variant in (1,2)}
GNU_STRING = 'NSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEE'
GNU_STRING_CREATE = '_Z'+GNU_STRING[:-1]+'9_M_createERmm'
GNU_STRING_LOCAL_BUFFER = 16
GNU_STRING_DESTRUCTORS = frozenset(f'_Z{GNU_STRING[:-1]}D{variant}Ev' for variant in (1,2))
GNU_COW_EMPTY = '_ZNSs4_Rep20_S_empty_rep_storageE'
GNU_COW_HEADER = 24
GNU_COW_DESTRUCTORS = frozenset(('_ZNSsD1Ev','_ZNSsD2Ev'))
GNU_COW_LIBRARY = {
    '_ZNSs4_Rep9_S_createEmmRKSaIcE':('ptr',('i64','i64','ptr')),
    '_ZNSs4_Rep10_M_destroyERKSaIcE':('void',('ptr','ptr')),
    '_ZNSs12_M_leak_hardEv':('void',('ptr',)),
    **{name:('void',('ptr',)) for name in GNU_COW_DESTRUCTORS},
}
GNU_STRING_LIBRARY = {
    GNU_STRING_CREATE:('ptr',('ptr','ptr','i64')),
    **{name:('void',('ptr',)) for name in GNU_STRING_DESTRUCTORS},
    **GNU_COW_LIBRARY,
}
EH_STRING_SOURCES = {
    GNU_STRING:'gnu_string', 'Ss':'gnu_cow',
    'NSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEEE':'libcpp_string',
    'NSt3__212basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEEE':'libcpp_alternate',
}
EH_STANDARD_METHODS = {
    **{f'_ZN{name[4:]}C{variant}E{suffix}':(name,'construct',parameters)
       for name in EH_WHAT_TARGETS if name not in EH_MESSAGE_CLASSES for variant in (1,2)
       for suffix,parameters in (('v',('ptr',)),('RKS_',('ptr','ptr')))},
    **{f'_ZN{name[4:]}C{variant}E{suffix}':(name,action,('ptr','ptr'))
       for name in EH_MESSAGE_CLASSES for variant in (1,2)
       for suffix,action in (('PKc','message'),('RKS_','copy_construct'),('OS_','move_construct'))},
    **{f'_ZN{name[4:]}C{variant}ERK{source}':(name,action,('ptr','ptr'))
       for name in EH_MESSAGE_CLASSES for variant in (1,2) for source,action in EH_STRING_SOURCES.items()},
    **{f'_ZN{name[4:]}aSE{suffix}':(name,action,('ptr','ptr'))
       for name in EH_MESSAGE_CLASSES
       for suffix,action in (('RKS_','copy_assign'),('OS_','move_assign'))},
    **{method:(name,'destroy',('ptr',)) for method,name in EH_STANDARD_DESTRUCTORS.items()},
    **{f'_ZN{name[4:]}D0Ev':(name,'delete',('ptr',)) for name in EH_WHAT_TARGETS},
    **{f'_ZNK{name[4:]}4whatEv':(name,'what',('ptr',)) for name in EH_WHAT_TARGETS
       if name not in EH_MESSAGE_CLASSES or EH_MESSAGE_CLASSES[name]==EH_STD_EXCEPTION},
}
EH_WHAT_MESSAGES = {name:b'std::'+re.sub(r'^St\d+','',name[4:]).encode('ascii')+b'\0'
                    for name in EH_WHAT_TARGETS if name not in EH_MESSAGE_CLASSES}
CXX_EXCEPTIONS = {
    '__cxa_allocate_exception':('ptr',('i64',)), '__cxa_free_exception':('void',('ptr',)),
    '__cxa_throw':('void',('ptr','ptr','ptr')), '__cxa_get_exception_ptr':('ptr',('ptr',)),
    '__cxa_begin_catch':('ptr',('ptr',)), '__cxa_end_catch':('void',()),
    '__cxa_rethrow':('void',()), '_ZSt9terminatev':('void',()),
    '__cxa_init_primary_exception':('ptr',('ptr','ptr','ptr')),
    '__cxa_current_primary_exception':('ptr',()), '__cxa_rethrow_primary_exception':('void',('ptr',)),
    '__cxa_increment_exception_refcount':('void',('ptr',)), '__cxa_decrement_exception_refcount':('void',('ptr',)),
    '_ZSt17current_exceptionv':('void',('ptr',)),
    '__cxa_uncaught_exceptions':('i32',()), '_ZSt19uncaught_exceptionsv':('i32',()),
    '__cxa_uncaught_exception':('i1',()), '_ZSt18uncaught_exceptionv':('i1',()),
    '__cxa_call_unexpected':('void',('ptr',)), '_ZSt10unexpectedv':('void',()),
    '_ZSt14get_unexpectedv':('ptr',()), '_ZSt14set_unexpectedPFvvE':('ptr',('ptr',)),
    **{name:('void',()) for name in EH_IMPLICIT_THROWS},
    **{name:('void',('ptr',)) for name in EH_MESSAGE_THROWS},
    **{name:('void',('ptr',)) for name in EXCEPTION_PTR_RETHROW},
    **{name:(result,parameters) for name,(_,result,parameters) in EXCEPTION_PTR_METHODS.items()},
}
EH_RESULT_TYPE = '{ ptr, i32 }'
EH_CATCH_ALL = 0x7fffffff
EH_UNWIND_HEADER_BYTES = 32
EH_DEFAULT_UNEXPECTED = 0x50000000
# Relative relocations need the whole address space within signed i32 reach.
# Preserve the logical identity banks and give each object an 8 KiB slot.
RELATIVE_ADDRESS_SHIFT = 13
RELATIVE_IDENTITY_BITS = 14
RELATIVE_VTABLE_TYPE = re.compile(r'\{ \[\d+ x i32\](?:, \[\d+ x i32\])* \}')
# Clang addresses the RTTI runtime vtable past two four-byte header entries.
RELATIVE_RTTI_ADDRESS = re.compile(r'ptr getelementptr (?:(?:inbounds|nuw|nusw) )*'
                                  r'\(i8, ptr @_ZTVN10__cxxabiv1\w+, i(?:32|64) 8\)')
EH_RUNTIME_CLASSES = {EH_STD_EXCEPTION:None, EH_BAD_EXCEPTION:EH_STD_EXCEPTION, EH_BAD_CAST:EH_STD_EXCEPTION,
                      EH_BAD_TYPEID:EH_STD_EXCEPTION, EH_BAD_ALLOC:EH_STD_EXCEPTION, EH_BAD_ARRAY_LENGTH:EH_BAD_ALLOC,
                      **EH_MESSAGE_CLASSES}
EH_UNEXPECTED_CALLS = frozenset(('__cxa_call_unexpected','_ZSt10unexpectedv',
                                '_ZSt14get_unexpectedv','_ZSt14set_unexpectedPFvvE'))
EH_RTTI_VTABLES = {
    '_ZTVN10__cxxabiv123__fundamental_type_infoE':'leaf',
    '_ZTVN10__cxxabiv117__class_type_infoE':'leaf',
    '_ZTVN10__cxxabiv120__si_class_type_infoE':'single',
    '_ZTVN10__cxxabiv121__vmi_class_type_infoE':'multiple',
    '_ZTVN10__cxxabiv116__enum_type_infoE':'leaf',
    '_ZTVN10__cxxabiv117__array_type_infoE':'leaf',
    '_ZTVN10__cxxabiv120__function_type_infoE':'function',
    '_ZTVN10__cxxabiv119__pointer_type_infoE':'pointer',
    '_ZTVN10__cxxabiv129__pointer_to_member_type_infoE':'member',
}
EH_FUNDAMENTAL_TYPES = frozenset(('v','b','c','a','h','w','s','t','i','j','l','m','x','y','n','o',
                                  'f','d','e','Ds','Di','Du','Dn','DF16_'))
EH_POINTER_CV = 0x07
EH_POINTER_INCOMPLETE = 0x18
EH_POINTER_FUNCTION = 0x60
LIBRARY_SIGNATURES = {
    **BYTE_LIBRARY,
    **C_ROUNDING_LIBRARY,
    **C_FP_STATUS_LIBRARY,
    **C_FP_ENVIRONMENT_LIBRARY,
    **{name:('ptr',('ptr','i32' if name=='__memset_chk' else 'ptr','i64','i64')) for name in CHECKED_MEMORY},
    **{name:('ptr',BYTE_LIBRARY[operation][1]+('i64',)) for name,operation in CHECKED_STRINGS.items()},
    **{name:(result,('ptr',)) for name,result in GUARD_LIBRARY.items()},
    **DESTRUCTOR_LIBRARY,
    **HEAP_LIBRARY,
    **CXX_PLACEMENT,
    **CXX_EXCEPTIONS,
    **GNU_STRING_LIBRARY,
    **{name:('ptr' if action=='what' else 'void',parameters)
       for name,(_,action,parameters) in EH_STANDARD_METHODS.items()},
    '__dynamic_cast':('ptr',('ptr','ptr','ptr','i64')),
    '_ZSt11_Hash_bytesPKvmm':('i64',('ptr','i64','i64')),
    **{name:('ptr' if allocate else 'void',
             (('i64',) if allocate else ('ptr',)+('i64',)*sized)+('i64',)*aligned+('ptr',)*nothrow)
       for name,(allocate,array,sized,aligned,nothrow) in CXX_HEAP.items()},
    **{name:('void',()) for name in TERMINATION_LIBRARY},
    GLIBCXX_ASSERT_FAIL:('void',('ptr','i32','ptr','ptr')),
}
SIZE_T_LIBRARIES = frozenset((*BYTE_LIBRARY,*HEAP_LIBRARY,*CHECKED_MEMORY,*CHECKED_STRINGS))
LP64_RUNTIME_LIBRARIES = frozenset((*CXX_HEAP,*CXX_PLACEMENT,*GNU_STRING_LIBRARY,*CXX_EXCEPTIONS,
                                   *EH_STANDARD_METHODS,*GUARD_LIBRARY,'__dynamic_cast','_ZSt11_Hash_bytesPKvmm'))
SYMBOL_LINKAGES = {'external','internal','private','linkonce','weak','linkonce_odr','weak_odr'}
# LLVM's C API names the non-ODR weak and linkonce variants with an _any suffix.
DEFINED_LINKAGES = (SYMBOL_LINKAGES-{'weak','linkonce'}) | {'weak_any','linkonce_any','common'}
ATOMIC_FLOAT_EXTREMA = {'fmin':'minnum','fmax':'maxnum','fminimum':'minimum','fmaximum':'maximum',
                        'fminimumnum':'minimumnum','fmaximumnum':'maximumnum'}
ATOMIC_NUMBER_EXTREMA_COMPAT = {'fminimumnum':'fmin','fmaximumnum':'fmax'}
ATOMIC_EXTREMA_COMPAT = {'fminimum':'fmin','fmaximum':'fmax',**ATOMIC_NUMBER_EXTREMA_COMPAT}
ATOMIC_EXTREMA_METADATA = '!fontcircuit.atomic.extrema'
ATOMIC_ELEMENTWISE_METADATA = '!fontcircuit.atomic.elementwise'
CAST_FLAGS_METADATA = '!fontcircuit.fp.cast.flags'
PTRTOADDR_METADATA = '!fontcircuit.ptrtoaddr'
ATOMIC_FLOAT_RMW = FLOAT_ADD_SUB | ATOMIC_FLOAT_EXTREMA.keys()
ATOMIC_RMW = ATOMIC_FLOAT_RMW | {'xchg','add','sub','and','nand','or','xor','max','min','umax','umin',
                                'uinc_wrap','udec_wrap','usub_cond','usub_sat'}
VECTOR_ATOMIC_RMW = re.compile(
    rf'llvm\.fontcircuit\.atomic\.rmw\.([a-z_]+)\.(v[1-9][0-9]*(?:i[1-9][0-9]*|p0|{FLOAT_IEEE_ELEMENT_OVERLOAD}))')
ATOMIC_RMW_ORDERINGS = ('monotonic','acquire','release','acq_rel','seq_cst')


def external_exception_pointer_type(suffix):
    return suffix.startswith('P') and suffix[1:].removeprefix('K') in EH_FUNDAMENTAL_TYPES


def is_atomic(inst):
    return inst.opcode in ('atomicrmw','cmpxchg','fence') or (inst.opcode in ('load','store') and
            bool(re.match(r'(?:load|store) atomic\b',rhs_text(inst))))


SWIFT_ABI_ATTRIBUTES = frozenset(('swiftself','swiftasync','swifterror'))
FIXED_ARITY_ABI_ATTRIBUTES = frozenset(('byref','inalloca','nest','preallocated'))


class ABIAttribute(NamedTuple):
    kind: str | None
    pointee: str | None = None
    alignment: int | None = None
    sret_inreg: bool = False
    swift: frozenset[str] = frozenset()


def abi_attribute(parameter):
    """Read the storage type or static chain, ABI alignment, and sret register choice."""
    syntax = mask_strings(parameter)
    names = syntax_text(parameter) if 'swift' in syntax or 'nest' in syntax or 'inreg' in syntax else ''
    swift = SWIFT_ABI_ATTRIBUTES.intersection(names.split())
    match = re.search(r'\b(byval|byref|sret|inalloca|preallocated)\(',syntax)
    if not match:
        if re.search(r'\bnest\b',names): return ABIAttribute('nest',swift=swift)
        if swift: return ABIAttribute(None,swift=swift)
        return None
    start = match.end()
    depth = 1
    for delimiter in re.finditer(r'[()]',syntax[start:]):
        depth += 1 if delimiter[0]=='(' else -1
        if depth==0:
            pointee = parameter[start:start+delimiter.start()]
            break
    else: raise LLVMError('unterminated ABI storage type')
    align = re.search(r'\balign (\d+)\b',syntax)
    abi_alignment = int(align[1]) if align and match[1] in ('byval','byref') else None
    inreg = match[1]=='sret' and re.search(r'\binreg\b',names) is not None
    return ABIAttribute(match[1],pointee,abi_alignment,inreg,swift)


def normalize_newer_intrinsic_signatures(module):
    # LLVM 20 reads the newer signatures but installs its old immarg on the
    # lifetime pointer or masked-memory mask. Rename the entire declaration
    # so LLVM keeps the original operands and call-site attributes.
    renamed = []
    for function in module.functions:
        if not function.is_declaration: continue
        original = function.name
        signature = function.global_value_type
        if original in LIFETIME_NAMES and str(signature)=='void (ptr)':
            name = 'llvm.fontcircuit.'+original.removeprefix('llvm.')
        elif (masked := MASKED_WITH_ALIGNMENT.match(original)) and len(signature.get_function_parameters())==3:
            name = masked_compat_name(masked[1],signature)
        else:
            continue
        function.name = name
        if function.name!=name: raise LLVMError(f'conflicting intrinsic declarations for @{original}')
        renamed.append(name)
    if not renamed: return None

    def strip_immarg(declaration):
        text = declaration[0]
        pieces,start = [],0
        for attr in re.finditer(r'\simmarg(?=[\s,)])',mask_strings(text)):
            pieces.append(text[start:attr.start()])
            start = attr.end()
        pieces.append(text[start:])
        return ''.join(pieces)

    names = '|'.join(map(re.escape,renamed))
    return re.sub(rf'(?m)^declare [^\n]*@(?:{names})\([^\n]*',strip_immarg,str(module))


def normalize_typed_memset_patterns(module):
    # LLVM 20 parses the newer declarations but verifies an integer-only
    # pattern. Use the compiler's typed lowering for the newer signatures.
    for function in module.functions:
        if not function.is_declaration or not function.name.startswith(MEMSET_PATTERN+'p0.'):
            continue
        parameters = function.global_value_type.get_function_parameters()
        if len(parameters)!=4: continue
        pattern = parameters[1]
        element = next(iter(pattern.elements)) if pattern.is_vector else pattern
        if element.type_kind.name!='integer':
            function.name = MEMSET_PATTERN_COMPAT+function.name.removeprefix(MEMSET_PATTERN)


def normalize_vector_memory_overloads(module):
    # Readers can recognize an overload from a different LLVM release
    # by name while imposing their own release's signature.
    version = llvm.llvm_version_info
    for function in module.functions:
        name = function.name
        if not function.is_declaration or name.startswith('llvm.fontcircuit.'): continue
        dependence = LOOP_DEPENDENCE_MASK.fullmatch(name)
        if ((version<(22,) and name.startswith(VP_FAULT_FIRST)) or
                (dependence and bool(dependence[3])!=(version>=(23,)))):
            temporary = 'llvm.fontcircuit.'+name.removeprefix('llvm.')
            function.name = temporary
            if function.name!=temporary: raise LLVMError(f'conflicting intrinsic declarations for @{name}')


def ir_name_tokens(source):
    quoted = r'"(?:[^"\\]|\\.)*"'
    pattern = (rf';[^\n]*|(?P<symbol>[@%$!](?:{quoted}|[-a-zA-Z$._0-9]+))|'
               rf'(?P<partition>\bpartition\s+)(?P<name>{quoted})|{quoted}')
    for token in re.finditer(pattern,source):
        if token['symbol'] is not None:
            namespace,name = token[0][0],token[0][1:]
        elif token['partition'] is not None:
            namespace,name = 'partition',token['name']
        else:
            continue
        if name.startswith('"'):
            name = re.sub(r'\\([0-9a-fA-F]{2})',lambda m:chr(int(m[1],16)),name[1:-1])
        yield token,namespace,name


def global_tokens(source):
    return ((token,name) for token,namespace,name in ir_name_tokens(source) if namespace=='@')


def rename_global_tokens(source, tokens, replacements):
    chunks = []
    start = 0
    for token,name in tokens:
        if name not in replacements: continue
        chunks.extend((source[start:token.start()],'@'+replacements[name]))
        start = token.end()
    chunks.append(source[start:])
    return ''.join(chunks)


def preserve_intrinsic_text(source, *, older_reader):
    if ('splice' if older_reader else 'lifetime') not in source and '\\' not in source: return source,{}
    tokens = list(global_tokens(source))
    names = {name for _,name in tokens}
    preserved = sorted(name for name in names if DIRECTIONAL_SPLICE.match(name)) if older_reader else (
        name for name in LIFETIME_NAMES if name in names)
    replacements,aliases = {},{}
    for name in preserved:
        alias = temporary_intrinsic_name(name,lambda candidate: candidate in names or candidate in aliases)
        replacements[name],aliases[alias] = alias,name
    return rename_global_tokens(source,tokens,replacements) if replacements else source,aliases


def directional_splice_overload(name, signature):
    result = signature.get_function_return()
    parameters = signature.get_function_parameters()
    message = f'@{name} requires a matching vector overload and an i32 index'
    if (not result.is_vector or signature.is_function_vararg or len(parameters)!=3 or
            parameters[:2]!=(result,result) or str(parameters[2])!='i32'):
        raise LLVMError(message)
    element = str(next(iter(result.elements)))
    suffix = VECTOR_OVERLOAD_SUFFIXES.get(element,element)
    scalable = 'nx' if result.type_kind.name=='scalable_vector' else ''
    overload = f'{scalable}v{result.element_count}{suffix}'
    if not re.fullmatch(VECTOR_SHAPE,overload): raise LLVMError(message)
    return overload


def vscale_bounds(attributes):
    match = re.search(r'\bvscale_range\((\d+)(?:,\s*(\d+))?\)',mask_strings(attributes))
    if not match: return 1,None
    return int(match[1]),int(match[2] or match[1]) or None


def check_directional_splice_call(inst, args, signature, direction):
    if (inst.type!=signature.get_function_return() or
            tuple(arg.type for arg in args)!=signature.get_function_parameters()):
        raise LLVMError('directional vector splice requires a matching call signature')
    if args[-1].value_kind.name!='constant_int':
        raise LLVMError('directional vector splice requires a constant i32 index')
    count = inst.type.element_count
    if inst.type.type_kind.name=='scalable_vector':
        attributes = ' '.join(attr.decode() for attr in inst.function.attributes)
        count *= vscale_bounds(attributes)[0]
    index = args[-1].get_constant_value()
    if direction=='left' and index>=count:
        raise LLVMError('vector splice.left index must be in [0,N)')
    if direction=='right' and index>count:
        raise LLVMError('vector splice.right index must be in [0,N]')


def verify_preserved_splice_uses(module, text, splices):
    uses = Counter(name for _,name in global_tokens(text) if name in splices)
    for name in splices: uses[name] -= 1  # Declaration.
    for function in module.functions:
        for block in function.blocks:
            for inst in block.instructions:
                if inst.opcode!='call': continue
                *args,callee = call_operands(inst)
                if callee.value_kind.name!='function' or callee.name not in splices: continue
                signature,direction = splices[callee.name]
                check_directional_splice_call(inst,args,signature,direction)
                uses[callee.name] -= 1
    if any(uses.values()): raise LLVMError('directional vector splice requires direct intrinsic calls')


def normalize_preserved_intrinsics(module, aliases, auxiliary):
    sized = set()
    splices = {}
    leftovers = aliases.copy()
    for function in module.functions:
        original = leftovers.pop(function.name,None)
        if original is None: continue
        if not function.is_declaration:
            raise LLVMError(f'@{original} requires an intrinsic declaration')
        directional = DIRECTIONAL_SPLICE.match(original)
        if masked := MASKED_WITH_ALIGNMENT.match(original):
            name = masked_compat_name(masked[1],function.global_value_type)
        elif directional:
            overload = directional_splice_overload(original,function.global_value_type)
            name = f'{DIRECTIONAL_SPLICE_COMPAT}{directional[1]}.{overload}'
        elif str(function.global_value_type)=='void (ptr)':
            name = original
        else:
            name = 'llvm.fontcircuit.'+original.removeprefix('llvm.')
            sized.add(name)
        function.name = name
        if directional:
            # Distinct declarations can remangle to the same overload. LLVM
            # gives the compatibility declarations unique symbol suffixes.
            if vector_wiring_name(function.name)!=vector_wiring_name(name):
                raise LLVMError(f'conflicting intrinsic declarations for @{original}')
            splices[function.name] = function.global_value_type,directional[1]
        elif function.name!=name:
            raise LLVMError(f'conflicting intrinsic declarations for @{original}')
    if not (sized or leftovers or auxiliary or splices): return None

    # LLVM 22 checks an immarg/range conflict in the verifier. The legacy
    # lowering validates the immediate and applies its range as runtime poison.
    text = str(module)
    if splices: verify_preserved_splice_uses(module,text,splices)
    if not (sized or leftovers or auxiliary): return None
    first_argument = re.compile(r'\(i64\b((?:[^(),\n]|\([^()\n]*\))*)')
    pieces,start = [],0
    for token,namespace,name in ir_name_tokens(text):
        if namespace=='@' and name in leftovers:
            # The same spelling can belong to a global, alias or ifunc.
            pieces.extend((text[start:token.start()],'@'+leftovers[name]))
            start = token.end()
        elif namespace in ('$','partition') and name in auxiliary:
            # The bitcode writer may share the intrinsic's exact string-table entry.
            begin = token.start() if namespace=='$' else token.start('name')
            replacement = '$'+aliases[name] if namespace=='$' else '"'+aliases[name]+'"'
            pieces.extend((text[start:begin],replacement))
            start = token.end()
        elif namespace=='@' and name in sized:
            match = first_argument.match(text,token.end())
            if match is None: continue
            for attr in re.finditer(r'(?<=\s)immarg(?=\s|$)',syntax_text(match[1])):
                pieces.append(text[start:match.start(1)+attr.start()])
                start = match.start(1)+attr.end()
    if not pieces: return None
    pieces.append(text[start:])
    return ''.join(pieces)


def masked_compat_name(op, signature):
    parameters = signature.get_function_parameters()
    message = f'masked {op} requires its standard signature'
    legacy = len(parameters)==4
    if len(parameters) not in (3,4) or signature.is_function_vararg:
        raise LLVMError(message)
    result = signature.get_function_return()
    load = op in ('load','gather')
    data = result if load else parameters[0]
    if not data.is_vector or (not load and str(result)!='void'):
        raise LLVMError(message)
    lanes = data.element_count
    scalable = data.type_kind.name=='scalable_vector'
    shape = f'{"nx" if scalable else ""}v{lanes}'
    prefix = f'<{"vscale x " if scalable else ""}{lanes} x '
    element = str(next(iter(data.elements)))
    code = VECTOR_OVERLOAD_SUFFIXES.get(element,element)
    indexed = op in ('gather','scatter')
    pointer = prefix+'ptr>' if indexed else 'ptr'
    mask = prefix+'i1>'
    alignment = ('i32',) if legacy else ()
    expected = (pointer,*alignment,mask,str(data)) if load else (str(data),pointer,*alignment,mask)
    if tuple(map(str,parameters))!=expected:
        raise LLVMError(message)
    if not re.fullmatch(VECTOR_SHAPE,shape+code):
        raise LLVMError(f'unsupported masked memory payload: {data}')
    name = f'{MASKED_ALIGNMENT_COMPAT}{op}.{shape}{code}.{shape if indexed else ""}p0'
    return name if legacy else name+MASKED_POINTER_ALIGNMENT_SUFFIX


def check_masked_alignment(alignment, *, indexed=False):
    if str(alignment.type)!='i32' or alignment.value_kind.name!='constant_int':
        raise LLVMError('masked memory alignment must be a constant i32')
    number = alignment.get_constant_value()
    if number&(number-1) or (not number and not indexed):
        allowed = 'zero or a power of two' if indexed else 'a positive power of two'
        raise LLVMError(f'masked memory alignment must be {allowed}')


def interleave_wide_type(name, result, parameters):
    operation, factor = VECTOR_INTERLEAVE.match(name).groups()
    factor = int(factor)
    message = f'vector {operation}{factor} requires matching vectors with the specified lane ratio'
    if operation=='interleave':
        wide, narrow = result,parameters
    else:
        if len(parameters)!=1 or not result.is_struct or result.is_opaque_struct:
            raise LLVMError(message)
        wide, narrow = parameters[0],tuple(result.elements)
    shape = re.fullmatch(r'<(vscale x )?([1-9][0-9]*) x (.+)>',str(wide))
    if not shape or int(shape[2])%factor: raise LLVMError(message)
    part = f'<{shape[1] or ""}{int(shape[2])//factor} x {shape[3]}>'
    if tuple(map(str,narrow))!=(part,)*factor: raise LLVMError(message)
    return wide


def normalize_vector_intrinsic_text(source):
    llvm22 = llvm.llvm_version_info>=(22,)
    if not ('splice' in source or 'interleave' in source or '\\' in source or
            (llvm22 and 'llvm.masked.' in source)):
        return source
    refs = list(global_tokens(source))
    names = {name for _,name in refs}
    interleaves = {name for name in names if VECTOR_INTERLEAVE.match(name)}
    legacy = {name for name in names if llvm22 and
              re.match(r'llvm\.(?:experimental\.)?vector\.splice',name) and not DIRECTIONAL_SPLICE.match(name)}
    masked = {name:match[1] for name in names if llvm22 and (match := MASKED_WITH_ALIGNMENT.match(name))}
    checked = interleaves | legacy | masked.keys()
    if not checked: return source

    # LLVM can inspect intrinsic signatures or upgrade old calls before running
    # its verifier. Check these uses in a temporary copy with ordinary names.
    prefix = '__llvmfont_vector_intrinsic_'
    while any(name.startswith(prefix) for name in names): prefix += '_'
    replacements = {name:f'{prefix}{i}' for i,name in enumerate(sorted(checked))}
    # The probe retains intrinsic-only attributes such as immarg. Verify the
    # actual module after LLVM has upgraded the validated calls.
    probe_text = rename_global_tokens(source,refs,replacements)
    normalized = {}
    with llvm.create_context() as context, llvm.parse_assembly(probe_text,context=context) as probe:
        original = {temporary:name for name,temporary in replacements.items()}
        uses = Counter(name for _,name in global_tokens(str(probe)) if name in original)
        legacy_signatures = {}
        for function in probe.functions:
            name = original.get(function.name)
            if name and function.is_declaration:
                if name in interleaves:
                    signature = function.global_value_type
                    if signature.is_function_vararg: raise LLVMError('vector interleave declarations cannot be variadic')
                    interleave_wide_type(name,signature.get_function_return(),signature.get_function_parameters())
                if name in masked:
                    signature = function.global_value_type
                    arity = len(signature.get_function_parameters())
                    if arity==4:
                        compat = masked_compat_name(masked[name],signature)
                        if compat in names or compat in normalized.values():
                            raise LLVMError('conflicting legacy masked memory declarations')
                        normalized[name] = compat
                        legacy_signatures[name] = signature
                    elif arity!=3 or signature.is_function_vararg:
                        raise LLVMError('masked memory requires its standard signature')
                uses[function.name] -= 1
        for function in probe.functions:
            for block in function.blocks:
                for inst in block.instructions:
                    if inst.opcode!='call': continue
                    *args,callee = inst.operands
                    if callee.value_kind.name!='function' or callee.name not in original: continue
                    name = original[callee.name]
                    if name in interleaves:
                        interleave_wide_type(name,inst.type,tuple(arg.type for arg in args))
                    elif name in masked:
                        if name in legacy_signatures:
                            signature = legacy_signatures[name]
                            if (signature.get_function_return()!=inst.type or
                                    signature.get_function_parameters()!=tuple(arg.type for arg in args)):
                                raise LLVMError('legacy masked memory requires a matching call signature')
                            op = masked[name]
                            check_masked_alignment(args[1 if op in ('load','gather') else 2],
                                                   indexed=op in ('gather','scatter'))
                        elif len(args)!=3:
                            raise LLVMError('masked memory requires its standard call signature')
                    elif (len(args)!=3 or not inst.type.is_vector or
                            args[0].type!=inst.type or args[1].type!=inst.type or
                            str(args[2].type)!='i32' or args[2].value_kind.name!='constant_int'):
                        raise LLVMError('legacy vector splice requires matching vectors and a constant i32 index')
                    uses[callee.name] -= 1
        if any(uses.values()): raise LLVMError('vector splice, interleave and masked memory require direct intrinsic calls')
    return rename_global_tokens(source,refs,normalized) if normalized else source


def vector_atomics_for_verification(module, source):
    """Prepare a copy of the module for LLVM 20's verifier."""
    accesses = []
    for function in module.functions:
        for block in function.blocks:
            for inst in block.instructions:
                if inst.opcode=='load':
                    typ = inst.type
                elif inst.opcode=='store':
                    typ = next(inst.operands).type
                else:
                    continue
                if typ.type_kind.name=='vector' and is_atomic(inst):
                    accesses.append(typ)
    if not accesses: return source

    pointer_widths = {int(match[1] or 0):int(match[2]) for match in
                      re.finditer(r'(?:^|-)p(\d*):(\d+):',module.data_layout)}
    byte_types = f'\n{BYTE_TYPES_METADATA} = !{{}}\n' in source
    for typ in set(accesses):
        element = next(iter(typ.elements))
        if element.is_pointer:
            address_space = re.search(r'addrspace\((\d+)\)',str(element))
            lane_width = pointer_widths.get(int(address_space[1]) if address_space else 0,pointer_widths.get(0,64))
        else:
            lane_width = (byte_width(element) if byte_types else 0) or element.type_width
        width = lane_width*typ.element_count
        if width<8 or width&(width-1):
            raise LLVMError('atomic vector accesses require a power-of-two value width of at least eight bits')

    def verify_access(match):
        prefix,operation,operands = match.groups()
        ordering = re.search(r' (?:syncscope\(\s*\) )?([a-z_]+)(?=, align \d+\b)',mask_strings(operands))
        permitted = 'acquire' if operation=='load' else 'release'
        if ordering is None or ordering[1] not in ('unordered','monotonic','seq_cst',permitted):
            raise LLVMError(f'invalid ordering on atomic vector {operation}')
        return prefix+operation+' '+operands[:ordering.start()]+operands[ordering.end():]

    # Canonical LLVM IR prints each memory instruction on a single line.
    # The copy retains its operands, volatile modifier, alignment and metadata.
    local = r'%(?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+)'
    pattern = rf'(?m)^([ \t]+(?:{local} = )?)(load|store) atomic ((?:volatile )?<\d+ x [^\n]+)$'
    source,count = re.subn(pattern,verify_access,source)
    if count!=len(accesses):
        raise LLVMError('could not prepare fixed-vector atomic accesses for verification')
    # Lower the original instructions. LLVM 20's passes cannot verify them.
    module._llvmfont_vector_atomics = True
    return source


def assume_sizes_for_verification(source):
    """Give older LLVM readers constant sizes in a verification-only copy."""
    pattern = (r'(?m)^([ \t]+(?:tail |notail |musttail )?call [^@"\n]+@llvm\.assume'
               r'\(i1 [^\n()]*?true\)(?: #\d+)? \[ )(.*)( \](?:, ![^\n]+)?$)')

    def replace(match):
        bundles = split_top(match[2])
        changed = False
        for i,bundle in enumerate(bundles):
            deref = re.fullmatch(r'("dereferenceable(?:_or_null)?")\((.*)\)',bundle)
            if deref is None: continue
            args = split_top(deref[2])
            if len(args)!=2: continue
            size = re.fullmatch(r'(i([1-9][0-9]?)) (.+)',args[1])
            if size is None or int(size[2])>64 or re.fullmatch(r'(?:-?\d+|true|false)',size[3]): continue
            # Keep the original SSA use so the older verifier still checks dominance.
            bundles[i] = f'{deref[1]}({args[0]}, {size[1]} 0), "ignore"({args[1]})'
            changed = True
        return match[1]+', '.join(bundles)+match[3] if changed else match[0]

    return re.sub(pattern,replace,source)


def normalize_callee_type_metadata(module):
    """Give LLVM 22 the legacy type tuples for LLVM 23 call-graph metadata."""
    source = str(module)
    if '!callee_type' not in source: return None
    syntax = re.sub(r';[^\n]*',lambda match:' '*len(match[0]),mask_strings(source))
    attachments = list(re.finditer(r', !callee_type !(\d+)\b',syntax))
    if not attachments: return None
    definitions = dict(re.findall(r'(?m)^!(\d+) = (.+)$',source))
    next_slot = max(map(int,definitions),default=-1)+1
    tuples = {slot:match[1] for slot,value in definitions.items()
              if (match := re.fullmatch(r'(?:distinct )?!\{(.*)\}',value))}
    added,clones,lists = [],{},{}
    for slot in dict.fromkeys(attachment[1] for attachment in attachments):
        entries = split_top(tuples.get(slot,''))
        converted = []
        for entry in entries:
            node = entry[1:]
            item = tuples.get(node,'') if entry.startswith('!') else ''
            if re.fullmatch(r'!"(?:[^"\\]|\\.)*"',item):
                if node not in clones:
                    clones[node] = f'!{next_slot}'
                    added.append(f'!{next_slot} = !{{i64 0, {item}}}')
                    next_slot += 1
                converted.append(clones[node])
            else:
                converted.append(entry)
        if converted!=entries:
            lists[slot] = str(next_slot)
            added.append(f'!{next_slot} = !{{{", ".join(converted)}}}')
            next_slot += 1
    if not added: return None
    # Other attachments can share these nodes, so replace only the call-site references.
    chunks,start = [],0
    for attachment in attachments:
        if attachment[1] in lists:
            chunks.extend((source[start:attachment.start(1)],lists[attachment[1]]))
            start = attachment.end(1)
    return ''.join((*chunks,source[start:]))+'\n'+'\n'.join(added)+'\n'


_IR_COMPAT_TOKEN = re.compile(
    r';[^\n]*|[@%$!](?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+)|"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+|\S')
NULL_POINTER_LAYOUT_METADATA = '!fontcircuit.pointer.null.ones'


def normalize_byte_types_text(source):
    if not re.search(r'\bb[0-9]+\b',source): return source,False
    chunks = []
    start = 0
    reserved = False
    tokens = [token for token in _IR_COMPAT_TOKEN.finditer(source) if not token[0].startswith(';')]
    for i,token in enumerate(tokens):
        if source.startswith(':',token.end()): continue
        if byte_width(token[0]): reserved = True
        match = re.fullmatch(r'b([0-9]+)',token[0])
        if not match: continue
        digits = match[1].lstrip('0')
        width = int(digits) if 0<len(digits)<=3 else 0
        if not 1<=width<=MAX_BYTE_WIDTH:
            raise LLVMError(f'byte types require a width from 1 to {MAX_BYTE_WIDTH} bits')
        chunks.extend((source[start:token.start()],f'i{BYTE_TYPE_BASE+width}'))
        start = token.end()
        if (width==8 and i>=3 and i+3<len(tokens) and tokens[i-3][0]=='[' and tokens[i-1][0]=='x' and
                tokens[i+1][0]==']' and tokens[i+2][0]=='c' and tokens[i+3][0].startswith('"')):
            literal = tokens[i+3]
            # LLVM lexes the UTF-8 source bytes before interpreting hex escapes.
            data = Lowering.llvm_bytes(literal[0][1:-1].encode('utf-8').decode('latin1'))
            if (tokens[i-2][0].lstrip('0') or '0')!=str(len(data)):
                raise LLVMError('byte string length does not match its array type')
            values = ', '.join(f'i{BYTE_TYPE_BASE+8} {value}' for value in data)
            chunks.extend((source[start:tokens[i+2].start()],f'[{values}]' if values else 'zeroinitializer'))
            start = literal.end()
    if not chunks: return source,False
    if reserved: raise LLVMError('integer type collides with a byte type carrier')
    return ''.join((*chunks,source[start:])),True


def normalize_byte_casts_text(source):
    """Carry byte casts through the reader using a typed, single-operand instruction."""
    if 'bitcast' not in source: return source
    tokens = [token for token in _IR_COMPAT_TOKEN.finditer(source) if not token[0].startswith(';')]

    def type_end(start):
        if start>=len(tokens): raise LLVMError('missing byte cast type')
        word = tokens[start][0]
        if word=='<':
            for i in range(start+1,len(tokens)):
                if tokens[i][0]=='>': return i+1
            raise LLVMError('unterminated byte cast vector type')
        if word=='ptr' and start+1<len(tokens) and tokens[start+1][0]=='addrspace':
            if start+4>=len(tokens) or tokens[start+4][0]!=')': raise LLVMError('invalid byte cast address space')
            return start+5
        return start+1

    edits = []
    for i,opcode in enumerate(tokens):
        if opcode[0] not in ('bitcast','ptrtoint'): continue
        if i+6<len(tokens):
            opening,source_type,operand,to,target,closing = (item[0] for item in tokens[i+1:i+7])
            if (opening=='(' and source_type=='ptr' and operand.startswith('@') and to=='to' and
                    byte_width(target) and closing==')'):
                if opcode[0]!='bitcast': raise LLVMError('constant byte casts require bitcast')
                # A symbolic pointer stays a constant expression through the older reader.
                edits.append((opcode.start(),opcode.end(),'ptrtoint'))
                continue
        if opcode[0]!='bitcast' or i<2 or tokens[i-1][0]!='=' or not tokens[i-2][0].startswith('%'): continue
        first = i+1
        end = type_end(first)
        depth = 0
        for separator in range(end,len(tokens)):
            word = tokens[separator][0]
            if depth==0 and word=='to': break
            if word in ('(', '[', '<', '{'): depth += 1
            elif word in (')', ']', '>', '}'): depth -= 1
            if depth<0: raise LLVMError('missing byte cast destination')
        else:
            raise LLVMError('missing byte cast destination')
        last = type_end(separator+1)
        types = (*tokens[first:end],*tokens[separator+1:last])
        if not any(byte_width(token[0]) for token in types): continue
        after = tokens[last-1].end()
        edits.extend(((opcode.start(),opcode.end(),'va_arg'),
                      (tokens[separator].start(),tokens[separator].end(),','),
                      (after,after,f', {BYTE_CAST_METADATA} !{{}}')))
    if not edits: return source
    chunks,start = [],0
    for begin,end,replacement in sorted(edits):
        chunks.extend((source[start:begin],replacement))
        start = end
    return ''.join((*chunks,source[start:]))


def rewrite_byte_carriers(source, *, prefix='i'):
    """Spell carrier types as storage-equivalent integers or source byte types."""
    pattern = r';[^\n]*|"(?:[^"\\]|\\.)*"|(?<![-a-zA-Z0-9$._%@!])i[0-9]{4}(?![-a-zA-Z0-9$._]|:)'
    return re.sub(pattern,lambda match:f'{prefix}{byte_width(match[0])}' if byte_width(match[0]) else match[0],source)


def byte_type_alignments(source, canonical):
    # The assembly reader prints inferred alignments for the wider carrier
    # types. Read the original alignment using the storage-equivalent types.
    local = r'%(?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+)'
    pattern = rf'(?m)^[ \t]+(?:{local} = )?(?:alloca|load|store)\b[^\n]*$'
    with llvm.create_context() as context, llvm.parse_assembly(rewrite_byte_carriers(source),context=context) as layout:
        alignments = iter(re.findall(r'\balign (\d+)\b',mask_strings(item[0]))[-1]
                          for item in re.finditer(pattern,str(layout)))
        def align(match):
            alignment = re.search(r'\balign (\d+)\b',mask_strings(match[0]))
            width = next(alignments,None)
            if width is None or not alignment: raise LLVMError('could not read byte memory alignment')
            return match[0][:alignment.start(1)]+width+match[0][alignment.end(1):]

        canonical = re.sub(pattern,align,canonical)
        if next(alignments,None) is not None: raise LLVMError('could not match byte memory alignments')
        return canonical


def preserve_null_pointer_layout_text(source):
    if 'datalayout' not in source: return source,False
    tokens = (token for token in _IR_COMPAT_TOKEN.finditer(source) if not token[0].startswith(';'))
    chunks = []
    start = 0
    null_ones = False
    for token in tokens:
        if token[0]=='source_filename':
            next(tokens,None)
            next(tokens,None)
            continue
        if token[0]!='target': break
        directive,equal,value = (next(tokens,None) for _ in range(3))
        if directive is None or equal is None or equal[0]!='=' or value is None: break
        if directive[0]!='datalayout' or not value[0].startswith('"'): continue
        layout = Lowering.llvm_bytes(value[0][1:-1]).decode('latin1')
        compatible,null_ones = normalize_null_pointer_layout(layout)
        if compatible==layout: continue
        compatible = re.sub(r'[^ -~]|["\\]',lambda match:f'\\{ord(match[0]):02X}',compatible)
        chunks.extend((source[start:value.start()+1],compatible))
        start = value.end()-1
    return (''.join((*chunks,source[start:])) if chunks else source),null_ones


def normalize_vector_atomic_rmw_text(source):
    """Use typed calls for vector RMWs that old LLVM assembly parsers reject."""
    if 'atomicrmw' not in source or '<' not in source: return source
    tokens = [match for match in _IR_COMPAT_TOKEN.finditer(source) if not match[0].startswith(';')]
    words = [match[0] for match in tokens]
    globals_ = set(word for word in words if word.startswith('@'))
    stops = set(ATOMIC_RMW_ORDERINGS) | {'syncscope'}

    def top_token(start, targets):
        depth = 0
        for index in range(start,len(words)):
            word = words[index]
            if depth==0:
                if word in targets: return index
                if word in ('=','}','atomicrmw'): break
            if word in ('[','{','(','<'): depth += 1
            if word in (']','}',')','>'): depth -= 1
        return None

    declarations = {}
    pieces = []
    start = 0
    for index,word in enumerate(words):
        if word!='atomicrmw': continue
        at = index+1
        volatile = words[at:at+1]==['volatile']
        at += volatile
        elementwise = words[at:at+1]==['elementwise']
        at += elementwise
        if at>=len(words) or words[at] not in ATOMIC_RMW-ATOMIC_FLOAT_RMW: continue
        operation = words[at]
        comma = top_token(at+1,{','})
        if comma is None or comma+6>=len(words): continue
        opening,count,times,lane = words[comma+1:comma+5]
        count = count.lstrip('0')
        if opening!='<' or times!='x' or not count.isdecimal(): continue
        if re.fullmatch(r'i[0-9]+',lane): lane = 'i'+lane[1:].lstrip('0')
        suffix = VECTOR_OVERLOAD_SUFFIXES.get(lane,lane)
        intrinsic = f'llvm.fontcircuit.atomic.rmw.{operation}.v{count}{suffix}'
        if VECTOR_ATOMIC_RMW.fullmatch(intrinsic) is None: continue
        closing = comma+5
        if lane=='ptr' and words[closing:closing+4]==['addrspace','(','0',')']: closing += 4
        if closing>=len(words) or words[closing]!='>':
            continue
        ordering = top_token(closing+1,stops)
        if ordering is None or ordering==closing+1: continue
        operand_end = ordering
        if words[ordering]=='syncscope':
            scope = words[ordering+1:ordering+4]
            if len(scope)!=3 or scope[0]!='(' or scope[2]!=')' or not scope[1].startswith('"'):
                continue
            if Lowering.llvm_bytes(scope[1][1:-1])!=b'singlethread':
                raise LLVMError('only default and singlethread atomic scopes are supported')
            ordering += 4
        if ordering>=len(words) or words[ordering] not in ATOMIC_RMW_ORDERINGS: continue
        align = 0  # LLVM defaults the omitted alignment to the entire vector size.
        end = ordering
        if words[ordering+1:ordering+3]==[',','align']:
            end = ordering+3
            number = words[end].lstrip('0') if end<len(words) else ''
            if not number.isdecimal(): continue
            if len(number)>10 or int(number)>1<<32:
                raise LLVMError('invalid atomic alignment')
            align = int(number)
        vector = f'<{count} x {lane}>'
        name = '@'+intrinsic
        if name not in globals_:
            declarations[name] = f'declare {vector} {name}(ptr, {vector}, i32, i64, i1, i1)'
        pointer = source[tokens[at+1].start():tokens[comma].start()]
        value = source[tokens[comma+1].start():tokens[operand_end].start()]
        code = ATOMIC_RMW_ORDERINGS.index(words[ordering])
        call = f'call {vector} {name}({pointer}, {value}, i32 {code}, i64 {align}, i1 {int(elementwise)}, i1 {int(volatile)})'
        pieces.extend((source[start:tokens[index].start()],call))
        start = tokens[end].end()
    if not pieces: return source
    return ''.join((*pieces,source[start:],'\n','\n'.join(declarations.values()),'\n'))


def preserve_newer_instructions_text(source, *, older_reader):
    operations_to_scan = INT_TO_FLOAT_CASTS | {'atomicrmw'}
    if older_reader: operations_to_scan |= {'ptrtoint','ptrtoaddr'}
    if not any(name in source for name in operations_to_scan):
        return source,{}
    tokens = (match for match in _IR_COMPAT_TOKEN.finditer(source) if not match[0].startswith(';'))
    counts = dict.fromkeys(('atomicrmw','ptrtoint',*sorted(INT_TO_FLOAT_CASTS)),0)
    operations = {key:{} for key in counts}
    atomic_compat = ATOMIC_EXTREMA_COMPAT if older_reader else ATOMIC_NUMBER_EXTREMA_COMPAT
    chunks = []
    start = 0
    for keyword in tokens:
        if keyword[0] not in operations_to_scan: continue
        operand = next(tokens,None)
        if operand is None: break
        if keyword[0] in INT_TO_FLOAT_CASTS:
            if operand[0] in ('(',':'): continue
            group = keyword[0]
            counts[group] += 1
            flags = []
            while operand is not None and operand[0] in INT_TO_FLOAT_FLAGS:
                flags.append(operand[0])
                chunks.append(source[start:operand.start()])
                start = operand.end()
                operand = next(tokens,None)
            if flags: operations[group][counts[group]] = ' '.join(flags)
            continue
        if keyword[0]=='atomicrmw':
            if operand[0]=='volatile': operand = next(tokens,None)
            elementwise = operand if operand is not None and operand[0]=='elementwise' else None
            if elementwise is not None: operand = next(tokens,None)
            if operand is None or operand[0] not in ATOMIC_RMW: continue
            group,operation = 'atomicrmw',operand[0]
            replacement = atomic_compat.get(operation)
            counts[group] += 1
            if elementwise is not None:
                chunks.append(source[start:elementwise.start()])
                start = elementwise.end()
            if replacement:
                chunks.extend((source[start:operand.start()],replacement))
                start = operand.end()
            if elementwise is not None or replacement:
                operations[group][counts[group]] = (operation if replacement else None,elementwise is not None)
            continue
        else:
            if operand[0]=='(' and keyword[0]=='ptrtoaddr':
                raise LLVMError('ptrtoaddr constant expressions require the LLVM 22 reader')
            if operand[0] in ('(',':'): continue
            group,operation = 'ptrtoint',keyword[0]
            replacement = 'ptrtoint' if operation=='ptrtoaddr' else None
            field = keyword
        counts[group] += 1
        if replacement is None: continue
        operations[group][counts[group]] = operation
        chunks.extend((source[start:field.start()],replacement))
        start = field.end()
    rewrites = {key:(counts[key],overrides) for key,overrides in operations.items() if overrides}
    return ''.join((*chunks,source[start:])),rewrites


def attach_instruction_compatibility(text, rewrites):
    # LLVM's canonical spelling gives each of these instructions a single line.
    local = r'%(?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+)'
    pattern = rf'(?m)^[ \t]+(?:{local} = )?(?P<group>atomicrmw|ptrtoint|sitofp|uitofp)(?: (?:volatile )?(?P<operation>[a-z_]+))?\b[^\n]*$'
    counts = Counter()

    def attach(match):
        group = match['group']
        if group not in rewrites: return match[0]
        counts[group] += 1
        operation = rewrites[group][1].get(counts[group])
        if operation is None: return match[0]
        if group=='atomicrmw':
            exact,elementwise = operation
            if exact and match['operation']!=ATOMIC_EXTREMA_COMPAT[exact]:
                raise LLVMError('could not associate an atomic extrema opcode with its instruction')
            tags = []
            if exact: tags.append((ATOMIC_EXTREMA_METADATA,f'!"{exact}"'))
            if elementwise: tags.append((ATOMIC_ELEMENTWISE_METADATA,''))
        else:
            tag = PTRTOADDR_METADATA if group=='ptrtoint' else CAST_FLAGS_METADATA
            tags = [(tag,f'!"{operation}"')]
        syntax = mask_strings(match[0])
        for tag,_ in tags:
            if tag+' ' in syntax: raise LLVMError(f'conflicting {tag} metadata')
        return match[0]+''.join(f', {tag} !{{{value}}}' for tag,value in tags)

    text = re.sub(pattern,attach,text)
    if any(counts[group]!=count for group,(count,_) in rewrites.items()):
        raise LLVMError('could not associate compatibility opcodes with their instructions')
    return text


def verify_compat_address_width(inst, layout):
    source = next(inst.operands).type
    target = inst.type
    if source.is_vector:
        source = next(iter(source.elements))
        target = next(iter(target.elements))
    space = re.search(r'\baddrspace\((\d+)\)',str(source))
    address_space = int(space[1]) if space else 0
    widths = {0:64}
    for match in re.finditer(r'(?:^|-)p[ue]*(\d*)(?:\([^)]*\))?:([0-9:]+)(?=-|$)',layout):
        fields = match[2].split(':')
        widths[int(match[1] or 0)] = int(fields[3] if len(fields)>3 else fields[0])
    if target.type_width!=widths.get(address_space,widths[0]):
        raise LLVMError('ptrtoaddr requires the pointer index width')


def read_native_byte_bitcode(source, reason):
    """Read newer byte records as text before applying the usual IR validation."""
    if llvm.llvm_version_info>=(23,):
        with llvm.create_context() as context, llvm.parse_bitcode(source,context=context) as module:
            return str(module)
    candidates = tuple(dict.fromkeys(path for name in ('llvm-dis-23','llvm-dis')
                                     if (path := shutil.which(name))))
    if not candidates:
        raise LLVMError(f'{reason} requires LLVM 23-compatible llvm-dis on PATH')
    failures = []
    for path in candidates:
        try:
            with TemporaryFile() as output:
                process = subprocess.run([path,'-o','-','-'],input=source,stdout=output,
                                         stderr=subprocess.PIPE,timeout=20)
                if process.returncode==0:
                    output.seek(0)
                    return output.read(MAX_SOURCE_BYTES+1).decode('utf-8')
                failures.append(process.stderr[:2048].decode('utf-8','replace').strip())
        except (OSError,subprocess.TimeoutExpired) as error:
            failures.append(str(error))
    detail = next((item for item in reversed(failures) if item),'reader returned an error')
    raise LLVMError(f'could not disassemble {reason} with LLVM 23-compatible llvm-dis: {detail}')


def parse(source):
    if isinstance(source, Path):
        with source.open('rb') as stream: source = stream.read(MAX_SOURCE_BYTES+1)
    if len(source)>MAX_SOURCE_BYTES or len(source.encode('utf-8') if isinstance(source,str) else source)>MAX_SOURCE_BYTES:
        raise LLVMError('source exceeds 1 MiB')
    context = llvm.create_context()  # Keep named types stable across builds.
    module = None
    original_source = source

    def reparse(text):
        nonlocal context,module
        module.close()
        module = None
        context.close()
        # A fresh context preserves the original names of identified types.
        context = llvm.create_context()
        module = llvm.parse_assembly(text,context=context)

    def prepare_assembly(text):
        text = normalize_vector_intrinsic_text(text)
        text,byte_types = normalize_byte_types_text(text)
        if byte_types: text = normalize_byte_casts_text(text)
        return text,byte_types

    def parse_compatible_bitcode(data, byte_types):
        try:
            return llvm.parse_bitcode(data,context=context)
        except RuntimeError as error:
            if byte_types and 'Invalid cast' in str(error):
                raise NativeByteBitcodeRequired('native byte cast') from None
            raise

    try:
        aliases = {}
        auxiliary = set()
        newer_intrinsics = llvm.llvm_version_info>=(22,)
        modern_cast_flags = llvm.llvm_version_info>=(23,)
        attribute_markers = {}
        byte_types = False
        rewrites = {}
        is_bitcode = isinstance(source,bytes) and source.startswith((b'BC\xc0\xde', b'\xde\xc0\x17\x0b'))
        if is_bitcode:
            source,null_ones = preserve_null_pointer_layout_bitcode(source)
            source,byte_types = preserve_byte_types_bitcode(source)
            source,aliases,auxiliary = preserve_intrinsic_names(source,older_reader=not newer_intrinsics)
            if not modern_cast_flags:
                source,rewrites = preserve_newer_instructions(source,older_reader=not newer_intrinsics)
            try:
                module = parse_compatible_bitcode(source,byte_types)
            except RuntimeError as error:
                if modern_cast_flags or not any(f'Unknown attribute kind ({kind})' in str(error)
                                                for kind in MODERN_ATTRIBUTE_KINDS):
                    raise
                compatible,attribute_markers = preserve_modern_function_attributes_bitcode(source)
                if not attribute_markers: raise
                context.close()
                context = llvm.create_context()
                module = parse_compatible_bitcode(compatible,byte_types)
        else:
            text = source.decode('utf-8') if isinstance(source,bytes) else source
            text,null_ones = preserve_null_pointer_layout_text(text)
            if not modern_cast_flags: text,attribute_markers = preserve_modern_function_attributes_text(text)
            text,aliases = preserve_intrinsic_text(text,older_reader=not newer_intrinsics)
            if not modern_cast_flags:
                text = normalize_vector_atomic_rmw_text(text)
                text,rewrites = preserve_newer_instructions_text(text,older_reader=not newer_intrinsics)
            if llvm.llvm_version_info<(23,):
                # Old APFloat readers can abort before reporting a parse
                # error on a long decimal significand.
                text = normalize_floating_literals(text,long_decimals_only=True)
            try:
                assembly,byte_types = prepare_assembly(text)
                module = llvm.parse_assembly(assembly,context=context)
            except RuntimeError:
                if llvm.llvm_version_info>=(23,): raise
                compatible = normalize_floating_literals(text)
                if compatible is text: raise
                context.close()
                context = llvm.create_context()
                assembly,byte_types = prepare_assembly(compatible)
                module = llvm.parse_assembly(assembly,context=context)
            text = assembly
        if byte_types or null_ones or attribute_markers or rewrites or is_bitcode and not modern_cast_flags:
            original = str(module)
            compatible = (restore_modern_function_attributes_text(module,attribute_markers,upgrade_legacy=is_bitcode)
                          if attribute_markers else original)
            if rewrites: compatible = attach_instruction_compatibility(compatible,rewrites)
            if is_bitcode and not modern_cast_flags:
                # The old binary reader materializes vector RMWs that its
                # assembly reader and verifier do not accept.
                compatible = normalize_vector_atomic_rmw_text(compatible)
            if null_ones:
                if re.search(rf'(?m)^{re.escape(NULL_POINTER_LAYOUT_METADATA)} = ',compatible):
                    raise LLVMError('conflicting null pointer layout metadata')
                compatible += f'\n{NULL_POINTER_LAYOUT_METADATA} = !{{}}\n'
            if byte_types:
                if re.search(rf'(?m)^{re.escape(BYTE_TYPES_METADATA)} = ',compatible):
                    raise LLVMError('conflicting byte type metadata')
                if not is_bitcode: compatible = byte_type_alignments(text,compatible)
                compatible += f'\n{BYTE_TYPES_METADATA} = !{{}}\n'
            if compatible is not original: reparse(compatible)
        normalized = normalize_preserved_intrinsics(module,aliases,auxiliary) if aliases else None
        if not newer_intrinsics:
            if normalized is not None: reparse(normalized)
            normalized = normalize_newer_intrinsic_signatures(module)
        if normalized is not None:
            reparse(normalized)
        normalize_vector_memory_overloads(module)
        if llvm.llvm_version_info<(21,): normalize_typed_memset_patterns(module)
        if llvm.llvm_version_info[:1]==(22,):
            normalized = normalize_callee_type_metadata(module)
            if normalized is not None: reparse(normalized)
        try:
            module.verify()
        except RuntimeError as error:
            message = str(error)
            needs_assume_compat = 'the second argument should be a constant integral value' in message
            byte_atomic = 'atomic memory access' in message
            if newer_intrinsics and not (needs_assume_compat or byte_atomic): raise
            original = str(module)
            compatible = original if newer_intrinsics else vector_atomics_for_verification(module,original)
            if byte_atomic and f'\n{BYTE_TYPES_METADATA} = !{{}}\n' in original:
                # Check the real storage width while retaining the carrier IR for lowering.
                compatible = rewrite_byte_carriers(compatible)
            if needs_assume_compat:
                rewritten = assume_sizes_for_verification(compatible)
                if rewritten!=compatible: module._llvmfont_runtime_assumes = True
                compatible = rewritten
            if compatible==original: raise
            with llvm.create_context() as check_context, llvm.parse_assembly(compatible,context=check_context) as verified:
                verified.verify()
        if 'ptrtoint' in rewrites:
            for function in module.functions:
                for block in function.blocks:
                    for inst in block.instructions:
                        if inst.opcode=='ptrtoint' and PTRTOADDR_METADATA in metadata_tags(inst):
                            verify_compat_address_width(inst,module.data_layout)
        return module
    except NativeByteBitcodeRequired as error:
        if module is not None: module.close()
        context.close()
        try:
            return parse(read_native_byte_bitcode(original_source,str(error)))
        except (RuntimeError,UnicodeError) as failure:
            raise LLVMError(f'LLVM byte bitcode import failed: {failure}') from None
    except (RuntimeError, UnicodeError, LLVMError, BitcodeError, FloatingLiteralError) as error:
        if module is not None: module.close()
        context.close()
        if isinstance(error, LLVMError): raise
        raise LLVMError(f'LLVM parsing/verification failed: {error}') from None


class Lowering:
    def __init__(self, module, limits, pointer_model='opaque', *, relative_addresses=False):
        self.module, self.limits = module, limits
        self.virtual_pointers = pointer_model=='virtual'
        self.c = Circuit(limits.max_gates)
        self.flags = {}
        self.symbol_keys = {}
        self.functions = {self.symbol_key(f):f for f in module.functions}
        self.globals = {self.symbol_key(g):g for g in module.global_variables}
        # llvmlite does not expose alias, ifunc or metadata iterators. Read
        # their canonical, LLVM-verified spelling.
        self.aliases = {}
        self.used_aliases = set()
        self.ifuncs = {}
        self.resolved_ifuncs = {}
        self.resolving_ifuncs = set()
        self.unresolved_weak_used = False
        self.checking_functions = set()
        self.metadata_nodes = {}
        self.symbol_type_metadata = {}
        self.type_checks = {}
        self.type_members = {}
        self.comdats = {}
        self.used_comdats = set()
        self.odr_definitions = {}
        self.function_attributes = {}
        attribute_groups = {}
        module_text = str(module)
        self.byte_types = f'\n{BYTE_TYPES_METADATA} = !{{}}\n' in module_text
        self.byte_casts = set()
        if not self.byte_types and rewrite_byte_carriers(module_text)!=module_text:
            raise LLVMError('unsupported integer type reserved for byte values')
        relative_vtables = any(name.startswith('_ZTV') and (not value.is_declaration or name in EH_STANDARD_VTABLES) and
                               RELATIVE_VTABLE_TYPE.fullmatch(str(value.global_value_type))
                               for name,value in self.globals.items())
        relative_load = ('llvm.type.checked.load.relative' in self.functions or
                         any(name.startswith('llvm.load.relative.') for name in self.functions))
        syntax = mask_strings(module_text)
        self.relative_runtime_vtables = (relative_vtables or bool(RELATIVE_RTTI_ADDRESS.search(syntax)) or
                                         relative_load and any(name in self.functions for name in
                                                               ('__cxa_call_unexpected',*EH_IMPLICIT_THROWS,*CXX_THROWING_NEW,
                                                                *EH_MESSAGE_THROWS,*EH_STANDARD_METHODS,
                                                                *GNU_STRING_LIBRARY)))
        self.relative_addresses = self.virtual_pointers and (
            relative_addresses or self.relative_runtime_vtables or relative_load or
            bool(re.search(r'\bi32 trunc \(i64 sub \(i64 ptrtoint \(',syntax)))
        self.address_shift = RELATIVE_ADDRESS_SHIFT if self.relative_addresses else 32
        for line in module_text.splitlines():
            comdat = re.fullmatch(r'(\$(?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+)) = comdat (\w+)',line)
            if comdat: self.comdats[comdat[1]] = comdat[2]
            symbol = re.fullmatch(r'(@(?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+)) = ((?:[a-z_]+(?:\([^)]*\))?\s+)*)'
                                  r'(alias|ifunc) (.*)',line)
            if symbol:
                symbols = self.aliases if symbol[3]=='alias' else self.ifuncs
                symbols[self.global_name(symbol[1])] = (symbol[2],split_top(symbol[4]))
            node = re.fullmatch(r'!(\d+) = (?:distinct )?!\{(.*)\}',line)
            if node: self.metadata_nodes[node[1]] = split_top(node[2]) if node[2].strip() else []
            attributes = re.fullmatch(r'attributes #(\d+) = \{\s*(.*?)\s*\}',line)
            if attributes: attribute_groups[attributes[1]] = attributes[2]
            if '!type ' in line and line.startswith(('@','define ','declare ')):
                types = re.findall(r'\s!type !(\d+)\b',mask_strings(line))
                if types:
                    if line.startswith('@'):
                        spelling = re.match(r'(@(?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+))\s*=',line)[1]
                    else:
                        start,end = callee_span(line)
                        spelling = line[start:end-1].strip()
                    self.symbol_type_metadata[self.global_name(spelling)] = types
        self.noipa = any(re.search(r'\bnoipa\b',mask_strings(attrs)) or
                         any(key==FUNCTION_FLAG_SPELLINGS['noipa'] and not value
                             for key,value in STRING_ATTRIBUTES.findall(attrs))
                         for attrs in attribute_groups.values())
        # LLVMPrintValueToString assigns metadata slots in a function's scope;
        # those numbers need not match LLVMPrintModuleToString. Match tagged
        # instructions in order against their module-level spelling. Attribute
        # group slots can differ as well; quoted strings remain literal.
        self.metadata_texts = {}
        bodies = re.findall(r'^(define [^\n]*)\n(.*?)^}',module_text,re.M|re.S)
        definitions = [f for f in module.functions if not f.is_declaration]
        if len(bodies)!=len(definitions): raise LLVMError('cannot resolve canonical function metadata')
        for function,(header,body) in zip(definitions,bodies):
            # llvmlite's function iterator also includes return and parameter attributes.
            group = re.search(r'\s#(\d+)\b',mask_strings(header))
            if group: self.function_attributes[function] = attribute_groups[group[1]]
            cursor = 0
            for block in function.blocks:
                for inst in block.instructions:
                    metadata_argument = False
                    if inst.opcode in ('call','invoke'):
                        callee = list(inst.operands)[-1]
                        metadata_argument = (callee.value_kind.name=='function' and
                                             (callee.name=='llvm.experimental.noalias.scope.decl' or
                                              callee.name in TYPE_METADATA_INTRINSICS or
                                              callee.name in AARCH64_FP_SYSREG_INTRINSICS))
                    if not metadata_tags(inst) and not metadata_argument: continue
                    text = str(inst).strip()
                    pattern,position = [],0
                    for slot in re.finditer(r'[!#]\d+',mask_strings(text)):
                        pattern.extend((re.escape(text[position:slot.start()]),re.escape(slot[0][0])+r'\d+'))
                        position = slot.end()
                    pattern.append(re.escape(text[position:]))
                    match = re.compile(r'^  '+''.join(pattern),re.M).search(body,cursor)
                    if not match: raise LLVMError('cannot resolve canonical instruction metadata')
                    self.metadata_texts[inst] = match[0]
                    cursor = match.end()
        self.function_ids = {name:0x80000000+i for i,name in enumerate(self.functions,1)}
        self.function_headers = {}
        self.function_signatures = {}
        self.abi_types = {}
        self.source_types = {}
        self.store_sizes = {}
        self.scalable_types = {}
        self.scalable_vectors_used = False
        self.frames = [[]]  # The outer ABI adapter owns entry/result storage.
        self.swift_async_context_calls = {}
        self.swift_error_arguments = {}
        self.variadic_ir_used = False
        self.variadic_argument_types = {}
        self.variadic_frames = {}
        self.variadic_frame_stack = []
        self.mips_vararg_stack_offsets = {}
        self.next_variadic_frame = 1
        triple = module.triple.split('-')
        self.apple_exception_rtti = triple[1:2]==['apple']
        self.va_list_abi = None
        if module.triple in ('','unknown-unknown-unknown'):
            self.va_list_abi = 'portable'
        elif triple[0]=='x86_64':
            if 'windows' in triple:
                self.va_list_abi = 'win64'
            elif not any('x32' in part for part in triple) and any(
                    re.fullmatch(r'linux|(?:darwin|macosx?|freebsd)[\d.]*',part) for part in triple[1:]):
                self.va_list_abi = 'sysv'
        elif triple[0] in ('aarch64','aarch64_be') and 'linux' in triple and not any('ilp32' in part for part in triple):
            self.va_list_abi = 'aapcs64'
        elif triple[0] in ('arm64','aarch64') and 'windows' in triple:
            self.va_list_abi = 'windows_arm64'
        elif triple[0] in ('arm64','aarch64','arm64e') and any(
                re.fullmatch(r'(?:darwin|macosx?|ios|tvos|watchos|xros)[\d.]*',part) for part in triple[1:]):
            self.va_list_abi = 'darwin_arm64'
        target_abi = None
        if triple[0] in ('riscv32','loongarch32','loongarch64') or (triple[0]=='riscv64' and 'linux' in triple):
            flags = re.search(r'^!llvm\.module\.flags = !\{([^}]*)\}$',module_text,re.M)
            for slot in re.findall(r'!(\d+)',flags[1] if flags else ''):
                node = self.metadata_nodes.get(slot,())
                if len(node)==3 and node[1]=='!"target-abi"':
                    target_abi = node[2].removeprefix('!"').removesuffix('"')
                    break
        self.target_abi = target_abi
        if triple[0]=='riscv64' and 'linux' in triple and not any('ilp32' in part for part in triple):
            self.va_list_abi = 'riscv64'
        self.abi_va_start_functions = set()
        self.address_taken = set()
        self.indirect_calls = {}
        self.musttail_calls = {}
        self.musttail_functions = set()
        self.block_ids = {}
        self.block_lookups = {}
        self.indirect_branches = {}
        self.switch_cases = {}
        self.inline_assembly = {}
        self.call_targets = {}
        self.callee_constraints = {}
        self.result_contracts = {}
        self.float_math_masks = {}
        self.assumptions = {}
        self.initializers = []
        self.destructors = []
        self.destructor_kinds = set()
        self.destructor_targets = {}
        self.exit_entries = []
        self.destructor_runtime_used = False
        self.thread_destructor_runtime_used = False
        self.thread_destructor_closed = False
        self.dso_handle_used = False
        self.global_pointers = {}
        self.global_initializing = set()
        self.mutable_globals = set()
        self.thread_local_models = {}
        for name,value in self.globals.items():
            header = re.split(r'\b(?:global|constant)\b',syntax_text(str(value)),maxsplit=1)[0]
            tls = re.search(r'\bthread_local(?:\((\w+)\))?',header)
            if tls: self.thread_local_models[name] = tls[1] or 'generaldynamic'
        self.thread_local_globals = {}
        self.pointer_memory_used = False
        self.pointer_storage_used = False
        self.packed_vector_memory_used = False
        self.heap_objects = set()
        self.heap_runtime_used = False
        self.cxx_allocations = {}
        self.cxx_heap_used = False
        self.cxx_nothrow_used = False
        self.cxx_nothrow_object_used = False
        self.cxx_placement_used = False
        self.atomic_memory_used = False
        self.atomic_rmw_operations = {}
        self.atomic_rmw_alignments = {}
        self.atomic_vector_rmws = set()
        self.elementwise_atomic_rmws = set()
        self.address_only_casts = set()
        self.native_address_cast_used = bool(re.search(r'(?<![-a-zA-Z$._0-9@%!])ptrtoaddr ',syntax))
        self.atomic_memory_intrinsics = set()
        self.cxx_guards_used = False
        self.fixed_point_used = False
        self.halted = 0  # Predicated, shape-local termination shared across frames.
        self.unwinding = 0
        self.thrown_exception = Pointer(self.c.const(0,32),self.c.const(0,64))
        self.exception_objects = {}
        self.exception_flights = {}
        self.exception_reference_width = limits.max_lowered_instructions.bit_length()+1
        self.exception_handlers = []
        self.exception_continuations = []
        self.exception_types = {}
        self.exception_type_names = {}
        self.pending_runtime_rtti = {}
        self.runtime_rtti_vtables = {}
        self.runtime_rtti_names = {}
        self.cxx_hash_used = False
        self.exception_pointer_types = {}
        self.exception_function_types = set()
        self.exception_null_members = {}
        self.exception_bases = {}
        self.rtti_subobject_paths = {}
        self.class_rtti_layouts = {}
        self.exception_base_paths = {}
        self.exception_throw_types = set()
        self.dynamic_exception_rtti = False
        self.dynamic_exception_destructor = False
        self.exception_rtti_pointers = {}
        self.dynamic_cast_used = False
        self.dynamic_cast_rtti = {}
        self.dynamic_cast_headers = {}
        self.exception_type_uses = {}
        self.exception_destructors = set()
        self.landing_pads = {None:(False,(EH_CATCH_ALL,))}  # The runtime catch inside __cxa_call_unexpected.
        self.exception_filters = {}
        self.exception_filter_ids = {}
        self.exception_unexpected_used = False
        self.unexpected_targets = []
        self.default_unexpected = Pointer(self.c.const(self.function_ids.get('_ZSt9terminatev',EH_DEFAULT_UNEXPECTED),32),
                                          self.c.const(0,64))
        self.unexpected_handler = self.default_unexpected
        self.standard_exception_vtables = {}
        self.standard_exception_virtual_targets = {}
        self.standard_exception_messages = {}
        self.exception_message_references = {}
        self.exception_message_runtime_used = False
        self.message_exception_payloads = set()
        self.empty_exception_message = None
        self.gnu_cow_empty = None
        self.gnu_cow_used = (GNU_COW_EMPTY in self.globals or any(
            name in self.functions for name in GNU_COW_LIBRARY) or any(
            name in EH_STANDARD_METHODS and EH_STANDARD_METHODS[name][1]=='gnu_cow' for name in self.functions))
        self.exceptions_used = False
        self.terminators_used = set()
        self.ubsantrap_codes = set()
        self.passthrough_intrinsics = set()
        self.linker_relocation_symbols = set()
        self.annotation_intrinsics = set()
        self.floating_bits_used = False
        self.floating_bit_intrinsics = set()
        self.floating_constants = {}
        self.fcmp_modes = {}
        self.constrained_fcmp_predicates = {}
        self.float_minmax_modes = {}
        self.float_rounding = {}
        self.float_sqrt_modes = {}
        self.float_frexp_modes = {}
        self.float_fma_modes = {}
        self.float_conversion_modes = {}
        self.float_cast_demanded_lanes = {}
        self.fptrunc_round_modes = {}
        self.float_rounding_modes = {}
        self.rounding_state = self.c.const(1,3)
        target = llvm.get_triple_parts(module.triple)
        self.x86_mxcsr = target.Arch in ('i386','x86_64')
        self.x86_32 = target.Arch=='i386'
        self.x86_mxcsr_observed = False
        self.x86_mxcsr_denormal = 0
        self.x86_mxcsr_daz = self.x86_mxcsr_ftz = 0
        self.x86_x87_rounding = self.rounding_state
        self.x86_x87_default_control = 0x027f if target.OS=='windows' and target.Env=='msvc' else X86_X87_DEFAULT_CONTROL
        self.x86_x87_context = self.c.const(self.x86_x87_default_control & X86_X87_CONTROL_CONTEXT,16)
        self.x86_x87_status = self.c.const(0,FP_STATUS_WIDTH)
        self.x86_x87_status_context = self.c.const(0,16)
        self.x86_x87_empty_tags = self.c.const(-1,8)
        self.x86_x87_last_operation = tuple(self.c.const(0,width) for width in (32,16,16,32,16))
        self.riscv_fcsr_width = {'riscv32':32,'riscv64':64}.get(target.Arch)
        self.riscv_fcsr_written = False
        self.loongarch_fcsr = (target.Arch in LOONGARCH_ABI_NAMES and target.Env not in ('gnusf','muslsf') and
                              target_abi in (None,'ilp32f','ilp32d','lp64f','lp64d'))
        self.loongarch_fcsr_observed = False
        self.loongarch_fp_causes = self.c.const(0,FP_STATUS_WIDTH)
        self.loongarch_fp_events = None
        self.loongarch_exact_fp_ops = set()
        self.fp_tininess_before_rounding = target.Arch.startswith(('aarch64','arm','thumb'))
        self.fp_fma_invalid_with_quiet_nan = (self.fp_tininess_before_rounding or
                                              target.Arch.startswith(('riscv','loongarch')))
        fenv_arch = 'aarch64' if target.Arch=='aarch64_be' else target.Arch
        if target.Arch in ('arm','armeb','thumb','thumbeb'): fenv_arch = 'arm'
        self.arm32_fpscr = fenv_arch=='arm'
        self.aarch64_fp_registers = fenv_arch in ('aarch64','aarch64_32')
        self.aarch64_half_functions = set()
        if self.aarch64_fp_registers:
            for function,attributes in self.function_attributes.items():
                features = re.search(r'"target-features"="([^"]*)"',attributes)
                if features:
                    # Require the LLVM feature explicitly. Disabling the base FP ISA also disables FP16.
                    fp16 = [feature for feature in features[1].split(',')
                            if feature in ('+fullfp16','-fullfp16','-fp-armv8')]
                    if fp16 and fp16[-1]=='+fullfp16': self.aarch64_half_functions.add(function)
        self.aarch64_fp_sysregs = {}
        fenv_env = 'gnueabihf' if target.Env=='gnueabihft64' else target.Env
        self.c_rounding_abi = (LINUX_C_ROUNDING_ABIS.get((fenv_arch,fenv_env))
                               if target.OS=='linux' else None)
        if target.Arch in ('riscv64','loongarch64') and target_abi not in (None,'lp64f','lp64d'):
            self.c_rounding_abi = None
        if target.Arch=='riscv32' and target_abi not in (None,'ilp32f','ilp32d'):
            self.c_rounding_abi = None
        self.c_fp_status_abi = (GLIBC_FP_STATUS_ABIS.get(fenv_arch)
                                if fenv_env in ('gnu','gnueabihf','gnux32') and self.c_rounding_abi is not None else None)
        self.c_fenv_abi = None
        if self.c_fp_status_abi is not None:
            if self.riscv_fcsr_width is not None: self.c_fenv_abi = 'riscv'
            elif fenv_arch in ('aarch64','arm','loongarch64','i386','x86_64'): self.c_fenv_abi = fenv_arch
        self.c_x86_fenv = self.c_fenv_abi in ('i386','x86_64')
        self.aarch64_fpcr_context = self.c.const(0,32)
        self.aarch64_fpsr_context = self.c.const(0,32)
        self.arm_fpscr_context = self.c.const(0,32)
        self.c_fenv_calls = set()
        self.float_exception_ops = set()
        self.fp_status = self.c.const(0,FP_STATUS_WIDTH)
        self.float_arithmetic_modes = {}
        self.powi_runtime_exponents = {}
        self.remainders_from_binary32 = set()
        self.invariant_intrinsics = set()
        self.invariant_regions = set()
        self.invariant_ends = set()
        self.next_invariant_token = 0x60000000
        self.noalias_scope_declarations = {}
        self.noalias_scopes = set()
        self.noalias_domains = set()
        self.constant_queries = {}
        self.constant_query_intrinsics = set()
        self.check_control_intrinsics = set()
        self.runtime_check_kinds = set()
        self.ubsan_check_kinds = set()
        self.inrange_gep_used = False
        self.standalone_gep_flags_used = False
        self.pointer_samesign_used = False
        self.inert_personality_functions = set()
        self.vector_structure_intrinsics = set()
        self.vector_length_intrinsics = set()
        self.scaled_vector_lengths = {}
        self.vscale_calls = {}
        self.entry_vscale_bounds = (1,None)
        self.vector_search_intrinsics = set()
        self.partial_reduction_intrinsics = set()
        self.matrix_intrinsics = set()
        self.matrix_memory_alignments = {}
        self.histogram_intrinsics = set()
        self.masked_alignment_operands = {}
        self.masked_call_contracts_used = False
        self.vp_intrinsics = set()
        self.vp_predicates = {}
        self.vp_memory_alignments = {}
        self.overaligned_vector_gep = False
        self.memory = {}  # allocation -> list[Scalar byte]; all values are wires
        self.object_sizes = {}  # Retain bounds after frame deallocation for pointer arithmetic.
        self.stack_live = {}
        self.stack_saves = {}
        self.inalloca_allocations = set()
        self.inalloca_calls = {}
        self.stack_alloca_available = {}  # Actual allocas, with a use predicate for argument slots.
        self.preallocated_setups = {}  # Instruction -> slot types in preallocated-argument order.
        self.preallocated_arguments = {}  # Intrinsic call -> slot index.
        self.preallocated_calls = {}  # Bundled call -> setup operand and argument positions.
        self.pointer_cases = {}  # Optional bounded static size-analysis facts.
        self.readonly = set()
        self.alive = {}
        self.lifetime_allocas = set()
        self.sizeless_lifetime_allocas = set()
        self.sizeless_lifetime_objects = set()
        self.dynamic_lifetime_used = False
        self.alloca_strides = {}
        self.next_object = 1
        self.lowered = 0
        self.validated = set()
        self.type_modules = []
        stack32_abi = None
        self.loongarch_soft_float = target.Env in ('gnusf','muslsf')
        if target.Arch=='i386':
            stack32_abi = {'linux':'i386','windows':'win32'}.get(target.OS)
        elif target.Arch=='wasm32':
            stack32_abi = 'wasm32'
        elif target.Arch=='wasm64':
            self.va_list_abi = 'wasm64'
        elif target.Arch=='riscv32' and target.ObjectFormat=='ELF':
            stack32_abi = 'riscv32'
            if self.target_abi is None and any('+e' in self.target_features(f) for f in self.function_attributes):
                self.target_abi = 'ilp32e'
        elif target.Arch=='loongarch32' and target.ObjectFormat=='ELF':
            stack32_abi = 'loongarch32'
        elif target.Arch=='loongarch64' and target.ObjectFormat=='ELF':
            self.va_list_abi = 'loongarch64'
        elif target.Arch in ('powerpc64','powerpc64le') and target.ObjectFormat=='ELF' and target.OS=='linux':
            self.va_list_abi = 'ppc64'
        elif target.Arch in ('powerpc','powerpcle') and target.ObjectFormat=='ELF':
            stack32_abi = 'ppc32'
            self.ppc32_spe = target.SubArch=='spe' or module.triple.split('-')[-1].endswith('spe')
        elif target.Arch in ('lanai','m68k') and target.ObjectFormat=='ELF':
            stack32_abi = target.Arch
        elif target.Arch=='s390x' and target.ObjectFormat=='ELF' and target.OS=='linux':
            self.va_list_abi = 'systemz'
        elif target.Arch=='sparc' and target.ObjectFormat=='ELF':
            stack32_abi = 'sparc32'
        elif target.Arch=='sparcv9' and target.ObjectFormat=='ELF':
            self.va_list_abi = 'sparcv9'
        elif target.Arch in ('mips','mipsel','mips64','mips64el') and target.ObjectFormat=='ELF':
            if target.Env.endswith('abin32'):
                stack32_abi = 'mips_n32'
            elif target.Arch in ('mips','mipsel'):
                stack32_abi = 'mips_o32'
            else:
                self.va_list_abi = 'mips_n64'
        elif target.Arch=='hexagon' and target.ObjectFormat=='ELF':
            stack32_abi = 'hexagon_musl' if target.Env.startswith('musl') else 'hexagon'
        elif (target.Arch in ('arm','thumb') or
              (target.Arch in ('armeb','thumbeb') and target.ObjectFormat=='ELF')) and (
                target.OS in ('linux','freebsd','windows') or target.Env in ARM32_AAPCS_ENVS):
            stack32_abi = 'aapcs32'
        default_layout = ('e-m:e-p:64:64-i64:64-i128:128-n32:64-S128' if self.va_list_abi in ('riscv64','loongarch64')
                          else 'e-p:64:64-i64:64-n8:16:32:64')
        if self.va_list_abi=='darwin_arm64': default_layout = 'e-m:o-i64:64-i128:128-n32:64-S128-Fn32'
        if self.va_list_abi=='windows_arm64': default_layout = 'e-m:w-p:64:64-i32:32-i64:64-i128:128-n32:64-S128-Fn32'
        if self.va_list_abi=='ppc64': default_layout = 'e-m:e-Fn32-i64:64-i128:128-n32:64-S128-v256:256:256-v512:512:512'
        if self.va_list_abi=='mips_n64': default_layout = 'e-m:e-i8:8:32-i16:16:32-i64:64-i128:128-n32:64-S128'
        if stack32_abi=='mips_n32': default_layout = 'e-m:e-p:32:32-i8:8:32-i16:16:32-i64:64-i128:128-n32:64-S128'
        if stack32_abi=='mips_o32': default_layout = 'e-m:m-p:32:32-i8:8:32-i16:16:32-i64:64-n32-S64'
        if stack32_abi=='ppc32': default_layout = 'e-m:e-p:32:32-Fn32-i64:64-n32'
        if stack32_abi=='lanai': default_layout = 'E-m:e-p:32:32-i64:64-a:0:32-n32-S64'
        if stack32_abi=='m68k': default_layout = 'E-m:e-p:32:16:32-i8:8:8-i16:16:16-i32:16:32-n8:16:32-a:0:16-S16'
        if stack32_abi in HEXAGON_VA_LIST_ABIS:
            default_layout = ('e-m:e-p:32:32:32-a:0-n16:32-i64:64:64-i32:32:32-i16:16:16-i1:8:8-'
                              'f32:32:32-f64:64:64-v32:32:32-v64:64:64-v512:512:512-v1024:1024:1024-v2048:2048:2048')
        if stack32_abi=='i386': default_layout = 'e-m:e-p:32:32-i128:128-f64:32:64-f80:32-n8:16:32-S128'
        if target.Arch=='x86_64' and target.Env=='gnux32':
            default_layout = 'e-m:e-p:32:32-i64:64-i128:128-f80:128-n8:16:32:64-S128'
        if stack32_abi=='win32':
            f80_alignment = 128 if target.Env=='msvc' else 32
            default_layout = f'e-m:x-p:32:32-i64:64-i128:128-f80:{f80_alignment}-n8:16:32-a:0:32-S32'
        if target.Arch in WASM_VA_LIST_ABIS:
            width = 32 if target.Arch=='wasm32' else 64
            default_layout = f'e-m:e-p:{width}:{width}-i64:64-i128:128-n32:64-S128'
        if stack32_abi in ('riscv32','loongarch32'):
            stack_alignment = 32 if stack32_abi=='riscv32' and self.target_abi=='ilp32e' else 128
            default_layout = f'e-m:e-p:32:32-i64:64-n32-S{stack_alignment}'
        if stack32_abi=='aapcs32':
            mangling = 'w' if target.ObjectFormat=='COFF' else 'e'
            default_layout = f'e-m:{mangling}-p:32:32-Fi8-i64:64-v128:64:128-a:0:32-n32-S64'
        if not module.data_layout and stack32_abi not in ('lanai','m68k') and (
                target.Arch in BIG_ENDIAN_TARGETS or module.triple.split('-',1)[0] in BIG_ENDIAN_TARGETS):
            llvm.initialize_all_targets()
            try:
                with llvm.Target.from_triple(module.triple).create_target_machine() as machine, machine.target_data as data:
                    default_layout = str(data)
            except RuntimeError as error:
                raise LLVMError('the big-endian target requires an explicit data layout when its LLVM backend is unavailable') from error
        layout = module.data_layout or default_layout
        self.big_endian = next((part=='E' for part in reversed(layout.split('-')) if part in ('E','e')),False)
        if re.search(r'(?:^|-)[AGP]0*[1-9]',layout):
            raise LLVMError('non-default/non-integral pointer address spaces are unsupported')
        self.pointer_width = self.pointer_index_width = 64
        for pointer_layout in re.finditer(r'(?:^|-)p([ue]*)0*(?:\([^)]*\))?:([0-9:]+)(?=-|$)',layout):
            if pointer_layout[1]:
                raise LLVMError('non-integral default pointer representations are unsupported')
            fields = list(map(int,pointer_layout[2].split(':')))
            self.pointer_width = fields[0]
            self.pointer_index_width = fields[3] if len(fields)>3 else self.pointer_width
        if self.pointer_width not in (32,64):
            raise LLVMError('only 32-bit or 64-bit default pointers are supported')
        self.pointer_size = self.pointer_width//8
        self.null_pointer_bits = 0
        if f'\n{NULL_POINTER_LAYOUT_METADATA} = !{{}}\n' in module_text:
            self.null_pointer_bits = (1<<self.pointer_width)-1
        self.compact_addresses = self.relative_addresses or self.pointer_width==32
        self.address_identity_bits = RELATIVE_IDENTITY_BITS
        if self.pointer_width==32:
            self.va_list_abi = stack32_abi
            align = max(map(int,re.findall(r'\balign (\d+)\b',syntax_text(module_text))),default=1)
            self.address_shift = max(RELATIVE_ADDRESS_SHIFT,align.bit_length()-1)
            self.address_identity_bits = RELATIVE_ADDRESS_SHIFT+RELATIVE_IDENTITY_BITS-self.address_shift
            if self.address_identity_bits<1:
                raise ResourceLimit('32-bit address space cannot accommodate the declared alignment')
        self.max_index_extent = (1<<(self.pointer_index_width-1))-1
        self.heap_allocation_limit = min(limits.max_heap_alloc_bytes,self.max_index_extent)
        self.layout = llvm.create_target_data(layout)

    def flag(self, name, condition, active=1):
        self.flags[name] = self.c.OR(self.flags.get(name, 0), self.c.AND(active, condition))

    def live(self, active):
        return self.c.AND(active,self.c.NOT(self.halted))

    def normal(self, active):
        return self.c.AND(self.live(active),self.c.NOT(self.unwinding))

    def stop_unwinding(self, active, diagnostic):
        hit = self.c.AND(self.live(active),self.unwinding)
        if hit!=0:
            self.flag('trap.'+diagnostic,hit)
            self.halted = self.c.OR(self.halted,hit)

    def terminate(self, name, active):
        active = self.live(active)
        self.flag('trap.'+TERMINATION_DIAGNOSTICS[name],1,active)
        self.halted = self.c.OR(self.halted,active)
        return ()

    def any_poison(self, data):
        if isinstance(data, tuple):
            out = 0
            for element in data: out = self.c.OR(out, self.any_poison(element))
            return out
        return data.poison

    def mux(self, condition, yes, no):
        c = self.c
        if condition==0: return no
        if condition==1: return yes
        if isinstance(yes, tuple): return tuple(self.mux(condition, a, b) for a,b in zip(yes,no))
        poison = c.MUX(condition, yes.poison, no.poison)
        if isinstance(yes, Pointer):
            pointer = Pointer(c.mux(condition, yes.object, no.object),
                              c.mux(condition, yes.offset, no.offset), poison,
                              self.merge_origins(self.guard_origins(self.pointer_origins(yes),condition),
                                                 self.guard_origins(self.pointer_origins(no),c.NOT(condition)))
                              if self.virtual_pointers else ())
            a,b = self.pointer_facts(yes),self.pointer_facts(no)
            if a is not None and b is not None: self.record_pointer_facts(pointer,a|b)
            return pointer
        if yes.raw_bytes or no.raw_bytes:
            return self.raw_byte_value(tuple(self.mux(condition,a,b)
                                             for a,b in zip(self.raw_cells(yes),self.raw_cells(no))))
        provenance = None
        if yes.provenance is not None or no.provenance is not None:
            empty = PointerByte(Pointer(c.const(0,32),c.const(0,64)),c.const(0,3),0)
            a,b = yes.provenance or empty,no.provenance or empty
            if self.virtual_pointers and yes.value.width==8:
                # A byte with the null encoding can also come from an untyped store.
                null_byte = self.null_pointer_bits & 255
                if yes.provenance is None and c.known(yes.value)==null_byte:
                    a = PointerByte(empty.pointer,b.lane,1)
                if no.provenance is None and c.known(no.value)==null_byte:
                    b = PointerByte(empty.pointer,a.lane,1)
            bit = b.bit if a.bit is None else a.bit
            if a.bit is not None and b.bit is not None:
                bit = c.mux(condition,a.bit,b.bit)
            provenance = PointerByte(self.mux(condition,a.pointer,b.pointer),
                                     c.mux(condition,a.lane,b.lane),c.MUX(condition,a.valid,b.valid),bit)
        origins = (self.merge_origins(self.guard_origins(yes.origins,condition),
                                      self.guard_origins(no.origins,c.NOT(condition))) if self.virtual_pointers else ())
        parts = ()
        if yes.byte_parts or no.byte_parts:
            parts = tuple(self.mux(condition,a,b) for a,b in zip(self.byte_parts(yes),self.byte_parts(no)))
        return Scalar(c.mux(condition, yes.value, no.value),poison,provenance,origins,parts)

    def merge_origins(self, *groups):
        merged = {}
        for origins in groups:
            for origin in origins:
                if origin.valid==0 or self.c.known(origin.object)==0: continue
                key = origin.object.bits
                merged[key] = PointerOrigin(origin.object,self.c.OR(merged[key].valid,origin.valid) if key in merged else origin.valid)
                if len(merged)>256: raise ResourceLimit('pointer provenance exceeds 256 origins')
        return tuple(merged.values())

    def guard_origins(self, origins, condition):
        if condition==0: return ()
        if condition==1: return origins
        return tuple(PointerOrigin(o.object,self.c.AND(o.valid,condition)) for o in origins)

    def pointer_origins(self, pointer):
        return pointer.origins or (PointerOrigin(pointer.object,self.c.nonzero(pointer.object)),)

    def value_origins(self, data):
        if not self.virtual_pointers: return ()
        if isinstance(data,tuple): return self.merge_origins(*(self.value_origins(x) for x in data))
        return self.pointer_origins(data) if isinstance(data,Pointer) else data.origins if isinstance(data,Scalar) else ()

    def with_origins(self, data, origins):
        if not origins: return data
        if isinstance(data,tuple): return tuple(self.with_origins(x,origins) for x in data)
        if isinstance(data,Pointer): return data
        return Scalar(data.value,data.poison,data.provenance,self.merge_origins(data.origins,origins))

    def address_bank(self, identity):
        if not self.compact_addresses: return identity
        bits = identity.bits[:self.address_identity_bits]+identity.bits[28:]
        return Value(bits+(0,)*(64-self.address_shift-len(bits)))

    def pointer_base(self, identity):
        base = Value((0,)*self.address_shift+self.address_bank(identity).bits)
        if self.null_pointer_bits:
            return self.c.mux(self.c.eq(identity,self.c.const(0,32)),self.c.const(self.null_pointer_bits,64),base)
        return base

    def pointer_address(self, pointer):
        address = self.c.add(self.pointer_base(pointer.object),pointer.offset)
        return self.resize(self.resize(address,self.pointer_width),64)

    def indexed_offset(self, pointer, displacement):
        """Apply a GEP byte displacement and retain the original object."""
        c = self.c
        width = self.pointer_index_width
        step = self.resize(displacement,width,True)
        if width==64: return c.add(pointer.offset,step)
        base = self.pointer_address(pointer)
        low = c.add(self.resize(base,width),step)
        return c.add(Value(low.bits+base.bits[width:]),self.pointer_base(pointer.object),True)

    def check_compact_address_space(self):
        # Each counter represents indices in a distinct logical identity bank.
        if self.compact_addresses and max(
                self.next_object-1,len(self.function_ids),len(self.block_ids),len(self.exception_types),
                len(self.stack_saves)-1,self.next_invariant_token-0x60000000-1)>=1<<self.address_identity_bits:
            raise ResourceLimit('compact address space exceeds its per-bank identity limit')

    def pointer_equal(self, a, b):
        if self.virtual_pointers: return self.c.eq(self.pointer_address(a),self.pointer_address(b))
        return self.c.AND(self.c.eq(a.object,b.object),self.c.eq(a.offset,b.offset))

    def pointer_is_null(self, pointer):
        if self.virtual_pointers:
            return self.c.eq(self.pointer_address(pointer),self.c.const(self.null_pointer_bits,64))
        return self.c.AND(self.c.eq(pointer.object,self.c.const(0,32)),self.c.eq(pointer.offset,self.c.const(0,64)))

    def pointer_cast(self, data, typ, *, capture_provenance=True):
        if not self.virtual_pointers: raise LLVMError("pointer casts require pointer_model='virtual'")
        if isinstance(data,tuple):
            return tuple(self.pointer_cast(lane,t,capture_provenance=capture_provenance)
                         for lane,t in zip(data,self.vector_elements(typ)))
        if isinstance(data,Pointer):
            address = self.pointer_address(data)
            if not capture_provenance: address = self.resize(address,self.pointer_index_width)
            return Scalar(self.resize(address,integer_width(typ)),data.poison,
                          origins=self.value_origins(data) if capture_provenance else ())
        if str(typ)!='ptr': raise LLVMError('only default-space pointer casts are supported')
        c = self.c
        address = self.resize(self.resize(data.value,self.pointer_width),64)
        origins = self.merge_origins(data.origins)
        self.lowered += len(origins)
        if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
        identity = c.const(0,32)
        seen = 0
        # Keep an originating object even for out-of-object arithmetic, so an
        # oversized offset cannot silently turn into authority for another bank.
        for origin in origins:
            take = c.AND(origin.valid,c.NOT(seen))
            identity = c.mux(take,origin.object,identity)
            seen = c.OR(seen,origin.valid)
        bank = Value(address.bits[self.address_shift:])
        for origin in origins:
            take = c.AND(origin.valid,c.eq(bank,self.address_bank(origin.object)))
            identity = c.mux(take,origin.object,identity)
        nonnull = c.nonzero(c.bitwise('xor',address,c.const(self.null_pointer_bits,64))
                            if self.null_pointer_bits else address)
        identity = c.mux(nonnull,identity,c.const(0,32))
        offset = c.add(address,self.pointer_base(identity),True)
        return Pointer(identity,offset,data.poison,self.guard_origins(origins,nonnull))

    def pointer_facts(self, pointer):
        if pointer.poison==1: return frozenset()
        identity,offset = self.c.known(pointer.object),self.c.known(pointer.offset)
        if identity is not None and offset is not None: return frozenset(((identity,offset),))
        return self.pointer_cases.get((pointer.object.bits,pointer.offset.bits,pointer.poison))

    def record_pointer_facts(self, pointer, cases):
        # Losing precision is legal for a static objectsize query: use its
        # specified unknown-size sentinel instead of expanding arbitrary sets.
        if len(cases)<=256:
            self.pointer_cases[(pointer.object.bits,pointer.offset.bits,pointer.poison)] = frozenset(cases)

    def vector_scale(self):
        minimum,maximum = self.entry_vscale_bounds
        if minimum!=maximum:
            raise LLVMError('scalable vector types are unsupported without an exact entry vscale_range')
        self.scalable_vectors_used = True
        return minimum

    def vector_elements(self, typ):
        kind = typ.type_kind.name
        if kind not in ('vector','scalable_vector'):
            raise LLVMError('expected an integer, pointer or floating bit vector')
        count = typ.element_count
        if kind=='scalable_vector': count *= self.vector_scale()
        if count>16: raise ResourceLimit('vector exceeds 16 lanes')
        element = next(iter(typ.elements))
        if element.is_pointer:
            if str(element)!='ptr': raise LLVMError('non-default pointer vector address space is unsupported')
        else: bit_width(element)
        return [element]*count

    def possible_vector_indices(self, vector, index):
        count = len(self.vector_elements(vector.type))
        if index.value_kind.name=='poison_value': return ()
        if index.value_kind.name=='constant_int':
            at = index.get_constant_value()
            return (at,) if at<count else ()
        # Out-of-bounds choices produce poison and have no defined lane.
        return range(min(count,1<<integer_width(index.type)))

    def aggregate_elements(self, typ):
        if typ.is_vector: return self.vector_elements(typ)
        if typ.is_array:
            count = array_length(typ)
            if count>256: raise ResourceLimit('aggregate exceeds 256 elements')
            return list(typ.elements)*count
        elements = list(typ.elements)
        if len(elements)>256: raise ResourceLimit('aggregate exceeds 256 elements')
        return elements

    def zero(self, typ, poison=0, _budget=None, _depth=0):
        if _budget is None: _budget = [0]
        _budget[0] += 1
        if _budget[0] > 4096 or _depth > 32: raise ResourceLimit('aggregate type exceeds size/depth budget')
        if str(typ) == 'void': return ()
        if typ.is_pointer:
            if str(typ) != 'ptr': raise LLVMError('non-default pointer address space')
            return Pointer(self.c.const(0,32), self.c.const(0,64), poison)
        if typ.is_struct or typ.is_array or typ.is_vector:
            if typ.is_struct and typ.is_opaque_struct: raise LLVMError('opaque structure')
            elements = self.aggregate_elements(typ)
            return tuple(self.zero(t, poison, _budget, _depth+1) for t in elements)
        if str(typ) in FLOAT_STORAGE_WIDTHS: self.floating_bits_used = True
        return Scalar(self.c.const(0,bit_width(typ)), poison)

    def operand(self, operand, env):
        if operand in env: return env[operand]
        kind = operand.value_kind.name
        if kind=='function': return self.function_pointer(self.symbol_key(operand))
        if kind == 'constant_int': return Scalar(self.c.const(operand.get_constant_value(),bit_width(operand.type)))
        if kind in ('poison_value', 'undef_value', 'constant_aggregate_zero', 'constant_pointer_null'):
            # A fixed zero is a valid refinement of undef; poison stays distinct.
            return self.zero(operand.type, int(kind == 'poison_value'))
        if kind == 'constant_fp': return self.constant(operand.type,self.untyped(operand.type,str(operand)))
        if kind == 'global_variable': return self.global_pointer(self.symbol_key(operand))
        if kind in ('global_alias','global_ifunc'): return self.symbol_pointer(self.symbol_key(operand))
        if (kind in ('block_address','constant_expr','constant_array','constant_data_array','constant_struct',
                     'constant_vector','constant_data_vector') or kind=='instruction' and operand.is_constant):
            # LLVM's C API reports dso_local_equivalent as an instruction.
            return self.constant(operand.type,self.untyped(operand.type,str(operand)))
        raise LLVMError(f'unsupported operand: {str(operand).strip()} ({kind})')

    @staticmethod
    def untyped(typ, text):
        spelling = str(typ).split(' = type ',1)[0]
        if not text.startswith(spelling+' '): raise LLVMError(f'unsupported constant spelling: {text}')
        return text[len(spelling)+1:].strip()

    def typed_constant(self, text, alias_path):
        match = re.match(rf'({CONSTANT_VALUE_TYPE})\s+',text)
        if not match: raise LLVMError(f'unsupported constant operand: {text}')
        return self.constant(self.typed_source(match[1]),text[match.end():],alias_path)

    def constant(self, typ, text, alias_path=()):
        """Decode LLVM-verified constants; never evaluate program input values."""
        zero = self.zero(typ)
        if text in ('zeroinitializer','undef','null'): return zero
        if text == 'poison': return self.zero(typ,1)
        scalar_bits = CONSTANT_SCALAR_BITS
        bitcast = re.fullmatch(rf'bitcast\s*\((<(?:vscale x )?\d+ x {scalar_bits}>|{scalar_bits}) (.*) to [^()]+\)',text,re.S)
        if bitcast:
            source = self.typed_source(bitcast[1])
            return self.bitcast(self.constant(source,bitcast[2],alias_path),typ)
        cast = re.fullmatch(r'(ptrtoint|ptrtoaddr|inttoptr|trunc)\s*\((.*) to ([^()]*)\)',text,re.S)
        if cast:
            if self.byte_types and cast[1]=='ptrtoint' and byte_width(typ):
                if byte_width(typ)!=self.pointer_width or not cast[2].startswith('ptr @'):
                    raise LLVMError('constant byte casts require a symbolic default-space pointer of matching width')
                value = self.typed_constant(cast[2],alias_path)
                return self.byte_cast(value,self.typed_source('ptr'),typ,1)
            if cast[1]!='trunc' and not self.virtual_pointers:
                if self.c_fenv_abi and cast[1]=='inttoptr' and str(typ)=='ptr':
                    literal = re.fullmatch(r'i([1-9][0-9]*) (-?\d+)',cast[2].strip())
                    if literal and self.pointer_width<=int(literal[1])<=128:
                        mask = (1<<self.pointer_width)-1
                        value = int(literal[2]) & mask
                        if value==mask or self.c_fenv_abi in ('aarch64','arm','i386','x86_64') and value==mask-1:
                            return self.fenv_sentinel_pointer(value)
                        if self.c_fenv_abi=='loongarch64' and value==mask+1+LOONGARCH_FE_NOMASK_ENV:
                            return self.fenv_sentinel_pointer(value)
                raise LLVMError("constant pointer casts require pointer_model='virtual'")
            value = self.typed_constant(cast[2],alias_path)
            if cast[1]=='trunc':
                target = self.vector_elements(typ)[0] if typ.is_vector else typ
                width = integer_width(target)
                def truncate(lane):
                    return Scalar(self.resize(lane.value,width),lane.poison,origins=lane.origins)
                return tuple(map(truncate,value)) if typ.is_vector else truncate(value)
            return self.pointer_cast(value,typ,capture_provenance=cast[1]!='ptrtoaddr')
        operation = re.fullmatch(r'(add|sub|mul|and|or|xor)((?:\s+(?:nsw|nuw|disjoint))*)\s*\((.*)\)',text,re.S)
        if operation:
            fields = split_top(operation[3])
            if len(fields)!=2: raise LLVMError('unsupported integer constant expression')
            args = [self.constant(typ,self.untyped(typ,field),alias_path) for field in fields]
            flags = frozenset(operation[2].split())
            if typ.is_vector:
                return tuple(self.binary(None,a,b,0,opcode=operation[1],flags=flags) for a,b in zip(*args))
            return self.binary(None,*args,0,opcode=operation[1],flags=flags)
        structure = re.fullmatch(r'(extractelement|insertelement)\s*\((.*)\)',text,re.S)
        if structure:
            args = [self.typed_constant(field,alias_path) for field in split_top(structure[2])]
            return self.vector_element(structure[1],typ,args)
        if typ.is_pointer or (typ.is_vector and self.vector_elements(typ)[0].is_pointer):
            if typ.is_pointer and text.startswith('@'):
                return self.symbol_pointer(self.global_name(text),alias_path)
            if typ.is_pointer and text.startswith('dso_local_equivalent '):
                return self.symbol_pointer(self.global_name(text.removeprefix('dso_local_equivalent ')),alias_path)
            address = re.fullmatch(r'blockaddress\((.*)\)',text,re.S)
            if typ.is_pointer and address:
                fields = split_top(address[1])
                if len(fields)!=2 or not fields[1].startswith('%'): raise LLVMError('unsupported blockaddress spelling')
                label = '%'+symbol_spelling(self.global_name('@'+fields[1][1:]))[1:]
                return self.block_pointer(self.global_name(fields[0]),label)
            match = re.fullmatch(GEP_PREFIX.pattern+r'(inrange\(-?\d+, -?\d+\)\s+)?\((.*)\)',text,re.S)
            if match:
                # inrange constrains defined pointer uses; it does not change
                # the address or produce poison. Do not exploit that promise.
                if match[2]: self.inrange_gep_used = True
                parts = split_top(match[3])
                args = [self.typed_constant(part,alias_path) for part in parts[1:]]
                return self.gep_values('getelementptr '+match[1]+', '.join(parts),args,typ)
            if typ.is_pointer: raise LLVMError(f'unsupported pointer constant: {text}')
        if typ.is_array or typ.is_struct or typ.is_vector:
            elements = self.aggregate_elements(typ)
            splat = re.fullmatch(r'splat \((.*)\)',text,re.S) if typ.is_vector else None
            if splat:
                lane = self.constant(elements[0],self.untyped(elements[0],splat[1]),alias_path)
                return (lane,)*len(elements)
            if typ.is_array and text.startswith('c"') and text.endswith('"'):
                if str(next(iter(typ.elements)))!='i8': raise LLVMError('byte-string initializer requires i8 elements')
                data = self.llvm_bytes(text[2:-1])
                if len(data)!=len(elements): raise LLVMError('byte-string initializer has wrong length')
                return tuple(Scalar(self.c.const(x,8)) for x in data)
            opening,closing = ('<','>') if typ.is_vector else ('[',']') if typ.is_array else ('<{','}>') if typ.is_packed_struct else ('{','}')
            if not text.startswith(opening) or not text.endswith(closing):
                raise LLVMError(f'unsupported aggregate constant: {text}')
            body = text[len(opening):-len(closing)].strip()
            fields = split_top(body) if body else []
            if len(fields)!=len(elements): raise LLVMError('aggregate initializer has wrong element count')
            return tuple(self.constant(t,self.untyped(t,part),alias_path) for t,part in zip(elements,fields))
        if str(typ) in FLOAT_STORAGE_WIDTHS:
            key = str(typ),text
            if key not in self.floating_constants:
                self.floating_constants[key] = self.floating_constant_bits(typ,text)
            return Scalar(self.c.const(self.floating_constants[key],bit_width(typ)))
        try: number = {'true':1,'false':0}[text] if text in ('true','false') else int(text)
        except ValueError: raise LLVMError(f'unsupported integer constant: {text}') from None
        return Scalar(self.c.const(number,bit_width(typ)))

    def floating_constant_bits(self, typ, text):
        try:
            if str(typ)=='ppc_fp128':
                # The leading double occupies the first eight bytes on both layouts.
                # LLVM leaves this constant bitcast unevaluated until code generation.
                spelling = normalize_floating_literals(f'{typ} {text}').partition(' ')[2]
                words = re.fullmatch(r'0xM([0-9a-fA-F]{16})([0-9a-fA-F]{16})',spelling)
                if words is not None:
                    lead,tail = (int(word,16) for word in words.groups())
                    return (lead<<64)|tail if self.big_endian else (tail<<64)|lead
            else:
                # Keep signaling NaNs and payloads by folding in LLVM.
                width = bit_width(typ)
                with llvm.create_context() as context, llvm.parse_assembly(
                        f'@bits = constant i{width} bitcast ({typ} {text} to i{width})',context=context) as module:
                    module.verify()
                    literal = str(module.get_global_variable('bits')).split(f'constant i{width} ',1)[1]
                    return int(literal)
        except (RuntimeError,ValueError):
            pass
        raise LLVMError(f'unsupported floating bit constant: {text}')

    @staticmethod
    def llvm_bytes(text):
        result = bytearray()
        i = 0
        while i<len(text):
            if text[i]=='\\':
                if text[i:i+2]=='\\\\':
                    result.append(92); i += 2
                    continue
                pair = text[i+1:i+3]
                if not re.fullmatch(r'[0-9A-Fa-f]{2}',pair): raise LLVMError('unsupported LLVM string escape')
                result.append(int(pair,16)); i += 3
            else:
                result.append(ord(text[i])); i += 1
        return bytes(result)

    @classmethod
    def global_name(cls, text):
        if re.fullmatch(r'@\d+',text): return text
        if re.fullmatch(r'@[-a-zA-Z$._0-9]+',text): return named_symbol_key(text[1:])
        if text.startswith('@"') and text.endswith('"'):
            return named_symbol_key(cls.llvm_bytes(text[2:-1]).decode('utf-8'))
        raise LLVMError(f'unsupported global reference: {text}')

    def symbol_key(self, value):
        if value not in self.symbol_keys:
            if value.name: key = named_symbol_key(value.name)
            elif value.value_kind.name=='function':
                header = next(line for line in str(value).splitlines() if line.startswith(('define ','declare ')))
                start,end = callee_span(header)
                key = self.global_name(header[start:end-1].strip())
            else:
                spelling = re.match(r'(@(?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+))\s*=',str(value))
                if not spelling: raise LLVMError('unsupported unnamed global symbol')
                key = self.global_name(spelling[1])
            self.symbol_keys[value] = key
        return self.symbol_keys[value]

    def function_header(self, function):
        key = self.symbol_key(function)
        if key not in self.function_headers:
            self.function_headers[key] = next(line for line in str(function).splitlines() if line.startswith(('define ','declare ')))
        return self.function_headers[key]

    @staticmethod
    def block_key(block):
        if block.name: return '%'+symbol_spelling(named_symbol_key(block.name))[1:]
        label = re.match(r'\s*([0-9]+):',str(block))
        if not label: raise LLVMError('blockaddress requires an identifiable non-entry block')
        return '%'+label[1]

    def block_pointer(self, function, label):
        if function not in self.block_lookups:
            definition = self.functions.get(function)
            if definition is None or definition.is_declaration or str(definition.type)!='ptr':
                raise LLVMError('blockaddress requires a defined default-space function')
            self.check_definition(definition)
            blocks = list(definition.blocks)
            if len(blocks)>256: raise ResourceLimit('function exceeds 256 basic blocks')
            self.block_lookups[function] = {self.block_key(b):b for b in blocks[1:]}
        if label not in self.block_lookups[function]: raise LLVMError('blockaddress requires a non-entry block in its function')
        key = function,label
        if key not in self.block_ids:
            self.lowered += 1
            if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
            # Code labels occupy a separate identity bank and outlive frames.
            self.block_ids[key] = 0x10000000+len(self.block_ids)+1
        return Pointer(self.c.const(self.block_ids[key],32),self.c.const(0,64))

    def signature_argument_attribute(self, parameter):
        attribute = abi_attribute(parameter)
        if attribute is None and self.va_list_abi in ('lanai','sparcv9') and re.search(r'\binreg\b',syntax_text(parameter)):
            return ABIAttribute('inreg')
        return attribute

    def function_signature(self, function):
        key = self.symbol_key(function)
        if key not in self.function_signatures:
            typ = function.global_value_type
            self.function_signatures[key] = (typ.get_function_return(),tuple(typ.get_function_parameters()),
                calling_convention(self.function_header(function)),bool(typ.is_function_vararg),
                tuple(self.signature_argument_attribute(' '.join(x.decode() for x in p.attributes))
                      for p in function.arguments))
        return self.function_signatures[key]

    def call_signature(self, inst, parts=None):
        operands = call_operands(inst)
        prefix,parameters,_ = call_parts(inst) if parts is None else parts
        variadic = re.search(r'\(([^()]*)\.\.\.\)\s*$',mask_strings(prefix))
        count = len(parameters)
        if variadic:
            fixed_types = prefix[variadic.start(1):variadic.end(1)].strip().removesuffix(',').strip()
            count = len(split_top(fixed_types)) if fixed_types else 0
        return (inst.type,tuple(x.type for x in operands[:count]),calling_convention(prefix),
                bool(variadic),tuple(map(self.signature_argument_attribute,parameters[:count])))

    def va_list_abi_for_cc(self, convention):
        if convention in ARM32_AAPCS_CONVENTIONS:
            return 'aapcs32' if self.va_list_abi=='aapcs32' else None
        if convention not in X86_64_VARIADIC_CONVENTIONS: return self.va_list_abi
        if self.va_list_abi in ('sysv','win64','portable'):
            return X86_64_VARIADIC_CONVENTIONS[convention]

    def check_variadic_convention(self, convention, abi):
        if convention!='ccc' and (abi is None or (convention not in X86_64_VARIADIC_CONVENTIONS and
                                                  convention not in ARM32_AAPCS_CONVENTIONS)):
            raise LLVMError(f'unsupported variadic calling convention: {convention}')

    def check_variadic_carrier_types(self, types):
        # The native variadic layouts still classify wide integer carriers
        # using at most two doublewords. An i256 would lose its high fields.
        def check(typ):
            if typ.is_struct or typ.is_array or typ.is_vector:
                for member in typ.elements: check(member)
            elif str(typ)=='i256' or str(typ) in EXTENDED_FLOAT_TYPES:
                raise LLVMError(f'{typ} values are unsupported in variadic ABI carriers')
        for typ in types: check(typ)

    def win32_variadic_inreg_count(self, variadic, parameters):
        if self.va_list_abi!='win32' or not variadic: return 0
        # Clang marks these carriers inreg, while the Win32 variadic backend
        # assigns them to four-byte-aligned stack slots.
        return sum(bool(typ.is_vector and re.search(r'\binreg\b',syntax_text(attrs))) for typ,attrs in parameters)

    def mips_inreg_count(self, parameters):
        # Clang uses inreg for ABI-coerced pieces.
        bits = 32 if self.va_list_abi=='mips_o32' else 64
        return sum(bool(re.search(r'\binreg\b',syntax_text(attrs)) and (
            str(typ) in ('float','double') or
            (re.fullmatch(r'i\d+',str(typ)) and integer_width(typ)<=bits))) for typ,attrs in parameters)

    def ppc64_inreg_count(self, parameters):
        # Clang marks singleton floating-point and vector aggregate carriers inreg.
        return sum(bool(re.search(r'\binreg\b',syntax_text(attrs))) and
                   (str(typ) in ('float','double') or self.ppc64_vector_carrier(typ))
                   for typ,attrs in parameters)

    def sparcv9_inreg_count(self, result, prefix, parameters):
        result_inreg = (str(result) in ('i32','float') or result.is_struct or result.is_array) and bool(
            re.search(r'\binreg\b',syntax_text(prefix)))
        return int(result_inreg)+sum(bool(re.search(r'\binreg\b',syntax_text(attrs))) and
                                     str(typ) in ('i32','float') for typ,attrs in parameters)

    def lanai_inreg_count(self, parameters, variadic):
        # Lanai's C convention ignores inreg on variadic calls. For ordinary
        # calls accept the forms represented in the closed-call signature.
        return sum(bool(re.search(r'\binreg\b',syntax_text(parameter))) and
                   (variadic or (attribute := abi_attribute(parameter)) is None or attribute.sret_inreg)
                   for parameter in parameters)

    def check_wasm_variadic_vector(self, typ, function, abi):
        if typ.is_vector and '+simd128' not in self.target_features(function):
            raise LLVMError(f'{abi} variadic vector carriers require +simd128')

    def check_va_list(self, pointer, abi):
        if str(pointer.type)!='ptr':
            raise LLVMError('va_list storage requires a default-space pointer')
        if abi is None or (self.big_endian and abi not in SPARC_VA_LIST_ABIS
                           and abi not in ('portable','aapcs32','aapcs64','lanai','m68k','ppc32','ppc64','systemz')
                           and abi not in MIPS_VA_LIST_ABIS):
            raise LLVMError('target-specific va_list layouts are unsupported')
        if (abi in REGISTER_SAVE_VA_LIST_ABIS and self.target_abi is not None and
                self.target_abi not in REGISTER_SAVE_ABI_NAMES[abi]):
            raise LLVMError(f'unsupported {self.register_save_platform()} variadic ABI: {self.target_abi}')
        self.variadic_ir_used = True

    def abi_type(self, attribute):
        kind,pointee = attribute.kind,attribute.pointee
        key = kind,pointee
        if key not in self.abi_types:
            typ = self.typed_source(pointee)
            self.zero(typ)
            size = self.store_size(typ) if kind=='byref' else self.abi_size(typ)
            if size>self.limits.max_memory_bytes: raise ResourceLimit('ABI storage type exceeds byte budget')
            self.abi_types[key] = typ
        return self.abi_types[key]

    def function_pointer(self, name):
        function = self.functions[name]
        if str(function.type)!='ptr': raise LLVMError('only default-space function addresses are supported')
        if function.name.startswith('llvm.'):
            raise LLVMError(f'external/intrinsic function addresses are unsupported: {symbol_spelling(name)}')
        if function.is_declaration:
            if function.linkage.name=='external_weak':
                self.unresolved_weak_used = True
                return self.zero(function.type)
            if name not in LIBRARY_SIGNATURES:
                raise LLVMError(f'external/intrinsic function addresses are unsupported: {symbol_spelling(name)}')
            self.check_library_signature(function)
        else: self.check_definition(function)
        self.address_taken.add(name)
        return Pointer(self.c.const(self.function_ids[name],32),self.c.const(0,64))

    def direct_call_name(self, callee):
        if callee.value_kind.name!='function': return ''
        name = self.symbol_key(callee)
        # LLVM linking has already replaced any resolved declaration with its
        # definition. Calls to a remaining weak declaration use the null target.
        return '' if self.functions[name].linkage.name=='external_weak' else name

    def symbol_pointer(self, name, path=()):
        if name in self.ifuncs:
            if name not in self.resolved_ifuncs: self.resolve_ifunc(name)
            target = self.resolved_ifuncs[name]
            return self.function_pointer(target) if target is not None else self.zero(self.typed_source('ptr'))
        if name in self.aliases:
            if name in path: raise LLVMError('cyclic global aliases are unsupported')
            if len(path)>=64: raise ResourceLimit('global alias graph exceeds depth 64')
            qualifiers,parts = self.aliases[name]
            if re.search(r'\b(?:available_externally|thread_local)\b',qualifiers):
                raise LLVMError(f'unsupported alias linkage/storage: {symbol_spelling(name)}')
            if len(parts)!=2 or not parts[1].startswith(('ptr ','getelementptr ')):
                raise LLVMError(f'only default-space aliases without partitions are supported: {symbol_spelling(name)}')
            self.used_aliases.add(name)
            odr = re.search(r'\b(linkonce_odr|weak_odr)\b',qualifiers)
            if odr: self.odr_definitions[name] = odr[1]
            target = parts[1][4:] if parts[1].startswith('ptr ') else parts[1]
            pointer = self.constant(self.typed_source('ptr'),target,path+(name,))
            if any(self.c.known(pointer.object)==self.c.known(self.global_pointers[n].object)
                   for n in self.thread_local_globals):
                raise LLVMError('aliases of thread-local storage are unsupported')
            return pointer
        return self.function_pointer(name) if name in self.functions else self.global_pointer(name)

    def resolve_ifunc(self, name):
        """Resolve an ELF symbol in the module's startup state."""
        if name in self.resolving_ifuncs:
            raise LLVMError(f'cyclic ifunc resolver dependency: {symbol_spelling(name)}')
        if len(self.resolving_ifuncs)>=self.limits.max_call_depth:
            raise ResourceLimit('ifunc resolver dependency exceeds max_call_depth')
        triple = self.module.triple
        if triple in ('','unknown-unknown-unknown'): triple = llvm.get_default_triple()
        if llvm.get_triple_parts(triple).ObjectFormat!='ELF':
            raise LLVMError('ifunc resolution requires an ELF target')
        qualifiers,parts = self.ifuncs[name]
        if set(qualifiers.split())-SYMBOL_LINKAGES-{'dso_local','dso_preemptable','hidden','protected'}:
            raise LLVMError(f'unsupported ifunc linkage: {symbol_spelling(name)}')
        if (len(parts)<2 or not parts[1].startswith('ptr @') or
                any(not re.fullmatch(r'!type !\d+',part) for part in parts[2:])):
            raise LLVMError(f'ifunc requires a default-space resolver and supported metadata: {symbol_spelling(name)}')
        self.resolving_ifuncs.add(name)
        resolver = self.function_symbol(self.global_name(parts[1][4:]))
        result,args,convention,varargs,_ = self.function_signature(resolver)
        if (resolver.is_declaration or str(resolver.type)!='ptr' or str(result)!='ptr' or
                args or convention!='ccc' or varargs):
            raise LLVMError('ifunc requires a defined default-space ptr () resolver using ccc')
        self.prepare(resolver,include_initializers=False)
        pointer = self.invoke(resolver,[])
        diagnostic = next((key for key,condition in self.flags.items() if condition!=0),None)
        if diagnostic or self.halted!=0 or self.unwinding!=0:
            raise LLVMError(f'ifunc resolver failed at startup: {symbol_spelling(name)} ({diagnostic or "abnormal return"})')
        identity = self.c.known(pointer.object)
        if pointer.poison!=0 or identity is None or self.c.known(pointer.offset)!=0:
            raise LLVMError(f'ifunc resolver must return a defined function base or null: {symbol_spelling(name)}')
        target = next((key for key,code in self.function_ids.items() if code==identity),None)
        if identity!=0 and (target is None or self.functions[target].is_declaration or
                            str(self.functions[target].global_value_type)!=parts[0]):
            raise LLVMError(f'ifunc resolver returned an incompatible function: {symbol_spelling(name)}')
        self.resolved_ifuncs[name] = target
        self.resolving_ifuncs.remove(name)

    def function_symbol(self, name):
        """Resolve a named callback or entry to code."""
        if name in self.functions: return self.functions[name]
        pointer = self.symbol_pointer(name)
        identity = self.c.known(pointer.object)
        if pointer.poison==0 and self.c.known(pointer.offset)==0:
            for target,code in self.function_ids.items():
                if code==identity: return self.functions[target]
        raise LLVMError(f'symbol is not a defined function base: {symbol_spelling(name)}')

    def callee_constraint(self, inst):
        attachment = next(part for part in split_top(self.metadata_texts[inst]) if part.startswith('!callees '))
        match = re.fullmatch(r'!callees !(\d+)',attachment)
        if not match or match[1] not in self.metadata_nodes: raise LLVMError('unsupported !callees metadata node')
        names = set()
        for item in self.metadata_nodes[match[1]]:
            if not item.startswith('ptr @'): raise LLVMError('!callees requires supported function references')
            function = self.function_symbol(self.global_name(item[4:]))
            name = self.symbol_key(function)
            self.function_pointer(name)
            names.add(name)
        return names

    def metadata_values(self, inst, tag):
        attachment = next(part for part in split_top(self.metadata_texts[inst]) if part.startswith(tag+' '))
        match = re.fullmatch(re.escape(tag)+r' !(\d+)',attachment)
        if not match or match[1] not in self.metadata_nodes:
            raise LLVMError(f'unsupported {tag} metadata node')
        return self.metadata_nodes[match[1]]

    def collect_type_members(self):
        used = set(self.type_checks.values())
        if not used: return
        for name,attachments in self.symbol_type_metadata.items():
            # A pointer to a symbol can only appear after its address was
            # resolved during closed-module validation.
            if name in self.global_pointers:
                identity = self.c.known(self.global_pointers[name].object)
            elif name in self.address_taken:
                identity = self.function_ids[name]
            elif self.resolved_ifuncs.get(name) is not None:
                identity = self.function_ids[self.resolved_ifuncs[name]]
            else:
                continue
            for attachment in attachments:
                fields = self.metadata_nodes.get(attachment,())
                if len(fields)<2: raise LLVMError('!type requires a byte offset and a type identifier')
                if fields[1] not in used: continue
                offset = re.fullmatch(r'i([1-9][0-9]*) (-?\d+|true|false)',fields[0])
                if not offset: raise LLVMError('!type requires a constant integer byte offset')
                value = int({'true':'1','false':'0'}.get(offset[2],offset[2]))
                value %= 1<<min(int(offset[1]),64)
                self.type_members.setdefault(fields[1],{})[identity,value] = None

    def noalias_scope(self, inst):
        # LLVM verifies the scope/domain graph. Resolve operands from the
        # module spelling, since instruction-local metadata slots can differ.
        text = self.metadata_texts[inst]
        start = callee_span(text)[1]
        match = re.match(r'\s*metadata !(\d+)\s*\)',text[start:])
        if not match: raise LLVMError('noalias.scope.decl requires a single scope-list metadata node')
        scopes = self.metadata_nodes.get(match[1],[])
        if len(scopes)!=1 or not re.fullmatch(r'!\d+',scopes[0]):
            raise LLVMError('noalias.scope.decl requires exactly one scope')
        identity = scopes[0][1:]
        scope = self.metadata_nodes.get(identity,[])
        if len(scope) not in (2,3) or not re.fullmatch(r'!\d+',scope[1]):
            raise LLVMError('unsupported noalias scope/domain metadata')
        domain = scope[1][1:]
        if len(self.metadata_nodes.get(domain,[])) not in (1,2):
            raise LLVMError('unsupported noalias domain metadata')
        self.noalias_scope_declarations[inst] = identity
        self.noalias_scopes.add(identity)
        self.noalias_domains.add(domain)

    def check_scope_dominance(self, blocks):
        # LLVM 20's domination check is optional. Enforce it for the supported
        # graph before normalization, including distinct lists of one scope.
        groups = {}
        for block in blocks:
            for inst in block.instructions:
                scope = self.noalias_scope_declarations.get(inst)
                if scope is None: continue
                sites = groups.setdefault(scope,set())
                if block in sites: raise LLVMError('noalias scope declaration dominates another declaration of the same scope')
                sites.add(block)
        repeated = [sites for sites in groups.values() if len(sites)>1]
        if not repeated: return
        successors = {block:{x for x in list(block.instructions)[-1].operands if x.value_kind.name=='basic_block'}
                      for block in blocks}
        reachable,pending = set(),[blocks[0]]
        while pending:
            block = pending.pop()
            if block in reachable: continue
            reachable.add(block)
            pending.extend(successors[block]-reachable)
        predecessors = {block:set() for block in reachable}
        for block in reachable:
            for target in successors[block]: predecessors[target].add(block)
        dominators = {block:({block} if block==blocks[0] else set(reachable)) for block in reachable}
        changed = True
        while changed:
            changed = False
            for block in blocks[1:]:
                if block not in reachable: continue
                common = set.intersection(*(dominators[p] for p in predecessors[block]))
                result = {block}|common
                if result!=dominators[block]: dominators[block]=result;changed=True
        for sites in repeated:
            for block in sites & reachable:
                if (sites-{block}) & dominators[block]:
                    raise LLVMError('noalias scope declaration dominates another declaration of the same scope')

    def metadata_contracts(self, inst):
        if inst in self.result_contracts: return self.result_contracts[inst]
        tags = metadata_tags(inst)
        intervals,attributes = [],[]
        if '!range' in tags:
            typ = self.vector_elements(inst.type)[0] if inst.type.is_vector else inst.type
            integer_width(typ)
            bounds = [self.constant(typ,self.untyped(typ,x)).value for x in self.metadata_values(inst,'!range')]
            intervals = list(zip(bounds[::2],bounds[1::2]))
        for tag in ('!nonnull','!align','!dereferenceable','!dereferenceable_or_null'):
            if tag not in tags: continue
            attribute = tag[1:]
            if tag!='!nonnull':
                item = self.metadata_values(inst,tag)[0]
                number = self.c.known(self.constant(self.typed_source('i64'),self.untyped(self.typed_source('i64'),item)).value)
                if tag!='!align' and not number: raise LLVMError('dereferenceability metadata requires a positive byte count')
                attribute += (' '+str(number)) if tag=='!align' else f'({number})'
            attributes.append(attribute)
        contracts = intervals,attributes,'!noundef' in tags
        self.result_contracts[inst] = contracts
        return contracts

    def result_metadata(self, inst, data, active):
        """Apply promises to the loaded/called result, before any noundef check."""
        intervals,attributes,noundef = self.metadata_contracts(inst)
        if intervals and isinstance(data,tuple):
            return tuple(self.result_metadata(inst,lane,active) for lane in data)
        if intervals:
            valid = 0
            for lo,hi in intervals:
                ge = self.c.NOT(self.c.lt(data.value,lo))
                lt = self.c.lt(data.value,hi)
                interval = (self.c.AND(ge,lt) if self.c.known(lo)<self.c.known(hi) else self.c.OR(ge,lt))
                valid = self.c.OR(valid,interval)
            data = self.add_poison(data,self.c.NOT(valid))
        for attribute in attributes:
            data = self.call_argument(data,attribute,active)
        if noundef: self.flag('trap.undefined_behavior',self.any_poison(data),active)
        return data

    def assumption_bundles(self, inst):
        """Validate the assume contracts whose operands are needed at runtime."""
        if inst in self.assumptions: return self.assumptions[inst]
        _,parameters,bundles = call_parts(inst)
        operands = call_operands(inst)[len(parameters):-1]
        contracts,position = [],0
        for spelling,arguments in bundles:
            try: tag = self.llvm_bytes(spelling).decode('ascii')
            except UnicodeError: raise LLVMError('unsupported llvm.assume operand bundle encoding') from None
            values = operands[position:position+len(arguments)]
            position += len(arguments)
            if tag=='ignore' or tag=='cold' and not values: continue
            if tag=='noundef' and len(values)==1:
                contracts.append((tag,values))
                continue
            count = {'nonnull':(1,), 'align':(2,3), 'dereferenceable':(2,), 'dereferenceable_or_null':(2,),
                     'separate_storage':(2,)}
            if tag not in count or len(values) not in count[tag] or str(values[0].type)!='ptr':
                raise LLVMError(f'unsupported llvm.assume operand bundle: {spelling}')
            if tag=='separate_storage':
                if str(values[1].type)!='ptr': raise LLVMError('separate_storage requires default-space pointers')
            else:
                for value in values[1:]: integer_width(value.type)
                if (tag.startswith('dereferenceable') and values[1].value_kind.name=='constant_int' and
                        values[1].get_constant_value()>=1<<64):
                    raise LLVMError('llvm.assume dereferenceability byte count must fit in 64 bits')
            contracts.append((tag,values))
        self.assumptions[inst] = contracts
        return contracts

    def register_preallocated_slot(self, setup, index, attribute):
        slots = self.preallocated_setups[setup]
        typ = self.abi_type(attribute)
        if slots.setdefault(index,typ)!=typ:
            raise LLVMError('preallocated slot type must agree between its argument intrinsic and call')

    def check_preallocated_bundle(self, inst, signature):
        position = -4 if inst.opcode=='invoke' else -2
        setup = list(inst.operands)[position]
        if setup not in self.preallocated_setups:
            raise LLVMError('preallocated bundle requires a setup token')
        arguments = []
        for i,attribute in enumerate(signature[4]):
            if attribute and attribute[0]=='preallocated':
                self.register_preallocated_slot(setup,len(arguments),attribute)
                arguments.append(i)
        if not arguments: raise LLVMError('preallocated bundle requires preallocated parameters')
        self.preallocated_calls[inst] = setup,arguments

    def check_preallocated_intrinsic(self, inst, definition, operands, signature):
        expected = PREALLOCATED_INTRINSICS[definition.name]
        result,types,convention,variadic,abi = signature
        if (inst.opcode!='call' or (str(result),tuple(map(str,types)))!=expected or
                convention!='ccc' or variadic or any(abi) or self.function_signature(definition)!=signature):
            raise LLVMError('preallocated intrinsics require their standard ccc call signatures')
        if definition.name=='llvm.call.preallocated.arg':
            attribute = abi_attribute(' '.join(a.decode() for a in inst.attributes))
            if not attribute or attribute[0]!='preallocated':
                raise LLVMError('preallocated.arg requires a preallocated call-site type')
            index = operands[1].get_constant_value()
            self.register_preallocated_slot(operands[0],index,attribute)
            self.preallocated_arguments[inst] = index

    def assume_alignment(self, pointer, align, offset=None):
        c = self.c
        alignment = c.known(align.value)
        if alignment==1: return 1
        address = self.resize(self.pointer_address(pointer),self.pointer_width)
        if offset is not None:
            address = c.add(address,self.resize(offset.value,self.pointer_width),True)
        if alignment is not None:
            if alignment and not alignment & (alignment-1):
                address = Value(address.bits[:alignment.bit_length()-1])
            return c.NOT(c.nonzero(address))
        mask = c.add(align.value,c.const(1,align.value.width),True)
        power_of_two = c.AND(c.nonzero(align.value),c.NOT(c.nonzero(c.bitwise('and',align.value,mask))))
        low = c.bitwise('and',address,self.resize(mask,self.pointer_width))
        return c.OR(c.NOT(c.nonzero(address)),c.AND(power_of_two,c.NOT(c.nonzero(low))))

    def assume_disjoint_storage(self, left, right):
        c = self.c
        sources,targets = self.pointer_origins(left),self.pointer_origins(right)
        self.lowered += len(sources)*len(targets)
        if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
        disjoint = 1
        for source in sources:
            for target in targets:
                alias = c.AND(c.AND(source.valid,target.valid),c.eq(source.object,target.object))
                disjoint = c.AND(disjoint,c.NOT(alias))
        return disjoint

    def apply_assumptions(self, inst, env, active):
        c = self.c
        for tag,operands in self.assumption_bundles(inst):
            values = tuple(self.operand(operand,env) for operand in operands)
            pointer = values[0]
            valid = 1
            if tag=='align': valid = self.assume_alignment(*values)
            elif tag=='nonnull': valid = c.NOT(self.pointer_is_null(pointer))
            elif tag=='separate_storage': valid = self.assume_disjoint_storage(*values)
            elif tag.startswith('dereferenceable'):
                size = values[1].value
                nonempty = c.nonzero(size)
                if nonempty!=0:
                    fits = c.NOT(c.nonzero(Value(size.bits[64:])))
                    span = self.valid_span(pointer,self.resize(size,64))
                    valid = c.OR(c.NOT(nonempty),c.AND(fits,span))
                    if tag=='dereferenceable_or_null': valid = c.OR(valid,self.pointer_is_null(pointer))
            self.flag('trap.undefined_behavior',c.OR(self.any_poison(values),c.NOT(valid)),active)

    def global_definition(self, value):
        text = re.sub(r'^@(?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+)\s*=\s*','',str(value))
        match = re.search(r'\b(constant|global)\s+(.*)',text,re.S)
        if value.is_declaration or not match: raise LLVMError(f'only defined globals are supported: {symbol_spelling(self.symbol_key(value))}')
        return text,match,split_top(self.untyped(value.global_value_type,match[2]))[0]

    def check_definition(self, value):
        """Retain a defined body/group in one closed module, without a linker."""
        name = self.symbol_key(value)
        linkage = value.linkage.name
        if value.is_declaration or linkage not in DEFINED_LINKAGES:
            raise LLVMError(f'unsupported definition linkage {linkage}: {symbol_spelling(name)}')
        if linkage.endswith('_odr'): self.odr_definitions[name] = linkage
        text = self.function_header(value) if value.is_function else str(value)
        # Preserve offsets while hiding strings and identifiers: names and byte
        # initializers may themselves contain the word "comdat".
        syntax = re.sub(r'[@%$][-a-zA-Z$._0-9]+',lambda m:' '*len(m[0]),mask_strings(text))
        keyword = re.search(r'\bcomdat\b',syntax)
        if keyword:
            member = re.match(r'comdat(?:\((\$(?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+))\))?',text[keyword.start():])
            group = member[1] or '$'+symbol_spelling(name)[1:]
            # This group is already present in the supplied module. Selection
            # kinds differ only when a linker compares groups across inputs.
            if group not in self.comdats:
                raise LLVMError(f'unknown COMDAT group: {group}')
            self.used_comdats.add(group)

    def add_initializer(self, name, priority, source, *, destructor=False):
        function = self.function_symbol(name)
        result,args,convention,varargs,_ = self.function_signature(function)
        if function.is_declaration or str(function.type)!='ptr' or str(result)!='void' or args or convention!='ccc' or varargs:
            raise LLVMError(('destructors' if destructor else 'constructors')+' must be defined default-space void() functions using ccc')
        collection = self.destructors if destructor else self.initializers
        collection.append({'function':self.symbol_key(function),'priority':priority,'source':source})
        maximum = self.limits.max_destructors if destructor else self.limits.max_initializers
        if len(collection)>maximum:
            raise ResourceLimit(f'{"max_destructors" if destructor else "max_initializers"}={maximum} exceeded')

    def discover_initializers(self):
        for name,value in self.globals.items():
            text = str(value)
            # A section is a top-level attribute, never text inside the quoted
            # global name or initializer. split_top preserves quoted commas.
            section = ''
            for clause in split_top(text)[1:]:
                attribute = re.fullmatch(r'section "((?:[^"\\]|\\.)*)"',clause)
                if attribute:
                    try: section = self.llvm_bytes(attribute[1]).decode('utf-8')
                    except UnicodeError: raise LLVMError('unsupported section-name encoding') from None
            macho = [part.strip() for part in section.split(',')]
            known_macho = len(macho)>=2 and macho[0] in ('__DATA','__DATA_CONST') and macho[1] in ('__mod_init_func','__mod_term_func')
            extra_startup_flags = any(part in ('mod_init_funcs','mod_term_funcs','init_func_offsets') for part in macho[2:])
            if extra_startup_flags or (known_macho and section not in (
                    '__DATA,__mod_init_func','__DATA_CONST,__mod_init_func',
                    '__DATA,__mod_term_func','__DATA_CONST,__mod_term_func')):
                raise LLVMError(f'unsupported module initialization section: {section}')
            if section.startswith(('.ctors','.dtors','.preinit_array','.CRT$X')) or '__init_offsets' in section:
                raise LLVMError(f'unsupported module initialization section: {section}')
            destructor = (name=='llvm.global_dtors' or section in ('__DATA,__mod_term_func','__DATA_CONST,__mod_term_func')
                          or section=='.fini_array' or section.startswith('.fini_array.'))
            kind = 'destructor' if destructor else 'constructor'
            if name in ('llvm.global_ctors','llvm.global_dtors'):
                _,_,initializer = self.global_definition(value)
                typ = value.global_value_type
                if not typ.is_array: raise LLVMError(f'unsupported {kind} array')
                if not array_length(typ): continue
                element = next(iter(typ.elements))
                fields = list(element.elements)
                if len(fields)!=3 or str(fields[0])!='i32' or any(str(t)!='ptr' for t in fields[1:]):
                    raise LLVMError(f'unsupported {kind} entry type')
                if not initializer.startswith('[') or not initializer.endswith(']'): raise LLVMError(f'unsupported {kind} initializer')
                for entry in split_top(initializer[1:-1]):
                    body = self.untyped(element,entry)
                    if not body.startswith('{') or not body.endswith('}'): raise LLVMError(f'unsupported {kind} entry')
                    pieces = split_top(body[1:-1])
                    raw_priority = self.untyped(fields[0],pieces[0])
                    if not re.fullmatch(r'-?\d+',raw_priority): raise LLVMError(f'{kind} priorities must be literal integers')
                    priority = int(raw_priority)&0xffffffff
                    callback = self.untyped(fields[1],pieces[1])
                    associated = self.untyped(fields[2],pieces[2])
                    if associated!='null':
                        symbol = self.global_name(associated)
                        if symbol in self.aliases:
                            pointer = self.symbol_pointer(symbol)
                            identity = self.c.known(pointer.object)
                            symbol = next((n for n,p in self.global_pointers.items() if self.c.known(p.object)==identity),
                                          next((n for n,code in self.function_ids.items() if code==identity),symbol))
                        definition = self.globals.get(symbol) or self.functions.get(symbol)
                        if definition is None or definition.is_declaration or definition.linkage.name not in DEFINED_LINKAGES:
                            raise LLVMError(f'{kind} associated symbols must be defined and retained in this module')
                        self.check_definition(definition)
                    self.add_initializer(self.global_name(callback),priority,name,destructor=destructor)
            elif section in ('__DATA,__mod_init_func','__DATA_CONST,__mod_init_func') or section=='.init_array' or section.startswith('.init_array.') or destructor:
                self.check_definition(value)
                definition,qualifier,initializer = self.global_definition(value)
                if qualifier[1]!='constant' or re.search(r'\b(?:externally_initialized|thread_local|addrspace)\b',definition[:qualifier.start()]):
                    raise LLVMError('initializer sections require immutable, default-space storage')
                typ = value.global_value_type
                priority = 65535
                if section.startswith(('.init_array.','.fini_array.')):
                    suffix = section.rsplit('.',1)[1]
                    if not suffix.isdecimal() or int(suffix)>0xffffffff: raise LLVMError('unsupported initializer section priority')
                    priority = int(suffix)
                if typ.is_pointer: callbacks = [initializer]
                elif typ.is_array and str(next(iter(typ.elements)))=='ptr':
                    if not array_length(typ): continue
                    if not initializer.startswith('['): raise LLVMError('unsupported initializer pointer array')
                    callbacks = [self.untyped(next(iter(typ.elements)),x) for x in split_top(initializer[1:-1])]
                else: raise LLVMError('initializer sections require function-pointer cells or arrays')
                for callback in callbacks: self.add_initializer(self.global_name(callback),priority,section,destructor=destructor)
        self.initializers.sort(key=lambda item:item['priority'])
        # Finalizer arrays run backwards; equal-priority global_dtors order is
        # unspecified by LLVM, so use the same deterministic reverse tie order.
        self.destructors.reverse()
        self.destructors.sort(key=lambda item:item['priority'],reverse=True)

    def prepare(self, entry, *, include_initializers=True):
        if entry.global_value_type.is_function_vararg:
            raise LLVMError('variadic entry functions require an explicit fixed-signature wrapper')
        if include_initializers:
            self.discover_initializers()
            for item in self.initializers+self.destructors: self.check_function(self.functions[item['function']])
        self.check_function(entry)
        # Address-taken functions and indirect call sites can introduce each
        # other through tables, parameters, globals and callbacks. Reach closure
        # before emitting any execution stages.
        while True:
            before = (len(self.validated),len(self.address_taken),len(self.indirect_calls),len(self.destructor_kinds),
                      self.dynamic_exception_destructor,self.exception_unexpected_used)
            for inst,signature in list(self.indirect_calls.items()):
                callee = call_operands(inst)[-1]
                targets = self.address_taken
                if callee.value_kind.name=='global_ifunc':
                    targets = {self.resolved_ifuncs[self.symbol_key(callee)]}
                elif callee.value_kind.name=='function':
                    # A named function in the indirect call table is unresolved weak.
                    targets = ()
                candidates = [candidate for name,candidate in self.functions.items() if name in targets
                              and (self.function_signature(candidate)==signature or
                                   (name in VIRTUAL_FAILURES and candidate.is_declaration and signature[2]=='ccc'))
                              and (inst not in self.callee_constraints or name in self.callee_constraints[inst])]
                if len(candidates)>self.limits.max_indirect_targets:
                    raise ResourceLimit(f'max_indirect_targets={self.limits.max_indirect_targets} exceeded')
                self.call_targets[inst] = candidates
                for candidate in candidates:
                    if candidate.is_declaration: self.check_library_call(inst,candidate)
                    else: self.check_function(candidate)
            for arity in sorted(self.destructor_kinds):
                candidates = [f for name,f in self.functions.items() if name in self.address_taken and
                              (self.standard_destructor(f,arity) if f.is_declaration else self.destructor_signature(f,arity))]
                if len(candidates)>self.limits.max_indirect_targets:
                    raise ResourceLimit(f'max_indirect_targets={self.limits.max_indirect_targets} exceeded')
                self.destructor_targets[arity] = candidates
                for candidate in candidates:
                    if not candidate.is_declaration: self.check_function(candidate)
            if self.dynamic_exception_destructor:
                for name in sorted(self.address_taken):
                    function = self.functions[name]
                    if self.exception_destructor_target(function):
                        self.exception_destructors.add(name)
                        if not function.is_declaration: self.check_function(function)
                if len(self.exception_destructors)>self.limits.max_indirect_targets:
                    raise ResourceLimit(f'max_indirect_targets={self.limits.max_indirect_targets} exceeded')
            if self.exception_unexpected_used:
                self.unexpected_targets = [name for name in sorted(self.address_taken)
                    if not self.functions[name].is_declaration and
                    self.unexpected_signature(self.function_signature(self.functions[name]))]
                if len(self.unexpected_targets)>self.limits.max_indirect_targets:
                    raise ResourceLimit(f'max_indirect_targets={self.limits.max_indirect_targets} exceeded')
                for name in self.unexpected_targets: self.check_function(self.functions[name])
            if before==(len(self.validated),len(self.address_taken),len(self.indirect_calls),len(self.destructor_kinds),
                        self.dynamic_exception_destructor,self.exception_unexpected_used): break
        if self.dynamic_exception_rtti or self.dynamic_cast_used:
            for name,pointer in self.global_pointers.items():
                if not name.startswith('_ZTI'): continue
                try:
                    identity = self.exception_type_id(name)
                except LLVMError:
                    continue  # RTTI for unrelated or unsupported types may also be address-taken.
                if self.dynamic_exception_rtti: self.exception_rtti_pointers[identity] = pointer
                if self.dynamic_cast_used and identity in self.class_rtti_layouts:
                    self.dynamic_cast_rtti[identity] = pointer
        if self.dynamic_exception_rtti:
            if not self.exception_rtti_pointers:
                raise LLVMError('__cxa_throw has no reachable supported RTTI globals')
            self.exception_throw_types.update(self.exception_rtti_pointers)
        standard = {self.exception_types.get(name) for name in (EH_BAD_EXCEPTION,'_ZTISt9exception')}
        if self.exception_unexpected_used and any(standard.intersection(types) for types in self.exception_filters.values()):
            self.exception_throw_types.add(self.exception_type_id(EH_BAD_EXCEPTION))
        if self.dynamic_cast_used:
            for name in EH_RUNTIME_CLASSES:
                identity = self.exception_types.get(name)
                if identity is not None and (name not in self.globals or self.globals[name].is_declaration):
                    self.dynamic_cast_rtti[identity] = Pointer(self.c.const(0x30000000+identity,32),self.c.const(0,64))
        self.collect_type_members()

    def global_pointer(self, name):
        if name in ('llvm.global_ctors','llvm.global_dtors','llvm.used','llvm.compiler.used'):
            raise LLVMError('LLVM linker metadata globals cannot be used as runtime storage')
        if name in self.global_pointers: return self.global_pointers[name]
        if len(self.global_initializing)>=64: raise ResourceLimit('global initializer graph exceeds depth 64')
        if name not in self.globals: raise LLVMError(f'unsupported global/function reference: {symbol_spelling(name)}')
        global_value = self.globals[name]
        if global_value.linkage.name=='external_weak':
            if (str(global_value.type)!='ptr' or name in self.thread_local_models or
                    '!absolute_symbol' in metadata_tags(global_value)):
                raise LLVMError(f'unsupported weak global storage: {symbol_spelling(name)}')
            self.unresolved_weak_used = True
            return self.zero(global_value.type)
        if name in (GNU_COW_EMPTY,'__libc_single_threaded') and global_value.is_declaration:
            expected = ('[0 x i64]','[4 x i64]') if name==GNU_COW_EMPTY else ('i8',)
            if (str(global_value.global_value_type) not in expected or global_value.linkage.name!='external' or
                    str(global_value.type)!='ptr' or
                    re.search(r'\b(?:thread_local|externally_initialized)\b',syntax_text(str(global_value))) or
                    '!absolute_symbol' in metadata_tags(global_value)):
                raise LLVMError('unsupported libstdc++ runtime data declaration')
            if name==GNU_COW_EMPTY:
                pointer = self.gnu_cow_empty_storage()
            else:
                pointer = self.allocate_bytes(1)
                identity = self.c.known(pointer.object)
                self.memory[identity] = [Scalar(self.c.const(1,8))]
                self.readonly.add(identity)
            self.global_pointers[name] = pointer
            return pointer
        if name=='_ZSt7nothrow' and global_value.is_declaration:
            typ = global_value.global_value_type
            byte_tag = str(typ)=='i8' or (typ.is_struct and len(list(typ.elements))==1 and
                                        str(next(iter(typ.elements)))=='i8')
            if (not byte_tag or self.abi_size(typ)!=1 or global_value.linkage.name!='external' or
                    re.search(r'\b(?:thread_local|addrspace|externally_initialized)\b',syntax_text(str(global_value))) or
                    '!absolute_symbol' in metadata_tags(global_value)):
                raise LLVMError('std::nothrow must be an ordinary external one-byte tag declaration')
            pointer = self.allocate_bytes(1)
            self.readonly.add(self.c.known(pointer.object))
            self.global_pointers[name] = pointer
            self.cxx_nothrow_object_used = True
            return pointer
        if name=='__dso_handle' and global_value.is_declaration:
            if (str(global_value.global_value_type)!='i8' or global_value.linkage.name!='external' or
                    re.search(r'\b(?:thread_local|addrspace|externally_initialized)\b',syntax_text(str(global_value))) or
                    '!absolute_symbol' in metadata_tags(global_value)):
                raise LLVMError('__dso_handle must be an ordinary external i8 declaration')
            self.dso_handle_used = True
            pointer = Pointer(self.c.const(0x20000000,32),self.c.const(0,64))
            self.global_pointers[name] = pointer
            return pointer
        if name in EH_RTTI_VTABLES and global_value.is_declaration:
            if (str(global_value.global_value_type) not in ('ptr','[0 x ptr]') or
                    global_value.linkage.name!='external' or name in self.thread_local_models):
                raise LLVMError('unsupported Itanium RTTI vtable declaration')
            pointer = self.runtime_rtti_vtable(name)
            self.global_pointers[name] = pointer
            return pointer
        if name in EH_STANDARD_VTABLES and global_value.is_declaration:
            element = 'i32' if self.relative_runtime_vtables else 'ptr'
            if (str(global_value.global_value_type) not in (f'{{ [5 x {element}] }}',f'[5 x {element}]') or
                    global_value.linkage.name!='external' or str(global_value.type)!='ptr' or
                    re.search(r'\b(?:thread_local|externally_initialized)\b',syntax_text(str(global_value))) or
                    not re.search(r'\bconstant\b',syntax_text(str(global_value))) or
                    '!absolute_symbol' in metadata_tags(global_value)):
                raise LLVMError('unsupported Itanium standard exception vtable declaration')
            address_point = self.standard_exception_address_point(EH_STANDARD_VTABLES[name])
            pointer = Pointer(address_point.object,self.c.const(0,64))
            self.global_pointers[name] = pointer
            return pointer
        if (global_value.is_declaration and name.startswith('_ZTI') and
                (name in EH_RUNTIME_CLASSES or name[4:] in EH_FUNDAMENTAL_TYPES or
                 external_exception_pointer_type(name[4:]))):
            if (global_value.linkage.name!='external' or name in self.thread_local_models or
                    not re.search(r'\bconstant\b',syntax_text(str(global_value))) or
                    '!absolute_symbol' in metadata_tags(global_value)):
                raise LLVMError('unsupported Itanium external RTTI declaration')
            pointer = self.runtime_rtti_pointer(name)
            self.global_pointers[name] = pointer
            return pointer
        if (global_value.is_declaration and name.startswith('_ZTS') and
                ('_ZTI'+name[4:] in EH_RUNTIME_CLASSES or name[4:] in EH_FUNDAMENTAL_TYPES or
                 external_exception_pointer_type(name[4:]))):
            if (global_value.linkage.name!='external' or name in self.thread_local_models or
                    not re.search(r'\bconstant\b',syntax_text(str(global_value))) or
                    '!absolute_symbol' in metadata_tags(global_value)):
                raise LLVMError('unsupported Itanium external RTTI name declaration')
            pointer = self.runtime_rtti_name(name)
            self.global_pointers[name] = pointer
            return pointer
        text = re.sub(r'^@(?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+)\s*=\s*','',str(global_value))
        match = re.search(r'\b(constant|global)\s+(.*)',text,re.S)
        if global_value.is_declaration or not match:
            raise LLVMError(f'only defined globals are supported: {symbol_spelling(name)}')
        self.check_definition(global_value)
        if re.search(r'\b(?:externally_initialized|addrspace)\b',text[:match.start()]):
            raise LLVMError(f'unsupported global storage: {symbol_spelling(name)}')
        if any(part.startswith('!absolute_symbol') for part in split_top(text)):
            raise LLVMError(f'unsupported absolute-address global: {symbol_spelling(name)}')
        typ = global_value.global_value_type
        self.zero(typ)
        size = self.abi_size(typ)
        self.reserve_memory(size)
        identity = self.next_object; self.next_object += 1
        self.memory[identity] = [Scalar(self.c.const(0,8)) for _ in range(size)]
        self.object_sizes[identity] = size
        pointer = Pointer(self.c.const(identity,32),self.c.const(0,64))
        # Install the object before following relocations, including self-links
        # and forward references in cyclic global initializer graphs.
        self.global_pointers[name] = pointer
        if name in self.thread_local_models:
            self.thread_local_globals[name] = self.thread_local_models[name]
        self.global_initializing.add(name)
        if match[1]=='constant': self.readonly.add(identity)
        else: self.mutable_globals.add(name)
        initializer = split_top(self.untyped(typ,match[2]))[0]
        # TLS addresses depend on the thread and are not supported as static
        # relocations. Ignore character strings, while retaining quoted symbols.
        for token in re.finditer(r'@(?:"(?:[^"\\]|\\.)*"|[-a-zA-Z$._0-9]+)|"(?:[^"\\]|\\.)*"',initializer):
            if token[0].startswith('@') and self.global_name(token[0]) in self.thread_local_models:
                raise LLVMError('thread-local addresses in global initializers are unsupported')
        data = self.constant(typ,initializer)
        packed = self.pack(data,typ)
        for i,cell in enumerate(packed):
            if cell is not None: self.memory[identity][i] = cell
        self.global_initializing.remove(name)
        return pointer

    def reserve_memory(self, size):
        if size > self.max_index_extent:
            raise ResourceLimit('allocation exceeds the signed pointer index range')
        if size and sum(len(x) for x in self.memory.values())+size > self.limits.max_memory_bytes:
            raise ResourceLimit(f'allocations exceed max_memory_bytes={self.limits.max_memory_bytes}')

    def resize(self, value, width, signed=False):
        bits = value.bits
        return Value(bits[:width] + ((bits[-1] if signed else 0),)*max(0,width-len(bits)))

    def shift(self, op, value, amount):
        """Embed an odd-width shift in the existing power-of-two shifter."""
        width = value.width
        if width&(width-1)==0: return self.c.shift(op,value,amount)
        padded = 1<<(width-1).bit_length()
        result = self.c.shift(op,self.resize(value,padded,op=='shr_s'),self.resize(amount,padded))
        return Value(result.bits[:width])

    def typed_source(self, text, *, byte_layout=False):
        """Read GEP/alloca's source element type via LLVM, including named structs."""
        key = text,byte_layout
        if key in self.source_types: return self.source_types[key]
        definitions = '\n'.join(str(t) for t in self.module.struct_types if t.name)
        if byte_layout: definitions = rewrite_byte_carriers(definitions)
        try:
            module = llvm.parse_assembly(definitions + '\n@__llvmfont_type = external global ' + text,context=llvm.create_context())
            self.type_modules.append(module)
            typ = module.get_global_variable('__llvmfont_type').global_value_type
            self.source_types[key] = typ
            return typ
        except RuntimeError as error: raise LLVMError(f'unsupported memory type {text}: {error}') from None

    def check_exception_personality(self, declaration):
        if self.pointer_width!=64:
            raise LLVMError('the modeled Itanium exception ABI requires 64-bit pointers')
        personality = self.functions.get('__gxx_personality_v0')
        if (not re.search(r'\bpersonality ptr @__gxx_personality_v0\b',declaration) or
                personality is None or not personality.is_declaration or
                personality.linkage.name!='external' or
                str(personality.global_value_type)!='i32 (...)'):
            raise LLVMError('unsupported exception personality: expected Itanium __gxx_personality_v0')

    def exception_type(self, operand):
        if str(operand.type)!='ptr':
            raise LLVMError('Itanium exception types require default-space pointers')
        if operand.value_kind.name=='constant_pointer_null': return EH_CATCH_ALL
        if operand.value_kind.name!='global_variable':
            raise LLVMError('Itanium exception type must be a constant RTTI global')
        return self.exception_type_id(self.symbol_key(operand))

    def exception_type_id(self, name, parents=()):
        if self.pointer_width!=64:
            raise LLVMError('the modeled Itanium RTTI ABI requires 64-bit pointers')
        if name in parents: raise LLVMError('cyclic Itanium exception RTTI')
        if name in self.exception_types: return self.exception_types[name]
        if len(parents)>=64: raise ResourceLimit('Itanium exception RTTI graph exceeds depth 64')
        if not name.startswith('_ZTI'):
            raise LLVMError(f'unsupported Itanium exception RTTI: {name}')
        info = self.globals.get(name)
        if info is not None and info.linkage.name=='external_weak':
            raise LLVMError(f'Itanium exception RTTI requires a resolved symbol: {symbol_spelling(name)}')
        suffix = name[4:]
        bases = ()
        fields = []
        kind = 'leaf'
        pointer = None
        runtime_class = name in EH_RUNTIME_CLASSES and (info is None or info.is_declaration)
        table = None
        if runtime_class:
            base = EH_RUNTIME_CLASSES[name]
            if base is not None: bases = ((f'ptr @{base}',0,False,True),)
        elif suffix not in EH_FUNDAMENTAL_TYPES:
            if info is None: raise LLVMError(f'unsupported Itanium exception RTTI: {name}')
            initializer = re.search(r'\bconstant (.*)',str(info)) if not info.is_declaration else None
            body = split_top(self.untyped(info.global_value_type,initializer[1]))[0] if initializer else ''
            fields = split_top(body[1:-1]) if body.startswith('{') and body.endswith('}') else []
            table = re.search(r'@(_ZTVN10__cxxabiv1\w+)\b',fields[0]) if fields else None
            kind = EH_RTTI_VTABLES.get(table[1]) if table else None
            if info.is_declaration and external_exception_pointer_type(suffix):
                # The ABI supplies RTTI for pointers to fundamental types and
                # their const-qualified variants without a local initializer.
                const = suffix.startswith('PK')
                pointee = self.exception_type_id('_ZTI'+suffix[2 if const else 1:],parents+(name,))
                pointer = ExceptionPointerType(pointee,int(const))
            elif (kind in ('pointer','member') and len(fields)==(5 if kind=='member' else 4) and
                    all(field.startswith('ptr @') for field in fields[3:])):
                flags = re.fullmatch(r'i32 ([0-9]+)',fields[2])
                if not flags or int(flags[1])&~(EH_POINTER_CV|EH_POINTER_INCOMPLETE|EH_POINTER_FUNCTION):
                    raise LLVMError(f'unsupported Itanium exception pointer flags: {name}')
                pointee = self.exception_type_id(self.global_name(fields[3][4:]),parents+(name,))
                context = (self.exception_type_id(self.global_name(fields[4][4:]),parents+(name,))
                           if kind=='member' else None)
                pointer = ExceptionPointerType(pointee,int(flags[1]),context)
            elif kind in ('leaf','function') and len(fields)==2:
                pass
            elif kind=='single' and len(fields)==3:
                bases = ((fields[2],0,False,True),)
            elif kind=='multiple':
                bases = self.exception_rtti_bases(fields,name)
            else:
                raise LLVMError(f'unsupported Itanium exception RTTI: {name}')
        records = []
        relative = bool(fields and RELATIVE_RTTI_ADDRESS.fullmatch(fields[0]))
        for base,offset,virtual,public in bases:
            if not base.startswith('ptr @'):
                raise LLVMError(f'unsupported Itanium exception base RTTI: {base}')
            target = self.exception_type_id(self.global_name(base[4:]),parents+(name,))
            records.append(ExceptionBase(target,offset,virtual,public,relative))
        identity = len(self.exception_types)+1
        self.exception_types[name] = identity
        self.exception_bases[identity] = tuple(records)
        if runtime_class or (table and table[1].endswith('_class_type_infoE')):
            self.class_rtti_layouts[identity] = self.relative_runtime_vtables if runtime_class else relative
        if fields: self.exception_type_names[identity] = self.exception_rtti_name(fields[1])
        if pointer is not None: self.exception_pointer_types[identity] = pointer
        if kind=='function': self.exception_function_types.add(identity)
        return identity

    def runtime_rtti_pointer(self, name):
        if name in self.globals and not self.globals[name].is_declaration:
            return self.global_pointer(name)
        typ = self.exception_type_id(name)
        identity = 0x30000000+typ
        if identity not in self.memory:
            self.pending_runtime_rtti[identity] = name
            self.object_sizes[identity] = (32 if typ in self.exception_pointer_types else
                                           24 if self.exception_bases[typ] else 16)
        return Pointer(self.c.const(identity,32),self.c.const(0,64))

    def runtime_rtti_vtable(self, name):
        if name in self.globals and not self.globals[name].is_declaration:
            return self.global_pointer(name)
        if name not in self.runtime_rtti_vtables:
            pointer = self.allocate_bytes(16)
            identity = self.c.known(pointer.object)
            self.memory[identity] = [Scalar(self.c.const(0,8),1)]*16
            self.readonly.add(identity)
            self.runtime_rtti_vtables[name] = pointer
        return self.runtime_rtti_vtables[name]

    def runtime_rtti_name(self, name):
        if name in self.globals and not self.globals[name].is_declaration:
            return self.global_pointer(name)
        if name not in self.runtime_rtti_names:
            data = name[4:].encode('ascii')+b'\0'
            pointer = self.allocate_bytes(len(data))
            identity = self.c.known(pointer.object)
            self.memory[identity] = [Scalar(self.c.const(byte,8)) for byte in data]
            self.readonly.add(identity)
            self.runtime_rtti_names[name] = pointer
        return self.runtime_rtti_names[name]

    def materialize_runtime_rtti(self, pointer):
        if not self.pending_runtime_rtti: return
        c = self.c
        fixed_mask = sum((bit in (0,1))<<i for i,bit in enumerate(pointer.object.bits))
        fixed_bits = sum((bit==1)<<i for i,bit in enumerate(pointer.object.bits))
        for identity,name in tuple(self.pending_runtime_rtti.items()):
            if identity&fixed_mask!=fixed_bits: continue
            typ = self.exception_types[name]
            bases = self.exception_bases[typ]
            pointee = self.exception_pointer_types.get(typ)
            if pointee is not None:
                kind = '19__pointer_type_info'
                fields = '{ ptr, ptr, i32, ptr }'
                extra = (Scalar(c.const(pointee.flags,32)),self.runtime_rtti_pointer('_ZTI'+name[5:].removeprefix('K')))
            elif bases:
                kind = '20__si_class_type_info'
                fields = '{ ptr, ptr, ptr }'
                extra = (self.runtime_rtti_pointer(EH_RUNTIME_CLASSES[name]),)
            else:
                kind = '17__class_type_info' if name in EH_RUNTIME_CLASSES else '23__fundamental_type_info'
                fields = '{ ptr, ptr }'
                extra = ()
            table = self.runtime_rtti_vtable('_ZTVN10__cxxabiv1'+kind+'E')
            header = self.byte_offset(table,Scalar(c.const(8 if self.relative_runtime_vtables else 16,64)))
            label = self.runtime_rtti_name('_ZTS'+name[4:])
            self.reserve_memory(self.object_sizes[identity])
            packed = self.pack((header,label,*extra),self.typed_source(fields))
            self.memory[identity] = [cell if cell is not None else Scalar(c.const(0,8)) for cell in packed]
            self.readonly.add(identity)
            del self.pending_runtime_rtti[identity]

    def exception_rtti_name(self, field):
        # Use the bytes of the name, since LLVM's linker can rename internal
        # RTTI records and their name globals independently.
        reference = re.search(r'@(_ZTS[-a-zA-Z0-9$._]+)',field)
        if reference is None: return None
        value = self.globals.get(reference[1])
        if value is None: return None
        initializer = re.search(r'\bconstant \[\d+ x i8\] c"([^"]*)"',str(value))
        if initializer is None: return None
        encoded = self.llvm_bytes(initializer[1])
        name,terminator,_ = encoded.partition(b'\0')
        return name if name and terminator and not name.startswith(b'*') else None

    def same_exception_type(self, left, right, compare_names):
        if left==right: return True
        if not compare_names: return False
        name = self.exception_type_names.get(left)
        return name is not None and name==self.exception_type_names.get(right)

    def exception_rtti_bases(self, fields, name):
        count = re.fullmatch(r'i32 ([0-9]+)',fields[3]) if len(fields)>=4 else None
        if count is None or not re.fullmatch(r'i32 [0-3]',fields[2]):
            raise LLVMError(f'unsupported Itanium exception RTTI base count or flags: {name}')
        entries = fields[4:]
        if len(entries)==1:
            array = re.fullmatch(r'\[[0-9]+ x \{ ptr, i64 \}\] \[(.*)\]',entries[0])
            if array:
                entries = []
                for element in split_top(array[1]):
                    record = re.fullmatch(r'\{ ptr, i64 \} \{(.*)\}',element)
                    if record is None: raise LLVMError(f'unsupported Itanium exception base record: {name}')
                    entries.extend(split_top(record[1]))
        if len(entries)!=2*int(count[1]):
            raise LLVMError(f'unsupported Itanium exception RTTI base count: {name}')
        for base,encoded in zip(entries[::2],entries[1::2]):
            flags = re.fullmatch(r'i64 (-?[0-9]+)',encoded)
            if flags is None or int(flags[1])&0xfc:
                raise LLVMError(f'unsupported Itanium exception base flags: {name}')
            value = int(flags[1])
            yield base,value>>8,bool(value&1),bool(value&2)

    def rtti_subobjects(self, identity):
        if identity not in self.rtti_subobject_paths:
            subobjects = {}
            pending = [(identity,(),(),True)]
            visited = 0
            while pending:
                typ,key,path,public = pending.pop()
                known = subobjects.setdefault(typ,{})
                if key in known and (known[key][1] or not public): continue
                known[key] = path,public
                visited += 1
                if visited>self.limits.max_lowered_instructions:
                    raise ResourceLimit('Itanium RTTI subobjects exceed max_lowered_instructions')
                for index,base in enumerate(self.exception_bases[typ]):
                    # A virtual edge names the single shared subobject of
                    # that type. Nonvirtual edges retain their distinct paths.
                    child = (-base.type_id,) if base.virtual else key+(index,)
                    pending.append((base.type_id,child,path+(base,),public and base.public))
            self.rtti_subobject_paths[identity] = subobjects
        return self.rtti_subobject_paths[identity]

    def exception_paths(self, identity):
        if identity not in self.exception_base_paths:
            matches = {}
            for typ,objects in self.rtti_subobjects(identity).items():
                if len(objects)==1:
                    path,public = next(iter(objects.values()))
                    if public: matches[typ] = path
            self.exception_base_paths[identity] = matches
        return self.exception_base_paths[identity]

    def exception_conversion(self, thrown, caught):
        if caught==EH_CATCH_ALL: return ()
        if caught not in self.exception_pointer_types: return self.exception_paths(thrown).get(caught)
        if thrown==self.exception_types.get('_ZTIDn'): return ()
        outer = True
        while thrown in self.exception_pointer_types and caught in self.exception_pointer_types:
            source = self.exception_pointer_types[thrown]
            target = self.exception_pointer_types[caught]
            incomplete = bool((source.flags|target.flags)&EH_POINTER_INCOMPLETE)
            compare_names = incomplete and not self.apple_exception_rtti
            if self.same_exception_type(thrown,caught,incomplete and (outer or compare_names)): return ()
            if self.apple_exception_rtti:
                # libc++abi ignores incomplete flags for an outer conversion,
                # then uses RTTI identity for the referenced types.
                retained = EH_POINTER_CV if outer else EH_POINTER_CV|EH_POINTER_INCOMPLETE|EH_POINTER_FUNCTION
            elif source.flags & ~target.flags & EH_POINTER_FUNCTION:
                # libsupc++ resets the flags when dropping a function qualifier.
                retained = 0
            else:
                retained = EH_POINTER_CV|EH_POINTER_INCOMPLETE
            if (not self.same_exception_type(source.context,target.context,compare_names) or
                    source.flags & ~target.flags & retained or
                    target.flags & ~source.flags & EH_POINTER_FUNCTION):
                return None
            if self.same_exception_type(source.pointee,target.pointee,compare_names): return ()
            if outer and target.context is None:
                if target.pointee==self.exception_types.get('_ZTIv'):
                    return () if source.pointee not in self.exception_function_types else None
                path = self.exception_paths(source.pointee).get(target.pointee)
                if path is not None: return path
            # Different nested pointer types require const at all preceding
            # pointer levels. Base and void conversions apply only at the top.
            if not target.flags&1 or (self.apple_exception_rtti and target.context is not None): return None
            thrown,caught = source.pointee,target.pointee
            outer = False
        return None

    def check_landing_pad(self, inst):
        if str(inst.type)!=EH_RESULT_TYPE:
            raise LLVMError('Itanium landingpad requires a payload { ptr, i32 }')
        cleanup = re.search(r'\bcleanup\b',syntax_text(str(inst))) is not None
        clauses = tuple(self.exception_filter(operand) if operand.type.is_array else self.exception_type(operand)
                        for operand in inst.operands)
        self.landing_pads[inst] = cleanup,clauses

    def exception_filter(self, operand):
        typ = operand.type
        if str(next(iter(typ.elements)))!='ptr':
            raise LLVMError('Itanium exception filters require default-space pointer arrays')
        types = []
        if array_length(typ):
            if operand.value_kind.name!='constant_array':
                raise LLVMError('Itanium exception filters require constant RTTI globals')
            text = self.untyped(typ,str(operand))
            for entry in split_top(text[1:-1]):
                if not entry.startswith('ptr @'):
                    raise LLVMError('Itanium exception filters require constant RTTI globals')
                types.append(self.exception_type_id(self.global_name(entry[4:])))
        key = tuple(types)
        if key not in self.exception_filter_ids:
            selector = -len(self.exception_filter_ids)-1
            self.exception_filter_ids[key] = selector
            self.exception_filters[selector] = key
        return self.exception_filter_ids[key]

    def check_function(self, function):
        key = self.symbol_key(function)
        if key in self.validated: return
        self.validated.add(key)
        self.checking_functions.add(key)
        if function.is_declaration: raise LLVMError(f'external function: {symbol_spelling(key)}')
        self.check_definition(function)
        typ = function.global_value_type
        if typ.is_function_vararg:
            self.check_variadic_carrier_types((typ.get_function_return(),*typ.get_function_parameters()))
        declaration = self.function_header(function)
        header = syntax_text(declaration.rsplit('{',1)[0])
        if self.va_list_abi in ('aapcs64','darwin_arm64','windows_arm64'):
            parameter_alignments = sum(len(AARCH64_STACK_ALIGNMENT.findall(
                ' '.join(attribute.decode() for attribute in arg.attributes))) for arg in function.arguments)
            if parameter_alignments==len(AARCH64_STACK_ALIGNMENT.findall(header)):
                header = AARCH64_STACK_ALIGNMENT.sub('',header)
        if self.va_list_abi=='windows_arm64' and re.search(r'\binreg\b',header):
            _,_,_,_,parameters = self.function_signature(function)
            sret_inreg = sum(bool(abi and abi[3]) for abi in parameters[:2])
            if sret_inreg==len(re.findall(r'\binreg\b',header)):
                header = re.sub(r'\binreg\b','',header)
        if self.va_list_abi=='win32' and re.search(r'\binreg\b',header):
            parameters = ((arg.type,' '.join(a.decode() for a in arg.attributes)) for arg in function.arguments)
            supported = self.win32_variadic_inreg_count(function.global_value_type.is_function_vararg,parameters)
            if supported==len(re.findall(r'\binreg\b',header)): header = re.sub(r'\binreg\b','',header)
        if self.va_list_abi in MIPS_VA_LIST_ABIS and re.search(r'\binreg\b',header):
            parameters = ((arg.type,' '.join(a.decode() for a in arg.attributes)) for arg in function.arguments)
            prefix = declaration[:callee_span(declaration)[0]]
            result_inreg = bool(re.search(r'\binreg\b',syntax_text(prefix)))
            if self.mips_inreg_count(parameters)+result_inreg==len(re.findall(r'\binreg\b',header)):
                header = re.sub(r'\binreg\b','',header)
        if self.va_list_abi=='ppc64' and re.search(r'\binreg\b',header):
            parameters = ((arg.type,' '.join(a.decode() for a in arg.attributes)) for arg in function.arguments)
            if self.ppc64_inreg_count(parameters)==len(re.findall(r'\binreg\b',header)):
                header = re.sub(r'\binreg\b','',header)
        if self.va_list_abi=='sparcv9' and re.search(r'\binreg\b',header):
            parameters = ((arg.type,' '.join(a.decode() for a in arg.attributes)) for arg in function.arguments)
            result = function.global_value_type.get_function_return()
            prefix = declaration[:callee_span(declaration)[0]]
            if self.sparcv9_inreg_count(result,prefix,parameters)==len(re.findall(r'\binreg\b',header)):
                header = re.sub(r'\binreg\b','',header)
        if self.va_list_abi=='lanai' and re.search(r'\binreg\b',header):
            parameters = (' '.join(a.decode() for a in arg.attributes) for arg in function.arguments)
            supported = self.lanai_inreg_count(parameters,function.global_value_type.is_function_vararg)
            if supported==len(re.findall(r'\binreg\b',header)):
                header = re.sub(r'\binreg\b','',header)
        if re.search(r'\b(?:gc|prefix|prologue|inreg|alignstack)\b', header):
            raise LLVMError(f'unsupported ABI/semantic attribute on {symbol_spelling(key)}')
        definition_cc = calling_convention(header)
        va_list_abi = self.va_list_abi_for_cc(definition_cc)
        if function.global_value_type.is_function_vararg:
            result,parameters,*_ = self.function_signature(function)
            if any(self.has_scalable_size(typ) for typ in (result,*parameters)):
                raise LLVMError('scalable vectors are unsupported in variadic signatures')
            self.check_variadic_convention(definition_cc,va_list_abi)
            if va_list_abi=='ppc64':
                for arg in function.arguments:
                    self.check_ppc64_variadic_carrier(arg.type,function)
            self.variadic_ir_used = True
        for arg in function.arguments:
            self.zero(arg.type)
            attributes = ' '.join(x.decode() for x in arg.attributes)
            self.check_nofpclass_type(arg.type,attributes)
            attribute = abi_attribute(attributes)
            if attribute:
                if attribute.swift & {'swiftasync','swifterror'} and str(arg.type)!='ptr':
                    raise LLVMError('Swift async and error parameters require default-space pointers')
                if function.global_value_type.is_function_vararg and (
                        attribute.kind in FIXED_ARITY_ABI_ATTRIBUTES or attribute.swift):
                    raise LLVMError('unsupported ABI attribute on variadic function')
                if attribute.pointee is not None:
                    typ = self.abi_type(attribute)
                    if function.global_value_type.is_function_vararg and self.has_scalable_size(typ):
                        raise LLVMError('scalable vectors are unsupported in variadic signatures')
        result_type = function.global_value_type.get_function_return()
        self.zero(result_type)
        self.check_nofpclass_type(result_type,declaration[:callee_span(declaration)[0]])
        blocks = list(function.blocks)
        instruction_map = {inst:inst for block in blocks for inst in block.instructions}
        self.inalloca_allocations.update(inst for inst in instruction_map if inst.opcode=='alloca' and
                                         rhs_text(inst).startswith('alloca inalloca '))
        for inst in instruction_map:
            if inst.opcode=='call':
                callee = list(inst.operands)[-1]
                if callee.value_kind.name=='function' and callee.name=='llvm.call.preallocated.setup':
                    self.preallocated_setups[inst] = {}
        result_users = None

        def result_use_map():
            nonlocal result_users
            if result_users is None:
                result_users = {}
                for user in instruction_map:
                    for operand in user.operands:
                        if operand in instruction_map: result_users.setdefault(operand,[]).append(user)
            return result_users

        has_eh = any(inst.opcode in ('invoke','landingpad','resume') for inst in instruction_map)
        if has_eh:
            self.check_exception_personality(declaration)
            self.exceptions_used = True
        elif re.search(r'\bpersonality\b',header):
            self.inert_personality_functions.add(key)
        invariant_starts = {inst:tuple(inst.operands)[:-1] for inst in instruction_map if inst.opcode=='call' and
                            list(inst.operands)[-1].value_kind.name=='function' and
                            list(inst.operands)[-1].name=='llvm.invariant.start.p0'}
        static_allocas = {inst for inst in blocks[0].instructions if inst.opcode=='alloca' and
                          inst not in self.inalloca_allocations and
                          list(inst.operands)[0].value_kind.name=='constant_int'}
        if len(blocks)>256: raise ResourceLimit('function exceeds 256 basic blocks')
        allowed = {'add','sub','mul','udiv','sdiv','urem','srem','and','or','xor','shl','lshr','ashr',
                   'icmp','fcmp','trunc','zext','sext','select','freeze','phi','br','switch','ret','unreachable',
                   'call','callbr','invoke','landingpad','resume','indirectbr','alloca','load','store','va_arg','getelementptr','insertvalue','extractvalue',
                   'extractelement','insertelement','shufflevector','bitcast','fneg','fpext','fptrunc',
                   'sitofp','uitofp','fptosi','fptoui','fadd','fsub','fmul','fdiv','frem','atomicrmw','cmpxchg','fence'}
        if self.virtual_pointers: allowed |= {'ptrtoint','ptrtoaddr','inttoptr'}
        for block in blocks:
            for inst in block.instructions:
                text = str(inst)
                syntax = syntax_text(text)
                if inst.opcode not in allowed:
                    hint = " (use --pointer-model virtual)" if inst.opcode in ('ptrtoint','ptrtoaddr','inttoptr') else ''
                    raise LLVMError(f'unsupported instruction{hint}: {text.strip()}')
                if inst.opcode=='landingpad':
                    self.check_landing_pad(inst)
                    continue
                is_call = inst.opcode in ('call','invoke')
                operands = call_operands(inst) if is_call else list(inst.operands)
                tags = metadata_tags(inst)
                if BYTE_CAST_METADATA in tags:
                    self.check_byte_cast(inst,operands)
                elif (self.byte_types and inst.opcode not in ('load','store','phi','select','freeze','ret','call','invoke',
                                                            'extractelement','insertelement','shufflevector',
                                                            'extractvalue','insertvalue') and
                        any(is_byte_value_type(value.type) for value in (inst,*operands))):
                    raise LLVMError(f'unsupported byte value operation: {inst.opcode}')
                if inst.opcode=='callbr' or is_call and operands[-1].value_kind.name=='inline_asm':
                    self.check_inline_asm(inst,list(inst.operands),blocks[0])
                    continue
                if inst.opcode=='resume' and str(operands[0].type)!=EH_RESULT_TYPE:
                    raise LLVMError('Itanium resume requires a landingpad payload { ptr, i32 }')
                callee_name = self.direct_call_name(operands[-1]) if is_call else ''
                kind = intrinsic_kind(operands[-1].name) if callee_name else None
                checked_operands = operands
                if kind=='assume':
                    contracts = self.assumption_bundles(inst)
                    checked_operands = [operands[0],*(value for _,values in contracts for value in values),operands[-1]]
                for index,operand in enumerate(checked_operands):
                    operand_kind = operand.value_kind.name
                    if str(operand.type)=='token':
                        if kind=='preallocated' and index==0 and operand in self.preallocated_setups: continue
                        raise LLVMError('unsupported token operand')
                    if (kind=='eh_typeid' and index==0) or (callee_name in EXCEPTION_INITIALIZERS and index==1 and
                            self.functions[callee_name].is_declaration and
                            operand_kind in ('global_variable','constant_pointer_null')):
                        self.exception_type_uses[inst] = self.exception_type(operand)
                        continue
                    if operand in invariant_starts and not (kind=='invariant' and
                            operands[-1].name=='llvm.invariant.end.p0' and index==0):
                        raise LLVMError('invariant descriptors may only be used directly by invariant.end')
                    if kind=='noalias_scope' and index==0:
                        self.noalias_scope(inst)
                        continue
                    if callee_name in ('llvm.allow.runtime.check','llvm.reloc.none') and index==0:
                        if not re.fullmatch(r'!"(?:[^"\\]|\\(?:[0-9A-Fa-f]{2}|\\))*"',str(operand)):
                            raise LLVMError(f'{callee_name} requires a metadata string')
                        continue  # Metadata labels and linker symbols have no glyph values.
                    if callee_name.startswith('llvm.vp.icmp.') and index==2 and kind=='vp':
                        predicate = re.fullmatch(r'!"(eq|ne|ugt|uge|ult|ule|sgt|sge|slt|sle)"',str(operand))
                        if not predicate: raise LLVMError('vp.icmp requires a constant integer comparison metadata string')
                        self.vp_predicates[inst] = predicate[1]
                        continue
                    if callee_name.startswith('llvm.vp.fcmp.') and index==2 and kind=='vp_float':
                        predicate = re.fullmatch(r'!"([a-z]+)"',str(operand))
                        if not predicate or predicate[1] not in VP_FCMP_PREDICATES:
                            raise LLVMError('vp.fcmp requires a constant floating comparison metadata string')
                        self.vp_predicates[inst] = predicate[1]
                        continue
                    if kind in FLOAT_METADATA_CONTROLS and str(operand.type)=='metadata':
                        continue  # The intrinsic checks the number and values of the compile-time controls.
                    if kind in ('type_test','type_checked_load') and str(operand.type)=='metadata':
                        continue  # Type identifiers refer to module metadata, not runtime operands.
                    if callee_name in AARCH64_FP_SYSREG_INTRINSICS and index==0 and str(operand.type)=='metadata':
                        continue  # The system register is decoded from the module metadata.
                    if kind=='expect_probability' and index==2:
                        if (operand_kind!='constant_fp' or str(operand.type)!='double' or
                                not 0<=operand.get_constant_value()<=1):
                            raise LLVMError('expect probability must be a constant double between zero and one')
                        continue  # Compile-time branch hint, never a floating-point runtime value.
                    if operand_kind=='function' and not (is_call and callee_name and index==len(checked_operands)-1):
                        self.function_pointer(self.symbol_key(operand))
                    if (operand_kind in {'global_variable','global_alias','global_ifunc','block_address','constant_expr','constant_fp',
                                         'constant_array','constant_data_array','constant_struct',
                                         'constant_vector','constant_data_vector'} or
                            operand_kind=='instruction' and operand.is_constant):
                        self.operand(operand,{})
                        continue
                    if operand_kind not in {'argument','instruction','constant_int','poison_value',
                            'undef_value','constant_aggregate_zero','constant_pointer_null','basic_block','function'}:
                        raise LLVMError(f'unsupported operand: {str(operand).strip()} ({operand_kind})')
                if re.search(r'\baddrspace\b',syntax):
                    raise LLVMError(f'unsupported instruction modifier: {text.strip()}')
                spelling = FAST_MATH_FLAGS.match(rhs_text(inst))
                flags = set(spelling[1].split()) if spelling else set()
                if CAST_FLAGS_METADATA in tags:
                    fields = self.metadata_values(inst,CAST_FLAGS_METADATA)
                    encoded = re.fullmatch(r'!"([a-z ]+)"',fields[0]) if len(fields)==1 else None
                    if inst.opcode not in INT_TO_FLOAT_CASTS or flags or encoded is None:
                        raise LLVMError('invalid integer-to-float compatibility metadata')
                    flags = set(encoded[1].split())
                    if not flags or flags-INT_TO_FLOAT_FLAGS:
                        raise LLVMError('invalid integer-to-float compatibility flags')
                if ATOMIC_ELEMENTWISE_METADATA in tags and inst.opcode!='atomicrmw' and kind!='atomic_vector_rmw':
                    raise LLVMError('elementwise atomic metadata requires atomicrmw')
                if kind=='atomic_vector_rmw' and tags & {'!range','!callees'}:
                    raise LLVMError('unsupported semantic metadata on vector atomicrmw')
                if flags:
                    integer_to_float_call = kind=='constrained_cast' and callee_name.split('.')[3] in INT_TO_FLOAT_CASTS
                    cast_instruction = inst.opcode in INT_TO_FLOAT_CASTS
                    integer_to_float = cast_instruction or integer_to_float_call
                    eligible = inst.opcode in FLOAT_MATH_FLAG_OPS or integer_to_float or kind=='constrained_round'
                    supported = INT_TO_FLOAT_FLAGS if cast_instruction else FLOAT_MATH_FLAGS.keys()
                    if not eligible or flags-supported:
                        raise LLVMError('unsupported fast-math flags on floating bit operation')
                    if not integer_to_float:
                        self.check_float_class_type(operands[0].type,'fast-math flags')
                    if integer_to_float or kind=='constrained_round' or inst.opcode in FLOAT_PRECISION_CASTS:
                        self.check_float_class_type(inst.type,'fast-math flags')
                    self.float_math_masks[inst] = (FLOAT_CLASS_MASKS['nan'] | FLOAT_CLASS_MASKS['inf'] if 'fast' in flags
                                                   else sum(FLOAT_MATH_FLAGS.get(flag,0) for flag in flags))
                atomic = is_atomic(inst)
                if atomic: self.check_atomic(inst,operands,function)
                if inst.opcode=='switch':
                    if len(operands)>2 and operands[2].value_kind.name=='basic_block':
                        # LLVM 22 exposes the destinations as operands and
                        # stores the case values separately from the use list.
                        words = re.findall(r'(?m)^\s*i[0-9]+\s+(-?[0-9]+|true|false),\s+label\b',syntax)
                        values = [int({'true':'1','false':'0'}.get(word,word)) for word in words]
                        destinations = operands[2:]
                        if len(values)!=len(destinations):
                            raise LLVMError('could not read LLVM switch case values')
                    else:
                        values = [value.get_constant_value() for value in operands[2::2]]
                        destinations = operands[3::2]
                    self.switch_cases[inst] = tuple(zip(values,destinations))
                if inst.opcode=='fcmp':
                    self.fcmp_modes[inst] = self.floating_denormal_modes(
                        function,operands[0].type,'floating comparisons',allow_half=True,allow_bfloat=True,
                        allow_quad=True,allow_x87=True,allow_double_double=True,x86_runtime=True)[1]
                if inst.opcode=='fneg':
                    element = self.vector_elements(inst.type)[0] if inst.type.is_vector else inst.type
                    bit_width(element)
                    self.floating_bits_used = True
                if inst.opcode in FLOAT_PRECISION_CASTS:
                    self.check_float_precision_cast(inst,operands[0].type,function,allow_half=True,allow_bfloat=True,
                                                    allow_quad=True)
                if inst.opcode in FLOAT_BINARY or inst.opcode=='frem':
                    if inst.opcode=='frem':
                        self.check_floating_remainder(inst,operands,instruction_map,allow_half=True)
                    operation = {'fmul':'floating multiplication','fdiv':'floating division',
                                 'frem':'floating remainder'}.get(inst.opcode,'floating addition and subtraction')
                    self.check_floating_arithmetic(inst,function,operation,allow_half=True,
                                                   x86_runtime=inst.opcode in FLOAT_BINARY,allow_bfloat=True,
                                                   allow_quad=inst.opcode in FP128_ARITHMETIC,allow_x87=True)
                if inst.opcode in INT_FLOAT_CASTS:
                    self.check_integer_float_cast(inst.opcode,operands[0].type,inst.type,function,allow_half=True)
                    if inst.opcode in ('fptosi','fptoui'):
                        self.check_x86_integer_input_mode(inst,operands[0].type,function)
                if inst.opcode=='icmp':
                    compared = operands[0].type
                    pointer = compared.is_pointer or (compared.is_vector and self.vector_elements(compared)[0].is_pointer)
                    if pointer:
                        comparison = ICMP_PREDICATE.search(syntax)
                        if comparison[1]: self.pointer_samesign_used = True
                        if not self.virtual_pointers and comparison[2] not in ('eq','ne'):
                            raise LLVMError('ordered pointer comparison is unsupported')
                if PTRTOADDR_METADATA in tags:
                    if inst.opcode!='ptrtoint' or self.metadata_values(inst,PTRTOADDR_METADATA)!=['!"ptrtoaddr"']:
                        raise LLVMError('invalid ptrtoaddr compatibility metadata')
                    verify_compat_address_width(inst,self.module.data_layout)
                    self.address_only_casts.add(inst)
                if '!absolute_symbol' in tags or ('!range' in tags and inst.opcode not in ('load','call','invoke')) or (
                        tags & {'!dereferenceable','!dereferenceable_or_null'} and inst.opcode not in ('load','inttoptr')) or (
                        '!align' in tags and inst.opcode!='load') or (
                        tags & {'!noundef','!nonnull'} and inst.opcode!='load') or ('!callees' in tags and not is_call):
                    raise LLVMError(f'unsupported semantic metadata: {text.strip()}')
                if inst.opcode in ('load','call','invoke','inttoptr'): self.metadata_contracts(inst)
                if inst.opcode == 'alloca':
                    integer_width(operands[0].type)
                    self.allocation_stride(inst)
                if inst.opcode=='shufflevector': self.shuffle_mask(inst)
                if inst.opcode=='bitcast':
                    for typ in (inst.type,operands[0].type):
                        lane = self.vector_elements(typ)[0] if typ.is_vector else typ
                        if not (self.virtual_pointers and str(lane)=='ptr'): bit_width(lane)
                        if str(lane) in EXTENDED_FLOAT_TYPES: self.floating_bits_used = True
                if inst.opcode in ('ptrtoint','ptrtoaddr','inttoptr'):
                    for typ in (inst.type,operands[0].type):
                        lane = self.vector_elements(typ)[0] if typ.is_vector else typ
                        if lane.is_pointer:
                            if str(lane)!='ptr': raise LLVMError('only default-space pointer casts are supported')
                        else: integer_width(lane)
                if inst.opcode in ('load','store') and not atomic:
                    self.validate_memory_type(inst.type if inst.opcode=='load' else operands[0].type)
                if inst.opcode=='va_arg' and inst not in self.byte_casts:
                    self.check_variadic_carrier_types((inst.type,))
                    if self.has_scalable_size(inst.type):
                        raise LLVMError('scalable vector va_arg carriers are unsupported')
                    self.check_va_list(operands[0],va_list_abi)
                    if va_list_abi=='sysv': self.sysv_argument_class(inst.type)
                    elif va_list_abi=='ppc32': self.ppc32_va_arg_layout(inst.type,function)
                    elif va_list_abi=='systemz': self.systemz_va_arg_layout(inst.type,function)
                    elif va_list_abi=='win64': self.win64_argument_layout(inst.type)
                    elif va_list_abi=='aapcs64': self.aapcs64_argument_layout(inst.type)
                    elif va_list_abi in REGISTER_SAVE_VA_LIST_ABIS: self.register_save_argument_layout(inst.type)
                    elif va_list_abi=='darwin_arm64': self.darwin_arm64_variadic_layout(inst.type)
                    elif va_list_abi=='windows_arm64': self.windows_arm64_argument_layout(inst.type)
                    elif va_list_abi in HEXAGON_VA_LIST_ABIS: self.hexagon_va_arg_layout(inst.type)
                    elif va_list_abi in STACK_VA_LIST_ABIS:
                        if va_list_abi in WASM_VA_LIST_ABIS:
                            self.check_wasm_variadic_vector(inst.type,function,va_list_abi)
                        if va_list_abi=='ppc64':
                            self.check_ppc64_variadic_carrier(inst.type,function)
                        self.stack_va_arg_layout(inst.type,va_list_abi)
                if inst.opcode=='getelementptr':
                    gep_source = rhs_text(inst)
                    prefix = GEP_PREFIX.match(gep_source)
                    if prefix[1] and 'inbounds' not in prefix[1].split(): self.standalone_gep_flags_used = True
                    typ = self.typed_source(split_top(gep_source[prefix.end():])[0])
                    self.zero(typ)
                    for index in operands[2:]:
                        if typ.is_struct: typ = list(typ.elements)[index.get_constant_value()]
                        else:
                            if typ.is_vector: self.vector_gep_stride(typ)
                            typ = next(iter(typ.elements))
                if inst.opcode == 'br' and any(x == blocks[0] for x in inst.operands):
                    raise LLVMError('branches to entry are unsupported')
                if inst.opcode=='indirectbr':
                    targets = tuple(dict.fromkeys(operands[1:]))
                    if len(targets)>self.limits.max_indirect_targets:
                        raise ResourceLimit(f'max_indirect_targets={self.limits.max_indirect_targets} exceeded')
                    if blocks[0] in targets: raise LLVMError('branches to entry are unsupported')
                    for target in targets: self.block_pointer(key,self.block_key(target))
                    self.indirect_branches[inst] = targets
                if is_call:
                    callee = operands[-1]
                    parts = call_parts(inst)
                    prefix,parameters,bundles = parts
                    direct = bool(callee_name)
                    call_attributes = syntax_text(prefix+' '+' '.join(parameters))
                    signature = self.call_signature(inst,parts)
                    convention = signature[2]
                    tail = prefix.startswith('musttail ')
                    if (not tail and not bundles and prefix.startswith('tail ') and
                            definition_cc==convention and convention in ('tailcc','swifttailcc')):
                        following = list(block.instructions)[-2:]
                        tail = following[0]==inst and following[1].opcode=='ret' and (
                            str(inst.type)=='void' or next(following[1].operands,None)==inst)
                    if tail:
                        if direct:
                            target = self.functions[callee_name]
                            if target.name.startswith('llvm.') or (target.is_declaration and callee_name in CXX_EXCEPTIONS):
                                raise LLVMError('unsupported musttail target')
                        value = next(iter(list(block.instructions)[-1].operands),None)
                        if value is not None and value.value_kind.name not in ('undef_value','poison_value'):
                            value = None
                        self.musttail_calls[inst] = value
                        self.musttail_functions.add(key)
                    if inreg := re.findall(r'\binreg\b',call_attributes):
                        sret_inreg = sum(bool(abi and abi[3]) for abi in signature[4][:2])
                        parameter_types = ((operand.type,param) for operand,param in zip(operands,parameters))
                        if self.va_list_abi=='windows_arm64': supported = sret_inreg
                        elif self.va_list_abi in MIPS_VA_LIST_ABIS:
                            result_inreg = bool(re.search(r'\binreg\b',syntax_text(prefix)))
                            supported = self.mips_inreg_count(parameter_types)+result_inreg
                        elif self.va_list_abi=='ppc64':
                            supported = self.ppc64_inreg_count(parameter_types)
                        elif self.va_list_abi=='sparcv9':
                            supported = self.sparcv9_inreg_count(inst.type,prefix,parameter_types)
                        elif self.va_list_abi=='lanai':
                            supported = self.lanai_inreg_count(parameters,signature[3])
                        else: supported = self.win32_variadic_inreg_count(signature[3],parameter_types)
                        if len(inreg)!=supported:
                            raise LLVMError(f'unsupported call attribute: {text.strip()}')
                    if signature[3] and callee_name!='llvm.fake.use':
                        if direct and self.functions[callee_name].is_declaration:
                            raise LLVMError('external variadic call sites are unsupported')
                        call_abi = self.va_list_abi_for_cc(convention)
                        self.check_variadic_convention(convention,call_abi)
                        count = len(signature[1])
                        types = tuple(x.type for x in operands[count:-1])
                        self.check_variadic_carrier_types(types)
                        if any(self.has_scalable_size(typ) for typ in types):
                            raise LLVMError('scalable vectors are unsupported as variadic arguments')
                        for typ,parameter in zip(types,parameters[count:]):
                            abi = abi_attribute(parameter)
                            if abi and (call_abi not in VARIADIC_BYVAL_ABIS or
                                        abi.kind!='byval' or abi.swift):
                                raise LLVMError('unsupported ABI attribute on variadic argument')
                            if abi and self.has_scalable_size(self.typed_source(abi.pointee)):
                                raise LLVMError('scalable vectors are unsupported as variadic arguments')
                            if call_abi in WASM_VA_LIST_ABIS:
                                self.check_wasm_variadic_vector(typ,function,call_abi)
                            if call_abi=='ppc64': self.check_ppc64_variadic_carrier(typ,function)
                            if call_abi=='ppc32': self.ppc32_argument_layout(typ,function)
                            if call_abi=='systemz': self.systemz_argument_layout(typ,function)
                            if call_abi=='lanai': self.word_stack_argument_layout(typ,call_abi,abi)
                            self.zero(typ)
                        self.variadic_argument_types[inst] = types
                        self.variadic_ir_used = True
                    self.check_nofpclass_type(inst.type,prefix)
                    for index,(operand,parameter) in enumerate(zip(operands,parameters)):
                        self.check_nofpclass_type(operand.type,parameter)
                        attribute = abi_attribute(parameter)
                        if attribute:
                            if attribute.swift & {'swiftasync','swifterror'} and str(operand.type)!='ptr':
                                raise LLVMError('Swift async and error arguments require default-space pointers')
                            if signature[3] and (attribute.kind in FIXED_ARITY_ABI_ATTRIBUTES or attribute.swift):
                                raise LLVMError('unsupported ABI attribute on variadic call')
                            if attribute[1] is not None: self.abi_type(attribute)
                            if attribute[0]=='inalloca': self.inalloca_calls[inst] = index,attribute
                            if 'swifterror' in attribute.swift: self.swift_error_arguments[inst] = index
                    if bundles and callee_name!='llvm.assume':
                        if signature[3] or kind is not None:
                            raise LLVMError('preallocated operand bundles require an ordinary fixed-arity call')
                        self.check_preallocated_bundle(inst,signature)
                    if '!callees' in tags:
                        if callee.value_kind.name=='function':
                            raise LLVMError('!callees is supported only on indirect calls')
                        self.callee_constraints[inst] = self.callee_constraint(inst)
                    if not direct:
                        self.indirect_calls[inst] = signature
                        if str(inst.type)!='void': self.zero(inst.type)
                        continue
                    definition = self.functions.get(callee_name)
                    if definition.is_declaration and definition.linkage.name!='external':
                        raise LLVMError('unsupported external function declaration linkage')
                    declaration = self.function_header(definition)
                    declaration = declaration[:callee_span(declaration)[0]]
                    if convention!=calling_convention(declaration): raise LLVMError('call/definition calling convention mismatch')
                    if definition.name.startswith('llvm.'):
                        attributes = self.function_header(definition)
                        if re.search(r'\b(?:byref|inalloca|nest|preallocated|swiftself|swiftasync|swifterror)\b',
                                     syntax_text(attributes)+' '+call_attributes):
                            raise LLVMError('unsupported ABI attributes on intrinsics')
                        if kind not in NOFPCLASS_INTRINSICS:
                            attributes += ' '+prefix+' '+' '.join(parameters)
                        if 'nofpclass' in attributes and re.search(r'\bnofpclass\b',syntax_text(attributes)):
                            raise LLVMError('nofpclass on intrinsics is unsupported')
                        if kind is None:
                            raise LLVMError(f'unsupported intrinsic: @{callee_name}')
                        if kind=='preallocated':
                            self.check_preallocated_intrinsic(inst,definition,operands,signature)
                        if kind=='swift_async_context':
                            if str(inst.type)!='ptr' or signature[1:]!=((),'ccc',False,()):
                                raise LLVMError('swift.async.context.addr requires its standard ccc signature')
                            self.swift_async_context_calls.setdefault(function,[]).append(inst)
                        if kind=='eh_typeid': self.exceptions_used = True
                        if kind=='ptrmask':
                            if not self.virtual_pointers:
                                raise LLVMError("llvm.ptrmask requires pointer_model='virtual'")
                            mask = operands[1].type
                            mask_type = self.vector_elements(mask)[0] if mask.is_vector else mask
                            if integer_width(mask_type)!=self.pointer_index_width:
                                raise LLVMError('llvm.ptrmask mask width must match the pointer index width')
                        if kind=='load_relative': integer_width(operands[1].type)
                        if kind in ('type_test','type_checked_load'):
                            _,canonical_parameters,_ = call_parts(inst,text=self.metadata_texts[inst])
                            self.type_checks[inst] = canonical_parameters[-1].removeprefix('metadata ')
                        if kind=='va_list':
                            if any(abi_attribute(parameter) for parameter in parameters):
                                raise LLVMError('unsupported ABI attribute on va_list intrinsic')
                            for pointer in operands[:-1]: self.check_va_list(pointer,va_list_abi)
                            if callee.name=='llvm.va_start.p0':
                                if not function.global_value_type.is_function_vararg:
                                    raise LLVMError('va_start requires a variadic function')
                                if va_list_abi!='portable': self.abi_va_start_functions.add(key)
                        if kind=='terminate':
                            self.terminators_used.add(callee_name)
                            if callee_name=='llvm.ubsantrap':
                                if str(operands[0].type)!='i8' or operands[0].value_kind.name!='constant_int':
                                    raise LLVMError('ubsantrap requires a constant i8 failure code')
                                self.ubsantrap_codes.add(operands[0].get_constant_value())
                        if kind in ('copy','noop','prefetch'): self.passthrough_intrinsics.add(callee_name)
                        if callee_name.startswith('llvm.ssa.copy.'):
                            typ = inst.type
                            signature_type = definition.global_value_type
                            if (not definition.is_declaration or str(typ)=='void' or signature_type.is_function_vararg or
                                    signature_type.get_function_return()!=typ or
                                    tuple(signature_type.get_function_parameters())!=(typ,) or
                                    tuple(value.type for value in operands[:-1])!=(typ,)):
                                raise LLVMError('ssa.copy requires one operand matching its result type')
                            self.zero(typ)
                        if callee_name.startswith('llvm.clmul.'):
                            typ = overloaded_type(callee_name.rsplit('.',1)[1])
                            signature_type = definition.global_value_type
                            if (not definition.is_declaration or signature_type.is_function_vararg or
                                    str(inst.type)!=typ or str(signature_type.get_function_return())!=typ or
                                    tuple(map(str,signature_type.get_function_parameters()))!=(typ,typ) or
                                    tuple(str(value.type) for value in operands[:-1])!=(typ,typ)):
                                raise LLVMError('clmul requires matching integer operand and result types')
                        if kind=='fp_rounding_state':
                            self.check_fp_rounding_state(inst,definition,operands,signature)
                        if kind=='constrained_arithmetic':
                            self.check_constrained_arithmetic(inst,definition,operands,function,parameters,instruction_map)
                            self.floating_bit_intrinsics.add(definition.name)
                        if kind in ('constrained_compare','constrained_fpext'):
                            self.check_constrained_compare_extend(
                                inst,definition,operands,function,parameters,kind,instruction_map,
                                result_attributes=prefix+' '+declaration,result_uses=result_use_map)
                            self.floating_bit_intrinsics.add(definition.name)
                        if kind=='float_fptrunc_round':
                            self.check_fptrunc_round(inst,definition,operands,parameters,function)
                            self.floating_bit_intrinsics.add(definition.name)
                        if kind=='float_half_conversion':
                            self.check_half_conversion(inst,definition,operands,parameters,function)
                            self.floating_bit_intrinsics.add(definition.name)
                        if kind in ('constrained_round','constrained_integer_round'):
                            self.check_constrained_rounding(
                                inst,definition,operands,function,parameters,kind,instruction_map,
                                result_attributes=prefix+' '+declaration,result_uses=result_use_map)
                            self.floating_bit_intrinsics.add(definition.name)
                        if kind in ('constrained_cast','constrained_fptrunc'):
                            self.check_constrained_cast(inst,definition,operands,parameters,function,instruction_map)
                            input_mode = self.float_conversion_modes.get(inst,('ieee','ieee'))[1]
                            if kind=='constrained_cast' and self.virtual_pointers and input_mode=='dynamic':
                                self.float_cast_demanded_lanes[inst] = self.demanded_result_lanes(inst,result_use_map())
                            self.floating_bit_intrinsics.add(definition.name)
                        if kind in ('constrained_minmax','constrained_ldexp'):
                            self.check_constrained_minmax_ldexp(inst,definition,operands,function,parameters,kind)
                            self.floating_bit_intrinsics.add(definition.name)
                        if kind in ('float_powi','constrained_powi'):
                            self.check_powi(inst,definition,operands,parameters,function,kind=='constrained_powi',
                                            instruction_map)
                            self.floating_bit_intrinsics.add(definition.name)
                        if kind in ('float_bits','float_minmax','float_saturating','float_round','float_integer_round',
                                    'float_sqrt','float_fma','float_ldexp','float_frexp','float_reduce','float_canonicalize'):
                            with_exponent = kind in ('float_ldexp','float_frexp')
                            overload = definition.name.rsplit('.',2)[-2 if with_exponent else -1]
                            floating = overloaded_type(overload)
                            classify = definition.name.startswith('llvm.is.fpclass.')
                            binary = kind=='float_minmax' or '.copysign.' in definition.name
                            arity = 3 if kind=='float_fma' else 1+int(binary)
                            expected = (floating,'i32') if classify else (floating,)*arity
                            expected_result = floating
                            if classify:
                                expected_result = overloaded_type(re.sub(r'(?:bf16|ppcf128|f\d+)$','i1',overload))
                            if kind=='float_reduce':
                                expected_result = overloaded_type(re.sub(rf'^{VECTOR_OVERLOAD}','',overload))
                                if definition.name.split('.')[3] in ('fadd','fmul'):
                                    expected = expected_result,floating
                            if with_exponent:
                                exponent_type = overloaded_type(definition.name.rsplit('.',1)[-1])
                                if kind=='float_ldexp':
                                    expected = floating,exponent_type
                                else:
                                    expected_result = f'{{ {floating}, {exponent_type} }}'
                            if kind in ('float_saturating','float_integer_round'):
                                target = definition.name.rsplit('.',2)[1]
                                if target.partition('i')[0]!=re.sub(r'(?:bf16|f\d+)$','',overload):
                                    raise LLVMError('float-to-integer intrinsics require matching lane counts')
                                expected_result = overloaded_type(target)
                            typ = definition.global_value_type
                            if (str(inst.type)!=expected_result or typ.is_function_vararg or
                                    tuple(map(str,typ.get_function_parameters()))!=expected or
                                    tuple(str(x.type) for x in operands[:-1])!=expected):
                                raise LLVMError('floating intrinsics require their standard signatures')
                            if classify and (operands[1].value_kind.name!='constant_int' or
                                             operands[1].get_constant_value()>1023):
                                raise LLVMError('is.fpclass requires a constant i32 class mask between 0 and 1023')
                            if kind=='float_bits':
                                bits_type = operands[0].type
                                element = self.vector_elements(bits_type)[0] if bits_type.is_vector else bits_type
                                if str(element) in EXTENDED_FLOAT_TYPES: self.floating_bits_used = True
                            attributes = ' '.join(parameters)+' '+self.function_header(definition)
                            if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
                                raise LLVMError('unsupported ABI attribute on floating bit intrinsic')
                            if kind in ('float_minmax','float_saturating','float_round','float_integer_round',
                                        'float_sqrt','float_fma','float_ldexp','float_frexp','float_reduce','float_canonicalize'):
                                operation = {'float_minmax':'floating min/max',
                                             'float_saturating':'saturating float-to-integer casts',
                                             'float_round':'floating rounding',
                                             'float_integer_round':'floating-to-integer rounding',
                                             'float_sqrt':'floating square root',
                                             'float_fma':'floating fused multiply-add',
                                             'float_ldexp':'floating exponent scaling',
                                             'float_frexp':'floating exponent decomposition',
                                             'float_reduce':'floating reductions',
                                             'float_canonicalize':'floating canonicalization'}[kind]
                                if any(re.search(r'\bstrictfp\b',mask_strings(attr.decode())) for attr in inst.attributes):
                                    raise LLVMError(f'strictfp {operation} is unsupported')
                            if kind in ('float_minmax','float_fma','float_ldexp','float_reduce','float_canonicalize'):
                                value_type = operands[-2].type if kind=='float_reduce' else inst.type
                                modes = self.floating_denormal_modes(
                                    function,value_type,operation,allow_half=True,
                                    x86_runtime=kind in ('float_minmax','float_fma','float_reduce'),
                                    allow_bfloat=True,allow_quad=True,allow_x87=True,
                                    allow_double_double=kind in ('float_minmax','float_reduce'))
                                if modes[0]=='dynamic':
                                    raise LLVMError(f'dynamic output denormal mode is unsupported for {operation}')
                                mode_table = {'float_minmax':self.float_minmax_modes,
                                              'float_fma':self.float_fma_modes,
                                              'float_ldexp':self.float_arithmetic_modes,
                                              'float_reduce':self.float_arithmetic_modes,
                                              'float_canonicalize':self.float_arithmetic_modes}[kind]
                                mode_table[inst] = modes
                            if kind in ('float_saturating','float_integer_round'):
                                self.floating_environment(function,operation)
                                self.floating_type(operands[0].type,operation,allow_half=True,allow_bfloat=True,
                                                   allow_quad=True,allow_x87=True)
                                target = self.vector_elements(inst.type)[0] if inst.type.is_vector else inst.type
                                integer_width(target)
                            if kind=='float_round':
                                input_mode = self.floating_denormal_modes(
                                    function,inst.type,operation,allow_half=True,x86_runtime=True,allow_bfloat=True,
                                    allow_quad=True,allow_x87=True)[1]
                                self.float_rounding[inst] = definition.name.split('.')[1],input_mode,(0,0,0,0),None
                            if kind=='float_integer_round':
                                policy = 'round' if definition.name.split('.')[1] in ('lround','llround') else 'roundeven'
                                self.float_rounding[inst] = policy,'ieee',(0,0,0,0),None
                            if kind=='float_sqrt':
                                self.float_sqrt_modes[inst] = self.floating_denormal_modes(
                                    function,inst.type,operation,allow_half=True,x86_runtime=True,allow_bfloat=True,
                                    allow_quad=True,allow_x87=True)[1]
                            if kind=='float_frexp':
                                self.float_frexp_modes[inst] = self.floating_denormal_modes(
                                    function,operands[0].type,operation,allow_half=True,allow_bfloat=True,
                                    allow_quad=True,allow_x87=True)[1]
                            self.floating_bit_intrinsics.add(definition.name)
                        if kind=='invariant':
                            start = definition.name=='llvm.invariant.start.p0'
                            expected = ('i64','ptr') if start else ('ptr','i64','ptr')
                            typ = definition.global_value_type
                            if (str(inst.type)!=('ptr' if start else 'void') or typ.is_function_vararg or
                                    tuple(map(str,typ.get_function_parameters()))!=expected or
                                    tuple(str(x.type) for x in operands[:-1])!=expected):
                                raise LLVMError('invariant markers require their standard default-space signatures')
                            size = operands[0 if start else 1]
                            if size.value_kind.name!='constant_int': raise LLVMError('invariant sizes must be constant i64 values or -1')
                            if not start:
                                region = invariant_starts.get(operands[0])
                                if region is None: raise LLVMError('invariant.end requires a direct matching invariant.start')
                                if size!=region[0] or operands[2]!=region[1]:
                                    raise LLVMError('invariant.end requires the same size and pointer operand as invariant.start')
                            descriptor = prefix if start else parameters[0]
                            if re.search(r'\b(?:nonnull|align|dereferenceable(?:_or_null)?)\b',syntax_text(descriptor)):
                                raise LLVMError('invariant descriptors support only noundef contracts')
                            attributes = ' '.join(parameters)+' '+self.function_header(definition)
                            if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
                                raise LLVMError('unsupported ABI attribute on invariant marker')
                            self.invariant_intrinsics.add(definition.name)
                            (self.invariant_regions if start else self.invariant_ends).add(inst)
                        if kind=='noalias_scope':
                            typ = definition.global_value_type
                            if (str(inst.type)!='void' or typ.is_function_vararg or
                                    tuple(map(str,typ.get_function_parameters()))!=('metadata',) or len(parameters)!=1):
                                raise LLVMError('noalias.scope.decl requires void (metadata)')
                        if kind=='annotation':
                            integer = definition.name.startswith('llvm.annotation.')
                            variable = definition.name.startswith('llvm.var.annotation.')
                            value_type = str(operands[0].type)
                            if integer: integer_width(operands[0].type)
                            elif value_type!='ptr': raise LLVMError('annotations require default-space pointers')
                            expected = (value_type,'ptr','ptr','i32')+(() if integer else ('ptr',))
                            typ = definition.global_value_type
                            if (str(inst.type)!=('void' if variable else value_type) or typ.is_function_vararg or
                                    tuple(map(str,typ.get_function_parameters()))!=expected or
                                    tuple(str(x.type) for x in operands[:-1])!=expected):
                                raise LLVMError('annotations require their standard scalar/pointer signatures')
                            attributes = ' '.join(parameters)+' '+self.function_header(definition)
                            if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
                                raise LLVMError('unsupported ABI attribute on annotation intrinsic')
                            self.annotation_intrinsics.add(definition.name)
                        if kind=='check_control':
                            expected = {'llvm.allow.runtime.check':('metadata',),
                                        'llvm.allow.ubsan.check':('i8',),
                                        'llvm.experimental.widenable.condition':()}[definition.name]
                            typ = definition.global_value_type
                            if (str(inst.type)!='i1' or str(typ.get_function_return())!='i1' or
                                    typ.is_function_vararg or tuple(map(str,typ.get_function_parameters()))!=expected or
                                    len(parameters)!=len(expected) or len(operands)!=len(expected)+1):
                                raise LLVMError('check-control intrinsics require their standard i1 signatures')
                            self.check_control_intrinsics.add(definition.name)
                            if definition.name=='llvm.allow.runtime.check':
                                self.runtime_check_kinds.add(str(operands[0]))
                            if definition.name=='llvm.allow.ubsan.check':
                                if operands[0].value_kind.name!='constant_int':
                                    raise LLVMError('allow.ubsan.check requires a constant i8 kind')
                                self.ubsan_check_kinds.add(operands[0].get_constant_value())
                        if definition.name=='llvm.fake.use':
                            typ = definition.global_value_type
                            if (str(inst.type)!='void' or str(typ.get_function_return())!='void' or
                                    not typ.is_function_vararg or tuple(typ.get_function_parameters()) or
                                    len(parameters)!=1 or len(operands)!=2):
                                raise LLVMError('fake.use requires void (...) and exactly one operand')
                            # Validate even unused or poison operands before
                            # optional LLVM normalization can erase their use.
                            self.zero(operands[0].type)
                        if definition.name=='llvm.reloc.none':
                            if (str(definition.global_value_type)!='void (metadata)' or str(inst.type)!='void' or
                                    len(operands)!=2 or str(operands[0].type)!='metadata'):
                                raise LLVMError('reloc.none requires void (metadata) and one symbol argument')
                            self.linker_relocation_symbols.add(str(operands[0])[2:-1])
                        if kind=='constant_query':
                            value = operands[0]
                            self.zero(value.type)
                            # Inspect IR constants, never invocation values or
                            # our synthetic numeric allocation addresses. Quoted
                            # byte strings can contain @ without a relocation.
                            spelling = str(value)
                            manifest = value.is_constant and '@' not in mask_strings(spelling)
                            if manifest and llvm.llvm_version_info>=(21,):
                                # LLVM 21 excludes undef and poison, including inside aggregates.
                                manifest = not re.search(r'\b(?:undef|poison)\b',syntax_text(spelling))
                            self.constant_queries[inst] = int(manifest)
                            self.constant_query_intrinsics.add(definition.name)
                        if kind=='threadlocal':
                            value = operands[0]
                            if value.value_kind.name!='global_variable' or self.symbol_key(value) not in self.thread_local_models:
                                raise LLVMError('threadlocal.address requires a defined thread-local global')
                        if kind=='prefetch':
                            for operand,maximum in zip(operands[1:4],(1,3,1)):
                                if (str(operand.type)!='i32' or operand.value_kind.name!='constant_int' or
                                        operand.get_constant_value()>maximum):
                                    raise LLVMError('prefetch requires constant i32 read/write, locality and cache hints')
                        if kind=='masked_memory': self.check_masked_memory(inst,callee_name,operands,definition)
                        if kind=='histogram':
                            self.check_histogram(inst,operands,definition)
                            self.histogram_intrinsics.add(callee_name)
                        if kind in ('vector_search','vp_search'):
                            self.check_vector_search(inst,callee_name,operands)
                            self.vector_search_intrinsics.add(callee_name)
                            if kind=='vp_search': self.vp_intrinsics.add(callee_name)
                        if kind=='partial_reduction':
                            self.check_partial_reduction(inst,definition,operands,function)
                            self.partial_reduction_intrinsics.add(callee_name)
                        if kind=='vscale':
                            width = integer_width(inst.type)
                            if operands[:-1] or definition.name!=f'llvm.vscale.i{width}':
                                raise LLVMError('llvm.vscale requires its standard scalar signature')
                            minimum,maximum = self.vector_scale_bounds(function)
                            if minimum!=maximum:
                                raise LLVMError('llvm.vscale requires an exact vscale_range')
                            self.vscale_calls[inst] = minimum
                        if kind=='vector_length':
                            self.check_vector_length(inst,operands,function,callee_name)
                        if kind in ('matrix','float_matrix'):
                            self.check_matrix(inst,definition,operands,function,parameters)
                            self.matrix_intrinsics.add(callee_name)
                        if kind=='matrix_memory':
                            self.check_matrix_memory(inst,callee_name,operands,definition)
                            self.matrix_intrinsics.add(callee_name)
                        if kind=='vp_memory':
                            self.check_vp_memory(inst,callee_name,operands,definition)
                            self.vp_intrinsics.add(callee_name.replace(VP_FAULT_FIRST_COMPAT,VP_FAULT_FIRST,1))
                        if kind=='vp':
                            self.check_vp(inst,callee_name,operands)
                            self.vp_intrinsics.add(callee_name)
                        if kind=='vp_float':
                            self.check_vp_float(inst,definition,operands,function,parameters,instruction_map)
                            self.vp_intrinsics.add(callee_name)
                        if kind=='vp_structure':
                            self.check_vp_structure(inst,definition,operands,parameters)
                            self.vp_intrinsics.add(callee_name)
                            self.vector_structure_intrinsics.add(callee_name)
                        if kind in ('vector_shape','stepvector','active_mask'):
                            self.check_vector_structure(inst,callee_name,operands)
                            self.vector_structure_intrinsics.add(vector_wiring_name(callee_name))
                        if kind=='dependence_mask':
                            self.check_dependence_mask(inst,definition,operands)
                            self.vector_structure_intrinsics.add(callee_name.replace('llvm.fontcircuit.','llvm.',1))
                        if kind=='fixed':
                            scale = operands[2]
                            typ = operands[0].type
                            width = integer_width(self.vector_elements(typ)[0] if typ.is_vector else typ)
                            maximum = width-int(callee_name.startswith('llvm.s'))
                            if (str(scale.type)!='i32' or scale.value_kind.name!='constant_int' or
                                    scale.get_constant_value()>maximum):
                                raise LLVMError('fixed-point scale must be a constant i32 within the operand width')
                            self.fixed_point_used = True
                        if kind=='objectsize' and any(x.value_kind.name!='constant_int' or str(x.type)!='i1' for x in operands[1:4]):
                            raise LLVMError('objectsize flags must be constant i1 values')
                        if kind=='pattern_memory':
                            self.check_pattern_memory(inst,operands,definition,parameters)
                        if kind=='memory': integer_width(operands[2].type)
                        if kind in ('memory','pattern_memory'):
                            volatile = operands[-2]
                            if str(volatile.type)!='i1' or volatile.value_kind.name!='constant_int':
                                raise LLVMError('memory intrinsics require a constant i1 volatile flag')
                        if kind=='atomic_memory':
                            self.check_atomic_memory(inst,callee_name,operands,definition)
                            self.atomic_memory_intrinsics.add(callee_name)
                            self.atomic_memory_used = True
                        if kind=='atomic_vector_rmw':
                            self.check_vector_atomic_rmw_call(inst,definition,operands,function)
                        if kind=='lifetime':
                            if inst.opcode!='call': raise LLVMError('lifetime markers require ordinary calls')
                            self.check_lifetime(definition,operands,instruction_map,static_allocas)
                    elif definition.is_declaration and callee_name in LIBRARY_SIGNATURES:
                        self.check_library_call(inst,definition)
                    else:
                        if self.function_signature(definition)!=signature:
                            raise LLVMError('call/definition signature mismatch')
                        self.check_function(self.functions[callee_name])
                if str(inst.type)!='void' and inst not in self.preallocated_setups: self.zero(inst.type)
        if self.noalias_scope_declarations: self.check_scope_dominance(blocks)
        self.checking_functions.remove(key)

    def check_inline_asm(self, inst, operands, entry):
        callee = operands[-1]
        if callee.value_kind.name!='inline_asm':
            raise LLVMError('callbr requires inline asm goto')
        result_type = str(inst.type)
        if inst.type.is_struct:
            result_type = result_type.rsplit(' = type ',1)[0]
            output_types = list(inst.type.elements)
            if not output_types:
                raise LLVMError('inline asm does not support empty structure results')
        else:
            output_types = [] if result_type=='void' else [inst.type]
        register_widths = {'i8':8,'i16':16,'i32':32,'i64':64}
        if any(str(typ) not in register_widths for typ in output_types):
            raise LLVMError('inline asm results require integer register-width types')
        output_widths = tuple(register_widths[str(typ)] for typ in output_types)
        rendered = str(callee)
        # The supported operations use neither the stack nor the unwind mechanism.
        literal = re.fullmatch(r'ptr asm(?: sideeffect)?(?: alignstack)?(?P<intel> inteldialect)?(?: unwind)? '
                               r'"(?P<template>(?:[^"\\]|\\.)*)", "(?P<constraints>(?:[^"\\]|\\.)*)"',rendered)
        if not literal:
            raise LLVMError('unsupported inline asm dialect or modifier')
        text = rhs_text(inst)
        opcode = r'(?:(?:tail|notail) )?call' if inst.opcode=='call' else inst.opcode
        prefix = re.match(opcode+r' (?:ccc )?(noundef )?'+
                          re.escape(result_type+' '+rendered[len('ptr '):]),text)
        if not prefix:
            raise LLVMError('unsupported inline asm calling convention or attributes')
        argument_text = text[prefix.end():]
        end = r'(?=$|,\s*!)' if inst.opcode=='call' else r'\s+to label\b'
        arguments = re.match(r'\((.*?)\)(?: #\d+)?'+end,mask_strings(argument_text),re.S)
        attributes = ' '.join(attribute.decode() for attribute in inst.attributes)
        if (not arguments or metadata_tags(inst)-{'!srcloc','!dbg','!prof','!llvm.loop'} or
                re.search(r'\b(?:noreturn|returns_twice)\b',attributes)):
            raise LLVMError('unsupported inline asm call syntax or metadata')
        if inst.opcode=='callbr':
            first_label = next(i for i,operand in enumerate(operands[:-1]) if operand.value_kind.name=='basic_block')
            inputs,labels = operands[:first_label],operands[first_label:-1]
        elif inst.opcode=='invoke':
            inputs,labels = operands[:-3],operands[-3:-2]
        else:
            inputs,labels = operands[:-1],(None,)
        if entry in labels:
            raise LLVMError('branches to entry are unsupported')
        if len(set(labels[1:]))>self.limits.max_indirect_targets:
            raise ResourceLimit(f'max_indirect_targets={self.limits.max_indirect_targets} exceeded')
        start,stop = arguments.span(1)
        parameter_text = argument_text[start:stop]
        parameters = split_top(parameter_text) if parameter_text.strip() else []
        if len(parameters)!=len(inputs):
            raise LLVMError('unsupported inline asm argument syntax')
        widths,constants,noundef = [],[],[]
        for i,(parameter,operand) in enumerate(zip(parameters,inputs)):
            match = re.fullmatch(r'i(8|16|32|64)(?:\s+(noundef))?(?:\s+(?:-?\d+|poison|undef))?',
                                 syntax_text(parameter).strip())
            if not match:
                raise LLVMError('inline asm requires integer register-width arguments with optional noundef')
            width = int(match[1])
            widths.append(width)
            if match[2]: noundef.append(i)
            value = None
            if operand.value_kind.name=='constant_int':
                value = operand.get_constant_value()
                if value & (1<<(width-1)): value -= 1<<width
            constants.append(value)
        target = llvm.get_triple_parts(self.module.triple or llvm.get_default_triple())
        try:
            template,constraints = (self.llvm_bytes(group).decode('ascii')
                                    for group in literal.group('template','constraints'))
            decoded = inline_asm.decode(template,constraints,widths,constants,len(labels)-1,
                                        arch=target.Arch,output_widths=output_widths,intel=bool(literal['intel']))
        except ValueError as error:
            raise LLVMError(str(error)) from None
        self.inline_assembly[inst] = inputs,labels,tuple(noundef),bool(prefix[1]),decoded

    def lower_inline_asm(self, inst, env, active):
        inputs,labels,noundef,noundef_result,template = self.inline_assembly[inst]
        arguments = [self.operand(operand,env) for operand in inputs]
        self.lowered += len(template.steps)
        if self.lowered>self.limits.max_lowered_instructions:
            raise ResourceLimit('max_lowered_instructions exceeded')
        c = self.c
        # Untied outputs have unspecified entry bits. As for LLVM undef, pick zero.
        values = [Scalar(c.const(0,width)) if tied is None else arguments[tied]
                  for width,tied in zip(template.output_widths,template.tied_inputs)] + arguments
        output_count = len(template.output_widths)
        aggregate = inst.type.is_struct
        invalid = c.nonzero(Value(tuple(arguments[i].poison for i in noundef)))
        self.flag('trap.undefined_behavior',invalid,active)
        remaining = c.NOT(invalid)
        result = self.zero(inst.type,1) if output_count else None
        edges = []

        def successor(label, predicate):
            nonlocal result
            if output_count:
                value = tuple(values[:output_count]) if aggregate else values[0]
                if noundef_result:
                    poison = self.any_poison(value)
                    self.flag('trap.undefined_behavior',poison,c.AND(active,predicate))
                    predicate = c.AND(predicate,c.NOT(poison))
                result = self.mux(predicate,value,result)
            edges.append((label,predicate))

        for step in template.steps:
            if remaining==0: break
            if isinstance(step,inline_asm.RegisterOperation):
                dest = values[step.destination]
                source = (Scalar(c.const(step.source_immediate,step.width)) if step.source_register is None
                          else values[step.source_register])
                value,updated_flags = inline_asm.register_operation(c,step.operation,self.resize(dest.value,step.width),
                                                                   self.resize(source.value,step.width))
                if updated_flags is None:
                    origins = source.origins if step.operation in ('mov','not') else ()
                    values[step.destination] = Scalar(self.resize(value,dest.value.width),source.poison,origins=origins)
                else:
                    flags = updated_flags
                    zero = step.operation=='zero'
                    poison = 0 if zero else c.OR(dest.poison,source.poison)
                    if step.writes_output:
                        origins = () if zero else self.merge_origins(dest.origins,source.origins)
                        values[step.destination] = Scalar(self.resize(value,dest.value.width),poison,origins=origins)
            else:
                tested_poison = 0
                if isinstance(step,inline_asm.RegisterJump):
                    register = values[step.register]
                    tested_poison = register.poison
                    taken = (c.nonzero(self.resize(register.value,step.width)) if step.bit is None
                             else register.value.bits[step.bit])
                    if not step.nonzero: taken = c.NOT(taken)
                elif step.condition is not None:
                    tested_poison = poison
                    taken = flags[step.condition//2]
                    if step.condition%2: taken = c.NOT(taken)
                else:
                    taken = 1
                if tested_poison!=0:
                    self.flag('trap.undefined_behavior',tested_poison,c.AND(active,remaining))
                    remaining = c.AND(remaining,c.NOT(tested_poison))
                successor(labels[step.destination+1],c.AND(remaining,taken))
                remaining = c.AND(remaining,c.NOT(taken))
        successor(labels[0],remaining)
        completed = c.nonzero(Value(tuple(predicate for _,predicate in edges)))
        self.halted = c.OR(self.halted,c.AND(active,c.NOT(completed)))
        return result,edges

    def check_lifetime(self, definition, operands, instructions, static_allocas):
        name = definition.name
        sizeless = len(operands)==2
        expected = 'void (ptr)' if sizeless else 'void (i64, ptr)'
        if (not definition.is_declaration or str(definition.global_value_type)!=expected or
                len(operands) not in (2,3) or str(operands[-2].type)!='ptr'):
            raise LLVMError('lifetime marker has an unsupported signature')
        pointer = operands[-2]
        if sizeless:
            if pointer.value_kind.name=='poison_value': return
            root = instructions.get(pointer)
            if root is None or root.opcode!='alloca':
                raise LLVMError('one-argument lifetime markers require a local alloca or poison')
            self.sizeless_lifetime_allocas.add(root)
        else:
            root = self.lifetime_root(pointer,instructions)
            if root is None: raise LLVMError('lifetime markers require a local alloca base (or all-zero GEP)')
            size = operands[0]
            count = next(root.operands)
            lifetime_sizes = {(1<<64)-1}
            stride = self.allocation_stride(root)
            if not stride:
                lifetime_sizes.add(0)
            elif count.value_kind.name=='constant_int':
                lifetime_sizes.add(stride*count.get_constant_value())
            if size.value_kind.name!='constant_int' or size.get_constant_value() not in lifetime_sizes:
                raise LLVMError('lifetime markers require the complete allocation size or -1')
        if root not in static_allocas: self.dynamic_lifetime_used = True
        if '.start.' in name: self.lifetime_allocas.add(root)

    def lifetime_root(self, value, instructions):
        while (inst := instructions.get(value)) is not None:
            if inst.opcode=='alloca': return inst
            if inst.opcode!='getelementptr': return None
            operands = list(inst.operands)
            if not all(x.value_kind.name=='constant_int' and x.get_constant_value()==0 for x in operands[1:]): return None
            value = operands[0]
        return None

    def check_vector_atomic_rmw_call(self, inst, definition, operands, function):
        operation,overload = VECTOR_ATOMIC_RMW.fullmatch(definition.name).groups()
        vector = overloaded_type(overload)
        signature = definition.global_value_type
        expected = ('ptr',vector,'i32','i64','i1','i1')
        prefix,_,bundles = call_parts(inst)
        if (inst.opcode!='call' or not rhs_text(inst).startswith('call ') or
                not definition.is_declaration or signature.is_function_vararg or
                str(inst.type)!=vector or str(signature.get_function_return())!=vector or
                tuple(map(str,signature.get_function_parameters()))!=expected or
                tuple(str(operand.type) for operand in operands[:-1])!=expected or
                operation not in ATOMIC_RMW-ATOMIC_FLOAT_RMW or
                bundles or calling_convention(prefix)!='ccc' or
                calling_convention(self.function_header(definition))!='ccc' or
                any(definition.attributes) or any(inst.attributes)):
            raise LLVMError('invalid vector atomicrmw compatibility call')
        controls = operands[2:-1]
        if any(value.value_kind.name!='constant_int' for value in controls):
            raise LLVMError('vector atomicrmw controls require integer constants')
        order,alignment,elementwise,_ = (value.get_constant_value() for value in controls)
        if order>=len(ATOMIC_RMW_ORDERINGS) or alignment>1<<32:
            raise LLVMError('invalid vector atomicrmw ordering or alignment')
        self.check_atomic(inst,operands[:2],function,
                          rmw=(operation,ATOMIC_RMW_ORDERINGS[order],alignment,bool(elementwise)))

    def check_atomic(self, inst, operands, function, *, rmw=None):
        text = rhs_text(inst)
        opcode = 'atomicrmw' if rmw is not None else inst.opcode
        scope = re.search(r'\bsyncscope\(',mask_strings(text))
        if scope:
            value = re.match(r'syncscope\("((?:[^"\\]|\\.)*)"\)',text[scope.start():])
            if value is None or self.llvm_bytes(value[1])!=b'singlethread':
                raise LLVMError('only default and singlethread atomic scopes are supported')
        self.atomic_memory_used = True
        if opcode=='fence': return
        alignment = re.search(r'\balign (\d+)',syntax_text(text))
        alignment = int(alignment[1]) if alignment else None
        operation = None
        elementwise = False
        if opcode=='atomicrmw':
            if rmw is None:
                modifiers = re.match(r'atomicrmw (?:volatile )?(elementwise )?(\w+)',text)
                elementwise,operation = bool(modifiers[1]),modifiers[2]
                seq_cst = bool(re.search(r'\bseq_cst(?=,\s+align\b)',syntax_text(text)))
            else:
                operation,order,alignment,elementwise = rmw
                seq_cst = order=='seq_cst'
            tags = metadata_tags(inst)
            if ATOMIC_ELEMENTWISE_METADATA in tags:
                if elementwise or self.metadata_values(inst,ATOMIC_ELEMENTWISE_METADATA):
                    raise LLVMError('invalid elementwise atomic metadata')
                elementwise = True
            if elementwise:
                if seq_cst:
                    raise LLVMError('elementwise atomicrmw cannot use seq_cst ordering')
                self.elementwise_atomic_rmws.add(inst)
            if ATOMIC_EXTREMA_METADATA in tags:
                fields = self.metadata_values(inst,ATOMIC_EXTREMA_METADATA)
                exact = next((name for name in ATOMIC_EXTREMA_COMPAT if fields==[f'!"{name}"']),None)
                if ATOMIC_EXTREMA_COMPAT.get(exact)!=operation:
                    raise LLVMError('invalid atomic extrema metadata')
                operation = exact
            if operation not in ATOMIC_RMW: raise LLVMError('unsupported atomicrmw operation: '+operation)
            self.atomic_rmw_operations[inst] = operation
        typ = inst.type if opcode=='load' else operands[0].type if opcode=='store' else operands[1].type
        if elementwise and typ.type_kind.name!='vector':
            raise LLVMError('elementwise atomicrmw requires a fixed vector')
        if typ.is_vector:
            if typ.type_kind.name!='vector':
                raise LLVMError('atomic vectors must have a fixed lane count')
            if opcode=='cmpxchg':
                raise LLVMError('atomic compare-exchange requires a scalar type')
            lanes = self.vector_elements(typ)
            if opcode=='atomicrmw' and operation not in ATOMIC_FLOAT_RMW:
                self.atomic_vector_rmws.add(inst)
                if operation=='xchg':
                    if not elementwise: raise LLVMError('atomic vector exchange requires elementwise atomicrmw')
                else:
                    integer_width(lanes[0])
            lane_width = self.pointer_width if lanes[0].is_pointer else bit_width(lanes[0])
            width = len(lanes)*lane_width
        else:
            width = self.pointer_width if str(typ)=='ptr' else bit_width(typ)
        access_width = lane_width if elementwise else width
        if rmw is not None and alignment==0: alignment = width//8
        if (width<8 or width&(width-1) or access_width<8 or access_width&(access_width-1) or
                alignment is None or alignment<access_width//8 or alignment&(alignment-1)):
            raise LLVMError('atomics require natural alignment and a power-of-two value width of at least eight bits')
        if opcode=='atomicrmw': self.atomic_rmw_alignments[inst] = alignment
        if opcode in ('load','store') or typ.is_vector: self.validate_memory_type(typ)
        if operation in ATOMIC_FLOAT_RMW:
            self.check_floating_arithmetic(inst,function,'floating atomic arithmetic',allow_strictfp=True,
                                           allow_half=True,x86_runtime=True,
                                           allow_bfloat=True,allow_quad=True)
            attributes = self.function_attributes.get(function,'')
            if re.search(r'\bstrictfp\b',mask_strings(attributes)):
                if self.float_arithmetic_modes[inst][0] not in ('ieee','x86-ftz'):
                    raise LLVMError('strictfp floating atomics require IEEE output denormals')
                self.float_exception_ops.add(inst)

    def atomic_instruction(self, inst, args, active):
        """Sequential atomic effects in a fresh, closed module instance."""
        c,op = self.c,inst.opcode
        if inst in self.atomic_rmw_operations: op = 'atomicrmw'
        if op=='fence': return ()
        operands = list(inst.operands)
        typ = inst.type if op=='load' else operands[0].type if op=='store' else operands[1].type
        alignment = (self.atomic_rmw_alignments[inst] if op=='atomicrmw' else
                     int(re.search(r'\balign (\d+)',syntax_text(str(inst)))[1]))
        pointer = args[-1] if op in ('load','store') else args[0]
        if op=='store':
            self.flag('trap.unsupported_poison_atomic',self.any_poison(args[0]),active)
            return self.memory_access(pointer,typ,active,args[0],alignment)
        old = self.memory_access(pointer,typ,active,alignment=alignment)
        poison = self.any_poison(old)
        for value in args[1:] if op in ('atomicrmw','cmpxchg') else []:
            poison = c.OR(poison,self.any_poison(value))
        self.flag('trap.unsupported_poison_atomic',poison,active)
        if op=='load': return self.result_metadata(inst,old,active)
        # This subset requires writable RMW/CAS objects even on CAS failure.
        for identity in self.readonly:
            self.flag('trap.readonly_memory',c.eq(pointer.object,c.const(identity,32)),active)
        if op=='cmpxchg':
            expected,new = args[1:]
            if isinstance(old,Pointer):
                tokens = c.OR(self.stack_token(old),self.stack_token(expected))
                self.flag('trap.stack_token_as_pointer',tokens,active)
                equal = (c.eq(self.pointer_address(old),self.pointer_address(expected)) if self.virtual_pointers else
                         c.AND(c.eq(old.object,expected.object),c.eq(old.offset,expected.offset)))
            else: equal = c.eq(old.value,expected.value)
            # Choosing no spurious failures is a valid refinement of weak CAS.
            self.memory_access(pointer,typ,c.AND(active,equal),new,alignment)
            return old,Scalar(Value((equal,)))
        operation = self.atomic_rmw_operations[inst]
        new = args[1]
        if operation in ATOMIC_FLOAT_RMW:
            if inst in self.elementwise_atomic_rmws:
                new = tuple(self.atomic_floating_update(inst,operation,a,b,active) for a,b in zip(old,new))
            else:
                new = self.atomic_floating_update(inst,operation,old,new,active)
        elif operation!='xchg':
            new = (tuple(self.atomic_integer_update(operation,a,b) for a,b in zip(old,new))
                   if typ.is_vector else self.atomic_integer_update(operation,old,new))
        self.memory_access(pointer,typ,active,new,alignment)
        return old

    def atomic_floating_update(self, inst, operation, old, operand, active):
        modes = self.float_arithmetic_modes[inst]
        strict = inst in self.float_exception_ops
        exceptions = self.live(active) if strict else 0
        self.begin_loongarch_fp_operation(exceptions)
        fraction_width = self.bfloat_fraction_width(inst.type)
        if operation in ATOMIC_FLOAT_EXTREMA:
            result = self.floating_minmax(ATOMIC_FLOAT_EXTREMA[operation],(old,operand),modes,
                                          propagate_snan=strict,exceptions=exceptions,fraction_width=fraction_width)
        else:
            rounding = self.current_float_rounding('dynamic',exceptions) if strict else 'tonearest'
            result = self.floating_binary(operation,old,operand,modes,rounding=rounding,exceptions=exceptions,
                                          fraction_width=fraction_width)
        self.end_loongarch_fp_operation()
        return result

    def atomic_integer_update(self, operation, old, operand):
        c = self.c
        a,b = old.value,operand.value
        width = a.width
        if operation in ('add','sub'): value = c.add(a,b,operation=='sub')
        elif operation in ('and','or','xor','nand'):
            value = c.bitwise('and' if operation=='nand' else operation,a,b)
            if operation=='nand': value = Value(tuple(c.NOT(bit) for bit in value.bits))
        elif operation in ('max','min','umax','umin'):
            less = c.lt(a,b,not operation.startswith('u'))
            value = c.mux(less,b,a) if operation.endswith('max') else c.mux(less,a,b)
        elif operation=='uinc_wrap':
            value = c.mux(c.lt(a,b),c.add(a,c.const(1,width)),c.const(0,width))
        elif operation=='udec_wrap':
            wrap = c.OR(c.NOT(c.nonzero(a)),c.lt(b,a))
            value = c.mux(wrap,b,c.add(a,c.const(1,width),True))
        else:
            value = c.mux(c.lt(a,b),a if operation=='usub_cond' else c.const(0,width),c.add(a,b,True))
        return Scalar(value,origins=self.value_origins((old,operand)))

    def allocation_stride(self, inst):
        if inst not in self.alloca_strides:
            source = rhs_text(inst).removeprefix('alloca ').removeprefix('inalloca ').removeprefix('swifterror ')
            parts = split_top(source)
            typ = self.typed_source(parts[0])
            self.zero(typ)
            self.alloca_strides[inst] = self.abi_size(typ)
        return self.alloca_strides[inst]

    def floating_type(self, typ, operation, *, allow_half=False, allow_bfloat=False, allow_quad=False, allow_x87=False,
                      allow_double_double=False):
        element = str(self.vector_elements(typ)[0] if typ.is_vector else typ)
        extended = ((allow_bfloat and element=='bfloat') or (allow_quad and element=='fp128') or
                    (allow_x87 and element=='x86_fp80') or (allow_double_double and element=='ppc_fp128'))
        if not extended and (
                element not in FLOAT_BIT_WIDTHS or (element=='half' and not allow_half)):
            formats = (('binary16, ' if allow_half else '')+('bfloat, ' if allow_bfloat else '')+
                       ('binary32, binary64, or binary128' if allow_quad else 'binary32 or binary64'))
            raise LLVMError(f'unsupported type {element} for {operation}, expected {formats}')
        self.floating_bits_used = True
        return element

    def floating_environment(self, function, operation, *, allow_strictfp=False):
        attributes = self.function_attributes.get(function,'')
        if not allow_strictfp and re.search(r'\bstrictfp\b',mask_strings(attributes)):
            raise LLVMError(f'strictfp {operation} is unsupported')
        return attributes

    def floating_denormal_modes(self, function, typ, operation, *, result_type=None, allow_strictfp=False,
                                allow_half=False, half_payload=False, allow_dynamic_input=False, x86_runtime=False,
                                aarch64_half_input=False, allow_bfloat=False, allow_quad=False, allow_x87=False,
                                allow_double_double=False):
        attributes = self.floating_environment(function,operation,allow_strictfp=allow_strictfp)
        strings = dict(re.findall(r'"((?:[^"\\]|\\.)*)"(?:="((?:[^"\\]|\\.)*)")?',attributes))
        modern = None
        if 'denormal_fpenv' in attributes:
            native_denormals = DENORMAL_FPENV_ATTR.search(re.sub(r'"(?:[^"\\]|\\.)*"', '\0',attributes))
            if native_denormals: modern = denormal_fpenv_modes(native_denormals[1])

        def modes_for_type(typ):
            binary32 = (not (half_payload and str(typ)=='i16') and
                        self.floating_type(typ,operation,allow_half=allow_half,allow_bfloat=allow_bfloat,
                                           allow_quad=allow_quad,allow_x87=allow_x87,
                                           allow_double_double=allow_double_double)=='float')
            if modern is not None: return modern[binary32]
            mode = strings.get(DENORMAL_ATTR_NAMES[0],'ieee')
            if binary32: mode = strings.get(DENORMAL_ATTR_NAMES[1],mode)
            # LLVM lets a missing input mode inherit the output mode.
            output,_,input_ = mode.partition(',')
            output = output or 'ieee'
            return output,input_ or output

        output_mode,input_mode = modes_for_type(typ)
        if result_type is not None:
            output_mode = modes_for_type(result_type)[0]
        if (x86_runtime and self.x86_mxcsr and 'dynamic' in (output_mode,input_mode) and
                strings.get('use-soft-float')!='true'):
            levels = {'float':1,'double':2}
            endpoints = (typ,) if result_type is None else (typ,result_type)
            required = tuple(levels.get(str(self.vector_elements(endpoint)[0] if endpoint.is_vector else endpoint),0)
                             for endpoint in endpoints)
            if all(required) and self.x86_sse_level(function)>=max(required):
                if input_mode=='dynamic': input_mode = 'x86-daz'
                if output_mode=='dynamic': output_mode = 'x86-ftz'
        if (aarch64_half_input and input_mode=='dynamic' and function in self.aarch64_half_functions and
                strings.get('use-soft-float')!='true'):
            element = self.vector_elements(typ)[0] if typ.is_vector else typ
            if str(element)=='half': input_mode = 'aarch64-fz16'
        if input_mode=='dynamic' and not allow_dynamic_input:
            raise LLVMError(f'dynamic input denormal mode is unsupported for {operation}')
        return output_mode,input_mode

    def check_floating_arithmetic(self, inst, function, operation, *, allow_strictfp=False, allow_half=False,
                                  x86_runtime=False, allow_bfloat=False, allow_quad=False, allow_x87=False,
                                  allow_double_double=False):
        modes = self.floating_denormal_modes(
            function,inst.type,operation,allow_strictfp=allow_strictfp,allow_half=allow_half,x86_runtime=x86_runtime,
            allow_bfloat=allow_bfloat,allow_quad=allow_quad,allow_x87=allow_x87,allow_double_double=allow_double_double)
        if modes[0]=='dynamic':
            raise LLVMError(f'dynamic output denormal mode is unsupported for {operation}')
        self.float_arithmetic_modes[inst] = modes

    def is_binary32_extension(self, inst):
        if inst is None or inst.opcode not in ('fpext','call'): return False
        operands = list(inst.operands)
        if inst.opcode=='call' and (operands[-1].value_kind.name!='function' or
                                   intrinsic_kind(operands[-1].name)!='constrained_fpext'):
            return False
        source = operands[0].type
        element = self.vector_elements(source)[0] if source.is_vector else source
        return str(element)=='float'

    def check_floating_remainder(self, inst, operands, instruction_map, *, allow_half=False):
        divisor = operands[1]
        element = self.floating_type(divisor.type,'floating remainder',allow_half=allow_half,
                                     allow_bfloat=True,allow_quad=True,allow_x87=True)
        if element not in ('double','fp128','x86_fp80'):
            return
        if all(self.is_binary32_extension(instruction_map.get(operand)) for operand in operands[:2]):
            self.remainders_from_binary32.add(inst)
            return
        kind = divisor.value_kind.name
        if kind in ('constant_fp','constant_vector','constant_data_vector',
                    'constant_aggregate_zero','poison_value','undef_value'):
            return
        if kind=='constant_expr' and divisor.type.is_vector and self.untyped(divisor.type,str(divisor)).startswith('splat ('):
            return
        fmt = element if element=='x86_fp80' else f'binary{FLOAT_STORAGE_WIDTHS[element]}'
        raise LLVMError(f'{fmt} remainder requires literal divisors or two binary32 extensions')

    def check_powi(self, inst, definition, operands, parameters, function, constrained, instruction_map):
        parts = definition.name.split('.')
        overload = parts[-1 if constrained else -2]
        floating = overloaded_type(overload)
        exponent_type = 'i32' if constrained else parts[-1]
        expected = (floating,exponent_type)+('metadata','metadata')*constrained
        signature = definition.global_value_type
        if (str(inst.type)!=floating or str(signature.get_function_return())!=floating or signature.is_function_vararg or
                tuple(map(str,signature.get_function_parameters()))!=expected or
                tuple(str(value.type) for value in operands[:-1])!=expected):
            raise LLVMError('powi requires its standard floating type and scalar integer exponent signature')
        power = operands[1]
        exponent_width = integer_width(power.type)
        if power.value_kind.name not in ('constant_int','undef_value','poison_value'):
            extension = instruction_map.get(power)
            if extension is not None and extension.opcode in ('zext','sext'):
                source = next(extension.operands)
                self.powi_runtime_exponents[inst] = integer_width(source.type),extension.opcode=='sext'
            else:
                self.powi_runtime_exponents[inst] = exponent_width,True
        attributes = ' '.join(parameters)+' '+self.function_header(definition)
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
            raise LLVMError('unsupported ABI attribute on powi')
        if constrained:
            self.float_rounding_modes[inst] = self.float_rounding_metadata(operands[2],'constrained powi')
            exceptions = str(operands[3])
            if exceptions in FP_OBSERVABLE_EXCEPTIONS:
                self.float_exception_ops.add(inst)
            elif exceptions!='!"fpexcept.ignore"':
                raise LLVMError('constrained powi requires a valid exception behavior')
        elif any(re.search(r'\bstrictfp\b',mask_strings(attr.decode())) for attr in inst.attributes):
            raise LLVMError('strictfp powi is unsupported')
        self.check_floating_arithmetic(inst,function,'powi',allow_strictfp=constrained,allow_half=True,
                                       allow_bfloat=True,allow_quad=True,allow_x87=True)
        if inst in self.float_exception_ops and self.float_arithmetic_modes[inst][0]!='ieee':
            raise LLVMError('constrained powi with observable exceptions requires IEEE output denormals')

    def check_constrained_arithmetic(self, inst, definition, operands, function, parameters, instruction_map):
        operation,overload = definition.name.split('.')[3:]
        arity = 3 if operation in FLOAT_FUSED else 1 if operation=='sqrt' else 2
        floating = overloaded_type(overload)
        expected = (floating,)*arity+('metadata','metadata')
        signature = definition.global_value_type
        if (str(inst.type)!=floating or signature.is_function_vararg or str(signature.get_function_return())!=floating or
                tuple(map(str,signature.get_function_parameters()))!=expected or
                tuple(str(value.type) for value in operands[:-1])!=expected):
            raise LLVMError('constrained arithmetic requires matching floating types and two metadata arguments')
        if operation=='frem':
            self.check_floating_remainder(inst,operands,instruction_map,allow_half=True)
        else:
            self.float_rounding_modes[inst] = self.float_rounding_metadata(operands[-3],f'constrained {operation}')
        exceptions = str(operands[-2])
        if exceptions in FP_OBSERVABLE_EXCEPTIONS:
            self.float_exception_ops.add(inst)
        elif exceptions!='!"fpexcept.ignore"':
            raise LLVMError('constrained arithmetic requires a valid exception behavior')
        attributes = ' '.join(parameters)+' '+self.function_header(definition)
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
            raise LLVMError('unsupported ABI attribute on constrained arithmetic intrinsic')
        if operation=='sqrt':
            self.float_sqrt_modes[inst] = self.floating_denormal_modes(
                function,inst.type,'constrained square root',allow_strictfp=True,allow_half=True,x86_runtime=True,
                allow_bfloat=True,allow_quad=True,allow_x87=True)[1]
        else:
            self.check_floating_arithmetic(
                inst,function,'constrained arithmetic',allow_strictfp=True,allow_half=True,
                x86_runtime=operation!='frem',allow_bfloat=True,allow_quad=operation in FP128_ARITHMETIC,
                allow_x87=True)
            if inst in self.float_exception_ops and self.float_arithmetic_modes[inst][0] not in ('ieee','x86-ftz'):
                raise LLVMError('constrained arithmetic with observable exceptions requires IEEE output denormals')

    def check_constrained_minmax_ldexp(self, inst, definition, operands, function, parameters, kind):
        scaling = kind=='constrained_ldexp'
        parts = definition.name.rsplit('.',2)
        floating = overloaded_type(parts[-2 if scaling else -1])
        expected = ((floating,overloaded_type(parts[-1]),'metadata','metadata') if scaling
                    else (floating,floating,'metadata'))
        operation = 'constrained ldexp' if scaling else 'constrained min/max'
        signature = definition.global_value_type
        if (str(inst.type)!=floating or str(signature.get_function_return())!=floating or signature.is_function_vararg or
                tuple(map(str,signature.get_function_parameters()))!=expected or
                tuple(str(argument.type) for argument in operands[:-1])!=expected):
            raise LLVMError(f'{operation} requires its standard signature')
        attributes = ' '.join(parameters)+' '+self.function_header(definition)
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
            raise LLVMError(f'unsupported ABI attribute on {operation}')
        exceptions = str(operands[-2])
        if exceptions in FP_OBSERVABLE_EXCEPTIONS:
            self.float_exception_ops.add(inst)
        elif exceptions!='!"fpexcept.ignore"':
            raise LLVMError(f'{operation} requires a valid exception behavior')
        if scaling:
            self.float_rounding_modes[inst] = self.float_rounding_metadata(operands[-3],operation)
        modes = self.floating_denormal_modes(function,inst.type,operation,allow_strictfp=True,allow_half=True,
                                             x86_runtime=not scaling,allow_bfloat=True,allow_quad=True,allow_x87=True,
                                             allow_double_double=not scaling)
        if modes[0]=='dynamic':
            raise LLVMError(f'dynamic output denormal mode is unsupported for {operation}')
        if inst in self.float_exception_ops and modes[0] not in ('ieee','x86-ftz'):
            raise LLVMError(f'{operation} with observable exceptions requires IEEE output denormals')
        mode_table = self.float_arithmetic_modes if scaling else self.float_minmax_modes
        mode_table[inst] = modes

    def float_rounding_metadata(self, operand, operation):
        metadata = str(operand)
        if metadata=='!"round.dynamic"': return 'dynamic'
        rounding = STATIC_IEEE_ROUNDING_MODE.fullmatch(metadata)
        if not rounding:
            raise LLVMError(f'{operation} requires a valid IEEE rounding mode')
        return rounding[1]

    def check_float_precision_cast(self, inst, source, function, *, allow_strictfp=False, allow_half=False,
                                   half_payload=False, allow_bfloat=False, allow_quad=False):
        modes = self.floating_denormal_modes(function,source,'floating conversions',result_type=inst.type,
                                             allow_strictfp=allow_strictfp,allow_half=allow_half,half_payload=half_payload,
                                             x86_runtime=True,allow_bfloat=allow_bfloat,allow_quad=allow_quad,allow_x87=True)
        if modes[0]=='dynamic':
            raise LLVMError('dynamic output denormal mode is unsupported for floating conversions')
        self.float_conversion_modes[inst] = modes

    def check_half_conversion(self, inst, definition, operands, parameters, function):
        floating = 'float' if definition.name.endswith('.f32') else 'double'
        source,target = (floating,'i16') if definition.name.startswith('llvm.convert.to.') else ('i16',floating)
        signature = definition.global_value_type
        if (str(inst.type)!=target or str(signature.get_function_return())!=target or signature.is_function_vararg or
                tuple(map(str,signature.get_function_parameters()))!=(source,) or
                tuple(str(value.type) for value in operands[:-1])!=(source,)):
            raise LLVMError('fp16 conversion requires its standard scalar signature')
        attributes = ' '.join(parameters)+' '+self.function_header(definition)
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
            raise LLVMError('unsupported ABI attribute on fp16 conversion')
        if any(re.search(r'\bstrictfp\b',mask_strings(attr.decode())) for attr in inst.attributes):
            raise LLVMError('strictfp floating conversions are unsupported')
        self.check_float_precision_cast(inst,operands[0].type,function,half_payload=True)

    def check_constrained_compare_extend(self, inst, definition, operands, function, parameters, kind,
                                         instruction_map, *, result_attributes, result_uses):
        compare = kind=='constrained_compare'
        _,target_suffix,source_suffix = definition.name.rsplit('.',2)
        if compare: target_suffix = re.sub(r'(?:bf16|ppcf128|f\d+)$','i1',source_suffix)
        source,target = overloaded_type(source_suffix),overloaded_type(target_suffix)
        expected = (source,source,'metadata','metadata') if compare else (source,'metadata')
        signature = definition.global_value_type
        if (str(inst.type)!=target or signature.is_function_vararg or
                tuple(map(str,signature.get_function_parameters()))!=expected or
                tuple(str(x.type) for x in operands[:-1])!=expected):
            raise LLVMError('constrained comparisons and extensions require their standard signatures')
        attributes = ' '.join(parameters)+' '+self.function_header(definition)
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|alignstack)\b',syntax_text(attributes)):
            raise LLVMError('unsupported ABI attribute on constrained floating comparison or extension')
        exceptions = str(operands[-2])
        if exceptions in FP_OBSERVABLE_EXCEPTIONS:
            self.float_exception_ops.add(inst)
        elif exceptions!='!"fpexcept.ignore"':
            raise LLVMError('constrained comparisons and extensions require a valid exception behavior')
        if compare:
            match = re.fullmatch(r'!"([a-z]+)"',str(operands[2]))
            if not match or match[1] not in VP_FCMP_PREDICATES:
                raise LLVMError('constrained fcmp/fcmps requires a constant floating comparison metadata string')
            predicate = match[1]
            self.constrained_fcmp_predicates[inst] = predicate
            # NaN predicates ignore denormal modes. For 16-bit formats, lowering can
            # also prove that flushing the actual operands preserves the result.
            mode = self.floating_denormal_modes(
                function,operands[0].type,'constrained comparisons',allow_strictfp=True,allow_half=True,allow_bfloat=True,
                allow_dynamic_input=(not source_suffix.endswith('ppcf128') and
                                     (source_suffix.endswith('f16') or predicate in ('ord','uno'))),
                x86_runtime=True,aarch64_half_input=True,allow_quad=True,allow_x87=True,allow_double_double=True)[1]
            if mode=='dynamic' and predicate not in ('ord','uno'):
                mode = self.constrained_comparison_modes(inst,predicate,operands,parameters,function,instruction_map,
                                                         result_attributes,result_uses)
            self.fcmp_modes[inst] = mode
        else:
            self.check_float_precision_cast(inst,operands[0].type,function,allow_strictfp=True,allow_half=True,
                                            allow_bfloat=True,allow_quad=True)

    def constrained_comparison_modes(self, inst, predicate, operands, parameters, function, instruction_map,
                                     result_attributes, result_uses):
        lanes = range(len(self.vector_elements(inst.type))) if inst.type.is_vector else (0,)
        demanded = lanes
        if not self.result_contract_observes_value(inst,result_attributes):
            # A return range can turn a masked bit into observable poison.
            has_range = self.metadata_contracts(inst)[0] or re.search(r'\brange\(',syntax_text(result_attributes))
            demanded = self.demanded_result_lanes(inst,result_uses(),track_comparison_bits=not has_range)
        # All lanes can raise invalid independently of result demand.
        tiny = FLOAT_CLASS_MASKS['sub'] | FLOAT_CLASS_MASKS['zero']
        negative,positive = FLOAT_CLASS_MASKS['nsub'],FLOAT_CLASS_MASKS['psub']
        contracts = tuple(nofpclass_mask(syntax_text(parameter)) for parameter in parameters[:2])
        relation = predicate[1:]

        def lane_mode(lane):
            if lane not in demanded: return 'ieee'
            left,right = (tiny & ~(contract | self.float_value_class_mask(
                              operand,function,instruction_map,source_lane=lane))
                          for contract,operand in zip(contracts,operands[:2]))
            # Flushing can only replace an inequality between tiny operands
            # with equality. Negative subnormals precede both zeros, and
            # positive subnormals follow them. Two subnormals of the same
            # sign can have either order.
            can_be_less = (left & negative and right) or (left and right & positive)
            can_be_greater = (right & negative and left) or (right and left & positive)
            if (can_be_less and relation in ('lt','ge','eq','ne') or
                    can_be_greater and relation in ('gt','le','eq','ne')):
                return 'dynamic'
            return 'ieee'

        return tuple(map(lane_mode,lanes)) if inst.type.is_vector else lane_mode(0)

    def result_contract_observes_value(self, inst, attributes):
        # A value constraint can poison an unused result. With noundef,
        # that poison can also trigger a trap at the call boundary.
        attributes = syntax_text(attributes)
        return bool(re.search(r'\bnoundef\b',attributes) and (
            self.metadata_contracts(inst)[0] or nofpclass_mask(attributes) or re.search(r'\brange\(',attributes)))

    def demanded_result_lanes(self, inst, users, *, track_comparison_bits=False):
        """Find result lanes that can reach a use beyond lane and aggregate routing."""
        def lane_count(value):
            return len(self.vector_elements(value.type)) if value.type.is_vector else 1

        def lanes_at_paths(typ, path=()):
            if typ.is_struct or typ.is_array:
                for index,member in enumerate(self.aggregate_elements(typ)):
                    yield from lanes_at_paths(member,path+(index,))
            else:
                count = len(self.vector_elements(typ)) if typ.is_vector else 1
                for lane in range(count):
                    yield lane,path

        # Track the position of each comparison bit after integer lane regrouping.
        # None keeps conservative whole-lane demand (including value-dependent poison).
        comparison_bit = 0 if track_comparison_bits else None
        pending = [(inst,lane,lane,(),comparison_bit) for lane in range(lane_count(inst))]
        seen = set()
        demanded = set()
        shuffle_sources = {}
        aggregate_paths = {}
        select_lanes = {}
        while pending:
            item = pending.pop()
            # A lane embedded in an aggregate keeps its position within the field.
            value,lane,origin,path,bit = item
            if origin in demanded or item in seen: continue
            seen.add(item)
            for user in users.get(value,()):
                opcode = user.opcode
                if opcode in ('extractvalue','insertvalue'):
                    if user not in aggregate_paths:
                        aggregate_paths[user] = aggregate_indices(user)
                    indices = aggregate_paths[user]
                    if opcode=='extractvalue':
                        if path[:len(indices)]==indices:
                            pending.append((user,lane,origin,path[len(indices):],bit))
                    else:
                        aggregate,inserted = user.operands
                        if value==inserted:
                            pending.append((user,lane,origin,indices+path,bit))
                        if value==aggregate and path[:len(indices)]!=indices:
                            pending.append((user,lane,origin,path,bit))
                elif opcode=='extractelement':
                    _,index = user.operands
                    if index.value_kind.name!='constant_int' or index.get_constant_value()==lane:
                        pending.append((user,0,origin,path,None if value==index else bit))
                elif opcode=='insertelement':
                    vector,_,index = user.operands
                    if index.value_kind.name!='constant_int':
                        lanes = (lane,) if value==vector else range(lane_count(user))
                    else:
                        at = index.get_constant_value()
                        if at>=lane_count(user): continue
                        if value==vector:
                            if lane==at: continue
                            lanes = (lane,)
                        else:
                            lanes = (at,)
                    out_bit = None if value==index else bit
                    pending.extend((user,output,origin,path,out_bit) for output in lanes)
                elif opcode=='shufflevector':
                    if user not in shuffle_sources:
                        sources = tuple(user.operands)
                        size = lane_count(value)
                        projections = []
                        for selection in self.shuffle_mask(user):
                            if selection.poison:
                                projections.append(None)
                            else:
                                source,element = divmod(self.c.known(selection.value),size)
                                projections.append((sources[source],element))
                        shuffle_sources[user] = projections
                    pending.extend((user,output,origin,path,bit) for output,source in enumerate(shuffle_sources[user])
                                   if source==(value,lane))
                elif opcode=='select':
                    condition,on_true,on_false = user.operands
                    if value==condition:
                        # A scalar condition controls every leaf of an aggregate, too.
                        typ = user.type
                        if condition.type.is_vector:
                            outputs = ((lane,()),)
                        else:
                            if typ not in select_lanes:
                                if typ.is_struct or typ.is_array:
                                    self.zero(typ)  # Apply the usual aggregate size and depth limits.
                                select_lanes[typ] = tuple(lanes_at_paths(typ))
                            outputs = select_lanes[typ]
                        pending.extend((user,output,origin,field,None) for output,field in outputs)
                        continue
                    if condition.value_kind.name in ('constant_int','constant_vector','constant_data_vector',
                                                     'constant_aggregate_zero','poison_value'):
                        mask = self.operand(condition,{})
                        control = mask[lane] if isinstance(mask,tuple) else mask
                        selected = self.c.known(control.value)
                        if control.poison==1 or (selected is not None and value!=(on_true if selected else on_false)):
                            continue
                    pending.append((user,lane,origin,path,bit))
                elif opcode=='bitcast':
                    source = self.vector_elements(value.type)[0] if value.type.is_vector else value.type
                    target = self.vector_elements(user.type)[0] if user.type.is_vector else user.type
                    source_width,target_width = bit_width(source),bit_width(target)
                    if bit is None:
                        # Reversing both lane sequences leaves their overlaps unchanged.
                        first = lane*source_width//target_width
                        last = ((lane+1)*source_width-1)//target_width
                        pending.extend((user,output,origin,path,None) for output in range(first,last+1))
                    else:
                        position = lane_count(value)-1-lane if self.big_endian else lane
                        output,out_bit = divmod(position*source_width+bit,target_width)
                        if self.big_endian: output = lane_count(user)-1-output
                        pending.append((user,output,origin,path,out_bit))
                elif bit is not None and opcode in ('and','or') and not integer_flags(user):
                    left,right = user.operands
                    mask = right if value==left else left
                    if mask.is_constant:
                        data = self.operand(mask,{})
                        data = data[lane] if isinstance(data,tuple) else data
                        # The discarded bit can still propagate denormal-independent poison.
                        if data.value.bits[bit]==int(opcode=='or'):
                            continue
                    pending.append((user,lane,origin,path,bit))
                elif bit is not None and opcode in ('add','sub','mul','xor') and not integer_flags(user):
                    output_bits = self.comparison_arithmetic_bits(user,value,lane,bit)
                    pending.extend((user,lane,origin,path,output) for output in output_bits)
                elif bit is not None and opcode in ('shl','lshr','ashr') and not integer_flags(user):
                    shifted,amount = user.operands
                    if value!=shifted or not amount.is_constant:
                        demanded.add(origin)
                        break
                    data = self.operand(amount,{})
                    data = data[lane] if isinstance(data,tuple) else data
                    width = data.value.width
                    count = self.c.known(data.value)
                    if data.poison==1 or count is not None and count>=width:
                        continue
                    if count is None:
                        pending.append((user,lane,origin,path,None))
                        continue
                    out_bit = bit+count if opcode=='shl' else bit-count
                    if 0<=out_bit<width:
                        bits = range(out_bit,width) if opcode=='ashr' and bit==width-1 else (out_bit,)
                        pending.extend((user,lane,origin,path,output) for output in bits)
                elif bit is not None and opcode=='call':
                    output_bits = self.comparison_intrinsic_bits(user,value,lane,bit)
                    if output_bits is None:
                        demanded.add(origin)
                        break
                    pending.extend((user,lane,origin,path,output) for output in output_bits)
                elif opcode in ('trunc','zext','sext'):
                    out_bit = bit
                    if bit is not None:
                        source = self.vector_elements(value.type)[0] if value.type.is_vector else value.type
                        target = self.vector_elements(user.type)[0] if user.type.is_vector else user.type
                        sign_bit = integer_width(source)-1
                        if integer_flags(user) or opcode=='zext' and rhs_text(user).startswith('zext nneg '):
                            # A flag can introduce value-dependent poison.
                            out_bit = None
                        elif opcode=='sext' and bit==sign_bit:
                            pending.extend((user,lane,origin,path,output)
                                           for output in range(bit,integer_width(target)))
                            continue
                        elif bit>=integer_width(target):
                            continue
                    pending.append((user,lane,origin,path,out_bit))
                elif opcode in ('phi','freeze'):
                    pending.append((user,lane,origin,path,bit))
                else:
                    demanded.add(origin)
                    break
        return demanded

    def comparison_arithmetic_bits(self, inst, value, lane, bit):
        """Project a tracked bit through modular integer arithmetic."""
        operation = inst.opcode
        left,right = inst.operands
        typ = self.vector_elements(inst.type)[0] if inst.type.is_vector else inst.type
        width = integer_width(typ)
        if left==right:
            if operation in ('sub','xor'): return ()
            if operation=='add': return (bit+1,) if bit+1<width else ()
        if operation=='xor': return (bit,)

        other = right if value==left else left
        constant = None
        if other.is_constant:
            data = self.operand(other,{})
            data = data[lane] if isinstance(data,tuple) else data
            constant = self.c.known(data.value)

        if constant is None:
            # Carries and partial products can affect bits toward the high end.
            return range(bit,width)
        if operation=='mul':
            if not constant: return ()
            factor = constant & -constant
            first = bit+factor.bit_length()-1
            if factor==constant: return (first,) if first<width else ()
            return range(first,width)

        if operation=='sub':
            # a-b = a+(-b) = ~(b+~a), depending on which operand is constant.
            constant = -constant if value==left else ~constant
        # With no set bits in the low part of the addend, the tracked bit
        # cannot change a carry into the high part.
        if not constant & ((1<<(bit+1))-1): return (bit,)
        return range(bit,width)

    def comparison_intrinsic_bits(self, call, value, lane, bit):
        """Project a tracked bit through a bit permutation or a funnel shift."""
        *args,callee = call_operands(call)
        if callee.value_kind.name!='function': return None
        match = re.fullmatch(r'llvm\.(fshl|fshr|bitreverse|bswap)\.(?:v[1-9][0-9]*)?i([1-9][0-9]*)',callee.name)
        if not match: return None
        # Input or output range promises can turn a discarded bit into poison.
        declaration = self.function_header(self.functions[self.symbol_key(callee)])
        if ('!range' in metadata_tags(call) or
                re.search(r'\brange\(',syntax_text(str(call)+' '+declaration))):
            return None
        operation,width = match[1],int(match[2])
        if operation in ('bitreverse','bswap') and len(args)!=1: return None
        if operation=='bitreverse': return (width-1-bit,)
        if operation=='bswap':
            byte,offset = divmod(bit,8)
            return (8*(width//8-1-byte)+offset,)

        if len(args)!=3: return None
        left,right,amount = args
        if not amount.is_constant: return None
        data = self.operand(amount,{})
        data = data[lane] if isinstance(data,tuple) else data
        if data.poison==1: return ()
        count = self.c.known(data.value)
        if count is None: return None
        count %= width
        start = width-count if operation=='fshl' else count
        # The concatenated operands are laid out with the right input in the low bits.
        return tuple(position-start for argument,position in ((left,width+bit),(right,bit))
                     if argument==value and start<=position<start+width)

    def check_fptrunc_round(self, inst, definition, operands, parameters, function):
        _,target_suffix,source_suffix = definition.name.rsplit('.',2)
        source,target = overloaded_type(source_suffix),overloaded_type(target_suffix)
        expected = source,'metadata'
        typ = definition.global_value_type
        if (str(inst.type)!=target or str(typ.get_function_return())!=target or
                typ.is_function_vararg or tuple(map(str,typ.get_function_parameters()))!=expected or
                tuple(str(x.type) for x in operands[:-1])!=expected):
            raise LLVMError('fptrunc.round requires its standard precision conversion signature')
        attributes = ' '.join(parameters)+' '+self.function_header(definition)
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
            raise LLVMError('unsupported ABI attribute on fptrunc.round')
        if any(re.search(r'\bstrictfp\b',mask_strings(attr.decode())) for attr in inst.attributes):
            raise LLVMError('strictfp floating conversions are unsupported')
        rounding = STATIC_IEEE_ROUNDING_MODE.fullmatch(str(operands[1]))
        if not rounding:
            raise LLVMError('fptrunc.round requires a static IEEE rounding mode')
        self.check_float_precision_cast(inst,operands[0].type,function,allow_half=True,allow_bfloat=True,
                                        allow_quad=True)
        self.fptrunc_round_modes[inst] = rounding[1]

    def is_exact_integral_rounding(self, operand, result_width, instruction_map):
        """Prove rounding is mode-independent and leaves exception flags unchanged."""
        constants = {}
        shuffle_masks = {}

        def constant_lane(value, lane):
            if value not in constants:
                constants[value] = self.operand(value,{})
            data = constants[value]
            return data[lane] if isinstance(data,tuple) else data

        lanes = range(len(self.vector_elements(operand.type))) if operand.type.is_vector else (0,)
        pending = [(operand,lane) for lane in lanes]
        seen = set()
        condition_constants = ('constant_int','constant_vector','constant_data_vector',
                               'constant_aggregate_zero','poison_value','undef_value')
        while pending:
            value,lane = pending.pop()
            if (value,lane) in seen: continue
            seen.add((value,lane))
            producer = instruction_map.get(value)
            opcode = producer.opcode if producer is not None else None
            if opcode=='phi':
                pending.extend((incoming,lane) for incoming in producer.operands)
            elif opcode=='freeze' or (opcode=='fneg' and result_width is None):
                # Freezing poison in this compiler produces zero. Negation
                # preserves integrality but can change signed integer bounds.
                pending.append((next(producer.operands),lane))
            elif opcode=='select':
                condition,on_true,on_false = producer.operands
                if condition.value_kind.name in condition_constants:
                    control = constant_lane(condition,lane)
                    if control.poison==1: continue
                    selected = self.c.known(control.value)
                    if selected is not None:
                        pending.append((on_true if selected else on_false,lane))
                        continue
                pending.extend(((on_true,lane),(on_false,lane)))
            elif opcode=='insertelement':
                vector,inserted,index = producer.operands
                indices = self.possible_vector_indices(vector,index)
                if indices:
                    if lane in indices:
                        pending.append((inserted,0))
                    if lane not in indices or len(indices)>1:
                        pending.append((vector,lane))
            elif opcode=='extractelement':
                vector,index = producer.operands
                pending.extend((vector,at) for at in self.possible_vector_indices(vector,index))
            elif opcode=='shufflevector':
                if producer not in shuffle_masks:
                    shuffle_masks[producer] = self.shuffle_mask(producer)
                selection = shuffle_masks[producer][lane]
                if not selection.poison:
                    left,right = producer.operands
                    source,at = divmod(self.c.known(selection.value),len(self.vector_elements(left.type)))
                    pending.append(((left,right)[source],at))
            elif not self.is_integral_rounding_source(value,lane,result_width,producer,instruction_map,constant_lane):
                return False
        return True

    def is_integral_rounding_source(self, operand, lane, result_width, producer, instruction_map, constant_lane):
        element = self.vector_elements(operand.type)[0] if operand.type.is_vector else operand.type
        fraction_width = self.bfloat_fraction_width(element)
        spelling = str(element)
        x87 = spelling=='x86_fp80'
        float_width = X87_IMPLICIT_WIDTH if x87 else FLOAT_STORAGE_WIDTHS.get(spelling)
        if spelling=='ppc_fp128': return False
        if float_width is None: return False
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[float_width]
        sign_bit = 1<<(float_width-1)
        bias = (1<<(float_width-fraction_width-2))-1
        if operand.value_kind.name in ('constant_fp','constant_vector','constant_data_vector',
                                       'constant_aggregate_zero','poison_value','undef_value'):
            data = constant_lane(operand,lane)
            if data.poison==1: return True
            value = self.unpack_x87(data.value,signal_unsupported=True)[0] if x87 else data.value
            bits = self.c.known(value)
            if bits is None: return False
            magnitude = bits&(sign_bit-1)
            if not magnitude: return True
            exponent = (magnitude>>fraction_width)-bias
            fraction = magnitude&((1<<fraction_width)-1)
            if exponent==bias+1:
                # Floating results may be infinity or quiet NaN without
                # raising invalid. Neither is valid for an integer result.
                return result_width is None and (not fraction or bool(fraction & (1<<(fraction_width-1))))
            if exponent<0: return False
            significand = (1<<fraction_width)|fraction
            shift = exponent-fraction_width
            integral,remainder = divmod(significand<<max(shift,0),1<<max(-shift,0))
            if remainder: return False
            if result_width is None: return True
            signed_value = -integral if bits&sign_bit else integral
            bound = 1<<(result_width-1)
            return -bound<=signed_value<bound

        if producer is None: return False
        name = producer.opcode
        if name=='call':
            *_,callee = call_operands(producer)
            if callee.value_kind.name!='function': return False
            kind = intrinsic_kind(callee.name)
            if kind in ('float_round','constrained_round'):
                # An earlier floating round produces integers, infinities or
                # quiet NaNs. Only another floating round accepts all three.
                return result_width is None
            if kind!='constrained_cast': return False
            name = callee.name.split('.')[3]
        if name not in ('sitofp','uitofp'): return False
        # Finite integer casts remain integral even when they round; overflow
        # to infinity also leaves a subsequent floating round exact.
        if result_width is None: return True
        negative,positive = self.integral_rounding_source_magnitudes(
            next(producer.operands),lane,name=='sitofp',instruction_map,producer.function,constant_lane)
        finite_limit = ((1<<(fraction_width+1))-1)<<(bias-fraction_width)
        if max(negative,positive)>finite_limit: return False

        def round_outward(magnitude):
            spacing = 1<<max(0,magnitude.bit_length()-fraction_width-1)
            return ((magnitude+spacing-1)//spacing)*spacing

        bound = 1<<(result_width-1)
        return round_outward(negative)<=bound and round_outward(positive)<bound

    def integer_clamp_interval(self, producer, lane, width, instruction_map, constant_lane):
        """Return the wrapped bounds of a constant min/max chain, or None for the full range."""
        constants = ('constant_int','constant_vector','constant_data_vector',
                     'constant_aggregate_zero','poison_value')
        clamps = []
        clamp_signed = None
        modulus = 1<<width
        while producer is not None and producer.opcode=='call':
            *args,callee = call_operands(producer)
            if callee.value_kind.name!='function': break
            operation = callee.name.split('.')[1] if callee.name.startswith('llvm.') else ''
            if operation not in ('smin','smax','umin','umax') or intrinsic_kind(callee.name) not in ('scalar','vector'):
                break
            signed = operation.startswith('s')
            if clamp_signed is not None and signed!=clamp_signed: break
            if len(args)!=2: break
            left,right = args
            if right.value_kind.name not in constants:
                left,right = right,left
            if right.value_kind.name not in constants: break
            limit = constant_lane(right,lane)
            if limit.poison==1: return 0,0  # No defined value reaches the cast.
            bound = self.c.known(limit.value)
            if bound is None: break
            if signed and bound>=modulus//2: bound -= modulus
            clamp_signed = signed
            clamps.append((min if operation.endswith('min') else max,bound))
            producer = instruction_map.get(left)
        lo = -(modulus//2) if clamp_signed else 0
        hi = lo+modulus-1
        # Each min/max with a constant is monotone in its signedness.
        for clamp,bound in reversed(clamps):
            lo,hi = clamp(lo,bound),clamp(hi,bound)
        if hi-lo+1==modulus: return None
        return lo%modulus,(hi+1)%modulus

    def integral_rounding_source_magnitudes(self, operand, lane, signed, instruction_map, function, constant_lane):
        producer = instruction_map.get(operand)
        # A sign extension preserves a signed range, and a zero extension
        # leaves a nonnegative value even when the cast is signed.
        while producer is not None and (producer.opcode=='zext' or signed and producer.opcode=='sext'):
            signed = producer.opcode=='sext'
            operand = next(producer.operands)
            producer = instruction_map.get(operand)
        typ = self.vector_elements(operand.type)[0] if operand.type.is_vector else operand.type
        width = integer_width(typ)
        modulus = 1<<width
        sign = 1<<(width-1) if signed else 0
        full_range = sign,modulus-sign-1
        intervals = ()
        if operand.value_kind.name=='argument':
            argument = next(arg for arg in function.arguments if arg==operand)
            attributes = ' '.join(attr.decode() for attr in argument.attributes)
            bounds = INTEGER_RANGE_ATTRIBUTE.search(syntax_text(attributes))
            if bounds and int(bounds[1])==width:
                intervals = ((int(bounds[2]),int(bounds[3])),)
        elif producer is not None and producer.opcode=='load':
            intervals = [(self.c.known(lo),self.c.known(hi)) for lo,hi in self.metadata_contracts(producer)[0]]
        elif producer is not None and producer.opcode=='call':
            clamped = self.integer_clamp_interval(producer,lane,width,instruction_map,constant_lane)
            if clamped is not None:
                if clamped[0]==clamped[1]: return 0,0
                intervals = (clamped,)
        if intervals:
            negative = positive = 0
            for lo,hi in intervals:
                # Rotate into the numeric order used by the cast. A range
                # crossing that order's boundary reaches both extrema.
                first,count = (lo-sign)%modulus,(hi-lo)%modulus
                if not count or first+count>modulus: return full_range
                negative = max(negative,sign-first)
                positive = max(positive,first+count-1-sign)
            return negative,positive
        constants = ('constant_int','constant_vector','constant_data_vector','constant_aggregate_zero')
        masked = producer is not None and producer.opcode=='and'
        if masked:
            operand = next((arg for arg in producer.operands if arg.value_kind.name in constants),None)
        elif operand.value_kind.name not in constants:
            return full_range
        if operand is None: return full_range

        data = constant_lane(operand,lane)
        if data.poison==1: return 0,0
        bits = self.c.known(data.value)
        if bits is None: return full_range
        if masked:
            return (sign if bits & sign else 0),bits & ~sign
        return (modulus-bits,0) if bits & sign else (0,bits)

    def check_constrained_rounding(self, inst, definition, operands, function, parameters, kind, instruction_map,
                                   *, result_attributes, result_uses):
        parts = definition.name.split('.')
        operation, overload = parts[3],parts[-1]
        source = overloaded_type(overload)
        integer_result = kind=='constrained_integer_round'
        result = parts[-2] if integer_result else source
        has_rounding_mode = operation in ('rint','nearbyint','lrint','llrint')
        expected = (source,)+('metadata',)*(2 if has_rounding_mode else 1)
        signature = definition.global_value_type
        if (str(inst.type)!=result or str(signature.get_function_return())!=result or signature.is_function_vararg or
                tuple(map(str,signature.get_function_parameters()))!=expected or
                tuple(str(argument.type) for argument in operands[:-1])!=expected):
            raise LLVMError('constrained rounding requires its standard signature')
        exceptions = str(operands[-2])
        observable_exceptions = exceptions in FP_OBSERVABLE_EXCEPTIONS
        dynamic_rounding = has_rounding_mode and str(operands[1])=='!"round.dynamic"'
        result_width = integer_width(inst.type) if integer_result else None
        exact = (dynamic_rounding or observable_exceptions) and self.is_exact_integral_rounding(
            operands[0],result_width,instruction_map)
        policy = 'round' if integer_result else operation
        if has_rounding_mode:
            mode = self.float_rounding_metadata(operands[1],'constrained rounding')
            policy = INTEGRAL_ROUNDING_POLICIES.get(mode,mode)
        if observable_exceptions:
            if not exact: self.float_exception_ops.add(inst)
            elif self.loongarch_fcsr: self.loongarch_exact_fp_ops.add(inst)
        elif exceptions!='!"fpexcept.ignore"':
            raise LLVMError('constrained rounding requires a valid exception behavior')
        header = self.function_header(definition)
        attributes = ' '.join(parameters)+' '+header
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|alignstack)\b',syntax_text(attributes)):
            raise LLVMError('unsupported ABI attribute on constrained rounding intrinsic')
        operation = 'constrained floating-to-integer rounding' if integer_result else 'constrained floating rounding'
        mode_independent = exact or (observable_exceptions and integer_result and
                                     self.is_exact_integral_rounding(operands[0],None,instruction_map))
        denormal_classes = 0,0,0,0
        if mode_independent:
            # An out-of-range integer result still raises invalid, regardless of either mode.
            self.floating_type(operands[0].type,operation,allow_half=True,allow_bfloat=True,allow_quad=True,
                               allow_x87=True)
            policy,input_mode = ('trunc' if integer_result else 'exact'),'ieee'
        elif (not integer_result or self.virtual_pointers or policy in ('floor','ceil','dynamic') or
              (observable_exceptions and has_rounding_mode)):
            input_mode = self.floating_denormal_modes(function,operands[0].type,operation,
                                                     allow_strictfp=True,allow_half=True,allow_dynamic_input=True,
                                                     x86_runtime=True,aarch64_half_input=True,allow_bfloat=True,
                                                     allow_quad=True,allow_x87=True)[1]
            if input_mode=='dynamic':
                excluded = self.float_value_class_mask(operands[0],function,instruction_map)
                excluded |= nofpclass_mask(syntax_text(parameters[0]))
                reports_inexact = observable_exceptions and parts[3] in ('rint','lrint','llrint')
                nsub,psub = FLOAT_CLASS_MASKS['nsub'],FLOAT_CLASS_MASKS['psub']
                # A positive result of one overflows signed i1 and the
                # invalid-result choice is zero.
                value_classes = ((nsub if policy=='floor' else 0) |
                                 (psub if result_width!=1 and policy=='ceil' else 0))
                outward_classes = (nsub | (psub if result_width!=1 else 0)) if policy=='dynamic' else 0
                # Flushing can discard an origin even when the numeric result and flags match.
                origin_classes = FLOAT_CLASS_MASKS['sub'] if self.virtual_pointers else 0
                status_classes = FLOAT_CLASS_MASKS['sub'] if reports_inexact else 0
                if not integer_result:
                    declaration = syntax_text(header[:callee_span(header)[0]])
                    declared_classes = nofpclass_mask(declaration)
                    result_classes = nofpclass_mask(syntax_text(result_attributes))
                    zeros = FLOAT_CLASS_MASKS['zero']
                    flags = FAST_MATH_FLAGS.match(rhs_text(inst))
                    # A negative subnormal rounded inward keeps a negative zero.
                    # nsz permits either zero sign unless a result contract
                    # distinguishes the two classes.
                    if (not flags or 'nsz' not in flags[1].split() or
                            any((classes & zeros) not in (0,zeros) for classes in (declared_classes,result_classes))):
                        value_classes |= nsub
                    # The declaration's class check can trap before the call-site class check.
                    forbidden = declared_classes
                    if not forbidden or not re.search(r'\bnoundef\b',declaration):
                        forbidden |= result_classes
                    if forbidden & zeros == zeros:
                        # Both flushed zeros are poison. An IEEE-mode result is
                        # observable only if it rounds to an allowed +/-1.
                        observable_outward = ((nsub if not forbidden & FLOAT_CLASS_MASKS['nnorm'] else 0) |
                                              (psub if not forbidden & FLOAT_CLASS_MASKS['pnorm'] else 0))
                        directed = nsub if policy=='floor' else psub if policy=='ceil' else 0
                        value_classes &= observable_outward & directed
                        outward_classes &= observable_outward
                        origin_classes = 0
                    positive_results = FLOAT_CLASS_MASKS['pzero'] | FLOAT_CLASS_MASKS['pnorm']
                    if forbidden & positive_results == positive_results:
                        # A positive subnormal can only round to +0 or +1.
                        value_classes &= ~psub
                        outward_classes &= ~psub
                        origin_classes &= ~psub
                checked = excluded|value_classes
                denormal_classes = (value_classes & ~excluded,outward_classes & ~checked,
                                    origin_classes & ~checked,status_classes & ~excluded)
                input_mode = 'ieee'
        else:
            # Nearest and toward-zero integer rounding map every subnormal to zero.
            self.floating_type(operands[0].type,operation,allow_half=True,allow_bfloat=True,allow_quad=True,
                               allow_x87=True)
            input_mode = 'ieee'
        demanded = None
        if any(denormal_classes) and not self.result_contract_observes_value(inst,result_attributes):
            demanded = self.demanded_result_lanes(inst,result_uses())
        self.float_rounding[inst] = policy,input_mode,denormal_classes,demanded

    def integral_rounding_controls(self, inst, data, active):
        policy,input_mode,(value_classes,outward_classes,origin_classes,status_classes),demanded = self.float_rounding[inst]
        rounding = self.current_float_rounding(policy,active)
        if value_classes or outward_classes or origin_classes or status_classes:
            # The circuit can establish exponent and sign facts about the
            # concrete lanes even when their LLVM operands have no class facts.
            c = self.c
            if policy=='dynamic' and self.riscv_fcsr_written:
                active = c.AND(active,self.valid_float_rounding())

            def affected_sign(classes, sign):
                if classes==FLOAT_CLASS_MASKS['sub']: return 1
                if classes==FLOAT_CLASS_MASKS['nsub']: return sign
                if classes==FLOAT_CLASS_MASKS['psub']: return c.NOT(sign)
                return 0

            downward = self.rounding_is(rounding,'downward') if outward_classes & FLOAT_CLASS_MASKS['nsub'] else 0
            upward = self.rounding_is(rounding,'upward') if outward_classes & FLOAT_CLASS_MASKS['psub'] else 0
            # Only upward rounding of a positive subnormal can overflow a
            # signed i1 result and raise invalid instead of inexact.
            i1_upward = 0
            if str(inst.type)=='i1' and status_classes & FLOAT_CLASS_MASKS['psub']:
                i1_upward = 1 if policy=='ceil' else self.rounding_is(rounding,'upward')
            sticky = self.fp_status if self.x86_mxcsr_observed else self.c_fp_status()
            inexact_set = 0 if self.loongarch_fcsr_observed else sticky.bits[FP_INEXACT]
            invalid_set = 0 if self.loongarch_fcsr_observed else sticky.bits[FP_INVALID]
            fraction_width = self.bfloat_fraction_width(next(inst.operands).type)
            for index,lane in enumerate(data if isinstance(data,tuple) else (data,)):
                result_used = demanded is None or index in demanded
                sign = lane.value.bits[-1]
                sensitive = affected_sign(value_classes,sign) if result_used else 0
                if result_used and lane.origins and origin_classes:
                    authority = c.nonzero(Value(tuple(origin.valid for origin in lane.origins)))
                    sensitive = c.OR(sensitive,c.AND(authority,affected_sign(origin_classes,sign)))
                # A discarded result still contributes exception flags.
                status_sign = affected_sign(status_classes & ~value_classes if result_used else status_classes,sign)
                down,up = (downward,upward) if result_used else (0,0)
                if sensitive==down==up==status_sign==0: continue
                subnormal = self.floating_is_subnormal(lane.value,fraction_width)
                live_subnormal = (active,1),(lane.poison,0),(subnormal,1)
                # Separate sign and direction requirements let the proof
                # follow cases where the runtime mode depends on the sign.
                differences = [((sensitive,1),),((sign,1),(down,1)),((sign,0),(up,1))]
                if status_sign:
                    # A set sticky flag absorbs another occurrence when
                    # the instruction's cause field is unobservable.
                    overflow = c.AND(c.NOT(sign),i1_upward)
                    differences.append(((status_sign,1),(overflow,0),(inexact_set,0)))
                    differences.append(((overflow,1),(invalid_set,0)))
                if any(not c.conflicting_requirements(*live_subnormal,*case) for case in differences):
                    raise LLVMError('dynamic input denormal mode is unsupported for constrained rounding '
                                    'unless results, exception flags and origins are provably mode-independent')
        return policy,input_mode

    def check_integer_float_cast(self, op, source, target, function, *, allow_strictfp=False, allow_half=False):
        integer, floating = (source,target) if op in ('sitofp','uitofp') else (target,source)
        integer_width(self.vector_elements(integer)[0] if integer.is_vector else integer)
        self.floating_type(floating,'integer/float conversions',allow_half=allow_half,allow_bfloat=True,
                           allow_quad=True,allow_x87=True)
        self.floating_environment(function,'integer/float conversions',allow_strictfp=allow_strictfp)

    def check_x86_integer_input_mode(self, inst, source, function):
        # With ignored exceptions, only pointer origins can distinguish
        # converting a subnormal from converting the zero produced by DAZ.
        if self.virtual_pointers and self.x86_mxcsr:
            modes = self.floating_denormal_modes(function,source,'integer/float conversions',allow_half=True,
                                                 allow_dynamic_input=True,x86_runtime=True,allow_bfloat=True,
                                                 allow_quad=True,allow_x87=True)
            if modes[1]=='x86-daz': self.float_conversion_modes[inst] = modes

    def exact_integer_to_float_cast(self, operand, target, signed, instruction_map, function, parameter):
        """Prove that every defined source lane converts without rounding or overflow."""
        target_width = bit_width(self.vector_elements(target)[0] if target.is_vector else target)
        if target_width==X87_STORAGE_WIDTH: target_width = X87_IMPLICIT_WIDTH
        precision = (self.bfloat_fraction_width(target) or FLOAT_FRACTION_WIDTHS[target_width])+1
        max_magnitude_bits = 1<<(target_width-precision-1)
        constant_kinds = ('constant_int','constant_vector','constant_data_vector',
                          'constant_aggregate_zero','poison_value')
        constants = {}
        shuffle_masks = {}

        def lane_width(value):
            typ = value.type
            return integer_width(self.vector_elements(typ)[0] if typ.is_vector else typ)

        def exact_width(width, signed, scale):
            # The signed minimum is a power of two, even if its magnitude
            # requires one more bit than the positive end of the input range.
            return width-int(signed)<=precision and width+scale<=max_magnitude_bits

        def exact_interval(width, lo, hi, signed, scale):
            modulus = 1<<width
            count = (hi-lo)%modulus
            if not count: return True  # An empty range leaves no defined input.
            if count==1:
                sign_bit = 1<<(width-1)
                magnitude = modulus-lo if signed and lo>=sign_bit else lo
                bits = magnitude.bit_length()
                return (not bits or bits+scale<=max_magnitude_bits) and magnitude%(1<<max(0,bits-precision))==0
            # The consecutive integers through 2**precision are exact.
            # Compare circular intervals so a signed range can cross zero.
            limit = min(1<<precision,(1<<max(0,max_magnitude_bits-scale))-1)
            first = max(-limit,-(modulus//2)) if signed else 0
            last = min(limit,modulus//2-1 if signed else modulus-1)
            capacity = last-first+1
            return capacity==modulus or (lo-first)%modulus+count<=capacity

        def exact_range_attribute(attributes, width, signed, scale):
            bounds = INTEGER_RANGE_ATTRIBUTE.search(syntax_text(attributes))
            if not bounds or int(bounds[1])!=width: return False
            mask = (1<<width)-1
            return exact_interval(width,int(bounds[2])&mask,int(bounds[3])&mask,signed,scale)

        def constant_lane(value, lane):
            if value not in constants:
                constants[value] = self.operand(value,{})
            data = constants[value]
            return data[lane] if isinstance(data,tuple) else data

        def exact_bitwise_mask(producer, lane, width, signed, scale):
            bitwise = ('and','or','xor')
            width_mask = (1<<width)-1
            masks = []
            while producer is not None and producer.opcode in bitwise:
                left,right = producer.operands
                if right.value_kind.name not in constant_kinds:
                    left,right = right,left
                if right.value_kind.name not in constant_kinds: break
                data = constant_lane(right,lane)
                if data.poison==1: return True
                bits = self.c.known(data.value)
                if bits is None: break
                masks.append((producer.opcode,bits & width_mask))
                source = left
                producer = instruction_map.get(source)
            if not masks: return False

            required,possible = 0,width_mask
            if source.value_kind.name in constant_kinds:
                data = constant_lane(source,lane)
                if data.poison==1: return True
                bits = self.c.known(data.value)
                if bits is not None:
                    required = possible = bits & width_mask
            for op,bits in reversed(masks):
                if op=='and':
                    required,possible = required & bits,possible & bits
                elif op=='or':
                    required,possible = required | bits,possible | bits
                else:
                    # Flipping a bit exchanges its required-one and possible-zero states.
                    unchanged = width_mask ^ bits
                    required,possible = ((required & unchanged) | (bits & ~possible),
                                         (possible & unchanged) | (bits & ~required))

            sign_bit = 1<<(width-1) if signed else 0
            positive = 0 if required & sign_bit else possible & ~sign_bit
            negative = (1<<width)-(required | sign_bit) if possible & sign_bit else 0
            largest = max(positive,negative)
            if not largest: return True
            if largest.bit_length()+scale>max_magnitude_bits: return False
            # A negative endpoint that is a power of two is exact and sits
            # in a binade above every other negative magnitude.
            negative_bits = negative.bit_length()
            if negative and not negative & (negative-1): negative_bits -= 1
            discarded = max(0,max(positive.bit_length(),negative_bits)-precision)
            # Divisibility by a power of two is unchanged by two's-complement negation.
            return not possible & ((1<<discarded)-1)

        source_width = lane_width(operand)
        if exact_range_attribute(parameter,source_width,signed,0): return True

        arguments = {arg:' '.join(attr.decode() for attr in arg.attributes) for arg in function.arguments}
        lanes = range(len(self.vector_elements(operand.type))) if operand.type.is_vector else (0,)
        # A projection interprets the low bits as signed or unsigned and
        # scales the resulting integer by an implicit power of two.
        pending = [(operand,lane,(source_width,signed,0)) for lane in lanes]
        seen = set()
        while pending:
            value,lane,projection = pending.pop()
            key = value,lane,projection
            if key in seen: continue
            seen.add(key)
            width,signed,scale = projection
            value_width = lane_width(value)
            if exact_width(width,signed,scale):
                continue
            producer = instruction_map.get(value)
            opcode = producer.opcode if producer is not None else None
            # Ranges describe the original value. Truncating it can wrap
            # the range and change which values round exactly.
            if width==value_width and value in arguments and exact_range_attribute(
                    arguments[value],width,signed,scale):
                continue
            if width==value_width and opcode in ('call','invoke'):
                callee = call_operands(producer)[-1]
                if callee.value_kind.name=='inline_asm' or callee.name=='llvm.eh.typeid.for.p0':
                    # These special lowering paths bypass normal call result contracts.
                    return False
                if exact_range_attribute(call_parts(producer)[0],width,signed,scale):
                    continue
                if callee.value_kind.name=='function':
                    definition = self.functions[self.symbol_key(callee)]
                    if not definition.is_declaration:
                        header = self.function_header(definition)
                        if exact_range_attribute(header[:callee_span(header)[0]],width,signed,scale):
                            continue
            if width==value_width and opcode in ('call','invoke','load'):
                intervals = [(self.c.known(lo),self.c.known(hi)) for lo,hi in self.metadata_contracts(producer)[0]]
                if intervals and all(lo!=hi and exact_interval(width,lo,hi,signed,scale) for lo,hi in intervals):
                    continue
            if width==value_width and opcode=='call':
                clamped = self.integer_clamp_interval(producer,lane,width,instruction_map,constant_lane)
                if clamped is not None and exact_interval(width,*clamped,signed,scale):
                    continue
            if opcode in ('zext','sext','trunc'):
                incoming = next(producer.operands)
                incoming_width = lane_width(incoming)
                if width<=incoming_width:
                    pending.append((incoming,lane,projection))
                    continue
                if opcode=='zext' or signed:
                    pending.append((incoming,lane,(incoming_width,opcode=='sext',scale)))
                    continue
                return False
            if opcode in ('shl','lshr','ashr'):
                incoming,amount = producer.operands
                if amount.value_kind.name not in constant_kinds: return False
                data = constant_lane(amount,lane)
                if data.poison==1: continue
                shift = self.c.known(data.value)
                if shift is None: return False
                if shift>=value_width: continue  # An oversized shift produces poison.
                if opcode=='shl':
                    # Bits shifted out of the projection do not contribute
                    # to its sign or magnitude. Each surviving bit gains weight.
                    if shift<width:
                        pending.append((incoming,lane,(width-shift,signed,scale+shift)))
                    continue
                quotient_width = value_width-shift
                if opcode=='ashr' and not signed and width>quotient_width: return False
                quotient_signed = signed and (opcode=='ashr' or width<=quotient_width)
                if exact_width(min(width,quotient_width),quotient_signed,scale):
                    continue
                return False
            if opcode=='freeze':
                # For poison, lowering chooses zero, which is also exact.
                pending.append((next(producer.operands),lane,projection))
                continue
            if opcode=='phi':
                pending.extend((incoming,lane,projection) for incoming in producer.operands)
                continue
            if opcode=='select':
                condition,on_true,on_false = producer.operands
                if condition.value_kind.name in constant_kinds:
                    control = constant_lane(condition,lane)
                    if control.poison==1: continue
                    selected = self.c.known(control.value)
                    if selected is not None:
                        pending.append((on_true if selected else on_false,lane,projection))
                        continue
                pending.extend(((on_true,lane,projection),(on_false,lane,projection)))
                continue
            if opcode=='insertelement':
                vector,inserted,index = producer.operands
                indices = self.possible_vector_indices(vector,index)
                if indices:
                    if lane in indices:
                        pending.append((inserted,0,projection))
                    if lane not in indices or len(indices)>1:
                        pending.append((vector,lane,projection))
                continue
            if opcode=='extractelement':
                vector,index = producer.operands
                pending.extend((vector,at,projection) for at in self.possible_vector_indices(vector,index))
                continue
            if opcode=='shufflevector':
                if producer not in shuffle_masks:
                    shuffle_masks[producer] = self.shuffle_mask(producer)
                selection = shuffle_masks[producer][lane]
                if not selection.poison:
                    left,right = producer.operands
                    source,at = divmod(self.c.known(selection.value),len(self.vector_elements(left.type)))
                    pending.append(((left,right)[source],at,projection))
                continue
            if opcode in ('and','or','xor'):
                if exact_bitwise_mask(producer,lane,width,signed,scale): continue
                return False
            if value.value_kind.name not in constant_kinds: return False
            data = constant_lane(value,lane)
            if data.poison==1: continue
            bits = self.c.known(data.value)
            if bits is None: return False
            bits &= (1<<width)-1
            negative = signed and bool(bits & (1<<(width-1)))
            magnitude = (1<<width)-bits if negative else bits
            bit_count = magnitude.bit_length()
            if bit_count and bit_count+scale>max_magnitude_bits: return False
            discarded = max(0,bit_count-precision)
            if magnitude%(1<<discarded): return False
        return True

    def check_constrained_cast(self, inst, definition, operands, parameters, function, instruction_map):
        _,op,target,source = definition.name.rsplit('.',3)
        target,source = overloaded_type(target),overloaded_type(source)
        integer_to_float = op in ('sitofp','uitofp')
        rounding_required = op=='fptrunc' or integer_to_float
        expected = (source,'metadata','metadata') if rounding_required else (source,'metadata')
        signature = definition.global_value_type
        if (str(inst.type)!=target or str(signature.get_function_return())!=target or signature.is_function_vararg or
                tuple(map(str,signature.get_function_parameters()))!=expected or
                tuple(str(value.type) for value in operands[:-1])!=expected):
            raise LLVMError(f'constrained {op} requires its standard signature')
        attributes = ' '.join(parameters)+' '+self.function_header(definition)
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|alignstack)\b',syntax_text(attributes)):
            raise LLVMError(f'unsupported ABI attribute on constrained {op}')
        exceptions = str(operands[-2])
        observes_exceptions = exceptions in FP_OBSERVABLE_EXCEPTIONS
        if not observes_exceptions and exceptions!='!"fpexcept.ignore"':
            raise LLVMError(f'constrained {op} requires fpexcept.ignore')
        dynamic_rounding = rounding_required and str(operands[1])=='!"round.dynamic"'
        # Exact integer-to-float casts have the same bits in all rounding modes
        # and leave the floating-point exception state untouched.
        exact = (integer_to_float and (dynamic_rounding or observes_exceptions) and
                 self.exact_integer_to_float_cast(
                     operands[0],inst.type,op=='sitofp',instruction_map,function,parameters[0]))
        if op in ('fptosi','fptoui') and (observes_exceptions or self.virtual_pointers):
            output_mode,input_mode = self.floating_denormal_modes(
                function,operands[0].type,f'constrained {op}',allow_strictfp=True,allow_half=True,
                allow_dynamic_input=True,x86_runtime=True,aarch64_half_input=True,allow_bfloat=True,
                allow_quad=True,allow_x87=True)
            if input_mode=='dynamic':
                excluded = (nofpclass_mask(syntax_text(parameters[0])) |
                            self.float_value_class_mask(operands[0],function,instruction_map))
                subnormal = FLOAT_CLASS_MASKS['sub']
                if excluded & subnormal == subnormal:
                    input_mode = 'ieee'
            self.float_conversion_modes[inst] = output_mode,input_mode
        if observes_exceptions:
            if not exact: self.float_exception_ops.add(inst)
            elif self.loongarch_fcsr: self.loongarch_exact_fp_ops.add(inst)
        if op=='fptrunc':
            self.check_float_precision_cast(inst,operands[0].type,function,allow_strictfp=True,allow_half=True,
                                            allow_bfloat=True,allow_quad=True)
            if observes_exceptions and self.float_conversion_modes[inst][0] not in ('ieee','x86-ftz'):
                raise LLVMError('constrained fptrunc with observable exceptions requires IEEE output denormals')
            self.fptrunc_round_modes[inst] = self.float_rounding_metadata(operands[1],'constrained fptrunc')
        else:
            if rounding_required and not (dynamic_rounding and exact):
                self.float_rounding_modes[inst] = self.float_rounding_metadata(operands[1],f'constrained {op}')
            # Integer inputs cannot produce subnormals, and subnormal floating
            # inputs always truncate to zero in the integer format.
            self.check_integer_float_cast(op,operands[0].type,inst.type,function,allow_strictfp=True,allow_half=True)

    @staticmethod
    def bfloat_fraction_width(typ):
        # The scalar circuit width alone cannot distinguish bfloat from half.
        lane = next(iter(typ.elements)) if typ is not None and typ.is_vector else typ
        return BFLOAT_FRACTION_WIDTH if str(lane)=='bfloat' else None

    @staticmethod
    def is_double_double(typ):
        lane = next(iter(typ.elements)) if typ is not None and typ.is_vector else typ
        return str(lane)=='ppc_fp128'

    def double_double_parts(self, value):
        first,second = Value(value.bits[:64]),Value(value.bits[64:])
        return (second,first) if self.big_endian else (first,second)

    def pack_double_double(self, high, low):
        return Value(low.bits+high.bits if self.big_endian else high.bits+low.bits)

    def floating_is_nan(self, magnitude, fraction_width=None):
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[magnitude.width+1]
        infinity = ((1<<(magnitude.width-fraction_width))-1)<<fraction_width
        return self.c.lt(self.c.const(infinity,magnitude.width),magnitude)

    def floating_is_snan(self, magnitude, nan, fraction_width=None):
        quiet_bit = (fraction_width or FLOAT_FRACTION_WIDTHS[magnitude.width+1])-1
        return self.c.AND(nan,self.c.NOT(magnitude.bits[quiet_bit]))

    def floating_is_subnormal(self, value, fraction_width=None):
        c = self.c
        # An x87 subnormal has a zero exponent and a zero explicit integer bit.
        if value.width==X87_STORAGE_WIDTH: fraction_width = X87_FRACTION_WIDTH
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[value.width]
        exponent = Value(value.bits[fraction_width:-1])
        fraction = Value(value.bits[:fraction_width])
        return c.AND(c.NOT(c.nonzero(exponent)),c.nonzero(fraction))

    def flip_double_double_sign(self, value, flip):
        bits = list(value.value.bits)
        # Negation flips the sign of each component, including signed zeros.
        for i in (63,127): bits[i] = self.c.XOR(bits[i],flip)
        return Scalar(Value(tuple(bits)),value.poison,origins=value.origins)

    def floating_sign(self, value, *, negate, double_double=False):
        if double_double:
            leading_sign = 127 if self.big_endian else 63
            return self.flip_double_double_sign(value,1 if negate else value.value.bits[leading_sign])
        sign = self.c.NOT(value.value.bits[-1]) if negate else 0
        return Scalar(Value(value.value.bits[:-1]+(sign,)),value.poison,origins=value.origins)

    def floating_copy_sign(self, magnitude, donor, *, double_double=False):
        if double_double:
            leading_sign = 127 if self.big_endian else 63
            flip = self.c.XOR(magnitude.value.bits[leading_sign],donor.value.bits[leading_sign])
            return self.add_poison(self.flip_double_double_sign(magnitude,flip),donor.poison)
        bits = magnitude.value.bits[:-1]+donor.value.bits[-1:]
        return Scalar(Value(bits),self.c.OR(magnitude.poison,donor.poison),origins=magnitude.origins)

    def unpack_x87(self, value, *, signal_unsupported=False):
        """Decode an explicit integer bit into the implicit x87 numerical format."""
        c = self.c
        fraction_bits = X87_FRACTION_WIDTH
        fraction = Value(value.bits[:fraction_bits])
        integer_bit = value.bits[fraction_bits]
        exponent = value.bits[fraction_bits+1:-1]
        nonzero_exponent = c.nonzero(Value(exponent))
        pseudo_denormal = c.AND(integer_bit,c.NOT(nonzero_exponent))
        unsupported = c.AND(nonzero_exponent,c.NOT(integer_bit))
        exponent = (c.OR(exponent[0],pseudo_denormal),)+exponent[1:]
        exponent = tuple(c.OR(bit,unsupported) for bit in exponent)
        # APFloat classifies unnormals and pseudo-infinities as NaNs. Set
        # a low payload bit only when the implicit encoding would be infinity.
        if signal_unsupported:
            payload = (c.OR(fraction.bits[0],unsupported),)+fraction.bits[1:-1]+(
                c.AND(fraction.bits[-1],c.NOT(unsupported)),)
        else:
            needs_payload = c.AND(unsupported,c.NOT(c.nonzero(fraction)))
            payload = (c.OR(fraction.bits[0],needs_payload),)+fraction.bits[1:]
        return Value(payload+exponent+value.bits[-1:]),unsupported

    def pack_x87(self, value):
        fraction_bits = X87_FRACTION_WIDTH
        integer_bit = self.c.nonzero(Value(value.bits[fraction_bits:-1]))
        return Value(value.bits[:fraction_bits]+(integer_bit,)+value.bits[fraction_bits:])

    def x87_arithmetic(self, operands, operation):
        """Run a rounding circuit at x87 precision and restore its explicit bit."""
        implicit = []
        for operand in operands:
            # Hardware arithmetic raises invalid on any unsupported encoding.
            value,_ = self.unpack_x87(operand.value,signal_unsupported=True)
            implicit.append(Scalar(value,operand.poison,origins=operand.origins))
        result = operation(*implicit)
        return Scalar(self.pack_x87(result.value),result.poison,origins=result.origins)

    def floating_classes(self, value, fraction_width=None, *, double_double=False, needed=1023):
        c = self.c
        if double_double:
            high,low = self.double_double_parts(value)
            classes = self.floating_classes(high)
            if needed & (FLOAT_CLASS_MASKS['norm'] | FLOAT_CLASS_MASKS['sub']):
                # APFloat classifies a normal high part as denormal when the
                # low part is subnormal or changes the rounded binary64 sum.
                total = self.floating_add(Scalar(high),Scalar(low),('ieee','ieee'),subtract=False)
                denormal_tail = c.OR(self.floating_is_subnormal(low),c.NOT(c.eq(high,total.value)))
                for normal,subnormal in ((3,4),(8,7)):
                    classes[subnormal] = c.OR(classes[subnormal],c.AND(classes[normal],denormal_tail))
                    classes[normal] = c.AND(classes[normal],c.NOT(denormal_tail))
            return classes
        if value.width==X87_STORAGE_WIDTH:
            value,_ = self.unpack_x87(value)
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[value.width]
        fraction = Value(value.bits[:fraction_width])
        exponent = Value(value.bits[fraction_width:-1])
        sign = value.bits[-1]
        zero_exp = c.NOT(c.nonzero(exponent))
        full_exp = c.eq(exponent,c.const((1<<exponent.width)-1,exponent.width))
        nonzero_fraction = c.nonzero(fraction)
        nan = c.AND(full_exp,nonzero_fraction)
        quiet = fraction.bits[-1]
        classes = [c.AND(nan,c.NOT(quiet)),c.AND(nan,quiet)]
        infinity = c.AND(full_exp,c.NOT(nonzero_fraction))
        normal = c.NOT(c.OR(zero_exp,full_exp))
        subnormal = c.AND(zero_exp,nonzero_fraction)
        zero = c.AND(zero_exp,c.NOT(nonzero_fraction))
        classes += [c.AND(sign,test) for test in (infinity,normal,subnormal,zero)]
        classes += [c.AND(c.NOT(sign),test) for test in (zero,subnormal,normal,infinity)]
        return classes

    def floating_class(self, magnitude, mask, fraction_width=None, *, double_double=False):
        c = self.c
        mask_bits = c.known(mask.value)
        result = 0
        classes = self.floating_classes(magnitude.value,fraction_width,double_double=double_double,needed=mask_bits)
        for i,test in enumerate(classes):
            if mask_bits & (1<<i): result = c.OR(result,test)
        return Scalar(Value((result,)),c.OR(magnitude.poison,mask.poison))

    def check_float_class_type(self, typ, operation):
        element = self.vector_elements(typ)[0] if typ.is_vector else typ
        if str(element) not in FLOAT_STORAGE_WIDTHS:
            raise LLVMError(f'{operation} requires scalar or fixed-vector binary16, bfloat, binary32, binary64, '
                            'binary128, x86_fp80, or ppc_fp128')

    def check_nofpclass_type(self, typ, attributes):
        if 'nofpclass' in attributes and nofpclass_mask(syntax_text(attributes)):
            self.check_float_class_type(typ,'nofpclass')

    def float_class_guard(self, condition, instruction_map):
        test = instruction_map.get(condition)
        if test is not None and test.opcode in ('call','invoke'):
            args = call_operands(test)
            if (len(args)==3 and args[-1].value_kind.name=='function' and
                    args[-1].name.startswith('llvm.is.fpclass.') and args[1].value_kind.name=='constant_int'):
                tested,mask,_ = args
                return tested,mask.get_constant_value()
        return None,0

    def float_value_class_mask(self, operand, function, instruction_map, *, source_lane=None):
        """Return classes excluded from the selected lane or from all defined lanes."""
        def reverse_sign(mask):
            # NaN class names do not encode the sign.
            opposite = (1,2,512,256,128,64,32,16,8,4)
            return sum(class_bit for i,class_bit in enumerate(opposite) if mask & (1<<i))

        def restrict(same, flipped, allowed):
            return same & allowed,flipped & reverse_sign(allowed) if flipped else 0

        excluded = FLOAT_CLASS_MASKS['all']
        negative = sum(FLOAT_CLASS_MASKS[name] for name in ('ninf','nnorm','nsub','nzero'))
        positive = excluded & ~negative
        negative |= FLOAT_CLASS_MASKS['nan']
        lanes = (source_lane,) if source_lane is not None else (
            range(len(self.vector_elements(operand.type))) if operand.type.is_vector else (0,))
        pending = [(operand,lane,excluded,0) for lane in lanes]
        visited = {}
        branch_guards = {}
        shuffle_masks = {}
        # Track which original classes can reach this lane with the same
        # or the opposite sign. Class tests filter them in the lane's sign.
        while pending and excluded:
            source,lane,same,flipped = pending.pop()
            key = source,lane
            seen_same,seen_flipped = visited.get(key,(0,0))
            same &= excluded & ~seen_same
            flipped &= excluded & ~seen_flipped
            if not (same | flipped): continue
            visited[key] = seen_same | same,seen_flipped | flipped
            producer = instruction_map.get(source)
            opcode = producer.opcode if producer is not None else None
            if opcode=='phi':
                for value,predecessor in zip(producer.operands,producer.incoming_blocks):
                    if predecessor not in branch_guards:
                        terminator = list(predecessor.instructions)[-1]
                        edges = list(terminator.operands) if terminator.opcode=='br' else ()
                        branch_guards[predecessor] = None
                        if len(edges)==3:
                            condition,if_false,if_true = edges
                            if if_false!=if_true:
                                tested,mask = self.float_class_guard(condition,instruction_map)
                                branch_guards[predecessor] = tested,mask,if_true
                    guard = branch_guards[predecessor]
                    classes = same,flipped
                    if guard is not None:
                        tested,mask,if_true = guard
                        if value==tested:
                            allowed = mask if producer.block==if_true else ~mask
                            classes = restrict(same,flipped,allowed)
                    pending.append((value,lane,*classes))
            elif opcode=='select':
                condition,on_true,on_false = producer.operands
                tested,mask = self.float_class_guard(condition,instruction_map)
                true_classes = restrict(same,flipped,mask) if on_true==tested else (same,flipped)
                false_classes = restrict(same,flipped,~mask) if on_false==tested else (same,flipped)
                pending.extend(((on_true,lane,*true_classes),(on_false,lane,*false_classes)))
            elif opcode=='insertelement':
                vector,value,index = producer.operands
                if index.value_kind.name=='constant_int':
                    at = index.get_constant_value()
                    if at<len(self.vector_elements(vector.type)):
                        pending.append((value,0,same,flipped) if lane==at else (vector,lane,same,flipped))
                else:
                    pending.extend(((vector,lane,same,flipped),(value,0,same,flipped)))
            elif opcode=='shufflevector':
                if producer not in shuffle_masks:
                    shuffle_masks[producer] = tuple(None if index.poison else self.c.known(index.value)
                                                    for index in self.shuffle_mask(producer))
                index = shuffle_masks[producer][lane]
                if index is not None:
                    left,right = producer.operands
                    source_index,source_lane = divmod(index,len(self.vector_elements(left.type)))
                    pending.append(((left,right)[source_index],source_lane,same,flipped))
            elif opcode=='extractelement':
                vector,index = producer.operands
                count = len(self.vector_elements(vector.type))
                inputs = (index.get_constant_value(),) if index.value_kind.name=='constant_int' else range(count)
                pending.extend((vector,input_lane,same,flipped) for input_lane in inputs if input_lane<count)
            elif opcode=='fneg':
                pending.append((next(producer.operands),lane,flipped,same))
            else:
                known = self.float_source_class_mask(source,lane,function,producer)
                same,flipped = restrict(same,flipped,~known)
                if opcode in ('call','invoke'):
                    *args,callee = call_operands(producer)
                    if (callee.value_kind.name=='function' and callee.name.startswith(('llvm.fabs.','llvm.copysign.')) and
                            intrinsic_kind(callee.name)=='float_bits'):
                        donor_sign = 0 if len(args)==1 else None
                        if len(args)==2 and args[1].is_constant:
                            donor = self.operand(args[1],{})
                            donor = donor[lane] if isinstance(donor,tuple) else donor
                            if donor.poison==1: continue
                            if donor.value.bits[-1] in (0,1): donor_sign = donor.value.bits[-1]
                        if donor_sign is not None:
                            same,flipped = restrict(same,flipped,negative if donor_sign else positive)
                        # Magnitude is unchanged. Its source can have either sign.
                        possible = same | flipped
                        pending.append((args[0],lane,possible,possible))
                        continue
                excluded &= ~(same | flipped)
        return excluded

    def float_source_class_mask(self, operand, lane, function, producer):
        value_kind = operand.value_kind.name
        if value_kind=='argument':
            argument = next(arg for arg in function.arguments if arg==operand)
            return nofpclass_mask(' '.join(attr.decode() for attr in argument.attributes))
        if value_kind in ('constant_fp','constant_vector','constant_data_vector',
                          'constant_aggregate_zero','poison_value','undef_value'):
            value = self.operand(operand,{})
            value = value[lane] if isinstance(value,tuple) else value
            if value.poison==1: return FLOAT_CLASS_MASKS['all']
            if self.c.known(value.value) is None: return 0
            classes = self.floating_classes(value.value,self.bfloat_fraction_width(operand.type),
                                            double_double=self.is_double_double(operand.type))
            return FLOAT_CLASS_MASKS['all'] ^ sum(1<<index for index,present in enumerate(classes) if present)
        if producer is None: return 0
        if producer.opcode in ('sitofp','uitofp'):
            return FLOAT_CLASS_MASKS['sub'] | FLOAT_CLASS_MASKS['nan']
        if producer.opcode not in ('call','invoke'): return 0

        prefix,_,_ = call_parts(producer)
        mask = nofpclass_mask(syntax_text(prefix))
        callee = list(producer.operands)[-1]
        if callee.value_kind.name=='function':
            definition = self.functions[self.symbol_key(callee)]
            if not definition.is_declaration:
                header = self.function_header(definition)
                mask |= nofpclass_mask(syntax_text(header[:callee_span(header)[0]]))
            kind = intrinsic_kind(callee.name)
            if kind=='constrained_cast' and callee.name.split('.')[3] in ('sitofp','uitofp'):
                mask |= FLOAT_CLASS_MASKS['sub'] | FLOAT_CLASS_MASKS['nan']
            if kind in ('float_round','constrained_round'):
                mask |= FLOAT_CLASS_MASKS['sub']
        return mask

    def poison_float_classes(self, data, mask, fraction_width=None, *, double_double=False):
        if not mask: return data
        if isinstance(data,tuple):
            return tuple(self.poison_float_classes(lane,mask,fraction_width,double_double=double_double) for lane in data)
        class_mask = Scalar(self.c.const(mask,32))
        classified = self.floating_class(data,class_mask,fraction_width,double_double=double_double)
        return self.add_poison(data,classified.value.bits[0])

    def floating_order(self, a_sign, b_sign, a_mag, b_mag):
        """Choose the smaller operand, with negative zero before positive zero."""
        c = self.c
        # Magnitude order reverses within the negative values. Identical bits may pick either input.
        return c.MUX(c.XOR(a_sign,b_sign),a_sign,c.XOR(a_sign,c.lt(a_mag,b_mag)))

    def floating_numeric_compare(self, relation, a_sign, b_sign, a_mag, b_mag):
        c = self.c
        signs_differ = c.XOR(a_sign,b_sign)
        same_sign_or_zero = c.OR(c.NOT(signs_differ),c.NOT(c.nonzero(a_mag)))
        equal = c.AND(c.eq(a_mag,b_mag),same_sign_or_zero)
        if relation=='eq': return equal
        if relation=='ne': return c.NOT(equal)
        direction = self.floating_order(a_sign,b_sign,a_mag,b_mag)
        if relation.startswith('g'):
            direction = c.NOT(direction)
        return c.OR(equal,direction) if relation.endswith('e') else c.AND(c.NOT(equal),direction)

    def double_double_comparison(self, a, b, relation):
        """Compare the low parts when the two high parts are ordered and equal."""
        c = self.c

        def parts(left,right):
            a_sign,b_sign = left.bits[-1],right.bits[-1]
            a_mag,b_mag = Value(left.bits[:-1]),Value(right.bits[:-1])
            a_nan,b_nan = self.floating_is_nan(a_mag),self.floating_is_nan(b_mag)
            snan = c.OR(self.floating_is_snan(a_mag,a_nan),self.floating_is_snan(b_mag,b_nan))
            return (a_sign,b_sign,a_mag,b_mag),c.OR(a_nan,b_nan),snan

        a_high,a_low = self.double_double_parts(a)
        b_high,b_low = self.double_double_parts(b)
        high,high_nan,high_snan = parts(a_high,b_high)
        low,low_nan,low_snan = parts(a_low,b_low)
        equal_high = c.AND(c.NOT(high_nan),self.floating_numeric_compare('eq',*high))
        numeric = 0
        if relation:
            numeric = c.MUX(equal_high,self.floating_numeric_compare(relation,*low),
                            self.floating_numeric_compare(relation,*high))
        return numeric,c.OR(high_nan,c.AND(equal_high,low_nan)),c.OR(high_snan,c.AND(equal_high,low_snan))

    def floating_compare(self, predicate, a, b, input_mode, *, class_mask=0, exceptions=0, signaling=False,
                         active=1, fraction_width=None, double_double=False):
        if isinstance(a,tuple):
            modes = input_mode if isinstance(input_mode,tuple) else (input_mode,)*len(a)
            return tuple(self.floating_compare(predicate,left,right,mode,class_mask=class_mask,
                                               exceptions=exceptions,signaling=signaling,active=active,
                                               fraction_width=fraction_width,double_double=double_double)
                         for left,right,mode in zip(a,b,modes))
        c = self.c
        constant = predicate in ('true','false')
        poison = 0 if constant else c.OR(a.poison,b.poison)
        if class_mask:
            mask = Scalar(c.const(class_mask,32))
            for operand in (a,b):
                classified = self.floating_class(operand,mask,fraction_width,double_double=double_double)
                forbidden = classified.value.bits[0]
                # A constant predicate ignores the operand's poison and its arbitrary bits.
                if constant: forbidden = c.AND(forbidden,c.NOT(classified.poison))
                poison = c.OR(poison,forbidden)
        if constant: return Scalar(c.const(int(predicate=='true'),1),poison)

        if double_double:
            left,right = (self.flush_float_subnormal(value,input_mode,double_double=True) for value in (a,b))
            relation = '' if predicate in ('ord','uno') else predicate[1:]
            numeric,unordered,snan = self.double_double_comparison(left.value,right.value,relation)
            if exceptions!=0:
                self.raise_fp_arithmetic_status(exceptions,poison,invalid=unordered if signaling else snan)
            if not relation: numeric = 1 if predicate=='ord' else 0
            result = c.OR(unordered,numeric) if predicate.startswith('u') else c.AND(c.NOT(unordered),numeric)
            return Scalar(Value((result,)),poison)

        unsupported = 0
        if a.value.width==X87_STORAGE_WIDTH:
            left,left_unsupported = self.unpack_x87(a.value)
            right,right_unsupported = self.unpack_x87(b.value)
            unsupported = c.OR(left_unsupported,right_unsupported)
            a,b = Scalar(left,a.poison),Scalar(right,b.poison)
        if input_mode in ('x86-daz','aarch64-fz16'):
            a,b = (self.flush_float_subnormal(value,input_mode,fraction_width=fraction_width) for value in (a,b))
        a_sign,b_sign = a.value.bits[-1],b.value.bits[-1]
        a_mag,b_mag = Value(a.value.bits[:-1]),Value(b.value.bits[:-1])
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[a.value.width]
        a_nan,b_nan = (self.floating_is_nan(magnitude,fraction_width) for magnitude in (a_mag,b_mag))
        unordered = c.OR(a_nan,b_nan)
        if exceptions!=0:
            if input_mode=='x86-daz':
                self.raise_x86_denormal_status(exceptions,(a,b),suppressed=c.OR(unordered,poison))
            invalid = unordered if signaling else c.OR(c.AND(a_nan,c.NOT(a_mag.bits[fraction_width-1])),
                                                        c.AND(b_nan,c.NOT(b_mag.bits[fraction_width-1])))
            self.raise_fp_arithmetic_status(exceptions,poison,invalid=c.OR(unsupported,invalid))
        if predicate in ('ord','uno') or unordered==1:
            result = unordered if predicate.startswith('u') else c.NOT(unordered)
            return Scalar(Value((result,)),poison)

        relation = predicate[1:]
        if input_mode=='dynamic':
            if poison==1:
                return Scalar(c.const(0,1),poison)
            # Identical operands stay equal. Flushing a subnormal also cannot
            # change its relation to a number with a nonzero exponent.
            if (a.value==b.value or
                    1 in a_mag.bits[fraction_width:] or 1 in b_mag.bits[fraction_width:]):
                input_mode = 'ieee'
        original = a_mag,b_mag
        if input_mode in ('preserve-sign','positive-zero','dynamic'):
            def flush(magnitude):
                exponent = magnitude.bits[fraction_width:]
                has_exponent = c.nonzero(Value(exponent))
                fraction = tuple(c.AND(has_exponent,bit) for bit in magnitude.bits[:fraction_width])
                return Value(fraction+exponent)
            # Preserve-sign and positive-zero give the same comparison.
            a_mag,b_mag = flush(a_mag),flush(b_mag)

        numeric = self.floating_numeric_compare(relation,a_sign,b_sign,a_mag,b_mag)
        if input_mode=='dynamic' and (a_mag,b_mag)!=original:
            ieee = self.floating_numeric_compare(relation,a_sign,b_sign,*original)
            if c.AND(c.XOR(ieee,numeric),c.NOT(c.OR(unordered,poison)))!=0:
                # Only a defined comparison of two values with zero exponents
                # can be affected. At least one must be subnormal and the IEEE
                # predicate must disagree with the predicate for equal values.
                equal_result = int(relation in ('eq','ge','le'))
                exponents = tuple((c.nonzero(Value(magnitude.bits[fraction_width:])),0)
                                  for magnitude in original)
                requirements = ((active,1),(poison,0),(ieee,1-equal_result),*exponents)
                if any(not c.conflicting_requirements(*requirements,
                           (self.floating_is_subnormal(lane.value,fraction_width),1))
                       for lane in (a,b)):
                    raise LLVMError('dynamic input denormal mode is unsupported for constrained comparisons '
                                    'unless the result is provably mode-independent')
        result = c.OR(unordered,numeric) if predicate.startswith('u') else c.AND(c.NOT(unordered),numeric)
        return Scalar(Value((result,)),poison)

    def flush_float_subnormal(self, data, mode, *, fraction_width=None, double_double=False):
        if mode=='ieee': return data
        bits = data.value.bits
        if double_double:
            classes = self.floating_classes(data.value,double_double=True,needed=FLOAT_CLASS_MASKS['sub'])
            high_sign = classes[4] if mode=='preserve-sign' else 0
            zero = self.pack_double_double(Value((0,)*63+(high_sign,)),self.c.const(0,64))
            return self.mux(self.c.OR(classes[4],classes[7]),Scalar(zero,data.poison),data)
        subnormal = self.floating_is_subnormal(data.value,fraction_width)
        if mode=='x86-daz':
            subnormal = self.c.AND(self.x86_mxcsr_daz,subnormal)
        elif mode=='aarch64-fz16':
            subnormal = self.c.AND(self.aarch64_fpcr_context.bits[AARCH64_FZ16_BIT],subnormal)
        sign = bits[-1] if mode in ('preserve-sign','x86-daz','aarch64-fz16') else 0
        zero = Scalar(Value((0,)*(len(bits)-1)+(sign,)),data.poison)
        return self.mux(subnormal,zero,data)

    def finish_float_denormals(self, result, mode, exceptions, *, tiny=None, fraction_width=None, double_double=False):
        if mode!='x86-ftz':
            return self.flush_float_subnormal(result,mode,fraction_width=fraction_width,double_double=double_double)
        if tiny is None: tiny = self.floating_is_subnormal(result.value,fraction_width)
        flush = self.c.AND(self.x86_mxcsr_ftz,tiny)
        if exceptions!=0:
            # SSE signals underflow and inexact even on an exact flushed result.
            self.raise_fp_arithmetic_status(exceptions,result.poison,underflow=flush,inexact=flush)
        bits = result.value.bits
        zero = Scalar(Value((0,)*(len(bits)-1)+(bits[-1],)),result.poison)
        return self.mux(flush,zero,result)

    def shift_right_jam(self, value, amount, *, fan_in=2):
        """Shift right and OR discarded bits into the low bit."""
        c = self.c
        levels = (value.width-1).bit_length()
        for level,enabled in enumerate(amount.bits[:levels]):
            step = 1<<level
            bits = value.bits
            sticky = c.nonzero(Value(bits[:step+1]),fan_in=fan_in)
            shifted = Value((sticky,)+bits[step+1:]+(0,)*step)
            value = c.mux(enabled,shifted,value)
        if amount.width>levels:
            beyond_width = c.nonzero(Value(amount.bits[levels:]))
            sticky_only = Value((c.nonzero(value,fan_in=fan_in),)+(0,)*(value.width-1))
            value = c.mux(beyond_width,sticky_only,value)
        return value

    def normalize_unsigned(self, value, *, fan_in=2):
        """Move the leading one to the top and return the shift distance."""
        c = self.c
        levels = (value.width-1).bit_length()
        distance = [0]*max(1,levels)
        for level in reversed(range(levels)):
            step = 1<<level
            bits = value.bits
            distance[level] = c.NOT(c.nonzero(Value(bits[-step:]),fan_in=fan_in))
            value = c.mux(distance[level],Value((0,)*step+bits[:-step]),value)
        return value,Value(tuple(distance))

    def floating_significand(self, magnitude, fraction_width):
        c = self.c
        exponent = Value(magnitude.bits[fraction_width:])
        hidden = c.nonzero(exponent)
        effective_exponent = c.mux(hidden,exponent,c.const(1,exponent.width))
        return Value(magnitude.bits[:fraction_width]+(hidden,)),effective_exponent

    def check_fp_rounding_state(self, inst, definition, operands, signature):
        name = definition.name
        expected = FP_ROUNDING_INTRINSICS.get(name)
        if name in X86_MXCSR_INTRINSICS:
            if not self.x86_mxcsr:
                raise LLVMError('MXCSR access requires an x86 target')
            expected = 'void',('ptr',)
            self.x86_mxcsr_observed |= name.endswith('.stmxcsr')
        elif name in LOONGARCH_FCSR_INTRINSICS:
            expected = LOONGARCH_FCSR_INTRINSICS[name]
            if not self.loongarch_fcsr:
                raise LLVMError('LoongArch FCSR access requires a hard-float LoongArch target')
            if len(operands)<2 or operands[0].value_kind.name!='constant_int' or operands[0].get_constant_value()>3:
                raise LLVMError('LoongArch FCSR access requires a constant register from 0 to 3')
            self.loongarch_fcsr_observed |= (name=='llvm.loongarch.movfcsr2gr' and operands[0].get_constant_value() in (0,2))
        elif name in ARM_FP_REGISTER_INTRINSICS:
            expected = ARM_FP_REGISTER_INTRINSICS[name]
            if not (self.arm32_fpscr if name.endswith('.fpscr') else self.aarch64_fp_registers):
                raise LLVMError('Arm floating-point register access requires the matching Arm or AArch64 target')
        elif name in AARCH64_FP_SYSREG_INTRINSICS:
            expected = AARCH64_FP_SYSREG_INTRINSICS[name]
            if not self.aarch64_fp_registers:
                raise LLVMError('named floating-point register access requires an AArch64 target')
            _,parameters,_ = call_parts(inst,text=self.metadata_texts[inst])
            slot = re.fullmatch(r'metadata !(\d+)',parameters[0]) if parameters else None
            node = self.metadata_nodes.get(slot[1],()) if slot else ()
            label = re.fullmatch(r'!"([^"]*)"',node[0]) if len(node)==1 else None
            register = AARCH64_FP_SYSREG_NAMES.get(label[1].lower()) if label else None
            if register is None:
                raise LLVMError('AArch64 named floating-point register access requires FPCR or FPSR metadata')
            self.aarch64_fp_sysregs[inst] = register
        elif expected is None:
            operation = FP_ENVIRONMENT_INTRINSIC.fullmatch(name)
            if self.riscv_fcsr_width is not None:
                width = self.riscv_fcsr_width
                if int(operation[3])!=width:
                    raise LLVMError('RISC-V floating-point environment access requires the XLEN integer type')
                self.riscv_fcsr_written |= operation[1]=='set'
            elif self.arm32_fpscr:
                width = 32
            elif self.aarch64_fp_registers and (operation[2]=='mode' or self.c_fenv_abi=='aarch64'):
                width = 32 if operation[2]=='mode' else 64
            elif self.c_x86_fenv and operation[2]=='mode':
                width = 64
                self.x86_mxcsr_observed |= operation[1]=='get'
                if int(operation[3])!=width:
                    raise LLVMError('x86 floating-point mode access requires i64')
            elif self.x86_mxcsr and operation[2]=='env':
                width = 256
                self.x86_mxcsr_observed |= operation[1]=='get' and self.x86_sse_level(inst.function)>0
                if int(operation[3])!=width:
                    raise LLVMError('x86 floating-point environment access requires i256')
            else:
                raise LLVMError('floating-point environment access requires a RISC-V target or a supported Arm or x86 target ABI')
            if int(operation[3])!=width:
                raise LLVMError(f'Arm floating-point environment access requires i{width} for fp{operation[2]}')
            word = f'i{width}'
            expected = (word,()) if operation[1]=='get' else ('void',(word,))
        declared = self.function_signature(definition)
        if ((str(declared[0]),tuple(map(str,declared[1])))!=expected or declared[2]!='ccc' or
                declared[3] or any(declared[4]) or declared!=signature):
            raise LLVMError('floating-point rounding state requires its standard ccc signature')
        self.floating_bits_used = True
        self.floating_bit_intrinsics.add(name)

    def x86_sse_level(self, function):
        # Only distinguish the support for SSE binary32 and SSE2 binary64.
        attributes = self.function_attributes.get(function,'')
        cpu = re.search(r'"target-cpu"="([^"]*)"',attributes)
        cpu = cpu[1] if cpu else ''
        level = 2
        if cpu in X86_CPUS_WITHOUT_SSE or self.x86_32 and cpu in ('','generic'):
            level = 0
        elif cpu in X86_CPUS_WITH_SSE1:
            level = 1
        features = re.search(r'"target-features"="([^"]*)"',attributes)
        if features:
            # Enabling a later ISA can re-enable its prerequisites after -sse.
            for feature in features[1].split(','):
                if feature=='-sse':
                    level = 0
                elif feature=='-sse2':
                    level = min(level,1)
                elif feature=='+sse':
                    level = max(level,1)
                elif X86_SSE2_ENABLE.fullmatch(feature):
                    level = 2
        return level

    def floating_rounding_state(self, name, args, active, function, *, register=None):
        c = self.c
        if name in ARM_FP_REGISTER_INTRINSICS:
            register = name.rsplit('.',1)[-1]
        if register:
            return self.arm_fp_register(register,args,active)
        if name in X86_MXCSR_INTRINSICS:
            return self.x86_mxcsr_transfer(name,args[0],active)
        if name in LOONGARCH_FCSR_INTRINSICS:
            register = c.known(args[0].value)
            self.flag('trap.undefined_behavior',args[0].poison,active)
            active = c.AND(active,c.NOT(args[0].poison))
            if name=='llvm.loongarch.movfcsr2gr':
                if register in (0,3):
                    self.flag('trap.unsupported_rounding_mode',self.rounding_state.bits[2],active)
                return self.read_loongarch_fcsr(register)
            self.write_loongarch_fcsr(args[1],active,register=register)
            return ()
        if environment := FP_ENVIRONMENT_INTRINSIC.fullmatch(name):
            if self.x86_mxcsr and environment[2]=='env':
                typ = self.typed_source(X86_FP_ENV_TYPE)
                packed = self.typed_source('i256')
                include_mxcsr = self.x86_sse_level(function)>0
                if not args:
                    saved = self.read_x86_fp_environment(active,include_mxcsr=include_mxcsr)
                    return self.unpack(self.pack(saved,typ),packed)
                saved, = args
                self.write_x86_fp_environment(self.unpack(self.pack(saved,packed),typ),active,include_mxcsr=include_mxcsr)
                return ()
            if self.c_x86_fenv:
                if not args:
                    control,mxcsr = self.read_x86_fp_mode(active)
                    return Scalar(Value(control.value.bits+(0,)*16+mxcsr.value.bits))
                saved, = args
                control = Scalar(Value(saved.value.bits[:16]),saved.poison)
                mxcsr = Scalar(Value(saved.value.bits[32:]),saved.poison)
                self.write_x86_fp_mode(control,mxcsr,active)
                return ()
            if self.riscv_fcsr_width is None:
                return self.arm_fp_environment(args,active,modes_only=environment[2]=='mode')
            if environment[1]=='get': return self.read_riscv_fcsr(self.riscv_fcsr_width)
            self.write_riscv_fcsr(args[0],active,status='keep' if environment[2]=='mode' else 'replace')
            return ()
        if name=='llvm.get.rounding':
            state = self.x86_x87_rounding if self.x86_mxcsr else self.rounding_state
            if self.riscv_fcsr_written:
                # The RISC-V FLT_ROUNDS lookup maps reserved frm encodings to zero.
                state = c.mux(self.valid_float_rounding(),state,c.const(0,3))
            return Scalar(self.resize(state,32))
        if not args:
            if self.x86_mxcsr:
                reset_environment = name=='llvm.reset.fpenv'
                include_mxcsr = not reset_environment or self.x86_sse_level(function)>0
                self.reset_x86_fp_mode(active,include_mxcsr=include_mxcsr)
                if reset_environment:
                    self.clear_x86_fp_status(active,keep_context=False,include_mxcsr=include_mxcsr)
                    # LLVM resets through FLDENV with a zero tag word.
                    self.x86_x87_empty_tags = c.mux(active,c.const(0,8),self.x86_x87_empty_tags)
                    self.x86_x87_last_operation = tuple(c.mux(active,c.const(0,field.width),field)
                                                        for field in self.x86_x87_last_operation)
                return ()
            if self.arm32_fpscr:
                status = 'replace' if name=='llvm.reset.fpenv' else 'keep'
                self.write_arm_fenv(Scalar(c.const(0,32)),active,status=status)
                return ()
            self.rounding_state = c.mux(active,c.const(1,3),self.rounding_state)
            if self.aarch64_fp_registers:
                mask = AARCH64_FPCR_DEFAULT_PRESERVE if self.c_fenv_abi=='aarch64' else 0
                if name=='llvm.reset.fpmode': mask &= ~AARCH64_FZ16
                control = c.bitwise('and',self.aarch64_fpcr_context,c.const(mask,32))
                self.aarch64_fpcr_context = c.mux(active,control,self.aarch64_fpcr_context)
            if name=='llvm.reset.fpenv':
                self.fp_status = c.mux(active,c.const(0,FP_STATUS_WIDTH),self.fp_status)
                if self.loongarch_fcsr_observed:
                    self.loongarch_fp_causes = c.mux(active,c.const(0,FP_STATUS_WIDTH),self.loongarch_fp_causes)
                if self.aarch64_fp_registers:
                    mask = AARCH64_FPSR_DEFAULT_PRESERVE if self.c_fenv_abi=='aarch64' else 0
                    status = c.bitwise('and',self.aarch64_fpsr_context,c.const(mask,32))
                    self.aarch64_fpsr_context = c.mux(active,status,self.aarch64_fpsr_context)
            return ()
        mode, = args
        valid = c.lt(mode.value,c.const(len(IEEE_ROUNDING_MODES),32))
        self.flag('trap.undefined_behavior',mode.poison,active)
        self.flag('trap.unsupported_rounding_mode',c.NOT(valid),c.AND(active,c.NOT(mode.poison)))
        write = c.AND(active,c.AND(valid,c.NOT(mode.poison)))
        self.rounding_state = c.mux(write,self.resize(mode.value,3),self.rounding_state)
        if self.x86_mxcsr:
            self.x86_x87_rounding = c.mux(write,self.resize(mode.value,3),self.x86_x87_rounding)
        return ()

    def riscv_rounding_encoding(self, mode):
        # LLVM and RISC-V swap codes 0/1 and 2/3. Codes 4–7 keep their bits.
        low,mid,high = mode.bits
        return Value((self.c.XOR(low,self.c.NOT(high)),mid,high))

    def x86_rounding_encoding(self, mode):
        # LLVM toward-zero, nearest, upward, downward map to x86 3, 0, 2, 1.
        c = self.c
        low,high = mode.bits[:2]
        return Value((c.NOT(c.XOR(low,high)),c.NOT(low)))

    def decode_x86_rounding(self, bits):
        low,high = bits
        return Value((self.c.NOT(high),self.c.XOR(low,high),0))

    def reset_x86_fp_mode(self, active, *, include_mxcsr):
        c = self.c
        nearest = c.const(1,3)
        if include_mxcsr:
            self.write_x86_mxcsr_control(c.const(X86_MXCSR_MASKED,32),active)
        self.x86_x87_rounding = c.mux(active,nearest,self.x86_x87_rounding)
        context = c.const(self.x86_x87_default_control & X86_X87_CONTROL_CONTEXT,16)
        self.x86_x87_context = c.mux(active,context,self.x86_x87_context)

    def clear_x86_fp_status(self, active, *, keep_context, include_mxcsr=True):
        c = self.c
        zero = c.const(0,FP_STATUS_WIDTH)
        if include_mxcsr:
            self.fp_status = c.mux(active,zero,self.fp_status)
            self.x86_mxcsr_denormal = c.MUX(active,0,self.x86_mxcsr_denormal)
        self.x86_x87_status = c.mux(active,zero,self.x86_x87_status)
        mask = 0x7f00 if keep_context else 0
        context = c.bitwise('and',self.x86_x87_status_context,c.const(mask,16))
        self.x86_x87_status_context = c.mux(active,context,self.x86_x87_status_context)

    def read_x86_mxcsr(self, active):
        self.flag('trap.unsupported_rounding_mode',self.rounding_state.bits[2],active)
        invalid,divide,overflow,underflow,inexact = self.fp_status.bits
        status = (invalid,self.x86_mxcsr_denormal,divide,overflow,underflow,inexact)
        mode = self.x86_rounding_encoding(self.rounding_state)
        return Scalar(Value(status+(self.x86_mxcsr_daz,)+(1,)*6+mode.bits+(self.x86_mxcsr_ftz,)+(0,)*16))

    def x86_mxcsr_unsupported(self, word):
        c = self.c
        controls = c.bitwise('and',word,c.const(~X86_MXCSR_MODELED_FIELDS,32))
        return c.NOT(c.eq(controls,c.const(X86_MXCSR_MASKED,32)))

    def x86_mxcsr_transfer(self, name, pointer, active):
        c = self.c
        typ = self.typed_source('i32')
        if name.endswith('.stmxcsr'):
            word = self.read_x86_mxcsr(active)
            self.memory_access(pointer,typ,c.AND(active,c.NOT(self.rounding_state.bits[2])),word)
        else:
            word,readable = self.memory_access(pointer,typ,active,probe_load=True)
            self.flag('trap.invalid_memory',c.NOT(readable),active)
            active = c.AND(active,readable)
            self.flag('trap.undefined_behavior',word.poison,active)
            active = c.AND(active,c.NOT(word.poison))
            unsupported = self.x86_mxcsr_unsupported(word.value)
            self.flag('trap.unsupported_fp_control',unsupported,active)
            write = c.AND(active,c.NOT(unsupported))
            self.write_x86_mxcsr_control(word.value,write)
            self.write_x86_mxcsr_status(word.value,write)
        return ()

    def write_x86_mxcsr_control(self, word, write):
        c = self.c
        self.rounding_state = c.mux(write,self.decode_x86_rounding(word.bits[13:15]),self.rounding_state)
        self.x86_mxcsr_daz = c.MUX(write,word.bits[6],self.x86_mxcsr_daz)
        self.x86_mxcsr_ftz = c.MUX(write,word.bits[15],self.x86_mxcsr_ftz)

    def write_x86_mxcsr_status(self, word, write):
        c = self.c
        status = Value(tuple(word.bits[position] for position in X86_FP_STATUS_POSITIONS))
        self.fp_status = c.mux(write,status,self.fp_status)
        self.x86_mxcsr_denormal = c.MUX(write,word.bits[1],self.x86_mxcsr_denormal)

    def read_x86_x87_control(self, active):
        c = self.c
        self.flag('trap.unsupported_rounding_mode',self.x86_x87_rounding.bits[2],active)
        mode = self.x86_rounding_encoding(self.x86_x87_rounding)
        control = Value(c.const(0x7f,10).bits+mode.bits+(0,)*4)
        return Scalar(c.bitwise('or',control,self.x86_x87_context))

    def read_x86_fp_mode(self, active):
        return self.read_x86_x87_control(active),self.read_x86_mxcsr(active)

    def write_x86_fp_mode(self, control, mxcsr, active):
        c = self.c
        poison = control.poison if mxcsr is None else c.OR(control.poison,mxcsr.poison)
        self.flag('trap.undefined_behavior',poison,active)
        active = c.AND(active,c.NOT(poison))
        unmasked = c.NOT(c.eq(self.resize(control.value,6),c.const(-1,6)))
        unsupported = unmasked if mxcsr is None else c.OR(unmasked,self.x86_mxcsr_unsupported(mxcsr.value))
        self.flag('trap.unsupported_fp_control',unsupported,active)
        write = c.AND(active,c.NOT(unsupported))
        x87 = self.decode_x86_rounding(control.value.bits[10:12])
        self.x86_x87_rounding = c.mux(write,x87,self.x86_x87_rounding)
        if mxcsr is not None:
            self.write_x86_mxcsr_control(mxcsr.value,write)
        context = c.bitwise('and',control.value,c.const(X86_X87_CONTROL_CONTEXT,16))
        self.x86_x87_context = c.mux(write,context,self.x86_x87_context)
        return write

    def read_x86_fp_environment(self, active, *, include_mxcsr=True):
        c = self.c
        control = self.read_x86_x87_control(active)
        mxcsr = self.read_x86_mxcsr(active) if include_mxcsr else Scalar(c.const(0,32))
        flags = self.encode_fp_status(self.x86_x87_status,X86_FP_STATUS_POSITIONS,16)
        status = c.bitwise('or',flags,self.x86_x87_status_context)
        # FLDENV restores tag emptiness. FNSTENV classifies the nonempty
        # registers, whose modeled x87 data values are all zero.
        tags = Value(tuple(bit for empty in self.x86_x87_empty_tags.bits for bit in (1,empty)))
        ip,cs,opcode,data,ds = map(Scalar,self.x86_x87_last_operation)
        reserved = Scalar(c.const(-1,16))
        return ((control,reserved),(Scalar(status),reserved),(Scalar(tags),reserved),ip,
                (cs,opcode),data,(ds,reserved),mxcsr)

    def write_x86_fp_environment(self, saved, active, *, libc=False, default=0, include_mxcsr=True):
        c = self.c
        (control,_),(status,_),(tags,_),ip,(cs,opcode),data,(ds,_),mxcsr = saved
        last_operation = ip,cs,opcode,data,ds
        if libc:
            control = self.mux(default,Scalar(c.const(X86_X87_DEFAULT_CONTROL,16)),control)
            # i386 glibc restores precision from the saved control word.
            preserve = X86_X87_CONTROL_CONTEXT
            if self.x86_32: preserve &= ~X86_X87_PRECISION_CONTROL
            modes = c.bitwise('and',control.value,c.const(~preserve,16))
            context = c.bitwise('and',self.x86_x87_context,c.const(preserve,16))
            if not self.x86_32:
                precision = c.mux(default,c.const(X86_X87_PRECISION_CONTROL,16),c.const(0,16))
                context = c.bitwise('or',context,precision)
            control = Scalar(c.bitwise('or',modes,context),control.poison)
            status = self.mux(default,Scalar(c.const(0,16)),status)
            mxcsr = self.mux(default,Scalar(c.const(X86_MXCSR_MASKED,32)),mxcsr)
            last_operation = tuple(self.mux(default,Scalar(c.const(0,field.value.width)),field)
                                   for field in last_operation)
        operands = (status,*last_operation) if libc else (status,tags,*last_operation)
        poison = self.any_poison(operands)
        self.flag('trap.undefined_behavior',poison,active)
        write = self.write_x86_fp_mode(control,mxcsr if include_mxcsr else None,c.AND(active,c.NOT(poison)))
        if include_mxcsr: self.write_x86_mxcsr_status(mxcsr.value,write)
        flags = Value(tuple(status.value.bits[position] for position in X86_FP_STATUS_POSITIONS))
        self.x86_x87_status = c.mux(write,flags,self.x86_x87_status)
        if libc:
            bits = self.x86_x87_status_context.bits
            context = Value(bits[:1]+status.value.bits[1:2]+bits[2:])
        else:
            context = c.bitwise('and',status.value,c.const(X86_X87_STATUS_CONTEXT,16))
            empty = Value(tuple(c.AND(*tags.value.bits[i:i+2]) for i in range(0,16,2)))
            self.x86_x87_empty_tags = c.mux(write,empty,self.x86_x87_empty_tags)
        self.x86_x87_status_context = c.mux(write,context,self.x86_x87_status_context)
        # FNSTENV saves the eleven-bit opcode and clears the remaining bits.
        ip,cs,opcode,data,ds = (part.value for part in last_operation)
        fields = ip,cs,c.bitwise('and',opcode,c.const(0x7ff,16)),data,ds
        self.x86_x87_last_operation = tuple(c.mux(write,new,old) for new,old in zip(fields,self.x86_x87_last_operation))
        return write

    def c_x86_fp_environment(self, name, pointer, active):
        c = self.c
        typ = self.typed_source(X86_32_C_FP_ENV_TYPE if self.x86_32 else X86_FP_ENV_TYPE)
        if name in ('fegetenv','feholdexcept'):
            saved = self.read_x86_fp_environment(active)
            if self.x86_32:
                # i386 glibc uses the saved instruction pointer slot for MXCSR.
                saved = (*saved[:3],saved[-1],*saved[4:7])
            encodable = c.NOT(c.OR(self.rounding_state.bits[2],self.x86_x87_rounding.bits[2]))
            hold = name=='feholdexcept'
            written = self.memory_access(pointer,typ,c.AND(active,encodable),saved,alignment=4,report_write=hold)
            if hold: self.clear_x86_fp_status(written,keep_context=True)
        else:
            default = self.pointer_equal(pointer,self.fenv_sentinel_pointer(-1))
            nomask = self.pointer_equal(pointer,self.fenv_sentinel_pointer(-2))
            self.flag('trap.unsupported_fp_control',nomask,active)
            active = c.AND(active,c.NOT(nomask))
            read = c.AND(active,c.NOT(default))
            saved,readable = self.memory_access(pointer,typ,read,alignment=4,probe_load=True)
            self.flag('trap.invalid_memory',c.NOT(readable),read)
            if self.x86_32:
                # The other last-operation fields are cleared, regardless of the snapshot.
                zero16,zero32 = Scalar(c.const(0,16)),Scalar(c.const(0,32))
                saved = (*saved[:3],zero32,(zero16,zero16),zero32,(zero16,zero16),saved[3])
            old = self.c_fp_status()
            written = self.write_x86_fp_environment(saved,c.AND(active,c.OR(default,readable)),libc=True,default=default)
            if name=='feupdateenv': self.raise_x86_c_exceptions(old,written)

    def c_x86_fp_mode(self, name, pointer, active):
        c = self.c
        if name=='fegetmode':
            control,mxcsr = self.read_x86_fp_mode(active)
            encodable = c.NOT(c.OR(self.rounding_state.bits[2],self.x86_x87_rounding.bits[2]))
            active = c.AND(active,encodable)
            # glibc stores the two register fields and leaves bytes 2–3 alone.
            self.memory_access(pointer,self.typed_source('i16'),active,control,alignment=4)
            slot = self.byte_offset(pointer,Scalar(c.const(4,64)))
            self.memory_access(slot,self.typed_source('i32'),active,mxcsr,alignment=4)
        else:
            default = self.pointer_equal(pointer,self.fenv_sentinel_pointer(-1))
            read = c.AND(active,c.NOT(default))
            typ = self.typed_source('{ i16, i32 }')
            (control,mxcsr),readable = self.memory_access(pointer,typ,read,alignment=4,probe_load=True)
            self.flag('trap.invalid_memory',c.NOT(readable),read)
            control = self.mux(default,Scalar(c.const(X86_X87_DEFAULT_CONTROL,16)),control)
            mxcsr = self.mux(default,Scalar(c.const(X86_MXCSR_MASKED,32)),mxcsr)
            self.write_x86_fp_mode(control,mxcsr,c.AND(active,c.OR(default,readable)))

    def read_riscv_fcsr(self, width):
        # Both environment and mode getters read the whole FCSR.
        flags = self.encode_fp_status(self.fp_status,RISCV_FP_STATUS_POSITIONS,FP_STATUS_WIDTH)
        mode = self.riscv_rounding_encoding(self.rounding_state)
        return Scalar(self.resize(Value(flags.bits+mode.bits),width))

    def write_riscv_fcsr(self, value, active, *, status):
        c = self.c
        self.flag('trap.undefined_behavior',value.poison,active)
        write = c.AND(active,c.NOT(value.poison))
        mode = self.riscv_rounding_encoding(Value(value.value.bits[5:8]))
        self.rounding_state = c.mux(write,mode,self.rounding_state)
        if status!='keep':
            flags = Value(tuple(value.value.bits[position] for position in RISCV_FP_STATUS_POSITIONS))
            if status=='merge': flags = c.bitwise('or',flags,self.fp_status)
            self.fp_status = c.mux(write,flags,self.fp_status)

    def fenv_sentinel_pointer(self, value):
        address = value & ((1<<self.pointer_width)-1)
        return Pointer(self.c.const(0,32),self.c.const(address-self.null_pointer_bits,64))

    def loongarch_rounding_encoding(self, mode):
        # LoongArch swaps LLVM's nearest-even and toward-zero encodings.
        low,high = mode.bits
        return Value((self.c.XOR(low,self.c.NOT(high)),high))

    def read_loongarch_fcsr(self, register):
        c = self.c
        word = c.const(0,32)
        if register in (0,2):
            flags = self.encode_fp_status(self.fp_status,LOONGARCH_FP_STATUS_POSITIONS,32)
            causes = self.encode_fp_status(self.loongarch_fp_causes,LOONGARCH_FP_CAUSE_POSITIONS,32)
            word = c.bitwise('or',flags,causes)
        if register in (0,3):
            mode = self.loongarch_rounding_encoding(self.resize(self.rounding_state,2))
            word = c.bitwise('or',word,Value((0,)*8+mode.bits+(0,)*22))
        return Scalar(word)

    def write_loongarch_fcsr(self, saved, active, *, register=0, modes_only=False):
        c = self.c
        self.flag('trap.undefined_behavior',saved.poison,active)
        write = c.AND(active,c.NOT(saved.poison))
        bits = saved.value.bits
        if register in (0,1):
            # Trap-enable state needs target-specific exception execution.
            enables = c.nonzero(Value(bits[:5]))
            self.flag('trap.unsupported_fp_control',enables,write)
            write = c.AND(write,c.NOT(enables))
        if register in (0,3):
            mode = self.loongarch_rounding_encoding(Value(bits[8:10]))
            self.rounding_state = c.mux(write,self.resize(mode,3),self.rounding_state)
        if register in (0,2) and not modes_only:
            flags = Value(tuple(bits[position] for position in LOONGARCH_FP_STATUS_POSITIONS))
            causes = Value(tuple(bits[position] for position in LOONGARCH_FP_CAUSE_POSITIONS))
            self.fp_status = c.mux(write,flags,self.fp_status)
            self.loongarch_fp_causes = c.mux(write,causes,self.loongarch_fp_causes)
        return write

    def raise_loongarch_c_exceptions(self, mask, active):
        c = self.c
        flags = list(mask.bits)
        flags[FP_INEXACT] = c.OR(flags[FP_INEXACT],c.OR(flags[FP_OVERFLOW],flags[FP_UNDERFLOW]))
        self.raise_fp_status(Value(tuple(flags)),active)
        if self.loongarch_fcsr_observed:
            latest = self.loongarch_fp_causes
            # glibc raises each requested exception in order, with separate
            # instructions for overflow, underflow and inexact.
            for index,raised in enumerate(mask.bits):
                causes = (1<<index) | ((1<<FP_INEXACT) if index in (FP_OVERFLOW,FP_UNDERFLOW) else 0)
                latest = c.mux(raised,c.const(causes,FP_STATUS_WIDTH),latest)
            self.loongarch_fp_causes = c.mux(active,latest,self.loongarch_fp_causes)

    def arm_rounding_control(self):
        # Arm uses RNE/RUP/RDN/RTZ for 0–3, one less than the LLVM code modulo four.
        mode = self.c.add(self.resize(self.rounding_state,2),self.c.const(-1,2))
        return Value((0,)*22+mode.bits+(0,)*8)

    def arm_fp_register(self, register, args, active):
        c = self.c
        if not args:
            if register!='fpsr':
                self.flag('trap.unsupported_rounding_mode',self.rounding_state.bits[2],active)
            if register=='fpscr': return Scalar(self.read_arm_fpscr())
            value = self.read_aarch64_fenv(True) if register=='fpcr' else self.read_aarch64_fpsr()
            return Scalar(self.resize(value.value,64))

        saved, = args
        word = Scalar(self.resize(saved.value,32),saved.poison)
        if register=='fpscr':
            self.write_arm_fenv(word,active,status='replace')
        elif register=='fpcr':
            self.write_aarch64_fenv(word,active,status='keep')
        else:
            self.flag('trap.undefined_behavior',word.poison,active)
            self.write_aarch64_fpsr(word.value,c.AND(active,c.NOT(word.poison)))
        return ()

    def arm_fp_environment(self, args, active, *, modes_only):
        if not args:
            self.flag('trap.unsupported_rounding_mode',self.rounding_state.bits[2],active)
            if self.arm32_fpscr: return Scalar(self.read_arm_fpscr())
            saved = self.read_aarch64_fenv(modes_only)
            if modes_only: return saved
            control,status = saved
            low,high = (status,control) if self.big_endian else (control,status)
            return Scalar(Value(low.value.bits+high.value.bits))

        saved, = args
        status = 'keep' if modes_only else 'replace'
        if self.arm32_fpscr:
            self.write_arm_fenv(saved,active,status=status)
        else:
            if not modes_only:
                low = Scalar(Value(saved.value.bits[:32]),saved.poison)
                high = Scalar(Value(saved.value.bits[32:]),saved.poison)
                saved = (high,low) if self.big_endian else (low,high)
            self.write_aarch64_fenv(saved,active,status=status)
        return ()

    def read_aarch64_fpsr(self):
        flags = self.resize(self.fp_status,32)
        return Scalar(self.c.bitwise('or',self.aarch64_fpsr_context,flags))

    def write_aarch64_fpsr(self, fpsr, write):
        c = self.c
        self.fp_status = c.mux(write,self.resize(fpsr,FP_STATUS_WIDTH),self.fp_status)
        context = c.bitwise('and',fpsr,c.const(ARM_FP_STATUS_CONTEXT,32))
        self.aarch64_fpsr_context = c.mux(write,context,self.aarch64_fpsr_context)

    def read_aarch64_fenv(self, modes_only):
        c = self.c
        control = Scalar(c.bitwise('or',self.aarch64_fpcr_context,self.arm_rounding_control()))
        if modes_only: return control
        return control,self.read_aarch64_fpsr()

    def write_aarch64_fenv(self, saved, active, *, status, sentinel=0, nomask=0):
        c = self.c
        modes_only = status=='keep'
        control = saved if modes_only else saved[0]
        default_control = c.bitwise('and',self.aarch64_fpcr_context,c.const(AARCH64_FPCR_DEFAULT_PRESERVE,32))
        control = self.mux(sentinel,Scalar(default_control),control)
        if not modes_only:
            default_status = c.bitwise('and',self.aarch64_fpsr_context,c.const(AARCH64_FPSR_DEFAULT_PRESERVE,32))
            fpsr = self.mux(sentinel,Scalar(default_status),saved[1])
        poison = control.poison if modes_only else c.OR(control.poison,fpsr.poison)
        self.flag('trap.undefined_behavior',poison,active)
        active = c.AND(active,c.NOT(poison))
        half_control = AARCH64_FZ16 if self.aarch64_half_functions else 0
        unsupported = c.nonzero(c.bitwise('and',control.value,c.const(AARCH64_FPCR_UNSUPPORTED & ~half_control,32)))
        self.flag('trap.unsupported_fp_control',unsupported,active)
        write = c.AND(active,c.NOT(unsupported))
        mode = c.add(Value(control.value.bits[22:24]),c.const(1,2))
        self.rounding_state = c.mux(write,self.resize(mode,3),self.rounding_state)
        context = c.bitwise('and',control.value,c.const(AARCH64_FPCR_CONTEXT | half_control,32))
        self.aarch64_fpcr_context = c.mux(write,context,self.aarch64_fpcr_context)
        if modes_only: return c.const(0,32)

        word = fpsr.value
        if status=='merge':
            # For an ordinary snapshot glibc can re-raise the old flags based
            # on the requested enables, even when the hardware ignores them.
            enables = Value(control.value.bits[8:13])
            reraise = c.nonzero(c.bitwise('and',enables,self.fp_status))
            extra_inexact = c.AND(reraise,c.OR(self.fp_status.bits[FP_OVERFLOW],self.fp_status.bits[FP_UNDERFLOW]))
            flags = c.bitwise('or',self.resize(word,FP_STATUS_WIDTH),self.fp_status)
            word = Value(flags.bits[:FP_INEXACT]+(c.OR(flags.bits[FP_INEXACT],extra_inexact),)+word.bits[FP_STATUS_WIDTH:])
        self.write_aarch64_fpsr(word,write)
        # The modeled hardware reads trap enables as zero. glibc reports the
        # failed enable after installing the sentinel's other state fields.
        failure = 1 if status=='merge' else ARM_FP_EXCEPTION_ENABLES
        return c.mux(c.AND(write,nomask),c.const(failure,32),c.const(0,32))

    def read_arm_fpscr(self):
        # The rounding, IEEE flags and preserved status fields occupy disjoint bits.
        c = self.c
        control = c.bitwise('or',self.arm_fpscr_context,self.arm_rounding_control())
        return c.bitwise('or',control,self.resize(self.fp_status,32))

    def write_arm_fenv(self, saved, active, *, status, sentinel=0, nomask=0, skip_nzcv_only=False):
        c = self.c
        default = c.mux(nomask,c.const(ARM_FP_EXCEPTION_ENABLES,32),c.const(0,32))
        value = self.mux(sentinel,Scalar(default),saved)
        self.flag('trap.undefined_behavior',value.poison,active)
        active = c.AND(active,c.NOT(value.poison))
        old = self.read_arm_fpscr()
        requested = value.value
        if status=='keep':
            modes = c.bitwise('and',requested,c.const(~ARM_FPSCR_STATUS,32))
            requested = c.bitwise('or',modes,c.bitwise('and',old,c.const(ARM_FPSCR_STATUS,32)))
        elif status=='merge':
            requested = c.bitwise('or',requested,self.resize(self.fp_status,32))

        unsupported = c.nonzero(c.bitwise('and',requested,c.const(ARM_FPSCR_UNSUPPORTED,32)))
        self.flag('trap.unsupported_fp_control',unsupported,active)
        write = c.AND(active,c.NOT(unsupported))
        if skip_nzcv_only:
            # glibc skips a VMSR when the difference is confined to NZCV.
            changed = c.bitwise('and',c.bitwise('xor',old,requested),c.const(~ARM_FPSCR_NZCV,32))
            write = c.AND(write,c.OR(c.nonzero(changed),self.rounding_state.bits[2]))
        mode = c.add(Value(requested.bits[22:24]),c.const(1,2))
        self.rounding_state = c.mux(write,self.resize(mode,3),self.rounding_state)
        if status=='keep': return c.const(0,32)

        flags = self.resize(requested,FP_STATUS_WIDTH)
        if status=='merge':
            # An ordinary update can re-raise flags based on the requested
            # enables. A failed FE_NOMASK_ENV update returns before re-raising.
            enables = Value(requested.bits[8:13])
            reraise = c.AND(c.NOT(nomask),c.nonzero(c.bitwise('and',enables,self.fp_status)))
            extra_inexact = c.AND(reraise,c.OR(self.fp_status.bits[FP_OVERFLOW],self.fp_status.bits[FP_UNDERFLOW]))
            flags = Value(flags.bits[:FP_INEXACT]+(c.OR(flags.bits[FP_INEXACT],extra_inexact),))
        self.fp_status = c.mux(write,flags,self.fp_status)
        context = c.bitwise('and',requested,c.const(ARM_FP_STATUS_CONTEXT,32))
        self.arm_fpscr_context = c.mux(write,context,self.arm_fpscr_context)
        failure = 1 if status=='merge' else ARM_FP_EXCEPTION_ENABLES
        return c.mux(c.AND(write,nomask),c.const(failure,32),c.const(0,32))

    def c_fp_environment_library(self, function, args, active):
        c = self.c
        active = self.live(active)
        argument, = function.arguments
        pointer = self.call_argument(args[0],' '.join(a.decode() for a in argument.attributes),active)
        self.flag('trap.undefined_behavior',pointer.poison,active)
        active = c.AND(active,c.NOT(pointer.poison))
        name = self.symbol_key(function)
        if self.c_x86_fenv:
            if name in X86_FP_MODE_LIBRARY: self.c_x86_fp_mode(name,pointer,active)
            else: self.c_x86_fp_environment(name,pointer,active)
            header = self.function_header(function)
            return self.call_argument(Scalar(c.const(0,32)),header[:callee_span(header)[0]],active)
        aarch64 = self.c_fenv_abi=='aarch64'
        arm = self.c_fenv_abi=='arm'
        loongarch = self.c_fenv_abi=='loongarch64'
        modes_only = name in ('fegetmode','fesetmode')
        typ = self.typed_source('{ i32, i32 }' if aarch64 and not modes_only else 'i32')
        result = c.const(0,32)
        if name in ('fegetenv','fegetmode','feholdexcept'):
            hold = name=='feholdexcept'
            if aarch64 or arm or loongarch:
                # The target-independent LLVM rounding API can represent a
                # ties-away mode outside these targets' hardware encodings.
                unencodable = self.rounding_state.bits[2]
                self.flag('trap.unsupported_rounding_mode',unencodable,active)
                active = c.AND(active,c.NOT(unencodable))
                if aarch64: saved = self.read_aarch64_fenv(modes_only)
                elif arm: saved = Scalar(self.read_arm_fpscr())
                else: saved = self.read_loongarch_fcsr(0)
            else:
                saved = self.read_riscv_fcsr(32)
            written = self.memory_access(pointer,typ,active,saved,alignment=4,report_write=hold)
            if hold: self.fp_status = c.mux(written,c.const(0,FP_STATUS_WIDTH),self.fp_status)
        else:
            default = self.pointer_equal(pointer,self.fenv_sentinel_pointer(-1))
            nomask = (self.pointer_equal(pointer,self.fenv_sentinel_pointer(-2))
                      if (aarch64 or arm) and not modes_only else 0)
            if loongarch and not modes_only:
                nomask = self.pointer_equal(pointer,self.fenv_sentinel_pointer(LOONGARCH_FE_NOMASK_ENV))
            sentinel = c.OR(default,nomask)
            read = c.AND(active,c.NOT(sentinel))
            saved,readable = self.memory_access(pointer,typ,read,alignment=4,probe_load=True)
            self.flag('trap.invalid_memory',c.NOT(readable),read)
            write = c.AND(active,c.OR(sentinel,readable))
            status = {'fesetenv':'replace','fesetmode':'keep','feupdateenv':'merge'}[name]
            if aarch64:
                result = self.write_aarch64_fenv(saved,write,status=status,sentinel=sentinel,nomask=nomask)
            elif arm:
                result = self.write_arm_fenv(saved,write,status=status,sentinel=sentinel,nomask=nomask,skip_nzcv_only=True)
            elif loongarch:
                initial = self.fp_status
                replacement = c.mux(nomask,c.const(31,32),c.const(0,32))
                value = self.mux(sentinel,Scalar(replacement),saved)
                written = self.write_loongarch_fcsr(value,write,modes_only=modes_only)
                if status=='merge': self.raise_loongarch_c_exceptions(initial,written)
            else:
                value = self.mux(default,Scalar(c.const(0,32)),saved)
                self.write_riscv_fcsr(value,write,status=status)
        header = self.function_header(function)
        return self.call_argument(Scalar(result),header[:callee_span(header)[0]],active)

    def c_rounding_library(self, function, args, active):
        c = self.c
        active = self.live(active)
        encodings,failure,ties_away = self.c_rounding_abi
        if self.symbol_key(function)=='fegetround':
            if self.riscv_fcsr_written:
                value = self.resize(self.riscv_rounding_encoding(self.rounding_state),32)
            else:
                value = c.const(ties_away,32)
                state = self.x86_x87_rounding if self.x86_mxcsr else self.rounding_state
                for mode,encoding in enumerate(encodings):
                    selected = c.eq(state,c.const(mode,3))
                    value = c.mux(selected,c.const(encoding,32),value)
            result = Scalar(value)
        else:
            argument, = function.arguments
            mode = self.call_argument(args[0],' '.join(a.decode() for a in argument.attributes),active)
            self.flag('trap.undefined_behavior',mode.poison,active)
            valid = 0
            encoded = c.const(0,3)
            for index,encoding in enumerate(encodings):
                matched = c.eq(mode.value,c.const(encoding,32))
                valid = c.OR(valid,matched)
                encoded = c.mux(matched,c.const(index,3),encoded)
            write = c.AND(active,c.AND(valid,c.NOT(mode.poison)))
            self.rounding_state = c.mux(write,encoded,self.rounding_state)
            if self.x86_mxcsr:
                self.x86_x87_rounding = c.mux(write,encoded,self.x86_x87_rounding)
            rejected = (Scalar(mode.value,origins=mode.origins) if failure is None else
                        Scalar(c.const(failure,32)))
            result = self.mux(valid,Scalar(c.const(0,32)),rejected)
        header = self.function_header(function)
        return self.call_argument(result,header[:callee_span(header)[0]],active)

    def raise_fp_status(self, flags, active):
        c = self.c
        self.fp_status = c.mux(active,c.bitwise('or',self.fp_status,flags),self.fp_status)

    @contextmanager
    def x87_float_environment(self, typ, active, *, check_precision=False):
        element = next(iter(typ.elements)) if typ.is_vector else typ
        if not self.x86_mxcsr or str(element)!='x86_fp80':
            yield
            return
        if check_precision:
            c = self.c
            precision = Value(self.x86_x87_context.bits[8:10])
            self.flag('trap.unsupported_fp_control',c.NOT(c.eq(precision,c.const(3,2))),self.live(active))
        rounding,status = self.rounding_state,self.fp_status
        self.rounding_state,self.fp_status = self.x86_x87_rounding,self.x86_x87_status
        try:
            yield
        finally:
            self.x86_x87_status = self.fp_status
            self.rounding_state,self.fp_status = rounding,status

    def raise_x86_denormal_status(self, active, operands, *, suppressed=0):
        if self.x86_mxcsr_observed and operands[0].value.width in (32,64):
            c = self.c
            subnormal = c.nonzero(Value(tuple(self.floating_is_subnormal(lane.value) for lane in operands)))
            defined = c.NOT(c.OR(suppressed,self.any_poison(operands)))
            self.x86_mxcsr_denormal = c.OR(self.x86_mxcsr_denormal,c.AND(active,c.AND(defined,subnormal)))

    def begin_loongarch_fp_operation(self, active):
        if self.loongarch_fcsr_observed and active:
            self.loongarch_fp_events = self.c.const(0,FP_STATUS_WIDTH),0

    def end_loongarch_fp_operation(self):
        if self.loongarch_fp_events is not None:
            flags,active = self.loongarch_fp_events
            self.loongarch_fp_causes = self.c.mux(active,flags,self.loongarch_fp_causes)
            self.loongarch_fp_events = None

    def raise_fp_arithmetic_status(self, active, poison, *, invalid=0, dividebyzero=0, overflow=0,
                                   underflow=0, inexact=0):
        bits = [0]*FP_STATUS_WIDTH
        bits[FP_INVALID],bits[FP_DIVBYZERO] = invalid,dividebyzero
        bits[FP_OVERFLOW],bits[FP_UNDERFLOW],bits[FP_INEXACT] = overflow,underflow,inexact
        c = self.c
        active = c.AND(active,c.NOT(poison))
        flags = Value(tuple(bits))
        self.raise_fp_status(flags,active)
        if self.loongarch_fp_events is not None:
            previous,executed = self.loongarch_fp_events
            events = Value(tuple(c.OR(old,c.AND(active,new)) for old,new in zip(previous.bits,flags.bits)))
            self.loongarch_fp_events = events,c.OR(executed,active)

    def raise_fp_rounded_status(self, active, poison, *, finite, discarded, overflow, tiny=0,
                                invalid=0, dividebyzero=0):
        c = self.c
        lost_precision = c.AND(finite,discarded)
        overflow = c.AND(finite,overflow)
        self.raise_fp_arithmetic_status(active,poison,invalid=invalid,dividebyzero=dividebyzero,
                                        overflow=overflow,underflow=c.AND(lost_precision,tiny),
                                        inexact=c.OR(lost_precision,overflow))

    def write_fp_status(self, flags, mask, active):
        c = self.c
        updated = Value(tuple(c.MUX(select,new,old) for select,new,old in
                              zip(mask.bits,flags.bits,self.fp_status.bits)))
        self.fp_status = c.mux(active,updated,self.fp_status)

    def encode_fp_status(self, flags, positions, width):
        bits = [0]*width
        for bit,position in zip(flags.bits,positions): bits[position] = bit
        return Value(tuple(bits))

    def c_fp_status(self):
        if self.c_x86_fenv:
            return self.c.bitwise('or',self.fp_status,self.x86_x87_status)
        return self.fp_status

    def raise_x86_c_exceptions(self, mask, active):
        # i386 glibc raises all flags in x87. On x86-64 the invalid and
        # divide-by-zero operations instead execute in SSE.
        c = self.c
        if not self.x86_32:
            self.raise_fp_status(Value(mask.bits[:2]+(0,)*3),active)
            mask = Value((0,0)+mask.bits[2:])
        flags = c.bitwise('or',self.x86_x87_status,mask)
        self.x86_x87_status = c.mux(active,flags,self.x86_x87_status)

    def c_fp_status_library(self, function, args, active):
        c = self.c
        active = self.live(active)
        args = [self.call_argument(value,' '.join(a.decode() for a in arg.attributes),active)
                for value,arg in zip(args,function.arguments)]
        poison = self.any_poison(tuple(args))
        self.flag('trap.undefined_behavior',poison,active)
        active = c.AND(active,c.NOT(poison))
        positions,width,extra_inexact = self.c_fp_status_abi
        mask = Value(tuple(args[-1].value.bits[position] for position in positions))
        name = self.symbol_key(function)
        result = c.const(0,32)
        if name=='feclearexcept':
            self.write_fp_status(c.const(0,FP_STATUS_WIDTH),mask,active)
            if self.c_x86_fenv:
                keep = Value(tuple(c.NOT(bit) for bit in mask.bits))
                flags = c.bitwise('and',self.x86_x87_status,keep)
                self.x86_x87_status = c.mux(active,flags,self.x86_x87_status)
                self.x86_x87_status_context = c.mux(active,c.const(0,16),self.x86_x87_status_context)
            if self.loongarch_fcsr_observed:
                keep = Value(tuple(c.NOT(bit) for bit in mask.bits))
                causes = c.bitwise('and',self.loongarch_fp_causes,keep)
                self.loongarch_fp_causes = c.mux(active,causes,self.loongarch_fp_causes)
        elif name=='feraiseexcept' and self.c_fenv_abi=='loongarch64':
            self.raise_loongarch_c_exceptions(mask,active)
        elif name=='feraiseexcept' and self.c_x86_fenv:
            self.raise_x86_c_exceptions(mask,active)
        elif name in ('feraiseexcept','fesetexcept'):
            flags = mask
            if name=='feraiseexcept' and extra_inexact:
                bits = list(mask.bits)
                bits[FP_INEXACT] = c.OR(bits[FP_INEXACT],c.OR(bits[FP_OVERFLOW],bits[FP_UNDERFLOW]))
                flags = Value(tuple(bits))
            self.raise_fp_status(flags,active)
        elif name=='fetestexcept':
            result = self.encode_fp_status(c.bitwise('and',self.c_fp_status(),mask),positions,32)
        else:
            pointer = args[0]
            typ = self.typed_source(f'i{width}')
            if name=='fegetexceptflag':
                selected = self.encode_fp_status(c.bitwise('and',self.c_fp_status(),mask),positions,width)
                self.memory_access(pointer,typ,active,Scalar(selected),alignment=width//8)
            else:
                saved = self.memory_access(pointer,typ,active,alignment=width//8)
                self.flag('trap.undefined_behavior',saved.poison,active)
                flags = Value(tuple(saved.value.bits[position] for position in positions))
                if name=='fesetexceptflag':
                    write = c.AND(active,c.NOT(saved.poison))
                    self.write_fp_status(flags,mask,write)
                    if self.c_x86_fenv:
                        # The x87 word only needs to drop flags cleared by the restore.
                        keep = Value(tuple(c.OR(new,c.NOT(selected)) for new,selected in zip(flags.bits,mask.bits)))
                        x87 = c.bitwise('and',self.x86_x87_status,keep)
                        self.x86_x87_status = c.mux(write,x87,self.x86_x87_status)
                else:
                    result = self.encode_fp_status(c.bitwise('and',flags,mask),positions,32)
        header = self.function_header(function)
        return self.call_argument(Scalar(result),header[:callee_span(header)[0]],active)

    def valid_float_rounding(self):
        return self.c.lt(self.rounding_state,self.c.const(len(IEEE_ROUNDING_MODES),3))

    def current_float_rounding(self, rounding, active=0):
        if rounding!='dynamic': return rounding
        if active and self.riscv_fcsr_written:
            self.flag('trap.unsupported_rounding_mode',self.c.NOT(self.valid_float_rounding()),self.live(active))
        code = self.c.known(self.rounding_state)
        if code is None: return rounding
        # The reserved path has already raised a trap for any executed operation.
        return IEEE_ROUNDING_MODES[code] if code<len(IEEE_ROUNDING_MODES) else 'tonearest'

    def rounding_is(self, rounding, mode):
        if rounding!='dynamic': return int(rounding==mode)
        return self.c.eq(self.rounding_state,self.c.const(IEEE_ROUNDING_MODES.index(mode),3))

    def floating_round_away(self, rounding, sign):
        """Return whether directed rounding increases the result magnitude."""
        if rounding=='upward': return self.c.NOT(sign)
        if rounding=='downward': return sign
        if rounding=='dynamic':
            return self.c.MUX(sign,self.rounding_is(rounding,'downward'),self.rounding_is(rounding,'upward'))
        return 0

    def floating_round_increment(self, significand, rounding, away):
        c = self.c
        sticky,guard,odd = significand.bits[:3]
        if rounding=='tonearest': return c.AND(guard,c.OR(sticky,odd))
        if rounding=='tonearestaway': return guard
        if rounding=='towardzero': return 0
        directed = c.AND(away,c.OR(sticky,guard))
        if rounding!='dynamic': return directed
        even = c.AND(self.rounding_is(rounding,'tonearest'),c.OR(sticky,odd))
        nearest = c.AND(guard,c.OR(even,self.rounding_is(rounding,'tonearestaway')))
        return c.OR(nearest,directed)

    def round_float_significand(self, significand, exponent, exponent_width, subnormal, *, rounding='tonearest', away=0):
        c = self.c
        increment = self.floating_round_increment(significand,rounding,away)
        encoded_exponent = c.mux(subnormal,c.const(0,exponent_width),self.resize(exponent,exponent_width))
        packed = Value(significand.bits[2:-1]+encoded_exponent.bits)
        return c.add_if(packed,c.const(1,packed.width),increment)

    def floating_tiny(self, retained, subnormal, at_boundary, rounding, away):
        if self.fp_tininess_before_rounding:
            return subnormal
        c = self.c
        # Detect tininess after rounding at full precision with an unbounded exponent.
        # Only an exponent one below the normal range can cross it on a carry.
        increment = self.floating_round_increment(retained,rounding,away)
        carry = c.AND(increment,c.eq(Value(retained.bits[2:-1]),c.const(-1,retained.width-3)))
        return c.AND(subnormal,c.NOT(c.AND(at_boundary,carry)))

    def floating_overflow_magnitude(self, infinity, rounding, away, *, infinite_operand=0):
        if rounding in ('tonearest','tonearestaway'):
            return infinity
        c = self.c
        largest_finite = c.const(c.known(infinity)-1,infinity.width)
        infinite = c.OR(away,infinite_operand)
        if rounding=='dynamic':
            nearest = c.OR(self.rounding_is(rounding,'tonearest'),self.rounding_is(rounding,'tonearestaway'))
            infinite = c.OR(nearest,infinite)
        return c.mux(infinite,infinity,largest_finite)

    def floating_cancellation_sign(self, sign, opposite, magnitude, rounding):
        c = self.c
        if rounding=='downward':
            return c.OR(sign,c.AND(opposite,c.NOT(c.nonzero(magnitude))))
        if rounding=='dynamic':
            cancellation = c.AND(opposite,c.NOT(c.nonzero(magnitude)))
            return c.MUX(cancellation,self.rounding_is(rounding,'downward'),sign)
        return c.AND(sign,c.OR(c.NOT(opposite),c.nonzero(magnitude)))

    def floating_binary(self, op, left, right, modes, *, rounding='tonearest', exceptions=0,
                        fraction_width=None):
        if isinstance(left,tuple):
            return tuple(self.floating_binary(op,a,b,modes,rounding=rounding,exceptions=exceptions,
                                              fraction_width=fraction_width)
                         for a,b in zip(left,right))
        if left.value.width==X87_STORAGE_WIDTH:
            return self.x87_arithmetic((left,right),lambda a,b: self.floating_binary(
                op,a,b,modes,rounding=rounding,exceptions=exceptions))
        if op=='fmul':
            return self.floating_multiply(left,right,modes,rounding=rounding,exceptions=exceptions,
                                          fraction_width=fraction_width)
        if op=='fdiv':
            return self.floating_divide(left,right,modes,rounding=rounding,exceptions=exceptions,
                                        fraction_width=fraction_width)
        return self.floating_add(left,right,modes,subtract=op=='fsub',rounding=rounding,exceptions=exceptions,
                                 fraction_width=fraction_width)

    def floating_constrained_arithmetic(self, inst, operation, args, active, exceptions):
        check_precision = operation in FLOAT_BINARY or operation=='sqrt'
        with self.x87_float_environment(inst.type,active,check_precision=check_precision):
            rounding = self.current_float_rounding(self.float_rounding_modes.get(inst,'tonearest'),active)
            fraction_width = self.bfloat_fraction_width(inst.type)
            if operation=='sqrt':
                return self.floating_sqrt(args[0],self.float_sqrt_modes[inst],rounding=rounding,
                                          exceptions=exceptions,fraction_width=fraction_width)
            modes = self.float_arithmetic_modes[inst]
            if operation in FLOAT_FUSED:
                return self.floating_fma(*args,modes,rounding=rounding,exceptions=exceptions,
                                         fraction_width=fraction_width)
            if operation=='frem':
                return self.floating_remainder(*args,modes,widened_binary32=inst in self.remainders_from_binary32,
                                               exceptions=exceptions,fraction_width=fraction_width)
            return self.floating_binary(operation,*args,modes,rounding=rounding,exceptions=exceptions,
                                        fraction_width=fraction_width)

    def floating_add(self, left, right, modes, *, subtract, rounding='tonearest', exceptions=0,
                     fraction_width=None):
        c = self.c
        output_mode,input_mode = modes
        left = self.flush_float_subnormal(left,input_mode,fraction_width=fraction_width)
        right = self.flush_float_subnormal(right,input_mode,fraction_width=fraction_width)
        width = left.value.width
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[width]
        exponent_width = width-fraction_width-1
        max_exponent = c.const(-1,exponent_width)
        a_mag,b_mag = Value(left.value.bits[:-1]),Value(right.value.bits[:-1])
        a_sign,b_sign = left.value.bits[-1],right.value.bits[-1]
        if subtract:
            b_sign = c.NOT(b_sign)
        different_signs = c.XOR(a_sign,b_sign)

        # Subtract magnitudes in decreasing order so the difference is
        # nonnegative. The larger magnitude determines the result sign.
        swap = c.lt(a_mag,b_mag)
        large,small = c.mux(swap,b_mag,a_mag),c.mux(swap,a_mag,b_mag)
        sign = c.MUX(swap,b_sign,a_sign)

        large_sig,exponent = self.floating_significand(large,fraction_width)
        small_sig,small_exponent = self.floating_significand(small,fraction_width)
        # Reserve three low rounding bits and one high carry bit.
        large_sig = Value((0,)*3+large_sig.bits+(0,))
        small_sig = Value((0,)*3+small_sig.bits+(0,))
        distance = c.add(exponent,small_exponent,True)
        # Close exponents align exactly with three extra bits. When
        # alignment needs a sticky bit, cancellation can shift left at most once.
        aligned = self.shift_right_jam(small_sig,distance)
        total = c.add_subtract(large_sig,aligned,different_signs)
        # Round-down changes the sign of exact cancellation, including mixed zeros.
        sign = self.floating_cancellation_sign(sign,different_signs,total,rounding)

        carry = total.bits[-1]
        carried = Value((c.OR(total.bits[0],total.bits[1]),)+total.bits[2:])
        significand = c.mux(carry,carried,Value(total.bits[:-1]))
        exponent = c.add_if(exponent,c.const(1,exponent_width),carry)

        # Normalize after cancellation, stopping at the smallest effective
        # exponent so a result below the normal range stays subnormal.
        for level in reversed(range((significand.width-1).bit_length())):
            step = 1<<level
            bits = significand.bits
            high_zero = c.NOT(c.nonzero(Value(bits[-step:])))
            can_reduce = c.lt(c.const(step,exponent_width),exponent)
            shift = c.AND(high_zero,can_reduce)
            significand = c.mux(shift,Value((0,)*step+bits[:-step]),significand)
            exponent = c.add_if(exponent,c.const(-step,exponent_width),shift)

        sticky,round_bit = significand.bits[:2]
        retained = Value((c.OR(round_bit,sticky),)+significand.bits[2:])
        away = self.floating_round_away(rounding,sign)
        increment = self.floating_round_increment(retained,rounding,away)
        encoded_exponent = c.mux(significand.bits[-1],exponent,c.const(0,exponent_width))
        packed = Value(significand.bits[3:-1]+encoded_exponent.bits)
        rounded = c.add_if(packed,c.const(1,packed.width),increment)

        infinity = Value((0,)*fraction_width+max_exponent.bits)
        a_inf,b_inf = c.eq(a_mag,infinity),c.eq(b_mag,infinity)
        overflow = c.eq(encoded_exponent,max_exponent)
        infinite_operand = c.OR(a_inf,b_inf)
        overflow_magnitude = self.floating_overflow_magnitude(infinity,rounding,away,infinite_operand=infinite_operand)
        magnitude = c.mux(c.OR(overflow,infinite_operand),overflow_magnitude,rounded)
        poison = c.OR(left.poison,right.poison)
        value = Scalar(Value(magnitude.bits+(sign,)),poison,
                       origins=self.merge_origins(left.origins,right.origins))
        a_nan,b_nan = self.floating_is_nan(a_mag,fraction_width),self.floating_is_nan(b_mag,fraction_width)
        input_nan = c.OR(a_nan,b_nan)
        invalid = c.AND(different_signs,c.AND(a_inf,b_inf))
        nan = c.OR(input_nan,invalid)
        preferred_nan = ((1<<(exponent_width+1))-1)<<(fraction_width-1)
        result = self.mux(nan,Scalar(c.const(preferred_nan,width),poison),value)
        if exceptions!=0:
            snan = c.OR(self.floating_is_snan(a_mag,a_nan,fraction_width),self.floating_is_snan(b_mag,b_nan,fraction_width))
            # Same-format addition and subtraction produce exact subnormal results.
            self.raise_x86_denormal_status(exceptions,(left,right),suppressed=nan)
            self.raise_fp_rounded_status(exceptions,poison,finite=c.NOT(c.OR(input_nan,infinite_operand)),
                                         discarded=c.OR(*retained.bits[:2]),overflow=c.OR(overflow,c.eq(rounded,infinity)),
                                         invalid=c.OR(invalid,snan))
        return self.finish_float_denormals(result,output_mode,exceptions,fraction_width=fraction_width)

    def normalized_float_product(self, left, right, fraction_width, exponent_width, *, fan_in=2):
        """Return the exact normalized product and its extended biased exponent."""
        c = self.c
        precision = fraction_width+1
        bias = (1<<(exponent_width-1))-1
        a_sig,a_exp = self.floating_significand(left,fraction_width)
        b_sig,b_exp = self.floating_significand(right,fraction_width)
        if precision>64:
            product = c.widening_mul(a_sig,b_sig)
        else:
            product = c.mul(self.resize(a_sig,2*precision),self.resize(b_sig,2*precision))
        normalized,distance = self.normalize_unsigned(product,fan_in=fan_in)
        # The leading bit is at position 2*precision-1. Extra exponent bits
        # cover products outside the destination format.
        exponent_bits = exponent_width+2
        combined = c.add(self.resize(a_exp,exponent_bits),self.resize(b_exp,exponent_bits))
        biased = c.add(combined,c.const(1-bias,exponent_bits))
        return normalized,c.add(biased,self.resize(distance,exponent_bits),True)

    def floating_multiply(self, left, right, modes, *, rounding='tonearest', exceptions=0,
                          fraction_width=None):
        c = self.c
        output_mode,input_mode = modes
        left = self.flush_float_subnormal(left,input_mode,fraction_width=fraction_width)
        right = self.flush_float_subnormal(right,input_mode,fraction_width=fraction_width)
        width = left.value.width
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[width]
        exponent_width = width-fraction_width-1
        precision = fraction_width+1
        a_mag,b_mag = Value(left.value.bits[:-1]),Value(right.value.bits[:-1])
        sign = c.XOR(left.value.bits[-1],right.value.bits[-1])

        if width in (X87_IMPLICIT_WIDTH,128):
            if c.known(a_mag)==FLOAT_ONE_BITS[width]:
                return self.floating_unit_product(left,right,b_mag,sign,output_mode,exceptions,fraction_width)
            if c.known(b_mag)==FLOAT_ONE_BITS[width]:
                return self.floating_unit_product(left,right,a_mag,sign,output_mode,exceptions,fraction_width)

        normalized,exponent = self.normalized_float_product(a_mag,b_mag,fraction_width,exponent_width)
        exponent_bits = exponent.width
        one = c.const(1,exponent_bits)
        subnormal = c.lt(exponent,one,signed=True)
        extra_shift = c.mux(subnormal,c.add(one,exponent,True),c.const(0,exponent_bits))

        # Retain the output precision, guard bit and sticky bit. Shift tiny
        # products into the subnormal range before rounding them once.
        lower = precision-1
        retained = Value((c.nonzero(Value(normalized.bits[:lower])),)+normalized.bits[lower:])
        significand = self.shift_right_jam(retained,extra_shift)
        away = self.floating_round_away(rounding,sign)
        rounded = self.round_float_significand(significand,exponent,exponent_width,subnormal,rounding=rounding,away=away)

        infinite_exponent = (1<<exponent_width)-1
        infinity = c.const(infinite_exponent<<fraction_width,width-1)
        overflow = c.NOT(c.lt(exponent,c.const(infinite_exponent,exponent_bits),signed=True))
        a_zero,b_zero = c.NOT(c.nonzero(a_mag)),c.NOT(c.nonzero(b_mag))
        a_inf,b_inf = c.eq(a_mag,infinity),c.eq(b_mag,infinity)
        overflow_magnitude = self.floating_overflow_magnitude(infinity,rounding,away)
        magnitude = c.mux(overflow,overflow_magnitude,rounded)
        magnitude = c.mux(c.OR(a_zero,b_zero),c.const(0,width-1),magnitude)
        magnitude = c.mux(c.OR(a_inf,b_inf),infinity,magnitude)
        poison = c.OR(left.poison,right.poison)
        value = Scalar(Value(magnitude.bits+(sign,)),poison,
                       origins=self.merge_origins(left.origins,right.origins))
        invalid = c.OR(c.AND(a_inf,b_zero),c.AND(b_inf,a_zero))
        a_nan,b_nan = self.floating_is_nan(a_mag,fraction_width),self.floating_is_nan(b_mag,fraction_width)
        nan = c.OR(invalid,c.OR(a_nan,b_nan))
        preferred_nan = ((1<<(exponent_width+1))-1)<<(fraction_width-1)
        result = self.mux(nan,Scalar(c.const(preferred_nan,width),poison),value)
        flush_tiny = 0
        if exceptions!=0 or output_mode=='x86-ftz':
            nonfinite = c.OR(nan,c.OR(a_inf,b_inf))
            finite_nonzero = c.NOT(c.OR(nonfinite,c.OR(a_zero,b_zero)))
            tiny = self.floating_tiny(retained,subnormal,c.eq(exponent,c.const(0,exponent_bits)),rounding,away)
            if output_mode=='x86-ftz': flush_tiny = c.AND(finite_nonzero,tiny)
        if exceptions!=0:
            snan = c.OR(self.floating_is_snan(a_mag,a_nan,fraction_width),self.floating_is_snan(b_mag,b_nan,fraction_width))
            self.raise_x86_denormal_status(exceptions,(left,right),suppressed=nan)
            self.raise_fp_rounded_status(exceptions,poison,finite=finite_nonzero,tiny=tiny,
                                         discarded=c.OR(*significand.bits[:2]),overflow=c.OR(overflow,c.eq(rounded,infinity)),
                                         invalid=c.OR(invalid,snan))
        return self.finish_float_denormals(result,output_mode,exceptions,tiny=flush_tiny,
                                           fraction_width=fraction_width)

    def floating_unit_product(self, left, right, magnitude, sign, output_mode, exceptions, fraction_width):
        """Multiplication by a unit magnitude is exact after denormal input handling."""
        c = self.c
        width = left.value.width
        poison = c.OR(left.poison,right.poison)
        nan = self.floating_is_nan(magnitude,fraction_width)
        numeric = Scalar(Value(magnitude.bits+(sign,)),poison,origins=self.merge_origins(left.origins,right.origins))
        preferred_nan = ((1<<(width-fraction_width))-1)<<(fraction_width-1)
        result = self.mux(nan,Scalar(c.const(preferred_nan,width),poison),numeric)
        if exceptions!=0:
            invalid = self.floating_is_snan(magnitude,nan,fraction_width)
            self.raise_fp_arithmetic_status(exceptions,poison,invalid=invalid)
        return self.finish_float_denormals(result,output_mode,exceptions,fraction_width=fraction_width)

    def floating_powi(self, base, exponent, modes, *, rounding='tonearest', exceptions=0,
                      fraction_width=None):
        if isinstance(base,tuple):
            return tuple(self.floating_powi(value,exponent,modes,rounding=rounding,exceptions=exceptions,
                                            fraction_width=fraction_width)
                         for value in base)
        width = base.value.width
        if width==X87_STORAGE_WIDTH:
            return self.x87_arithmetic((base,),lambda lane: self.floating_powi(
                lane,exponent,modes,rounding=rounding,exceptions=exceptions))
        one_bits = BFLOAT_ONE_BITS if fraction_width==BFLOAT_FRACTION_WIDTH else FLOAT_ONE_BITS[width]
        one = Scalar(self.c.const(one_bits,width))
        result,power = one,abs(exponent)
        # Use the compiler-rt order, including a final reciprocal for negative powers.
        while power:
            if power & 1:
                result = self.floating_multiply(result,base,modes,rounding=rounding,exceptions=exceptions,
                                                fraction_width=fraction_width)
            power >>= 1
            if power:
                base = self.floating_multiply(base,base,modes,rounding=rounding,exceptions=exceptions,
                                              fraction_width=fraction_width)
        if exponent<0:
            return self.floating_divide(one,result,modes,rounding=rounding,exceptions=exceptions,
                                        fraction_width=fraction_width)
        return result

    def floating_runtime_powi(self, base, power, modes, exponent_width, signed, *, rounding='tonearest', exceptions=0,
                              fraction_width=None):
        if isinstance(base,tuple):
            return tuple(self.floating_runtime_powi(lane,power,modes,exponent_width,signed,rounding=rounding,
                                                    exceptions=exceptions,fraction_width=fraction_width) for lane in base)
        c = self.c
        width = base.value.width
        if width==X87_STORAGE_WIDTH:
            return self.x87_arithmetic((base,),lambda lane: self.floating_runtime_powi(
                lane,power,modes,exponent_width,signed,rounding=rounding,exceptions=exceptions))
        one_bits = BFLOAT_ONE_BITS if fraction_width==BFLOAT_FRACTION_WIDTH else FLOAT_ONE_BITS[width]
        one = Scalar(c.const(one_bits,width))
        # A computed exponent can already have repeated sign bits, even
        # without a sext instruction at the call site.
        if signed:
            bits = power.value.bits
            while exponent_width>1 and bits[exponent_width-1]==bits[exponent_width-2]:
                exponent_width -= 1
        exponent = Value(power.value.bits[:exponent_width])
        negative = exponent.bits[-1] if signed else 0
        magnitude = c.add_subtract(c.const(0,exponent_width),exponent,negative) if signed else exponent
        if width in (X87_IMPLICIT_WIDTH,128) and modes==('ieee','ieee') and rounding in ('tonearest','tonearestaway'):
            fraction_bits = FLOAT_FRACTION_WIDTHS[width]
            encoded = c.known(Value(base.value.bits[:-1]))
            if encoded is not None and 0<encoded<(0x7fff<<fraction_bits):
                exponent_field,fraction = divmod(encoded,1<<fraction_bits)
                bias = one_bits>>fraction_bits
                factor = None
                if exponent_field and fraction==0:
                    factor = exponent_field-bias
                elif not exponent_field and fraction.bit_count()==1:
                    factor = fraction.bit_length()-bias-fraction_bits
                if factor is not None:
                    return self.floating_powi_power_of_two(base,magnitude,negative,one,factor,rounding,exceptions)
        # Extensions and other integer operations can leave upper bits known zero.
        bits = magnitude.bits
        used = len(bits)
        while used and bits[used-1]==0:
            used -= 1
        result = one
        # Select each multiply in the same low-bit order as the literal path.
        # An unset bit also suppresses the unused factor's poison.
        for index,bit in enumerate(bits[:used]):
            if bit!=0:
                # Only the most negative signed exponent needs the high bit
                # of the magnitude. Its lower bits cannot contribute a product.
                accumulator = one if signed and index+1==exponent_width else result
                product = self.floating_multiply(accumulator,base,modes,rounding=rounding,
                                                 exceptions=c.AND(exceptions,bit),fraction_width=fraction_width)
                result = self.mux(bit,product,result)
            if index+1<used:
                square_active = 0
                if exceptions!=0:
                    # The literal algorithm exits once no exponent bits remain.
                    square_active = c.AND(exceptions,c.nonzero(Value(bits[index+1:used])))
                base = self.floating_multiply(base,base,modes,rounding=rounding,exceptions=square_active,
                                              fraction_width=fraction_width)
        if negative!=0:
            reciprocal = self.floating_divide(one,result,modes,rounding=rounding,
                                              exceptions=c.AND(exceptions,negative),fraction_width=fraction_width)
            result = self.mux(negative,reciprocal,result)
        return result

    def floating_powi_power_of_two(self, base, magnitude, negative, one, factor, rounding, exceptions):
        """Preserve the exponentiation phase and final reciprocal of a nearest-mode power."""
        c = self.c
        width = base.value.width
        fraction_width = FLOAT_FRACTION_WIDTHS[width]
        bias = (1<<(width-fraction_width-2))-1
        max_scale = bias if factor>=0 else bias+fraction_width-1
        limit = max_scale//abs(factor) if factor else (1<<magnitude.width)-1
        exceeded = (c.lt(c.const(limit,magnitude.width),magnitude)
                    if limit<(1<<magnitude.width)-1 else 0)
        scale_width = width-fraction_width
        scale = c.mul(self.resize(magnitude,scale_width),c.const(abs(factor),scale_width))
        invert = negative if factor>=0 else c.NOT(negative)
        scale = c.add_subtract(c.const(0,scale_width),scale,invert)
        infinity = ((1<<(width-fraction_width-1))-1)<<fraction_width
        nonzero = c.nonzero(magnitude)
        active = c.AND(exceptions,nonzero)
        if factor>=0:
            # An overflowing positive phase produces infinity; its reciprocal is zero.
            saturated = c.mux(negative,c.const(0,width),c.const(infinity,width))
            exact = self.floating_ldexp(one,Scalar(scale),('ieee','ieee'))
            if active!=0:
                self.raise_fp_arithmetic_status(active,base.poison,overflow=exceeded,inexact=exceeded)
        else:
            # Ties-away rounds the half-minimum subnormal up. If a square hits
            # that midpoint, the base is already at most 1/4; otherwise the
            # later factors are squares of the base and are at most 1/4.
            midpoint_power,remainder = divmod(max_scale+1,-factor)
            midpoint = (c.eq(magnitude,c.const(midpoint_power,magnitude.width))
                        if rounding=='tonearestaway' and remainder==0 and midpoint_power<1<<magnitude.width else 0)
            saturated = c.mux(negative,c.const(infinity,width),self.resize(Value((midpoint,)),width))
            exact = self.floating_ldexp(one,Scalar(scale,base.poison),('ieee','ieee'),
                                        exceptions=c.AND(active,c.NOT(exceeded)))
            if active!=0:
                self.raise_fp_arithmetic_status(active,base.poison,overflow=c.AND(negative,midpoint),
                                                underflow=exceeded,inexact=exceeded,
                                                dividebyzero=c.AND(negative,c.AND(exceeded,c.NOT(midpoint))))
        payload = c.mux(exceeded,saturated,exact.value)
        sign = c.AND(base.value.bits[-1],magnitude.bits[0])
        result = Scalar(Value(payload.bits[:-1]+(sign,)),base.poison,origins=base.origins)
        return self.mux(nonzero,result,one)

    def floating_fma(self, left, right, addend, modes, *, rounding='tonearest', exceptions=0,
                     fraction_width=None):
        if isinstance(left,tuple):
            return tuple(self.floating_fma(a,b,z,modes,rounding=rounding,exceptions=exceptions,
                                               fraction_width=fraction_width)
                         for a,b,z in zip(left,right,addend))
        if left.value.width==X87_STORAGE_WIDTH:
            return self.x87_arithmetic((left,right,addend),lambda a,b,z: self.floating_fma(
                a,b,z,modes,rounding=rounding,exceptions=exceptions))
        c = self.c
        output_mode,input_mode = modes
        left,right,addend = (self.flush_float_subnormal(value,input_mode,fraction_width=fraction_width)
                            for value in (left,right,addend))
        width = left.value.width
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[width]
        exponent_width = width-fraction_width-1
        a_mag,b_mag,z_mag = (Value(value.value.bits[:-1]) for value in (left,right,addend))
        product_sign = c.XOR(left.value.bits[-1],right.value.bits[-1])
        addend_sign = addend.value.bits[-1]
        subtract = c.XOR(product_sign,addend_sign)

        product,product_exponent = self.normalized_float_product(a_mag,b_mag,fraction_width,exponent_width,fan_in=4)
        exponent_bits = product_exponent.width
        addend_sig,addend_exponent = self.floating_significand(z_mag,fraction_width)
        addend_sig,distance = self.normalize_unsigned(addend_sig,fan_in=4)
        addend_exponent = c.add(self.resize(addend_exponent,exponent_bits),self.resize(distance,exponent_bits),True)
        addend_sig = Value((0,)*(product.width-addend_sig.width)+addend_sig.bits)

        # Keep the full product through cancellation. Order magnitudes so
        # subtraction is nonnegative, with zeros ordered below nonzeros.
        same_exponent = c.eq(product_exponent,addend_exponent)
        smaller_product = c.OR(c.lt(product_exponent,addend_exponent,signed=True),
                               c.AND(same_exponent,c.lt(product,addend_sig)))
        product_zero = c.NOT(product.bits[-1])
        swap = c.OR(product_zero,c.AND(addend_sig.bits[-1],smaller_product))
        large,small = c.mux(swap,addend_sig,product),c.mux(swap,product,addend_sig)
        exponent = c.mux(swap,addend_exponent,product_exponent)
        small_exponent = c.mux(swap,product_exponent,addend_exponent)
        sign = c.MUX(swap,addend_sign,product_sign)

        # When alignment discards bits, cancellation can shift left by at
        # most one place. The low three bits keep that sticky bit below guard.
        large = Value((0,)*3+large.bits+(0,))
        small = Value((0,)*3+small.bits+(0,))
        distance = c.add(exponent,small_exponent,True)
        shift_bits = (small.width-1).bit_length()
        # A larger distance has the same sticky result as the largest shift.
        beyond_width = c.nonzero(Value(distance.bits[shift_bits:]))
        distance = Value(tuple(c.OR(bit,beyond_width) for bit in distance.bits[:shift_bits]))
        aligned = self.shift_right_jam(small,distance,fan_in=4)
        total = c.add_subtract(large,aligned,subtract)
        significand,distance = self.normalize_unsigned(total,fan_in=4)
        nonzero = significand.bits[-1]
        sign = self.floating_cancellation_sign(sign,subtract,Value((nonzero,)),rounding)
        # The top of total is one bit above the aligned hidden bits.
        exponent = c.add(exponent,c.const(1,exponent_bits))
        exponent = c.add(exponent,self.resize(distance,exponent_bits),True)

        one = c.const(1,exponent_bits)
        subnormal = c.lt(exponent,one,signed=True)
        extra_shift = c.mux(subnormal,c.add(one,exponent,True),c.const(0,exponent_bits))
        lower = significand.width-fraction_width-2  # Keep the hidden bit, fraction and guard.
        retained = Value((c.nonzero(Value(significand.bits[:lower]),fan_in=4),)+significand.bits[lower:])
        significand = self.shift_right_jam(retained,extra_shift,fan_in=4)
        away = self.floating_round_away(rounding,sign)
        rounded = self.round_float_significand(significand,exponent,exponent_width,subnormal,rounding=rounding,away=away)

        infinite_exponent = (1<<exponent_width)-1
        infinity = c.const(infinite_exponent<<fraction_width,width-1)
        overflow = c.NOT(c.lt(exponent,c.const(infinite_exponent,exponent_bits),signed=True))
        a_inf,b_inf,z_inf = (c.eq(magnitude,infinity) for magnitude in (a_mag,b_mag,z_mag))
        product_inf = c.OR(a_inf,b_inf)
        overflow_magnitude = self.floating_overflow_magnitude(infinity,rounding,away)
        magnitude = c.mux(overflow,overflow_magnitude,rounded)
        magnitude = c.mux(nonzero,magnitude,c.const(0,width-1))
        magnitude = c.mux(c.OR(product_inf,z_inf),infinity,magnitude)
        sign = c.MUX(product_inf,product_sign,c.MUX(z_inf,addend_sign,sign))

        a_zero,b_zero = c.NOT(c.nonzero(a_mag)),c.NOT(c.nonzero(b_mag))
        invalid_product = c.OR(c.AND(a_inf,b_zero),c.AND(b_inf,a_zero))
        invalid_sum = c.AND(subtract,c.AND(product_inf,z_inf))
        a_nan,b_nan,z_nan = (self.floating_is_nan(magnitude,fraction_width) for magnitude in (a_mag,b_mag,z_mag))
        nan = c.OR(c.OR(invalid_product,invalid_sum),c.OR(c.OR(a_nan,b_nan),z_nan))
        poison = c.OR(c.OR(left.poison,right.poison),addend.poison)
        origins = self.merge_origins(left.origins,right.origins,addend.origins)
        value = Scalar(Value(magnitude.bits+(sign,)),poison,origins=origins)
        preferred_nan = ((1<<(exponent_width+1))-1)<<(fraction_width-1)
        result = self.mux(nan,Scalar(c.const(preferred_nan,width),poison),value)
        flush_tiny = 0
        if exceptions!=0 or output_mode=='x86-ftz':
            input_nan = c.OR(c.OR(a_nan,b_nan),z_nan)
            finite_nonzero = c.AND(nonzero,c.NOT(c.OR(input_nan,c.OR(product_inf,z_inf))))
            tiny = self.floating_tiny(retained,subnormal,c.eq(exponent,c.const(0,exponent_bits)),rounding,away)
            if output_mode=='x86-ftz': flush_tiny = c.AND(finite_nonzero,tiny)
        if exceptions!=0:
            snan = c.nonzero(Value(tuple(self.floating_is_snan(mag,is_nan,fraction_width)
                                        for mag,is_nan in ((a_mag,a_nan),(b_mag,b_nan),(z_mag,z_nan)))))
            no_nan = c.NOT(input_nan)
            invalid = c.OR(snan,c.AND(no_nan,invalid_sum))
            invalid = c.OR(invalid,invalid_product if self.fp_fma_invalid_with_quiet_nan
                           else c.AND(no_nan,invalid_product))
            self.raise_x86_denormal_status(exceptions,(left,right,addend),suppressed=nan)
            self.raise_fp_rounded_status(exceptions,poison,finite=finite_nonzero,tiny=tiny,
                                         discarded=c.OR(*significand.bits[:2]),overflow=c.OR(overflow,c.eq(rounded,infinity)),
                                         invalid=invalid)
        return self.finish_float_denormals(result,output_mode,exceptions,tiny=flush_tiny,
                                           fraction_width=fraction_width)

    def floating_divide(self, left, right, modes, *, rounding='tonearest', exceptions=0,
                        fraction_width=None):
        c = self.c
        output_mode,input_mode = modes
        left = self.flush_float_subnormal(left,input_mode,fraction_width=fraction_width)
        right = self.flush_float_subnormal(right,input_mode,fraction_width=fraction_width)
        width = left.value.width
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[width]
        exponent_width = width-fraction_width-1
        precision = fraction_width+1
        bias = (1<<(exponent_width-1))-1
        a_mag,b_mag = Value(left.value.bits[:-1]),Value(right.value.bits[:-1])
        sign = c.XOR(left.value.bits[-1],right.value.bits[-1])
        a_sig,a_exp = self.floating_significand(a_mag,fraction_width)
        b_sig,b_exp = self.floating_significand(b_mag,fraction_width)
        a_sig,a_shift = self.normalize_unsigned(a_sig)
        b_sig,b_shift = self.normalize_unsigned(b_sig)

        # Normalize the quotient to [1, 2) for nonzero finite operands.
        # Subtract its implicit leading one and generate only the fraction
        # and guard bits. A nonzero final remainder supplies the sticky bit.
        double_numerator = c.lt(a_sig,b_sig)
        numerator = c.mux(double_numerator,Value((0,)+a_sig.bits),self.resize(a_sig,precision+1))
        remainder = c.add(numerator,self.resize(b_sig,precision+1),True)
        # Pair matching sum and carry gates for the wider divider so its
        # contextual lookups fit within the OpenType offset limits.
        divide = c.nonrestoring_fractional_divmod if precision>64 else c.fractional_divmod
        fraction,remainder = divide(self.resize(remainder,precision),b_sig,precision)
        retained = Value((c.nonzero(remainder),)+fraction.bits+(1,))

        exponent_bits = exponent_width+2
        a_effective = c.add(self.resize(a_exp,exponent_bits),self.resize(a_shift,exponent_bits),True)
        b_effective = c.add(self.resize(b_exp,exponent_bits),self.resize(b_shift,exponent_bits),True)
        difference = c.add(a_effective,b_effective,True)
        biased = c.add(difference,c.const(bias,exponent_bits))
        exponent = c.add_if(biased,c.const(-1,exponent_bits),double_numerator)
        one = c.const(1,exponent_bits)
        subnormal = c.lt(exponent,one,signed=True)
        extra_shift = c.mux(subnormal,c.add(one,exponent,True),c.const(0,exponent_bits))
        significand = self.shift_right_jam(retained,extra_shift)
        away = self.floating_round_away(rounding,sign)
        rounded = self.round_float_significand(significand,exponent,exponent_width,subnormal,rounding=rounding,away=away)

        infinite_exponent = (1<<exponent_width)-1
        infinity = c.const(infinite_exponent<<fraction_width,width-1)
        overflow = c.NOT(c.lt(exponent,c.const(infinite_exponent,exponent_bits),signed=True))
        a_zero,b_zero = c.NOT(c.nonzero(a_mag)),c.NOT(c.nonzero(b_mag))
        a_inf,b_inf = c.eq(a_mag,infinity),c.eq(b_mag,infinity)
        overflow_magnitude = self.floating_overflow_magnitude(infinity,rounding,away)
        magnitude = c.mux(overflow,overflow_magnitude,rounded)
        magnitude = c.mux(c.OR(a_zero,b_inf),c.const(0,width-1),magnitude)
        # Infinite dividends and zero divisors use infinity in every rounding mode.
        magnitude = c.mux(c.OR(a_inf,b_zero),infinity,magnitude)
        poison = c.OR(left.poison,right.poison)
        value = Scalar(Value(magnitude.bits+(sign,)),poison,
                       origins=self.merge_origins(left.origins,right.origins))
        invalid = c.OR(c.AND(a_zero,b_zero),c.AND(a_inf,b_inf))
        a_nan,b_nan = self.floating_is_nan(a_mag,fraction_width),self.floating_is_nan(b_mag,fraction_width)
        nan = c.OR(invalid,c.OR(a_nan,b_nan))
        preferred_nan = ((1<<(exponent_width+1))-1)<<(fraction_width-1)
        result = self.mux(nan,Scalar(c.const(preferred_nan,width),poison),value)
        flush_tiny = 0
        if exceptions!=0 or output_mode=='x86-ftz':
            a_finite_nonzero = c.NOT(c.OR(c.OR(a_nan,a_inf),a_zero))
            b_finite_nonzero = c.NOT(c.OR(c.OR(b_nan,b_inf),b_zero))
            finite_nonzero = c.AND(a_finite_nonzero,b_finite_nonzero)
            tiny = self.floating_tiny(retained,subnormal,c.eq(exponent,c.const(0,exponent_bits)),rounding,away)
            if output_mode=='x86-ftz': flush_tiny = c.AND(finite_nonzero,tiny)
        if exceptions!=0:
            snan = c.OR(self.floating_is_snan(a_mag,a_nan,fraction_width),self.floating_is_snan(b_mag,b_nan,fraction_width))
            dividebyzero = c.AND(a_finite_nonzero,b_zero)
            self.raise_x86_denormal_status(exceptions,(left,right),suppressed=c.OR(nan,dividebyzero))
            self.raise_fp_rounded_status(exceptions,poison,finite=finite_nonzero,tiny=tiny,
                                         discarded=c.OR(*significand.bits[:2]),overflow=c.OR(overflow,c.eq(rounded,infinity)),
                                         invalid=c.OR(invalid,snan),dividebyzero=dividebyzero)
        return self.finish_float_denormals(result,output_mode,exceptions,tiny=flush_tiny,
                                           fraction_width=fraction_width)

    def raise_fp_remainder_status(self, active, left, right, *, fraction_width=None):
        c = self.c
        width = left.value.width
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[width]
        infinity = c.const(((1<<(width-fraction_width-1))-1)<<fraction_width,width-1)
        a_mag,b_mag = Value(left.value.bits[:-1]),Value(right.value.bits[:-1])
        a_nan,b_nan = self.floating_is_nan(a_mag,fraction_width),self.floating_is_nan(b_mag,fraction_width)
        snan = c.OR(self.floating_is_snan(a_mag,a_nan,fraction_width),self.floating_is_snan(b_mag,b_nan,fraction_width))
        domain_error = c.OR(c.eq(a_mag,infinity),c.NOT(c.nonzero(b_mag)))
        invalid = c.OR(snan,c.AND(c.NOT(c.OR(a_nan,b_nan)),domain_error))
        # A defined floating remainder is exact, including subnormal results.
        self.raise_fp_arithmetic_status(active,c.OR(left.poison,right.poison),invalid=invalid)

    def floating_remainder(self, left, right, modes, *, widened_binary32=False, exceptions=0,
                           fraction_width=None):
        first_lane = left[0] if isinstance(left,tuple) else left
        x87 = first_lane.value.width==X87_STORAGE_WIDTH
        if isinstance(left,tuple) and (x87 or not widened_binary32):
            return tuple(self.floating_remainder(a,b,modes,widened_binary32=widened_binary32,
                                                  exceptions=exceptions,fraction_width=fraction_width)
                         for a,b in zip(left,right))
        if x87:
            return self.x87_arithmetic((left,right),lambda a,b: self.floating_remainder(
                a,b,modes,widened_binary32=widened_binary32,exceptions=exceptions))
        if widened_binary32:
            # The exact remainder of two binary32 values also fits binary32.
            # Binary32 subnormals are normal in the wider format, so the
            # internal conversions and remainder preserve them in IEEE mode.
            if exceptions!=0:
                lanes = zip(left,right) if isinstance(left,tuple) else ((left,right),)
                for a,b in lanes:
                    self.raise_fp_remainder_status(exceptions,a,b)
            ieee = ('ieee','ieee')
            operands = [self.floating_convert(value,ieee,result_width=32) for value in (left,right)]
            remainder = self.floating_remainder(*operands,ieee)
            return self.floating_convert(remainder,ieee,result_width=first_lane.value.width)
        c = self.c
        output_mode,input_mode = modes
        left = self.flush_float_subnormal(left,input_mode,fraction_width=fraction_width)
        right = self.flush_float_subnormal(right,input_mode,fraction_width=fraction_width)
        if exceptions!=0:
            self.raise_fp_remainder_status(exceptions,left,right,fraction_width=fraction_width)
        width = left.value.width
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[width]
        if width in (64,X87_IMPLICIT_WIDTH,128):
            return self.floating_remainder_literal(left,right,output_mode,fraction_width)
        exponent_width = width-fraction_width-1
        infinite_exponent = (1<<exponent_width)-1
        a_mag,b_mag = Value(left.value.bits[:-1]),Value(right.value.bits[:-1])
        sign = left.value.bits[-1]
        a_significand,a_exponent = self.floating_significand(a_mag,fraction_width)
        b_significand,b_exponent = self.floating_significand(b_mag,fraction_width)

        # Reduce in units of the divisor's least significant bit. For finite
        # magnitudes |a| >= |b| > 0 the effective exponents start at 1, even
        # for subnormals, and end at the exponent just below infinity.
        gap = c.add(a_exponent,b_exponent,True)
        max_gap = infinite_exponent-2
        dividend = self.shift('shl',self.resize(a_significand,fraction_width+1+max_gap),gap)
        remainder = c.unsigned_remainder(dividend,b_significand)
        packed = self.pack_floating_remainder(remainder,b_exponent,sign)
        poison = c.OR(left.poison,right.poison)
        origins = self.merge_origins(left.origins,right.origins)
        result = self.mux(c.lt(a_mag,b_mag),Scalar(left.value,poison,origins=left.origins),
                          Scalar(packed,poison,origins=origins))

        infinity = c.const(infinite_exponent<<fraction_width,width-1)
        bad_dividend = c.NOT(c.lt(a_mag,infinity))
        bad_divisor = c.OR(c.NOT(c.nonzero(b_mag)),self.floating_is_nan(b_mag,fraction_width))
        preferred_nan = ((1<<(exponent_width+1))-1)<<(fraction_width-1)
        result = self.mux(c.OR(bad_dividend,bad_divisor),Scalar(c.const(preferred_nan,width),poison),result)
        return self.flush_float_subnormal(result,output_mode,fraction_width=fraction_width)

    def pack_floating_remainder(self, remainder, unit_exponent, sign):
        c = self.c
        exponent_width = unit_exponent.width
        width = exponent_width+1
        significand,distance = self.normalize_unsigned(remainder)
        exponent = c.add(self.resize(unit_exponent,width),self.resize(distance,width),True)
        one = c.const(1,width)
        subnormal = c.lt(exponent,one,signed=True)
        shift = c.mux(subnormal,c.add(one,exponent,True),c.const(0,width))
        # The unit of the remainder is at least the smallest subnormal.
        # Re-encoding therefore never requires rounding.
        significand = self.shift('shr_u',significand,shift)
        normal = c.AND(significand.bits[-1],c.NOT(subnormal))
        encoded_exponent = c.mux(normal,self.resize(exponent,exponent_width),c.const(0,exponent_width))
        return Value(significand.bits[:-1]+encoded_exponent.bits+(sign,))

    def floating_remainder_literal(self, left, right, output_mode, fraction_width):
        c = self.c
        width = left.value.width
        exponent_width = width-fraction_width-1
        a_mag,b_mag = Value(left.value.bits[:-1]),Value(right.value.bits[:-1])
        divisor = c.known(b_mag)
        poison = c.OR(left.poison,right.poison)
        infinity = ((1<<exponent_width)-1)<<fraction_width
        nan = Scalar(c.const(infinity|(1<<(fraction_width-1)),width),poison)
        if divisor==0 or divisor>infinity:
            return nan

        result = Scalar(left.value,poison,origins=left.origins)
        if divisor!=infinity:
            a_significand,a_exponent = self.floating_significand(a_mag,fraction_width)
            encoded_exponent = divisor>>fraction_width
            hidden_bit = 1<<fraction_width
            divisor_significand = (divisor & (hidden_bit-1)) | (hidden_bit if encoded_exponent else 0)
            trailing_zeros = (divisor_significand & -divisor_significand).bit_length()-1
            odd_divisor = divisor_significand>>trailing_zeros
            unit = (encoded_exponent or 1)+trailing_zeros
            if odd_divisor==1:
                # Only dividend bits strictly below the divisor's unit remain.
                unit_width = exponent_width+1
                effective_exponent = self.resize(a_exponent,unit_width)
                retained = Value(tuple(c.AND(bit,c.lt(effective_exponent,c.const(max(0,unit-i),unit_width)))
                                       for i,bit in enumerate(a_significand.bits)))
            else:
                retained,a_exponent = self.reduce_literal_float_divisor(a_significand,a_exponent,odd_divisor,unit)
            packed = self.pack_floating_remainder(retained,a_exponent,left.value.bits[-1])
            remainder = Scalar(packed,poison,origins=self.merge_origins(left.origins,right.origins))
            result = self.mux(c.lt(a_mag,b_mag),result,remainder)
        result = self.mux(c.lt(a_mag,c.const(infinity,width-1)),result,nan)
        return self.flush_float_subnormal(result,output_mode)

    def reduce_literal_float_divisor(self, significand, exponent, odd_divisor, unit):
        c = self.c
        # The divisor is odd_divisor * 2**unit in the same biased units as
        # the dividend significand. When the dividend unit is smaller, its
        # low bits are already below the divisor and bypass the reduction.
        unit_width = exponent.width+1
        exponent_wide = self.resize(exponent,unit_width)
        divisor_unit = c.const(unit,unit_width)
        smaller_unit = c.lt(exponent_wide,divisor_unit)
        zero = c.const(0,unit_width)
        shift = c.mux(smaller_unit,c.add(divisor_unit,exponent_wide,True),zero)
        modulus_width = odd_divisor.bit_length()
        # A dividend smaller than the divisor bypasses this result. In all
        # other finite cases shift is at most the divisor's trailing zeros.
        shift_width = (significand.width-modulus_width).bit_length()
        shift = self.resize(shift,shift_width)
        high = self.shift('shr_u',significand,shift)
        low = c.bitwise('xor',significand,self.shift('shl',high,shift))

        modulus = c.const(odd_divisor,modulus_width)
        residue = c.unsigned_remainder(high,modulus)
        scale = c.mux(smaller_unit,zero,c.add(exponent_wide,divisor_unit,True))
        # Multiply the bounded residue by 2**scale modulo the literal odd
        # divisor. Each live exponent bit uses a precomputed constant factor.
        max_finite_exponent = (1<<exponent.width)-2
        scale_width = max(0,max_finite_exponent-unit).bit_length()
        for i,bit in enumerate(scale.bits[:scale_width]):
            factor = pow(2,1<<i,odd_divisor)
            if factor==1 or bit==0: continue
            product_width = 2*modulus_width
            product = c.mul(self.resize(residue,product_width),c.const(factor,product_width))
            residue = c.mux(bit,c.unsigned_remainder(product,modulus),residue)

        reduced = self.shift('shl',self.resize(residue,significand.width),shift)
        remainder = c.bitwise('or',low,reduced)
        remainder_exponent = self.resize(c.mux(smaller_unit,exponent_wide,divisor_unit),exponent.width)
        return remainder,remainder_exponent

    def floating_ldexp(self, data, scale, modes, *, quiet_nan=False, rounding='tonearest', exceptions=0,
                       fraction_width=None):
        if isinstance(data,tuple):
            return tuple(self.floating_ldexp(lane,exponent,modes,quiet_nan=quiet_nan,rounding=rounding,
                                             exceptions=exceptions,fraction_width=fraction_width)
                         for lane,exponent in zip(data,scale))
        if data.value.width==X87_STORAGE_WIDTH:
            return self.x87_arithmetic((data,),lambda value: self.floating_ldexp(
                value,scale,modes,quiet_nan=quiet_nan,rounding=rounding,exceptions=exceptions))
        c = self.c
        output_mode,input_mode = modes
        data = self.flush_float_subnormal(data,input_mode,fraction_width=fraction_width)
        width = data.value.width
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[width]
        exponent_width = width-fraction_width-1
        magnitude = Value(data.value.bits[:-1])
        sign = data.value.bits[-1]
        significand,input_exponent = self.floating_significand(magnitude,fraction_width)
        significand,distance = self.normalize_unsigned(significand)
        base_width = exponent_width+1
        base = c.add(self.resize(input_exponent,base_width),self.resize(distance,base_width),True)

        # Leave room for the sum of two signed exponents and the underflow shift.
        exponent_bits = max(base_width,scale.value.width)+1
        exponent = c.add(self.resize(base,exponent_bits,signed=True),
                         self.resize(scale.value,exponent_bits,signed=True))
        one = c.const(1,exponent_bits)
        subnormal = c.lt(exponent,one,signed=True)
        shift = c.mux(subnormal,c.add(one,exponent,True),c.const(0,exponent_bits))
        retained = Value((0,0)+significand.bits)
        away = self.floating_round_away(rounding,sign)
        shifted = self.shift_right_jam(retained,shift)
        rounded = self.round_float_significand(
            shifted,exponent,exponent_width,subnormal,rounding=rounding,away=away)

        infinite_exponent = (1<<exponent_width)-1
        infinity = c.const(infinite_exponent<<fraction_width,width-1)
        overflow_magnitude = self.floating_overflow_magnitude(infinity,rounding,away)
        overflow = c.NOT(c.lt(exponent,c.const(infinite_exponent,exponent_bits),signed=True))
        result_magnitude = c.mux(overflow,overflow_magnitude,rounded)
        poison = c.OR(data.poison,scale.poison)
        origins = self.merge_origins(data.origins,scale.origins)
        result = Scalar(Value(result_magnitude.bits+(sign,)),poison,origins=origins)

        # Zeros, infinities and NaN payloads pass through. The constrained form
        # also quiets signaling NaNs. Neither path suppresses operand poison.
        special = c.OR(c.NOT(significand.bits[-1]),
                       c.eq(Value(magnitude.bits[fraction_width:]),c.const(infinite_exponent,exponent_width)))
        if exceptions!=0:
            nan = self.floating_is_nan(magnitude,fraction_width)
            invalid = self.floating_is_snan(magnitude,nan,fraction_width)
            # Scaling by a power of two is exact with an unbounded exponent.
            self.raise_fp_rounded_status(exceptions,poison,finite=c.NOT(special),tiny=subnormal,
                                         discarded=c.OR(*shifted.bits[:2]),overflow=overflow,invalid=invalid)
        original = Scalar(data.value,poison,origins=data.origins)
        if quiet_nan:
            original = self.quiet_float_nan(original,fraction_width)
        return self.flush_float_subnormal(self.mux(special,original,result),output_mode,fraction_width=fraction_width)

    def quiet_float_nan(self, data, fraction_width=None):
        """Set the quiet bit of a NaN without changing its sign or payload."""
        bits = data.value.bits
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[data.value.width]
        quiet_bit = fraction_width-1
        nan = self.floating_is_nan(Value(bits[:-1]),fraction_width)
        quieted = Value(bits[:quiet_bit]+(self.c.OR(bits[quiet_bit],nan),)+bits[quiet_bit+1:])
        return Scalar(quieted,data.poison,origins=data.origins)

    def floating_canonicalize(self, data, modes, *, fraction_width=None):
        if isinstance(data,tuple):
            return tuple(self.floating_canonicalize(lane,modes,fraction_width=fraction_width) for lane in data)
        if data.value.width==X87_STORAGE_WIDTH:
            implicit,unsupported = self.unpack_x87(data.value)
            numeric = self.floating_canonicalize(Scalar(implicit,data.poison,origins=data.origins),modes)
            canonical = Scalar(self.pack_x87(numeric.value),numeric.poison,origins=numeric.origins)
            # x87 canonicalizes unsupported encodings to its negative quiet NaN.
            indefinite = Scalar(self.c.const(0xffffc000000000000000,X87_STORAGE_WIDTH),data.poison)
            return self.mux(unsupported,indefinite,canonical)
        output_mode,input_mode = modes
        data = self.flush_float_subnormal(data,input_mode,fraction_width=fraction_width)
        return self.flush_float_subnormal(self.quiet_float_nan(data,fraction_width),output_mode,
                                          fraction_width=fraction_width)

    def floating_frexp(self, data, input_mode, exponent_result_width, *, fraction_width=None):
        if isinstance(data,tuple):
            fractions,exponents = zip(*(self.floating_frexp(lane,input_mode,exponent_result_width,
                                                            fraction_width=fraction_width) for lane in data))
            return fractions,exponents
        if data.value.width==X87_STORAGE_WIDTH:
            implicit,_ = self.unpack_x87(data.value)
            fraction,exponent = self.floating_frexp(Scalar(implicit,data.poison,origins=data.origins),
                                                     input_mode,exponent_result_width)
            return Scalar(self.pack_x87(fraction.value),fraction.poison,origins=fraction.origins),exponent
        c = self.c
        data = self.flush_float_subnormal(data,input_mode,fraction_width=fraction_width)
        width = data.value.width
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[width]
        exponent_width = width-fraction_width-1
        bias = (1<<(exponent_width-1))-1
        magnitude = Value(data.value.bits[:-1])
        sign = data.value.bits[-1]
        significand,biased = self.floating_significand(magnitude,fraction_width)
        significand,distance = self.normalize_unsigned(significand)
        encoded_fraction = Value(significand.bits[:-1]+c.const(bias-1,exponent_width).bits+(sign,))
        fraction = Scalar(encoded_fraction,data.poison,origins=data.origins)

        # The normalized fraction has an unbiased exponent of -1.
        # The integer result therefore adds one to the input's exponent.
        exponent_bits = exponent_width+1
        base = c.add(self.resize(biased,exponent_bits),self.resize(distance,exponent_bits),True)
        exponent = c.add(base,c.const(1-bias,exponent_bits))
        exponent = self.resize(exponent,exponent_result_width,signed=True)
        nonfinite = c.eq(Value(magnitude.bits[fraction_width:]),c.const(-1,exponent_width))
        special = c.OR(nonfinite,c.NOT(significand.bits[-1]))
        special_fraction = self.quiet_float_nan(data,fraction_width)
        # Zero is required for zero inputs and is a valid choice for nonfinite inputs.
        exponent = c.mux(special,c.const(0,exponent_result_width),exponent)
        return self.mux(special,special_fraction,fraction),Scalar(exponent,data.poison)

    def floating_sqrt(self, data, input_mode, *, rounding='tonearest', exceptions=0,
                      fraction_width=None):
        if isinstance(data,tuple):
            return tuple(self.floating_sqrt(lane,input_mode,rounding=rounding,exceptions=exceptions,
                                            fraction_width=fraction_width) for lane in data)
        if data.value.width==X87_STORAGE_WIDTH:
            return self.x87_arithmetic((data,),lambda lane: self.floating_sqrt(
                lane,input_mode,rounding=rounding,exceptions=exceptions))
        c = self.c
        data = self.flush_float_subnormal(data,input_mode,fraction_width=fraction_width)
        width = data.value.width
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[width]
        exponent_width = width-fraction_width-1
        precision = fraction_width+1
        bias = (1<<(exponent_width-1))-1
        magnitude = Value(data.value.bits[:-1])
        sign = data.value.bits[-1]
        significand,biased = self.floating_significand(magnitude,fraction_width)
        significand,distance = self.normalize_unsigned(significand)
        exponent_bits = exponent_width+1
        unbiased = c.add(self.resize(biased,exponent_bits),c.const(-bias,exponent_bits))
        exponent = c.add(unbiased,self.resize(distance,exponent_bits),True)
        half_exponent = Value(exponent.bits[1:])
        result_exponent = c.add(half_exponent,c.const(bias,exponent_width))

        # An odd exponent doubles the normalized significand before taking
        # the root. Scale the radicand so the root includes one guard bit.
        radicand = c.mux(exponent.bits[0],Value((0,)*(precision+2)+significand.bits),
                        Value((0,)*(precision+1)+significand.bits+(0,)))
        root,remainder = c.unsigned_sqrtrem(radicand)
        retained = Value((c.nonzero(remainder),)+root.bits)
        # Even the smallest nonzero input has a normal square root.
        rounded = self.round_float_significand(
            retained,result_exponent,exponent_width,0,rounding=rounding,away=self.rounding_is(rounding,'upward'))
        value = Scalar(Value(rounded.bits+(0,)),data.poison,origins=data.origins)
        zero = c.NOT(c.nonzero(magnitude))
        infinity = c.const(((1<<exponent_width)-1)<<fraction_width,width-1)
        result = self.mux(c.OR(zero,c.eq(magnitude,infinity)),data,value)
        negative = c.AND(sign,c.NOT(zero))
        nan = self.floating_is_nan(magnitude,fraction_width)
        invalid = c.OR(negative,nan)
        if exceptions!=0:
            snan = c.AND(nan,c.NOT(magnitude.bits[fraction_width-1]))
            invalid_input = c.OR(snan,c.AND(negative,c.NOT(nan)))
            finite = c.lt(magnitude,infinity)
            inexact = c.AND(c.AND(c.NOT(sign),finite),c.OR(*retained.bits[:2]))
            self.raise_x86_denormal_status(exceptions,(data,),suppressed=invalid_input)
            self.raise_fp_arithmetic_status(exceptions,data.poison,invalid=invalid_input,inexact=inexact)
        preferred_nan = ((1<<(exponent_width+1))-1)<<(fraction_width-1)
        return self.mux(invalid,Scalar(c.const(preferred_nan,width),data.poison),result)

    def floating_round(self, operation, data, input_mode, *, exceptions=0, signal_inexact=False,
                       fraction_width=None):
        if operation=='dynamic':
            rounding = self.current_float_rounding(operation)
            operation = INTEGRAL_ROUNDING_POLICIES.get(rounding,rounding)
        if isinstance(data,tuple):
            return tuple(self.floating_round(operation,lane,input_mode,exceptions=exceptions,
                                             signal_inexact=signal_inexact,fraction_width=fraction_width) for lane in data)
        if data.value.width==X87_STORAGE_WIDTH:
            return self.x87_arithmetic((data,),lambda value: self.floating_round(
                operation,value,input_mode,exceptions=exceptions,signal_inexact=signal_inexact))
        c = self.c
        data = self.flush_float_subnormal(data,input_mode,fraction_width=fraction_width)
        bits = data.value.bits
        width = data.value.width
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[width]
        fraction,exponent = Value(bits[:fraction_width]),Value(bits[fraction_width:-1])
        magnitude,sign = Value(bits[:-1]),bits[-1]
        if operation=='exact':
            # Preserve the input bits and origins, except for the same
            # preferred NaN selected by the general rounding path.
            nan = self.floating_is_nan(magnitude,fraction_width)
            preferred_nan = ((1<<(exponent.width+1))-1)<<(fraction_width-1)
            original = Scalar(data.value,data.poison,origins=data.origins)
            return self.mux(nan,Scalar(c.const(preferred_nan,width),data.poison),original)
        bias = (1<<(exponent.width-1))-1
        below_one = c.lt(exponent,c.const(bias,exponent.width))
        integral = c.NOT(c.lt(exponent,c.const(bias+fraction_width,exponent.width)))

        # When a magnitude is at least one and may have fractional bits,
        # locate the lowest integer bit and clear the bits below it.
        count_width = fraction_width.bit_length()
        distance = c.add(c.const(bias+fraction_width,count_width),self.resize(exponent,count_width),True)
        unit = self.shift('shl',c.const(1,fraction_width+1),distance)
        low_mask = c.add(self.resize(unit,fraction_width),c.const(-1,fraction_width))
        truncated = Value(tuple(c.MUX(remove,0,bit) for bit,remove in zip(fraction.bits,low_mask.bits)))
        increment,small_one = 0,0
        if operation in ('floor','ceil'):
            direction = sign if operation=='floor' else c.NOT(sign)
            increment = c.AND(direction,c.nonzero(c.bitwise('and',fraction,low_mask)))
            small_one = c.AND(direction,c.nonzero(magnitude))
        elif operation!='trunc':
            halfway = Value(unit.bits[1:])
            guard = c.nonzero(c.bitwise('and',fraction,halfway))
            half_or_more = c.NOT(c.lt(exponent,c.const(bias-1,exponent.width)))
            if operation=='round':
                increment,small_one = guard,half_or_more
            else:
                # Exclude the halfway bit from the discarded bits.
                sticky_mask = Value(low_mask.bits[1:]+(0,))
                sticky = c.nonzero(c.bitwise('and',fraction,sticky_mask))
                significand = Value(fraction.bits+(1,))
                odd = c.nonzero(c.bitwise('and',significand,unit))
                if operation=='dynamic':
                    away = self.floating_round_away(operation,sign)
                    increment = self.floating_round_increment(Value((sticky,guard,odd)),operation,away)
                    small_sticky = c.MUX(half_or_more,c.nonzero(fraction),c.nonzero(magnitude))
                    small_one = self.floating_round_increment(Value((small_sticky,half_or_more,0)),operation,away)
                else:
                    increment = c.AND(guard,c.OR(sticky,odd))
                    small_one = c.AND(half_or_more,c.nonzero(fraction))

        # A carry from the fraction naturally advances the exponent.
        packed = Value(truncated.bits+exponent.bits)
        rounded = c.add_if(packed,self.resize(unit,magnitude.width),increment)
        small = c.mux(small_one,c.const(bias<<fraction_width,magnitude.width),c.const(0,magnitude.width))
        result = c.mux(integral,magnitude,c.mux(below_one,small,rounded))
        value = Scalar(Value(result.bits+(sign,)),data.poison,origins=data.origins)
        preferred_nan = ((1<<(exponent.width+1))-1)<<(fraction_width-1)
        nan = self.floating_is_nan(magnitude,fraction_width)
        if exceptions!=0:
            invalid = c.AND(nan,c.NOT(fraction.bits[-1]))
            inexact = 0
            if signal_inexact:
                discarded = c.nonzero(c.bitwise('and',fraction,low_mask))
                nonintegral = c.MUX(below_one,c.nonzero(magnitude),discarded)
                inexact = c.AND(c.NOT(integral),nonintegral)
            self.raise_fp_arithmetic_status(exceptions,data.poison,invalid=invalid,inexact=inexact)
        return self.mux(nan,Scalar(c.const(preferred_nan,width),data.poison),value)

    def widen_float(self, data, result_width, *, source_fraction=None, result_fraction=None):
        """Exactly widen an IEEE format, leaving NaN selection to the caller."""
        c = self.c
        fraction_width = source_fraction or FLOAT_FRACTION_WIDTHS[data.width]
        result_fraction_width = result_fraction or FLOAT_FRACTION_WIDTHS[result_width]
        exponent_width = data.width-fraction_width-1
        result_exponent_width = result_width-result_fraction_width-1
        extension = (0,)*(result_fraction_width-fraction_width)
        if exponent_width==result_exponent_width:
            # A bfloat subnormal widens to a float subnormal with the same exponent.
            return Value(extension+data.bits)
        fraction,exponent = Value(data.bits[:fraction_width]),Value(data.bits[fraction_width:-1])
        bias_delta = (1<<(result_exponent_width-1))-(1<<(exponent_width-1))
        normal_exponent = c.add(self.resize(exponent,result_exponent_width),c.const(bias_delta,result_exponent_width))
        normal = Value(extension+fraction.bits+normal_exponent.bits)

        # Move the leading one of a nonzero subnormal to the implicit-bit
        # position and decrease the exponent by the same number of places.
        significand = Value(fraction.bits+(0,))
        distance = self.resize(c.count('clz',significand),fraction_width.bit_length())
        shifted = self.shift('shl',significand,distance)
        subnormal_exponent = c.add(c.const(bias_delta+1,result_exponent_width),
                                   self.resize(distance,result_exponent_width),True)
        subnormal = Value(extension+shifted.bits[:fraction_width]+subnormal_exponent.bits)
        tiny = c.mux(c.nonzero(fraction),subnormal,c.const(0,result_width-1))
        magnitude = c.mux(c.nonzero(exponent),normal,tiny)
        infinite_exponent = (1<<exponent_width)-1
        infinity = ((1<<result_exponent_width)-1)<<result_fraction_width
        magnitude = c.mux(c.eq(exponent,c.const(infinite_exponent,exponent_width)),
                          c.const(infinity,result_width-1),magnitude)
        return Value(magnitude.bits+data.bits[-1:])

    def narrow_same_exponent_float(self, data, result_fraction, discarded, rounding, exceptions):
        c = self.c
        bits = data.value.bits
        sign = bits[-1]
        away = self.floating_round_away(rounding,sign)
        guard = bits[discarded-1]
        sticky = c.nonzero(Value(bits[:discarded-1]))
        retained = Value(bits[discarded:-1])
        precision = Value((sticky,guard,retained.bits[0]))
        increment = self.floating_round_increment(precision,rounding,away)
        magnitude = c.add(retained,Value((increment,)+(0,)*(retained.width-1)))
        if exceptions!=0:
            exponent = Value(retained.bits[result_fraction:])
            full_exponent = c.const(-1,exponent.width)
            finite = c.NOT(c.eq(exponent,full_exponent))
            subnormal = c.NOT(c.nonzero(exponent))
            # Test the leading subnormal binade at full precision, where the
            # unbounded exponent admits one more fraction bit.
            boundary = Value((c.nonzero(Value(bits[:discarded-2])),bits[discarded-2])+
                             bits[discarded-1:discarded+result_fraction]+(0,))
            tiny = self.floating_tiny(boundary,subnormal,1,rounding,away)
            overflow = c.eq(magnitude,Value((0,)*result_fraction+full_exponent.bits))
            self.raise_fp_rounded_status(exceptions,data.poison,finite=finite,discarded=c.OR(sticky,guard),
                                         overflow=overflow,tiny=tiny)
        return Scalar(Value(magnitude.bits+(sign,)),data.poison,origins=data.origins)

    def narrow_float(self, data, result_width, *, rounding='tonearest', exceptions=0, output_mode='ieee',
                     source_fraction=None, result_fraction=None):
        """Narrow an IEEE format in a single rounding step."""
        c = self.c
        source = data.value
        fraction_width = source_fraction or FLOAT_FRACTION_WIDTHS[source.width]
        result_fraction_width = result_fraction or FLOAT_FRACTION_WIDTHS[result_width]
        exponent_width = source.width-fraction_width-1
        result_exponent_width = result_width-result_fraction_width-1
        if exponent_width==result_exponent_width:
            result = self.narrow_same_exponent_float(data,result_fraction_width,fraction_width-result_fraction_width,
                                                     rounding,exceptions)
            return self.finish_float_denormals(result,output_mode,exceptions,fraction_width=result_fraction_width)
        fraction,exponent = source.bits[:fraction_width],Value(source.bits[fraction_width:-1])
        bias_delta = (1<<(exponent_width-1))-(1<<(result_exponent_width-1))
        min_normal = bias_delta+1
        normal = c.NOT(c.lt(exponent,c.const(min_normal,exponent_width)))
        normal_exponent = c.add(self.resize(exponent,result_exponent_width),
                                c.const(bias_delta,result_exponent_width),True)
        result_exponent = c.mux(normal,normal_exponent,c.const(0,result_exponent_width))

        # Keep the candidate significand, guard, and sticky. The final
        # underflow test handles exponents below the subnormal shift range.
        precision = result_fraction_width+1
        distance_width = precision.bit_length()
        distance = c.add(c.const(min_normal,distance_width),self.resize(exponent,distance_width),True)
        distance = c.mux(normal,c.const(0,distance_width),distance)
        discarded = fraction_width-precision
        sticky = c.nonzero(Value(fraction[:discarded]))
        retained = Value((sticky,)+fraction[discarded:]+(1,))
        significand = self.shift_right_jam(retained,distance)

        directed = rounding not in ('tonearest','tonearestaway')
        sign = source.bits[-1]
        away = self.floating_round_away(rounding,sign)
        increment = self.floating_round_increment(significand,rounding,away)
        # Adding to the packed magnitude lets a carry promote the largest
        # subnormal to normal, or round the largest finite value to infinity.
        magnitude_width = result_width-1
        magnitude = Value(significand.bits[2:precision+1]+result_exponent.bits)
        magnitude = c.add(magnitude,Value((increment,)+(0,)*(magnitude_width-1)))
        below_shift_range = c.lt(exponent,c.const(min_normal-precision,exponent_width))
        infinite_exponent = (1<<result_exponent_width)-1
        overflow = c.lt(c.const(bias_delta+infinite_exponent-1,exponent_width),exponent)
        infinity = infinite_exponent<<result_fraction_width
        tiny = c.const(0,magnitude_width)
        huge = c.const(infinity,magnitude_width)
        flush_tiny = 0
        if exceptions!=0 or output_mode=='x86-ftz':
            source_magnitude = c.nonzero(Value(source.bits[:-1]))
            finite_nonzero = c.AND(source_magnitude,c.NOT(c.eq(exponent,c.const(-1,exponent_width))))
            at_boundary = c.eq(exponent,c.const(min_normal-1,exponent_width))
            tiny_result = self.floating_tiny(retained,c.NOT(normal),at_boundary,rounding,away)
            if output_mode=='x86-ftz': flush_tiny = c.AND(finite_nonzero,tiny_result)
        if exceptions!=0:
            discarded_bits = c.OR(below_shift_range,c.OR(*significand.bits[:2]))
            self.raise_fp_rounded_status(exceptions,data.poison,finite=finite_nonzero,tiny=tiny_result,
                                         discarded=discarded_bits,overflow=c.OR(overflow,c.eq(magnitude,huge)))
        if directed:
            # A nonzero magnitude below half the smallest subnormal can
            # still round up. Preserve infinities in all rounding modes.
            if rounding!='towardzero':
                tiny = Value((c.AND(away,c.nonzero(Value(source.bits[:-1]))),)+(0,)*(magnitude_width-1))
            infinite = c.eq(exponent,c.const((1<<exponent_width)-1,exponent_width))
            huge = self.floating_overflow_magnitude(huge,rounding,away,infinite_operand=infinite)
        magnitude = c.mux(below_shift_range,tiny,magnitude)
        magnitude = c.mux(overflow,huge,magnitude)
        result = Scalar(Value(magnitude.bits+(sign,)),data.poison,origins=data.origins)
        return self.finish_float_denormals(result,output_mode,exceptions,tiny=flush_tiny,
                                           fraction_width=result_fraction_width)

    def floating_convert(self, data, modes, *, result_width, rounding='tonearest', exceptions=0,
                         source_fraction=None, result_fraction=None):
        if isinstance(data,tuple):
            return tuple(self.floating_convert(lane,modes,result_width=result_width,rounding=rounding,
                                               exceptions=exceptions,source_fraction=source_fraction,
                                               result_fraction=result_fraction) for lane in data)
        output_mode,input_mode = modes
        x87_result = result_width==X87_STORAGE_WIDTH
        if x87_result: result_width = X87_IMPLICIT_WIDTH
        unsupported = 0
        if data.value.width==X87_STORAGE_WIDTH:
            implicit,unsupported = self.unpack_x87(data.value)
            data = Scalar(implicit,data.poison,origins=data.origins)
        data = self.flush_float_subnormal(data,input_mode,fraction_width=source_fraction)
        if data.value.width<result_width:
            bits = self.widen_float(data.value,result_width,source_fraction=source_fraction,
                                    result_fraction=result_fraction)
            result = Scalar(bits,data.poison,origins=data.origins)
            if ((source_fraction==BFLOAT_FRACTION_WIDTH and result_width==32) or
                    (data.value.width==X87_IMPLICIT_WIDTH and result_width==128)):
                result = self.finish_float_denormals(result,output_mode,exceptions,fraction_width=result_fraction)
        else:
            result = self.narrow_float(data,result_width,rounding=rounding,exceptions=exceptions,output_mode=output_mode,
                                       source_fraction=source_fraction,result_fraction=result_fraction)
        result_fraction_width = result_fraction or FLOAT_FRACTION_WIDTHS[result_width]
        # All exponent bits and the top fraction (quiet) bit are set.
        preferred_nan = ((1<<(result_width-result_fraction_width))-1)<<(result_fraction_width-1)
        nan = self.floating_is_nan(Value(data.value.bits[:-1]),source_fraction)
        if exceptions!=0:
            snan = self.floating_is_snan(Value(data.value.bits[:-1]),nan,source_fraction)
            if result_width in (32,64): self.raise_x86_denormal_status(exceptions,(data,))
            self.raise_fp_arithmetic_status(exceptions,data.poison,invalid=self.c.OR(snan,unsupported))
        result = self.mux(nan,Scalar(self.c.const(preferred_nan,result_width),data.poison),result)
        if x87_result:
            result = Scalar(self.pack_x87(result.value),result.poison,origins=result.origins)
        return result

    def floating_precision_cast(self, inst, source, value, *, rounding='tonearest', exceptions=0):
        element = self.vector_elements(inst.type)[0] if inst.type.is_vector else inst.type
        return self.floating_convert(value,self.float_conversion_modes[inst],result_width=bit_width(element),
                                     rounding=rounding,exceptions=exceptions,
                                     source_fraction=self.bfloat_fraction_width(source),
                                     result_fraction=self.bfloat_fraction_width(element))

    def integer_float_cast(self, op, data, source_type, typ, *, nneg=False, rounding='tonearest', exceptions=0,
                           input_mode='ieee', active=1, demanded=None):
        lane_type = self.vector_elements(typ)[0] if typ.is_vector else typ
        width = bit_width(lane_type)
        vector = isinstance(data,tuple)
        lanes = data if vector else (data,)
        if op in ('sitofp','uitofp'):
            fraction_width = self.bfloat_fraction_width(lane_type)
            result = tuple(self.integer_to_float(lane,width,signed=op=='sitofp',nneg=nneg,rounding=rounding,
                                                 exceptions=exceptions,fraction_width=fraction_width) for lane in lanes)
        else:
            fraction_width = self.bfloat_fraction_width(source_type)
            mode = 'positive-zero' if input_mode=='dynamic' else input_mode
            result = tuple(self.float_to_integer(lane,width,signed=op=='fptosi',exceptions=exceptions,
                                                 input_mode=mode,fraction_width=fraction_width) for lane in lanes)
            if input_mode=='dynamic':
                c = self.c
                if self.loongarch_fp_events is not None:
                    status = self.loongarch_fp_events[0]
                else:
                    status = self.fp_status if self.x86_mxcsr_observed else self.c_fp_status()
                for index,lane in enumerate(lanes):
                    # Unused results cannot expose a pointer origin, but
                    # their executing lanes can still raise exceptions.
                    origin_used = lane.origins and (demanded is None or index in demanded)
                    if exceptions==0 and not origin_used: continue
                    subnormal = self.floating_is_subnormal(lane.value,fraction_width)
                    live_subnormal = (lane.poison,0),(subnormal,1)
                    # IEEE subnormals produce the same zero result. The
                    # flushed conversion must set inexact wherever IEEE
                    # inputs would make a new status or cause observable.
                    if exceptions!=0 and not c.conflicting_requirements(
                            *live_subnormal,(exceptions,1),(status.bits[FP_INEXACT],0)):
                        raise LLVMError('dynamic input denormal mode is unsupported for constrained integer casts '
                                        'when inexact may depend on subnormal inputs')
                    if origin_used:
                        authority = c.nonzero(Value(tuple(origin.valid for origin in lane.origins)))
                        if not c.conflicting_requirements(*live_subnormal,(active,1),(authority,1)):
                            raise LLVMError('dynamic input denormal mode is unsupported for constrained integer casts '
                                            'when pointer origins may depend on subnormal inputs')
        return result if vector else result[0]

    def integer_to_float(self, data, width, *, signed, nneg, rounding='tonearest', exceptions=0,
                         fraction_width=None):
        c = self.c
        x87_result = width==X87_STORAGE_WIDTH
        if x87_result: width = X87_IMPLICIT_WIDTH
        source = data.value
        sign = source.bits[-1] if signed else 0
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[width]
        exponent_width = width-fraction_width-1
        precision = fraction_width+1
        bias = (1<<(exponent_width-1))-1
        infinite_exponent = (1<<exponent_width)-1
        magnitude_width = infinite_exponent-bias
        can_overflow_before_rounding = source.width>magnitude_width
        overflow = 0
        if can_overflow_before_rounding:
            # Only magnitudes below 2**magnitude_width need normalization.
            # For a negative input the upper bits must be all ones, and the
            # low bits must be nonzero to exclude exactly -2**magnitude_width.
            high = Value(source.bits[magnitude_width:])
            source = Value(source.bits[:magnitude_width])
            if signed:
                extension = Value((sign,)*high.width)
                wrong_extension = c.NOT(c.eq(high,extension))
                negative_limit = c.AND(sign,c.NOT(c.nonzero(source)))
                overflow = c.OR(wrong_extension,negative_limit)
            else:
                overflow = c.nonzero(high,fan_in=4)
        magnitude = c.add_subtract(c.const(0,source.width),source,sign) if signed else source
        largest_exponent = bias+source.width-1

        normalized,distance = self.normalize_unsigned(magnitude)
        exponent = c.add(c.const(largest_exponent,exponent_width),
                         self.resize(distance,exponent_width),True)

        discarded = source.width-precision
        if discarded>0:
            fraction = normalized.bits[discarded:-1]
            guard = normalized.bits[discarded-1]
            sticky = c.nonzero(Value(normalized.bits[:discarded-1]))
            significand = Value((sticky,guard)+normalized.bits[discarded:])
            away = self.floating_round_away(rounding,sign)
            increment = self.floating_round_increment(significand,rounding,away)
        else:
            fraction = (0,)*(-discarded)+normalized.bits[:-1]
            increment = 0
        packed = Value(fraction+exponent.bits)
        # A rounding carry may increase the exponent, including to infinity
        # for an unsigned i128 near the binary32 overflow boundary.
        packed = c.add(packed,Value((increment,)+(0,)*(width-2)))
        packed = c.mux(c.nonzero(magnitude),packed,c.const(0,width-1))
        if exceptions!=0:
            infinity = c.const(infinite_exponent<<fraction_width,width-1)
            overflowed = c.OR(overflow,c.eq(packed,infinity))
        if can_overflow_before_rounding:
            infinity = c.const(infinite_exponent<<fraction_width,width-1)
            huge = self.floating_overflow_magnitude(infinity,rounding,self.floating_round_away(rounding,sign))
            packed = c.mux(overflow,huge,packed)
        poison = c.OR(data.poison,data.value.bits[-1]) if nneg else data.poison
        if exceptions!=0:
            discarded_bits = c.OR(guard,sticky) if discarded>0 else 0
            self.raise_fp_arithmetic_status(exceptions,poison,overflow=overflowed,
                                            inexact=c.OR(discarded_bits,overflowed))
        result = Value(packed.bits+(sign,))
        return Scalar(self.pack_x87(result) if x87_result else result,poison,origins=data.origins)

    def float_to_integer(self, data, width, *, signed, saturating=False, invalid_to_zero=False,
                         exceptions=0, input_mode='ieee', discarded_fraction=None, fraction_width=None):
        c = self.c
        if data.value.width==X87_STORAGE_WIDTH:
            implicit,_ = self.unpack_x87(data.value)
            data = Scalar(implicit,data.poison,origins=data.origins)
        if input_mode in ('x86-daz','aarch64-fz16'):
            data = self.flush_float_subnormal(data,input_mode,fraction_width=fraction_width)
            input_mode = 'ieee'
        bits = data.value.bits
        fraction_width = fraction_width or FLOAT_FRACTION_WIDTHS[data.value.width]
        exponent = Value(bits[fraction_width:-1])
        bias = (1<<(exponent.width-1))-1
        infinite_exponent = (1<<exponent.width)-1
        # Every finite value fits in an integer with this many bits after
        # truncation. Saturation still needs the full destination bounds.
        finite_width = infinite_exponent-bias+int(signed)
        if width>finite_width and not saturating:
            result = self.float_to_integer(data,finite_width,signed=signed,invalid_to_zero=invalid_to_zero,
                                           exceptions=exceptions,input_mode=input_mode,
                                           discarded_fraction=discarded_fraction,fraction_width=fraction_width)
            return Scalar(self.resize(result.value,width,signed),result.poison,origins=result.origins)
        sign = bits[-1]
        zero = c.const(0,width)
        below_one = c.lt(exponent,c.const(bias,exponent.width))

        # Align the hidden one with the high end of the working width.
        # For in-range magnitudes, the right shift places it at the
        # unbiased exponent and discards the fractional bits.
        work_width = max(width,fraction_width+1)
        count_width = (work_width-1).bit_length()
        significand = Value((0,)*(work_width-fraction_width-1)+bits[:fraction_width]+(1,))
        distance = c.add(c.const(bias+work_width-1,count_width),self.resize(exponent,count_width),True)
        if exceptions!=0 and discarded_fraction is None:
            jammed = self.shift_right_jam(Value((0,)+significand.bits),distance)
            discarded = jammed.bits[0]
            shifted = self.resize(Value(jammed.bits[1:]),width)
        else:
            shifted = self.resize(self.shift('shr_u',significand,distance),width)
        magnitude = c.mux(below_one,zero,shifted)

        biased_limit = bias+width-int(signed)
        # A wide integer can represent every finite binary16 magnitude.
        limit = c.const(min(biased_limit,infinite_exponent),exponent.width)
        if signed:
            too_large = c.lt(limit,exponent)
            # The signed minimum is allowed, including negative fractional
            # inputs that truncate to it. No other magnitude at this exponent fits.
            beyond_min = (1 if biased_limit>=infinite_exponent else
                          c.OR(c.NOT(sign),c.nonzero(Value(magnitude.bits[:-1]))))
            invalid = c.OR(too_large,c.AND(c.eq(exponent,limit),beyond_min))
            result = c.add_subtract(zero,magnitude,sign)
        else:
            # Negative values between -1 and zero truncate to unsigned zero.
            invalid = c.OR(c.NOT(c.lt(exponent,limit)),c.AND(sign,c.NOT(below_one)))
            result = magnitude
        if exceptions!=0:
            if discarded_fraction is None:
                # A nonzero magnitude below one truncates to zero. A flushed
                # subnormal also produces zero, with no fractional bits to lose.
                nonzero = c.nonzero(Value(bits[:-1]) if input_mode=='ieee' else exponent)
                discarded_fraction = c.MUX(below_one,nonzero,discarded)
            self.raise_fp_arithmetic_status(exceptions,data.poison,invalid=invalid,
                                            inexact=c.AND(c.NOT(invalid),discarded_fraction))
        origins = data.origins
        if origins and input_mode!='ieee':
            origins = self.guard_origins(origins,c.NOT(self.floating_is_subnormal(data.value,fraction_width)))
        # NaN and infinity exponents exceed both finite range limits.
        if invalid_to_zero:
            return self.mux(invalid,Scalar(zero,data.poison),Scalar(result,data.poison,origins=origins))
        if not saturating:
            return Scalar(result,c.OR(data.poison,invalid),origins=origins)
        low = c.const(1<<(width-1),width) if signed else zero
        high = c.const((1<<(width-int(signed)))-1,width)
        bound = c.mux(sign,low,high)
        nan = self.floating_is_nan(Value(bits[:-1]),fraction_width)
        replacement = Scalar(c.mux(nan,zero,bound),data.poison)
        return self.mux(invalid,replacement,Scalar(result,data.poison,origins=origins))

    def half_round_to_integer(self, policy, data, width, input_mode, *, exceptions=0, signal_inexact=False):
        c = self.c
        data = self.flush_float_subnormal(data,input_mode)
        magnitude,sign = Value(data.value.bits[:-1]),data.value.bits[-1]
        fraction_width = FLOAT_FRACTION_WIDTHS[16]
        significand,exponent = self.floating_significand(magnitude,fraction_width)

        # At the largest finite exponent, the hidden bit has weight 2**15.
        # Align it above the 15 lower magnitude bits, guard, and sticky.
        largest_exponent = (1<<exponent.width)-2
        distance = c.add(c.const(largest_exponent,exponent.width),exponent,True)
        packed = Value((0,)*(18-significand.width)+significand.bits)
        fixed_point = self.shift_right_jam(packed,distance)
        rounding = self.current_float_rounding(INTEGRAL_ROUNDING_MODES.get(policy,policy))
        increment = self.floating_round_increment(fixed_point,rounding,self.floating_round_away(rounding,sign))
        truncated = Value(fixed_point.bits[2:])
        rounded = c.add_if(truncated,c.const(1,truncated.width),increment)

        invalid = c.eq(exponent,c.const(largest_exponent+1,exponent.width))
        if width<=rounded.width:
            # At the sign bit's magnitude, only the exact negative bound fits.
            above_limit = c.nonzero(Value(rounded.bits[width:]),fan_in=4)
            low_nonzero = c.nonzero(Value(rounded.bits[:width-1]),fan_in=4)
            beyond_bound = c.AND(rounded.bits[width-1],c.OR(c.NOT(sign),low_nonzero))
            invalid = c.OR(invalid,c.OR(above_limit,beyond_bound))
        if exceptions!=0:
            inexact = 0
            if signal_inexact:
                discarded = c.OR(*fixed_point.bits[:2])
                inexact = c.AND(c.NOT(invalid),discarded)
            self.raise_fp_arithmetic_status(exceptions,data.poison,invalid=invalid,inexact=inexact)
        # Every finite binary16 integer fits in a signed 17-bit result.
        work_width = min(width,rounded.width+1)
        signed = c.add_subtract(c.const(0,work_width),self.resize(rounded,work_width),sign)
        result = Scalar(self.resize(signed,width,True),data.poison,origins=data.origins)
        return self.mux(invalid,Scalar(c.const(0,width),data.poison),result)

    def floating_round_to_integer(self, policy, data, width, input_mode, *, exceptions=0, signal_inexact=False,
                                  fraction_width=None):
        def lane(value):
            # For an invalid conversion LLVM permits an arbitrary integer.
            # An actual poison operand still propagates.
            if value.value.width==16 and fraction_width!=BFLOAT_FRACTION_WIDTH:
                return self.half_round_to_integer(policy,value,width,input_mode,exceptions=exceptions,
                                                  signal_inexact=signal_inexact)
            if value.value.width==X87_STORAGE_WIDTH:
                implicit,_ = self.unpack_x87(value.value,signal_unsupported=True)
                value = Scalar(implicit,value.poison,origins=value.origins)
            rounded = self.floating_round(policy,value,input_mode,fraction_width=fraction_width)
            discarded = 0
            if exceptions!=0 and signal_inexact:
                original = self.flush_float_subnormal(value,input_mode,fraction_width=fraction_width)
                discarded = self.c.NOT(self.c.eq(rounded.value,original.value))
            return self.float_to_integer(rounded,width,signed=True,invalid_to_zero=True,
                                         exceptions=exceptions,discarded_fraction=discarded,
                                         fraction_width=fraction_width)

        return tuple(map(lane,data)) if isinstance(data,tuple) else lane(data)

    def floating_minmax(self, operation, args, modes, *, propagate_snan=False, exceptions=0,
                        fraction_width=None, double_double=False):
        c = self.c
        output_mode,input_mode = modes
        maximum = operation.startswith('max')

        def lane(left, right):
            if left.value.width==X87_STORAGE_WIDTH:
                return self.x87_arithmetic((left,right),lane)
            left = self.flush_float_subnormal(left,input_mode,fraction_width=fraction_width,double_double=double_double)
            right = self.flush_float_subnormal(right,input_mode,fraction_width=fraction_width,double_double=double_double)
            a,b = left.value,right.value
            compared_snan = 0
            if double_double:
                compare,unordered,compared_snan = self.double_double_comparison(a,b,'lt' if maximum else 'gt')
                a,_ = self.double_double_parts(a)
                b,_ = self.double_double_parts(b)
            fraction_bits = fraction_width or FLOAT_FRACTION_WIDTHS[a.width]
            a_mag,b_mag = Value(a.bits[:-1]),Value(b.bits[:-1])
            a_nan,b_nan = self.floating_is_nan(a_mag,fraction_bits),self.floating_is_nan(b_mag,fraction_bits)
            if double_double:
                mixed_zero = c.AND(c.XOR(a.bits[-1],b.bits[-1]),c.NOT(c.OR(c.nonzero(a_mag),c.nonzero(b_mag))))
                # Match APFloat's high-component zero ordering and keep the
                # first input when the comparison does not select the second.
                take_left = c.MUX(mixed_zero,c.XOR(int(maximum),a.bits[-1]),c.OR(unordered,c.NOT(compare)))
            else:
                take_left = c.XOR(int(maximum),self.floating_order(a.bits[-1],b.bits[-1],a_mag,b_mag))
            if operation in ('minimum','maximum'):
                result_nan = c.OR(a_nan,b_nan)
            else:
                result_nan = c.AND(a_nan,b_nan)
                if propagate_snan and operation in ('minnum','maxnum'):
                    # Constrained minNum and maxNum follow IEEE-754-2008 for signaling NaNs.
                    signaling_nan = c.OR(self.floating_is_snan(a_mag,a_nan,fraction_bits),
                                         self.floating_is_snan(b_mag,b_nan,fraction_bits))
                    result_nan = c.OR(result_nan,signaling_nan)
                take_left = c.OR(b_nan,c.AND(c.NOT(a_nan),take_left))
            preferred_nan = c.const(((1<<(a.width-fraction_bits))-1)<<(fraction_bits-1),a.width)
            if double_double: preferred_nan = self.pack_double_double(preferred_nan,c.const(0,64))
            numeric = self.mux(take_left,left,right)
            result = self.mux(result_nan,Scalar(preferred_nan),numeric)
            # SSE extrema select an operand without producing a tiny rounded result.
            result = self.finish_float_denormals(result,output_mode,0,tiny=0,fraction_width=fraction_bits,
                                                 double_double=double_double)
            poison = c.OR(left.poison,right.poison)
            if exceptions!=0:
                invalid = c.OR(self.floating_is_snan(a_mag,a_nan,fraction_bits),
                               self.floating_is_snan(b_mag,b_nan,fraction_bits))
                if input_mode=='x86-daz' or output_mode=='x86-ftz':
                    self.raise_x86_denormal_status(exceptions,(left,right),suppressed=c.OR(a_nan,b_nan))
                self.raise_fp_arithmetic_status(exceptions,poison,invalid=c.OR(invalid,compared_snan))
            return self.add_poison(result,poison)

        left,right = args
        if isinstance(left,tuple):
            return tuple(lane(a,b) for a,b in zip(left,right))
        return lane(left,right)

    def floating_reduce(self, operation, args, modes, *, fraction_width=None, double_double=False):
        if operation in ('fadd','fmul'):
            result,lanes = args
            for lane in lanes:
                result = self.floating_binary(operation,result,lane,modes,fraction_width=fraction_width)
            return result

        lanes, = args
        operation = FLOAT_EXTREMA_REDUCTIONS[operation]
        output_mode,input_mode = modes
        values = tuple(self.flush_float_subnormal(lane,input_mode,fraction_width=fraction_width,
                                                  double_double=double_double) for lane in lanes)
        result = values[0]
        # Compare the input values before applying the reduction's output mode.
        # An intermediate flush could turn a negative subnormal into +0 and
        # cause that +0 to beat an original -0 in a maximum.
        if len(values)==1:
            result = self.floating_minmax(operation,(result,result),('ieee','ieee'),fraction_width=fraction_width,
                                          double_double=double_double)
        else:
            for lane in values[1:]:
                result = self.floating_minmax(operation,(result,lane),('ieee','ieee'),fraction_width=fraction_width,
                                              double_double=double_double)
        return self.finish_float_denormals(result,output_mode,0,tiny=0,fraction_width=fraction_width,
                                           double_double=double_double)

    def binary(self, inst, a, b, active, *, opcode=None, flags=None):
        c, op = self.c, opcode or inst.opcode
        x, y = a.value, b.value
        width = x.width
        poison = c.OR(a.poison,b.poison)
        if flags is None:
            flags = integer_flags(inst) if opcode is None else frozenset()
        if op in ('add','sub','mul'):
            compute = c.mul if op == 'mul' else lambda x,y: c.add(x,y,op == 'sub')
            result = compute(x,y)
            for flag in sorted(flags):
                wide = width*2 if op == 'mul' else width+1
                extended = compute(self.resize(x,wide,flag=='nsw'),self.resize(y,wide,flag=='nsw'))
                overflow = c.NOT(c.eq(extended,self.resize(result,wide,flag=='nsw')))
                poison = c.OR(poison,overflow)
        elif op in ('and','or','xor'):
            result = c.bitwise(op,x,y)
            if op=='or' and 'disjoint' in flags:
                poison = c.OR(poison,c.nonzero(c.bitwise('and',x,y)))
        elif op in ('shl','lshr','ashr'):
            invalid = c.NOT(c.lt(y,c.const(width,width))) if width > 1 else c.nonzero(y)
            poison = c.OR(poison,invalid)
            result = self.shift({'shl':'shl','lshr':'shr_u','ashr':'shr_s'}[op],x,y)
            if 'exact' in flags:
                restored = self.shift('shl',result,y)
                poison = c.OR(poison,c.NOT(c.eq(restored,x)))
            for flag in sorted(flags & {'nsw','nuw'}):
                restored = self.shift('shr_s' if flag=='nsw' else 'shr_u',result,y)
                poison = c.OR(poison,c.NOT(c.eq(restored,x)))
        else:
            zero = c.const(0,width)
            bad = c.OR(b.poison,c.eq(y,zero))
            signed = op.startswith('s')
            if signed:
                bad = c.OR(bad,c.AND(c.eq(x,c.const(1<<(width-1),width)),c.eq(y,c.const(-1,width))))
                ax = c.add_subtract(zero,x,x.bits[-1])
                ay = c.add_subtract(zero,y,y.bits[-1])
                q,r = c.unsigned_divmod(ax,ay)
                q = c.add_subtract(zero,q,c.XOR(x.bits[-1],y.bits[-1]))
                r = c.add_subtract(zero,r,x.bits[-1])
            else: q,r = c.unsigned_divmod(x,y)
            self.flag('trap.undefined_behavior',bad,active)
            if 'exact' in flags: poison = c.OR(poison,c.nonzero(r))
            result = r if op.endswith('rem') else q
        return Scalar(result,poison,origins=self.merge_origins(a.origins,b.origins))

    def intrinsic(self, name, args, active):
        result = self.intrinsic_value(name,args,active)
        if not self.virtual_pointers: return result
        kind = intrinsic_kind(name)
        # Recursive lane lowering and structural/memory operations already
        # carry their own provenance. Never merge unrelated vector lanes here.
        if kind in ('vector','vp','vp_search','vector_shape','vector_search','partial_reduction','matrix','matrix_memory','histogram','stepvector','active_mask','dependence_mask','masked_memory','vp_memory',
                    'compress','copy','threadlocal','stack','memory','atomic_memory','lifetime','objectsize','terminate','noop','prefetch',
                    'assume','expect','expect_probability','ptrmask','constant_query','check_control','annotation','noalias_scope','invariant',
                    'float_bits','float_saturating'): return result
        if kind in ('fixed','threeway') and isinstance(result,tuple):
            return tuple(self.with_origins(value,self.value_origins(tuple(a[i] if isinstance(a,tuple) else a for a in args)))
                         for i,value in enumerate(result))
        return self.with_origins(result,self.value_origins(tuple(args)))

    def intrinsic_value(self, name, args, active):
        c = self.c
        kind = intrinsic_kind(name)
        if kind=='load_relative':
            base,index = args
            return self.load_relative_pointer(base,self.byte_offset(base,index),active)
        if kind=='float_saturating':
            width = int(name.rsplit('.',2)[1].partition('i')[2])
            signed = name.startswith('llvm.fptosi.')
            fraction_width = BFLOAT_FRACTION_WIDTH if name.endswith('bf16') else None
            def convert(lane):
                return self.float_to_integer(lane,width,signed=signed,saturating=True,fraction_width=fraction_width)
            data = args[0]
            return tuple(map(convert,data)) if isinstance(data,tuple) else convert(data)
        if kind=='float_bits':
            magnitude = args[0]
            classify = name.startswith('llvm.is.fpclass.')
            if isinstance(magnitude,tuple):
                # Classification shares one scalar mask across all lanes.
                lane_args = ((lane,args[1]) for lane in magnitude) if classify else zip(*args)
                return tuple(self.intrinsic_value(name,operands,active) for operands in lane_args)
            if classify:
                fraction_width = BFLOAT_FRACTION_WIDTH if name.endswith('bf16') else None
                return self.floating_class(magnitude,args[1],fraction_width,double_double=name.endswith('ppcf128'))
            double_double = name.endswith('ppcf128')
            if not name.startswith('llvm.copysign.'):
                return self.floating_sign(magnitude,negate=False,double_double=double_double)
            return self.floating_copy_sign(*args,double_double=double_double)
        if kind=='invariant':
            poison = self.any_poison(tuple(args))
            if poison!=0: self.flag('trap.unsupported_poison_invariant',poison,active)
            if name=='llvm.invariant.end.p0': return ()
            token = self.next_invariant_token
            self.next_invariant_token += 1
            return Pointer(c.const(token,32),c.const(0,64))
        if kind=='annotation': return () if name.startswith('llvm.var.annotation.') else args[0]
        if kind=='check_control': return Scalar(c.const(1,1))
        if kind=='constant_query': return args[-1]
        if kind=='vector_length':
            count,factor,scalable = args
            width = max(count.value.width,factor.value.width)
            count_value = self.resize(count.value,width)
            factor_value = self.resize(factor.value,width)
            value = c.mux(c.lt(count_value,factor_value),count_value,factor_value)
            poison = self.any_poison((count,factor,scalable))
            if factor.value.width>32:
                poison = c.OR(poison,c.nonzero(Value(value.bits[32:])))
            return Scalar(self.resize(value,32),poison)
        if kind=='vp_search': return self.vp_search(name,args,active)
        if kind=='histogram': return self.histogram(name,args,active)
        if kind=='matrix_memory': return self.matrix_memory(name,args,active)
        if kind=='matrix': return self.matrix(name,args,active)
        if kind=='vector_search': return self.vector_search(name,args,active)
        if kind=='ptrmask':
            pointer,mask = args
            if isinstance(pointer,tuple):
                scalar_name = f'llvm.ptrmask.p0.i{self.pointer_index_width}'
                return tuple(self.intrinsic(scalar_name,[p,m],active) for p,m in zip(pointer,mask))
            full_mask = Value(mask.value.bits+(1,)*(64-mask.value.width))
            bits = c.bitwise('and',self.pointer_address(pointer),full_mask)
            return self.pointer_cast(Scalar(bits,c.OR(pointer.poison,mask.poison),origins=self.value_origins(pointer)),
                                     self.typed_source('ptr'))
        if kind=='vp': return self.vector_predication(name,args,active)
        if kind=='vp_memory': return self.vp_memory(name,args,active)
        if kind=='dependence_mask': return self.dependence_mask(name,args,active)
        if kind=='vector_shape':
            op = VECTOR_WIRING.match(vector_wiring_name(name))[1]
            if op=='reverse': return args[0][::-1]
            if op.startswith('interleave'): return tuple(lane for row in zip(*args) for lane in row)
            if op.startswith('deinterleave'):
                factor = int(op[-1])
                return tuple(args[0][offset::factor] for offset in range(factor))
            index = c.known(args[-1].value)
            if op in VECTOR_SPLICES:
                count = len(args[0])
                if op=='splice.left': start = index
                elif op=='splice.right': start = count-index
                else:
                    signed = index-(1<<32) if index>>31 else index
                    start = signed%count
                return (args[0]+args[1])[start:start+count]
            _,first_type,second_type = name.rsplit('.',2)
            narrow = second_type if op=='insert' else first_type
            if narrow.startswith('nxv'): index *= self.vector_scale()
            if op=='insert':
                if index+len(args[1])>len(args[0]):
                    return tuple(self.add_poison(lane,1) for lane in args[0])
                return args[0][:index]+args[1]+args[0][index+len(args[1]):]
            result_type = self.typed_source(overloaded_type(narrow))
            count = len(self.vector_elements(result_type))
            return self.zero(result_type,1) if index+count>len(args[0]) else args[0][index:index+count]
        if kind=='stepvector':
            lanes = self.vector_elements(self.typed_source(overloaded_type(name.split('.')[2])))
            count,width = len(lanes),integer_width(lanes[0])
            return tuple(Scalar(c.const(i,width)) for i in range(count))
        if kind=='active_mask':
            base,end = args
            count = len(self.vector_elements(self.typed_source(overloaded_type(name.split('.')[5]))))
            # LLVM compares mathematical integers, so lanes past the maximum
            # machine integer remain inactive instead of wrapping back to zero.
            width = max(base.value.width+1,count.bit_length()+1)
            start,stop = self.resize(base.value,width),self.resize(end.value,width)
            poison = c.OR(c.OR(base.poison,end.poison),c.NOT(c.nonzero(end.value)))
            return tuple(Scalar(Value((c.lt(c.add(start,c.const(i,width)),stop),)),poison)
                         for i in range(count))
        if kind=='terminate':
            return self.terminate(name,active)
        if kind in ('copy','threadlocal'): return args[0]
        if kind in ('prefetch','noop','noalias_scope'): return ()
        if kind=='fixed':
            if isinstance(args[0],tuple):
                return tuple(self.fixed_point(name,[a,b,args[2]],active) for a,b in zip(*args[:2]))
            return self.fixed_point(name,args,active)
        if kind=='threeway':
            width = int(name.split('.')[2].rsplit('i',1)[1])
            def compare(a,b):
                less = c.lt(a.value,b.value,name.startswith('llvm.scmp.'))
                unequal = c.NOT(c.eq(a.value,b.value))
                value = c.mux(less,c.const(-1,width),self.resize(Value((unequal,)),width))
                return Scalar(value,c.OR(a.poison,b.poison))
            return tuple(compare(a,b) for a,b in zip(*args)) if isinstance(args[0],tuple) else compare(*args)
        if kind=='masked_memory': return self.masked_memory(name,args,active)
        if kind=='compress':
            values,mask,passthrough = args
            result = list(passthrough)
            position = c.const(0,len(values).bit_length())
            for lane,condition in zip(values,mask):
                for i in range(len(result)):
                    hit = c.AND(condition.value.bits[0],c.eq(position,c.const(i,position.width)))
                    result[i] = self.mux(hit,lane,result[i])
                position = c.add(position,self.resize(condition.value,position.width))
            return self.add_poison(tuple(result),self.any_poison(mask))
        if kind=='vector':
            stem,shape = name[5:].rsplit('.',1)
            width = re.fullmatch(r'(?:nx)?v[0-9]+i([0-9]+)',shape)[1]
            values = [self.intrinsic('llvm.'+stem+'.i'+width,
                                    [a[i] if isinstance(a,tuple) else a for a in args],active)
                      for i in range(len(args[0]))]
            if intrinsic_kind('llvm.'+stem+'.i'+width)=='overflow': return tuple(map(tuple,zip(*values)))
            return tuple(values)
        if kind=='reduction':
            op = name.split('.')[3]
            result = args[0][0]
            for lane in args[0][1:]:
                if op in ('smin','smax','umin','umax'):
                    result = self.intrinsic('llvm.'+op+f'.i{result.value.width}',[result,lane],active)
                else:
                    value = (c.add(result.value,lane.value) if op=='add' else c.mul(result.value,lane.value)
                             if op=='mul' else c.bitwise(op,result.value,lane.value))
                    result = Scalar(value,c.OR(result.poison,lane.poison))
            return result
        if kind=='objectsize': return self.objectsize(name,args)
        if kind=='stack': return self.stack_intrinsic(name,args,active)
        if kind in ('expect','expect_probability'): return args[0]
        if kind=='assume':
            condition = args[0]
            self.flag('trap.undefined_behavior',c.OR(condition.poison,c.NOT(condition.value.bits[0])),active)
            return ()
        if kind=='memory': return self.memory_intrinsic(name,args,active)
        if kind=='atomic_memory': return self.atomic_memory_intrinsic(name,args,active)
        if kind=='lifetime': return self.lifetime(name,args,active)
        if kind=='saturation':
            a,b = args
            op = name.split('.')[1]
            signed = op[0]=='s'
            width = a.value.width
            poison = c.OR(a.poison,b.poison)
            if op[1:]=='shl':
                result = self.shift('shl',a.value,b.value)
                back = self.shift('shr_s' if signed else 'shr_u',result,b.value)
                overflow = c.NOT(c.eq(back,a.value))
                invalid = c.NOT(c.lt(b.value,c.const(width,width)))
                poison = c.OR(poison,invalid)
            else:
                result,flag = self.intrinsic(f'llvm.{op}.with.overflow.i{width}',args,active)
                result,overflow = result.value,flag.value.bits[0]
            if signed:
                clamp = c.mux(a.value.bits[-1],c.const(1<<(width-1),width),c.const((1<<(width-1))-1,width))
            else: clamp = c.const(0 if op=='usub' else (1<<width)-1,width)
            return Scalar(c.mux(overflow,clamp,result),poison)
        if kind=='overflow':
            a,b = args
            signed = name.split('.')[1][0]=='s'
            op = name.split('.')[1][1:]
            width = a.value.width
            wide = width*2 if op=='mul' else width+1
            x,y = self.resize(a.value,wide,signed),self.resize(b.value,wide,signed)
            extended = c.mul(x,y) if op=='mul' else c.add(x,y,op=='sub')
            result = Value(extended.bits[:width])
            overflow = c.NOT(c.eq(extended,self.resize(result,wide,signed)))
            poison = c.OR(a.poison,b.poison)
            return Scalar(result,poison),Scalar(Value((overflow,)),poison)
        op = name.split('.')[1]
        a = args[0]
        poison = self.any_poison(a)
        if op=='bitreverse': return Scalar(Value(a.value.bits[::-1]),poison)
        if op=='bswap': return Scalar(a.value.reverse_bytes(),poison)
        if op=='clmul':
            b = args[1]
            bits = (0,)*a.value.width
            for i,multiplier in enumerate(b.value.bits):
                # Each row contributes XORs and leaves the completed low bits alone.
                bits = bits[:i]+tuple(c.gate((old,term,multiplier),lambda x,y,z:x^(y&z))
                                      for old,term in zip(bits[i:],a.value.bits))
            return Scalar(Value(bits),c.OR(poison,b.poison))
        if op in ('fshl','fshr'):
            b,shift = args[1:]
            width = a.value.width
            power_of_two = width&(width-1)==0
            if power_of_two:
                distance = Value(shift.value.bits[:width.bit_length()-1]+(0,)*(width-width.bit_length()+1))
                negative = c.add(c.const(0,width),distance,True)
            else:
                _,distance = c.unsigned_divmod(shift.value,c.const(width,width))
                negative = c.add(c.const(width,width),distance,True)
            if a.value.bits==b.value.bits and power_of_two:
                value = c.shift('rotl' if op=='fshl' else 'rotr',a.value,distance)
            else:
                left = self.shift('shl',a.value,distance if op=='fshl' else negative)
                right = self.shift('shr_u',b.value,negative if op=='fshl' else distance)
                value = c.bitwise('or',left,right)
                value = c.mux(c.nonzero(distance),value,a.value if op=='fshl' else b.value)
            return Scalar(value,c.OR(poison,c.OR(b.poison,shift.poison)))
        if op in ('smin','smax','umin','umax'):
            b = args[1]
            take = c.lt(a.value,b.value,op[0]=='s')
            if op.endswith('max'): take = c.NOT(take)
            return Scalar(c.mux(take,a.value,b.value),c.OR(poison,b.poison))
        if op == 'abs':
            value = c.add_subtract(c.const(0,a.value.width),a.value,a.value.bits[-1])
            bad = c.AND(args[1].value.bits[0],c.eq(a.value,c.const(1<<(a.value.width-1),a.value.width)))
            return Scalar(value,c.OR(c.OR(poison,args[1].poison),bad))
        value = c.count({'ctpop':'popcnt','ctlz':'clz','cttz':'ctz'}[op],a.value)
        if op != 'ctpop':
            poison = c.OR(c.OR(poison,args[1].poison),c.AND(args[1].value.bits[0],c.NOT(c.nonzero(a.value))))
        return Scalar(value,poison)

    def check_histogram(self, inst, operands, definition):
        pointer_overload,increment_type = definition.name.rsplit('.',2)[-2:]
        expected = (overloaded_type(pointer_overload),increment_type,overloaded_type(pointer_overload[:-2]+'i1'))
        signature = definition.global_value_type
        if (str(inst.type)!='void' or str(signature.get_function_return())!='void' or signature.is_function_vararg or
                tuple(map(str,signature.get_function_parameters()))!=expected or
                tuple(str(value.type) for value in operands[:-1])!=expected):
            raise LLVMError('histogram requires matching default-space pointer and i1 mask vectors')
        self.vector_elements(operands[0].type)
        integer_width(operands[1].type)
        _,parameters,_ = call_parts(inst)
        attributes = ' '.join(parameters)+' '+self.function_header(definition)
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
            raise LLVMError('unsupported ABI attribute on histogram intrinsic')

    def histogram(self, name, args, active):
        """Apply the update once per active occurrence, including duplicate bucket pointers."""
        c = self.c
        pointers,increment,mask = args
        operation = '.'.join(name.split('.')[4:-2])
        poison = self.any_poison(mask)
        self.flag('trap.unsupported_poison_mask',poison,active)
        active = c.AND(active,c.NOT(poison))
        enabled = [c.AND(condition.value.bits[0],c.NOT(pointer.poison))
                   for pointer,condition in zip(pointers,mask)]
        for pointer,condition in zip(pointers,mask):
            self.flag('trap.invalid_memory',pointer.poison,c.AND(active,condition.value.bits[0]))
        typ = self.typed_source(f'i{increment.value.width}')
        alignment = self.abi_alignment(typ)
        size = self.store_size(typ)
        # Histogram buckets must be identical or disjoint. If the scalar ABI
        # permits partial overlap, diagnose it before any bucket is modified.
        if alignment<size:
            overlap = 0
            for i,pointer in enumerate(pointers):
                for j,other in enumerate(pointers[:i]):
                    distance = c.add_subtract(pointer.offset,other.offset,1)
                    reverse = c.add_subtract(other.offset,pointer.offset,1)
                    near = c.OR(c.lt(distance,c.const(size,64)),c.lt(reverse,c.const(size,64)))
                    near = c.AND(near,c.NOT(c.eq(pointer.offset,other.offset)))
                    same = c.AND(c.eq(pointer.object,other.object),near)
                    overlap = c.OR(overlap,c.AND(c.AND(enabled[i],enabled[j]),same))
            self.flag('trap.unsupported_histogram_overlap',overlap,active)
            active = c.AND(active,c.NOT(overlap))
        if active==0: return ()
        self.lowered += 3*len(pointers)
        if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
        for pointer,on in zip(pointers,enabled):
            when = c.AND(active,on)
            old = self.memory_access(pointer,typ,when,alignment=alignment)
            if operation=='add':
                value = self.binary(None,old,increment,when,opcode='add')
            else:
                value = self.intrinsic(f'llvm.{operation}.i{increment.value.width}',[old,increment],when)
            self.memory_access(pointer,typ,when,value,alignment)
        return ()

    def check_matrix_memory(self, inst, name, operands, definition):
        load = name.startswith('llvm.matrix.column.major.load.')
        typ = inst.type if load else operands[0].type
        lanes = self.vector_elements(typ)
        element = lanes[0]
        if str(element) in FLOAT_STORAGE_WIDTHS:
            self.floating_type(element,'matrix memory',allow_half=True,allow_bfloat=True,allow_quad=True,
                               allow_x87=True,allow_double_double=True)
        else:
            integer_width(element)
        self.validate_memory_type(typ)
        dimensions = operands[-3:-1]
        if any(str(x.type)!='i32' or x.value_kind.name!='constant_int' or
               not 1<=x.get_constant_value()<=16 for x in dimensions):
            raise LLVMError('matrix dimensions must be constant i32 values between 1 and 16')
        rows,columns = [x.get_constant_value() for x in dimensions]
        if rows*columns>16: raise ResourceLimit('matrix exceeds 16 lanes')
        if rows*columns!=len(lanes):
            raise LLVMError('matrix dimensions do not match the memory vector lane count')
        pointer_index = 0 if load else 1
        stride = operands[pointer_index+1]
        integer_width(stride.type)
        if stride.value_kind.name=='constant_int' and stride.get_constant_value()<rows:
            raise LLVMError('matrix column stride must be at least the row count')
        volatile = operands[-4]
        if str(volatile.type)!='i1' or volatile.value_kind.name!='constant_int':
            raise LLVMError('matrix memory requires a constant i1 volatile flag')
        _,parameters,_ = call_parts(inst)
        attributes = ' '.join(parameters)+' '+self.function_header(definition)
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
            raise LLVMError('unsupported ABI attribute on matrix memory intrinsic')
        declaration = ' '.join(a.decode() for a in list(definition.arguments)[pointer_index].attributes)
        aligns = [int(m[1]) for m in re.finditer(r'\balign (\d+)\b',syntax_text(parameters[pointer_index]+' '+declaration))]
        self.matrix_memory_alignments[inst] = max(aligns) if aligns else self.abi_alignment(element)

    def matrix_memory(self, name, args, active):
        """Packed row vectors separated by scalar-GEP column strides."""
        c = self.c
        load = name.startswith('llvm.matrix.column.major.load.')
        typ = self.typed_source(overloaded_type(name.split('.')[5]))
        lanes = self.vector_elements(typ)
        count,element = len(lanes),lanes[0]
        if load: pointer,stride,volatile,rows,columns,alignment = args
        else: payload,pointer,stride,volatile,rows,columns,alignment = args
        poison = self.any_poison((stride,volatile,rows,columns))
        rows,columns = c.known(rows.value),c.known(columns.value)
        compare_width = max(stride.value.width,rows.bit_length())
        below = c.lt(self.resize(stride.value,compare_width),c.const(rows,compare_width))
        bad = c.OR(poison,below)
        self.flag('trap.undefined_behavior',bad,active)
        active = c.AND(active,c.NOT(bad))
        self.flag('trap.invalid_memory',pointer.poison,active)
        active = c.AND(active,c.NOT(pointer.poison))
        if active==0: return self.zero(typ) if load else ()
        self.lowered += count
        if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
        column_type = self.typed_source(f'<{rows} x {element}>')
        # Scalar GEPs include allocation padding; each column's vector access
        # packs the row elements (e.g. four-byte i24 stride, three-byte rows).
        allocation_stride = self.abi_size(element)
        store_stride = self.store_size(element)
        base_alignment = c.known(alignment.value)
        known_stride = c.known(stride.value)
        result = []
        store_locations = []
        valid = 1
        column_size = self.store_size(column_type)
        if column_size > self.limits.max_memory_bytes: raise ResourceLimit('memory access exceeds byte budget')
        index_width = self.pointer_index_width
        for column in range(columns):
            # LLVM multiplies at the stride width, then GEP sign-extends or
            # truncates its scalar index to the data layout's index width.
            index = c.mul(stride.value,c.const(column,stride.value.width))
            offset = c.mul(self.resize(index,index_width,True),c.const(allocation_stride,index_width))
            address = Pointer(pointer.object,self.indexed_offset(pointer,offset),pointer.poison,pointer.origins)
            # Match LowerMatrixIntrinsics' conservative store-size alignment.
            byte_offset = column*known_stride*store_stride if known_stride is not None else store_stride
            align = (base_alignment if column==0 or byte_offset==0 else
                     min(base_alignment,byte_offset & -byte_offset))
            if load:
                result.extend(self.memory_access(address,column_type,active,alignment=align))
            else:
                locations = list(self.memory_locations(address,column_size,align,active))
                valid = c.AND(valid,c.nonzero(Value(tuple(hit for _,_,hit in locations))))
                store_locations.append(locations)
        if load: return tuple(result)
        self.flag('trap.invalid_memory',c.NOT(valid),active)
        active = c.AND(active,valid)
        for column,locations in enumerate(store_locations):
            stored = self.pack(payload[column*rows:(column+1)*rows],column_type)
            for identity,start,hit in locations:
                self.write_memory_location(identity,start,hit,active,stored)
        return ()

    def check_matrix(self, inst, definition, operands, function, parameters):
        """Check column-major shapes before optional LLVM normalization."""
        multiply = definition.name.startswith('llvm.matrix.multiply.')
        data = operands[:2 if multiply else 1]
        elements = [self.vector_elements(typ) for typ in [inst.type,*[x.type for x in data]]]
        if len({str(lanes[0]) for lanes in elements})!=1:
            raise LLVMError('matrix operands and result require matching element types')
        element = elements[0][0]
        if str(element) in FLOAT_STORAGE_WIDTHS:
            self.floating_type(inst.type,'floating matrix operations',allow_half=True,allow_bfloat=True,
                               allow_quad=True,allow_x87=True,allow_double_double=not multiply)
            attributes = ' '.join(parameters)+' '+self.function_header(definition)
            if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
                raise LLVMError('unsupported ABI attribute on floating matrix intrinsic')
            if multiply:
                if any(re.search(r'\bstrictfp\b',mask_strings(attr.decode())) for attr in inst.attributes):
                    raise LLVMError('strictfp floating matrix multiplication is unsupported')
                self.check_floating_arithmetic(inst,function,'floating matrix multiplication',
                                               allow_half=True,x86_runtime=True,allow_bfloat=True,allow_quad=True,
                                               allow_x87=True)
        else:
            integer_width(element)
        dimensions = operands[len(data):-1]
        if len(dimensions)!=(3 if multiply else 2) or any(
                str(value.type)!='i32' or value.value_kind.name!='constant_int' or
                not 1<=value.get_constant_value()<=16 for value in dimensions):
            raise LLVMError('matrix dimensions must be constant i32 values between 1 and 16')
        shape = [value.get_constant_value() for value in dimensions]
        rows,inner,columns = shape if multiply else (shape[0],0,shape[1])
        expected = [rows*columns,rows*inner,inner*columns] if multiply else [rows*columns]*2
        if any(count>16 for count in expected): raise ResourceLimit('matrix exceeds 16 lanes')
        if [len(lanes) for lanes in elements]!=expected:
            raise LLVMError('matrix dimensions do not match operand/result lane counts')

    def matrix(self, name, args, active, *, modes=None, fraction_width=None):
        # Literal dimensions can still acquire poison from call-site ranges.
        if name.startswith('llvm.matrix.transpose.'):
            values,rows,columns = args
            poison = self.any_poison((rows,columns))
            rows,columns = self.c.known(rows.value),self.c.known(columns.value)
            result = tuple(values[new_row*rows+new_column]
                           for new_column in range(rows) for new_row in range(columns))
            return self.add_poison(result,poison)
        a,b,rows,inner,columns = args
        poison = self.any_poison((rows,inner,columns))
        rows,inner,columns = [self.c.known(x.value) for x in (rows,inner,columns)]
        self.lowered += 2*rows*inner*columns
        if self.lowered>self.limits.max_lowered_instructions:
            raise ResourceLimit('max_lowered_instructions exceeded')
        result = []
        for column in range(columns):
            for row in range(rows):
                if modes is None:
                    value = Scalar(self.c.const(0,a[0].value.width))
                    for k in range(inner):
                        product = self.binary(None,a[k*rows+row],b[column*inner+k],active,opcode='mul')
                        value = self.binary(None,value,product,active,opcode='add')
                else:
                    # Start at the first product to preserve its zero sign.
                    value = self.floating_binary('fmul',a[row],b[column*inner],modes,fraction_width=fraction_width)
                    for k in range(1,inner):
                        product = self.floating_binary('fmul',a[k*rows+row],b[column*inner+k],modes,
                                                       fraction_width=fraction_width)
                        value = self.floating_binary('fadd',value,product,modes,fraction_width=fraction_width)
                result.append(value)
        return self.add_poison(tuple(result),poison)

    def check_partial_reduction(self, inst, definition, operands, function):
        target,source = map(overloaded_type,definition.name.rsplit('.',2)[-2:])
        signature = definition.global_value_type
        if (str(inst.type)!=target or str(signature.get_function_return())!=target or signature.is_function_vararg or
                tuple(map(str,signature.get_function_parameters()))!=(target,source) or
                tuple(str(value.type) for value in operands[:-1])!=(target,source)):
            raise LLVMError('partial reduction requires matching accumulator and result types')
        result = self.vector_elements(inst.type)
        values = self.vector_elements(operands[1].type)
        if result[0]!=values[0] or inst.type.type_kind!=operands[1].type.type_kind:
            raise LLVMError('partial reduction requires matching element types and vector kinds')
        if len(values)%len(result):
            raise LLVMError('partial reduction source length must be a positive multiple of result length')
        if '.fadd.' in definition.name:
            if any(re.search(r'\bstrictfp\b',mask_strings(attr.decode())) for attr in inst.attributes):
                raise LLVMError('strictfp floating partial reduction is unsupported')
            self.check_floating_arithmetic(inst,function,'floating partial reduction',
                                           allow_half=True,x86_runtime=True,allow_bfloat=True,allow_quad=True,
                                           allow_x87=True)

    def partial_reduction(self, args, active, modes, *, fraction_width=None):
        accumulator,values = args
        self.lowered += len(values)
        if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
        result = []
        for i,value in enumerate(accumulator):
            for addend in values[i::len(accumulator)]:
                if modes is None:
                    value = self.binary(None,value,addend,active,opcode='add')
                else:
                    value = self.floating_binary('fadd',value,addend,modes,fraction_width=fraction_width)
            result.append(value)
        return tuple(result)

    def check_vector_search(self, inst, name, operands):
        elements = self.vector_elements(operands[0].type)
        if '.cttz.elts.' in name:
            integer_width(elements[0])
            width = integer_width(inst.type)
            if width<len(elements).bit_length():
                raise LLVMError('cttz.elts result must represent the source lane count')
            if str(operands[1].type)!='i1' or operands[1].value_kind.name!='constant_int':
                raise LLVMError('cttz.elts requires a constant i1 zero-poison flag')
            if name.startswith('llvm.vp.'):
                data_type,mask_type = operands[0].type,operands[2].type
                mask = self.vector_elements(mask_type)
                if mask_type.type_kind!=data_type.type_kind or len(mask)!=len(elements) or str(mask[0])!='i1':
                    raise LLVMError('vector search requires matching data and mask lane counts')
                if str(operands[3].type)!='i32': raise LLVMError('VP search length must be i32')
            return
        mask_type = operands[2 if '.vector.match.' in name else 1].type
        mask = self.vector_elements(mask_type)
        if mask_type.type_kind!=operands[0].type.type_kind or len(mask)!=len(elements) or str(mask[0])!='i1':
            raise LLVMError('vector search requires matching data and mask lane counts')
        if '.vector.match.' in name:
            other = self.vector_elements(operands[1].type)
            integer_width(elements[0]); integer_width(other[0])
            if str(elements[0])!=str(other[0]):
                raise LLVMError('vector.match requires matching integer element types')
            if str(inst.type)!=str(operands[2].type):
                raise LLVMError('vector.match result must match its mask type')
        elif str(inst.type)!=str(elements[0]) or str(operands[2].type)!=str(elements[0]):
            raise LLVMError('last-active result and passthrough must match the vector element type')

    def vector_search(self, name, args, active):
        c = self.c
        values = args[0]
        if '.cttz.elts.' in name:
            zero_poison = args[1]
            width = int(name.split('.')[4][1:])
            result = c.const(len(values),width)
            for i in reversed(range(len(values))):
                result = c.mux(c.nonzero(values[i].value),c.const(i,width),result)
            empty = c.eq(result,c.const(len(values),width))
            poison = c.OR(self.any_poison((values,zero_poison)),c.AND(zero_poison.value.bits[0],empty))
            return Scalar(result,poison,origins=self.value_origins(values))
        mask = args[-1] if '.vector.match.' in name else args[1]
        # Follow the masked-memory profile for undefined mask controls.
        self.flag('trap.unsupported_poison_mask',self.any_poison(mask),active)
        if '.vector.match.' in name:
            other = args[1]
            result = []
            for lane,condition in zip(values,mask):
                bit = 0
                for candidate in other: bit = c.OR(bit,c.eq(lane.value,candidate.value))
                value = Scalar(Value((bit,)),c.OR(lane.poison,self.any_poison(other)),
                               origins=self.value_origins((lane,other)))
                result.append(self.mux(condition.value.bits[0],value,Scalar(c.const(0,1))))
            return tuple(result)
        result = args[2]
        for lane,condition in zip(values,mask): result = self.mux(condition.value.bits[0],lane,result)
        return result

    def vp_search(self, name, args, active):
        """Return the original index of the first enabled nonzero lane."""
        c = self.c
        values,zero_poison,mask,evl = args
        width = int(name.split('.')[4][1:])
        self.flag('trap.unsupported_poison_vp_control',evl.poison,active)
        bad_length = c.lt(c.const(len(values),32),evl.value)
        self.flag('trap.undefined_behavior',c.AND(c.NOT(evl.poison),bad_length),active)
        active = c.AND(active,c.NOT(evl.poison))
        result,found,poison = self.resize(evl.value,width),0,zero_poison.poison
        origins,mask_poison = (),0
        for i in reversed(range(len(values))):
            lane,condition = values[i],mask[i]
            within = c.lt(c.const(i,32),evl.value)
            mask_poison = c.OR(mask_poison,c.AND(within,condition.poison))
            on = c.AND(within,c.AND(c.NOT(condition.poison),condition.value.bits[0]))
            hit = c.AND(on,c.nonzero(lane.value))
            result = c.mux(hit,c.const(i,width),result)
            found = c.OR(found,hit)
            poison = c.OR(poison,c.AND(on,lane.poison))
            origins = self.merge_origins(origins,self.guard_origins(self.value_origins(lane),on))
        if mask_poison!=0:
            self.flag('trap.unsupported_poison_vp_control',mask_poison,c.AND(active,c.NOT(bad_length)))
        poison = c.OR(poison,c.AND(zero_poison.value.bits[0],c.NOT(found)))
        origins = self.merge_origins(origins,self.guard_origins(evl.origins,c.NOT(found)))
        return Scalar(result,poison,origins=origins)

    def check_vp(self, inst, name, operands):
        op = re.split(r'\.(?:nx)?v',name[8:],maxsplit=1)[0]
        if str(operands[-2].type)!='i32': raise LLVMError('VP length/pivot must be i32')
        if op in ('select','merge'):
            self.vector_elements(inst.type)
            return
        if op in ('ptrtoint','inttoptr'):
            if not self.virtual_pointers: raise LLVMError('VP pointer casts require --pointer-model virtual')
            source = self.vector_elements(operands[0].type)
            target = self.vector_elements(inst.type)
            mask = self.vector_elements(operands[-3].type)
            if len(source)!=len(target) or len(mask)!=len(target):
                raise LLVMError('VP pointer casts require matching source, result and mask lane counts')
            if ((op=='ptrtoint' and (not source[0].is_pointer or target[0].is_pointer)) or
                    (op=='inttoptr' and (source[0].is_pointer or not target[0].is_pointer))):
                raise LLVMError('VP pointer cast has incompatible source/result types')
            return
        if op=='icmp' and self.vector_elements(operands[0].type)[0].is_pointer:
            if self.vp_predicates[inst] not in ('eq','ne') and not self.virtual_pointers:
                raise LLVMError('ordered VP pointer comparisons require --pointer-model virtual')
            return
        for operand in operands[:-1]:
            if operand.type.is_vector:
                integer_width(self.vector_elements(operand.type)[0])
        if op in ('trunc','zext','sext'):
            out = integer_width(self.vector_elements(inst.type)[0])
            source = integer_width(self.vector_elements(operands[0].type)[0])
            if not (out<source if op=='trunc' else out>source):
                raise LLVMError('VP integer conversion requires strictly decreasing/increasing element widths')
        if op=='bswap' and integer_width(self.vector_elements(inst.type)[0])%16:
            raise LLVMError('VP bswap requires element widths divisible by 16')

    def check_vp_float(self, inst, definition, operands, function, parameters, instruction_map):
        op,*overloads = re.split(r'\.(?=(?:nx)?v[1-9])',definition.name[8:],maxsplit=2)
        shape,element = re.fullmatch(rf'({VECTOR_OVERLOAD})([if]\d+|bf16|ppcf128)',overloads[-1]).groups()
        scalar_type = overloaded_type(element)
        data_type = overloaded_type(overloads[-1])
        mask_type = overloaded_type(shape+'i1')
        reduction = op.startswith('reduce.')
        selection = op in ('select','merge')
        arity = 3 if op in FLOAT_FUSED else 1+int(op in VP_FLOAT_BINARY or op=='copysign')
        data_parameters = {
            'fcmp': (data_type,data_type,'metadata'),
            'is.fpclass': (data_type,'i32'),
        }.get(op,(data_type,)*arity)
        expected = data_parameters+(mask_type,'i32')
        result_type = mask_type if op in ('fcmp','is.fpclass') else data_type
        if reduction:
            expected = (scalar_type,data_type,mask_type,'i32')
            result_type = scalar_type
        elif selection:
            expected = (mask_type,data_type,data_type,'i32')
        elif op in VP_FLOAT_CONVERSIONS:
            if re.match(VECTOR_OVERLOAD,overloads[0])[0]!=shape:
                raise LLVMError('VP floating casts require matching source and result lane counts')
            result_type = overloaded_type(overloads[0])
        signature = definition.global_value_type
        if (str(inst.type)!=result_type or signature.is_function_vararg or
                str(signature.get_function_return())!=result_type or
                tuple(map(str,signature.get_function_parameters()))!=expected or
                tuple(str(operand.type) for operand in operands[:-1])!=expected):
            raise LLVMError('VP floating intrinsics require matching data, mask and result shapes')
        if op=='frem':
            self.check_floating_remainder(inst,operands,instruction_map,allow_half=True)
        attributes = ' '.join(parameters)+' '+self.function_header(definition)
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
            raise LLVMError('unsupported ABI attribute on VP floating intrinsic')
        if reduction:
            self.vector_elements(operands[1].type)
        if (reduction or op in VP_FLOAT_BINARY or op in VP_FLOAT_CONVERSIONS or op in FLOAT_FUSED or
                op in VP_FLOAT_ROUND or op in ('fcmp','sqrt')):
            operation = 'VP floating comparisons' if op=='fcmp' else f'VP {op}'
            if any(re.search(r'\bstrictfp\b',mask_strings(attr.decode())) for attr in inst.attributes):
                raise LLVMError(f'strictfp {operation} is unsupported')
            if op in VP_FLOAT_INTEGER_ROUND:
                self.floating_environment(function,operation)
                self.floating_type(operands[0].type,operation,allow_half=True,allow_bfloat=True,allow_quad=True,
                                   allow_x87=True)
                integer_width(self.vector_elements(inst.type)[0])
                self.check_x86_integer_input_mode(inst,operands[0].type,function)
            elif op in VP_FLOAT_ROUND or op in ('fcmp','sqrt'):
                self.float_arithmetic_modes[inst] = self.floating_denormal_modes(
                    function,operands[0].type,operation,allow_half=True,x86_runtime=True,allow_bfloat=True,
                    allow_quad=True,allow_x87=True,allow_double_double=op=='fcmp')
            elif op in FLOAT_PRECISION_CASTS:
                # LLVM verification already checks the cast direction.
                self.check_float_precision_cast(inst,operands[0].type,function,allow_half=True,allow_bfloat=True,
                                                allow_quad=True)
            elif op in INT_FLOAT_CASTS:
                self.check_integer_float_cast(op,operands[0].type,inst.type,function,allow_half=True)
                if op in ('fptosi','fptoui'):
                    self.check_x86_integer_input_mode(inst,operands[0].type,function)
            else:
                quad = op in FP128_ARITHMETIC or op in VP_FLOAT_MINMAX or reduction
                self.check_floating_arithmetic(inst,function,operation,allow_half=element=='f16',
                                               x86_runtime=op!='frem',allow_bfloat=True,
                                               allow_quad=quad,allow_x87=True,
                                               allow_double_double=op in VP_FLOAT_MINMAX or reduction)
        else:
            self.floating_type(operands[1 if selection else 0].type,f'VP {op}',allow_half=element=='f16',
                               allow_bfloat=True,allow_quad=True,allow_x87=op in VP_FLOAT_PAYLOAD_OPS,
                               allow_double_double=op in VP_FLOAT_PAYLOAD_OPS)
            if op=='is.fpclass' and (operands[1].value_kind.name!='constant_int' or
                                     operands[1].get_constant_value()>1023):
                raise LLVMError('vp.is.fpclass requires a constant i32 class mask between 0 and 1023')

    def vector_predication(self, name, args, active, *, modes=('ieee','ieee'), widened_binary32=False):
        """Only enabled lanes execute; disabled arithmetic lanes stay poison."""
        c = self.c
        op,*shapes = re.split(r'\.(?:nx)?v',name[8:],maxsplit=2)
        shape = shapes[0]
        source_fraction = BFLOAT_FRACTION_WIDTH if shapes[-1].endswith('bf16') else None
        double_double = shapes[-1].endswith('ppcf128')
        count = len(args[-2])
        evl = args[-1]
        self.flag('trap.unsupported_poison_vp_control',evl.poison,active)
        bad_length = c.lt(c.const(count,32),evl.value)
        self.flag('trap.unsupported_vp_pivot' if op=='merge' else 'trap.undefined_behavior',
                  c.AND(c.NOT(evl.poison),bad_length),active)
        active = c.AND(active,c.NOT(evl.poison))
        in_range = [c.lt(c.const(i,32),evl.value) for i in range(count)]
        if op in ('select','merge'):
            condition,yes,no = args[:3]
            result = []
            for within,cond,a,b in zip(in_range,condition,yes,no):
                chosen = self.add_poison(self.mux(cond.value.bits[0],a,b),cond.poison)
                zero = Pointer(c.const(0,32),c.const(0,64)) if isinstance(a,Pointer) else Scalar(c.const(0,a.value.width))
                result.append(self.mux(within,chosen,b if op=='merge' else zero))
            return tuple(result)
        mask = args[-2]
        enabled = []
        for within,condition in zip(in_range,mask):
            self.flag('trap.unsupported_poison_vp_control',condition.poison,c.AND(active,within))
            enabled.append(c.AND(within,c.AND(c.NOT(condition.poison),condition.value.bits[0])))
        def calculate(operation,values,when):
            if operation in VP_BINARY: return self.binary(None,*values,when,opcode=operation)
            return self.intrinsic(f'llvm.{operation}.i{values[0].value.width}',values,when)
        if op.startswith('reduce.'):
            result,values = args[:2]
            operation = op[7:]
            if operation in FLOAT_REDUCTIONS:
                return self.vp_floating_reduce(operation,result,values,enabled,modes,fraction_width=source_fraction,
                                               double_double=double_double)
            for on,lane in zip(enabled,values):
                if on!=0: result = self.mux(on,calculate(operation,[result,lane],c.AND(active,on)),result)
            return result
        if op in ('ptrtoint','inttoptr'):
            typ = self.typed_source('ptr' if op=='inttoptr' else 'i'+shape.split('i')[1])
            zero = self.zero(typ,1)
            return tuple(self.mux(on,self.pointer_cast(lane,typ),zero) if on!=0 else zero
                         for on,lane in zip(enabled,args[0]))
        if op in ('trunc','zext','sext') or op in VP_FLOAT_CONVERSIONS:
            width = int(re.fullmatch(r'[0-9]+(?:[if]|bf)([0-9]+)',shape)[1])
        else: width = 1 if op in ('icmp','fcmp','is.fpclass') else args[0][0].value.width
        result_fraction = BFLOAT_FRACTION_WIDTH if shape.endswith('bf16') else None
        result = []
        for i,on in enumerate(enabled):
            zero = Scalar(c.const(0,width),1)
            if on==0:
                result.append(zero)
                continue
            values = [a[i] if isinstance(a,tuple) else a for a in args[:-2]]
            if op in ('trunc','zext','sext'):
                value = Scalar(self.resize(values[0].value,width,op=='sext'),values[0].poison,origins=values[0].origins)
            elif op in FLOAT_PRECISION_CASTS:
                value = self.floating_convert(values[0],modes,result_width=width,source_fraction=source_fraction,
                                              result_fraction=result_fraction)
            elif op in ('sitofp','uitofp'):
                value = self.integer_to_float(values[0],width,signed=op=='sitofp',nneg=False,
                                              fraction_width=result_fraction)
            elif op in ('fptosi','fptoui'):
                value = self.float_to_integer(values[0],width,signed=op=='fptosi',input_mode=modes[1],
                                              fraction_width=source_fraction)
            elif op in VP_FLOAT_ROUND:
                value = self.floating_round(VP_FLOAT_ROUND[op],values[0],modes[1],fraction_width=source_fraction)
            elif op in VP_FLOAT_INTEGER_ROUND:
                value = self.floating_round_to_integer('roundeven',values[0],width,modes[1],
                                                       fraction_width=source_fraction)
            elif op=='fcmp':
                a,b,predicate = values
                value = self.floating_compare(predicate,a,b,modes[1],fraction_width=source_fraction,
                                              double_double=double_double)
            elif op=='is.fpclass':
                value = self.floating_class(*values,source_fraction,double_double=double_double)
            elif op in ('fneg','fabs'):
                value = self.floating_sign(values[0],negate=op=='fneg',double_double=double_double)
            elif op=='copysign':
                value = self.floating_copy_sign(*values,double_double=double_double)
            elif op in FLOAT_FUSED:
                value = self.floating_fma(*values,modes,fraction_width=source_fraction)
            elif op=='sqrt':
                value = self.floating_sqrt(values[0],modes[1],fraction_width=source_fraction)
            elif op in VP_FLOAT_MINMAX:
                value = self.floating_minmax(op,values,modes,fraction_width=source_fraction,double_double=double_double)
            elif op=='frem':
                value = self.floating_remainder(*values,modes,widened_binary32=widened_binary32,
                                                fraction_width=source_fraction)
            elif op in FLOAT_BINARY:
                value = self.floating_binary(op,*values,modes,fraction_width=source_fraction)
            elif op=='icmp':
                a,b,predicate = values
                if isinstance(a,Pointer):
                    opaque = c.OR(self.stack_token(a),self.stack_token(b))
                    if opaque!=0: self.flag('trap.stack_token_as_pointer',opaque,c.AND(active,on))
                    if predicate in ('eq','ne'):
                        bit = self.pointer_equal(a,b)
                        if predicate=='ne': bit = c.NOT(bit)
                    else:
                        x,y = (self.resize(self.pointer_address(p),self.pointer_width) for p in (a,b))
                        if predicate[1:] in ('gt','le'): x,y = y,x
                        bit = c.lt(x,y,predicate[0]=='s')
                        if predicate[1:] in ('le','ge'): bit = c.NOT(bit)
                elif predicate in ('eq','ne'):
                    bit = c.eq(a.value,b.value)
                    if predicate=='ne': bit = c.NOT(bit)
                else:
                    x,y = a.value,b.value
                    if predicate[1:] in ('gt','le'): x,y = y,x
                    bit = c.lt(x,y,predicate[0]=='s')
                    if predicate[1:] in ('le','ge'): bit = c.NOT(bit)
                value = Scalar(Value((bit,)),c.OR(a.poison,b.poison),origins=self.value_origins((a,b)))
            else: value = calculate(op,values,c.AND(active,on))
            result.append(self.mux(on,value,zero))
        return tuple(result)

    def vp_floating_reduce(self, operation, start, values, enabled, modes, *, fraction_width=None,
                           double_double=False):
        extreme = FLOAT_EXTREMA_REDUCTIONS.get(operation)
        if not extreme:
            result = start
            for on,lane in zip(enabled,values):
                if on!=0:
                    value = self.floating_binary(operation,result,lane,modes,fraction_width=fraction_width)
                    result = self.mux(on,value,result)
            return result
        if not any(enabled):
            return start
        output_mode,input_mode = modes
        result = self.flush_float_subnormal(start,input_mode,fraction_width=fraction_width,double_double=double_double)
        any_enabled = 0
        # Keep intermediates in the input domain until the final output flush.
        for on,lane in zip(enabled,values):
            if on!=0:
                lane = self.flush_float_subnormal(lane,input_mode,fraction_width=fraction_width,
                                                  double_double=double_double)
                value = self.floating_minmax(extreme,(result,lane),('ieee','ieee'),fraction_width=fraction_width,
                                             double_double=double_double)
                result = self.mux(on,value,result)
                any_enabled = self.c.OR(any_enabled,on)
        result = self.finish_float_denormals(result,output_mode,0,tiny=0,fraction_width=fraction_width,
                                            double_double=double_double)
        return self.mux(any_enabled,result,start)

    def check_vp_structure(self, inst, definition, operands, parameters):
        lanes = self.vector_elements(inst.type)
        if str(lanes[0]) in FLOAT_STORAGE_WIDTHS:
            self.floating_type(inst.type,'VP vector structure',allow_half=True,allow_bfloat=True,allow_quad=True,
                               allow_x87=True,allow_double_double=True)
        attributes = ' '.join(parameters)+' '+self.function_header(definition)
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
            raise LLVMError('unsupported ABI attribute on VP vector structure intrinsic')
        if definition.name.startswith('llvm.experimental.vp.splice.'):
            immediate = operands[2]
            if immediate.value_kind.name!='constant_int' or str(immediate.type)!='i32':
                raise LLVMError('VP splice requires a constant i32 offset')
            offset = immediate.get_constant_value()
            if offset>>31: offset -= 1<<32
            if not -len(lanes)<=offset<len(lanes):
                raise LLVMError('VP splice offset must be in [-N,N)')

    def vp_structure(self, op, typ, args, active):
        """Copy selected payload lanes while keeping the EVL and mask controls separate."""
        c = self.c
        lanes = self.vector_elements(typ)
        count = len(lanes)
        zero = self.zero(lanes[0])
        poison = self.add_poison(zero,1)
        evl = args[-1]
        bad_length = c.lt(c.const(count,32),evl.value)
        control_poison = evl.poison
        if op=='splice':
            left,right,immediate,mask,source_length,_ = args
            offset = c.known(immediate.value)
            if offset>>31: offset -= 1<<32
            minimum = -offset if offset<0 else offset+1
            source_bad = c.OR(c.lt(c.const(count,32),source_length.value),
                              c.lt(source_length.value,c.const(minimum,32)))
            bad_length = c.OR(bad_length,source_bad)
            control_poison = c.OR(control_poison,c.OR(source_length.poison,immediate.poison))
        else:
            value,mask,_ = args
        self.flag('trap.unsupported_poison_vp_control',control_poison,active)
        self.flag('trap.undefined_behavior',c.AND(c.NOT(control_poison),bad_length),active)
        active = c.AND(active,c.NOT(c.OR(control_poison,bad_length)))

        # Decode the bounded prefix length once. Each possible length describes
        # a constant lane mapping, so the multiplexers preserve lane provenance.
        routes = []
        if op=='reverse':
            for length in range(1,count+1):
                hit = c.eq(evl.value,c.const(length,32))
                if hit!=0: routes.append((hit,value[:length][::-1]))
        elif op=='splice':
            for length in range(minimum,count+1):
                hit = c.eq(source_length.value,c.const(length,32))
                if hit!=0:
                    start = offset if offset>=0 else length+offset
                    routes.append((hit,left[start:length]+right))

        result = []
        for i,condition in enumerate(mask):
            within = c.lt(c.const(i,32),evl.value)
            self.flag('trap.unsupported_poison_vp_control',condition.poison,c.AND(active,within))
            enabled = c.AND(within,c.AND(c.NOT(condition.poison),condition.value.bits[0]))
            lane = poison
            if enabled!=0:
                if op=='splat':
                    lane = value
                else:
                    for hit,values in routes:
                        if i<len(values): lane = self.mux(hit,values[i],lane)
                lane = self.mux(enabled,lane,poison)
            # LLVM 20 specifies an undefined splice tail. Refine it to zero.
            result.append(self.mux(within,lane,zero) if op=='splice' else lane)
        return tuple(result)

    def function_vscale_bounds(self, function):
        return vscale_bounds(self.function_attributes.get(function,''))

    def vector_scale_bounds(self, function):
        # LLVM vscale is constant throughout execution, so both contracts apply.
        minimum,maximum = self.function_vscale_bounds(function)
        entry_minimum,entry_maximum = self.entry_vscale_bounds
        minimum = max(minimum,entry_minimum)
        maximum = min((bound for bound in (maximum,entry_maximum) if bound is not None),default=None)
        if maximum is not None and minimum>maximum:
            raise LLVMError('function vscale_range conflicts with the entry vscale_range')
        return minimum,maximum

    def check_vector_length(self, inst, operands, function, name):
        count,factor,scalable = operands[:3]
        width = integer_width(count.type)
        if (str(factor.type)!='i32' or factor.value_kind.name!='constant_int' or
                not 1<=factor.get_constant_value()<=16):
            raise LLVMError('vector length requires a constant i32 factor between 1 and 16')
        if str(scalable.type)!='i1' or scalable.value_kind.name!='constant_int':
            raise LLVMError('vector length requires a constant i1 scalable flag')
        if scalable.get_constant_value():
            minimum,maximum = self.vector_scale_bounds(function)
            capacity = factor.get_constant_value()*minimum
            # Every possible vector width can hold this count when even the
            # minimum capacity can hold it.
            kind = count.value_kind.name
            if kind=='constant_int': count_bound = count.get_constant_value()
            elif kind in ('poison_value','undef_value'): count_bound = 0
            else: count_bound = (1<<width)-1
            if minimum!=maximum and count_bound>capacity:
                raise LLVMError('scalable vector length requires an exact vscale_range or a count within minimum capacity')
            self.scaled_vector_lengths[inst] = capacity
        self.vector_length_intrinsics.add(name)

    def check_vector_structure(self, inst, name, operands):
        """Validate static lane wiring and immediates before optimization."""
        kind = intrinsic_kind(name)
        if kind=='stepvector':
            if integer_width(self.vector_elements(inst.type)[0])<8:
                raise LLVMError('stepvector requires integer elements at least 8 bits wide')
            return
        if kind=='active_mask':
            integer_width(operands[0].type)
            return
        if VECTOR_INTERLEAVE.match(name):
            parameters = tuple(arg.type for arg in operands[:-1])
            wide = interleave_wide_type(name,inst.type,parameters)
            elements = self.vector_elements(wide)
            element = str(elements[0])
            suffix = VECTOR_OVERLOAD_SUFFIXES.get(element,element)
            signature = self.functions[name].global_value_type
            scalable = 'nx' if wide.type_kind.name=='scalable_vector' else ''
            if (name.rsplit('.',1)[1]!=f'{scalable}v{wide.element_count}{suffix}' or signature.is_function_vararg or
                    signature.get_function_return()!=inst.type or signature.get_function_parameters()!=parameters):
                raise LLVMError('vector interleave requires a matching overload and declaration')
            return
        canonical = vector_wiring_name(name)
        op = VECTOR_WIRING.match(canonical)[1]
        if op not in VECTOR_SPLICES and op not in ('insert','extract'): return
        if op in ('splice.left','splice.right'):
            signature = self.functions[name].global_value_type
            if canonical.rsplit('.',1)[1]!=directional_splice_overload(name,signature):
                raise LLVMError('directional vector splice requires a matching overload')
            check_directional_splice_call(inst,operands[:-1],signature,op.rsplit('.',1)[1])
            self.vector_elements(inst.type)
            return
        index = operands[-2]
        bits = 32 if op in VECTOR_SPLICES else 64
        if str(index.type)!=f'i{bits}' or index.value_kind.name!='constant_int':
            raise LLVMError(f'vector {op} requires a constant i{bits} index')
        number = index.get_constant_value()
        count = len(self.vector_elements(operands[0].type))
        if op=='splice':
            signed = number-(1<<32) if number>>31 else number
            if not -count<=signed<count: raise LLVMError('vector splice index must be in [-N,N)')
        else:
            subvector = operands[1].type if op=='insert' else inst.type
            subcount = len(self.vector_elements(subvector))
            if subvector.type_kind.name=='scalable_vector': number *= self.vector_scale()
            out_of_bounds = number+subcount>count and operands[0].type.type_kind.name!='scalable_vector'
            if number%subcount or out_of_bounds:
                raise LLVMError(f'vector {op} index must be a subvector-length multiple within the source vector')

    def fixed_point(self, name, args, active):
        """Exact widened arithmetic followed by one selected LLVM rounding."""
        c = self.c
        a,b,scale = args
        distance = c.known(scale.value)  # Validated immarg, never runtime specialization.
        signed = name.startswith('llvm.s')
        width = a.value.width
        wide = 2*width
        x,y = self.resize(a.value,wide,signed),self.resize(b.value,wide,signed)
        poison = self.any_poison((a,b,scale))
        if 'mul.fix' in name:
            product = c.mul(x,y)
            # Arithmetic right shift chooses rounding toward negative infinity;
            # unsigned multiplication rounds downward as well.
            value = Value(product.bits[distance:]+(product.bits[-1] if signed else 0,)*distance)
        else:
            x = Value((0,)*distance+x.bits[:wide-distance])
            zero = c.const(0,wide)
            self.flag('trap.undefined_behavior',c.OR(b.poison,c.NOT(c.nonzero(b.value))),active)
            if signed:
                sign = c.XOR(x.bits[-1],y.bits[-1])
                x = c.add_subtract(zero,x,x.bits[-1])
                y = c.add_subtract(zero,y,y.bits[-1])
            value,_ = c.unsigned_divmod(x,y)
            if signed: value = c.add_subtract(zero,value,sign)
            # Division chooses truncation toward zero, another permitted LLVM
            # rounding. The widened numerator cannot overflow its 2N bits.
        result = Value(value.bits[:width])
        overflow = c.NOT(c.eq(value,self.resize(result,wide,signed)))
        if '.sat.' in name:
            clamp = (c.mux(value.bits[-1],c.const(1<<(width-1),width),c.const((1<<(width-1))-1,width))
                     if signed else c.const((1<<width)-1,width))
            result = c.mux(overflow,clamp,result)
        else:
            self.flag('trap.undefined_behavior',c.AND(c.NOT(poison),overflow),active)
        return Scalar(result,poison)

    def check_vp_memory(self, inst, name, operands, definition):
        op,shape,strided = vp_memory_parts(name)
        load = op in ('load','load.ff','gather')
        typ = inst.type if load else operands[0].type
        if op=='load.ff':
            result = f'{{ {overloaded_type(shape)}, i32 }}'
            mask = overloaded_type(re.match(VECTOR_OVERLOAD,shape)[0]+'i1')
            signature = definition.global_value_type
            if (not definition.is_declaration or str(typ)!=result or
                    str(signature.get_function_return())!=result or signature.is_function_vararg or
                    tuple(map(str,signature.get_function_parameters()))!=('ptr',mask,'i32') or
                    tuple(str(x.type) for x in operands[:-1])!=('ptr',mask,'i32')):
                raise LLVMError('fault-only-first loads require a vector and i32 result with a matching mask')
            typ = next(iter(typ.elements))
        element = self.vector_elements(typ)[0]
        width = self.pointer_width if element.is_pointer else bit_width(element)
        if str(element) in FLOAT_STORAGE_WIDTHS: self.floating_bits_used = True
        if not strided and op in ('load','load.ff','store'):
            self.check_packed_memory_element(element,width,'contiguous VP memory')
        _,parameters,_ = call_parts(inst)
        attributes = ' '.join(parameters)+' '+self.function_header(definition)
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
            raise LLVMError('unsupported ABI attribute on VP memory intrinsic')
        pointer_index = 0 if load else 1
        if strided: integer_width(operands[pointer_index+1].type)
        declaration_attrs = ' '.join(a.decode() for a in list(definition.arguments)[pointer_index].attributes)
        aligns = [int(m[1]) for m in re.finditer(r'\balign (\d+)\b',syntax_text(parameters[pointer_index]+' '+declaration_attrs))]
        self.vp_memory_alignments[inst] = max(aligns) if aligns else self.abi_alignment(element if strided or op in ('gather','scatter') else typ)

    def masked_memory_shape(self, shape):
        lanes = self.vector_elements(self.typed_source(overloaded_type(shape)))
        return len(lanes),lanes[0]

    def vp_memory(self, name, args, active):
        """VP memory is masked memory with a finite, checked length predicate."""
        c = self.c
        op,shape,strided = vp_memory_parts(name)
        count,element = self.masked_memory_shape(shape)
        mask,evl,alignment = args[-3:]
        self.flag('trap.unsupported_poison_vp_control',evl.poison,active)
        self.flag('trap.undefined_behavior',c.AND(c.NOT(evl.poison),c.lt(c.const(count,32),evl.value)),active)
        active = c.AND(active,c.NOT(evl.poison))
        if op=='load.ff':
            return self.vp_fault_first_load(args[0],element,mask,evl,c.known(alignment.value),active)
        enabled = []
        for i,condition in enumerate(mask):
            within = c.lt(c.const(i,32),evl.value)
            self.flag('trap.unsupported_poison_vp_control',condition.poison,c.AND(active,within))
            on = c.AND(within,c.AND(c.NOT(condition.poison),condition.value.bits[0]))
            enabled.append(Scalar(Value((on,))))
        if strided:
            pointer_index = 0 if op=='load' else 1
            pointer,stride = args[pointer_index:pointer_index+2]
            accessing = 0
            for condition in enabled: accessing = c.OR(accessing,condition.value.bits[0])
            accessing = c.AND(active,accessing)
            self.flag('trap.unsupported_poison_vp_stride',stride.poison,accessing)
            active = c.AND(active,c.NOT(stride.poison))
            # Alignment describes the base, not every strided address. A byte
            # stride can reduce the alignment of later lanes to one byte.
            align = c.known(alignment.value)
            misaligned = c.nonzero(Value(pointer.offset.bits[:align.bit_length()-1]))
            self.flag('trap.invalid_memory',misaligned,accessing)
            index_width = self.pointer_index_width
            step = self.resize(stride.value,index_width,True)
            addresses = tuple(Pointer(pointer.object,self.indexed_offset(pointer,c.mul(step,c.const(i,index_width))),
                                      c.OR(pointer.poison,stride.poison)) for i in range(count))
            args = [addresses] if op=='load' else [args[0],addresses]
            op = 'gather' if op=='load' else 'scatter'
            alignment = Scalar(c.const(1,64))
        # Explicit promises also poison misaligned pointers at the call. With
        # no alignment attribute, LLVM uses vector ABI alignment for contiguous
        # accesses and scalar ABI alignment for indexed accesses.
        if op in ('load','gather'):
            arguments = [args[0],alignment,tuple(enabled),tuple(self.zero(element,1) for _ in range(count))]
        else: arguments = [args[0],args[1],alignment,tuple(enabled)]
        return self.masked_memory('llvm.masked.'+op,arguments,active,element=element)

    def vp_fault_first_load(self, pointer, element, mask, evl, alignment, active):
        c = self.c
        stride = self.store_size(element)
        unreadable = self.zero(element,1)
        values = []
        length,stopped,base_readable = evl.value,0,0
        for i,condition in enumerate(mask):
            within = c.lt(c.const(i,32),evl.value)
            visit = c.AND(within,c.NOT(stopped))
            self.flag('trap.unsupported_poison_vp_control',condition.poison,c.AND(active,visit))
            enabled = c.AND(visit,c.AND(c.NOT(condition.poison),condition.value.bits[0]))
            when = c.AND(active,enabled)
            if i==0:
                value,base_readable = self.memory_access(pointer,element,when,alignment=alignment,probe_load=True)
                self.flag('trap.invalid_memory',c.NOT(base_readable),when)
                readable = base_readable
            elif c.AND(enabled,base_readable)!=0:
                address = self.byte_offset(pointer,Scalar(c.const(i*stride,64)))
                value,readable = self.memory_access(address,element,c.AND(when,base_readable),probe_load=True)
                readable = c.AND(base_readable,readable)
            else:
                value,readable = unreadable,0
            values.append(self.mux(c.AND(enabled,readable),value,unreadable))
            if i:
                failed = c.AND(enabled,c.NOT(readable))
                length = c.mux(failed,c.const(i,32),length)
                stopped = c.OR(stopped,failed)
        origins = self.guard_origins(evl.origins,c.NOT(stopped))
        return tuple(values),Scalar(length,evl.poison,origins=origins)

    def check_dependence_mask(self, inst, definition, operands):
        _,overload,address_type = LOOP_DEPENDENCE_MASK.fullmatch(definition.name).groups()
        result = overloaded_type(overload)
        if address_type:
            integer_width(address_type)
            expected = (address_type,)*3
        else:
            if not self.virtual_pointers:
                raise LLVMError("pointer loop dependence masks require pointer_model='virtual'")
            expected = ('ptr','ptr','i64')
        signature = definition.global_value_type
        if (not definition.is_declaration or str(inst.type)!=result or
                str(signature.get_function_return())!=result or signature.is_function_vararg or
                tuple(map(str,signature.get_function_parameters()))!=expected or
                tuple(str(x.type) for x in operands[:-1])!=expected or operands[2].value_kind.name!='constant_int'):
            raise LLVMError('loop dependence masks require matching address types and a constant element size')
        self.vector_elements(inst.type)

    def dependence_mask(self, name, args, active):
        c = self.c
        a,b,element = args
        operation,overload,address_type = LOOP_DEPENDENCE_MASK.fullmatch(name).groups()
        if address_type:
            left,right = a.value,b.value
        else:
            self.flag('trap.stack_token_as_pointer',c.OR(self.stack_token(a),self.stack_token(b)),active)
            left,right = (self.resize(self.pointer_address(p),self.pointer_width) for p in (a,b))
        count,_ = self.masked_memory_shape(overload)
        stride = c.known(element.value)
        span = stride*count
        before = c.lt(right,left)
        equal = c.eq(left,right)
        low,high = c.mux(before,right,left),c.mux(before,left,right)
        # Widen the distance so an element size and vector span can exceed
        # the modeled address space without truncating the comparisons.
        width = max(left.width+1,span.bit_length())
        distance = self.resize(c.add(high,low,True),width)
        limit = 1<<left.width
        wraps = 1 if span>=limit else c.NOT(c.lt(high,c.const(limit-span,high.width)))
        overlap = c.lt(distance,c.const(span,width))
        poison = c.OR(self.any_poison(tuple(args)),c.AND(wraps,overlap))
        safe = c.OR(before,equal) if operation=='war' else equal
        return tuple(Scalar(Value((c.OR(safe,c.lt(c.const(i*stride,width),distance)),)),poison)
                     for i in range(count))

    def check_masked_memory(self, inst, name, operands, definition):
        op = name.removeprefix('llvm.').removeprefix('fontcircuit.').split('.')[1]
        if name.startswith(MASKED_ALIGNMENT_COMPAT):
            signature = definition.global_value_type
            if (masked_compat_name(op,signature)!=name or signature.get_function_return()!=inst.type or
                    signature.get_function_parameters()!=tuple(arg.type for arg in operands[:-1])):
                raise LLVMError('masked memory requires a matching call signature')
        typ = inst.type if op in ('load','expandload','gather') else operands[0].type
        element = self.vector_elements(typ)[0]
        width = self.pointer_width if element.is_pointer else bit_width(element)
        if str(element) in FLOAT_STORAGE_WIDTHS: self.floating_bits_used = True
        if op not in ('gather','scatter'):
            self.check_packed_memory_element(element,width,'masked memory')
        prefix,parameters,_ = call_parts(inst)
        call_attributes = syntax_text(' '.join((prefix,*parameters)))
        if re.search(r'\b(?:noundef|dereferenceable(?:_or_null)?)\b',call_attributes):
            self.masked_call_contracts_used = True
        attributes = ' '.join(parameters)+' '+self.function_header(definition)
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
            raise LLVMError('unsupported ABI attribute on masked memory intrinsic')
        if op in ('load','store','gather','scatter'):
            pointer_index = 0 if op in ('load','gather') else 1
            if len(parameters)==3:
                # The three-argument form carries alignment on its pointer.
                align = re.search(r'\balign (\d+)\b',syntax_text(parameters[pointer_index]))
                self.masked_alignment_operands[inst] = pointer_index+1,int(align[1]) if align else 1
                return
            check_masked_alignment(operands[pointer_index+1],indexed=op in ('gather','scatter'))

    def check_packed_memory_element(self, element, width, operation):
        # For x87, contiguous and compacting operations use the packed vector
        # layout. A lane occupies ten bytes even if scalar GEPs step by sixteen.
        if str(element)=='x86_fp80':
            return
        if width<8 or width&(width-1) or self.abi_size(element)!=width//8:
            raise LLVMError(f'{operation} requires i8/i16/i32/i64/i128, bfloat, binary16/binary32/binary64/binary128, '
                            'or pointer lanes without scalar allocation padding')

    def masked_memory(self, name, args, active, *, element=None):
        c = self.c
        parts = name.removeprefix('llvm.').removeprefix('fontcircuit.').split('.')
        op = parts[1]
        load = op in ('load','expandload','gather')
        packed = op in ('expandload','compressstore')
        if load:
            pointer = args[0]
            mask,payload = args[-2:]
        else:
            payload,pointer = args[:2]
            mask = args[-1]
        indirect = op in ('gather','scatter')
        if element is None:
            _,element = self.masked_memory_shape(parts[2])
        stride = self.store_size(element)
        alignment = 1 if packed else c.known(args[1 if load else 2].value)
        if indirect and alignment==0: alignment = self.abi_alignment(element)
        # A poison predicate is outside this bounded memory subset. Diagnose
        # it explicitly rather than silently choosing which accesses happen.
        self.flag('trap.unsupported_poison_mask',self.any_poison(mask),active)
        enabled = 0
        for lane in mask: enabled = c.OR(enabled,lane.value.bits[0])
        if not indirect:
            misaligned = c.nonzero(Value(pointer.offset.bits[:alignment.bit_length()-1]))
            self.flag('trap.invalid_memory',misaligned,c.AND(active,enabled))
        position = c.const(0,64)
        result = []
        for i,(condition,value) in enumerate(zip(mask,payload)):
            displacement = position if packed else c.const(i*stride,64)
            address = pointer[i] if indirect else Pointer(pointer.object,self.indexed_offset(pointer,displacement),pointer.poison)
            lane_active = c.AND(active,condition.value.bits[0])
            # Scatter lanes execute in increasing index order. The highest
            # enabled lane wins when destinations overlap, as LLVM requires.
            accessed = self.memory_access(address,element,lane_active,None if load else value,alignment if indirect else 1)
            if load: result.append(self.mux(condition.value.bits[0],accessed,value))
            if packed: position = c.add(position,c.mux(condition.value.bits[0],c.const(stride,64),c.const(0,64)))
        return tuple(result) if load else ()

    def objectsize(self, name, args):
        c = self.c
        pointer,minimum,null_unknown,dynamic = args
        minimum,null_unknown,dynamic = (c.known(x.value) for x in (minimum,null_unknown,dynamic))
        width = int(name.split('.')[2][1:])
        unknown = c.const(0 if minimum else -1,width)
        if not dynamic:
            if self.virtual_pointers and c.known(self.pointer_address(pointer))==self.null_pointer_bits:
                return Scalar(c.mux(pointer.poison,c.const(0,width),unknown if null_unknown else c.const(0,width)))
            facts = self.pointer_facts(pointer)
            sizes = []
            if facts is not None:
                for identity,offset in sorted(facts):
                    if identity==0:
                        if null_unknown or (self.virtual_pointers and offset!=0): break
                        sizes.append(0)
                        continue
                    if identity not in self.object_sizes or offset>>(64-1): break
                    size = c.known(self.object_extent(identity))
                    if size is None: break
                    sizes.append(max(size-offset,0))
                else:
                    result = c.const((min(sizes) if minimum else max(sizes)) if sizes else 0,width)
                    return Scalar(c.mux(pointer.poison,c.const(0,width),result))
            return Scalar(c.mux(pointer.poison,c.const(0,width),unknown))
        result = unknown
        if not null_unknown:
            null = self.pointer_is_null(pointer) if self.virtual_pointers else c.eq(pointer.object,c.const(0,32))
            result = c.mux(null,c.const(0,width),result)
        for identity in self.object_sizes:
            size = self.object_extent(identity)
            remaining = c.add(size,pointer.offset,True)
            remaining = c.mux(c.lt(size,pointer.offset),c.const(0,64),remaining)
            result = c.mux(c.eq(pointer.object,c.const(identity,32)),self.resize(remaining,width),result)
        if self.virtual_pointers:
            result = c.mux(self.pointer_is_null(pointer),unknown if null_unknown else c.const(0,width),result)
        # LLVM may refine objectsize(poison) to zero. This query never accesses
        # memory, including when the object's lifetime has already ended.
        return Scalar(c.mux(pointer.poison,c.const(0,width),result))

    def check_library_signature(self, function, inst=None,
                                message='library function addresses require a standard ccc signature', *, exception_sret=False):
        if function.linkage.name!='external': raise LLVMError('unsupported external function declaration linkage')
        result,parameters,convention,varargs,abi = self.function_signature(function)
        name = self.symbol_key(function)
        expected_result,expected_parameters = LIBRARY_SIGNATURES[name]
        if self.pointer_width==32:
            if name in LP64_RUNTIME_LIBRARIES:
                raise LLVMError('the modeled C++ runtime call requires 64-bit pointers')
            if name in SIZE_T_LIBRARIES:
                if expected_result=='i64': expected_result = 'i32'
                expected_parameters = tuple('i32' if typ=='i64' else typ for typ in expected_parameters)
                message = message.replace('size_t64','size_t32')
        if name in EH_STANDARD_METHODS:
            expected_result = self.standard_exception_method_result(EH_STANDARD_METHODS[name][1])
        if self.va_list_abi=='darwin_arm64' and name in EXCEPTION_PTR_METHODS and re.search(r'13exception_ptr[CD][12]E',name):
            expected_result = 'ptr'  # The constructor/destructor returns this.
        unsupported = re.search(r'\b(?:byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',
                                syntax_text(self.function_header(function)))
        invalid_abi = any(abi)
        if exception_sret:
            if not abi or not abi[0] or abi[0][0]!='sret' or any(abi[1:]): raise LLVMError(message)
            storage = self.abi_type(abi[0])
            invalid_abi = (not storage.is_struct or tuple(map(str,storage.elements))!=('ptr',) or
                           self.abi_size(storage)!=8 or self.abi_alignment(storage)!=8)
        if (str(result)!=expected_result or tuple(map(str,parameters))!=expected_parameters or convention!='ccc' or
                varargs or invalid_abi or unsupported or
                (inst is not None and self.call_signature(inst)!=self.function_signature(function))):
            raise LLVMError(message)

    def check_library_call(self, inst, function):
        name = self.symbol_key(function)
        if name in CHECKED_MEMORY: self.check_checked_memory(inst,function)
        elif name in CHECKED_STRINGS:
            self.check_library_signature(function,inst,'checked string calls require the standard ccc signature with size_t64')
            self.check_builtin_control(inst,function,'checked string')
        elif name in BYTE_LIBRARY: self.check_byte_library(inst,function)
        elif name in C_ROUNDING_LIBRARY:
            self.check_library_signature(function,inst,'C rounding calls require their standard ccc signatures')
            self.check_builtin_control(inst,function,'C rounding')
            if self.c_rounding_abi is None:
                raise LLVMError('C rounding calls require a supported target libc ABI')
            self.floating_bits_used = True
            self.c_fenv_calls.add(name)
        elif name in C_FP_STATUS_LIBRARY:
            self.check_library_signature(function,inst,'C exception status calls require their standard ccc signatures')
            self.check_builtin_control(inst,function,'C exception status')
            if self.c_fp_status_abi is None:
                raise LLVMError('C exception status calls require a supported target libc ABI')
            self.floating_bits_used = True
            self.c_fenv_calls.add(name)
        elif name in C_FP_ENVIRONMENT_LIBRARY:
            self.check_library_signature(function,inst,'C floating-point environment calls require their standard ccc signatures')
            self.check_builtin_control(inst,function,'C floating-point environment')
            if self.c_fenv_abi is None:
                raise LLVMError('C floating-point environment calls require a supported target glibc ABI')
            self.x86_mxcsr_observed |= self.c_x86_fenv and name in ('fegetmode','fegetenv','feholdexcept')
            self.riscv_fcsr_written |= self.c_fenv_abi=='riscv' and name in ('fesetenv','fesetmode','feupdateenv')
            self.loongarch_fcsr_observed |= self.c_fenv_abi=='loongarch64' and name in ('fegetenv','fegetmode','feholdexcept')
            self.floating_bits_used = True
            self.c_fenv_calls.add(name)
        elif name=='_ZSt11_Hash_bytesPKvmm':
            self.check_library_signature(function,inst,'libstdc++ byte hashing requires the standard size_t64 signature')
            self.check_builtin_control(inst,function,'libstdc++ byte hashing')
            self.cxx_hash_used = True
        elif name in GUARD_LIBRARY: self.check_guard_library(inst,function)
        elif name in HEAP_LIBRARY:
            self.check_library_signature(function,inst,'heap calls require the standard ccc signature with size_t64')
            self.check_builtin_control(inst,function,'heap')
            self.heap_runtime_used = True
        elif name in CXX_HEAP:
            self.check_library_signature(function,inst,'C++ allocation calls require the Itanium size_t64 ccc signature')
            self.check_builtin_control(inst,function,'C++ allocation')
            self.heap_runtime_used = self.cxx_heap_used = True
            if CXX_HEAP[name][-1]: self.cxx_nothrow_used = True
            if name in CXX_THROWING_NEW: self.exception_type_id(EH_BAD_ALLOC)
        elif name in CXX_PLACEMENT:
            self.check_library_signature(function,inst,'placement calls require the Itanium size_t64 ccc signature')
            self.check_builtin_control(inst,function,'C++ placement')
            self.cxx_placement_used = True
        elif name in GNU_STRING_LIBRARY:
            self.check_library_signature(function,inst,'libstdc++ string helpers require their size_t64 ccc signatures')
            self.check_builtin_control(inst,function,'libstdc++ string helper')
            self.exception_throw_types.add(self.exception_type_id(EH_LENGTH_ERROR))
            self.exceptions_used = self.exception_message_runtime_used = True
            self.heap_runtime_used = self.cxx_heap_used = True
        elif name=='__dynamic_cast':
            self.check_library_signature(function,inst,'Itanium dynamic_cast requires the standard ccc signature')
            self.check_builtin_control(inst,function,'Itanium dynamic_cast')
            self.dynamic_cast_used = True
        elif name in EH_STANDARD_METHODS:
            self.check_library_signature(function,inst,'standard exception methods require the Itanium ccc signature')
            self.check_builtin_control(inst,function,'standard exception method')
            if EH_STANDARD_METHODS[name][0] in EH_MESSAGE_CLASSES:
                self.exception_message_runtime_used = True
            self.exceptions_used = True
        elif name in CXX_EXCEPTIONS:
            self.check_library_signature(function,inst,'Itanium exception calls require the standard ccc signature',
                                         exception_sret=name in EXCEPTION_PTR_SRET)
            self.check_builtin_control(inst,function,'Itanium exception runtime')
            operands = call_operands(inst)
            if operands[-1].value_kind.name!='function' and name!='_ZSt9terminatev':
                raise LLVMError('Itanium exception runtime requires direct calls')
            if name in EH_IMPLICIT_THROWS:
                self.exception_throw_types.add(self.exception_type_id(EH_IMPLICIT_THROWS[name]))
            if name in EH_MESSAGE_THROWS:
                self.exception_throw_types.add(self.exception_type_id(EH_MESSAGE_THROWS[name]))
                self.exception_message_runtime_used = True
            if name in EXCEPTION_INITIALIZERS:
                type_id = self.exception_type_uses.get(inst)
                if type_id==EH_CATCH_ALL:
                    raise LLVMError(f'{name} requires a nonnull RTTI global')
                if type_id is None: self.dynamic_exception_rtti = True
                else: self.exception_throw_types.add(type_id)
                callback = operands[2]
                if callback.value_kind.name in ('function','global_alias'):
                    target = self.function_symbol(self.symbol_key(callback))
                    if not self.exception_destructor_target(target):
                        raise LLVMError('unsupported exception destructor callback signature')
                    self.exception_destructors.add(self.symbol_key(target))
                elif callback.value_kind.name!='constant_pointer_null':
                    self.dynamic_exception_destructor = True
            if name in EH_UNEXPECTED_CALLS: self.exception_unexpected_used = True
            self.exceptions_used = True
        elif name in DESTRUCTOR_LIBRARY:
            self.check_library_signature(function,inst,'destructor runtime calls require the standard ccc signature')
            self.check_builtin_control(inst,function,'destructor runtime')
            self.destructor_runtime_used = True
            if name in THREAD_DESTRUCTOR_LIBRARY: self.thread_destructor_runtime_used = True
            if name!='__cxa_finalize': self.destructor_kinds.add(int(name!='atexit'))
        else: self.check_termination_library(inst,function)

    def check_checked_memory(self, inst, function):
        self.check_library_signature(function,inst,'checked memory calls require the plain ccc pointer/size_t64 signature')
        self.check_builtin_control(inst,function,'checked memory')

    def size_t_library_arguments(self, function, args, active):
        args = [self.call_argument(arg,' '.join(a.decode() for a in parameter.attributes),active)
                for arg,parameter in zip(args,function.arguments)]
        if self.pointer_width==64: return args
        _,types = LIBRARY_SIGNATURES[self.symbol_key(function)]
        return [Scalar(self.resize(arg.value,64),arg.poison,origins=arg.origins) if typ=='i64' else arg
                for arg,typ in zip(args,types)]

    def checked_memory(self, function, args, active):
        c = self.c
        args = self.size_t_library_arguments(function,args,active)
        dest,source,length,bound = args
        self.flag('trap.undefined_behavior',c.OR(length.poison,bound.poison),active)
        overflow = c.lt(bound.value,length.value)
        self.flag('trap.buffer_overflow',overflow,active)
        operation = CHECKED_MEMORY[self.symbol_key(function)]
        if operation=='memset': source = Scalar(self.resize(source.value,8),source.poison,origins=source.origins)
        intrinsic = 'llvm.'+operation+('.p0.i64' if operation=='memset' else '.p0.p0.i64')
        self.memory_intrinsic(intrinsic,[dest,source,length,Scalar(c.const(0,1))],c.AND(active,c.NOT(overflow)))
        header = self.function_header(function)
        return self.call_argument(dest,header[:callee_span(header)[0]],active)

    def checked_string(self, function, args, active):
        args = self.size_t_library_arguments(function,args,active)
        result = self.copy_string(CHECKED_STRINGS[self.symbol_key(function)],args[:-1],active,bound=args[-1])
        header = self.function_header(function)
        return self.call_argument(result,header[:callee_span(header)[0]],active)

    def check_byte_library(self, inst, function):
        self.check_library_signature(function,inst,'byte library calls require the standard ccc signature with size_t64')
        self.check_builtin_control(inst,function,'byte library')

    def check_builtin_control(self, inst, function, description):
        name = self.symbol_key(function)
        call_attributes = ' '.join(x.decode() for x in inst.attributes)
        attributes = ' '.join(x.decode() for value in (function,inst.function) for x in value.attributes)
        call_syntax = syntax_text(call_attributes)
        declaration_syntax = syntax_text(' '.join(x.decode() for x in function.attributes))
        disabled = (re.search(r'\bnobuiltin\b',declaration_syntax) or
                    re.search(r'(?<!\S)"(?:no-builtins|no-builtin-'+re.escape(name)+r')"(?:\s|$|=)',attributes))
        if re.search(r'\bnobuiltin\b',call_syntax) or (disabled and not re.search(r'\bbuiltin\b',call_syntax)):
            raise LLVMError(description+' declarations with nobuiltin are unsupported')

    def check_guard_library(self, inst, function):
        self.check_library_signature(function,inst,'C++ guard calls require the standard ccc guard64 signature')
        self.check_builtin_control(inst,function,'C++ guard')
        self.cxx_guards_used = True

    def check_termination_library(self, inst, function):
        name = self.symbol_key(function)
        # A nonreturning ABI stub can occupy a slot for any ccc virtual method.
        virtual_slot = name in VIRTUAL_FAILURES and call_operands(inst)[-1].value_kind.name!='function'
        signature = 'ccc void(ptr,i32,ptr,ptr)' if name==GLIBCXX_ASSERT_FAIL else 'ccc void(void)'
        self.check_library_signature(function,None if virtual_slot else inst,
                                     f'{name} calls require the standard {signature} signature')
        self.check_builtin_control(inst,function,'termination library')
        self.terminators_used.add(name)

    def guard_library(self, function, args, active):
        """Itanium guard64 protocol in closed, single-thread glyph memory.

        Only the completion byte is ABI-visible. Byte one is our private
        pending flag; no host runtime or process-persistent state is involved.
        """
        c = self.c
        pointer = self.call_argument(args[0],' '.join(x.decode() for x in next(iter(function.arguments)).attributes),active)
        typ = self.typed_source('i64')
        old = self.memory_access(pointer,typ,active,alignment=8)
        self.flag('trap.unsupported_poison_guard',old.poison,active)
        for identity in self.readonly:
            self.flag('trap.readonly_memory',c.eq(pointer.object,c.const(identity,32)),active)
        pending_value,done_value = (1<<48,1<<56) if self.big_endian else (256,1)
        empty = c.eq(old.value,c.const(0,64))
        pending = c.eq(old.value,c.const(pending_value,64))
        done = c.eq(old.value,c.const(done_value,64))
        valid = c.OR(empty,c.OR(pending,done))
        self.flag('trap.unsupported_guard_state',c.NOT(valid),active)
        name = self.symbol_key(function)
        if name=='__cxa_guard_acquire':
            self.flag('trap.recursive_static_initialization',pending,active)
            self.memory_access(pointer,typ,c.AND(active,empty),Scalar(c.const(pending_value,64)),8)
            result = Scalar(self.resize(Value((empty,)),32))
        else:
            self.flag('trap.invalid_guard_transition',c.AND(valid,c.NOT(pending)),active)
            value = done_value if name=='__cxa_guard_release' else 0
            self.memory_access(pointer,typ,c.AND(active,pending),Scalar(c.const(value,64)),8)
            result = ()
        header = self.function_header(function)
        return self.call_argument(result,header[:callee_span(header)[0]],active)

    def destructor_signature(self, function, arity, *, returns_this=False):
        result,parameters,convention,varargs,abi = self.function_signature(function)
        return ((str(result)=='void' or returns_this and str(result)=='ptr') and
                tuple(map(str,parameters))==('ptr',)*arity and
                convention=='ccc' and not varargs and not any(abi))

    def standard_destructor(self, function, arity):
        name = self.symbol_key(function)
        if arity!=1 or not (name in EH_STANDARD_DESTRUCTORS or name in GNU_STRING_DESTRUCTORS or
                            name in GNU_COW_DESTRUCTORS): return False
        self.check_library_signature(function)
        return True

    def exception_destructor_target(self, function):
        if function.is_declaration: return self.standard_destructor(function,1)
        return self.destructor_signature(function,1,returns_this=self.va_list_abi=='darwin_arm64')

    def destructor_library(self, function, args, active, depth):
        c = self.c
        name = self.symbol_key(function)
        args = [self.call_argument(value,' '.join(x.decode() for x in parameter.attributes),active)
                for value,parameter in zip(args,function.arguments)]
        if name=='__cxa_finalize':
            self.finalize_destructors(args[0],active,depth)
            return ()
        arity = int(name!='atexit')
        thread_local = name in THREAD_DESTRUCTOR_LIBRARY
        late = thread_local and self.thread_destructor_closed
        if late: self.flag('trap.late_thread_destructor',1,active)
        callback = args[0]
        argument,handle = args[1:] if arity else (None,Pointer(c.const(0,32),c.const(0,64)))
        self.lowered += len(self.exit_entries)+len(self.destructor_targets.get(arity,[]))+1
        if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
        valid = 0
        for target in self.destructor_targets.get(arity,[]):
            valid = c.OR(valid,c.eq(callback.object,c.const(self.function_ids[self.symbol_key(target)],32)))
        valid = c.AND(valid,c.NOT(c.OR(callback.poison,c.nonzero(callback.offset))))
        self.flag('trap.invalid_destructor',c.NOT(valid),active)
        self.flag('trap.undefined_behavior',handle.poison,active)
        width = self.limits.max_destructors.bit_length()+1
        pending = c.const(0,width)
        for entry in self.exit_entries: pending = c.add(pending,self.resize(Value((entry['pending'],)),width))
        full = c.NOT(c.lt(pending,c.const(self.limits.max_destructors,width)))
        self.flag('limit.destructors',full,active)
        enabled = c.AND(active,c.AND(valid,c.NOT(c.OR(full,handle.poison))))
        if late: enabled = 0
        self.exit_entries.append(dict(callback=callback,argument=argument,handle=handle,arity=arity,
                                      thread_local=thread_local,pending=enabled))
        result = Scalar(self.resize(Value((full,)),32))
        header = self.function_header(function)
        return self.call_argument(result,header[:callee_span(header)[0]],active)

    def matching_destructor(self, entry, handle, thread_local=False):
        if entry['thread_local']!=thread_local: return 0
        c = self.c
        all_handles = (self.pointer_is_null(handle) if self.virtual_pointers else
                       c.NOT(c.OR(c.nonzero(handle.object),c.nonzero(handle.offset))))
        same = self.pointer_equal(entry['handle'],handle)
        return c.AND(entry['pending'],c.OR(all_handles,same))

    def finalize_destructors(self, handle, active, depth=1, *, thread_local=False):
        """Pop before calling; nested finalization cannot run an entry twice."""
        c = self.c
        active = self.live(active)
        if handle.poison!=0: self.flag('trap.undefined_behavior',handle.poison,active)
        if active==0 or not self.exit_entries: return
        active = c.AND(active,c.NOT(handle.poison))
        width = self.limits.max_finalizer_steps.bit_length()+1
        steps = c.const(0,width)
        def drain(entries, generation=0):
            nonlocal steps
            # Compile events are already in registration order, including
            # predicated events. Visit each once instead of redispatching every
            # old event at every step of a synthetic runtime selection loop.
            for entry in reversed(entries):
                self.lowered += 1
                if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
                match = self.matching_destructor(entry,handle,thread_local)
                hit = c.AND(self.live(active),match)
                if hit==0: continue
                full = c.NOT(c.lt(steps,c.const(self.limits.max_finalizer_steps,width)))
                if generation>=self.limits.max_finalizer_steps: full = 1
                self.flag('limit.finalizer_steps',full,hit)
                hit = c.AND(hit,c.NOT(full))
                if hit==0: continue
                steps = c.add(steps,self.resize(Value((hit,)),width))
                entry['pending'] = c.AND(entry['pending'],c.NOT(hit))
                previous_count = len(self.exit_entries)
                for target in self.destructor_targets.get(entry['arity'],[]):
                    chosen = c.eq(entry['callback'].object,c.const(self.function_ids[self.symbol_key(target)],32))
                    enabled = self.live(c.AND(hit,chosen))
                    if enabled==0: continue
                    args = [entry['argument']] if entry['arity'] else []
                    self.call_function(target,args,enabled,depth)
                # New registrations take precedence over older pending events.
                # An explicit nested finalize may already have consumed them.
                drain(self.exit_entries[previous_count:],generation+1)
        drain(list(self.exit_entries))
        pending = 0
        for entry in self.exit_entries: pending = c.OR(pending,self.matching_destructor(entry,handle,thread_local))
        self.flag('limit.finalizer_steps',pending,self.live(active))

    def finish_module(self):
        c = self.c
        null = Pointer(c.const(0,32),c.const(0,64))
        if self.thread_destructor_runtime_used:
            self.finalize_destructors(null,self.live(1),thread_local=True)
            self.thread_destructor_closed = True
        self.finalize_destructors(null,self.live(1))
        for item in self.destructors: self.invoke(self.functions[item['function']],[],self.live(1))
        if self.destructors: self.finalize_destructors(null,self.live(1))

    def byte_library(self, function, args, active):
        c = self.c
        name = self.symbol_key(function)
        args = self.size_t_library_arguments(function,args,active)
        if name in ('memcpy','memmove','memset'):
            dest,source,length = args
            if name=='memset': source = Scalar(self.resize(source.value,8),source.poison,origins=source.origins)
            intrinsic = 'llvm.'+name+('.p0.i64' if name=='memset' else '.p0.p0.i64')
            self.memory_intrinsic(intrinsic,[dest,source,length,Scalar(c.const(0,1))],active)
            result = dest
        elif name in ('strcpy','stpcpy','strncpy','stpncpy','strcat','strncat'):
            result = self.copy_string(name,args,active)
        elif name in ('strspn','strcspn','strpbrk'):
            result = self.scan_string_set(name,args,active)
        elif name in ('strstr','memmem'):
            result = self.scan_substring(name,args,active)
        else:
            result = self.scan_bytes(name,args,active)
        if self.pointer_width==32 and BYTE_LIBRARY[name][0]=='i64':
            result = Scalar(self.resize(result.value,32),result.poison,origins=result.origins)
        header = self.function_header(function)
        return self.call_argument(result,header[:callee_span(header)[0]],active)

    def readonly_string_length(self, base, active):
        c = self.c
        # Resolve terminators in immutable candidate buffers before lowering
        # the hash. This keeps dynamic lengths bounded by actual strings.
        candidates = []
        origins = {c.known(origin.object) for origin in base.origins}
        for identity,cells in self.memory.items():
            if origins and None not in origins and identity not in origins: continue
            hit = c.eq(base.object,c.const(identity,32))
            if hit==0: continue
            # Unlike read-only globals, an exception's text can be freed and
            # its logical extent may be smaller than the reserved bytes.
            if identity not in self.readonly or identity in self.exception_message_references: return None
            data = []
            for cell in cells:
                value = c.known(cell.value)
                tag = cell.provenance.valid if not self.virtual_pointers and cell.provenance is not None else 0
                if value is None or cell.poison not in (0,1) or tag not in (0,1): return None
                fault = ('unsupported_poison_bytes' if cell.poison else
                         'pointer_as_integer' if tag else None)
                data.append((value,fault))
            candidates.append((hit,data))
        result = c.const(0,64)
        found = 0
        for hit,data in candidates:
            self.lowered += len(data)
            if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
            end = None
            fault = 'invalid_memory'
            for start in range(len(data)-1,-1,-1):
                value,byte_fault = data[start]
                if byte_fault is not None: end,fault = None,byte_fault
                elif value==0: end,fault = start,None
                selected = c.AND(hit,c.eq(base.offset,c.const(start,64)))
                if selected==0: continue
                found = c.OR(found,selected)
                if fault is not None: self.flag('trap.'+fault,selected,active)
                else: result = c.mux(selected,c.const(end-start,64),result)
        self.flag('trap.invalid_memory',c.OR(base.poison,c.NOT(found)),active)
        return Scalar(result)

    def hash_bytes(self, function, args, active):
        """The size_t64 libstdc++ MurmurHash2 variant."""
        c = self.c
        base,length,seed = [self.call_argument(value,' '.join(x.decode() for x in parameter.attributes),active)
                            for value,parameter in zip(args,function.arguments)]
        capacity = self.byte_search_capacity(base,length.value)
        capacity = min(capacity,sum((bit!=0)<<i for i,bit in enumerate(length.value.bits)))
        self.lowered += capacity
        if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
        nonempty = c.nonzero(length.value)
        valid = c.NOT(c.OR(base.poison,c.NOT(self.valid_span(base,length.value))))
        self.flag('trap.invalid_memory',c.NOT(valid),c.AND(active,nonempty))
        access = c.AND(active,valid)
        byte = self.typed_source('i8')
        multiplier = c.const(0xc6a4a7935bd1e995,64)

        def shift_mix(value):
            return c.bitwise('xor',value,Value(value.bits[47:]+(0,)*47))

        state = c.bitwise('xor',seed.value,c.mul(length.value,multiplier))
        for start in range(0,capacity,8):
            bits = []
            for position in range(start,min(start+8,capacity)):
                present = c.lt(c.const(position,64),length.value)
                read = c.AND(access,present)
                cell = self.memory_access(self.byte_search_pointer(base,position),byte,read)
                self.flag('trap.unsupported_poison_bytes',cell.poison,read)
                bits.extend(c.mux(present,cell.value,c.const(0,8)).bits)
            block = self.resize(Value(tuple(bits)),64)
            if start+8<=capacity:
                full = c.NOT(c.lt(length.value,c.const(start+8,64)))
                if full!=0:
                    # Full words are native size_t loads. The trailing bytes
                    # are accumulated with the first byte least significant.
                    word = block.reverse_bytes() if self.big_endian else block
                    mixed = c.mul(shift_mix(c.mul(word,multiplier)),multiplier)
                    block = c.mux(full,mixed,block)
            updated = c.mul(c.bitwise('xor',state,block),multiplier)
            state = c.mux(c.lt(c.const(start,64),length.value),updated,state)
        result = Scalar(shift_mix(c.mul(shift_mix(state),multiplier)),c.OR(length.poison,seed.poison))
        header = self.function_header(function)
        return self.call_argument(result,header[:callee_span(header)[0]],active)

    def scan_bytes(self, name, args, active):
        c = self.c
        compare = name in ('memcmp','bcmp','strcmp','strncmp')
        string = name in ('strlen','strnlen','strcmp','strncmp','strchr','strchrnul','strrchr')
        search = name in ('memchr','memrchr','strchr','strchrnul','strrchr')
        bounded = name in ('memcmp','bcmp','memchr','memrchr','strnlen','strncmp')
        first_string_match = name in ('strchr','strchrnul')
        reverse = name=='memrchr'
        length = args[-1] if bounded else None
        if bounded: self.flag('trap.undefined_behavior',length.poison,active)
        if active!=0:
            for pointer in args[:2 if compare else 1]: self.materialize_runtime_rtti(pointer)
        if name=='strlen' and self.cxx_hash_used:
            length_result = self.readonly_string_length(args[0],active)
            if length_result is not None: return length_result
        capacity = max((len(cells) for cells in self.memory.values()),default=0)
        count = min(c.known(length.value),capacity) if bounded and c.known(length.value) is not None else capacity
        self.lowered += count
        if self.lowered > self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
        if name in ('memcmp','bcmp'):
            nonempty = c.AND(active,c.nonzero(length.value))
            for pointer in args[:2]:
                self.flag('trap.invalid_memory',c.OR(pointer.poison,c.NOT(self.valid_span(pointer,length.value))),nonempty)
        if search:
            self.flag('trap.undefined_behavior',args[1].poison,
                      c.AND(active,c.nonzero(length.value)) if bounded else active)
        if reverse:
            active = c.AND(active,c.NOT(length.poison))
            active = self.validate_search_span(args[0],length.value,active)
        running = active
        found = 0
        result = self.zero(self.typed_source('ptr' if search else 'i32' if compare else 'i64'))
        byte_type = self.typed_source('i8')
        offsets = range(count-1,-1,-1) if reverse else range(count)
        for i in offsets:
            enabled = c.AND(running,c.lt(c.const(i,64),length.value)) if bounded else running
            pointer = Pointer(args[0].object,c.add(args[0].offset,c.const(i,64)),args[0].poison,args[0].origins)
            a = self.memory_access(pointer,byte_type,enabled)
            # Library byte inspection does not expose opaque pointer bytes.
            # Poison byte values are explicitly outside this library subset.
            self.flag('trap.unsupported_poison_bytes',a.poison,enabled)
            if compare:
                other = Pointer(args[1].object,c.add(args[1].offset,c.const(i,64)),args[1].poison)
                b = self.memory_access(other,byte_type,enabled)
                self.flag('trap.unsupported_poison_bytes',b.poison,enabled)
                different = c.NOT(c.eq(a.value,b.value))
                difference = c.add(self.resize(a.value,32),self.resize(b.value,32),True)
                value = Scalar(c.const(1,32) if name=='bcmp' else difference,
                               origins=self.merge_origins(a.origins,b.origins))
                result = self.mux(c.AND(enabled,different),value,result)
                done = c.OR(different,c.NOT(c.nonzero(a.value))) if string else different
            elif search:
                value = args[1]
                equal = c.eq(a.value,self.resize(value.value,8))
                hit = c.OR(equal,c.NOT(c.nonzero(a.value))) if name=='strchrnul' else equal
                match = c.AND(enabled,hit)
                take = c.AND(match,c.NOT(found)) if first_string_match else match
                result = self.mux(take,pointer,result)
                if first_string_match: found = c.OR(found,match)
                # String searches include the NUL in the search and validate
                # the complete string, even if an earlier character matches.
                done = c.NOT(c.nonzero(a.value)) if string else equal
            else:
                done = c.NOT(c.nonzero(a.value))
                result = self.mux(c.AND(enabled,c.NOT(done)),Scalar(c.const(i+1,64)),result)
            running = c.AND(running,c.NOT(c.AND(enabled,done)))
        # A successful scan may terminate before an enormous bound. Otherwise
        # every byte of a bounded object was considered and no further byte is
        # available; never silently truncate the library operation.
        exhausted = c.lt(c.const(count,64),length.value) if bounded else 1
        self.flag('trap.invalid_memory',c.AND(running,exhausted),active)
        return result

    def validate_search_span(self, pointer, length, active):
        c = self.c
        invalid = c.AND(c.nonzero(length),c.OR(pointer.poison,c.NOT(self.valid_span(pointer,length))))
        self.flag('trap.invalid_memory',invalid,active)
        return c.AND(active,c.NOT(invalid))

    def byte_search_capacity(self, base, length=None):
        c = self.c
        self.materialize_runtime_rtti(base)
        identity = c.known(base.object)
        if identity is None:
            size = max((len(cells) for cells in self.memory.values()),default=0)
        else:
            size = len(self.memory.get(identity,()))
        capacity = max(0,size-(c.known(base.offset) or 0))
        bound = c.known(length) if length is not None else None
        return min(bound,capacity) if bound is not None else capacity

    def byte_search_pointer(self, base, index):
        c = self.c
        return Pointer(base.object,c.add(base.offset,c.const(index,64)),base.poison,base.origins)

    def read_search_byte(self, pointer, enabled, *, cost=1):
        self.lowered += cost
        if self.lowered > self.limits.max_lowered_instructions:
            raise ResourceLimit('max_lowered_instructions exceeded')
        byte = self.memory_access(pointer,self.typed_source('i8'),enabled)
        self.flag('trap.unsupported_poison_bytes',byte.poison,enabled)
        return byte.value

    def read_search_string(self, base, active):
        c = self.c
        # Each entry's guard excludes the terminator and any bytes after it.
        entries = []
        running = active
        for i in range(self.byte_search_capacity(base)):
            if running==0: break
            value = self.read_search_byte(self.byte_search_pointer(base,i),running)
            running = c.AND(running,c.nonzero(value))
            if running!=0: entries.append((running,value))
        self.flag('trap.invalid_memory',running,active)
        return entries

    def scan_string_set(self, name, args, active):
        c = self.c
        source,members = args
        search = name=='strpbrk'
        entries = self.read_search_string(members,active)
        running = active
        result = self.zero(self.typed_source('ptr' if search else 'i64'))
        for i in range(self.byte_search_capacity(source)):
            if running==0: break
            pointer = self.byte_search_pointer(source,i)
            value = self.read_search_byte(pointer,running,cost=1+len(entries))
            matches = 0
            for present,member in entries:
                matches = c.OR(matches,c.AND(present,c.eq(value,member)))
            if search:
                result = self.mux(c.AND(running,matches),pointer,result)
            keep_scanning = matches if name=='strspn' else c.NOT(matches)
            running = c.AND(running,c.AND(c.nonzero(value),keep_scanning))
            if not search:
                result = self.mux(running,Scalar(c.const(i+1,64)),result)
        self.flag('trap.invalid_memory',running,active)
        return result

    def scan_substring(self, name, args, active):
        c = self.c
        bounded = name=='memmem'
        haystack = args[0]
        haystack_length = None
        if bounded:
            _,haystack_count,needle,needle_count = args
            poisoned_length = c.OR(haystack_count.poison,needle_count.poison)
            self.flag('trap.undefined_behavior',poisoned_length,active)
            active = c.AND(active,c.NOT(poisoned_length))
            haystack_length,needle_length = haystack_count.value,needle_count.value
            valid_haystack = self.validate_search_span(haystack,haystack_length,active)
            valid_needle = self.validate_search_span(needle,needle_length,active)
            active = c.AND(valid_haystack,valid_needle)
            nonempty = c.nonzero(needle_length)
            fits = c.NOT(c.lt(haystack_length,needle_length))
            running = c.AND(active,c.AND(nonempty,fits))
            last_start = c.add(haystack_length,needle_length,True)
            members = [(c.lt(c.const(j,64),needle_length),None)
                       for j in range(self.byte_search_capacity(needle,needle_length))]
        else:
            needle = args[1]
            members = self.read_search_string(needle,active)
            nonempty = members[0][0] if members else 0
            running = c.AND(active,nonempty)

        result = self.mux(c.AND(active,c.NOT(nonempty)),haystack,self.zero(self.typed_source('ptr')))
        for i in range(self.byte_search_capacity(haystack,haystack_length)):
            if bounded:
                running = c.AND(running,c.NOT(c.lt(last_start,c.const(i,64))))
            if running==0: break
            start = self.byte_search_pointer(haystack,i)
            if not bounded:
                first = self.read_search_byte(start,running)
                running = c.AND(running,c.nonzero(first))
            match = running
            for j,(present,member) in enumerate(members):
                probe = c.AND(match,present)
                if probe==0: break
                if bounded:
                    member = self.read_search_byte(self.byte_search_pointer(needle,j),probe)
                byte = self.read_search_byte(self.byte_search_pointer(haystack,i+j),probe,cost=2)
                # Bytes beyond the needle do not participate in the candidate.
                different = c.AND(present,c.NOT(c.eq(byte,member)))
                match = c.AND(match,c.NOT(different))
            result = self.mux(match,start,result)
            running = c.AND(running,c.NOT(match))
        if not bounded: self.flag('trap.invalid_memory',running,active)
        return result

    def copy_string(self, name, args, active, *, bound=None):
        """Snapshot a bounded source, then copy, pad or append in glyph memory."""
        c = self.c
        dest,source = args[:2]
        original_dest = dest
        append = name in ('strcat','strncat')
        prefix_size = c.const(0,64)
        if append:
            prefix_size = self.scan_bytes('strlen',[dest],active).value
            dest = Pointer(dest.object,c.add(dest.offset,prefix_size),dest.poison,dest.origins)
        bounded = name in ('strncpy','stpncpy','strncat')
        length = args[2] if bounded else None
        if bounded: self.flag('trap.undefined_behavior',length.poison,active)
        capacity = max((len(cells) for cells in self.memory.values()),default=0)
        count = min(c.known(length.value),capacity) if bounded and c.known(length.value) is not None else capacity
        self.lowered += 2*count
        if self.lowered > self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
        running,read_size,string_size = active,c.const(0,64),c.const(0,64)
        byte_type = self.typed_source('i8')
        copied = []
        for i in range(count):
            enabled = c.AND(running,c.lt(c.const(i,64),length.value)) if bounded else running
            pointer = Pointer(source.object,c.add(source.offset,c.const(i,64)),source.poison)
            value = self.memory_access(pointer,byte_type,enabled)
            self.flag('trap.unsupported_poison_bytes',value.poison,enabled)
            nonzero = c.nonzero(value.value)
            read_size = c.mux(enabled,c.const(i+1,64),read_size)
            string_size = c.mux(c.AND(enabled,nonzero),c.const(i+1,64),string_size)
            copied.append(self.mux(enabled,value,Scalar(c.const(0,8))))
            running = c.AND(running,c.NOT(c.AND(enabled,c.NOT(nonzero))))
        exhausted = c.lt(c.const(count,64),length.value) if bounded else 1
        self.flag('trap.invalid_memory',c.AND(running,exhausted),active)
        write_size = c.add(string_size,c.const(1,64)) if append else length.value if bounded else read_size
        if bound is not None:
            self.flag('trap.undefined_behavior',bound.poison,active)
            needed = c.add(self.resize(prefix_size,65),self.resize(write_size,65))
            overflow = c.lt(self.resize(bound.value,65),needed)
            self.flag('trap.buffer_overflow',overflow,active)
            active = c.AND(active,c.NOT(c.OR(overflow,bound.poison)))
        nonempty = c.AND(active,c.nonzero(write_size))
        self.flag('trap.invalid_memory',c.OR(dest.poison,c.NOT(self.valid_span(dest,write_size))),nonempty)
        # strncpy's padding is part of its write span. Both copy directions,
        # identical pointers and overlap confined to padding are undefined.
        same = c.eq(dest.object,source.object)
        start_d,start_s = self.resize(dest.offset,65),self.resize(source.offset,65)
        overlap = c.AND(c.lt(start_d,c.add(start_s,self.resize(read_size,65))),
                        c.lt(start_s,c.add(start_d,self.resize(write_size,65))))
        self.flag('trap.string_overlap',c.AND(same,overlap),nonempty)
        for i,value in enumerate(copied):
            enabled = c.AND(active,c.lt(c.const(i,64),string_size if append else write_size))
            pointer = Pointer(dest.object,c.add(dest.offset,c.const(i,64)),dest.poison)
            self.memory_access(pointer,byte_type,enabled,value)
        if append:
            terminator = Pointer(dest.object,c.add(dest.offset,string_size),dest.poison)
            self.memory_access(terminator,byte_type,active,Scalar(c.const(0,8)))
        if name in ('stpcpy','stpncpy'):
            return Pointer(dest.object,c.add(dest.offset,string_size),dest.poison,dest.origins)
        return original_dest

    def allocate(self, inst, active=1):
        count = next(inst.operands).get_constant_value()
        return self.allocate_stack_bytes(inst,self.allocation_stride(inst)*count,active)

    def heap_library(self, function, args, active):
        """Bounded, fresh allocation identities independent of stack frames."""
        c = self.c
        self.heap_runtime_used = True
        args = self.size_t_library_arguments(function,args,active)
        self.flag('trap.undefined_behavior',self.any_poison(tuple(args)),active)
        name = self.symbol_key(function)
        null = Pointer(c.const(0,32),c.const(0,64))
        hits = {}
        if name in ('free','realloc'):
            pointer = args[0]
            valid = self.pointer_is_null(pointer)
            for identity in sorted(self.heap_objects):
                if identity in self.cxx_allocations: continue
                hit = c.AND(c.eq(pointer.object,c.const(identity,32)),c.NOT(c.nonzero(pointer.offset)))
                hit = c.AND(hit,self.alive[identity])
                hits[identity] = hit
                valid = c.OR(valid,hit)
            self.flag('trap.invalid_free',c.NOT(valid),active)
            active = c.AND(active,valid)
            if name=='free':
                for identity,hit in hits.items(): self.alive[identity] = c.AND(self.alive[identity],c.NOT(c.AND(active,hit)))
                return ()
        size = args[-1].value
        overflow = 0
        if name=='calloc':
            product = c.mul(self.resize(args[0].value,128),self.resize(size,128))
            overflow = c.nonzero(Value(product.bits[self.pointer_width:]))
            size = self.resize(self.resize(product,self.pointer_width),64)
        allowed = self.heap_allocation_limit
        too_large = c.lt(c.const(allowed,64),size)
        self.flag('limit.heap_alloc_bytes',c.AND(c.NOT(overflow),too_large),active)
        success = c.AND(active,c.AND(c.NOT(overflow),c.AND(c.NOT(too_large),c.nonzero(size))))
        upper = sum((bit!=0)<<i for i,bit in enumerate(size.bits))
        capacity = min(allowed,upper)
        result = null
        if capacity and success!=0:
            result = self.allocate_bytes(capacity,success)
            identity = c.known(result.object)
            self.heap_objects.add(identity)
            self.object_sizes[identity] = size
            # Reallocation always moves in this implementation. Snapshot the
            # old bytes before ending their lifetime, preserving pointer tags.
            if name=='realloc':
                copied = [Scalar(c.const(0,8)) for _ in range(capacity)]
                for old,hit in hits.items():
                    for i,cell in enumerate(self.memory[old][:capacity]):
                        on = c.AND(hit,c.lt(c.const(i,64),self.object_extent(old)))
                        copied[i] = self.mux(on,cell,copied[i])
                        self.lowered += 1
                        if self.lowered>self.limits.max_lowered_instructions:
                            raise ResourceLimit('max_lowered_instructions exceeded')
                self.memory[identity] = copied
            result = self.mux(success,result,null)
        if name=='realloc':
            release = c.AND(active,c.OR(success,c.NOT(c.nonzero(size))))
            for identity,hit in hits.items():
                self.alive[identity] = c.AND(self.alive[identity],c.NOT(c.AND(release,hit)))
        header = self.function_header(function)
        return self.call_argument(result,header[:callee_span(header)[0]],active)

    def cxx_heap(self, function, args, active):
        c = self.c
        self.heap_runtime_used = self.cxx_heap_used = True
        args = [self.call_argument(value,' '.join(a.decode() for a in parameter.attributes),active)
                for value,parameter in zip(args,function.arguments)]
        poison = self.any_poison(tuple(args))
        self.flag('trap.undefined_behavior',poison,active)
        allocate,array,sized,aligned,nothrow = CXX_HEAP[self.symbol_key(function)]
        if nothrow: self.cxx_nothrow_used = True
        alignment = args[-2 if nothrow else -1].value if aligned else None
        if allocate:
            size = args[0].value
            valid_align = 1
            if aligned:
                previous = c.add(alignment,c.const(1,64),True)
                power = c.AND(c.nonzero(alignment),c.NOT(c.nonzero(c.bitwise('and',alignment,previous))))
                excessive = c.lt(c.const(1<<32,64),alignment)
                self.flag('trap.undefined_behavior',c.NOT(power),active)
                if not nothrow: self.flag('limit.heap_alignment',c.AND(power,excessive),active)
                valid_align = c.AND(power,c.NOT(excessive))
            too_large = c.lt(c.const(self.heap_allocation_limit,64),size)
            if not nothrow:
                # Clang passes SIZE_MAX for an overflowing array size. The
                # native allocator also rejects other sizes above PTRDIFF_MAX.
                impossible = size.bits[-1]
                self.flag('limit.heap_alloc_bytes',c.AND(too_large,c.NOT(impossible)),active)
                failed = c.AND(active,c.AND(impossible,c.AND(valid_align,c.NOT(poison))))
                if failed!=0:
                    self.exceptions_used = True
                    self.exception_throw_types.add(self.exception_types[EH_BAD_ALLOC])
                    self.throw_standard_exception(EH_BAD_ALLOC,failed)
            success = c.AND(active,c.AND(valid_align,c.NOT(too_large)))
            result = self.allocate_cxx_storage(size,success,array=array,alignment=alignment)
            header = self.function_header(function)
            return self.call_argument(result,header[:callee_span(header)[0]],self.normal(active))
        return self.cxx_delete(args[0],active,array=array,size=args[1].value if sized else None,alignment=alignment)

    def allocate_cxx_storage(self, size, active, *, array=False, alignment=None):
        c = self.c
        null = self.zero(self.typed_source('ptr'))
        if active==0: return null
        upper = sum((bit!=0)<<i for i,bit in enumerate(size.bits))
        capacity = max(1,min(self.heap_allocation_limit,upper))
        result = self.allocate_bytes(capacity,active)
        identity = c.known(result.object)
        self.heap_objects.add(identity)
        self.object_sizes[identity] = size
        self.cxx_allocations[identity] = array,size,alignment
        return self.mux(active,result,null)

    def gnu_string_create(self, args, active):
        c = self.c
        _,capacity_slot,previous = args
        i64 = self.typed_source('i64')
        requested = self.memory_access(capacity_slot,i64,active,alignment=8)
        poison = c.OR(requested.poison,previous.poison)
        self.flag('trap.undefined_behavior',poison,active)
        active = c.AND(active,c.NOT(poison))
        # The 64-bit char specialization caps size() at PTRDIFF_MAX - 1.
        maximum = c.const((1<<63)-2,64)
        invalid = c.lt(maximum,requested.value)
        failed = c.AND(active,invalid)
        if failed!=0:
            self.throw_fixed_message(EH_LENGTH_ERROR,b'basic_string::_M_create\0',failed)
        active = c.AND(active,c.NOT(invalid))
        capacity = self.gnu_string_growth(requested.value,previous.value,maximum)
        changed = c.NOT(c.eq(capacity,requested.value))
        self.memory_access(capacity_slot,i64,c.AND(active,changed),Scalar(capacity),alignment=8)
        return self.gnu_string_allocate(c.add(capacity,c.const(1,64)),active)

    def gnu_string_growth(self, requested, previous, maximum):
        c = self.c
        doubled = c.add(previous,previous)
        grow = c.AND(c.lt(previous,requested),c.lt(requested,doubled))
        rounded = c.mux(c.lt(maximum,doubled),maximum,doubled)
        return c.mux(grow,rounded,requested)

    def gnu_string_allocate(self, size, active):
        c = self.c
        oversized = c.lt(c.const(self.heap_allocation_limit,64),size)
        self.flag('limit.heap_alloc_bytes',oversized,active)
        self.halted = c.OR(self.halted,c.AND(active,oversized))
        return self.allocate_cxx_storage(size,c.AND(active,c.NOT(oversized)))

    def gnu_string_destroy(self, string, active):
        c = self.c
        data = self.memory_access(string,self.typed_source('ptr'),active,alignment=8)
        self.flag('trap.undefined_behavior',data.poison,active)
        local = self.byte_search_pointer(string,GNU_STRING_LOCAL_BUFFER)
        release = c.AND(active,c.NOT(c.OR(data.poison,self.pointer_equal(data,local))))
        if release!=0:
            i64 = self.typed_source('i64')
            capacity = self.memory_access(local,i64,release,alignment=8)
            self.flag('trap.undefined_behavior',capacity.poison,release)
            size = c.add(capacity.value,c.const(1,64))
            self.cxx_delete(data,c.AND(release,c.NOT(capacity.poison)),size=size)
        return ()

    def gnu_cow_empty_storage(self):
        if self.gnu_cow_empty is None:
            value = self.globals.get(GNU_COW_EMPTY)
            if value is not None and not value.is_declaration:
                self.gnu_cow_empty = self.global_pointer(GNU_COW_EMPTY)
            else:
                self.gnu_cow_empty = self.allocate_bytes(32)
                self.readonly.add(self.c.known(self.gnu_cow_empty.object))
        return self.gnu_cow_empty

    def gnu_cow_allocate(self, requested, previous, active):
        c = self.c
        maximum = c.const(((1<<64)-2-GNU_COW_HEADER)//4,64)
        invalid = c.lt(maximum,requested)
        failed = c.AND(active,invalid)
        if failed!=0:
            self.throw_fixed_message(EH_LENGTH_ERROR,b'basic_string::_S_create\0',failed)
        active = c.AND(active,c.NOT(invalid))
        capacity = self.gnu_string_growth(requested,previous,maximum)
        # The classic COW allocator rounds growing allocations including its
        # representation and malloc headers to a page boundary.
        page = c.const(4096,64)
        adjusted = c.add(capacity,c.const(GNU_COW_HEADER+1+32,64))
        round_page = c.AND(c.lt(page,adjusted),c.lt(previous,capacity))
        tail = self.resize(Value(adjusted.bits[:12]),64)
        rounded = c.add(capacity,c.add(page,tail,True))
        rounded = c.mux(c.lt(maximum,rounded),maximum,rounded)
        capacity = c.mux(round_page,rounded,capacity)
        rep = self.gnu_string_allocate(c.add(capacity,c.const(GNU_COW_HEADER+1,64)),active)
        self.memory_access(self.byte_search_pointer(rep,8),self.typed_source('i64'),self.normal(active),
                           Scalar(capacity),alignment=8)
        return rep

    def gnu_cow_owners(self, data):
        c = self.c
        base = c.AND(c.NOT(data.poison),c.eq(data.offset,c.const(GNU_COW_HEADER,64)))
        if base==0: return 0,0
        empty = c.AND(base,c.eq(data.object,self.gnu_cow_empty.object)) if self.gnu_cow_empty is not None else 0
        allocated = 0
        for identity,(array,_,alignment) in self.cxx_allocations.items():
            if array or alignment is not None: continue
            hit = c.AND(c.eq(data.object,c.const(identity,32)),self.alive[identity])
            allocated = c.OR(allocated,hit)
        allocated = c.AND(base,c.AND(allocated,self.valid_span(data,c.const(1,64))))
        return empty,allocated

    def change_cow_references(self, data, active, *, release=False):
        c = self.c
        empty,allocated = self.gnu_cow_owners(data)
        enabled = c.AND(active,allocated)
        if enabled!=0:
            i32 = self.typed_source('i32')
            slot = self.byte_search_pointer(data,-8)
            old = self.memory_access(slot,i32,enabled,alignment=4)
            delta = c.const(-1 if release else 1,32)
            self.memory_access(slot,i32,enabled,Scalar(c.add(old.value,delta),old.poison),alignment=4)
            if release:
                last = c.OR(old.value.bits[-1],c.NOT(c.nonzero(old.value)))
                self.cxx_delete(self.byte_search_pointer(data,-GNU_COW_HEADER),c.AND(enabled,last))
        return c.OR(empty,allocated)

    def gnu_cow_string_call(self, name, args, active):
        c = self.c
        ptr = self.typed_source('ptr')
        if name=='_ZNSs4_Rep9_S_createEmmRKSaIcE':
            return self.gnu_cow_allocate(args[0].value,args[1].value,active)
        if name=='_ZNSs4_Rep10_M_destroyERKSaIcE':
            return self.cxx_delete(args[0],active)
        string = args[0]
        data = self.memory_access(string,ptr,active,alignment=8)
        if name in GNU_COW_DESTRUCTORS:
            valid = self.change_cow_references(data,active,release=True)
            self.flag('trap.undefined_behavior',c.NOT(valid),active)
            return ()
        empty,allocated = self.gnu_cow_owners(data)
        self.flag('trap.undefined_behavior',c.NOT(c.OR(empty,allocated)),active)
        active = c.AND(active,allocated)
        i32,i64 = self.typed_source('i32'),self.typed_source('i64')
        refs = self.memory_access(self.byte_search_pointer(data,-8),i32,active,alignment=4)
        clone = c.AND(active,c.AND(c.NOT(refs.value.bits[-1]),c.nonzero(refs.value)))
        if clone!=0:
            rep = self.byte_search_pointer(data,-GNU_COW_HEADER)
            length = self.memory_access(rep,i64,clone,alignment=8)
            previous = self.memory_access(self.byte_search_pointer(rep,8),i64,clone,alignment=8)
            new_rep = self.gnu_cow_allocate(length.value,previous.value,clone)
            new_data = self.byte_search_pointer(new_rep,GNU_COW_HEADER)
            copied = self.normal(clone)
            size = Scalar(c.add(length.value,c.const(1,64)),length.poison)
            self.memory_intrinsic('llvm.memcpy.p0.p0.i64',[new_data,data,size,Scalar(c.const(0,1))],copied)
            self.memory_access(new_rep,i64,copied,length,alignment=8)
            self.change_cow_references(data,copied,release=True)
            self.memory_access(string,ptr,copied,new_data,alignment=8)
            data = self.mux(clone,new_data,data)
        self.memory_access(self.byte_search_pointer(data,-8),i32,self.normal(active),Scalar(c.const(-1,32)),alignment=4)
        return ()

    def cxx_delete(self, pointer, active, *, array=False, size=None, alignment=None):
        c = self.c
        valid = self.pointer_is_null(pointer)
        hits = []
        for identity,(old_array,old_size,old_alignment) in sorted(self.cxx_allocations.items()):
            if array!=old_array or (alignment is None)!=(old_alignment is None): continue
            hit = c.AND(c.eq(pointer.object,c.const(identity,32)),c.NOT(c.nonzero(pointer.offset)))
            hit = c.AND(hit,self.alive[identity])
            if size is not None: hit = c.AND(hit,c.eq(size,old_size))
            if alignment is not None: hit = c.AND(hit,c.eq(alignment,old_alignment))
            valid = c.OR(valid,hit)
            hits.append((identity,hit))
        self.flag('trap.invalid_delete',c.NOT(valid),active)
        for identity,hit in hits:
            self.alive[identity] = c.AND(self.alive[identity],c.NOT(c.AND(active,hit)))
        return ()

    def cxx_placement(self, function, args, active):
        self.cxx_placement_used = True
        args = [self.call_argument(value,' '.join(a.decode() for a in parameter.attributes),active)
                for value,parameter in zip(args,function.arguments)]
        self.flag('trap.undefined_behavior',self.any_poison(tuple(args)),active)
        if LIBRARY_SIGNATURES[self.symbol_key(function)][0]=='void': return ()
        header = self.function_header(function)
        return self.call_argument(args[1],header[:callee_span(header)[0]],active)

    def exception_hits(self, pointer, *, flights=False):
        c = self.c
        base = c.AND(c.NOT(pointer.poison),c.eq(pointer.offset,c.const(EH_UNWIND_HEADER_BYTES,64)))
        records = self.exception_flights if flights else self.exception_objects
        for identity,record in tuple(records.items()):
            hit = c.AND(base,c.eq(pointer.object,c.const(identity,32)))
            hit = c.AND(hit,record.live if flights else self.alive[identity])
            if hit!=0: yield identity,hit

    def raise_exception(self, pointer, active, *, resumed=False):
        if not resumed: self.prepare_exception_catch(pointer,active)
        self.thrown_exception = self.mux(active,pointer,self.thrown_exception)
        self.unwinding = self.c.OR(self.unwinding,active)

    def exception_payload(self, handle):
        c = self.c
        return Pointer(handle.object,c.add(handle.offset,c.const(EH_UNWIND_HEADER_BYTES,64)),
                       handle.poison,handle.origins)

    def exception_handle(self, pointer):
        return Pointer(pointer.object,self.c.add(pointer.offset,self.c.const(-EH_UNWIND_HEADER_BYTES,64)),
                       pointer.poison,pointer.origins)

    def exception_matches(self, thrown_type, clause):
        if clause==EH_CATCH_ALL: return 1
        c = self.c
        if clause<0:
            return c.NOT(self.exception_filter_allows(thrown_type,self.exception_filters[clause]))
        matches = 0
        for typ in sorted(self.exception_throw_types):
            if self.exception_conversion(typ,clause) is not None:
                matches = c.OR(matches,c.eq(thrown_type,c.const(typ,32)))
        return matches

    def exception_filter_allows(self, thrown_type, allowed_types):
        allowed = 0
        for typ in allowed_types:
            allowed = self.c.OR(allowed,self.exception_matches(thrown_type,typ))
        return allowed

    def exception_selector(self, thrown_type, clauses):
        c = self.c
        selector = c.const(0,32)
        for clause in reversed(clauses):
            matches = self.exception_matches(thrown_type,clause)
            selector = c.mux(matches,c.const(clause,32),selector)
        return selector

    def exception_adjustment(self, pointer, path, active):
        c = self.c
        offset,poison = pointer.offset,pointer.poison
        for base in path:
            if base.virtual:
                subobject = Pointer(pointer.object,offset,poison)
                vtable = self.memory_access(subobject,self.typed_source('ptr'),active,alignment=8)
                slot = Pointer(vtable.object,c.add(vtable.offset,c.const(base.offset,64)),vtable.poison)
                slot_type = self.typed_source('i32' if base.relative else 'i64')
                delta = self.memory_access(slot,slot_type,active,alignment=self.store_size(slot_type))
                offset = c.add(offset,self.resize(delta.value,64,signed=True))
                poison = c.OR(poison,delta.poison)
            else:
                offset = c.add(offset,c.const(base.offset,64))
        return Pointer(pointer.object,offset,poison,pointer.origins)

    def matching_class_rtti(self, pointer):
        c = self.c
        valid = c.NOT(c.OR(pointer.poison,c.nonzero(pointer.offset)))
        matches = {}
        for typ,candidate in self.dynamic_cast_rtti.items():
            hit = c.AND(valid,c.eq(pointer.object,candidate.object))
            if hit!=0: matches[typ] = hit
        self.lowered += len(self.dynamic_cast_rtti)
        if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
        return matches

    def dynamic_cast_header(self, vtable, active, relative, *, readonly=False):
        c = self.c
        typ = self.typed_source('ptr')
        size = 4 if relative else 8
        offset_slot = self.byte_offset(vtable,Scalar(c.const(-2*size,64)))
        rtti_slot = self.byte_offset(vtable,Scalar(c.const(-size,64)))
        if relative:
            offset = self.memory_access(offset_slot,self.typed_source('i32'),active,alignment=4)
            proxy = self.load_relative_pointer(vtable,rtti_slot,active)
            if readonly:
                identity = c.known(proxy.object)
                if identity is None or (identity in self.memory and identity not in self.readonly): return None
            rtti = self.memory_access(proxy,typ,active,alignment=8)
        else:
            offset_pointer = self.memory_access(offset_slot,typ,active,alignment=8)
            bits = self.pointer_address(offset_pointer) if self.virtual_pointers else offset_pointer.offset
            offset = Scalar(bits,offset_pointer.poison)
            rtti = self.memory_access(rtti_slot,typ,active,alignment=8)
        return offset,rtti

    def readonly_cast_headers(self, identity, relative):
        key = identity,relative
        if key not in self.dynamic_cast_headers:
            c = self.c
            size = 4 if relative else 8
            classes = {c.known(pointer.object):typ for typ,pointer in self.dynamic_cast_rtti.items()}
            headers = []
            addresses = range(2*size,len(self.memory[identity])+1,size)
            self.lowered += len(addresses)
            if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
            for address in addresses:
                vtable = Pointer(c.const(identity,32),c.const(address,64))
                header = self.dynamic_cast_header(vtable,0,relative,readonly=True)
                if header is None:
                    self.dynamic_cast_headers[key] = None
                    return None
                offset,rtti = header
                if offset.poison==0 and rtti.poison==0 and c.known(rtti.offset)==0:
                    typ = classes.get(c.known(rtti.object))
                    if typ is not None: headers.append((address,typ,offset))
            self.dynamic_cast_headers[key] = headers
        return self.dynamic_cast_headers[key]

    def dynamic_cast_roots(self, source, vtable, active, relative):
        c = self.c
        identity = c.known(vtable.object)
        if identity is not None:
            candidates = {identity}
        else:
            # A pointer reconstructed from memory can only select an
            # originating object or null in the virtual address model.
            candidates = {c.known(origin.object) for origin in vtable.origins}
        candidates.discard(0)
        cases = []
        if candidates and candidates<=self.readonly and candidates.isdisjoint(self.exception_message_references):
            for identity in sorted(candidates):
                headers = self.readonly_cast_headers(identity,relative)
                if headers is None: break
                for address,typ,offset in headers:
                    hit = c.AND(c.eq(vtable.object,c.const(identity,32)),c.eq(vtable.offset,c.const(address,64)))
                    hit = c.AND(active,c.AND(hit,c.NOT(vtable.poison)))
                    if hit!=0: cases.append((typ,hit,self.byte_offset(source,offset)))
            else:
                self.flag('trap.undefined_behavior',c.NOT(c.nonzero(Value(tuple(hit for _,hit,_ in cases)))),active)
                return cases
        offset,rtti = self.dynamic_cast_header(vtable,active,relative)
        root = self.byte_offset(source,offset)
        dynamic_types = self.matching_class_rtti(rtti)
        self.flag('trap.undefined_behavior',c.NOT(c.nonzero(Value(tuple(dynamic_types.values())))),active)
        return [(typ,c.AND(active,hit),root) for typ,hit in dynamic_types.items()]

    def rtti_source_matches(self, root, source, paths, active):
        c = self.c
        self.lowered += len(paths)
        if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
        found,public = 0,0
        for path,accessible in paths:
            candidate = self.exception_adjustment(root,path,active)
            valid = c.NOT(c.OR(source.poison,candidate.poison))
            match = c.AND(valid,self.pointer_equal(source,candidate))
            found = c.OR(found,match)
            if accessible: public = c.OR(public,match)
        return found,public

    def cast_subobjects(self, root, source, dynamic_type, source_type, target_type, active):
        c = self.c
        null = self.zero(self.typed_source('ptr'))
        layout = self.rtti_subobjects(dynamic_type)
        targets = layout.get(target_type,{})
        if not targets: return null
        self.lowered += len(targets)
        if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
        source_paths = self.rtti_subobjects(target_type).get(source_type,{}).values()
        seen,ambiguous,public = 0,0,0
        downcast = null
        for path,accessible in targets.values():
            destination = self.exception_adjustment(root,path,active)
            match,public_match = self.rtti_source_matches(destination,source,source_paths,active)
            ambiguous = c.OR(ambiguous,c.AND(seen,match))
            seen,public = c.OR(seen,match),c.OR(public,public_match)
            downcast = self.mux(public_match,destination,downcast)
        # Subobjects on private paths still contribute to ambiguity.
        downcast_ok = c.AND(public,c.NOT(ambiguous))
        crosscast = null
        if len(targets)==1 and accessible:
            cross_active = c.AND(active,c.NOT(downcast_ok))
            if cross_active!=0:
                _,source_public = self.rtti_source_matches(root,source,layout.get(source_type,{}).values(),cross_active)
                crosscast = self.mux(source_public,destination,null)
        return self.mux(downcast_ok,downcast,crosscast)

    def cxx_dynamic_cast(self, function, args, active):
        c = self.c
        source,source_rtti,target_rtti,_ = [
            self.call_argument(value,' '.join(x.decode() for x in parameter.attributes),active)
            for value,parameter in zip(args,function.arguments)]
        typ = self.typed_source('ptr')
        result = self.zero(typ)
        self.flag('trap.undefined_behavior',source.poison,active)
        active = c.AND(active,c.NOT(c.OR(source.poison,self.pointer_is_null(source))))
        if active==0: return result
        sources = self.matching_class_rtti(source_rtti)
        targets = self.matching_class_rtti(target_rtti)
        valid = c.AND(c.nonzero(Value(tuple(sources.values()))),c.nonzero(Value(tuple(targets.values()))))
        self.flag('trap.undefined_behavior',c.NOT(valid),active)
        active = c.AND(active,valid)
        if active==0: return result
        vtable = self.memory_access(source,typ,active,alignment=8)
        for relative in (False,True):
            static_types = {typ:hit for typ,hit in sources.items() if self.class_rtti_layouts[typ]==relative}
            enabled = c.AND(active,c.nonzero(Value(tuple(static_types.values()))))
            if enabled==0: continue
            for dynamic,dynamic_hit,root in self.dynamic_cast_roots(source,vtable,enabled,relative):
                for static,static_hit in static_types.items():
                    for target,target_hit in targets.items():
                        hit = c.AND(dynamic_hit,c.AND(static_hit,target_hit))
                        if hit==0: continue
                        self.lowered += 1
                        if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
                        cast = self.cast_subobjects(root,source,dynamic,static,target,hit)
                        result = self.mux(hit,cast,result)
        return result

    def exception_catch_pointer(self, root, thrown, caught, path, active):
        c = self.c
        source = self.exception_pointer_types.get(thrown)
        if source is not None:
            # Catching a member pointer returns the address of its stored
            # representation, including when the handler binds a reference.
            if source.context is not None: return root
            value = self.memory_access(root,self.typed_source('ptr'),active,alignment=8)
            if not path: return value
            adjustable = c.NOT(c.OR(value.poison,self.pointer_is_null(value)))
            adjust = c.AND(active,adjustable)
            if adjust==0: return value
            base = self.exception_adjustment(value,path,adjust)
            return self.mux(adjustable,base,value)
        target = self.exception_pointer_types.get(caught)
        if target is not None:  # A nullptr_t exception.
            if target.context is None: return self.zero(self.typed_source('ptr'))
            function = target.pointee in self.exception_function_types
            if function not in self.exception_null_members:
                # The native runtimes return a pointer to static null-member
                # storage. Data offsets use -1; function pointers use zero.
                null = self.allocate_bytes(16 if function else 8)
                identity = c.known(null.object)
                if not function: self.memory[identity] = [Scalar(c.const(255,8))]*8
                self.readonly.add(identity)
                self.exception_null_members[function] = null
            return self.exception_null_members[function]
        return self.exception_adjustment(root,path,active) if path else root

    def prepare_exception_catch(self, pointer, active):
        # The personality's search phase captures the adjusted pointer before
        # unwind cleanups can change the pointed-to object's vtable or lifetime.
        c = self.c
        matched = 0
        for identity,hit in self.exception_hits(pointer,flights=True):
            thrown_here = c.AND(active,hit)
            if thrown_here==0: continue
            record = self.exception_flights[identity]
            root = record.primary
            adjusted,remaining = root,thrown_here
            for enabled,pad in reversed(self.exception_continuations):
                clauses = self.landing_pads[pad][1]
                in_frame = c.AND(remaining,enabled)
                if not clauses or in_frame==0: continue
                selector = self.exception_selector(record.type_id,clauses)
                for clause in dict.fromkeys(clauses):
                    if clause<0 or clause==EH_CATCH_ALL: continue
                    selected = c.AND(in_frame,c.eq(selector,c.const(clause,32)))
                    if selected==0: continue
                    for typ in sorted(self.exception_throw_types):
                        path = self.exception_conversion(typ,clause)
                        if path is None: continue
                        typed = c.AND(selected,c.eq(record.type_id,c.const(typ,32)))
                        if typed==0: continue
                        payload = self.exception_catch_pointer(root,typ,clause,path,typed)
                        adjusted = self.mux(typed,payload,adjusted)
                remaining = c.AND(remaining,c.NOT(c.AND(enabled,c.nonzero(selector))))
                if remaining==0: break
            record.catch_pointer = self.mux(thrown_here,adjusted,record.catch_pointer)
            matched = c.OR(matched,c.AND(thrown_here,c.NOT(remaining)))
        return matched

    def route_exception(self, pad, active):
        c = self.c
        cleanup,clauses = self.landing_pads[pad]
        pointer = self.thrown_exception
        type_id = c.const(0,32)
        flights = tuple(self.exception_hits(pointer,flights=True))
        for identity,hit in flights:
            type_id = c.mux(hit,self.exception_flights[identity].type_id,type_id)
        selector = self.exception_selector(type_id,clauses)
        handled = c.nonzero(selector)
        if cleanup:
            # Itanium unwinds through cleanups after finding a handler.
            for enabled,outer in self.exception_continuations[:-1]:
                for clause in self.landing_pads[outer][1]:
                    matches = self.exception_matches(type_id,clause)
                    handled = c.OR(handled,c.AND(enabled,matches))
        routed = c.AND(active,self.unwinding)
        routed = c.AND(routed,handled)
        self.unwinding = c.AND(self.unwinding,c.NOT(routed))
        if self.exception_filters:
            for identity,hit in flights:
                record = self.exception_flights[identity]
                record.selector = c.mux(c.AND(routed,hit),selector,record.selector or c.const(0,32))
        return routed,(self.exception_handle(pointer),Scalar(selector))

    def current_exception_handler(self, active, *, pop=False, required=True):
        c = self.c
        remaining = active
        pointer = self.zero(self.typed_source('ptr'),int(required))
        # Each compiled push is conditional. Select the newest live entry
        # independently for each execution and pop only those paths.
        for index in reversed(range(len(self.exception_handlers))):
            enabled,object_pointer = self.exception_handlers[index]
            hit = c.AND(enabled,remaining)
            if hit==0: continue
            pointer = self.mux(hit,object_pointer,pointer)
            remaining = c.AND(remaining,c.NOT(hit))
            if pop: self.exception_handlers[index] = (c.AND(enabled,c.NOT(hit)),object_pointer)
            if remaining==0: break
        if required and remaining!=0:
            self.flag('trap.undefined_behavior' if pop else 'trap.uncaught_exception',remaining)
            if not pop: self.halted = c.OR(self.halted,remaining)
        return pointer,c.AND(active,c.NOT(remaining))

    @staticmethod
    def unexpected_signature(signature):
        return str(signature[0])=='void' and signature[1:]==((),'ccc',False,())

    def valid_exception_callback(self, pointer, targets, *, include_default=False):
        c = self.c
        valid = self.pointer_is_null(pointer)
        start = c.NOT(c.nonzero(pointer.offset))
        if include_default:
            valid = c.OR(valid,c.AND(start,c.eq(pointer.object,self.default_unexpected.object)))
        for name in sorted(targets):
            same = c.eq(pointer.object,c.const(self.function_ids[name],32))
            valid = c.OR(valid,c.AND(start,same))
        return c.AND(valid,c.NOT(pointer.poison))

    def terminate_exception(self, active):
        self.flag('trap.uncaught_exception',active)
        self.halted = self.c.OR(self.halted,active)
        return ()

    def invoke_unexpected_handler(self, handler, active, depth):
        c = self.c
        base = c.AND(c.NOT(handler.poison),c.NOT(c.nonzero(handler.offset)))
        for name in self.unexpected_targets:
            hit = c.AND(base,c.eq(handler.object,c.const(self.function_ids[name],32)))
            enabled = c.AND(active,hit)
            if enabled!=0: self.invoke(self.functions[name],[],self.live(enabled),depth+1)
        self.terminate_exception(self.normal(active))

    def exception_message(self, name):
        if name not in self.standard_exception_messages:
            text = EH_WHAT_MESSAGES[name]
            if name==EH_BAD_ARRAY_LENGTH and self.apple_exception_rtti:
                text = b'bad_array_new_length\0'
            message = self.allocate_bytes(len(text))
            self.standard_exception_messages[name] = message
            identity = self.c.known(message.object)
            self.memory[identity] = [Scalar(self.c.const(byte,8)) for byte in text]
            self.readonly.add(identity)
        return self.standard_exception_messages[name]

    def standard_exception_method_result(self, action):
        returns_this = self.va_list_abi=='darwin_arm64' and action not in ('what','delete')
        return 'ptr' if action in ('what','copy_assign','move_assign') or returns_this else 'void'

    def exception_empty_message(self):
        if self.empty_exception_message is None:
            if self.gnu_cow_used:
                self.empty_exception_message = self.byte_search_pointer(self.gnu_cow_empty_storage(),GNU_COW_HEADER)
            else:
                self.empty_exception_message = self.allocate_bytes(1)
                self.readonly.add(self.c.known(self.empty_exception_message.object))
        return self.empty_exception_message

    def snapshot_exception_message(self, source, active):
        c = self.c
        null = self.zero(self.typed_source('ptr'))
        if active==0: return null,0
        self.heap_runtime_used = True
        limit = self.heap_allocation_limit
        capacity = min(self.byte_search_capacity(source),limit)
        bytes_ = []
        running,length = active,c.const(0,64)
        for index in range(capacity):
            if running==0: break
            value = self.read_search_byte(self.byte_search_pointer(source,index),running)
            bytes_.append(Scalar(c.mux(running,value,c.const(0,8))))
            length = c.mux(running,c.const(index+1,64),length)
            running = c.AND(running,c.nonzero(value))
        if running!=0:
            more = self.valid_span(self.byte_search_pointer(source,capacity),c.const(1,64)) if capacity==limit else 0
            more = c.AND(more,c.NOT(source.poison))
            self.flag('limit.heap_alloc_bytes',more,running)
            self.flag('trap.invalid_memory',c.NOT(more),running)
        valid = c.AND(c.NOT(running),c.AND(self.valid_span(source,length),c.NOT(source.poison)))
        self.flag('trap.invalid_memory',c.NOT(valid),c.AND(active,c.NOT(running)))
        self.halted = c.OR(self.halted,c.AND(active,c.NOT(valid)))
        active = c.AND(active,valid)
        return self.store_exception_message(bytes_,length,active),active

    def store_exception_message(self, bytes_, length, active):
        c = self.c
        null = self.zero(self.typed_source('ptr'))
        if active==0: return null
        empty = c.eq(length,c.const(1,64)) if not self.apple_exception_rtti else 0
        stored = c.AND(active,c.NOT(empty))
        message = null
        if stored!=0:
            message = self.allocate_bytes(len(bytes_),stored)
            identity = c.known(message.object)
            self.memory[identity] = bytes_
            self.object_sizes[identity] = length
            self.readonly.add(identity)
            width = self.exception_reference_width
            self.exception_message_references[identity] = c.mux(stored,c.const(1,width),c.const(0,width))
        if empty!=0: message = self.mux(empty,self.exception_empty_message(),message)
        return message

    def snapshot_counted_message(self, source, length, active):
        c = self.c
        self.heap_runtime_used = True
        limit = self.heap_allocation_limit-1
        too_large = 1 if limit<0 else c.lt(c.const(limit,64),length.value)
        self.flag('trap.undefined_behavior',length.poison,active)
        self.flag('limit.heap_alloc_bytes',c.AND(too_large,c.NOT(length.poison)),active)
        readable = c.AND(active,c.NOT(c.OR(length.poison,too_large)))
        valid = c.AND(c.NOT(source.poison),self.valid_span(source,length.value))
        self.flag('trap.invalid_memory',c.NOT(valid),readable)
        success = c.AND(readable,valid)
        self.halted = c.OR(self.halted,c.AND(active,c.NOT(success)))
        if success==0: return self.zero(self.typed_source('ptr')),0
        upper = sum((bit!=0)<<i for i,bit in enumerate(length.value.bits))
        capacity = min(limit,upper,self.byte_search_capacity(source))
        bytes_ = []
        for index in range(capacity):
            present = c.AND(success,c.lt(c.const(index,64),length.value))
            value = self.read_search_byte(self.byte_search_pointer(source,index),present)
            bytes_.append(Scalar(c.mux(present,value,c.const(0,8))))
        bytes_.append(Scalar(c.const(0,8)))
        size = c.add(length.value,c.const(1,64))
        return self.store_exception_message(bytes_,size,success),success

    def snapshot_string_message(self, string, layout, active):
        c = self.c
        ptr,i64 = self.typed_source('ptr'),self.typed_source('i64')
        if layout in ('gnu_string','gnu_cow'):
            data = self.memory_access(string,ptr,active,alignment=8)
            length_slot = (self.byte_search_pointer(string,8) if layout=='gnu_string' else
                           self.byte_search_pointer(data,-GNU_COW_HEADER))
            length = self.memory_access(length_slot,i64,active,alignment=8)
            if layout=='gnu_cow':
                empty,allocated = self.gnu_cow_owners(data)
                refs = self.memory_access(self.byte_search_pointer(data,-8),self.typed_source('i32'),
                                          c.AND(active,allocated),alignment=4)
                share = c.OR(empty,c.AND(allocated,c.NOT(refs.value.bits[-1])))
                retained = c.AND(active,share)
                self.change_cow_references(data,retained)
                message,copied = self.snapshot_counted_message(data,length,c.AND(active,c.NOT(share)))
                return self.mux(share,data,message),c.OR(retained,copied)
            return self.snapshot_counted_message(data,length,active)
        # libc++'s exception constructors initialize their message from c_str().
        # In the alternate layout the short buffer begins at byte zero and
        # the long tag is in the highest bit of the last byte.
        alternate = layout=='libcpp_alternate' or self.va_list_abi=='darwin_arm64'
        tag_slot = self.byte_search_pointer(string,23 if alternate else 0)
        tag = self.memory_access(tag_slot,self.typed_source('i8'),active)
        is_long = tag.value.bits[7 if alternate else 0]
        long_slot = self.byte_search_pointer(string,0 if alternate else 16)
        long_data = self.memory_access(long_slot,ptr,c.AND(active,is_long),alignment=8)
        short_data = self.byte_search_pointer(string,0 if alternate else 1)
        data = self.add_poison(self.mux(is_long,long_data,short_data),tag.poison)
        return self.snapshot_exception_message(data,active)

    def change_exception_message_references(self, message, active, *, release=False):
        if active==0: return
        c = self.c
        base = c.AND(c.NOT(message.poison),c.NOT(c.nonzero(message.offset)))
        valid = 0
        if self.empty_exception_message is not None:
            valid = c.AND(c.NOT(message.poison),self.pointer_equal(message,self.empty_exception_message))
        if self.gnu_cow_used:
            valid = c.OR(valid,self.change_cow_references(message,active,release=release))
        for identity,old in self.exception_message_references.items():
            hit = c.AND(base,c.eq(message.object,c.const(identity,32)))
            hit = c.AND(hit,self.alive[identity])
            valid = c.OR(valid,hit)
            enabled = c.AND(active,hit)
            if enabled==0: continue
            count = c.add(old,c.const(-1 if release else 1,old.width))
            self.exception_message_references[identity] = c.mux(enabled,count,old)
            if release:
                last = c.AND(enabled,c.NOT(c.nonzero(count)))
                self.alive[identity] = c.AND(self.alive[identity],c.NOT(last))
        self.flag('trap.undefined_behavior',c.NOT(valid),active)

    def exception_message_slot(self, pointer):
        return self.byte_search_pointer(pointer,8)

    def standard_exception_method(self, method, args, active):
        name,action,_ = EH_STANDARD_METHODS[method]
        returns_pointer = self.standard_exception_method_result(action)=='ptr'
        storage = self.typed_source('ptr')
        if active==0: return self.zero(storage) if returns_pointer else ()
        pointer = args[0]
        has_message = name in EH_MESSAGE_CLASSES
        size = 16 if has_message else 8
        if action=='what':
            if has_message: return self.memory_access(self.exception_message_slot(pointer),storage,active,alignment=8)
            return self.exception_message(name)
        c = self.c
        valid = c.AND(self.valid_span(pointer,c.const(size,64)),c.NOT(pointer.poison))
        self.flag('trap.undefined_behavior',c.NOT(valid),active)
        active = c.AND(active,valid)
        if active==0: return self.zero(storage) if returns_pointer else ()
        if has_message:
            slot = self.exception_message_slot(pointer)
            if action in EH_STRING_SOURCES.values() or action=='message':
                if action=='message':
                    message,active = self.snapshot_exception_message(args[1],active)
                else:
                    message,active = self.snapshot_string_message(args[1],action,active)
                self.memory_access(slot,storage,active,message,alignment=8)
            elif action in ('copy_construct','move_construct','copy_assign','move_assign'):
                source = self.exception_message_slot(args[1])
                message = self.memory_access(source,storage,active,alignment=8)
                if action in ('copy_construct','copy_assign'):
                    self.change_exception_message_references(message,active)
                if action in ('copy_assign','move_assign'):
                    previous = self.memory_access(slot,storage,active,alignment=8)
                    if action=='copy_assign':
                        self.change_exception_message_references(previous,active,release=True)
                    else:
                        self.memory_access(source,storage,active,previous,alignment=8)
                elif action=='move_construct':
                    self.memory_access(source,storage,active,self.exception_empty_message(),alignment=8)
                self.memory_access(slot,storage,active,message,alignment=8)
            else:
                message = self.memory_access(slot,storage,active,alignment=8)
                self.change_exception_message_references(message,active,release=True)
        if action in ('construct','message','copy_construct','move_construct',*EH_STRING_SOURCES.values()) and active!=0:
            table = self.standard_exception_address_point(name)
            self.memory_access(pointer,storage,active,table,alignment=8)
        elif action=='destroy' and not self.apple_exception_rtti and name!=EH_STD_EXCEPTION:
            # The GNU destructors install their class's vptr before calling
            # the base destructor. std::exception's destructor is empty.
            final_class = EH_BAD_ALLOC if name==EH_BAD_ARRAY_LENGTH else EH_MESSAGE_CLASSES.get(name,name)
            if final_class==EH_STD_EXCEPTION: final_class = name
            table = self.standard_exception_address_point(final_class)
            self.memory_access(pointer,storage,active,table,alignment=8)
        if action=='delete':
            self.heap_runtime_used = self.cxx_heap_used = True
            return self.cxx_delete(pointer,active,size=None if self.apple_exception_rtti else c.const(size,64))
        return pointer if returns_pointer else ()

    def standard_exception_slot(self, method, fallback_id):
        function = self.functions.get(method)
        if function is not None and function.is_declaration:
            self.check_library_signature(function)
            identity = self.function_ids[method]
        else:
            identity = fallback_id
        self.standard_exception_virtual_targets[identity] = method
        return Pointer(self.c.const(identity,32),self.c.const(0,64))

    def standard_exception_address_point(self, name):
        if name not in self.standard_exception_vtables:
            c = self.c
            storage = self.typed_source('ptr')
            rtti = self.runtime_rtti_pointer(name)
            what_id = EH_WHAT_TARGETS[name]
            suffix = name[4:]
            what_type = EH_MESSAGE_CLASSES.get(name,name)
            if what_type==EH_STD_EXCEPTION: what_type = name
            slots = (
                rtti,
                self.standard_exception_slot(f'_ZN{suffix}D1Ev',what_id+0x10),
                self.standard_exception_slot(f'_ZN{suffix}D0Ev',what_id+0x20),
                self.standard_exception_slot(f'_ZNK{what_type[4:]}4whatEv',EH_WHAT_TARGETS[what_type]),
            )
            slot_size = 4 if self.relative_runtime_vtables else 8
            table = self.allocate_bytes(5*slot_size)
            # Offset-to-top is zero. RTTI is followed by D1, D0 and what().
            address_point = Pointer(table.object,c.const(2*slot_size,64))
            if self.relative_runtime_vtables:
                if not self.relative_addresses:
                    raise LLVMError("relative runtime vtables require pointer_model='virtual'")
                proxy = self.allocate_bytes(8)
                self.memory_access(proxy,storage,1,rtti,alignment=8)
                self.readonly.add(c.known(proxy.object))
                storage = self.typed_source('i32')
                def relocate(target):
                    delta = c.add(self.pointer_address(target),self.pointer_address(address_point),True)
                    return Scalar(self.resize(delta,32),origins=self.pointer_origins(target))
                slots = tuple(relocate(target) for target in (proxy,*slots[1:]))
            for index,slot in enumerate(slots,1):
                self.memory_access(Pointer(table.object,c.const(index*slot_size,64)),storage,1,slot,alignment=slot_size)
            self.readonly.add(c.known(table.object))
            self.standard_exception_vtables[name] = address_point
        return self.standard_exception_vtables[name]

    def make_standard_exception(self, name, active):
        storage = self.typed_source('ptr')
        payload = self.allocate_exception_record(self.c.const(8,64),8,active)
        active = self.live(active)
        if active!=0:
            vtable = self.standard_exception_address_point(name)
            self.memory_access(payload,storage,active,vtable,alignment=8)
        valid = self.initialize_exception(payload,self.zero(storage),self.zero(storage),active,
                                          self.exception_types[name],throwing=True)
        return payload,valid

    def throw_standard_exception(self, name, active):
        if active==0: return
        if self.exception_continuations:
            payload,valid = self.make_standard_exception(name,active)
            self.raise_exception(payload,valid)
        else:
            # A caller can diagnose nounwind, but has no handler that can
            # observe the payload. Avoid reserving exception-object storage.
            self.unwinding = self.c.OR(self.unwinding,active)

    def throw_message_exception(self, name, source, active):
        message,active = self.snapshot_exception_message(source,active)
        self.raise_message_exception(name,message,active)

    def throw_fixed_message(self, name, text, active):
        bytes_ = [Scalar(self.c.const(value,8)) for value in text]
        message = self.store_exception_message(bytes_,self.c.const(len(bytes_),64),active)
        self.raise_message_exception(name,message,active)

    def raise_message_exception(self, name, message, active):
        c = self.c
        if active==0: return
        if not self.exception_continuations:
            self.unwinding = c.OR(self.unwinding,active)
            return
        storage = self.typed_source('ptr')
        payload = self.allocate_exception_record(c.const(16,64),16,active)
        self.message_exception_payloads.add(c.known(payload.object))
        table = self.standard_exception_address_point(name)
        self.memory_access(payload,storage,active,table,alignment=8)
        self.memory_access(self.exception_message_slot(payload),storage,active,message,alignment=8)
        valid = self.initialize_exception(payload,self.zero(storage),self.zero(storage),active,
                                          self.exception_types[name],throwing=True)
        self.raise_exception(payload,valid)

    def call_unexpected(self, handle, active, depth):
        c = self.c
        pointer = self.exception_payload(handle)
        valid = 0
        selected = c.const(0,32)
        handler = self.default_unexpected
        for identity,hit in self.exception_hits(pointer,flights=True):
            flight = self.exception_flights[identity]
            if flight.selector is None: continue
            enabled = c.AND(c.AND(active,hit),c.AND(flight.propagating,flight.selector.bits[-1]))
            valid = c.OR(valid,enabled)
            selected = c.mux(enabled,flight.selector,selected)
            handler = self.mux(enabled,flight.unexpected or self.default_unexpected,handler)
        self.flag('trap.undefined_behavior',c.NOT(valid),active)
        if valid==0: return ()

        # Catch the callback's exception inside the runtime first. It may only
        # reach the surrounding frames after the selected filter permits it.
        self.exception_handler_call('__cxa_begin_catch',[handle],valid,depth)
        self.exception_continuations.append((valid,None))
        self.invoke_unexpected_handler(handler,valid,depth)
        raised,payload = self.route_exception(None,self.live(valid))
        self.exception_continuations.pop()
        if raised==0: return ()
        replacement_handle = payload[0]
        replacement = self.exception_payload(replacement_handle)
        replacement_type = c.const(0,32)
        for identity,hit in self.exception_hits(replacement,flights=True):
            replacement_type = c.mux(hit,self.exception_flights[identity].type_id,replacement_type)

        permitted,substitute = 0,0
        bad_type = self.exception_types.get(EH_BAD_EXCEPTION)
        for selector,types in self.exception_filters.items():
            uses_filter = c.AND(raised,c.eq(selected,c.const(selector,32)))
            allowed = self.exception_filter_allows(replacement_type,types)
            permitted = c.OR(permitted,c.AND(uses_filter,allowed))
            if bad_type in self.exception_throw_types:
                bad_allowed = self.exception_filter_allows(c.const(bad_type,32),types)
                substitute = c.OR(substitute,c.AND(uses_filter,c.AND(c.NOT(allowed),bad_allowed)))
        self.terminate_exception(c.AND(raised,c.NOT(c.OR(permitted,substitute))))

        bad_exception = None
        if substitute!=0:
            bad_exception,substitute = self.make_standard_exception(EH_BAD_EXCEPTION,substitute)

        release_replacement = substitute
        if self.apple_exception_rtti:
            # libc++abi exits the original catch before rethrowing an allowed
            # replacement, and exits a rejected replacement before throwing bad_exception.
            self.exception_handler_call('__cxa_begin_catch',[replacement_handle],release_replacement,depth)
            self.exception_handler_call('__cxa_end_catch',[],release_replacement,depth)
            self.exception_handler_call('__cxa_end_catch',[],permitted,depth)
        permitted = self.live(permitted)
        substitute = self.live(substitute)
        found = self.prepare_exception_catch(replacement,permitted)
        found_bad = self.prepare_exception_catch(bad_exception,substitute) if substitute!=0 else 0
        if not self.apple_exception_rtti:
            self.exception_handler_call('__cxa_begin_catch',[replacement_handle],found_bad,depth)
            self.exception_handler_call('__cxa_end_catch',[],found_bad,depth)
            found_bad = c.OR(found,found_bad)
        self.exception_handler_call('__cxa_end_catch',[],self.live(found_bad),depth)
        self.raise_exception(replacement,self.live(permitted),resumed=True)
        if substitute!=0: self.raise_exception(bad_exception,self.live(substitute),resumed=True)
        return ()

    def initialize_exception(self, pointer, rtti, destructor, active, type_id, *, throwing):
        c = self.c
        thrown_type = c.const(type_id or 0,32)
        if type_id is None:
            base = c.NOT(c.OR(rtti.poison,c.nonzero(rtti.offset)))
            for typ,candidate in self.exception_rtti_pointers.items():
                match = c.AND(base,c.eq(rtti.object,candidate.object))
                thrown_type = c.mux(match,c.const(typ,32),thrown_type)
        callback = self.valid_exception_callback(destructor,self.exception_destructors)
        payload_valid = c.AND(c.nonzero(thrown_type),callback)
        valid = 0
        for identity,hit in self.exception_hits(pointer):
            record = self.exception_objects[identity]
            untyped = c.NOT(c.nonzero(record.type_id))
            hit = c.AND(c.AND(hit,active),c.AND(untyped,payload_valid))
            if hit==0: continue
            valid = c.OR(valid,hit)
            record.type_id = c.mux(hit,thrown_type,record.type_id)
            record.destructor = self.mux(hit,destructor,record.destructor)
            if throwing:
                record.references = c.mux(hit,c.const(1,self.exception_reference_width),record.references)
                flight = self.exception_flights[identity]
                flight.type_id = record.type_id
                flight.live = c.OR(flight.live,hit)
                flight.propagating = c.OR(flight.propagating,hit)
                flight.unexpected = self.mux(hit,self.unexpected_handler,flight.unexpected or self.default_unexpected)
        self.flag('trap.undefined_behavior',c.NOT(valid),active)
        return valid

    def change_exception_references(self, pointer, active, depth, *, release=False):
        c = self.c
        valid = c.AND(c.NOT(pointer.poison),self.pointer_is_null(pointer))
        destroyed = 0
        for identity,hit in self.exception_hits(pointer):
            record = self.exception_objects[identity]
            typed = c.nonzero(record.type_id)
            if release: typed = c.AND(typed,c.nonzero(record.references))
            hit = c.AND(c.AND(active,hit),typed)
            if hit==0: continue
            valid = c.OR(valid,hit)
            count = c.add(record.references,c.const(-1 if release else 1,self.exception_reference_width))
            record.references = c.mux(hit,count,record.references)
            if not release: continue
            last = c.AND(hit,c.NOT(c.nonzero(count)))
            if last==0: continue
            destroyed = c.OR(destroyed,last)
            primary = self.exception_flights[identity].primary
            if identity in self.message_exception_payloads:
                message = self.memory_access(self.exception_message_slot(primary),self.typed_source('ptr'),last,alignment=8)
                self.change_exception_message_references(message,last,release=True)
            for callback in sorted(self.exception_destructors):
                matches = c.eq(record.destructor.object,c.const(self.function_ids[callback],32))
                matches = c.AND(matches,c.NOT(c.nonzero(record.destructor.offset)))
                enabled = c.AND(last,matches)
                if enabled!=0:
                    self.call_function(self.functions[callback],[primary],enabled,depth+1)
                    self.stop_unwinding(enabled,'uncaught_exception')
            self.alive[identity] = c.AND(self.alive[identity],c.NOT(last))
        self.flag('trap.undefined_behavior',c.NOT(valid),active)
        return destroyed

    def current_primary_exception(self, active, depth):
        flight,found = self.current_exception_handler(active,required=False)
        primary = self.zero(self.typed_source('ptr'))
        for identity,hit in self.exception_hits(flight,flights=True):
            primary = self.mux(self.c.AND(found,hit),self.exception_flights[identity].primary,primary)
        self.change_exception_references(primary,active,depth)
        return primary

    def rethrow_primary_exception(self, primary, active, depth):
        c = self.c
        valid = 0
        type_id = c.const(0,32)
        for identity,hit in self.exception_hits(primary):
            record = self.exception_objects[identity]
            owned = c.AND(c.nonzero(record.type_id),c.nonzero(record.references))
            hit = c.AND(c.AND(active,hit),owned)
            valid = c.OR(valid,hit)
            type_id = c.mux(hit,record.type_id,type_id)
        null = c.AND(c.NOT(primary.poison),self.pointer_is_null(primary))
        self.flag('trap.undefined_behavior',c.NOT(c.OR(valid,null)),active)
        if valid==0: return
        self.change_exception_references(primary,valid,depth)
        # A dependent exception has its own unwind identity, handler stack
        # entries and adjustment. Its payload remains in the primary object.
        identity = self.next_object
        self.next_object += 1
        flight = Pointer(c.const(identity,32),c.const(EH_UNWIND_HEADER_BYTES,64))
        self.exception_flights[identity] = ExceptionFlight(primary,type_id,primary,valid,valid,
                                                           unexpected=self.unexpected_handler)
        self.raise_exception(flight,valid)

    def exception_ptr_method(self, action, args, active, depth):
        slot = args[0]
        storage = self.typed_source('ptr')
        if action=='empty':
            self.memory_access(slot,storage,active,self.zero(storage),alignment=8)
        elif action in ('from_primary','copy','assign','assign_gnu'):
            primary = args[1] if action=='from_primary' else self.memory_access(args[1],storage,active,alignment=8)
            assigning = action in ('assign','assign_gnu')
            if assigning:
                old = self.memory_access(slot,storage,active,alignment=8)
                active = self.c.AND(active,self.c.NOT(self.pointer_equal(primary,old)))
            self.change_exception_references(primary,active,depth)
            if action=='assign':
                self.change_exception_references(old,active,depth,release=True)
            self.memory_access(slot,storage,active,primary,alignment=8)
            if action=='assign_gnu':
                # libstdc++ swaps the new owner into place before releasing the old one.
                self.change_exception_references(old,active,depth,release=True)
        else:
            primary = self.memory_access(slot,storage,active,alignment=8)
            destroyed = self.change_exception_references(primary,active,depth,release=action!='retain')
            if action=='release' and destroyed!=0:
                self.memory_access(slot,storage,destroyed,self.zero(storage),alignment=8)

    def allocate_exception(self, amount, active):
        c = self.c
        size = amount.value
        self.flag('trap.undefined_behavior',amount.poison,active)
        too_large = c.lt(c.const(self.heap_allocation_limit,64),size)
        self.flag('limit.heap_alloc_bytes',too_large,active)
        upper = sum((bit!=0)<<i for i,bit in enumerate(size.bits))
        capacity = max(1,min(self.heap_allocation_limit,upper))
        invalid = c.OR(too_large,amount.poison)
        self.halted = c.OR(self.halted,c.AND(active,invalid))
        alive = c.AND(active,c.NOT(invalid))
        return self.allocate_exception_record(size,capacity,alive)

    def allocate_exception_record(self, size, capacity, alive):
        if alive==0: return self.zero(self.typed_source('ptr'),1)
        c = self.c
        # Clang binds a reference to a thrown pointer just past
        # _Unwind_Exception. Both addresses share an allocation identity.
        handle = self.allocate_bytes(capacity,alive)
        identity = c.known(handle.object)
        self.object_sizes[identity] = c.add(size,c.const(EH_UNWIND_HEADER_BYTES,64))
        pointer = self.exception_payload(handle)
        self.exception_objects[identity] = ExceptionAllocation(
            c.const(0,32),self.zero(self.typed_source('ptr')),c.const(0,self.exception_reference_width))
        self.exception_flights[identity] = ExceptionFlight(pointer,c.const(0,32),pointer)
        return pointer

    def cxx_exception(self, function, args, active, depth, type_id=None):
        c = self.c
        name = self.symbol_key(function)
        args = [self.call_argument(value,' '.join(x.decode() for x in parameter.attributes),active)
                for value,parameter in zip(args,function.arguments)]
        if name=='_ZSt9terminatev': return self.terminate_exception(active)
        if name in EH_IMPLICIT_THROWS:
            self.throw_standard_exception(EH_IMPLICIT_THROWS[name],active)
            return ()
        if name in EH_MESSAGE_THROWS:
            self.throw_message_exception(EH_MESSAGE_THROWS[name],args[0],active)
            return ()
        if name=='__cxa_call_unexpected': return self.call_unexpected(args[0],active,depth)
        if name=='_ZSt10unexpectedv':
            self.invoke_unexpected_handler(self.unexpected_handler,active,depth)
            return ()
        if name=='_ZSt14get_unexpectedv': return self.unexpected_handler
        if name=='_ZSt14set_unexpectedPFvvE':
            old = self.unexpected_handler
            valid = self.valid_exception_callback(args[0],self.unexpected_targets,include_default=True)
            self.flag('trap.undefined_behavior',c.NOT(valid),active)
            handler = self.mux(self.pointer_is_null(args[0]),self.default_unexpected,args[0])
            self.unexpected_handler = self.mux(c.AND(active,valid),handler,old)
            return old
        if name=='__cxa_allocate_exception': return self.allocate_exception(args[0],active)

        if name in EXCEPTION_INITIALIZERS:
            throwing = name=='__cxa_throw'
            valid = self.initialize_exception(*args,active,type_id,throwing=throwing)
            if not throwing: return self.exception_handle(args[0])
            self.raise_exception(args[0],valid)
            return ()
        if name=='__cxa_free_exception':
            valid = 0
            for identity,hit in self.exception_hits(args[0]):
                unused = c.NOT(c.nonzero(self.exception_objects[identity].references))
                freed = c.AND(c.AND(active,hit),unused)
                valid = c.OR(valid,freed)
                self.alive[identity] = c.AND(self.alive[identity],c.NOT(freed))
            self.flag('trap.undefined_behavior',c.NOT(valid),active)
            return ()
        if name in ('__cxa_current_primary_exception','_ZSt17current_exceptionv'):
            primary = self.current_primary_exception(active,depth)
            if name=='__cxa_current_primary_exception': return primary
            return self.memory_access(args[0],self.typed_source('ptr'),active,primary,alignment=8)
        if name in ('__cxa_increment_exception_refcount','__cxa_decrement_exception_refcount'):
            self.change_exception_references(args[0],active,depth,release=name=='__cxa_decrement_exception_refcount')
            return ()
        if name=='__cxa_rethrow_primary_exception' or name in EXCEPTION_PTR_RETHROW:
            primary = args[0]
            if name in EXCEPTION_PTR_RETHROW:
                primary = self.memory_access(primary,self.typed_source('ptr'),active,alignment=8)
                invalid = c.AND(active,c.AND(c.NOT(primary.poison),self.pointer_is_null(primary)))
                diagnostic = 'uncaught_exception' if name=='_ZSt17rethrow_exceptionSt13exception_ptr' else 'undefined_behavior'
                self.flag('trap.'+diagnostic,invalid)
                self.halted = c.OR(self.halted,invalid)
                active = self.live(active)
            self.rethrow_primary_exception(primary,active,depth)
            return ()
        if name in ('__cxa_uncaught_exceptions','_ZSt19uncaught_exceptionsv',
                    '__cxa_uncaught_exception','_ZSt18uncaught_exceptionv'):
            count = c.const(0,32)
            for record in self.exception_flights.values():
                count = c.add(count,self.resize(Value((c.AND(record.live,record.propagating),)),32))
            if name.endswith(('exceptions','exceptionsv')): return Scalar(count)
            return Scalar(Value((c.nonzero(count),)))
        if name in EXCEPTION_PTR_METHODS:
            self.exception_ptr_method(EXCEPTION_PTR_METHODS[name][0],args,active,depth)
            return args[0] if str(function.global_value_type.get_function_return())=='ptr' else ()
        return self.exception_handler_call(name,args,active,depth)

    def exception_handler_call(self, name, args, active, depth):
        c = self.c
        if name in ('__cxa_rethrow','__cxa_end_catch'):
            pointer,active = self.current_exception_handler(active,pop=name=='__cxa_end_catch')
        else:
            pointer = self.exception_payload(args[0])
        valid = 0
        payload = pointer
        for identity,hit in self.exception_hits(pointer,flights=True):
            record = self.exception_flights[identity]
            hit = c.AND(active,hit)
            if hit==0: continue
            valid = c.OR(valid,hit)
            if name=='__cxa_rethrow':
                record.propagating = c.OR(record.propagating,hit)
            elif name in ('__cxa_begin_catch','__cxa_get_exception_ptr'):
                if name=='__cxa_begin_catch': record.propagating = c.AND(record.propagating,c.NOT(hit))
                payload = self.mux(hit,record.catch_pointer,payload)
            elif name=='__cxa_end_catch':
                last = c.AND(hit,c.NOT(record.propagating))
                for enabled,caught in self.exception_handlers:
                    if enabled!=0:
                        same = c.eq(caught.object,c.const(identity,32))
                        last = c.AND(last,c.NOT(c.AND(enabled,same)))
                record.live = c.AND(record.live,c.NOT(last))
                if last!=0: self.change_exception_references(record.primary,last,depth,release=True)
        self.flag('trap.undefined_behavior',c.NOT(valid),active)
        if name=='__cxa_rethrow': self.raise_exception(pointer,valid)
        if name=='__cxa_begin_catch': self.exception_handlers.append((valid,pointer))
        return payload if name in ('__cxa_begin_catch','__cxa_get_exception_ptr') else ()

    def allocate_bytes(self, size, alive=1):
        self.reserve_memory(size)
        identity = self.next_object; self.next_object += 1
        self.memory[identity] = [Scalar(self.c.const(0,8)) for _ in range(size)]
        self.object_sizes[identity] = size
        self.alive[identity] = alive
        self.stack_live[identity] = 1
        return Pointer(self.c.const(identity,32), self.c.const(0,64))

    def object_extent(self, identity, width=64):
        size = self.object_sizes[identity]
        return self.c.const(size,width) if isinstance(size,int) else self.resize(size,width)

    def allocate_stack_bytes(self, inst, capacity, active=1):
        pointer = self.allocate_bytes(capacity,0 if inst in self.lifetime_allocas else active)
        identity = self.c.known(pointer.object)
        if self.inalloca_calls:
            self.stack_alloca_available[identity] = active if inst in self.inalloca_allocations else 0
        if inst in self.sizeless_lifetime_allocas:
            self.sizeless_lifetime_objects.add(identity)
        return pointer

    def dynamic_allocate(self, inst, count, active):
        c = self.c
        stride = self.allocation_stride(inst)
        # Constant high zero bits can reduce the bank, independently of inputs.
        upper = sum((bit!=0)<<i for i,bit in enumerate(count.value.bits))
        capacity = min(self.limits.max_dynamic_alloca_bytes,self.max_index_extent,upper*stride)
        if stride:
            allowed = capacity//stride
            too_large = (c.lt(c.const(allowed,count.value.width),count.value)
                         if allowed<(1<<count.value.width) else 0)
            self.flag('limit.dynamic_alloca_bytes',too_large,active)
        self.flag('trap.undefined_behavior',count.poison,active)
        pointer = self.allocate_stack_bytes(inst,capacity,active)
        identity = c.known(pointer.object)
        if stride:
            self.object_sizes[identity] = c.mul(self.resize(count.value,64),c.const(stride,64))
        self.stack_live[identity] = active
        self.frames[-1].append(identity)
        return pointer

    def stack_intrinsic(self, name, args, active):
        c = self.c
        frame = self.frames[-1]
        if '.stacksave.' in name:
            token = 0x40000000+len(self.stack_saves)
            snapshot = {i:self.stack_live[i] for i in frame}
            self.stack_saves[token] = frame,snapshot,active
            return Pointer(c.const(token,32),c.const(0,64))
        pointer = args[0]
        valid = 0
        # A restore can select a prior token through SSA or pointer memory.
        # Evaluate all candidates against one pre-restore stack-state snapshot.
        before = dict(self.stack_live)
        hits = []
        for token,(owner,snapshot,saved) in self.stack_saves.items():
            if owner is not frame: continue
            hit = c.AND(c.eq(pointer.object,c.const(token,32)),c.NOT(c.nonzero(pointer.offset)))
            hit = c.AND(hit,c.AND(saved,c.NOT(pointer.poison)))
            for identity,was_live in snapshot.items():
                hit = c.AND(hit,c.OR(c.NOT(was_live),before.get(identity,0)))
            valid = c.OR(valid,hit)
            hits.append((c.AND(active,hit),snapshot))
        self.flag('trap.invalid_stack_restore',c.NOT(valid),active)
        for hit,snapshot in hits:
            for identity in frame:
                if identity in snapshot: continue
                self.alive[identity] = c.AND(self.alive[identity],c.NOT(hit))
                self.stack_live[identity] = c.AND(self.stack_live[identity],c.NOT(hit))
        return ()

    def stack_token(self, pointer):
        token = 0
        for identity in self.stack_saves:
            token = self.c.OR(token,self.c.eq(pointer.object,self.c.const(identity,32)))
        return token

    def claim_inalloca(self, pointer, size, active):
        """Reserve the newest live caller alloca for one call and its tail transfers."""
        c = self.c
        at_base = c.NOT(c.OR(c.nonzero(pointer.offset),pointer.poison))
        latest = 1
        valid = 0
        claimed = []
        for identity in reversed(self.frames[-1]):
            available = self.stack_alloca_available.get(identity)
            if available is None: continue  # Implicit ABI buffers do not change alloca order.
            live = self.stack_live[identity]
            if available!=0:
                hit = c.AND(latest,c.AND(live,self.alive[identity]))
                hit = c.AND(hit,c.AND(at_base,c.eq(pointer.object,c.const(identity,32))))
                fits = c.NOT(c.lt(self.object_extent(identity),c.const(size,64)))
                hit = c.AND(hit,c.AND(available,fits))
                valid = c.OR(valid,hit)
                taken = c.AND(active,hit)
                if taken!=0:
                    self.stack_alloca_available[identity] = c.AND(available,c.NOT(taken))
                    claimed.append((identity,taken))
            latest = c.AND(latest,c.NOT(live))
            if latest==0: break
        self.flag('trap.undefined_behavior',c.NOT(valid),active)
        return c.AND(active,valid),claimed

    def same_argument_pointer(self, actual, expected):
        c = self.c
        same = c.AND(c.eq(actual.object,expected.object),c.eq(actual.offset,expected.offset))
        return c.AND(same,c.NOT(c.OR(actual.poison,expected.poison)))

    def preallocated_scope_matches(self, scopes, setup, token, active, arguments=None):
        c = self.c
        latest,valid = 1,0
        matches = []
        for identity,(origin,slots) in reversed(scopes.items()):
            live = self.stack_live[identity]
            hit = c.AND(latest,c.AND(live,c.eq(token.value,c.const(identity,32)))) if origin==setup else 0
            latest = c.AND(latest,c.NOT(live))
            if hit!=0:
                if arguments is not None:
                    if len(arguments)!=len(slots): hit = 0
                    else:
                        for i,pointer in enumerate(arguments):
                            hit = c.AND(hit,self.same_argument_pointer(pointer,slots[i]))
                hit = c.AND(hit,c.NOT(token.poison))
                valid = c.OR(valid,hit)
                enabled = c.AND(active,hit)
                if enabled!=0: matches.append((identity,slots,enabled))
            if latest==0: break
        self.flag('trap.undefined_behavior',c.NOT(valid),active)
        return c.AND(active,valid),matches

    def release_preallocated_scopes(self, scopes, matches):
        c = self.c
        released = set()
        for identity,slots,enabled in matches:
            objects = [identity,*(c.known(p.object) for p in slots.values())]
            for obj in objects:
                self.alive[obj] = c.AND(self.alive[obj],c.NOT(enabled))
                self.stack_live[obj] = c.AND(self.stack_live[obj],c.NOT(enabled))
            if self.stack_live[identity]==0:
                released.update(objects)
                del scopes[identity]
        if released:
            self.release_frame_memory(released)
            frame = self.frames[-1]
            frame[:] = [obj for obj in frame if obj not in released]

    def preallocated_intrinsic(self, inst, name, args, scopes, active):
        c = self.c
        if name=='llvm.call.preallocated.setup':
            # The zero-byte marker shares stack-save/restore liveness with its slots.
            marker = c.known(self.allocate_bytes(0,active).object)
            self.frames[-1].append(marker)
            self.stack_live[marker] = active
            slots = {}
            for index,typ in sorted(self.preallocated_setups[inst].items()):
                pointer = self.allocate_bytes(self.abi_size(typ),active)
                identity = c.known(pointer.object)
                self.frames[-1].append(identity)
                self.stack_live[identity] = active
                slots[index] = pointer
            if slots and self.inalloca_calls: self.stack_alloca_available[marker] = 0
            scopes[marker] = inst,slots
            return Scalar(c.const(marker,32))
        setup = next(inst.operands)
        _,matches = self.preallocated_scope_matches(scopes,setup,args[0],active)
        if name=='llvm.call.preallocated.teardown':
            self.release_preallocated_scopes(scopes,matches)
            return ()
        slot = self.preallocated_arguments[inst]
        pointer = self.zero(inst.type,1)
        for _,slots,enabled in matches:
            pointer = self.mux(enabled,slots[slot],pointer)
        return pointer

    def abi_pointer_contract(self, pointer, typ, attributes, active, *, writable):
        c = self.c
        size = self.store_size(typ)
        # A zero-byte byref type adds no dereferenceability requirement.
        if not size and not writable: return
        valid = self.valid_span(pointer,c.const(size,64))
        alignment = re.search(r'\balign (\d+)\b',attributes)
        align = self.abi_alignment(typ) if writable else 1
        if alignment: align = int(alignment[1])
        valid = c.AND(valid,c.NOT(c.nonzero(Value(pointer.offset.bits[:align.bit_length()-1]))))
        if size and writable:
            for identity in self.readonly:
                valid = c.AND(valid,c.NOT(c.eq(pointer.object,c.const(identity,32))))
        self.flag('trap.undefined_behavior',c.OR(pointer.poison,c.NOT(valid)),active)

    def entry_arguments(self, entry, *, float_entry=False):
        """Expose scalar leaves as integer registers and ABI pointers as glyph RAM."""
        types,names,args,adapter = [],[],[],{}
        result_buffer = None
        input_bits = 0
        entry_width = bit_width if float_entry else integer_width
        def scalar(typ, name):
            nonlocal input_bits
            width = byte_width(typ) or entry_width(typ)
            input_bits += width
            if input_bits>MAX_ENTRY_INPUT_BITS:
                raise ResourceLimit('entry arguments exceed OpenType glyph-count capacity')
            start,bits = len(types),[]
            for offset in range(0,width,64):
                carrier = min(64,width-offset)
                bits.extend(self.c.argument(len(types),carrier).bits)
                types.append(f'i{carrier}'); names.append(name if width<=64 else f'{name}.{offset//64}')
            if str(typ) in FLOAT_BIT_WIDTHS:
                adapter.setdefault('float_parameters',[]).append({'argument':start,'name':name,'type':str(typ)})
            elif width>64:
                adapter.setdefault('wide_parameters',[]).append({
                    'name':name,'type':str(typ) if str(typ) in EXTENDED_FLOAT_TYPES else f'i{width}',
                    'arguments':list(range(start,len(types))),
                    'order':'least-significant-first'})
            return Scalar(Value(tuple(bits)))
        def fields(recurse, typ, name):
            if typ.is_struct or typ.is_array or typ.is_vector:
                elements = self.aggregate_elements(typ)
                return tuple(recurse(recurse,t,f'{name}.{i}') for i,t in enumerate(elements))
            return scalar(typ,name)
        for i,parameter in enumerate(entry.arguments):
            name = parameter.name or str(i)
            attribute = abi_attribute(' '.join(x.decode() for x in parameter.attributes))
            if attribute and attribute[0]=='nest':
                raise LLVMError('entry nest pointers require a caller-provided static chain')
            if attribute and attribute[0]=='inalloca':
                raise LLVMError('entry inalloca pointers require a caller stack allocation')
            if attribute and attribute[0]=='preallocated':
                raise LLVMError('entry preallocated pointers require a caller argument setup')
            if attribute and attribute.swift and parameter.type.is_pointer and attribute.pointee is None:
                raise LLVMError('entry Swift ABI pointer parameters require caller-provided storage')
            if attribute is None or attribute.pointee is None:
                if parameter.type.is_vector:
                    start = len(types)
                    args.append(fields(fields,parameter.type,name))
                    adapter.setdefault('vector_parameters',[]).append({
                        'parameter':i,'name':name,'type':rewrite_byte_carriers(str(parameter.type),prefix='b'),
                        'arguments':list(range(start,len(types))),'order':'lane-first'})
                else: args.append(scalar(parameter.type,name))
                continue
            typ = self.abi_type(attribute)
            # The external register ABI cannot supply or decode pointers.
            def validate_entry_fields(t):
                if t.is_struct or t.is_array or t.is_vector:
                    for element in self.aggregate_elements(t): validate_entry_fields(element)
                elif not byte_width(t): entry_width(t)
            validate_entry_fields(typ)
            pointer = self.allocate_bytes(self.abi_size(typ))
            self.frames[0].append(self.c.known(pointer.object))
            args.append(pointer)
            description = {'parameter':i,'name':name,'type':rewrite_byte_carriers(attribute[1],prefix='b'),
                           'bytes':self.abi_size(typ)}
            if attribute[0]=='sret':
                result_buffer = pointer,typ
                adapter['sret'] = description
            else:
                start = len(types)
                value = fields(fields,typ,name)
                self.memory_access(pointer,typ,1,value)
                description['fields'] = names[start:]
                adapter.setdefault(attribute[0],[]).append(description)
        return args,types,names,result_buffer,adapter

    def valid_span(self, pointer, length):
        c = self.c
        end = c.add(self.resize(pointer.offset,65),self.resize(length,65))
        valid = 0
        for identity in chain(self.memory,self.pending_runtime_rtti):
            hit = c.AND(c.eq(pointer.object,c.const(identity,32)),
                        c.NOT(c.lt(self.object_extent(identity,65),end)))
            valid = c.OR(valid,c.AND(hit,self.alive.get(identity,1)))
        return valid

    def call_argument(self, data, parameter, active, *, float_attributes='', typ=None):
        c = self.c
        parameter = syntax_text(parameter)
        if isinstance(data,tuple) and data and all(isinstance(lane,Pointer) for lane in data):
            return tuple(self.call_argument(lane,parameter,active) for lane in data)
        range_attr = INTEGER_RANGE_ATTRIBUTE.search(parameter)
        if range_attr:
            if isinstance(data,tuple): return tuple(self.call_argument(lane,parameter,active) for lane in data)
            if not isinstance(data,Scalar) or data.value.width!=int(range_attr[1]): raise LLVMError('unsupported range attribute')
            width = data.value.width
            lo,hi = (int(x)&((1<<width)-1) for x in range_attr.groups()[1:])
            ge = c.NOT(c.lt(data.value,c.const(lo,width)))
            lt = c.lt(data.value,c.const(hi,width))
            valid = c.AND(ge,lt) if lo<hi else c.OR(ge,lt) if lo>hi else 0
            data = self.add_poison(data,c.NOT(valid))
        if isinstance(data,Pointer):
            bad = 0
            null = self.pointer_is_null(data)
            if re.search(r'\bnonnull\b',parameter): bad = c.OR(bad,null)
            align = re.search(r'\balign (\d+)\b',parameter)
            if align:
                bits = int(align[1]).bit_length()-1
                address = self.pointer_address(data) if self.null_pointer_bits else data.offset
                bad = c.OR(bad,c.nonzero(Value(address.bits[:bits])))
            data = self.add_poison(data,bad)
            deref = re.search(r'\b(dereferenceable(?:_or_null)?)\((\d+)\)',parameter)
            if deref:
                valid = self.valid_span(data,c.const(int(deref[2]),64))
                if deref[1].endswith('_or_null'): valid = c.OR(valid,null)
                self.flag('trap.undefined_behavior',c.OR(data.poison,c.NOT(valid)),active)
        # An ordinary call boundary may carry class and noundef contracts on
        # either side. Check the combined class mask before either noundef.
        mask = nofpclass_mask(parameter)
        if mask or 'nofpclass' in float_attributes:
            float_attributes = syntax_text(float_attributes)
            mask |= nofpclass_mask(float_attributes)
            data = self.poison_float_classes(data,mask,self.bfloat_fraction_width(typ),
                                             double_double=self.is_double_double(typ))
        if re.search(r'\bnoundef\b',parameter) or (mask and re.search(r'\bnoundef\b',float_attributes)):
            self.flag('trap.undefined_behavior',self.any_poison(data),active)
        return data

    def lifetime(self, name, args, active):
        c = self.c
        pointer = args[-1]
        sized = len(args)==2
        # A loop/branch can select among the fresh allocation identities
        # produced by bounded unrolling. Validation proves the local alloca
        # root; runtime predicates select its currently reserved instance.
        poison = pointer.poison
        if sized:
            poison = c.OR(args[0].poison,poison)
            if poison!=0: self.flag('trap.unsupported_poison_lifetime',poison,active)
        active = c.AND(active,c.NOT(poison))
        base = c.NOT(c.nonzero(pointer.offset))
        valid = 0
        for identity in self.frames[-1]:
            hit = c.AND(base,c.eq(pointer.object,c.const(identity,32)))
            hit = c.AND(hit,self.stack_live[identity])
            valid = c.OR(valid,hit)
            if hit==0: continue
            enabled = c.AND(active,hit)
            alive = self.alive[identity]
            if '.start.' in name:
                # The legacy form poisons live bytes. The one-argument
                # form resets the contents to undef on every start.
                uninitialized = Scalar(c.const(0,8),alive if sized else 0)
                self.memory[identity] = [self.mux(enabled,uninitialized,cell)
                                         for cell in self.memory[identity]]
                self.alive[identity] = c.MUX(enabled,1,alive)
            else: self.alive[identity] = c.MUX(enabled,0,alive)
        # lifetime.start cannot recreate storage released by stackrestore.
        invalid = c.NOT(valid)
        if invalid!=0: self.flag('trap.invalid_memory',invalid,active)
        return ()

    def check_atomic_memory(self, inst, name, operands, definition):
        integer_width(operands[2].type)
        operand = operands[3]
        size = operand.get_constant_value() if str(operand.type)=='i32' and operand.value_kind.name=='constant_int' else 0
        if not size or size & (size-1):
            raise LLVMError('atomic memory element size must be a constant i32 positive power of two')
        _,parameters,_ = call_parts(inst)
        attributes = ' '.join(parameters)+' '+self.function_header(definition)
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|nofpclass|alignstack)\b',syntax_text(attributes)):
            raise LLVMError('unsupported ABI attribute on atomic memory intrinsic')
        for i in range(1 if name.startswith('llvm.memset.') else 2):
            align = re.search(r'\balign (\d+)\b',syntax_text(parameters[i]))
            if align is None or int(align[1])<size:
                raise LLVMError('atomic memory pointers require explicit alignment at least the element size')

    def check_pattern_memory(self, inst, operands, definition, parameters):
        if len(operands)!=5 or not definition.is_declaration:
            raise LLVMError('memset.pattern requires its standard intrinsic signature')
        signature = definition.global_value_type
        pattern = operands[1].type
        count = definition.name.rsplit('.',1)[-1]
        expected = ('ptr',str(pattern),count,'i1')
        if (str(inst.type)!='void' or str(signature.get_function_return())!='void' or signature.is_function_vararg or
                tuple(map(str,signature.get_function_parameters()))!=expected or
                tuple(str(value.type) for value in operands[:-1])!=expected):
            raise LLVMError('memset.pattern requires its standard intrinsic signature')
        attributes = ' '.join(parameters)+' '+self.function_header(definition)
        if re.search(r'\b(?:byval|sret|byref|inalloca|preallocated|inreg|nest|swiftself|swiftasync|swifterror|alignstack)\b',
                     syntax_text(attributes)):
            raise LLVMError('unsupported ABI attribute on memset.pattern')
        integer_width(operands[2].type)
        self.zero(pattern)
        self.validate_memory_type(pattern)

    def pattern_memory(self, typ, args, active):
        c = self.c
        dest,pattern,count,volatile = args
        poison = c.OR(count.poison,volatile.poison)
        self.flag('trap.undefined_behavior',poison,active)
        active = c.AND(active,c.AND(c.NOT(poison),c.nonzero(count.value)))
        if active==0: return ()
        size = self.store_size(typ)
        if size==0:
            # Repeated empty stores access the same address and write no bytes.
            return self.memory_access(dest,typ,active,pattern)

        self.materialize_runtime_rtti(dest)
        stride = self.abi_size(typ)
        capacity = max((len(cells) for cells in self.memory.values()),default=0)
        count_max = (1<<count.value.width)-1
        limit = min(count_max,max(0,(capacity-size)//stride+1))
        if limit==0:
            self.flag('trap.invalid_memory',active)
            return ()
        overlong = c.lt(c.const(limit,count.value.width),count.value) if limit<count_max else 0
        # A fitting count needs only enough bits to address the bounded RAM.
        # The final pattern touches its store span, excluding any stride padding.
        bounded = self.resize(count.value,limit.bit_length())
        span = c.add(c.mul(self.resize(bounded,64),c.const(stride,64)),c.const(stride-size,64),True)
        invalid = c.OR(dest.poison,c.OR(overlong,c.NOT(self.valid_span(dest,span))))
        self.flag('trap.invalid_memory',invalid,active)
        active = c.AND(active,c.NOT(invalid))
        if active==0: return ()

        known = c.known(count.value)
        iterations = min(known,limit) if known is not None else limit
        self.lowered += iterations*size
        if self.lowered>self.limits.max_lowered_instructions:
            raise ResourceLimit('max_lowered_instructions exceeded')
        for index in range(iterations):
            enabled = c.AND(active,c.lt(c.const(index,bounded.width),bounded))
            offset = self.indexed_offset(dest,c.const(index*stride,64))
            pointer = Pointer(dest.object,offset,dest.poison)
            self.memory_access(pointer,typ,enabled,pattern)
        return ()

    def atomic_memory_intrinsic(self, name, args, active):
        c = self.c
        dest,source,length,element = args
        size = c.known(element.value)
        remainder = c.nonzero(Value(length.value.bits[:size.bit_length()-1]))
        bad = c.OR(self.any_poison((length,element)),c.OR(c.NOT(c.nonzero(length.value)),remainder))
        self.flag('trap.undefined_behavior',bad,active)
        active = c.AND(active,c.NOT(bad))
        pointers = (dest,) if name.startswith('llvm.memset.') else (dest,source)
        poison = self.any_poison(pointers)
        self.flag('trap.invalid_memory',poison,active)
        active = c.AND(active,c.NOT(poison))
        if active==0: return ()
        return self.memory_intrinsic(name,args,active,atomic=True)

    def memory_intrinsic(self, name, args, active, *, atomic=False):
        c = self.c
        dest,source,length,control = args
        if not atomic and control.poison:
            self.flag('trap.undefined_behavior',control.poison,active)
            active = c.AND(active,c.NOT(control.poison))
            if active==0: return ()
        length_value = length.value
        known = c.known(length_value)
        if active!=0 and known!=0:
            self.materialize_runtime_rtti(dest)
            if isinstance(source,Pointer): self.materialize_runtime_rtti(source)
        capacity = max((len(cells) for cells in self.memory.values()),default=0)
        length_max = (1<<length_value.width)-1
        count = min(known if known is not None else length_max,capacity)
        self.lowered += count
        if self.lowered > self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
        # A count outside every allocated object is an invalid access, even if
        # only its bounded prefix can be expanded into the circuit.
        self.flag('trap.undefined_behavior',length.poison,active)
        too_long = c.lt(c.const(capacity,length_value.width),length_value) if capacity<length_max else 0
        self.flag('trap.invalid_memory',too_long,active)
        if length_value.width>64:
            # Check every count bit before using the pointer's byte-offset width.
            active = c.AND(active,c.NOT(too_long))
            if active==0: return ()
            length_value = self.resize(length_value,64)
        nonempty = c.nonzero(length_value)
        access = c.AND(active,nonempty)
        is_set = name.startswith('llvm.memset.')
        invalid_dest = c.OR(dest.poison,c.NOT(self.valid_span(dest,length_value)))
        self.flag('trap.invalid_memory',invalid_dest,access)
        invalid_source = 0
        if not is_set:
            invalid_source = c.OR(source.poison,c.NOT(self.valid_span(source,length_value)))
            self.flag('trap.invalid_memory',invalid_source,access)
        if atomic:
            spans_valid = c.NOT(c.OR(invalid_dest,invalid_source))
            active = c.AND(active,spans_valid)
            access = c.AND(access,spans_valid)
        if name.startswith('llvm.memcpy.'):
            same = c.eq(dest.object,source.object)
            start_d,start_s = self.resize(dest.offset,65),self.resize(source.offset,65)
            size = self.resize(length_value,65)
            overlap = c.AND(c.lt(start_d,c.add(start_s,size)),c.lt(start_s,c.add(start_d,size)))
            if not atomic and '.inline.' not in name: overlap = c.AND(overlap,c.NOT(c.eq(dest.offset,source.offset)))
            self.flag('trap.memcpy_overlap',c.AND(same,overlap),access)
            if atomic: active = c.AND(active,c.NOT(c.AND(same,overlap)))
        byte_type = self.typed_source('i8')
        copied = []
        for i in range(count):
            enabled = c.AND(active,c.lt(c.const(i,length_value.width),length_value))
            if is_set: value = source
            else:
                ptr = Pointer(source.object,c.add(source.offset,c.const(i,64)),source.poison)
                value = self.memory_access(ptr,byte_type,enabled,raw=True)
            copied.append((enabled,value))
        payload_poison = 0
        if atomic:
            for enabled,value in copied:
                payload_poison = c.OR(payload_poison,c.AND(enabled,self.any_poison(value)))
            # Each enabled byte already includes the call's execution predicate.
            self.flag('trap.unsupported_poison_atomic',payload_poison)
        # Snapshot the complete source before any write; memmove may overlap.
        for i,(enabled,value) in enumerate(copied):
            ptr = Pointer(dest.object,c.add(dest.offset,c.const(i,64)),dest.poison)
            self.memory_access(ptr,byte_type,c.AND(enabled,c.NOT(payload_poison)),value,raw=True)
        return ()

    def has_scalable_size(self, typ):
        kind = typ.type_kind.name
        if kind=='scalable_vector': return True
        if kind not in ('struct','array'): return False
        if typ not in self.scalable_types:
            self.scalable_types[typ] = False  # Guard against recursive unsized types.
            self.scalable_types[typ] = any(self.has_scalable_size(t) for t in typ.elements)
        return self.scalable_types[typ]

    def scalable_struct_elements(self, typ):
        elements = self.aggregate_elements(typ)
        first = elements[0]
        if first.type_kind.name!='scalable_vector' or any(t!=first for t in elements):
            raise LLVMError('scalable struct storage requires identical scalable vector fields')
        return elements

    def layout_type(self, typ):
        if not self.byte_types: return typ
        if typ.is_struct and typ.name:
            text = '%'+symbol_spelling(named_symbol_key(typ.name))[1:]
        else:
            text = str(typ)
            if not (typ.is_vector or typ.is_array or typ.is_struct or byte_width(typ)): return typ
        return self.typed_source(rewrite_byte_carriers(text),byte_layout=True)

    def abi_alignment(self, typ):
        return self.layout.get_abi_alignment(self.layout_type(typ))

    def abi_size(self, typ):
        if not self.has_scalable_size(typ): return self.layout.get_abi_size(self.layout_type(typ))
        if typ.is_array:
            return array_length(typ)*self.abi_size(next(iter(typ.elements)))
        scale = self.vector_scale()
        if typ.is_vector:
            minimum = self.store_size(typ)//scale
        else:
            elements = self.scalable_struct_elements(typ)
            minimum = len(elements)*(self.abi_size(elements[0])//scale)
        alignment = self.abi_alignment(typ)
        # LLVM rounds up the known minimum TypeSize before applying vscale.
        return ((minimum+alignment-1)//alignment*alignment)*scale

    def element_offset(self, typ, index):
        if self.has_scalable_size(typ): return self.abi_size(self.scalable_struct_elements(typ)[0])*index
        return self.layout.get_element_offset(self.layout_type(typ),index)

    def validate_memory_type(self, typ):
        if typ.is_pointer: self.pointer_storage_used = True
        elif typ.is_vector:
            element = self.vector_elements(typ)[0]
            if element.is_pointer: self.pointer_storage_used = True
            elif bit_width(element)%8: self.packed_vector_memory_used = True
        elif typ.is_struct or typ.is_array:
            if typ.is_struct and self.has_scalable_size(typ): self.scalable_struct_elements(typ)
            for t in self.aggregate_elements(typ): self.validate_memory_type(t)

    def store_size(self, typ):
        """LLVM store span, distinct from allocation/GEP stride including padding.

        llvmlite exposes allocation size but not LLVMStoreSizeOfType. For the
        fixed integer/pointer/floating-bit/aggregate subset, reconstruct StructLayout's size
        from LLVM's field offsets, allocation sizes and field alignments.
        """
        if typ not in self.store_sizes:
            if typ.is_pointer:
                if str(typ)!='ptr': raise LLVMError('non-default pointer address space')
                size = self.pointer_size
            elif typ.is_vector:
                self.validate_memory_type(typ)
                lanes = self.vector_elements(typ)
                width = self.pointer_width if lanes[0].is_pointer else bit_width(lanes[0])
                if typ.type_kind.name=='scalable_vector':
                    size = ((typ.element_count*width+7)//8)*self.vector_scale()
                else:
                    size = (len(lanes)*width+7)//8
            elif typ.is_array:
                size = array_length(typ)*self.abi_size(next(iter(typ.elements)))
            elif typ.is_struct:
                elements = self.aggregate_elements(typ)
                if elements:
                    end = self.element_offset(typ,len(elements)-1)+self.abi_size(elements[-1])
                    align = 1 if typ.is_packed_struct else max(self.abi_alignment(t) for t in elements)
                    size = (end+align-1)//align*align
                else: size = 0
            else: size = (bit_width(typ)+7)//8
            self.store_sizes[typ] = size
        return self.store_sizes[typ]

    def memory_locations(self, pointer, size, alignment, active, *, lifetime_load=False):
        """Yield possible aligned locations with their address predicates."""
        c = self.c
        if active!=0: self.materialize_runtime_rtti(pointer)
        pending = {c.known(self.global_pointers[name].object) for name in self.global_initializing} if self.resolving_ifuncs else ()
        for identity, cells in self.memory.items():
            same = c.eq(pointer.object,c.const(identity,32))
            if same == 0: continue
            # Exception objects store payload bytes only. Their ABI header
            # occupies an address range without any modeled memory cells.
            prefix = EH_UNWIND_HEADER_BYTES if identity in self.exception_objects else 0
            for start in range(0,len(cells)-size+1):
                offset = prefix+start
                if offset % alignment: continue
                hit = c.AND(same,c.eq(pointer.offset,c.const(offset,64)))
                if lifetime_load and identity in self.sizeless_lifetime_objects:
                    hit = c.AND(hit,self.stack_live[identity])
                else:
                    hit = c.AND(hit,self.alive.get(identity,1))
                hit = c.AND(hit,c.NOT(c.lt(self.object_extent(identity),c.const(offset+size,64))))
                if hit!=0:
                    if identity in pending and c.AND(active,hit)!=0:
                        raise LLVMError('ifunc resolver accesses a global with an unfinished initializer')
                    yield identity,start,hit

    def write_memory_location(self, identity, start, hit, active, stored):
        cells = self.memory[identity]
        for i,cell in enumerate(stored):
            if cell is None: continue
            if identity in self.readonly:
                self.flag('trap.readonly_memory',hit,active)
            else:
                cells[start+i] = self.mux(self.c.AND(active,hit),cell,cells[start+i])

    def byte_offset(self, base, index):
        return Pointer(base.object,self.indexed_offset(base,index.value),
                       self.c.OR(base.poison,index.poison),base.origins)

    def load_relative_pointer(self, base, slot, active):
        c = self.c
        delta = self.memory_access(slot,self.typed_source('i32'),active,alignment=4)
        poison = c.OR(slot.poison,delta.poison)
        if not delta.origins:
            return Pointer(base.object,self.indexed_offset(base,delta.value),poison,base.origins)
        if self.pointer_index_width==64:
            address = c.add(self.pointer_address(base),self.resize(delta.value,64,signed=True))
        else:
            offset = self.indexed_offset(base,delta.value)
            address = c.add(self.pointer_base(base.object),offset)
        origins = self.merge_origins(self.pointer_origins(base),delta.origins)
        return self.pointer_cast(Scalar(address,poison,origins=origins),self.typed_source('ptr'))

    def type_test(self, pointer, identifier):
        c = self.c
        members = self.type_members.get(identifier,())
        self.lowered += len(members)
        if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
        address = self.pointer_address(pointer) if self.virtual_pointers and members else None
        match = 0
        for identity,offset in members:
            member = Pointer(c.const(identity,32),c.const(offset,64))
            equal = (c.eq(address,self.pointer_address(member)) if address is not None else
                     self.pointer_equal(pointer,member))
            match = c.OR(match,equal)
        return Scalar(Value((match,)),pointer.poison)

    def type_checked_load(self, base, index, identifier, active, *, relative):
        c = self.c
        match = self.type_test(base,identifier)
        load = c.AND(match.value.bits[0],c.NOT(match.poison))
        typ = self.typed_source('ptr')
        pointer = self.zero(typ)
        load_active = c.AND(active,load)
        if load_active!=0:
            slot = self.byte_offset(base,index)
            candidate = (self.load_relative_pointer(base,slot,load_active) if relative else
                         self.memory_access(slot,typ,load_active,alignment=self.abi_alignment(typ)))
            pointer = self.mux(load,candidate,pointer)
        # When the check fails the pointer field is undefined. Use null and
        # keep the failed check's memory access inactive.
        return self.add_poison(pointer,match.poison),match

    def memory_access(self, pointer, typ, active, data=None, alignment=1, *, raw=False, lifetime_load=False,
                      probe_load=False, report_write=False):
        """Access bounded RAM and optionally report readable or written paths."""
        c = self.c
        size = self.store_size(typ)
        if size > self.limits.max_memory_bytes: raise ResourceLimit('memory access exceeds byte budget')
        valid = 0
        writable = 0
        dead = 0
        loaded = [Scalar(c.const(0,8)) for _ in range(size)]
        stored = ([data] if raw else self.pack(data,typ)) if data is not None else None
        collect = self.relative_runtime_vtables and self.standard_exception_virtual_targets and not self.byte_types
        locations = []
        for identity,start,hit in self.memory_locations(pointer,size,alignment,active,lifetime_load=lifetime_load):
            valid = c.OR(valid,hit)
            if stored is None:
                if lifetime_load and identity in self.sizeless_lifetime_objects:
                    alive = self.alive[identity]
                    dead = c.OR(dead,c.AND(hit,c.NOT(alive)))
                    hit = c.AND(hit,alive)
                cells = self.memory[identity]
                if collect:
                    locations.append((hit,cells[start:start+size]))
                else:
                    for i in range(size):
                        loaded[i] = self.mux(hit,cells[start+i],loaded[i])
            else:
                if report_write and identity not in self.readonly: writable = c.OR(writable,hit)
                self.write_memory_location(identity,start,hit,active,stored)
        if probe_load:
            readable = c.AND(c.NOT(pointer.poison),valid)
            active = c.AND(active,readable)
        else:
            self.flag('trap.invalid_memory',c.OR(pointer.poison,c.NOT(valid)),active)
        if stored is not None:
            return c.AND(active,c.AND(c.NOT(pointer.poison),writable)) if report_write else ()
        separate_pointers = self.exception_message_runtime_used and typ.is_pointer and len(locations)>1
        if len(locations)>16 or separate_pointers:
            # Relative exception dispatch follows vtables, RTTI proxies and
            # name pointers. Its larger loads can select the mutually
            # exclusive addresses without repeatedly guarding old origins.
            if typ.is_pointer and not raw:
                value = self.load_virtual_pointer(locations,typ)
                value = self.add_poison(value,dead) if dead!=0 else value
                return (value,readable) if probe_load else value
            loaded = [self.load_virtual_byte((hit,cells[i]) for hit,cells in locations) for i in range(size)]
        else:
            for hit,cells in locations:
                for i,cell in enumerate(cells):
                    loaded[i] = self.mux(hit,cell,loaded[i])
        value = loaded[0] if raw else self.unpack(loaded,typ,active)
        value = self.add_poison(value,dead) if dead!=0 else value
        return (value,readable) if probe_load else value

    def load_virtual_byte(self, choices):
        c = self.c
        choices = tuple(choices)
        if any(cell.byte_parts for _,cell in choices):
            result = Scalar(c.const(0,8))
            for hit,cell in choices:
                result = self.mux(hit,cell,result)
            return result
        value = c.const(0,8)
        poison = 0
        origins = []
        for hit,cell in choices:
            value = c.bitwise('or',value,c.mux(hit,cell.value,c.const(0,8)))
            poison = c.OR(poison,c.AND(hit,cell.poison))
            origins.append(self.guard_origins(cell.origins,hit))
        return Scalar(value,poison,origins=self.merge_origins(*origins))

    def load_virtual_pointer(self, locations, typ):
        c = self.c
        identity,offset = c.const(0,32),c.const(0,64)
        poison = 0
        origins = []
        # Recover each pointer while its bytes still have local provenance.
        # Merging all bytes first would make every stored address a candidate
        # origin for every other stored address.
        for hit,cells in locations:
            if hit==0: continue
            pointer = self.unpack(cells,typ)
            identity = c.bitwise('or',identity,c.mux(hit,pointer.object,c.const(0,32)))
            offset = c.bitwise('or',offset,c.mux(hit,pointer.offset,c.const(0,64)))
            poison = c.OR(poison,c.AND(hit,pointer.poison))
            origins.append(self.guard_origins(self.pointer_origins(pointer),hit))
        return Pointer(identity,offset,poison,self.merge_origins(*origins))

    def byte_parts(self, cell):
        if cell.byte_parts: return cell.byte_parts
        tag = cell.provenance if self.byte_types else None
        if tag is not None and cell.value.width>1:
            return tuple(Scalar(Value((bit,)),cell.poison,
                                PointerByte(tag.pointer,tag.lane,tag.valid,self.c.const(i,3)),cell.origins)
                         for i,bit in enumerate(cell.value.bits))
        return tuple(Scalar(Value((bit,)),cell.poison,tag,cell.origins) for bit in cell.value.bits)

    def raw_cells(self, data):
        if data.raw_bytes: return data.raw_bytes
        return tuple(Scalar(Value(data.value.bits[i:i+8]),data.poison,origins=data.origins)
                     for i in range(0,data.value.width,8))

    def raw_byte_value(self, cells):
        bits = Value(tuple(bit for cell in cells for bit in cell.value.bits))
        return Scalar(bits,self.any_poison(cells),raw_bytes=cells)

    def any_pointer_byte(self, cells):
        tags = (part.provenance for cell in cells for part in (cell.byte_parts or (cell,)))
        return self.c.nonzero(Value(tuple(tag.valid for tag in tags if tag is not None)))

    def endian_order(self, sequence):
        """Reverse the order between memory and least-significant-first values on big endian."""
        return sequence[::-1] if self.big_endian else sequence

    def bit_cell(self, parts):
        byte = Value(tuple(part.value.bits[0] for part in parts))
        return Scalar(byte,self.any_poison(parts),origins=self.value_origins(parts),byte_parts=parts)

    def pack_bit_fields(self, lanes, size):
        bits = [Scalar(Value((bit,)),lane.poison,origins=lane.origins)
                for lane in self.endian_order(lanes) for bit in lane.value.bits]
        bits.extend([Scalar(Value((0,)))]*(size*8-len(bits)))
        return self.endian_order([self.bit_cell(tuple(bits[start:start+8])) for start in range(0,len(bits),8)])

    def pack_raw_bits(self, lanes, size):
        bits = [part for lane in self.endian_order(lanes) for cell in self.raw_cells(lane)
                for part in self.byte_parts(cell)]
        partial = len(bits)%8
        if partial:
            # Padding shares poison only if the entire payload in this byte is poison.
            poison = 1
            for bit in bits[-partial:]:
                poison = self.c.AND(poison,bit.poison)
            bits.extend([Scalar(Value((0,)),poison)]*(8-partial))
        bits.extend([Scalar(Value((0,)))]*(size*8-len(bits)))
        return self.endian_order([self.bit_cell(tuple(bits[start:start+8])) for start in range(0,len(bits),8)])

    def unpack_raw_bits(self, cells, width, count):
        bits = [part for cell in self.endian_order(cells) for part in self.byte_parts(cell)]
        end = width*count
        partial = end%8
        if partial:
            # Bad padding poisons payload bits in its own byte only.
            padding = bits[end:end+8-partial]
            nonzero = self.c.nonzero(Value(tuple(part.value.bits[0] for part in padding)))
            poison = self.c.OR(nonzero,self.any_poison(tuple(padding)))
            bits[end-partial:end] = [self.add_poison(part,poison) for part in bits[end-partial:end]]
        lanes = []
        for start in range(0,end,width):
            lane = bits[start:start+width]
            lanes.append(self.raw_byte_value(tuple(self.bit_cell(tuple(lane[i:i+8]))
                                                   for i in range(0,width,8))))
        return tuple(self.endian_order(lanes))

    def unpack_bit_fields(self, cells, width, count, active):
        c = self.c
        cells = self.endian_order(cells)
        bits = tuple(part for cell in cells for part in self.byte_parts(cell))
        unpacked = []
        for start in range(0,width*count,width):
            end = start+width
            parts = bits[start:end]
            poison = self.any_poison(parts)
            if not self.virtual_pointers:
                tagged = (self.any_pointer_byte(parts) if self.byte_types else
                          c.nonzero(Value(tuple(cell.provenance.valid for cell in cells[start//8:(end+7)//8]
                                                if cell.provenance is not None))))
                if tagged!=0: self.flag('trap.pointer_as_integer',c.AND(tagged,c.NOT(poison)),active)
            unpacked.append(Scalar(Value(tuple(part.value.bits[0] for part in parts)),poison,
                                   origins=self.value_origins(parts)))
        return tuple(self.endian_order(unpacked))

    def pack(self, data, typ):
        c = self.c
        size = self.store_size(typ)
        width = byte_width(typ)
        if width:
            if width%8: return self.pack_raw_bits((data,),size)
            return list(self.endian_order(self.raw_cells(data)))
        if typ.is_pointer:
            self.pointer_memory_used = True
            if self.virtual_pointers:
                address = self.pointer_address(data)
                origins = self.value_origins(data)
                keep_pointer = self.byte_types or self.relative_runtime_vtables and self.exception_message_runtime_used
                return [Scalar(Value(address.bits[i*8:(i+1)*8]),data.poison,
                               PointerByte(data,c.const(i,3)) if keep_pointer else None,origins)
                        for i in self.endian_order(range(size))]
            # Pointer bytes are opaque payloads: provenance carries the actual
            # allocation and offset. Scalar reinterpretation is diagnosed.
            nonnull = c.OR(c.nonzero(data.object),c.nonzero(data.offset))
            bits = c.mux(nonnull,c.const(1,self.pointer_width),c.const(self.null_pointer_bits,self.pointer_width)).bits
            return [Scalar(Value(bits[i*8:(i+1)*8]),data.poison,
                           PointerByte(data,c.const(i,3))) for i in self.endian_order(range(size))]
        if typ.is_vector:
            element = self.vector_elements(typ)[0]
            if byte_width(element)%8: return self.pack_raw_bits(data,size)
            if not element.is_pointer and bit_width(element)%8:
                return self.pack_bit_fields(data,size)
            return [cell for lane in data for cell in self.pack(lane,element)]
        if typ.is_struct or typ.is_array:
            out = [None]*size
            elements = self.aggregate_elements(typ)
            for i,(element,t) in enumerate(zip(data,elements)):
                offset = self.element_offset(typ,i) if typ.is_struct else self.abi_size(t)*i
                packed = self.pack(element,t)
                out[offset:offset+len(packed)] = packed
            return out
        width = bit_width(typ)
        bits = data.value.bits+(0,)*(size*8-width)
        return [Scalar(Value(bits[i*8:(i+1)*8]),data.poison,origins=data.origins)
                for i in self.endian_order(range(size))]

    def unpack(self, cells, typ, active=1):
        c = self.c
        width = byte_width(typ)
        if width:
            if width%8: return self.unpack_raw_bits(cells,width,1)[0]
            return self.raw_byte_value(tuple(self.endian_order(cells)))
        if typ.is_vector:
            self.validate_memory_type(typ)
            lanes = self.vector_elements(typ)
            element = lanes[0]
            width = self.pointer_width if element.is_pointer else bit_width(element)
            if width%8:
                if byte_width(element): return self.unpack_raw_bits(cells,width,len(lanes))
                return self.unpack_bit_fields(cells,width,len(lanes),active)
            stride = self.store_size(element)
            return tuple(self.unpack(cells[i*stride:(i+1)*stride],element,active) for i in range(len(lanes)))
        if typ.is_struct or typ.is_array:
            elements = self.aggregate_elements(typ)
            out = []
            for i,t in enumerate(elements):
                offset = self.element_offset(typ,i) if typ.is_struct else self.abi_size(t)*i
                out.append(self.unpack(cells[offset:offset+self.store_size(t)],t,active))
            return tuple(out)
        if any(cell.byte_parts for cell in cells):
            if not typ.is_pointer: return self.unpack_bit_fields(cells,bit_width(typ),1,active)[0]
            if self.byte_types:
                self.pointer_memory_used = True
                return self.pointer_from_byte_parts(cells,typ,active,typed_load=True)
        cells = self.endian_order(cells)
        bits = Value(tuple(bit for cell in cells for bit in cell.value.bits))
        poison = self.any_poison(tuple(cells))
        if self.virtual_pointers:
            origins = self.merge_origins(*(cell.origins for cell in cells))
            if typ.is_pointer:
                self.pointer_memory_used = True
                tags = [cell.provenance for cell in cells]
                first = tags[0]
                # An intact store already has the selected allocation and
                # offset. Byte edits fall back to decoding the address bits.
                if first is not None and all(
                        tag is not None and tag.valid==1 and c.known(tag.lane)==i and
                        tag.pointer.object==first.pointer.object and tag.pointer.offset==first.pointer.offset
                        for i,tag in enumerate(tags)):
                    return Pointer(first.pointer.object,first.pointer.offset,poison,origins)
                return self.pointer_cast(Scalar(bits,poison,origins=origins),typ)
            return Scalar(Value(bits.bits[:bit_width(typ)]),poison,origins=origins)
        any_tag = 0
        for cell in cells:
            if cell.provenance is not None: any_tag = c.OR(any_tag,cell.provenance.valid)
        if typ.is_pointer:
            self.pointer_memory_used = True
            pointer,complete = self.match_pointer_bytes(cells)
            # Untagged bytes can represent null. Partial tagged writes still
            # need complete provenance even when the payload matches null.
            null = c.AND(c.NOT(any_tag),c.eq(bits,c.const(self.null_pointer_bits,self.pointer_width)))
            invalid = c.AND(c.NOT(c.OR(complete,null)),c.NOT(poison))
            self.flag('trap.pointer_representation',invalid,active)
            return Pointer(c.mux(complete,pointer.object,c.const(0,32)),
                           c.mux(complete,pointer.offset,c.const(0,64)),poison)
        if any_tag!=0: self.flag('trap.pointer_as_integer',c.AND(any_tag,c.NOT(poison)),active)
        return Scalar(Value(bits.bits[:bit_width(typ)]),poison)

    def same_pointer_origins(self, left, right):
        left,right = self.pointer_origins(left),self.pointer_origins(right)
        if left==right: return 1
        self.lowered += 2*len(left)*len(right)
        if self.lowered>self.limits.max_lowered_instructions: raise ResourceLimit('max_lowered_instructions exceeded')
        c = self.c
        same = 1
        for origins,other in ((left,right),(right,left)):
            for origin in origins:
                found = 0
                for candidate in other:
                    matching = c.AND(candidate.valid,c.eq(origin.object,candidate.object))
                    found = c.OR(found,matching)
                same = c.AND(same,c.OR(c.NOT(origin.valid),found))
        return same

    def match_pointer_bytes(self, cells, *, match_origins=False):
        c = self.c
        empty = PointerByte(Pointer(c.const(0,32),c.const(0,64)),c.const(0,3),0)
        tags = []
        for i,cell in enumerate(cells):
            if self.byte_types and cell.byte_parts:
                tags.extend((part.provenance or empty,i,j) for j,part in enumerate(cell.byte_parts))
            else:
                tags.append((cell.provenance or empty,i,None))
        pointer = tags[0][0].pointer
        complete = 1
        for tag,i,bit in tags:
            complete = c.AND(complete,tag.valid)
            complete = c.AND(complete,c.eq(tag.lane,c.const(i,3)))
            if bit is not None:
                complete = c.AND(complete,0 if tag.bit is None else c.eq(tag.bit,c.const(bit,3)))
            complete = c.AND(complete,c.eq(tag.pointer.object,pointer.object))
            complete = c.AND(complete,c.eq(tag.pointer.offset,pointer.offset))
            if match_origins and complete!=0 and tag.pointer.origins!=pointer.origins:
                complete = c.AND(complete,self.same_pointer_origins(pointer,tag.pointer))
        return pointer,complete

    def gep(self, inst, args):
        return self.gep_values(rhs_text(inst),args,inst.type)

    def vector_gep_stride(self, typ):
        self.validate_memory_type(typ)
        element = self.vector_elements(typ)[0]
        if not element.is_pointer and bit_width(element)%8:
            raise LLVMError('vector element GEP requires byte-aligned lanes')
        stride = self.store_size(element)
        # LLVM 20 InstCombine can misfold an indexed vector load if scalar
        # allocation padding differs from the packed lane stride. Preserve the
        # source graph instead of feeding this case to the optional pipeline.
        if stride!=self.abi_size(element): self.overaligned_vector_gep = True
        return stride

    def gep_values(self, text, args, typ):
        if typ.is_vector:
            return tuple(self.gep_text(text,[arg[i] if isinstance(arg,tuple) else arg for arg in args])
                         for i in range(len(self.vector_elements(typ))))
        return self.gep_text(text,args)

    def gep_text(self, text, args):
        c = self.c
        prefix = GEP_PREFIX.match(text)
        flags = set(prefix[1].split())
        inbounds = 'inbounds' in flags
        nuw,nusw = 'nuw' in flags,inbounds or 'nusw' in flags
        standalone = not inbounds and (nuw or nusw)
        width = self.pointer_index_width
        narrow = width<64
        use_address = standalone or narrow
        typ = self.typed_source(split_top(text[prefix.end():])[0])
        self.zero(typ)
        pointer = args[0]
        facts = self.pointer_facts(pointer)
        offset = pointer.offset
        if standalone: self.standalone_gep_flags_used = True
        if use_address:
            representation = self.pointer_address(pointer)
            address = self.resize(representation,width)
            accumulated = c.const(0,width)
        poison = pointer.poison
        def valid_offset(offset):
            valid = 0
            for identity,size in self.object_sizes.items():
                valid = c.OR(valid,c.AND(c.eq(pointer.object,c.const(identity,32)),
                                        c.NOT(c.lt(self.object_extent(identity),offset))))
            return c.OR(valid,c.AND(c.eq(pointer.object,c.const(0,32)),c.eq(offset,c.const(0,64))))
        inbounds_bad = c.NOT(valid_offset(offset)) if inbounds else 0
        all_zero = 1
        for i,index in enumerate(args[1:]):
            poison = c.OR(poison,index.poison)
            all_zero = c.AND(all_zero,c.NOT(c.nonzero(index.value)))
            if i and typ.is_struct:
                known = c.known(index.value)
                if known is None or known >= len(list(typ.elements)): raise LLVMError('nonconstant structure index')
                step = c.const(self.element_offset(typ,known),width)
                typ = list(typ.elements)[known]
            else:
                vector_index = bool(i and typ.is_vector)
                if i:
                    if not typ.is_array and not typ.is_vector: raise LLVMError('GEP index into non-aggregate type')
                    if vector_index: vector_stride = self.vector_gep_stride(typ)
                    typ = list(typ.elements)[0]
                # Vector lanes are tightly packed. Arrays and the initial
                # object index retain allocation strides, including padding.
                scale = vector_stride if vector_index else self.abi_size(typ)
                # LLVM truncates to the pointer index width before scaling.
                # Inbounds requires that truncation to preserve the signed
                # value; nuw also requires preserving the unsigned value.
                # Check these independently of overflow in the scaled offset.
                resized = self.resize(index.value,width,True)
                if index.value.width>width:
                    if nusw:
                        signed_truncation = c.NOT(c.eq(index.value,self.resize(resized,index.value.width,True)))
                        if inbounds: inbounds_bad = c.OR(inbounds_bad,signed_truncation)
                        else: poison = c.OR(poison,signed_truncation)
                    if nuw: poison = c.OR(poison,c.NOT(c.eq(index.value,self.resize(resized,index.value.width))))
                if use_address:
                    step = c.mul(resized,c.const(scale,width))
                    if scale>1:
                        # Check the constant product's range without emitting
                        # a second multiplier for discarded high bits.
                        if nuw:
                            last = c.const(((1<<width)-1)//scale,width)
                            poison = c.OR(poison,c.lt(last,resized))
                        if nusw:
                            first = c.const(-((1<<(width-1))//scale),width)
                            last = c.const(self.max_index_extent//scale,width)
                            poison = c.OR(poison,c.OR(c.lt(resized,first,True),c.lt(last,resized,True)))
                else:
                    wide = c.mul(self.resize(resized,128,True),c.const(scale,128))
                    step = Value(wide.bits[:64])
                    if inbounds: inbounds_bad = c.OR(inbounds_bad,c.NOT(c.eq(wide,self.resize(step,128,True))))
            if use_address:
                if nuw or nusw:
                    total_sum = c.add(self.resize(accumulated,width+1),self.resize(step,width+1))
                    address_sum = c.add(self.resize(address,width+1),self.resize(step,width+1))
                    if nuw: poison = c.OR(poison,c.OR(total_sum.bits[-1],address_sum.bits[-1]))
                    if nusw:
                        sign = accumulated.bits[-1]
                        same_sign = c.NOT(c.XOR(sign,step.bits[-1]))
                        signed_wrap = c.AND(same_sign,c.XOR(sign,total_sum.bits[-2]))
                        # Adding a signed offset to an unsigned address wraps
                        # when the carry disagrees with the offset's sign.
                        address_wrap = c.XOR(address_sum.bits[-1],step.bits[-1])
                        poison = c.OR(poison,c.OR(signed_wrap,address_wrap))
                    accumulated = self.resize(total_sum,width)
                    address = self.resize(address_sum,width)
                else:
                    address = c.add(address,step)
                if narrow:
                    full_address = Value(address.bits+representation.bits[width:])
                    offset = c.add(full_address,self.pointer_base(pointer.object),True)
                else:
                    offset = c.add(offset,step)
            else:
                summed = c.add(self.resize(offset,65,True),self.resize(step,65,True))
                # Within a finite inbounds object, nuw excludes negative
                # steps. Signed products and object bounds exclude other wraps.
                if nuw: poison = c.OR(poison,step.bits[-1])
                offset = Value(summed.bits[:64])
            known_step = c.known(step)
            if facts is not None:
                if known_step is None: facts = None
                elif narrow:
                    mask = (1<<width)-1
                    updated = []
                    for identity,before in facts:
                        base = c.known(self.pointer_base(c.const(identity,32)))
                        previous = (base+before)&mask
                        change = ((previous+known_step)&mask)-previous
                        updated.append((identity,(before+change)&((1<<64)-1)))
                    facts = frozenset(updated)
                else:
                    facts = frozenset((identity,(before+known_step)&((1<<64)-1)) for identity,before in facts)
            if inbounds:
                if not narrow: inbounds_bad = c.OR(inbounds_bad,c.XOR(summed.bits[64],summed.bits[63]))
                inbounds_bad = c.OR(inbounds_bad,c.NOT(valid_offset(offset)))
        # An all-zero GEP is inbounds even for a non-allocated base address.
        if inbounds: poison = c.OR(poison,c.AND(c.NOT(all_zero),inbounds_bad))
        result = Pointer(pointer.object,offset,poison,pointer.origins)
        if facts is not None: self.record_pointer_facts(result,facts)
        return result

    def call_function(self, function, args, active, depth, *, call_contracts=('', ()), variadic_types=()):
        name = self.symbol_key(function)
        if function.name.startswith('llvm.'): return self.intrinsic(function.name,args,active)
        if function.is_declaration:
            if name in CHECKED_MEMORY: return self.checked_memory(function,args,active)
            if name in CHECKED_STRINGS: return self.checked_string(function,args,active)
            if name in BYTE_LIBRARY: return self.byte_library(function,args,active)
            if name in C_ROUNDING_LIBRARY: return self.c_rounding_library(function,args,active)
            if name in C_FP_STATUS_LIBRARY: return self.c_fp_status_library(function,args,active)
            if name in C_FP_ENVIRONMENT_LIBRARY: return self.c_fp_environment_library(function,args,active)
            if name=='_ZSt11_Hash_bytesPKvmm': return self.hash_bytes(function,args,active)
            if name in GUARD_LIBRARY: return self.guard_library(function,args,active)
            if name in HEAP_LIBRARY: return self.heap_library(function,args,active)
            if name in CXX_HEAP: return self.cxx_heap(function,args,active)
            if name in CXX_PLACEMENT: return self.cxx_placement(function,args,active)
            if name in GNU_STRING_LIBRARY:
                args = [self.call_argument(value,' '.join(a.decode() for a in parameter.attributes),active)
                        for value,parameter in zip(args,function.arguments)]
                if name==GNU_STRING_CREATE:
                    result = self.gnu_string_create(args,active)
                else:
                    poison = self.any_poison(tuple(args))
                    self.flag('trap.undefined_behavior',poison,active)
                    live = self.c.AND(active,self.c.NOT(poison))
                    if name in GNU_STRING_DESTRUCTORS:
                        result = self.gnu_string_destroy(args[0],live)
                    else:
                        result = self.gnu_cow_string_call(name,args,live)
                header = self.function_header(function)
                return self.call_argument(result,header[:callee_span(header)[0]],self.normal(active))
            if name=='__dynamic_cast': return self.cxx_dynamic_cast(function,args,active)
            if name=='_ZSt9terminatev': return self.terminate_exception(active)
            if name in EH_STANDARD_METHODS:
                args = [self.call_argument(value,' '.join(a.decode() for a in parameter.attributes),active)
                        for value,parameter in zip(args,function.arguments)]
                result = self.standard_exception_method(name,args,active)
                header = self.function_header(function)
                return self.call_argument(result,header[:callee_span(header)[0]],active)
            if name in DESTRUCTOR_LIBRARY: return self.destructor_library(function,args,active,depth)
            if name in TERMINATION_LIBRARY: return self.terminate(name,active)
        return self.invoke(function,args,active,depth,call_contracts=call_contracts,variadic_types=variadic_types)

    def sysv_argument_class(self, typ):
        spelling = str(typ)
        if spelling=='ptr': return 'gp',8,8
        if re.fullmatch(r'i[0-9]+',spelling):
            slot = 16 if integer_width(typ)>64 else 8
            return 'gp',slot,slot
        if spelling in FLOAT_BIT_WIDTHS: return 'sse',16,8
        if typ.is_vector:
            self.validate_memory_type(typ)
            if typ.element_count==1:
                return self.sysv_argument_class(self.vector_elements(typ)[0])
            size = self.store_size(typ)
            if size in (8,16): return 'sse',16,size
            # LLVM 20 places legal 256- and 512-bit vectors on the stack of
            # variadic functions, even when they are named parameters.
            if size in (32,64): return 'stack',size,size
        raise LLVMError(f'unsupported x86-64 System V variadic ABI argument type: {typ}')

    def sysv_argument_area(self, function, args, variadic_types, parameters, active, owned):
        """Lay out the unnamed arguments in the two SysV va_list backing areas."""
        c = self.c
        _,fixed_types,_,_,fixed_abi = self.function_signature(function)
        abi = fixed_abi+tuple(map(abi_attribute,parameters[len(fixed_types):]))
        offsets = {'gp':0,'sse':SYSV_GP_LIMIT}
        limits = {'gp':SYSV_GP_LIMIT,'sse':SYSV_SSE_LIMIT}
        stack_size = register_size = 0
        initial = None
        stores = []
        for index,(typ,value,attribute) in enumerate(zip(fixed_types+variadic_types,args,abi)):
            unnamed = index>=len(fixed_types)
            if index==len(fixed_types):
                initial = offsets['gp'],offsets['sse'],stack_size
            byval = attribute and attribute[0]=='byval'
            if byval:
                typ = self.abi_type(attribute)
                alignment = max(8,attribute[2] or self.abi_alignment(typ))
                on_stack = True
            else:
                bank,slot,alignment = self.sysv_argument_class(typ)
                on_stack = bank=='stack' or offsets[bank]+slot>limits[bank]
            if on_stack:
                offset = (stack_size+alignment-1)&-alignment
                size = self.abi_size(typ)
                stack_size = offset+((size+7)&-8)
            else:
                offset = offsets[bank]
                offsets[bank] += slot
                if unnamed: register_size = max(register_size,offset+slot)
            if unnamed: stores.append((on_stack,offset,typ,value,byval))

        gp,sse,overflow_offset = initial if initial is not None else (offsets['gp'],offsets['sse'],stack_size)
        registers = self.allocate_bytes(max(1,register_size),active)
        overflow = self.allocate_bytes(max(1,stack_size),active)
        owned.extend(c.known(area.object) for area in (registers,overflow))
        for on_stack,offset,typ,value,byval in stores:
            area = overflow if on_stack else registers
            destination = Pointer(area.object,c.const(offset,64))
            if byval:
                size = Scalar(c.const(self.abi_size(typ),64))
                self.memory_intrinsic('llvm.memcpy.p0.p0.i64',[destination,value,size,Scalar(c.const(0,1))],active)
            else:
                self.memory_access(destination,typ,active,value)
        return (Scalar(c.const(gp,32)),Scalar(c.const(sse,32)),
                Pointer(overflow.object,c.const(overflow_offset,64)),registers)

    def record_va_list_intrinsic(self, name, args, active, layout, *, alignment=8):
        c = self.c
        storage_type = self.typed_source(layout)
        if name=='llvm.va_start.p0':
            fields = self.variadic_frames[self.variadic_frame_stack[-1]]
            return self.memory_access(args[0],storage_type,active,fields,alignment=alignment)
        if name=='llvm.va_copy.p0':
            size = Scalar(c.const(self.store_size(storage_type),64))
            return self.memory_intrinsic('llvm.memmove.p0.p0.i64',[*args,size,Scalar(c.const(0,1))],active)
        return ()  # These ABI cursors need no cleanup before destroying the frame.

    def sysv_va_arg(self, pointer, typ, active):
        c = self.c
        storage_type = self.typed_source(SYSV_VA_LIST_TYPE)
        gp,sse,overflow,registers = self.memory_access(pointer,storage_type,active,alignment=8)
        bank,slot,alignment = self.sysv_argument_class(typ)
        stack_offset = c.bitwise('and',c.add(overflow.offset,c.const(alignment-1,64)),c.const(-alignment,64))
        stack_arg = Pointer(overflow.object,stack_offset,overflow.poison,overflow.origins)
        size = (self.abi_size(typ)+7)&-8
        next_offset = c.add(stack_offset,c.const(size,64))
        next_stack = Pointer(overflow.object,next_offset,overflow.poison,overflow.origins)
        if bank=='stack':
            result = self.memory_access(stack_arg,typ,active,alignment=alignment)
            self.memory_access(pointer,storage_type,active,(gp,sse,next_stack,registers),alignment=8)
            return result
        cursor,limit = (gp,SYSV_GP_LIMIT) if bank=='gp' else (sse,SYSV_SSE_LIMIT)
        self.flag('trap.undefined_behavior',cursor.poison,active)
        in_registers = c.NOT(c.lt(c.const(limit-slot,32),cursor.value))
        reg_offset = c.add(registers.offset,self.resize(cursor.value,64))
        register_arg = Pointer(registers.object,reg_offset,registers.poison,registers.origins)
        result = self.memory_access(self.mux(in_registers,register_arg,stack_arg),typ,active)
        advanced = Scalar(c.add_if(cursor.value,c.const(slot,32),in_registers),cursor.poison)
        overflow = self.mux(in_registers,overflow,next_stack)
        fields = (advanced,sse,overflow,registers) if bank=='gp' else (gp,advanced,overflow,registers)
        self.memory_access(pointer,storage_type,active,fields,alignment=8)
        return result

    def ppc32_float_uses_gpr(self, function):
        features = self.target_features(function)
        if self.ppc_soft_float(function) or '+spe' in features: return True
        if '-spe' in features: return False
        return self.ppc32_spe or bool(re.search(r'"target-cpu"="e500(?:v2)?"',
                                               self.function_attributes.get(function,'')))

    def ppc32_argument_layout(self, typ, function):
        """Return the register bank, stack size, and stack alignment."""
        spelling = str(typ)
        if spelling in ('ptr','half'): return 'gp',4,4
        if re.fullmatch(r'i[0-9]+',spelling):
            size = (integer_width(typ)+31)//32*4
            return 'gp',size,4 if size==4 else 8
        if spelling in ('float','double'):
            size = self.store_size(typ)
            return ('gp' if self.ppc32_float_uses_gpr(function) else 'fp'),size,size
        if typ.is_vector:
            features = self.target_features(function)
            element = str(self.vector_elements(typ)[0])
            standard = self.store_size(typ)==16 and element in ('i8','i16','i32','float')
            vsx = self.store_size(typ)==16 and element in ('i64','double') and '+vsx' in features
            if (standard or vsx or spelling=='<2 x i32>') and (
                    '+altivec' in features or '+vsx' in features) and not self.ppc32_float_uses_gpr(function):
                return 'vector',16,16
        raise LLVMError(f'unsupported PowerPC32 variadic ABI argument type: {typ}')

    def ppc32_va_arg_layout(self, typ, function):
        carrier = self.typed_source('ptr') if typ.is_struct or typ.is_array else typ
        return carrier,*self.ppc32_argument_layout(carrier,function)

    def ppc32_indirect_result(self, function, typ):
        counts = dict.fromkeys(PPC32_REGISTER_LIMITS,0)
        pending = [typ]
        while pending:
            part = pending.pop()
            if part.is_struct or part.is_array:
                pending.extend(self.aggregate_elements(part))
            elif str(part)!='void':
                bank,size,_ = self.ppc32_argument_layout(part,function)
                counts[bank] += size//4 if bank=='gp' else 1
                # All three result banks have eight entries. The vector
                # argument bank has four additional entries.
                if counts[bank]>8: return True
        return False

    def ppc32_float_register_bits(self, data, width):
        # The saved FPR has double precision even when the argument is a
        # float. Preserve NaN sign and payload across the format change.
        c = self.c
        if width==64:
            value = self.widen_float(data.value,width)
            fraction = (0,)*29+data.value.bits[:23]
            exponent = (1,)*11
        else:
            value = self.narrow_float(data,width).value
            fraction = data.value.bits[29:52]
            fraction = (c.OR(fraction[0],c.NOT(c.nonzero(Value(fraction)))),)+fraction[1:]
            exponent = (1,)*8
        nan = self.floating_is_nan(Value(data.value.bits[:-1]))
        special = Value(fraction+exponent+data.value.bits[-1:])
        return Scalar(c.mux(nan,special,value),data.poison,origins=data.origins)

    def ppc32_argument_area(self, function, args, variadic_types, parameters, active, owned):
        c = self.c
        result,fixed_types,_,_,_ = self.function_signature(function)
        fixed_count = len(fixed_types)
        counts = {'gp':int(self.ppc32_indirect_result(function,result)), 'fp':0, 'vector':0}
        # Overflow arguments begin after the eight-byte linkage area. Keep
        # its phase relative to the incoming 16-byte-aligned stack pointer.
        stack_size,register_size = 8,0
        initial = None
        stores = []
        word_type = self.typed_source('i32')
        for index,(typ,value) in enumerate(zip(fixed_types+variadic_types,args)):
            unnamed = index>=fixed_count
            if index==fixed_count:
                initial = counts['gp'],counts['fp'],stack_size
            bank,size,alignment = self.ppc32_argument_layout(typ,function)
            pieces = size//4 if bank=='gp' else 1
            first = counts[bank]
            if bank=='gp' and pieces>1:
                first = (first+1)&-2
            in_registers = 0 if unnamed and bank=='vector' else min(pieces,PPC32_REGISTER_LIMITS[bank]-first)
            counts[bank] = first+in_registers
            stack_offset = stack_size
            if in_registers<pieces:
                stack_alignment = 4 if in_registers else alignment
                stack_offset = (stack_size+stack_alignment-1)&-stack_alignment
                stack_size = stack_offset+size-4*in_registers
            if not unnamed: continue

            parameter = parameters[index]
            attribute = abi_attribute(parameter)
            if attribute and attribute.kind=='byval':
                value = self.byval_copy(value,self.abi_type(attribute),active,self.frames[-2])
            if bank=='gp' and (pieces>1 or re.fullmatch(r'i[0-9]+',str(typ))):
                signed = bool(re.search(r'\bsignext\b',syntax_text(parameter)))
                bits = self.resize(value.value,size*8,signed)
                words = self.endian_order(tuple(Value(bits.bits[i:i+32]) for i in range(0,bits.width,32)))
                values = [(word_type,Scalar(word,value.poison,origins=value.origins)) for word in words]
            elif bank=='fp' and str(typ)=='float' and in_registers:
                values = [(self.typed_source('double'),self.ppc32_float_register_bits(value,64))]
            else:
                values = [(typ,value)]
            for piece,(stored,data) in enumerate(values):
                on_stack = piece>=in_registers
                if on_stack:
                    offset = stack_offset+4*(piece-in_registers)
                else:
                    stride = 4 if bank=='gp' else 8
                    offset = (0 if bank=='gp' else 32)+stride*(first+piece)
                    register_size = max(register_size,offset+stride)
                if bank=='gp':
                    offset += self.big_endian_slot_padding(stored,4)
                stores.append((on_stack,offset,stored,data))

        gp,fp,stack_start = initial if initial is not None else (counts['gp'],counts['fp'],stack_size)
        registers = self.allocate_bytes(max(1,register_size),active)
        overflow = self.allocate_bytes(stack_size,active)
        owned.extend(c.known(area.object) for area in (registers,overflow))
        for on_stack,offset,typ,value in stores:
            area = overflow if on_stack else registers
            self.memory_access(Pointer(area.object,c.const(offset,64)),typ,active,value)
        return (Scalar(c.const(gp,8)),Scalar(c.const(fp,8)),Scalar(c.const(0,16)),
                Pointer(overflow.object,c.const(stack_start,64)),registers)

    def ppc32_va_slot(self, registers, overflow, count, typ, bank, size, alignment, active):
        c = self.c
        stack_slot,next_stack = self.stack_slot_pointers(overflow,size,alignment)
        if bank=='vector':
            return self.memory_access(stack_slot,typ,active),count,next_stack
        self.flag('trap.undefined_behavior',count.poison,active)
        limit = c.const(PPC32_REGISTER_LIMITS[bank],8)
        in_registers = c.lt(count.value,limit)
        shift = 2 if bank=='gp' else 3
        padding = self.big_endian_slot_padding(typ,4) if bank=='gp' else 0
        displacement = Value((0,)*shift+count.value.bits+(0,)*(56-shift))
        base = padding if bank=='gp' else 32
        address = c.add(registers.offset,c.add(displacement,c.const(base,64)))
        register = Pointer(registers.object,address,registers.poison,registers.origins)
        stack_slot = Pointer(stack_slot.object,c.add(stack_slot.offset,c.const(padding,64)),
                             stack_slot.poison,stack_slot.origins)
        if bank=='fp' and str(typ)=='float':
            saved = self.memory_access(register,self.typed_source('double'),c.AND(active,in_registers))
            spilled = self.memory_access(stack_slot,typ,c.AND(active,c.NOT(in_registers)))
            value = self.mux(in_registers,self.ppc32_float_register_bits(saved,32),spilled)
        else:
            value = self.memory_access(self.mux(in_registers,register,stack_slot),typ,active)
        advanced = c.mux(in_registers,c.add(count.value,c.const(1,8)),limit)
        return value,Scalar(advanced,count.poison),self.mux(in_registers,overflow,next_stack)

    def ppc32_va_arg(self, pointer, typ, active, function):
        c = self.c
        record = self.typed_source(PPC32_VA_LIST_TYPE)
        gp,fp,reserved,overflow,registers = self.memory_access(pointer,record,active,alignment=4)
        carrier,bank,size,alignment = self.ppc32_va_arg_layout(typ,function)
        count = fp if bank=='fp' else gp
        if bank=='gp' and size>4:
            even = c.bitwise('and',c.add(count.value,c.const(1,8)),c.const(-2,8))
            count = Scalar(even,count.poison)
            parts = []
            for index in range(size//4):
                word,count,overflow = self.ppc32_va_slot(registers,overflow,count,self.typed_source('i32'),
                                                        bank,4,8 if index==0 else 4,active)
                parts.append(word)
            bits = tuple(bit for word in self.endian_order(parts) for bit in word.value.bits)
            origins = self.merge_origins(*(word.origins for word in parts))
            result = Scalar(Value(bits[:bit_width(carrier)]),self.any_poison(tuple(parts)),origins=origins)
        else:
            result,count,overflow = self.ppc32_va_slot(registers,overflow,count,carrier,bank,size,alignment,active)
        gp,fp = (gp,count) if bank=='fp' else (count,fp)
        self.memory_access(pointer,record,active,(gp,fp,reserved,overflow,registers),alignment=4)
        return result if carrier==typ else self.memory_access(result,typ,active)

    def systemz_soft_float(self, function):
        return ('+soft-float' in self.target_features(function) or
                '"use-soft-float"="true"' in self.function_attributes.get(function,''))

    def systemz_vector_abi(self, function):
        features = self.target_features(function)
        if '-vector' in features or self.systemz_soft_float(function): return False
        if '+vector' in features: return True
        return bool(re.search(r'"target-cpu"="(?:z1[3-9]|arch1[1-9])"',self.function_attributes.get(function,'')))

    def systemz_vector_slot(self, typ):
        size = self.store_size(typ)
        if size<=16: return 8 if size<=8 else 16
        # LLVM splits these wide vectors into full 16-byte register pieces.
        element = self.vector_elements(typ)[0]
        if size&(size-1)==0 and str(element) in ('i8','i16','i32','i64','float','double'):
            return size
        return None

    def systemz_argument_layout(self, typ, function):
        """Return the register bank, slot size, and any indirect payload type."""
        spelling = str(typ)
        if spelling=='ptr': return 'gp',8,None
        if re.fullmatch(r'i[0-9]+',spelling):
            indirect = self.typed_source('i128') if integer_width(typ)>64 else None
            return 'gp',8,indirect
        if spelling in FLOAT_BIT_WIDTHS:
            return ('gp' if self.systemz_soft_float(function) else 'fp'),8,None
        if typ.is_vector:
            if not self.systemz_vector_abi(function):
                raise LLVMError('SystemZ vector argument carriers require the vector ABI')
            if slot := self.systemz_vector_slot(typ):
                return 'vector',slot,None
        raise LLVMError(f'unsupported SystemZ variadic ABI argument type: {typ}')

    def systemz_va_arg_layout(self, typ, function):
        if typ.is_vector:
            if self.systemz_vector_abi(function) and (slot := self.systemz_vector_slot(typ)):
                return 'vector',slot,None
            return 'gp',8,typ
        if not (typ.is_array or typ.is_struct):
            return self.systemz_argument_layout(typ,function)
        size = self.store_size(typ)
        element = typ
        while element.is_struct:
            fields = self.aggregate_elements(element)
            if len(fields)!=1: break
            element = fields[0]
        if element.is_vector and self.store_size(element)==size<=16 and self.systemz_vector_abi(function):
            return self.systemz_argument_layout(element,function)
        if typ.is_struct and size in (1,2,4,8):
            if str(element) in FLOAT_BIT_WIDTHS and not self.systemz_soft_float(function):
                return 'fp',8,None
            return 'gp',8,None
        return 'gp',8,typ

    def systemz_indirect_result(self, function, typ):
        slots = {'gp':0,'fp':0,'vector':0}
        pending = [typ]
        while pending:
            part = pending.pop()
            if part.is_array or part.is_struct:
                pending.extend(self.aggregate_elements(part))
            elif str(part)!='void':
                bank,slot,indirect = self.systemz_argument_layout(part,function)
                if indirect is not None: return True
                slots[bank] += (slot+15)//16 if bank=='vector' else 1
        return slots['gp']>4 or slots['fp']>4 or slots['vector']>8

    def systemz_argument_area(self, function, args, variadic_types, parameters, active, owned):
        c = self.c
        result,fixed_types,_,_,_ = self.function_signature(function)
        fixed_count = len(fixed_types)
        counts = {'gp':int(self.systemz_indirect_result(function,result)),'fp':0,'vector':0}
        stack_size = register_size = 0
        initial = None
        stores = []
        for index,(typ,value) in enumerate(zip(fixed_types+variadic_types,args)):
            unnamed = index>=fixed_count
            if index==fixed_count:
                initial = counts['gp'],counts['fp'],stack_size
            bank,slot,indirect = self.systemz_argument_layout(typ,function)
            if bank=='vector':
                if unnamed:
                    stores.append((True,stack_size,typ,value))
                    stack_size += slot
                else:
                    pieces = (slot+15)//16
                    in_registers = min(pieces,SYSTEMZ_REGISTER_LIMITS[bank]-counts[bank])
                    counts[bank] += in_registers
                    stack_size += slot-min(slot,16*in_registers)
                continue
            on_stack = counts[bank]>=SYSTEMZ_REGISTER_LIMITS[bank]
            if on_stack:
                offset = stack_size
                stack_size += slot
            else:
                offset = SYSTEMZ_SAVE_OFFSETS[bank]+8*counts[bank]
                counts[bank] += 1
                if unnamed: register_size = max(register_size,offset+slot)
            if not unnamed: continue

            parameter = parameters[index]
            attribute = abi_attribute(parameter)
            if attribute and attribute.kind=='byval':
                value = self.byval_copy(value,self.abi_type(attribute),active,self.frames[-2])
            elif indirect is not None:
                copy = self.allocate_bytes(self.abi_size(indirect),active)
                owned.append(c.known(copy.object))
                bits = self.resize(value.value,128,signed=bool(re.search(r'\bsignext\b',syntax_text(parameter))))
                self.memory_access(copy,indirect,active,Scalar(bits,value.poison,origins=value.origins))
                typ,value = self.typed_source('ptr'),copy
            elif bank=='gp' and re.fullmatch(r'i[0-9]+',str(typ)) and re.search(r'\bsignext\b',syntax_text(parameter)):
                typ = self.typed_source('i64')
                value = Scalar(self.resize(value.value,64,True),value.poison,origins=value.origins)
            if bank=='gp' or on_stack:
                offset += slot-self.store_size(typ)
            stores.append((on_stack,offset,typ,value))

        gp,fp,stack_start = initial if initial is not None else (counts['gp'],counts['fp'],stack_size)
        registers = self.allocate_bytes(max(1,register_size),active)
        overflow = self.allocate_bytes(max(1,stack_size),active)
        owned.extend(c.known(area.object) for area in (registers,overflow))
        for on_stack,offset,typ,value in stores:
            area = overflow if on_stack else registers
            self.memory_access(Pointer(area.object,c.const(offset,64)),typ,active,value)
        return (Scalar(c.const(gp,64)),Scalar(c.const(fp,64)),
                Pointer(overflow.object,c.const(stack_start,64)),registers)

    def systemz_va_arg(self, pointer, typ, active, function):
        c = self.c
        record = self.typed_source(SYSTEMZ_VA_LIST_TYPE)
        gp,fp,overflow,registers = self.memory_access(pointer,record,active,alignment=8)
        bank,slot,indirect = self.systemz_va_arg_layout(typ,function)
        carrier = self.typed_source('ptr') if indirect is not None else typ
        padding = 0 if bank=='vector' else slot-self.store_size(carrier)
        stack_slot,next_stack = self.stack_slot_pointers(overflow,slot,8)
        address = c.add(stack_slot.offset,c.const(padding,64))
        argument = Pointer(stack_slot.object,address,stack_slot.poison,stack_slot.origins)
        if bank!='vector':
            count = gp if bank=='gp' else fp
            self.flag('trap.undefined_behavior',count.poison,active)
            in_registers = c.lt(count.value,c.const(SYSTEMZ_REGISTER_LIMITS[bank],64))
            displacement = Value((0,0,0)+count.value.bits[:61])
            base = SYSTEMZ_SAVE_OFFSETS[bank]+(padding if bank=='gp' else 0)
            address = c.add(registers.offset,c.add(displacement,c.const(base,64)))
            register = Pointer(registers.object,address,registers.poison,registers.origins)
            argument = self.mux(in_registers,register,argument)
            advanced = Scalar(c.add_if(count.value,c.const(1,64),in_registers),count.poison)
            gp,fp = (advanced,fp) if bank=='gp' else (gp,advanced)
            next_stack = self.mux(in_registers,overflow,next_stack)
        result = self.memory_access(argument,carrier,active)
        self.memory_access(pointer,record,active,(gp,fp,next_stack,registers),alignment=8)
        if indirect is not None:
            result = self.memory_access(result,indirect,active)
            if indirect!=typ:
                result = Scalar(self.resize(result.value,integer_width(typ)),result.poison,origins=result.origins)
        return result

    def win64_argument_layout(self, typ):
        if typ.is_vector:
            self.validate_memory_type(typ)
            if typ.element_count==1:
                return self.win64_argument_layout(self.vector_elements(typ)[0])
            # LLVM's Win64 calling convention passes multi-lane vectors by reference.
            return WIN64_VA_SLOT_SIZE,True
        if typ.is_struct or typ.is_array:
            raise LLVMError(f'Windows x64 variadic argument requires an ABI-lowered type: {typ}')
        size = self.store_size(typ)
        # Raw LLVM integers wider than 64 bits occupy consecutive slots.
        return (size+WIN64_VA_SLOT_SIZE-1)&-WIN64_VA_SLOT_SIZE,False

    def win64_argument_area(self, args, types, active, owned):
        """Each unnamed argument has an eight-byte home or stack slot."""
        c = self.c
        layouts = [self.win64_argument_layout(typ) for typ in types]
        area = self.allocate_bytes(max(1,sum(size for size,_ in layouts)),active)
        owned.append(c.known(area.object))
        pointer_type = self.typed_source('ptr')
        offset = 0
        for typ,value,(size,indirect) in zip(types,args,layouts):
            slot = Pointer(area.object,c.const(offset,64))
            if indirect:
                copy = self.allocate_bytes(self.abi_size(typ),active)
                owned.append(c.known(copy.object))
                self.memory_access(copy,typ,active,value)
                typ,value = pointer_type,copy
            self.memory_access(slot,typ,active,value)
            offset += size
        return area

    def pointer_va_list_intrinsic(self, name, args, active):
        if name=='llvm.va_end.p0': return ()
        pointer_type = self.typed_source('ptr')
        alignment = min(self.pointer_size,self.abi_alignment(pointer_type))
        if name=='llvm.va_start.p0':
            cursor = self.variadic_frames[self.variadic_frame_stack[-1]]
        else:
            cursor = self.memory_access(args[1],pointer_type,active,alignment=alignment)
        return self.memory_access(args[0],pointer_type,active,cursor,alignment=alignment)

    def win64_va_arg(self, pointer, typ, active):
        c = self.c
        pointer_type = self.typed_source('ptr')
        cursor = self.memory_access(pointer,pointer_type,active,alignment=WIN64_VA_SLOT_SIZE)
        size,indirect = self.win64_argument_layout(typ)
        next_offset = c.add(cursor.offset,c.const(size,64))
        advanced = Pointer(cursor.object,next_offset,cursor.poison,cursor.origins)
        argument = cursor
        if indirect:
            argument = self.memory_access(cursor,pointer_type,active,alignment=WIN64_VA_SLOT_SIZE)
        result = self.memory_access(argument,typ,active)
        self.memory_access(pointer,pointer_type,active,advanced,alignment=WIN64_VA_SLOT_SIZE)
        return result

    def aapcs64_argument_layout(self, typ, alignment=0):
        member = next(iter(typ.elements)) if typ.is_array else typ
        count = array_length(typ) if typ.is_array else 1
        align = max(8,alignment,self.abi_alignment(typ))
        simd = str(member) in FLOAT_BIT_WIDTHS
        if member.is_vector:
            self.validate_memory_type(member)
            simd = self.store_size(member) in (8,16)
        if simd and 1<=count<=4: return 'vr',16*count,align
        if str(typ)=='ptr' or re.fullmatch(r'i[0-9]+',str(typ)):
            size = (self.store_size(typ)+7)&-8
            return 'gr',size,max(align,size)
        if typ.is_array and str(member)=='i64' and count in (1,2):
            return 'gr',8*count,align
        platform = 'Apple arm64' if self.va_list_abi=='darwin_arm64' else 'Linux AArch64'
        raise LLVMError(f'unsupported {platform} variadic ABI argument type: {typ}')

    def big_endian_slot_padding(self, typ, slot_size):
        # Big-endian scalar and SIMD carriers occupy the low bits of a slot.
        # Aggregate carriers on the stack start at the slot address.
        if self.big_endian and not (typ.is_array or typ.is_struct):
            return max(0,slot_size-self.store_size(typ))
        return 0

    def aapcs64_argument_area(self, function, args, variadic_types, parameters, active, owned):
        """Materialize the incoming argument banks and initialize the AAPCS64 cursor."""
        c = self.c
        _,fixed_types,_,_,fixed_abi = self.function_signature(function)
        attributes = [' '.join(attribute.decode() for attribute in arg.attributes) for arg in function.arguments]
        cursors = {'gr':0,'vr':0,'stack':0}
        initial = None
        stores = []
        for index,(typ,value) in enumerate(zip(fixed_types+variadic_types,args)):
            if index==len(fixed_types): initial = cursors.copy()
            fixed = index<len(fixed_types)
            abi = fixed_abi[index] if fixed else None
            if abi:
                if abi[0]=='sret': continue  # AAPCS64 passes the result address in x8.
                raise LLVMError('Linux AArch64 variadic parameters require ABI-lowered argument types')
            spelling = syntax_text(parameters[index]+(' '+attributes[index] if fixed else ''))
            alignments = AARCH64_STACK_ALIGNMENT.findall(spelling)
            bank,extent,align = self.aapcs64_argument_layout(typ,max(map(int,alignments),default=0))
            register_align = 16 if bank=='gr' and align>=16 else 8
            offset = (cursors[bank]+register_align-1)&-register_align
            limit = AAPCS64_REGISTER_LIMITS[bank]
            slot_size = 16 if bank=='vr' else extent
            if offset+extent<=limit:
                cursors[bank] = offset+extent
            else:
                cursors[bank] = limit
                bank = 'stack'
                offset = (cursors[bank]+align-1)&-align
                slot_size = (self.abi_size(typ)+7)&-8
                cursors[bank] = offset+slot_size
            if not fixed:
                if re.fullmatch(r'i[0-9]+',str(typ)) and re.search(r'\bsignext\b',spelling):
                    # LLVM promotes narrow integer carriers to at least i32.
                    bits = integer_width(typ)
                    width = max(32,1<<(bits-1).bit_length())
                    typ = self.typed_source(f'i{width}')
                    value = Scalar(self.resize(value.value,width,True),value.poison,origins=value.origins)
                stores.append((bank,offset,slot_size,typ,value))

        if initial is None: initial = cursors
        used = {bank for bank,_,_,_,_ in stores}
        tops = {bank:extent if bank in used else 0 for bank,extent in AAPCS64_REGISTER_LIMITS.items()}
        sizes = {**tops,'stack':cursors['stack']}
        areas = {bank:self.allocate_bytes(max(1,size),active) for bank,size in sizes.items()}
        owned.extend(c.known(area.object) for area in areas.values())
        for bank,offset,slot_size,typ,value in stores:
            area = areas[bank]
            if bank=='vr' and typ.is_array:
                for index,(member,element) in enumerate(zip(value,self.aggregate_elements(typ))):
                    address = offset+slot_size*index+self.big_endian_slot_padding(element,slot_size)
                    self.memory_access(Pointer(area.object,c.const(address,64)),element,active,member)
            else:
                address = offset+self.big_endian_slot_padding(typ,slot_size)
                self.memory_access(Pointer(area.object,c.const(address,64)),typ,active,value)
        return (Pointer(areas['stack'].object,c.const(initial['stack'],64)),
                *(Pointer(areas[bank].object,c.const(tops[bank],64)) for bank in ('gr','vr')),
                *(Scalar(c.const(initial[bank]-AAPCS64_REGISTER_LIMITS[bank],32)) for bank in ('gr','vr')))

    def aapcs64_va_arg(self, pointer, typ, active):
        c = self.c
        storage_type = self.typed_source(AAPCS64_VA_LIST_TYPE)
        stack,gr_top,vr_top,gr,vr = self.memory_access(pointer,storage_type,active,alignment=8)
        bank,extent,align = self.aapcs64_argument_layout(typ)
        top,cursor = (gr_top,gr) if bank=='gr' else (vr_top,vr)
        self.flag('trap.undefined_behavior',cursor.poison,active)
        old = cursor.value
        register_offset = old
        if bank=='gr' and align>=16:
            register_offset = c.bitwise('and',c.add(old,c.const(15,32)),c.const(-16,32))
        next_register = c.add(register_offset,c.const(extent,32))
        from_register = c.AND(old.bits[-1],c.NOT(c.lt(c.const(0,32),next_register,True)))
        register_address = c.add(top.offset,self.resize(register_offset,64,True))
        stack_offset = c.bitwise('and',c.add(stack.offset,c.const(align-1,64)),c.const(-align,64))
        stack_size = (self.abi_size(typ)+7)&-8
        stack_address = c.add(stack_offset,c.const(self.big_endian_slot_padding(typ,stack_size),64))
        stack_arg = Pointer(stack.object,stack_address,stack.poison,stack.origins)
        if bank=='vr' and typ.is_array:
            from_stack = self.memory_access(stack_arg,typ,c.AND(active,c.NOT(from_register)))
            from_bank = tuple(self.memory_access(
                Pointer(top.object,c.add(register_address,c.const(16*i+self.big_endian_slot_padding(element,16),64)),
                        top.poison,top.origins),element,
                c.AND(active,from_register)) for i,element in enumerate(self.aggregate_elements(typ)))
            result = self.mux(from_register,from_bank,from_stack)
        else:
            bias = self.big_endian_slot_padding(typ,16 if bank=='vr' else extent)
            register_arg = Pointer(top.object,c.add(register_address,c.const(bias,64)),top.poison,top.origins)
            result = self.memory_access(self.mux(from_register,register_arg,stack_arg),typ,active)
        advanced = Scalar(c.mux(old.bits[-1],next_register,old),cursor.poison)
        next_offset = c.add(stack_offset,c.const(stack_size,64))
        stack = self.mux(from_register,stack,Pointer(stack.object,next_offset,stack.poison,stack.origins))
        fields = (stack,gr_top,vr_top,advanced,vr) if bank=='gr' else (stack,gr_top,vr_top,gr,advanced)
        self.memory_access(pointer,storage_type,active,fields,alignment=8)
        return result

    def darwin_arm64_variadic_layout(self, typ):
        self.aapcs64_argument_layout(typ)
        size = (self.abi_size(typ)+7)&-8
        # LLVM assigns contiguous array carriers to eight-byte stack slots.
        # Scalar i128 and 128-bit vectors use sixteen-byte alignment instead.
        alignment = 8 if typ.is_array else max(8,self.abi_alignment(typ))
        return size,alignment

    def darwin_arm64_argument_area(self, function, args, variadic_types, active, owned):
        """Lay out unnamed arguments on the stack after any packed named spills."""
        c = self.c
        _,fixed_types,convention,_,fixed_abi = self.function_signature(function)
        if convention!='ccc':
            raise LLVMError('Apple arm64 variadic calls require the C calling convention')
        registers = {'gr':0,'vr':0}
        named_stack = 0
        for typ,abi,parameter in zip(fixed_types,fixed_abi,function.arguments):
            if abi and abi[0]=='sret': continue  # The result pointer uses x8.
            if abi:
                pointee = self.abi_type(abi)
                size = max(8,self.abi_size(pointee))
                alignment = max(8,abi[2] or self.abi_alignment(pointee))
            else:
                bank,extent,_ = self.aapcs64_argument_layout(typ)
                limit = AAPCS64_REGISTER_LIMITS[bank]
                if registers[bank]+extent<=limit:
                    registers[bank] += extent
                    continue
                registers[bank] = limit
                size = self.abi_size(typ)
                attributes = ' '.join(attribute.decode() for attribute in parameter.attributes)
                alignments = map(int,AARCH64_STACK_ALIGNMENT.findall(attributes))
                alignment = min(16,max(self.abi_alignment(typ),max(alignments,default=0)))
            named_stack = ((named_stack+alignment-1)&-alignment)+size

        initial = (named_stack+7)&-8
        # Reserve only the unnamed stack span while preserving its alignment
        # relative to the incoming stack pointer.
        base = initial&-16
        cursor = initial-base
        stores = []
        for typ,value in zip(variadic_types,args[len(fixed_types):]):
            size,alignment = self.darwin_arm64_variadic_layout(typ)
            cursor = (cursor+alignment-1)&-alignment
            if str(typ) in ('half','float'):
                value = self.floating_convert(value,('ieee','ieee'),result_width=64)
                typ = self.typed_source('double')
            stores.append((cursor,typ,value))
            cursor += size
        area = self.allocate_bytes(max(1,cursor),active)
        owned.append(c.known(area.object))
        for offset,typ,value in stores:
            self.memory_access(Pointer(area.object,c.const(offset,64)),typ,active,value)
        return Pointer(area.object,c.const(initial-base,64))

    def darwin_arm64_va_arg(self, pointer, typ, active):
        size,alignment = self.darwin_arm64_variadic_layout(typ)
        if str(typ) in ('half','float'):
            wide = self.stack_va_arg(pointer,self.typed_source('double'),active,size,alignment)
            return self.floating_convert(wide,('ieee','ieee'),result_width=bit_width(typ))
        return self.stack_va_arg(pointer,typ,active,size,alignment)

    def target_features(self, function):
        features = re.search(r'"target-features"="([^"]*)"',self.function_attributes.get(function,''))
        return set(features[1].split(',')) if features else set()

    def register_save_platform(self):
        return {'riscv32':'RV32','riscv64':'Linux RISC-V',
                'loongarch32':'LoongArch32','loongarch64':'LoongArch64'}[self.va_list_abi]

    def register_save_float_widths(self, function):
        features = self.target_features(function)
        abi = self.va_list_abi
        hardware = 64 if '+d' in features else 32 if '+f' in features else 0
        if abi in RISCV_VA_LIST_ABIS:
            flen = RISCV_ABI_FLOAT_WIDTHS[abi].get(self.target_abi,hardware)
            return flen, max(flen,hardware)==64

        if abi=='loongarch64':
            # LoongArch64's generic CPU enables D and F by default.
            hardware = 0 if '-f' in features else 32 if '-d' in features else 64
        if self.target_abi is not None:
            soft = self.target_abi.endswith('s')
        else:
            soft = self.loongarch_soft_float
        # LLVM uses either hard-float ABI's register bank for legal named
        # FP operands. A double becomes an integer when the ISA lacks D.
        return (0 if soft else hardware),hardware==64

    def register_save_argument_layout(self, typ):
        word = self.pointer_size
        spelling = str(typ)
        if (spelling not in ('ptr',f'[2 x i{self.pointer_width}]') and spelling not in FLOAT_BIT_WIDTHS
                and not re.fullmatch(r'i[0-9]+',spelling)):
            raise LLVMError(f'unsupported {self.register_save_platform()} variadic ABI argument type: {typ}')
        size = (self.store_size(typ)+word-1)&-word
        if word==4 and size>2*word:
            return self.typed_source('ptr'),word,word
        limit = word if self.target_abi=='ilp32e' else 2*word
        alignment = min(limit,max(word,self.abi_alignment(typ)))
        return typ,size,alignment

    def register_save_return_pieces(self, typ, native_double):
        if str(typ)=='void': return 0
        if typ.is_struct or typ.is_array:
            return sum(self.register_save_return_pieces(element,native_double) for element in self.aggregate_elements(typ))
        if typ.is_vector:
            raise LLVMError(f'{self.register_save_platform()} variadic calls require ABI-lowered vector results')
        if native_double and str(typ)=='double': return 1
        word = self.pointer_size
        return (self.store_size(typ)+word-1)//word

    def register_save_argument_area(self, function, args, variadic_types, parameters, active, owned):
        """Lay out the integer register save slots immediately below the incoming stack."""
        c = self.c
        result,fixed_types,_,_,_ = self.function_signature(function)
        word = self.pointer_size
        embedded = self.target_abi=='ilp32e'
        register_end = (6 if embedded else 8)*word
        flen,native_double = self.register_save_float_widths(function)
        fp_used = 0
        # The backend demotes results with more than two legalized pieces.
        cursor = word if self.register_save_return_pieces(result,native_double)>2 else 0
        for typ in fixed_types:
            if fp_used<8 and 0<FLOAT_BIT_WIDTHS.get(str(typ),0)<=flen:
                fp_used += 1
                continue
            _,size,alignment = self.register_save_argument_layout(typ)
            if cursor>=register_end:
                cursor = (cursor+alignment-1)&-alignment
            # Named two-slot arguments may straddle the last GPR and stack.
            cursor += size

        initial = cursor
        # Preserve the incoming stack alignment without reserving named slots.
        base = initial&-(word if embedded else 16)
        stores = []
        count = len(fixed_types)
        for typ,value,parameter in zip(variadic_types,args[count:],parameters[count:]):
            carrier,size,alignment = self.register_save_argument_layout(typ)
            if carrier!=typ:
                copy = self.allocate_bytes(self.abi_size(typ),active)
                self.frames[-2].append(c.known(copy.object))
                self.memory_access(copy,typ,active,value)
                value = copy
            elif (attribute := abi_attribute(parameter)) and c.known(value.object) not in owned:
                value = self.byval_copy(value,self.abi_type(attribute),active,self.frames[-2])
            elif ((word==4 or self.va_list_abi in LOONGARCH_VA_LIST_ABIS) and
                  re.fullmatch(r'i\d+',str(typ)) and re.search(r'\bsignext\b',syntax_text(parameter))):
                carrier = self.typed_source(f'i{size*8}')
                value = Scalar(self.resize(value.value,size*8,True),value.poison,origins=value.origins)
            # Even register pairs and aligned stack arguments use the same
            # offsets because the register save area ends at a stack boundary.
            cursor = (cursor+alignment-1)&-alignment
            stores.append((cursor-base,carrier,value))
            cursor += size
        area = self.allocate_bytes(max(1,cursor-base),active)
        owned.append(c.known(area.object))
        for offset,typ,value in stores:
            self.memory_access(Pointer(area.object,c.const(offset,64)),typ,active,value)
        return Pointer(area.object,c.const(initial-base,64))

    def aapcs32_argument_layout(self, typ, attribute=None):
        if attribute and attribute.kind=='byval':
            typ = self.abi_type(attribute)
            size = self.abi_size(typ)
            alignment = max(4,attribute.alignment or self.abi_alignment(typ))
            return max(4,(size+3)&-4),alignment

        spelling = str(typ)
        if spelling=='ptr' or spelling in ('half','float'):
            return 4,4
        if spelling=='double':
            return 8,8
        if re.fullmatch(r'i\d+',spelling):
            width = integer_width(typ)
            # LLVM splits arbitrary integer carriers into 32-bit words.
            words = (width+31)//32
            return 4*words,4 if words==1 else 8
        if typ.is_array:
            element = next(iter(typ.elements))
            if str(element) in ('i32','i64'):
                size = self.store_size(element)
                return array_length(typ)*size,size
        if typ.is_vector:
            size = self.store_size(typ)
            lane = str(self.vector_elements(typ)[0])
            if size in (8,16) and lane in ('i8','i16','i32','i64','half','float','double'):
                return size,8
        raise LLVMError(f'unsupported AAPCS32 variadic carrier: {typ}')

    def aapcs32_result_words(self, typ):
        if str(typ)=='void': return 0
        if typ.is_struct or typ.is_array:
            return sum(self.aapcs32_result_words(element) for element in self.aggregate_elements(typ))
        return self.aapcs32_argument_layout(typ)[0]//4

    def wasm_slot_layout(self, typ, abi):
        spelling = str(typ)
        if spelling in ('float','double'):
            return self.store_size(typ),max(4,self.abi_alignment(typ))
        if spelling=='ptr':
            size = self.pointer_size
        elif re.fullmatch(r'i\d+',spelling):
            width = integer_width(typ)
            # Narrow integers occupy i32 slots. Integers above i64 split into two i64s.
            size = 4 if width<=32 else 8 if width<=64 else 16
        elif (typ.is_vector and self.store_size(typ)==16 and
              str(self.vector_elements(typ)[0]) in ('i8','i16','i32','i64','float','double')):
            return 16,self.abi_alignment(typ)
        else:
            raise LLVMError(f'unsupported {abi} variadic carrier: {typ}')
        carrier = self.typed_source('i32' if size==4 else 'i64')
        return size,max(self.abi_alignment(typ),self.abi_alignment(carrier))

    def ppc64_vector_carrier(self, typ):
        return (typ.is_vector and self.store_size(typ)==16 and
                str(self.vector_elements(typ)[0]) in ('i8','i16','i32','i64','i128','float','double'))

    def ppc_soft_float(self, function):
        return ('-hard-float' in self.target_features(function) or
                '"use-soft-float"="true"' in self.function_attributes.get(function,''))

    def check_ppc64_variadic_carrier(self, typ, function):
        element = next(iter(typ.elements)) if typ.is_array else typ
        if element.is_vector:
            features = self.target_features(function)
            if '-altivec' in features or self.ppc_soft_float(function):
                raise LLVMError('PowerPC64 variadic vector carriers require Altivec')
            if str(self.vector_elements(element)[0])=='double' and '-vsx' in features:
                raise LLVMError('PowerPC64 variadic double-vector carriers require VSX')
        if typ.is_array and str(element)=='float' and self.ppc_soft_float(function):
            raise LLVMError('PowerPC64 variadic packed float carriers require hard float')

    def ppc64_argument_layout(self, typ, attribute=None):
        if attribute and attribute.kind=='byval':
            typ = self.abi_type(attribute)
            alignment = max(8,attribute.alignment or self.abi_alignment(typ))
            if alignment>16:
                raise LLVMError('PowerPC64 variadic byval requires at most sixteen-byte alignment')
            return (self.abi_size(typ)+7)&-8,alignment
        spelling = str(typ)
        if spelling in ('ptr','float','double') or re.fullmatch(r'i\d+',spelling):
            return (self.store_size(typ)+7)&-8,8
        if self.ppc64_vector_carrier(typ):
            return 16,16
        if typ.is_array:
            element = next(iter(typ.elements))
            if self.ppc64_vector_carrier(element) or str(element)=='i128':
                return array_length(typ)*16,16
            if str(element) in ('i64','float','double'):
                # Array elements pack together before the final doubleword rounding.
                return (self.store_size(typ)+7)&-8,8
        raise LLVMError(f'unsupported PowerPC64 variadic ABI argument type: {typ}')

    def ppc64_slot_padding(self, typ, size, *, inline=False):
        if self.big_endian and (inline or typ.is_struct):
            # Small by-value aggregates occupy the low bytes of a single word.
            return max(0,8-self.abi_size(typ))
        return self.big_endian_slot_padding(typ,size)

    def ppc64_indirect_result(self, function, typ):
        soft_float = self.ppc_soft_float(function)
        gprs = fprs = vectors = 0
        pending = [typ]
        while pending:
            part = pending.pop()
            if part.is_array or part.is_struct:
                pending.extend(self.aggregate_elements(part))
            elif str(part) in FLOAT_BIT_WIDTHS:
                gprs += int(soft_float)
                fprs += int(not soft_float)
            elif self.ppc64_vector_carrier(part):
                self.check_ppc64_variadic_carrier(part,function)
                vectors += 1
            elif str(part)!='void':
                size,_ = self.ppc64_argument_layout(part)
                gprs += size//8
        return gprs>4 or fprs>8 or vectors>8

    def mips_argument_layout(self, typ, abi, attribute=None):
        word = 4 if abi=='mips_o32' else 8
        if attribute and attribute.kind=='byval':
            typ = self.abi_type(attribute)
            alignment = max(word,attribute.alignment or self.abi_alignment(typ))
            if alignment>2*word:
                raise LLVMError('MIPS variadic byval alignment exceeds the ABI stack alignment')
            size = self.abi_size(typ)
            return max(word,(size+word-1)&-word),alignment
        spelling = str(typ)
        if (spelling in ('ptr','float','double') or re.fullmatch(r'i\d+',spelling) or
                (typ.is_vector and self.store_size(typ)==16 and
                 str(self.vector_elements(typ)[0]) in ('i8','i16','i32','i64','float','double'))):
            size = (self.store_size(typ)+word-1)&-word
            # LLVM aligns O32's wide register pieces. On N32/N64 Clang adds
            # an explicit padding operand before over-aligned source values.
            return size,8 if word==4 and size>4 else word
        raise LLVMError(f'unsupported MIPS variadic ABI argument type: {typ}')

    def mips_indirect_result(self, function, typ, word):
        header = self.function_header(function)
        inreg = re.search(r'\binreg\b',syntax_text(header[:callee_span(header)[0]]))
        soft_float = '"use-soft-float"="true"' in self.function_attributes.get(function,'')
        gprs = fprs = 0
        pending = [typ]
        while pending:
            part = pending.pop()
            spelling = str(part)
            if part.is_array or part.is_struct:
                pending.extend(reversed(self.aggregate_elements(part)))
                continue
            if spelling=='void': continue
            if spelling in FLOAT_BIT_WIDTHS and not soft_float:
                fprs += 1
                if fprs>2: return True
                continue
            if part.is_vector and word==4 and str(self.vector_elements(part)[0]) in FLOAT_BIT_WIDTHS:
                return True
            size = self.store_size(part)
            gprs += (size+word-1)//word
            # The N conventions use v0/v1 for i64 and can fall back to
            # the four O32 return registers for unpromoted narrow integers.
            if gprs>(2 if word==8 and (size>4 or inreg) else 4): return True
        return False

    def sparc_argument_layout(self, typ, abi, inreg=False):
        word = 4 if abi=='sparc32' else 8
        spelling = str(typ)
        if abi=='sparcv9' and inreg and spelling in ('i32','float'): return 4,4
        if (spelling=='ptr' or spelling in FLOAT_BIT_WIDTHS or re.fullmatch(r'i\d+',spelling) or
                (abi=='sparc32' and spelling=='<2 x i32>') or
                (abi=='sparcv9' and spelling=='<2 x i64>')):
            # SPARC32 splits wide scalars into consecutive, four-byte-aligned words.
            extent = max(word,self.store_size(typ))
            size = 1<<(extent-1).bit_length()
            return size,word if abi=='sparc32' else size
        raise LLVMError(f'unsupported {abi} variadic ABI argument type: {typ}')

    def sparcv9_indirect_result(self, function, typ):
        header = self.function_header(function)
        inreg = bool(re.search(r'\binreg\b',syntax_text(header[:callee_span(header)[0]])))
        offset = 0
        pending = [typ]
        while pending:
            part = pending.pop()
            if part.is_struct or part.is_array:
                pending.extend(reversed(self.aggregate_elements(part)))
            elif str(part)!='void':
                size,alignment = self.sparc_argument_layout(part,'sparcv9',inreg)
                offset = ((offset+alignment-1)&-alignment)+size
                if offset>(128 if str(part) in ('float','double') else 48): return True
        return False

    def word_stack_argument_layout(self, typ, abi, attribute=None):
        # m68k places byval data inline. Lanai passes a pointer to a copy.
        if abi=='m68k' and attribute and attribute.kind=='byval':
            payload = self.abi_type(attribute)
            size = self.abi_size(payload)
            alignment = attribute.alignment or self.abi_alignment(payload)
            return max(4,(size+3)&-4),max(4,alignment)
        spelling = str(typ)
        if spelling in ('ptr','float','double') or re.fullmatch(r'i\d+',spelling):
            return (self.store_size(typ)+3)&-4,4
        raise LLVMError(f'unsupported {abi} variadic argument carrier: {typ}')

    def word_stack_indirect_result(self, typ, abi):
        data_words = addresses = 0
        pending = [typ]
        while pending:
            part = pending.pop()
            if part.is_array or part.is_struct or part.is_vector:
                pending.extend(self.aggregate_elements(part))
            elif str(part)=='ptr':
                addresses += 1
            elif str(part)!='void':
                data_words += (bit_width(part)+31)//32
        # m68k can also return one pointer in A0. Lanai returns pointers in
        # the same two registers used for other words.
        if abi=='m68k': return data_words>2 or addresses>1
        return data_words+addresses>2

    def stack_slot_layout(self, typ, abi, attribute=None, *, inreg=False):
        """Stack size and alignment for one ABI-lowered carrier."""
        if abi in WASM_VA_LIST_ABIS:
            return self.wasm_slot_layout(typ,abi)
        if abi=='aapcs32':
            return self.aapcs32_argument_layout(typ,attribute)
        if abi=='ppc64':
            return self.ppc64_argument_layout(typ,attribute)
        if abi in MIPS_VA_LIST_ABIS:
            return self.mips_argument_layout(typ,abi,attribute)
        if abi in SPARC_VA_LIST_ABIS:
            return self.sparc_argument_layout(typ,abi,inreg)
        if abi in ('lanai','m68k'):
            return self.word_stack_argument_layout(typ,abi,attribute)
        if attribute and attribute.kind=='byval':
            extent = self.abi_size(self.abi_type(attribute))
            return max(4,(extent+3)&-4),max(4,attribute.alignment or 4)
        spelling = str(typ)
        alignment = 4
        if spelling=='ptr':
            size = 4
        elif spelling in FLOAT_BIT_WIDTHS:
            size = max(4,self.store_size(typ))
        elif re.fullmatch(r'i\d+',spelling):
            width = integer_width(typ)
            if width>64 and width!=128:
                raise LLVMError(f'unsupported {abi} variadic integer carrier: {typ}')
            size = 4 if width<=32 else 8 if width<=64 else 16
            if width==128: alignment = 16
        elif typ.is_vector:
            lanes = self.vector_elements(typ)
            lane = str(lanes[0])
            size = self.store_size(typ)
            if size not in (16,32,64) or lane not in ('i8','i16','i32','i64','half','float','double'):
                raise LLVMError(f'unsupported {abi} variadic vector carrier: {typ}')
            if abi=='i386': alignment = size
        else:
            raise LLVMError(f'unsupported {abi} variadic carrier: {typ}')
        return size,alignment

    def stack_va_arg_layout(self, typ, abi):
        if abi=='lanai':
            if re.fullmatch(r'i\d+',str(typ)) and integer_width(typ)>32 and str(typ) not in ('i64','i128'):
                # Other wide integers legalize to reads with different cursor strides.
                raise LLVMError(f'unsupported Lanai variadic read carrier: {typ}')
            size,_ = self.word_stack_argument_layout(typ,abi)
            return typ,size,self.abi_alignment(typ)
        if abi=='m68k':
            alignment = self.abi_alignment(typ)
            if typ.is_struct or typ.is_array:
                size = self.abi_size(typ)
                return typ,max(4,(size+3)&-4),max(4,alignment)
            size,_ = self.word_stack_argument_layout(typ,abi)
            if re.fullmatch(r'i[0-9]+',str(typ)) and integer_width(typ)<=16:
                # LLVM's generic VAARG expansion advances by the legal
                # result size. Callers still widen narrow arguments to i32.
                size = self.store_size(typ)
            return typ,size,alignment
        if abi in SPARC_VA_LIST_ABIS and (typ.is_struct or typ.is_array):
            size = self.abi_size(typ)
            if abi=='sparc32' or size>16:
                return self.typed_source('ptr'),self.pointer_size,self.pointer_size
            return typ,max(8,(size+7)&-8),min(16,max(8,self.abi_alignment(typ)))
        if abi in MIPS_VA_LIST_ABIS and (typ.is_struct or typ.is_array):
            word = 4 if abi=='mips_o32' else 8
            size = self.abi_size(typ)
            alignment = min(2*word,max(word,self.abi_alignment(typ)))
            return typ,(size+word-1)&-word,alignment
        if abi=='ppc64' and typ.is_struct:
            size,alignment = self.abi_size(typ),self.abi_alignment(typ)
            return typ,(size+7)&-8,min(16,max(8,alignment))
        if typ.is_struct or typ.is_array:
            if abi in WASM_VA_LIST_ABIS:
                typ = self.typed_source('ptr')
            elif abi!='ppc64':
                alignment = min(8,max(4,self.abi_alignment(typ))) if abi=='aapcs32' else 4
                return typ,max(4,(self.abi_size(typ)+3)&-4),alignment
        size,alignment = self.stack_slot_layout(typ,abi)
        return typ,size,alignment

    def stack_argument_area(self, function, args, types, parameters, active, owned, abi):
        """Materialize the unnamed carriers and the initial cursor."""
        c = self.c
        result,fixed_types,_,_,fixed_abi = self.function_signature(function)
        count = len(fixed_types)
        wasm = abi in WASM_VA_LIST_ABIS
        sparc = abi in SPARC_VA_LIST_ABIS
        mips_n = abi in ('mips_n32','mips_n64')
        if wasm and not types:
            return self.zero(self.typed_source('ptr'))
        stores = []
        for typ,value,parameter in zip(types,args[count:],parameters[count:]):
            attribute = abi_attribute(parameter)
            inline = attribute is not None and not (wasm or sparc or abi=='lanai')
            spelling = syntax_text(parameter)
            inreg = abi=='sparcv9' and bool(re.search(r'\binreg\b',spelling))
            size,alignment = self.stack_slot_layout(typ,abi,attribute,inreg=inreg)
            if inline:
                typ = self.abi_type(attribute)
            elif attribute and c.known(value.object) not in owned:
                value = self.byval_copy(value,self.abi_type(attribute),active,self.frames[-2])
            elif abi=='mips_n32' and str(typ)=='ptr' and self.virtual_pointers:
                # The in-memory slot has the sign-extended pointer bits, with
                # the same provenance as the original 32-bit virtual pointer.
                address = self.pointer_cast(value,self.typed_source('i32'))
                value = Scalar(self.resize(address.value,64,True),address.poison,origins=address.origins)
                typ = self.typed_source('i64')
            elif re.fullmatch(r'i\d+',str(typ)):
                width = size*8
                if self.big_endian and abi in MIPS_VA_LIST_ABIS and re.search(r'\binreg\b',spelling):
                    # Big-endian MIPS puts aggregate pieces in the upper register bits.
                    bits = (0,)*(width-value.value.width)+value.value.bits
                    value = Scalar(Value(bits),value.poison,origins=value.origins)
                    typ = self.typed_source(f'i{width}')
                elif re.search(r'\bsignext\b',spelling):
                    typ = self.typed_source(f'i{width}')
                    value = Scalar(self.resize(value.value,width,True),value.poison,origins=value.origins)
            stores.append((typ,value,size,alignment,inline))

        # Preserve alignment relative to the original incoming stack while
        # retaining only the unnamed span and the initial alignment padding.
        stack_alignment = max((entry[3] for entry in stores),default=4)
        initial = 0
        registers_end = 0
        if abi=='ppc64':
            stack_alignment = max(stack_alignment,16)
            initial = 8 if self.ppc64_indirect_result(function,result) else 0
        elif abi=='sparcv9':
            stack_alignment = max(stack_alignment,16)
            initial = 8 if self.sparcv9_indirect_result(function,result) else 0
        elif abi in ('lanai','m68k'):
            # Calls use four-byte word slots, but VAARG may align the cursor
            # to the result type (for example to eight bytes for double).
            read_alignment = max(self.abi_alignment(t)
                                 for t in (*types,self.typed_source('double')))
            stack_alignment = max(stack_alignment,read_alignment)
            initial = 4 if self.word_stack_indirect_result(result,abi) else 0
        elif abi in MIPS_VA_LIST_ABIS:
            word = 4 if abi=='mips_o32' else 8
            stack_alignment = max(stack_alignment,2*word)
            initial = word if self.mips_indirect_result(function,result,word) else 0
        elif abi=='aapcs32':
            stack_alignment = max(stack_alignment,8)
            # r0-r3 are saved in four words immediately below incoming SP.
            # A hidden result pointer occupies r0 when the result exceeds them.
            initial = -16 + (4 if self.aapcs32_result_words(result)>4 else 0)
        elif not wasm and stack_alignment>4:
            if result.is_struct or result.is_array:
                raise LLVMError('aligned x86-32 variadic arguments require an ABI-lowered result')
            # The x86 backend inserts a stack-passed result pointer for integers
            # that need more than the two return registers.
            if re.fullmatch(r'i\d+',str(result)) and integer_width(result)>64:
                initial = self.pointer_size
        if not wasm and stack_alignment>4:
            for typ,attribute in zip(fixed_types,fixed_abi):
                inreg = attribute is not None and attribute.kind=='inreg'
                size,alignment = self.stack_slot_layout(typ,abi,attribute,inreg=inreg)
                initial = ((initial+alignment-1)&-alignment)+size
            phase = initial%stack_alignment
            if self.big_endian and mips_n:
                # Eight eight-byte argument registers precede the stack.
                registers_end = max(0,8*8-(initial-phase))
            initial = phase
        cursor = initial
        placed = []
        for typ,value,size,alignment,inline in stores:
            cursor = (cursor+alignment-1)&-alignment
            padding = 0
            if abi=='ppc64':
                padding = self.ppc64_slot_padding(typ,size,inline=inline)
            elif not inline and (sparc or abi in ('lanai','m68k')):
                padding = self.big_endian_slot_padding(typ,size)
            elif self.big_endian and not inline and (abi=='aapcs32' or abi in MIPS_VA_LIST_ABIS):
                # LLVM stores spilled N32/N64 f32 values at the stack slot base.
                stack_float = mips_n and str(typ)=='float' and cursor>=registers_end
                if not stack_float:
                    padding = self.big_endian_slot_padding(typ,size)
            placed.append((cursor+padding,typ,value,inline))
            cursor += size
        area = self.allocate_bytes(cursor,active)
        identity = c.known(area.object)
        owned.append(identity)
        if self.big_endian and mips_n:
            self.mips_vararg_stack_offsets[identity] = registers_end
        for offset,typ,value,inline in placed:
            destination = Pointer(area.object,c.const(offset,64))
            if inline:
                size = Scalar(c.const(self.abi_size(typ),64))
                self.memory_intrinsic('llvm.memcpy.p0.p0.i64',
                                      [destination,value,size,Scalar(c.const(0,1))],active)
            else:
                self.memory_access(destination,typ,active,value)
        return Pointer(area.object,c.const(initial,64))

    def stack_slot_pointers(self, cursor, size, alignment):
        c = self.c
        offset = c.bitwise('and',c.add(cursor.offset,c.const(alignment-1,64)),c.const(-alignment,64))
        argument = Pointer(cursor.object,offset,cursor.poison,cursor.origins)
        advanced = Pointer(cursor.object,c.add(offset,c.const(size,64)),cursor.poison,cursor.origins)
        return argument,advanced

    def stack_va_arg(self, pointer, typ, active, size, alignment, *, padding=0):
        c = self.c
        pointer_type = self.typed_source('ptr')
        cursor_alignment = min(self.pointer_size,self.abi_alignment(pointer_type))
        cursor = self.memory_access(pointer,pointer_type,active,alignment=cursor_alignment)
        argument,advanced = self.stack_slot_pointers(cursor,size,alignment)
        if padding:
            offset = c.add(argument.offset,c.const(padding,64))
            if str(typ)=='float':
                # Saved registers carry f32 in their low bits. Stack spills
                # carry it at the slot base, even after the cursor is copied.
                for identity,start in self.mips_vararg_stack_offsets.items():
                    same = c.eq(argument.object,c.const(identity,32))
                    if same==0: continue
                    on_stack = c.NOT(c.lt(argument.offset,c.const(start,64),True))
                    offset = c.mux(c.AND(same,on_stack),argument.offset,offset)
            argument = Pointer(argument.object,offset,argument.poison,argument.origins)
            alignment = min(alignment,padding & -padding)
        result = self.memory_access(argument,typ,active,alignment=alignment)
        self.memory_access(pointer,pointer_type,active,advanced,alignment=cursor_alignment)
        return result

    def hexagon_argument_layout(self, typ, attribute=None, *, split_stack=False):
        if attribute and attribute.kind=='byval':
            typ = self.abi_type(attribute)
            return max(8,self.abi_size(typ)),attribute.alignment or self.abi_alignment(typ)
        spelling = str(typ)
        if spelling=='ptr' or spelling=='float': return 4,4
        if spelling=='double': return 8,8
        if re.fullmatch(r'i\d+',spelling):
            width = integer_width(typ)
            if width<=64:
                size = 4 if width<=32 else 8
                return size,size
            if split_stack:
                return 16,8
        if split_stack and spelling=='<4 x i32>': return 16,8
        if spelling in ('<2 x i16>','<4 x i8>','<2 x i32>','<4 x i16>','<8 x i8>'):
            size = self.store_size(typ)
            return size,size
        raise LLVMError(f'unsupported Hexagon variadic ABI argument type: {typ}')

    def hexagon_va_arg_layout(self, typ):
        if typ.is_struct or typ.is_array:
            size = (self.abi_size(typ)+3)&-4
            return size,max(4,self.abi_alignment(typ))
        return self.hexagon_argument_layout(typ,split_stack=True)

    def hexagon_result_words(self, typ):
        if str(typ)=='void': return 0
        if typ.is_array or typ.is_struct:
            return sum(self.hexagon_result_words(part) for part in self.aggregate_elements(typ))
        return (self.store_size(typ)+3)//4

    def hexagon_argument_area(self, function, args, types, parameters, active, owned, musl):
        c = self.c
        result,fixed_types,_,_,fixed_abi = self.function_signature(function)
        next_register = int(self.hexagon_result_words(result)>2)
        stack_size,stack_alignment = 0,8

        def place(size, alignment, use_registers):
            nonlocal next_register,stack_size,stack_alignment
            if use_registers:
                words = size//4
                first = (next_register+words-1)&-words
                next_register = min(6,first+words)
                if first+words<=6: return True,first*4
            stack_alignment = max(stack_alignment,alignment)
            offset = (stack_size+alignment-1)&-alignment
            stack_size = offset+size
            return False,offset

        for typ,attribute in zip(fixed_types,fixed_abi):
            size,alignment = self.hexagon_argument_layout(typ,attribute)
            place(size,alignment,not (attribute and attribute.kind=='byval'))

        first_register = next_register if musl else 6
        first_stack = stack_size
        register_padding = (first_register&1)*4
        register_end = register_padding+(6-first_register)*4
        stores = []
        count = len(fixed_types)
        for typ,value,parameter in zip(types,args[count:],parameters[count:]):
            attribute = abi_attribute(parameter)
            size,alignment = self.hexagon_argument_layout(typ,attribute,split_stack=not musl)
            in_register,offset = place(size,alignment,musl and attribute is None)
            if attribute:
                typ = self.abi_type(attribute)
            elif re.fullmatch(r'i\d+',str(typ)) and re.search(r'\bsignext\b',syntax_text(parameter)):
                typ = self.typed_source(f'i{size*8}')
                value = Scalar(self.resize(value.value,size*8,True),value.poison,origins=value.origins)
            stores.append((in_register,offset,typ,value,attribute is not None))

        # Preserve both the register-pair alignment and the incoming stack
        # phase, without keeping the named stack slots in the backing object.
        overflow_offset = register_end+(first_stack-register_end)%stack_alignment
        area = self.allocate_bytes(overflow_offset+stack_size-first_stack,active)
        owned.append(c.known(area.object))
        for in_register,offset,typ,value,byval in stores:
            if in_register:
                offset += register_padding-first_register*4
            else:
                offset += overflow_offset-first_stack
            slot = Pointer(area.object,c.const(offset,64))
            if byval:
                size = Scalar(c.const(self.abi_size(typ),64))
                self.memory_intrinsic('llvm.memcpy.p0.p0.i64',[slot,value,size,Scalar(c.const(0,1))],active)
            else:
                self.memory_access(slot,typ,active,value)
        overflow = Pointer(area.object,c.const(overflow_offset,64))
        if not musl: return overflow
        if not register_end: return overflow,overflow,overflow
        return (Pointer(area.object,c.const(register_padding,64)),
                Pointer(area.object,c.const(register_end,64)),overflow)

    def hexagon_musl_va_arg(self, pointer, typ, active):
        c = self.c
        storage = self.typed_source(HEXAGON_MUSL_VA_LIST_TYPE)
        current,end,overflow = self.memory_access(pointer,storage,active,alignment=4)
        size,alignment = self.hexagon_va_arg_layout(typ)
        if 0<size<=8:
            # The musl frontend uses the register width for small values.
            alignment = size
        argument,next_stack = self.stack_slot_pointers(overflow,size,alignment)
        if 0<size<=8:
            register,next_register = self.stack_slot_pointers(current,size,alignment)
            self.flag('trap.undefined_behavior',c.OR(current.poison,end.poison),active)
            same_area = c.eq(current.object,end.object)
            fits = c.AND(same_area,c.NOT(c.lt(end.offset,next_register.offset)))
            argument = self.mux(fits,register,argument)
            current = self.mux(fits,next_register,end)
            next_stack = self.mux(fits,overflow,next_stack)
        result = self.memory_access(argument,typ,active,alignment=alignment)
        self.memory_access(pointer,storage,active,(current,end,next_stack),alignment=4)
        return result

    def windows_arm64_argument_layout(self, typ):
        spelling = str(typ)
        if spelling in ('ptr','[1 x i64]','[2 x i64]') or spelling in FLOAT_BIT_WIDTHS:
            return (self.store_size(typ)+7)&-8,8
        if re.fullmatch(r'i[0-9]+',spelling):
            size = 16 if integer_width(typ)>64 else 8
            return size,size
        raise LLVMError(f'unsupported Windows ARM64 variadic ABI argument type: {typ}')

    def windows_arm64_argument_area(self, function, args, variadic_types, parameters, active, owned):
        """Model the remaining integer register slots immediately below the incoming stack."""
        c = self.c
        _,fixed_types,convention,_,fixed_abi = self.function_signature(function)
        if convention!='ccc':
            raise LLVMError('Windows ARM64 variadic calls require the C calling convention')
        count = len(fixed_types)
        abi = fixed_abi+tuple(map(abi_attribute,parameters[count:]))
        register_end = WINDOWS_ARM64_VA_REGISTER_BYTES
        register_offset,stack_offset = 0,register_end
        initial = None
        stores = []
        for index,(typ,value,attributes,parameter) in enumerate(zip(fixed_types+variadic_types,args,abi,parameters)):
            if index==count:
                initial = register_offset if register_offset<register_end else (stack_offset+7)&-8
            if attributes and attributes[0]=='sret' and not attributes[3]:
                continue  # The ordinary C result address uses x8.
            byval = attributes and attributes[0]=='byval'
            if byval:
                typ = self.abi_type(attributes)
                size = max(8,self.abi_size(typ))
                alignment = max(8,attributes[2] or self.abi_alignment(typ))
            else:
                size,alignment = self.windows_arm64_argument_layout(typ)
            offset = (register_offset+alignment-1)&-alignment
            if not byval and offset+size<=register_end:
                register_offset = offset+size
            else:
                if not byval:
                    register_offset = register_end
                    alignments = map(int,AARCH64_STACK_ALIGNMENT.findall(syntax_text(parameter)))
                    alignment = min(16,max(alignment,max(alignments,default=0)))
                offset = (stack_offset+alignment-1)&-alignment
                stack_offset = offset+size
            if index>=count: stores.append((offset,size,typ,value,byval))

        if initial is None:
            initial = register_offset if register_offset<register_end else (stack_offset+7)&-8
        base = initial&-16
        end = max((offset+size for offset,size,_,_,_ in stores),default=initial)
        area = self.allocate_bytes(max(1,end-base),active)
        owned.append(c.known(area.object))
        for offset,_,typ,value,byval in stores:
            slot = Pointer(area.object,c.const(offset-base,64))
            if byval:
                size = Scalar(c.const(self.abi_size(typ),64))
                self.memory_intrinsic('llvm.memcpy.p0.p0.i64',[slot,value,size,Scalar(c.const(0,1))],active)
            else:
                self.memory_access(slot,typ,active,value)
        return Pointer(area.object,c.const(initial-base,64))

    def va_list_intrinsic(self, name, args, active, abi):
        if abi=='sysv': return self.record_va_list_intrinsic(name,args,active,SYSV_VA_LIST_TYPE)
        if abi=='ppc32': return self.record_va_list_intrinsic(name,args,active,PPC32_VA_LIST_TYPE,alignment=4)
        if abi=='systemz': return self.record_va_list_intrinsic(name,args,active,SYSTEMZ_VA_LIST_TYPE)
        if abi in POINTER_VA_LIST_ABIS:
            return self.pointer_va_list_intrinsic(name,args,active)
        if abi=='aapcs64': return self.record_va_list_intrinsic(name,args,active,AAPCS64_VA_LIST_TYPE)
        if abi=='hexagon_musl':
            return self.record_va_list_intrinsic(name,args,active,HEXAGON_MUSL_VA_LIST_TYPE,alignment=4)
        # List storage holds an invocation identity and the next argument index.
        # Copies keep their own cursor while sharing the invocation's values.
        c = self.c
        storage_type = self.typed_source('i64')
        destination = args[0]
        if name=='llvm.va_start.p0':
            cursor = Scalar(c.const(self.variadic_frame_stack[-1]<<32,64))
        else:
            source = args[1] if name=='llvm.va_copy.p0' else destination
            current = self.memory_access(source,storage_type,active,alignment=8)
            frame,index = Value(current.value.bits[32:]),Value(current.value.bits[:32])
            valid = 0
            for identity,arguments in self.variadic_frames.items():
                same_frame = c.eq(frame,c.const(identity,32))
                in_range = c.NOT(c.lt(c.const(len(arguments),32),index))
                valid = c.OR(valid,c.AND(same_frame,in_range))
            valid = c.AND(valid,c.NOT(current.poison))
            self.flag('trap.undefined_behavior',c.NOT(valid),active)
            active = c.AND(active,valid)
            cursor = current if name=='llvm.va_copy.p0' else Scalar(c.const(0,64))
        return self.memory_access(destination,storage_type,active,cursor,alignment=8)

    def va_arg(self, pointer, typ, active, abi, function):
        if abi=='sysv': return self.sysv_va_arg(pointer,typ,active)
        if abi=='ppc32': return self.ppc32_va_arg(pointer,typ,active,function)
        if abi=='systemz': return self.systemz_va_arg(pointer,typ,active,function)
        if abi=='win64': return self.win64_va_arg(pointer,typ,active)
        if abi=='aapcs64': return self.aapcs64_va_arg(pointer,typ,active)
        if abi in REGISTER_SAVE_VA_LIST_ABIS:
            carrier,size,alignment = self.register_save_argument_layout(typ)
            value = self.stack_va_arg(pointer,carrier,active,size,alignment)
            return value if carrier==typ else self.memory_access(value,typ,active)
        if abi=='darwin_arm64': return self.darwin_arm64_va_arg(pointer,typ,active)
        if abi=='windows_arm64':
            return self.stack_va_arg(pointer,typ,active,*self.windows_arm64_argument_layout(typ))
        if abi=='hexagon':
            return self.stack_va_arg(pointer,typ,active,*self.hexagon_va_arg_layout(typ))
        if abi=='hexagon_musl': return self.hexagon_musl_va_arg(pointer,typ,active)
        if abi in STACK_VA_LIST_ABIS:
            carrier,size,alignment = self.stack_va_arg_layout(typ,abi)
            if abi=='ppc64': padding = self.ppc64_slot_padding(carrier,size)
            elif abi in ('aapcs32','lanai','m68k') or abi in MIPS_VA_LIST_ABIS or abi in SPARC_VA_LIST_ABIS:
                padding = self.big_endian_slot_padding(carrier,size)
            else: padding = 0
            value = self.stack_va_arg(pointer,carrier,active,size,alignment,padding=padding)
            return value if carrier==typ else self.memory_access(value,typ,active)
        c = self.c
        storage_type = self.typed_source('i64')
        cursor = self.memory_access(pointer,storage_type,active,alignment=8)
        result = self.zero(typ,1)
        valid = 0
        for identity,arguments in self.variadic_frames.items():
            self.lowered += len(arguments)
            if self.lowered>self.limits.max_lowered_instructions:
                raise ResourceLimit('max_lowered_instructions exceeded')
            for index,(argument_type,value) in enumerate(arguments):
                if argument_type!=typ: continue
                hit = c.eq(cursor.value,c.const((identity<<32)|index,64))
                result = self.mux(hit,value,result)
                valid = c.OR(valid,hit)
        valid = c.AND(valid,c.NOT(cursor.poison))
        self.flag('trap.undefined_behavior',c.NOT(valid),active)
        advanced = Scalar(c.add(cursor.value,c.const(1,64)))
        self.memory_access(pointer,storage_type,c.AND(active,valid),advanced,alignment=8)
        return result

    def instruction(self, inst, env, active, depth, allocations, preallocated):
        c, op = self.c, inst.opcode
        operands = call_operands(inst) if op in ('call','invoke') else list(inst.operands)
        if op=='call' and inst in self.atomic_rmw_operations:
            return self.atomic_instruction(inst,[self.operand(operand,env) for operand in operands[:2]],active)
        if op == 'alloca':
            if inst in allocations: return allocations[inst]
            if inst in self.inalloca_allocations and operands[0].value_kind.name=='constant_int':
                pointer = self.allocate(inst,active)
                identity = c.known(pointer.object)
                self.stack_live[identity] = active
                self.frames[-1].append(identity)
                return pointer
            return self.dynamic_allocate(inst,self.operand(operands[0],env),active)
        if op=='va_arg':
            if inst in self.byte_casts:
                return self.byte_cast(self.operand(operands[0],env),operands[0].type,inst.type,active)
            abi = self.va_list_abi_for_cc(self.function_signature(inst.function)[2])
            return self.va_arg(self.operand(operands[0],env),inst.type,active,abi,inst.function)
        if op in ('call','invoke'):
            name = self.direct_call_name(operands[-1])
            kind = intrinsic_kind(operands[-1].name) if name else None
            prefix,parameters,bundles = call_parts(inst)
            fp_register = self.aarch64_fp_sysregs.get(inst)
            if kind=='eh_typeid':
                return Scalar(c.const(self.exception_type_uses[inst],32))
            if kind=='swift_async_context':
                return self.call_argument(self.result_metadata(inst,allocations[inst],active),prefix,active)
            # Compile-time metadata and probability hints have no glyph representation.
            runtime_operands = operands[:len(parameters)-(1 if kind=='expect_probability' else 0)]
            if fp_register:
                runtime_operands,parameters = runtime_operands[1:],parameters[1:]
            elif name in ('llvm.allow.runtime.check','llvm.reloc.none') or kind=='noalias_scope': runtime_operands = ()
            elif kind in FLOAT_METADATA_CONTROLS or kind in ('type_test','type_checked_load'):
                runtime_operands = [value for value in runtime_operands if str(value.type)!='metadata']
            type_id = self.exception_type_uses.get(inst)
            args = [self.vp_predicates[inst] if inst in self.vp_predicates and i==2 else
                    Pointer(c.const(0x30000000+type_id,32),c.const(0,64)) if type_id is not None and i==1 else
                    self.operand(x,env) for i,x in enumerate(runtime_operands)]
            args = [self.call_argument(arg,parameter,active,typ=operand.type)
                    for arg,parameter,operand in zip(args,parameters,runtime_operands)]
            if kind=='preallocated':
                value = self.preallocated_intrinsic(inst,name,args,preallocated,active)
                return self.call_argument(self.result_metadata(inst,value,active),prefix,active)
            preallocated_matches = ()
            if inst in self.preallocated_calls:
                setup,positions = self.preallocated_calls[inst]
                active,preallocated_matches = self.preallocated_scope_matches(
                    preallocated,setup,self.operand(setup,env),active,[args[i] for i in positions])
            claimed = ()
            if inst in self.inalloca_calls:
                index,attribute = self.inalloca_calls[inst]
                slot_size = self.store_size(self.abi_type(attribute))
                active,claimed = self.claim_inalloca(args[index],slot_size,active)
            saved_error = ()
            if self.exceptions_used and inst in self.swift_error_arguments:
                pointer = args[self.swift_error_arguments[inst]]
                size = self.store_size(self.typed_source('ptr'))
                saved_error = [(identity,start,c.AND(hit,c.NOT(pointer.poison)),self.memory[identity][start:start+size])
                               for identity,start,hit in self.memory_locations(pointer,size,1,active)]
            if inst in self.masked_alignment_operands:
                position,alignment = self.masked_alignment_operands[inst]
                args.insert(position,Scalar(c.const(alignment,64)))
            variadic_types = self.variadic_argument_types.get(inst,())
            if bundles and name=='llvm.assume': self.apply_assumptions(inst,env,active)
            if name:
                definition = self.functions[name]
                exceptions = self.live(active) if inst in self.float_exception_ops else 0
                exact = self.loongarch_fcsr_observed and inst in self.loongarch_exact_fp_ops
                self.begin_loongarch_fp_operation(self.live(active) if exact else exceptions)
                memory_kind = kind
                if memory_kind=='constant_query': args.append(Scalar(c.const(self.constant_queries[inst],1)))
                if inst in self.scaled_vector_lengths:
                    capacity = self.scaled_vector_lengths[inst]
                    args[1] = Scalar(c.const(capacity,max(32,capacity.bit_length())),args[1].poison)
                if memory_kind in FLOAT_METADATA_CONTROLS or memory_kind in (
                                   'vp_memory','matrix_memory','histogram','memory','atomic_memory','pattern_memory','annotation','invariant',
                                   'float_bits','fp_rounding_state','float_minmax','float_saturating','float_round','float_integer_round',
                                   'float_sqrt','float_fma','float_powi','float_ldexp','float_frexp','float_reduce','float_canonicalize',
                                   'float_half_conversion','float_matrix','vp_float','vp_structure'):
                    declared_parameters = iter(definition.arguments)
                    if fp_register: next(declared_parameters)
                    args = [self.call_argument(arg,' '.join(a.decode() for a in parameter.attributes),active,
                                               typ=parameter.type)
                            for arg,parameter in zip(args,declared_parameters)]
                    if memory_kind in ('vp_memory','matrix_memory'):
                        alignments = self.vp_memory_alignments if memory_kind=='vp_memory' else self.matrix_memory_alignments
                        args.append(Scalar(c.const(alignments[inst],64)))
                if kind=='type_test':
                    result = self.type_test(args[0],self.type_checks[inst])
                elif kind=='partial_reduction':
                    result = self.partial_reduction(args,active,self.float_arithmetic_modes.get(inst),
                                                    fraction_width=self.bfloat_fraction_width(inst.type))
                elif kind=='type_checked_load':
                    result = self.type_checked_load(*args,self.type_checks[inst],active,
                                                    relative=name.endswith('.relative'))
                elif kind=='vscale':
                    width = integer_width(inst.type)
                    scale = self.vscale_calls[inst]
                    result = Scalar(c.const(scale,width),int(scale.bit_length()>width))
                elif kind=='pattern_memory':
                    result = self.pattern_memory(operands[1].type,args,self.live(active))
                elif kind=='fp_rounding_state':
                    result = self.floating_rounding_state(name,args,self.live(active),inst.function,register=fp_register)
                elif kind in ('float_minmax','constrained_minmax'):
                    with self.x87_float_environment(inst.type,active):
                        result = self.floating_minmax(definition.name.split('.')[-2],args,self.float_minmax_modes[inst],
                                                      propagate_snan=kind=='constrained_minmax',exceptions=exceptions,
                                                      fraction_width=self.bfloat_fraction_width(inst.type),
                                                      double_double=self.is_double_double(inst.type))
                elif kind in ('float_round','constrained_round'):
                    with self.x87_float_environment(operands[0].type,active):
                        policy,input_mode = self.integral_rounding_controls(inst,args[0],self.live(active))
                        result = self.floating_round(policy,args[0],input_mode,exceptions=exceptions,
                                                      signal_inexact=name.startswith('llvm.experimental.constrained.rint.'),
                                                      fraction_width=self.bfloat_fraction_width(operands[0].type))
                elif kind in ('float_fptrunc_round','float_half_conversion','constrained_fpext','constrained_fptrunc'):
                    rounding = self.current_float_rounding(self.fptrunc_round_modes.get(inst,'tonearest'),active)
                    result = self.floating_precision_cast(inst,operands[0].type,args[0],rounding=rounding,
                                                          exceptions=exceptions)
                elif kind in ('float_integer_round','constrained_integer_round'):
                    element = self.vector_elements(inst.type)[0] if inst.type.is_vector else inst.type
                    # The libm ties-away conversions raise invalid but suppress inexact.
                    signal_inexact = name.startswith(('llvm.experimental.constrained.lrint.',
                                                      'llvm.experimental.constrained.llrint.'))
                    with self.x87_float_environment(operands[0].type,active):
                        policy,input_mode = self.integral_rounding_controls(inst,args[0],self.live(active))
                        result = self.floating_round_to_integer(policy,args[0],integer_width(element),input_mode,
                                                                 exceptions=exceptions,signal_inexact=signal_inexact,
                                                                 fraction_width=self.bfloat_fraction_width(operands[0].type))
                elif kind=='float_sqrt':
                    result = self.floating_sqrt(args[0],self.float_sqrt_modes[inst],
                                                fraction_width=self.bfloat_fraction_width(inst.type))
                elif kind=='float_fma':
                    result = self.floating_fma(*args,self.float_fma_modes[inst],
                                               fraction_width=self.bfloat_fraction_width(inst.type))
                elif kind in ('float_powi','constrained_powi'):
                    modes = self.float_arithmetic_modes[inst]
                    fraction_width = self.bfloat_fraction_width(inst.type)
                    if exceptions!=0:
                        exceptions = c.AND(exceptions,c.NOT(args[1].poison))
                    constrained = kind=='constrained_powi'
                    power_active = (c.AND(active,c.AND(c.nonzero(args[1].value),c.NOT(args[1].poison)))
                                    if constrained else active)
                    with self.x87_float_environment(inst.type,power_active,check_precision=constrained):
                        rounding = self.current_float_rounding(self.float_rounding_modes.get(inst,'tonearest'),active)
                        if inst in self.powi_runtime_exponents:
                            result = self.floating_runtime_powi(args[0],args[1],modes,*self.powi_runtime_exponents[inst],
                                                                rounding=rounding,exceptions=exceptions,
                                                                fraction_width=fraction_width)
                        else:
                            power = operands[1]
                            exponent = power.get_constant_value() if power.value_kind.name=='constant_int' else 0
                            width = integer_width(power.type)
                            if exponent & (1<<(width-1)):
                                exponent -= 1<<width
                            result = self.floating_powi(args[0],exponent,modes,rounding=rounding,exceptions=exceptions,
                                                        fraction_width=fraction_width)
                    result = self.add_poison(result,args[1].poison)
                elif kind in ('float_ldexp','constrained_ldexp'):
                    with self.x87_float_environment(inst.type,active):
                        rounding = self.current_float_rounding(self.float_rounding_modes.get(inst,'tonearest'),active)
                        result = self.floating_ldexp(*args,self.float_arithmetic_modes[inst],
                                                     quiet_nan=kind=='constrained_ldexp',rounding=rounding,
                                                     exceptions=exceptions,fraction_width=self.bfloat_fraction_width(inst.type))
                elif kind=='float_frexp':
                    exponent_type = list(inst.type.elements)[1]
                    element = self.vector_elements(exponent_type)[0] if exponent_type.is_vector else exponent_type
                    result = self.floating_frexp(args[0],self.float_frexp_modes[inst],integer_width(element),
                                                 fraction_width=self.bfloat_fraction_width(operands[0].type))
                elif kind=='float_canonicalize':
                    result = self.floating_canonicalize(args[0],self.float_arithmetic_modes[inst],
                                                        fraction_width=self.bfloat_fraction_width(inst.type))
                elif kind=='float_reduce':
                    result = self.floating_reduce(definition.name.split('.')[3],args,self.float_arithmetic_modes[inst],
                                                  fraction_width=self.bfloat_fraction_width(inst.type),
                                                  double_double=self.is_double_double(inst.type))
                elif kind=='float_matrix':
                    modes = self.float_arithmetic_modes[inst] if definition.name.startswith('llvm.matrix.multiply.') else None
                    result = self.matrix(definition.name,args,active,modes=modes,
                                         fraction_width=self.bfloat_fraction_width(inst.type))
                elif kind=='constrained_arithmetic':
                    operation = definition.name.split('.')[3]
                    result = self.floating_constrained_arithmetic(inst,operation,args,active,exceptions)
                elif kind=='constrained_compare':
                    with self.x87_float_environment(operands[0].type,active):
                        result = self.floating_compare(self.constrained_fcmp_predicates[inst],*args,self.fcmp_modes[inst],
                                                       exceptions=exceptions,active=self.live(active),
                                                       fraction_width=self.bfloat_fraction_width(operands[0].type),
                                                       double_double=self.is_double_double(operands[0].type),
                                                       signaling=name.startswith('llvm.experimental.constrained.fcmps.'))
                elif kind=='constrained_cast':
                    operation = definition.name.split('.')[3]
                    rounding = self.current_float_rounding(self.float_rounding_modes.get(inst,'tonearest'),active)
                    input_mode = self.float_conversion_modes.get(inst,('ieee','ieee'))[1]
                    result = self.integer_float_cast(operation,args[0],operands[0].type,inst.type,
                                                     rounding=rounding,exceptions=exceptions,
                                                     input_mode=input_mode,active=self.live(active),
                                                     demanded=self.float_cast_demanded_lanes.get(inst))
                elif kind=='vp_float':
                    modes = self.float_conversion_modes.get(inst,self.float_arithmetic_modes.get(inst,('ieee','ieee')))
                    result = self.vector_predication(definition.name,args,active,modes=modes,
                                                     widened_binary32=inst in self.remainders_from_binary32)
                elif kind=='vp_structure':
                    result = self.vp_structure(definition.name.split('.')[3],inst.type,args,active)
                elif kind=='va_list':
                    abi = self.va_list_abi_for_cc(self.function_signature(inst.function)[2])
                    result = self.va_list_intrinsic(definition.name,args,active,abi)
                elif name in CXX_EXCEPTIONS and definition.is_declaration:
                    result = self.cxx_exception(definition,args,active,depth,type_id)
                else:
                    result = self.call_function(definition,args,active,depth+1,call_contracts=(prefix,parameters),
                                                variadic_types=variadic_types)
                if exact:
                    data = args[0]
                    for lane in data if isinstance(data,tuple) else (data,):
                        self.raise_fp_arithmetic_status(self.live(active),lane.poison)
                self.end_loongarch_fp_operation()
                if memory_kind in FLOAT_METADATA_CONTROLS or memory_kind in (
                                   'annotation','vscale','float_bits','fp_rounding_state','float_minmax','float_saturating','float_round','float_integer_round',
                                   'float_sqrt','float_fma','float_powi','float_ldexp','float_frexp','float_reduce','float_canonicalize',
                                   'float_half_conversion','float_matrix','vp_float','vp_structure'):
                    header = self.function_header(definition)
                    result = self.call_argument(result,header[:callee_span(header)[0]],self.live(active),typ=inst.type)
            else:
                callee = self.operand(operands[-1],env)
                result = self.zero(inst.type)
                valid = 0
                candidates = self.call_targets.get(inst,[])
                for candidate in candidates:
                    target = self.symbol_key(candidate)
                    hit = c.AND(c.eq(callee.object,c.const(self.function_ids[target],32)),
                                c.NOT(c.nonzero(callee.offset)))
                    hit = c.AND(hit,c.NOT(callee.poison))
                    target_active = c.AND(active,hit)
                    if candidate.is_declaration: target_active = self.live(target_active)
                    if candidate.is_declaration and target in VIRTUAL_FAILURES:
                        self.terminate(target,target_active)
                    else:
                        value = self.call_function(candidate,args,target_active,depth+1,call_contracts=(prefix,parameters),
                                                   variadic_types=variadic_types)
                        result = self.mux(hit,value,result)
                    valid = c.OR(valid,hit)
                if self.exception_unexpected_used and self.unexpected_signature(self.indirect_calls[inst]):
                    default = c.AND(c.eq(callee.object,self.default_unexpected.object),
                                    c.NOT(c.OR(callee.poison,c.nonzero(callee.offset))))
                    self.terminate_exception(c.AND(self.live(active),default))
                    valid = c.OR(valid,default)
                signature = self.indirect_calls[inst]
                if (self.standard_exception_virtual_targets and
                        tuple(map(str,signature[1]))==('ptr',) and signature[2:]==('ccc',False,(None,))):
                    zero_offset = c.NOT(c.OR(callee.poison,c.nonzero(callee.offset)))
                    candidate_names = {self.symbol_key(candidate) for candidate in candidates}
                    allowed = self.callee_constraints.get(inst)
                    count = len(candidates)
                    for identity,method in list(self.standard_exception_virtual_targets.items()):
                        if method in candidate_names or allowed is not None and method not in allowed: continue
                        action = EH_STANDARD_METHODS[method][1]
                        if str(signature[0])!=self.standard_exception_method_result(action): continue
                        hit = c.AND(c.eq(callee.object,c.const(identity,32)),zero_offset)
                        if hit==0: continue
                        count += 1
                        if count>self.limits.max_indirect_targets:
                            raise ResourceLimit(f'max_indirect_targets={self.limits.max_indirect_targets} exceeded')
                        value = self.standard_exception_method(method,args,self.live(c.AND(active,hit)))
                        result = self.mux(hit,value,result)
                        valid = c.OR(valid,hit)
                self.flag('trap.invalid_indirect_call',c.OR(callee.poison,c.NOT(valid)),active)
            self.release_preallocated_scopes(preallocated,preallocated_matches)
            # Callee cleanup may clobber the argument bytes. Keep the physical
            # stack reservation until stackrestore and refine the bytes to zero.
            for identity,enabled in claimed:
                undef = Scalar(c.const(0,8))
                cells = self.memory[identity]
                cells[:slot_size] = [self.mux(enabled,undef,byte) for byte in cells[:slot_size]]
            if self.unwinding!=0:
                # A Swift error register is an in/out value with a normal return.
                for identity,start,hit,cells in saved_error:
                    self.write_memory_location(identity,start,hit,c.AND(active,self.unwinding),cells)
                attributes = list(inst.attributes)
                if name: attributes.extend(self.functions[name].attributes)
                if any(re.search(r'\bnounwind\b',mask_strings(attr.decode())) for attr in attributes):
                    self.stop_unwinding(active,'undefined_behavior')
            # Integral rounding preserves NaNs and infinities as classes.
            # Checking the result also covers forbidden floating inputs.
            mask = self.float_math_masks.get(inst,0)
            if mask:
                result = self.poison_float_classes(result,mask,self.bfloat_fraction_width(inst.type))
            # Return contracts apply only on the normal return edge.
            active = self.normal(active)
            return self.call_argument(self.result_metadata(inst,result,active),prefix,active,typ=inst.type)
        args = [self.operand(x,env) for x in operands]
        if is_atomic(inst): return self.atomic_instruction(inst,args,active)
        mask = self.float_math_masks.get(inst,0)
        if op=='fcmp':
            predicate = next(token for token in rhs_text(inst).split()[1:] if token not in FLOAT_MATH_FLAGS)
            return self.floating_compare(predicate,*args,self.fcmp_modes[inst],class_mask=mask,
                                         fraction_width=self.bfloat_fraction_width(operands[0].type),
                                         double_double=self.is_double_double(operands[0].type))
        if mask and op not in INT_TO_FLOAT_CASTS:
            fraction_width = self.bfloat_fraction_width(operands[0].type)
            double_double = self.is_double_double(operands[0].type)
            args = [self.poison_float_classes(arg,mask,fraction_width,double_double=double_double) for arg in args]
        if op in FLOAT_PRECISION_CASTS:
            result = self.floating_precision_cast(inst,operands[0].type,args[0])
            return self.poison_float_classes(result,mask,self.bfloat_fraction_width(inst.type))
        if op in FLOAT_MATH_OPS:
            fraction_width = self.bfloat_fraction_width(inst.type)
            if op=='fneg':
                data = args[0]
                double_double = self.is_double_double(inst.type)
                def negate(lane):
                    return self.floating_sign(lane,negate=True,double_double=double_double)
                result = tuple(map(negate,data)) if isinstance(data,tuple) else negate(data)
            elif op=='frem':
                result = self.floating_remainder(*args,self.float_arithmetic_modes[inst],
                                                 widened_binary32=inst in self.remainders_from_binary32,
                                                 fraction_width=fraction_width)
            else:
                result = self.floating_binary(op,*args,self.float_arithmetic_modes[inst],fraction_width=fraction_width)
            return self.poison_float_classes(result,mask,fraction_width,double_double=self.is_double_double(inst.type))
        if op in INT_FLOAT_CASTS:
            nneg = False
            if op=='uitofp':
                text = rhs_text(inst)
                flags = FAST_MATH_FLAGS.match(text)
                modifiers = text[flags.end():] if flags else text.removeprefix('uitofp').lstrip()
                nneg = modifiers.startswith('nneg ')
            input_mode = self.float_conversion_modes.get(inst,('ieee','ieee'))[1]
            result = self.integer_float_cast(op,args[0],operands[0].type,inst.type,nneg=nneg,input_mode=input_mode)
            return self.poison_float_classes(result,mask,self.bfloat_fraction_width(inst.type))
        arithmetic = {'add','sub','mul','udiv','sdiv','urem','srem','and','or','xor','shl','lshr','ashr',
                      'icmp','trunc','sext','zext'}
        if op in arithmetic:
            if inst.type.is_vector:
                elements = self.vector_elements(inst.type)
                return tuple(self.integer_instruction(inst,[x[i] for x in args],active,t) for i,t in enumerate(elements))
            return self.integer_instruction(inst,args,active,inst.type)
        if op in ('extractelement','insertelement'): return self.vector_element(op,inst.type,args)
        if op=='shufflevector':
            lanes = args[0]+args[1]
            element = self.vector_elements(inst.type)[0]
            return tuple(self.zero(element,1) if x.poison else lanes[c.known(x.value)]
                         for x in self.shuffle_mask(inst))
        if op=='bitcast': return self.bitcast(args[0],inst.type)
        if op in ('ptrtoint','ptrtoaddr','inttoptr'):
            capture = op!='ptrtoaddr' and inst not in self.address_only_casts
            result = self.pointer_cast(args[0],inst.type,capture_provenance=capture)
            return self.result_metadata(inst,result,active) if op=='inttoptr' else result
        if op == 'select':
            condition,a,b = args
            if isinstance(condition,tuple):
                return tuple(self.add_poison(self.mux(cond.value.bits[0],yes,no),cond.poison)
                             for cond,yes,no in zip(condition,a,b))
            result = self.mux(condition.value.bits[0],a,b)
            return self.add_poison(result,condition.poison)
        if op == 'freeze': return self.freeze(args[0])
        if op == 'getelementptr': return self.gep(inst,args)
        if op in ('load','store'):
            pointer = args[-1]
            alignment = re.search(r'\balign (\d+)',syntax_text(str(inst)))
            typ = inst.type if op=='load' else operands[0].type
            align = int(alignment[1]) if alignment else self.abi_alignment(typ)
            result = self.memory_access(pointer,typ,active,None if op=='load' else args[0],align,lifetime_load=op=='load')
            return self.result_metadata(inst,result,active) if op=='load' else result
        if op in ('extractvalue','insertvalue'):
            indices = aggregate_indices(inst)
            if op=='extractvalue':
                result = args[0]
                for index in indices: result = result[index]
                return result
            def replace(value, path):
                out = list(value)
                out[path[0]] = replace(out[path[0]],path[1:]) if len(path)>1 else args[1]
                return tuple(out)
            return replace(args[0],indices)
        raise LLVMError(f'unsupported instruction: {inst}')

    def integer_instruction(self, inst, args, active, result_type):
        c,op = self.c,inst.opcode
        if op in {'add','sub','mul','udiv','sdiv','urem','srem','and','or','xor','shl','lshr','ashr'}:
            return self.binary(inst,*args,active)
        if op == 'icmp':
            a,b = args
            comparison = ICMP_PREDICATE.search(syntax_text(str(inst)))
            predicate = comparison[2]
            if isinstance(a,Pointer):
                opaque = c.OR(self.stack_token(a),self.stack_token(b))
                if opaque!=0: self.flag('trap.stack_token_as_pointer',opaque,active)
                if self.virtual_pointers or comparison[1]:
                    x,y = (self.resize(self.pointer_address(p),self.pointer_width) for p in (a,b))
                if self.virtual_pointers:
                    if predicate in ('eq','ne'):
                        value = c.eq(x,y)
                        if predicate=='ne': value = c.NOT(value)
                    else:
                        if predicate[1:] in ('gt','le'): x,y = y,x
                        value = c.lt(x,y,predicate.startswith('s'))
                        if predicate[1:] in ('le','ge'): value = c.NOT(value)
                else:
                    if predicate not in ('eq','ne'): raise LLVMError('ordered pointer comparison is unsupported')
                    value = c.AND(c.eq(a.object,b.object),c.eq(a.offset,b.offset))
                    if predicate=='ne': value = c.NOT(value)
            elif predicate in ('eq','ne'):
                value = c.eq(a.value,b.value)
                if predicate=='ne': value = c.NOT(value)
            else:
                x,y = a.value,b.value
                if predicate[1:] in ('gt','le'): x,y = y,x
                value = c.lt(x,y,predicate.startswith('s'))
                if predicate[1:] in ('le','ge'): value = c.NOT(value)
            poison = c.OR(a.poison,b.poison)
            if comparison[1]:
                left,right = (x,y) if isinstance(a,Pointer) else (a.value,b.value)
                poison = c.OR(poison,c.XOR(left.bits[-1],right.bits[-1]))
            return Scalar(Value((value,)),poison,origins=self.value_origins(tuple(args)))
        if op in ('trunc','sext','zext'):
            a = args[0]
            width = integer_width(result_type)
            result = self.resize(a.value,width,op=='sext')
            poison = a.poison
            if op=='zext' and re.search(r'\bzext nneg\b',syntax_text(str(inst))):
                poison = c.OR(poison,a.value.bits[-1])
            if op=='trunc':
                for flag in sorted(integer_flags(inst) & {'nsw','nuw'}):
                    poison = c.OR(poison,c.NOT(c.eq(a.value,self.resize(result,a.value.width,flag=='nsw'))))
            return Scalar(result,poison,origins=a.origins)

    def shuffle_mask(self, inst):
        self.vector_elements(inst.type)
        scalable = 'vscale x ' if inst.type.type_kind.name=='scalable_vector' else ''
        typ = self.typed_source(f'<{scalable}{inst.type.element_count} x i32>')
        return self.constant(typ,self.untyped(typ,split_top(rhs_text(inst))[2]))

    def vector_element(self, op, typ, args):
        c = self.c
        vector,index = args[0],args[-1]
        size = len(vector)
        index_value = self.resize(index.value,max(index.value.width,size.bit_length()))
        if op=='extractelement':
            result = self.zero(typ,1)
            for i,lane in enumerate(vector): result = self.mux(c.eq(index_value,c.const(i,index_value.width)),lane,result)
            return self.add_poison(result,index.poison)
        invalid = c.OR(index.poison,c.NOT(c.lt(index_value,c.const(size,index_value.width))))
        return tuple(self.add_poison(self.mux(c.eq(index_value,c.const(i,index_value.width)),args[1],lane),invalid)
                     for i,lane in enumerate(vector))

    def bitcast(self, data, typ):
        lanes = data if isinstance(data,tuple) else (data,)
        if self.virtual_pointers and isinstance(lanes[0],Pointer): return data
        lanes = self.endian_order(lanes)
        bits = tuple(bit for lane in lanes for bit in lane.value.bits)
        poisons = tuple(lane.poison for lane in lanes for _ in lane.value.bits)
        types = self.endian_order(self.vector_elements(typ)) if typ.is_vector else [typ]
        out,offset = [],0
        for t in types:
            width = bit_width(t)
            poison = 0
            for bit in poisons[offset:offset+width]: poison = self.c.OR(poison,bit)
            position = 0
            origins = []
            for lane in lanes:
                if position<offset+width and position+lane.value.width>offset: origins.append(lane.origins)
                position += lane.value.width
            out.append(Scalar(Value(bits[offset:offset+width]),poison,origins=self.merge_origins(*origins)))
            offset += width
        return tuple(self.endian_order(out)) if typ.is_vector else out[0]

    def check_byte_cast(self, inst, operands):
        if (not self.byte_types or inst.opcode!='va_arg' or len(operands)!=1 or
                self.metadata_values(inst,BYTE_CAST_METADATA)):
            raise LLVMError('invalid byte cast metadata')
        source,target = operands[0].type,inst.type
        if not (is_byte_value_type(source) or is_byte_value_type(target)):
            raise LLVMError('a byte cast requires a byte source or destination')

        def shape(typ):
            lanes = self.vector_elements(typ) if typ.is_vector else (typ,)
            element = lanes[0]
            if element.is_pointer and str(element)!='ptr':
                raise LLVMError('byte casts require default-space pointers')
            width = self.pointer_width if element.is_pointer else bit_width(element)
            return len(lanes)*width,typ.type_kind.name=='scalable_vector'

        if shape(source)!=shape(target): raise LLVMError('byte casts require matching bit sizes and scalability')
        self.byte_casts.add(inst)

    def byte_cast(self, value, source, target, active):
        cells = self.pack(value,source)
        if is_byte_value_type(target): return self.unpack(cells,target,active)
        lanes = self.vector_elements(target) if target.is_vector else (target,)
        if lanes[0].is_pointer:
            result = tuple(self.pointer_from_byte_parts(cells[i*self.pointer_size:(i+1)*self.pointer_size],lane,active)
                           for i,lane in enumerate(lanes))
            return result if target.is_vector else result[0]
        # Conversion to a number strips pointer provenance in every lane.
        result = self.unpack(cells,target,active)
        if target.is_vector: return tuple(Scalar(lane.value,lane.poison) for lane in result)
        return Scalar(result.value,result.poison)

    def pointer_from_byte_parts(self, cells, element, active, *, typed_load=False):
        c = self.c
        cells = self.endian_order(cells)
        pointer,complete = self.match_pointer_bytes(cells,match_origins=self.virtual_pointers)
        poison = self.any_poison(tuple(cells))
        original = Pointer(pointer.object,pointer.offset,poison,pointer.origins)
        if complete==1: return original
        bits = Value(tuple(bit for cell in cells for bit in cell.value.bits))
        if self.virtual_pointers:
            origins = ()
            if typed_load:
                no_tags = c.NOT(self.any_pointer_byte(cells))
                origins = self.guard_origins(self.value_origins(tuple(cells)),no_tags)
            untagged = self.pointer_cast(Scalar(bits,poison,origins=origins),element)
        else:
            tag = self.any_pointer_byte(cells)
            invalid = (c.OR(tag,c.NOT(c.eq(bits,c.const(self.null_pointer_bits,self.pointer_width))))
                       if typed_load else tag)
            self.flag('trap.pointer_representation',c.AND(c.NOT(poison),c.AND(invalid,c.NOT(complete))),active)
            offset = c.add(self.resize(bits,64),c.const(self.null_pointer_bits,64),True)
            untagged = Pointer(c.const(0,32),offset,poison)
        return self.mux(complete,original,untagged)

    def add_poison(self, data, poison):
        if isinstance(data,tuple): return tuple(self.add_poison(x,poison) for x in data)
        if isinstance(data,Pointer): return Pointer(data.object,data.offset,self.c.OR(data.poison,poison),data.origins)
        if data.raw_bytes: return self.raw_byte_value(tuple(self.add_poison(cell,poison) for cell in data.raw_bytes))
        parts = tuple(self.add_poison(part,poison) for part in data.byte_parts)
        return Scalar(data.value,self.c.OR(data.poison,poison),data.provenance,data.origins,parts)

    def freeze(self, data):
        if isinstance(data,tuple): return tuple(self.freeze(x) for x in data)
        if isinstance(data,Pointer):
            return Pointer(self.c.mux(data.poison,self.c.const(0,32),data.object),
                           self.c.mux(data.poison,self.c.const(0,64),data.offset),
                           origins=self.guard_origins(data.origins,self.c.NOT(data.poison)) if data.origins else ())
        if data.raw_bytes: return self.raw_byte_value(tuple(self.freeze(cell) for cell in data.raw_bytes))
        c = self.c
        parts = tuple(self.freeze(part) for part in data.byte_parts)
        bits = (Value(tuple(part.value.bits[0] for part in parts)) if parts else
                c.mux(data.poison,c.const(0,data.value.width),data.value))
        tag = data.provenance
        if tag is not None:
            tag = PointerByte(tag.pointer,tag.lane,c.AND(tag.valid,c.NOT(data.poison)),tag.bit)
        origins = (self.value_origins(parts) if parts else
                   self.guard_origins(data.origins,c.NOT(data.poison)) if data.origins else ())
        return Scalar(bits,provenance=tag,origins=origins,byte_parts=parts)

    def byval_copy(self, pointer, typ, active, caller_frame):
        size = self.abi_size(typ)
        copied = self.allocate_bytes(size)
        # The hidden byval object belongs to the caller and outlives the callee.
        caller_frame.append(self.c.known(copied.object))
        self.memory_intrinsic('llvm.memcpy.p0.p0.i64',[
            copied,pointer,Scalar(self.c.const(size,64)),Scalar(self.c.const(0,1))],active)
        return copied

    def invoke(self, function, args, active=1, depth=1, *, copy_byval=True, call_contracts=('', ()), variadic_types=()):
        if self.symbol_key(function) not in self.musttail_functions:
            result,_ = self.invoke_frame(function,args,active,depth,copy_byval=copy_byval,
                                         call_contracts=call_contracts,variadic_types=variadic_types)
            return result

        root = TailFrame(function,list(args),active,call_contracts,variadic_types)
        layers = []
        pending = [root]
        for step in range(self.limits.max_tail_calls+1):
            if not pending: break
            layers.append(pending)
            targets = {} if step<self.limits.max_tail_calls else None
            for frame in pending:
                if frame.function.is_declaration:
                    active = self.normal(frame.active)
                    if active!=0:
                        frame.result = self.call_function(frame.function,frame.args,active,depth,
                                                          call_contracts=frame.contracts,variadic_types=frame.variadic_types)
                        frame.returned = self.normal(active)
                    self.release_frame_memory(frame.owned)
                else:
                    frame.result,frame.returned = self.invoke_frame(
                        frame.function,frame.args,frame.active,depth,copy_byval=frame is root and copy_byval,
                        call_contracts=frame.contracts,variadic_types=frame.variadic_types,tail_frame=frame,
                        tail_targets=targets)
                self.stop_unwinding(frame.nounwind,'undefined_behavior')
            pending = list(targets.values()) if targets else []

        # Transfers converge at the same callee and argument contracts. Route
        # results back through the call sites after the frames have retired.
        c = self.c
        for layer in reversed(layers):
            for frame in layer:
                for inst,enabled,target in frame.transfers:
                    returned = self.normal(c.AND(enabled,target.returned))
                    if returned==0: continue
                    prefix,_,_ = call_parts(inst)
                    value = self.call_argument(self.result_metadata(inst,target.result,returned),prefix,returned,
                                               typ=inst.type)
                    discarded = self.musttail_calls[inst]
                    if discarded is not None: value = self.operand(discarded,{})
                    header = self.function_header(frame.function)
                    result_type = frame.function.global_value_type.get_function_return()
                    value = self.call_argument(value,header[:callee_span(header)[0]],returned,
                                               float_attributes=frame.contracts[0],typ=result_type)
                    frame.result = self.mux(returned,value,frame.result)
                    frame.returned = c.OR(frame.returned,returned)
        return root.result

    def transfer_musttail(self, inst, env, active, frame, targets):
        c = self.c
        *values,callee = call_operands(inst)
        prefix,parameters,_ = call_parts(inst)
        args = [self.call_argument(self.operand(value,env),parameter,active,typ=value.type)
                for value,parameter in zip(values,parameters)]
        for index,attribute in enumerate(map(abi_attribute,parameters)):
            if not attribute or (attribute.kind not in ('inalloca','preallocated') and
                                 'swifterror' not in attribute.swift): continue
            incoming = self.function_signature(frame.function)[4]
            valid = 0
            if index<len(incoming) and incoming[index]==attribute:
                valid = self.same_argument_pointer(args[index],frame.args[index])
            self.flag('trap.undefined_behavior',c.NOT(valid),active)
            active = c.AND(active,valid)
        variadic_types = self.variadic_argument_types.get(inst,())
        if parameters and parameters[-1]=='...':
            fixed = len(self.function_signature(frame.function)[1])
            args.extend(frame.args[fixed:])
            parameters = parameters[:-1]+list(frame.contracts[1][fixed:])
            variadic_types += frame.variadic_types

        name = self.direct_call_name(callee)
        if name:
            candidates = [(self.functions[name],active)]
        else:
            pointer = self.operand(callee,env)
            at_entry = c.NOT(c.OR(pointer.poison,c.nonzero(pointer.offset)))
            candidates = []
            valid = 0
            for target in self.call_targets.get(inst,()):
                hit = c.AND(at_entry,c.eq(pointer.object,c.const(self.function_ids[self.symbol_key(target)],32)))
                valid = c.OR(valid,hit)
                candidates.append((target,c.AND(active,hit)))
            self.flag('trap.invalid_indirect_call',c.NOT(valid),active)

        nounwind = (re.search(r'\bnounwind\b',mask_strings(self.function_attributes.get(frame.function,''))) or
                    any(re.search(r'\bnounwind\b',mask_strings(attr.decode())) for attr in inst.attributes))
        contracts = prefix,tuple(parameters)
        for target,enabled in candidates:
            if enabled==0: continue
            if targets is None:
                self.flag('limit.tail_calls',enabled)
                continue
            key = target,contracts,variadic_types
            existing = targets.get(key)
            if existing is None:
                existing = targets[key] = TailFrame(target,list(args),enabled,contracts,variadic_types)

            for i,(arg,parameter) in enumerate(zip(args,parameters)):
                attribute = abi_attribute(parameter)
                if attribute and attribute[0]=='byval':
                    size = self.abi_size(self.abi_type(attribute))
                    if i not in existing.byval_slots:
                        slot = self.allocate_bytes(size,enabled)
                        identity = c.known(slot.object)
                        existing.owned.append(identity)
                        existing.byval_slots[i] = slot
                    else:
                        slot = existing.byval_slots[i]
                        identity = c.known(slot.object)
                        self.alive[identity] = c.OR(self.alive[identity],enabled)
                    self.memory_intrinsic('llvm.memcpy.p0.p0.i64',
                                          [slot,arg,Scalar(c.const(size,64)),Scalar(c.const(0,1))],enabled)
                    existing.args[i] = slot
                else:
                    existing.args[i] = self.mux(enabled,arg,existing.args[i])
            existing.active = c.OR(existing.active,enabled)
            existing.nounwind = c.OR(existing.nounwind,enabled if nounwind else c.AND(enabled,frame.nounwind))
            frame.transfers.append((inst,enabled,existing))

    def release_frame_memory(self, owned):
        for identity in owned:
            del self.memory[identity]
            self.mips_vararg_stack_offsets.pop(identity,None)
            self.alive.pop(identity,None)
            self.stack_live.pop(identity,None)
            self.stack_alloca_available.pop(identity,None)

    def invoke_frame(self, function, args, active, depth, *, copy_byval, call_contracts, variadic_types,
                     tail_frame=None, tail_targets=None):
        active = self.normal(active)
        c = self.c
        result_type = function.global_value_type.get_function_return()
        result = self.zero(result_type)
        owned = tail_frame.owned if tail_frame is not None else []
        if active == 0:
            self.release_frame_memory(owned)
            return result,0
        if self.resolving_ifuncs and self.symbol_key(function) in self.checking_functions:
            raise LLVMError('ifunc resolver calls a function whose validation is in progress')
        if depth > self.limits.max_call_depth:
            self.flag('limit.call_depth',active)
            return result,0
        blocks = list(function.blocks)
        instructions = {b:list(b.instructions) for b in blocks}
        header = self.function_header(function)
        return_attributes = header[:callee_span(header)[0]]
        call_return,call_parameters = call_contracts
        env = dict(zip(function.arguments,args))
        incoming_byval = []
        swift_context = None
        for i,(parameter,arg) in enumerate(zip(function.arguments,args)):
            attributes = ' '.join(x.decode() for x in parameter.attributes)
            attribute = abi_attribute(attributes)
            if attribute and attribute[1] is not None:
                typ = self.abi_type(attribute)
                if attribute[0]=='byval' and copy_byval:
                    arg = self.byval_copy(arg,typ,active,self.frames[-1])
                elif attribute[0] in ('byref','sret'):
                    self.abi_pointer_contract(arg,typ,attributes,active,writable=attribute[0]=='sret')
                if attribute[0]=='byval' and tail_frame is not None:
                    incoming_byval.append(c.known(arg.object))
            caller = call_parameters[i] if i<len(call_parameters) else ''
            env[parameter] = self.call_argument(arg,attributes,active,float_attributes=caller,typ=parameter.type)
            if attribute and 'swiftasync' in attribute.swift:
                swift_context = env[parameter]
        for block in blocks:
            for inst in instructions[block]:
                if inst in self.preallocated_setups: env[inst] = Scalar(c.const(0,32),1)
                elif str(inst.type)!='void': env[inst] = self.zero(inst.type,1)
        self.frames.append(owned)
        variadic_frame = 0
        if function.global_value_type.is_function_vararg:
            variadic_frame = self.next_variadic_frame
            self.next_variadic_frame += 1
            _,fixed_types,convention,_,_ = self.function_signature(function)
            fixed_count = len(fixed_types)
            abi = self.va_list_abi_for_cc(convention)
            if self.symbol_key(function) in self.abi_va_start_functions:
                if abi=='sysv':
                    self.variadic_frames[variadic_frame] = self.sysv_argument_area(
                        function,args,variadic_types,call_parameters,active,owned)
                elif abi=='ppc32':
                    self.variadic_frames[variadic_frame] = self.ppc32_argument_area(
                        function,args,variadic_types,call_parameters,active,owned)
                elif abi=='systemz':
                    self.variadic_frames[variadic_frame] = self.systemz_argument_area(
                        function,args,variadic_types,call_parameters,active,owned)
                elif abi=='aapcs64':
                    self.variadic_frames[variadic_frame] = self.aapcs64_argument_area(
                        function,args,variadic_types,call_parameters,active,owned)
                elif abi in REGISTER_SAVE_VA_LIST_ABIS:
                    self.variadic_frames[variadic_frame] = self.register_save_argument_area(
                        function,args,variadic_types,call_parameters,active,owned)
                elif abi=='darwin_arm64':
                    self.variadic_frames[variadic_frame] = self.darwin_arm64_argument_area(
                        function,args,variadic_types,active,owned)
                elif abi=='windows_arm64':
                    self.variadic_frames[variadic_frame] = self.windows_arm64_argument_area(
                        function,args,variadic_types,call_parameters,active,owned)
                elif abi in HEXAGON_VA_LIST_ABIS:
                    self.variadic_frames[variadic_frame] = self.hexagon_argument_area(
                        function,args,variadic_types,call_parameters,active,owned,abi=='hexagon_musl')
                elif abi in STACK_VA_LIST_ABIS:
                    self.variadic_frames[variadic_frame] = self.stack_argument_area(
                        function,args,variadic_types,call_parameters,active,owned,abi)
                else:
                    self.variadic_frames[variadic_frame] = self.win64_argument_area(
                        args[fixed_count:],variadic_types,active,owned)
            elif abi=='portable':
                self.variadic_frames[variadic_frame] = tuple(zip(variadic_types,args[fixed_count:]))
        self.variadic_frame_stack.append(variadic_frame)
        allocations,preallocated = {},{}
        if queries := self.swift_async_context_calls.get(function):
            typ = queries[0].type
            slot = self.allocate_bytes(self.abi_size(typ),active)
            owned.append(c.known(slot.object))
            self.memory_access(slot,typ,active,self.zero(typ) if swift_context is None else swift_context)
            allocations.update(dict.fromkeys(queries,slot))
        for inst in instructions[blocks[0]]:
            if (inst.opcode=='alloca' and inst not in self.inalloca_allocations and
                    list(inst.operands)[0].value_kind.name=='constant_int'):
                allocations[inst] = self.allocate(inst)
                owned.append(c.known(allocations[inst].object))
        edges = {(None,blocks[0]):active}
        landing_values = {}
        returned = 0
        for tick in range(self.limits.max_steps):
            if not any(v != 0 for v in edges.values()): break
            previous = env
            env = dict(previous)
            next_edges = {}
            next_landing_values = {}
            for block in blocks:
                incoming = [(src,v) for (src,dst),v in edges.items() if dst==block]
                enabled = 0
                for _,v in incoming: enabled = c.OR(enabled,v)
                enabled = self.normal(enabled)
                if enabled == 0: continue
                local = dict(previous)
                phis = {}
                for inst in instructions[block]:
                    if inst.opcode != 'phi': continue
                    value = self.zero(inst.type,1)
                    for operand,src in zip(inst.operands,inst.incoming_blocks):
                        edge = edges.get((src,block),0)
                        if edge != 0: value = self.mux(edge,self.operand(operand,previous),value)
                    phis[inst] = value
                local.update(phis)
                for inst in instructions[block]:
                    enabled = self.normal(enabled)
                    if enabled==0: break
                    self.lowered += 1
                    if self.lowered > self.limits.max_lowered_instructions:
                        raise ResourceLimit('max_lowered_instructions exceeded')
                    op = inst.opcode
                    operands = list(inst.operands)
                    def edge(dst, predicate):
                        key = (block,dst)
                        next_edges[key] = c.OR(next_edges.get(key,0),c.AND(enabled,predicate))
                    if op == 'phi': pass
                    elif inst in self.musttail_calls:
                        self.transfer_musttail(inst,local,enabled,tail_frame,tail_targets)
                        break
                    elif inst in self.inline_assembly:
                        value,successors = self.lower_inline_asm(inst,local,enabled)
                        if value is not None: local[inst] = value
                        if op!='call':
                            for dst,predicate in successors: edge(dst,predicate)
                    elif op=='invoke':
                        normal,unwind = operands[-3:-1]
                        pad = next(candidate for candidate in instructions[unwind] if candidate.opcode!='phi')
                        self.exception_continuations.append((enabled,pad))
                        local[inst] = self.instruction(inst,local,enabled,depth,allocations,preallocated)
                        normal_edge = self.normal(enabled)
                        if self.unwinding!=0:
                            routed,payload = self.route_exception(pad,self.live(enabled))
                            if routed!=0:
                                next_edges[block,unwind] = routed
                                next_landing_values[block,unwind] = payload
                        self.exception_continuations.pop()
                        enabled = normal_edge
                        edge(normal,1)
                    elif op=='landingpad':
                        value = self.zero(inst.type,1)
                        for source,predicate in incoming:
                            if (source,block) in landing_values:
                                value = self.mux(predicate,landing_values[source,block],value)
                        local[inst] = value
                    elif op=='resume':
                        handle,selector = self.operand(operands[0],local)
                        pointer = self.exception_payload(handle)
                        valid = 0
                        for identity,hit in self.exception_hits(pointer,flights=True):
                            valid = c.OR(valid,c.AND(hit,self.exception_flights[identity].propagating))
                        valid = c.AND(valid,c.NOT(selector.poison))
                        self.flag('trap.undefined_behavior',c.NOT(valid),enabled)
                        self.raise_exception(pointer,c.AND(enabled,valid),resumed=True)
                    elif op == 'br':
                        if len(operands)==1: edge(operands[0],1)
                        else:
                            condition = self.operand(operands[0],local)
                            self.flag('trap.undefined_behavior',condition.poison,enabled)
                            edge(operands[2],condition.value.bits[0])
                            edge(operands[1],c.NOT(condition.value.bits[0]))
                    elif op == 'switch':
                        condition = self.operand(operands[0],local)
                        self.flag('trap.undefined_behavior',condition.poison,enabled)
                        taken = 0
                        for constant,dst in self.switch_cases[inst]:
                            hit = c.eq(condition.value,c.const(constant,condition.value.width))
                            edge(dst,hit); taken = c.OR(taken,hit)
                        edge(operands[1],c.NOT(taken))
                    elif op=='indirectbr':
                        pointer = self.operand(operands[0],local)
                        targets = self.indirect_branches[inst]
                        self.lowered += len(targets)
                        if self.lowered>self.limits.max_lowered_instructions:
                            raise ResourceLimit('max_lowered_instructions exceeded')
                        valid = 0
                        for target in targets:
                            address = self.block_pointer(self.symbol_key(function),self.block_key(target))
                            hit = c.AND(c.eq(pointer.object,address.object),c.NOT(c.nonzero(pointer.offset)))
                            hit = c.AND(hit,c.NOT(pointer.poison))
                            valid = c.OR(valid,hit)
                            edge(target,hit)
                        self.flag('trap.invalid_indirect_branch',c.OR(pointer.poison,c.NOT(valid)),enabled)
                    elif op == 'ret':
                        value = self.operand(operands[0],local) if operands else ()
                        value = self.call_argument(value,return_attributes,enabled,float_attributes=call_return,
                                                   typ=result_type)
                        result = self.mux(enabled,value,result)
                        if tail_frame is not None: returned = c.OR(returned,enabled)
                    elif op == 'unreachable': self.flag('trap.undefined_behavior',1,enabled)
                    else: local[inst] = self.instruction(inst,local,enabled,depth,allocations,preallocated)
                    if str(inst.type)!='void': env[inst] = self.mux(enabled,local[inst],previous[inst])
            edges = next_edges
            landing_values = next_landing_values
        remaining = 0
        for v in edges.values(): remaining = c.OR(remaining,v)
        self.flag('limit.block_steps',self.live(remaining))
        if incoming_byval and tail_frame.transfers:
            transferred = c.nonzero(Value(tuple(enabled for _,enabled,_ in tail_frame.transfers)))
            for identity in incoming_byval:
                self.alive[identity] = c.AND(self.alive[identity],c.NOT(transferred))
        self.release_frame_memory(owned)
        self.frames.pop()
        self.variadic_frame_stack.pop()
        if variadic_frame: self.variadic_frames.pop(variadic_frame,None)
        if self.unwinding!=0 and re.search(r'\bnounwind\b',mask_strings(self.function_attributes.get(function,''))):
            self.stop_unwinding(active,'undefined_behavior')
        return result,returned


@dataclass
class TailFrame:
    function: llvm.ValueRef
    args: list
    active: int
    contracts: tuple
    variadic_types: tuple
    owned: list[int] = field(default_factory=list)
    byval_slots: dict[int, Pointer] = field(default_factory=dict)
    transfers: list = field(default_factory=list)
    nounwind: int = 0
    result: object = None
    returned: int = 0


@dataclass(frozen=True)
class ExceptionBase:
    type_id: int
    offset: int
    virtual: bool
    public: bool
    relative: bool


@dataclass(frozen=True)
class ExceptionPointerType:
    pointee: int
    flags: int
    context: int | None = None


@dataclass
class ExceptionAllocation:
    type_id: Value
    destructor: Pointer
    references: Value


@dataclass
class ExceptionFlight:
    primary: Pointer
    type_id: Value
    catch_pointer: Pointer
    live: int = 0
    propagating: int = 0
    unexpected: Pointer | None = None
    selector: Value | None = None


@dataclass
class Program:
    circuit: Circuit
    results: list[Value]
    flags: dict[str,int]
    parameter_types: list[str]
    result_types: list[str]
    metadata: dict


def compile_ir(source, *, function=None, limits=None, optimize=False, pointer_model='opaque', float_entry=False):
    """Lower a closed module with optional virtual pointers and floating entry types."""
    if pointer_model not in ('opaque','virtual'): raise LLVMError("pointer_model must be 'opaque' or 'virtual'")
    limits = limits or Limits()
    module = parse(source)
    lowerings = []
    try:
        return compile_module(module,function,limits,optimize,lowerings,pointer_model,float_entry=float_entry)
    finally:
        # LLVM contexts must outlive their modules, including on exceptions
        # retained by Python tracebacks/GC. Dispose modules explicitly in order.
        for lowering in lowerings:
            for helper in lowering.type_modules: helper.close()
            lowering.layout.close()
        module.close()


def compile_module(module, function, limits, optimize, lowerings, pointer_model='opaque', *, float_entry=False):
    lowering = Lowering(module,limits,pointer_model)
    lowerings.append(lowering)
    definitions = [f for f in module.functions if not f.is_declaration]
    entry_symbols = lowering.functions.keys() | lowering.aliases.keys() | lowering.ifuncs.keys()
    if function is None:
        if len(definitions)!=1: raise LLVMError('select an entry function with --function')
        function = lowering.symbol_key(definitions[0])
    elif function not in entry_symbols:
        if function.startswith('@'): function = lowering.global_name(function)
        else:
            named = named_symbol_key(function)
            if named in entry_symbols: function = named
            else: function = '@'+function if function.isdecimal() else named
    if function not in entry_symbols:
        raise LLVMError(f'entry function not found: {symbol_spelling(function)}')
    entry = lowering.function_symbol(function)
    if function in lowering.aliases and lowering.aliases[function][1][0]!=str(entry.global_value_type):
        raise LLVMError('entry alias type must match its resolved function type')
    entry_vscale_bounds = lowering.function_vscale_bounds(entry)
    lowering.entry_vscale_bounds = entry_vscale_bounds
    lowering.prepare(entry)  # Validate initializers and the closed indirect call graph before optimization.
    custom_library_definitions = sorted(lowering.symbol_key(f) for f in definitions
                                        if lowering.symbol_key(f) in LIBRARY_SIGNATURES)
    # LLVM's libcall simplifier can replace even a defined library function
    # with standard libc behavior. llvmlite exposes no per-module TLI override;
    # preserve these bodies by bypassing the optional LLVM pass pipeline.
    # LLVM 20 alias analysis also misses histogram writes through pointer vectors.
    # SROA can expose atomic-copy or annotated pointer payloads as integer views
    # in opaque mode. Numeric byte representations are available in virtual mode.
    # LLVM 20's passes expect IR that its verifier accepts.
    # A scalar load/store in place of a byte copy of packed vector memory
    # merges poison and pointer origins from otherwise independent lanes.
    # InstCombine can fold comparisons against an ifunc before its ELF
    # resolver supplies the actual address for the closed module.
    # Libcall folds can erase calls to unresolved weak symbols before the
    # closed-module null target produces its diagnostic.
    # InstCombine can replace a flagged GEP with integers that omit index
    # truncation and intermediate address no-wrap checks.
    # It can also drop samesign when rewriting a pointer comparison.
    # InstCombine can truncate an overflowing constant vscale to a defined value.
    # Before LLVM 22 the GEP-to-integer fold can build an add with mismatched
    # operand widths when pointer indices are narrower than pointers.
    # Pointer casts carrying ptrtoaddr through older readers have distinct provenance.
    # An inferred layout can change the index width required by a native ptrtoaddr.
    # A normalized layout hides the target's nonzero null representation from passes.
    # Treat assume bundle promises as runtime checks before LLVM can use them as proofs.
    # Lower floating operations directly from the checked IR and its denormal settings.
    # LLVM can remove a masked operation whose call-site contract we trap on.
    # LLVM's optional pipeline does not run the LTO type-metadata passes.
    # SROA may remove intervening allocations that determine inalloca stack order.
    # Keep preallocated argument setup and cleanup explicit for lowered bundles.
    # Older pass pipelines cannot honor the noipa analysis boundary.
    # The byte carriers provide type identity but have a different LLVM storage size.
    optimization_skipped = ({'reason':'byte-types'} if lowering.byte_types else {'reason':'noipa'} if lowering.noipa else
                            {'reason':'custom-library-definitions','functions':custom_library_definitions}
                            if custom_library_definitions else {'reason':'overaligned-vector-gep'}
                            if lowering.overaligned_vector_gep else {'reason':'histogram-memory-effects'}
                            if lowering.histogram_intrinsics else {'reason':'atomic-memory-pointer-payloads'}
                            if lowering.atomic_memory_intrinsics and not lowering.virtual_pointers else {'reason':'vector-atomic-verification'}
                            if getattr(module,'_llvmfont_vector_atomics',False) else {'reason':'vector-atomic-rmw'}
                            if lowering.atomic_vector_rmws else {'reason':'annotation-pointer-payloads'}
                            if lowering.annotation_intrinsics and not lowering.virtual_pointers and
                               (lowering.pointer_storage_used or lowering.pointer_memory_used) else {'reason':'packed-vector-memory'}
                            if lowering.packed_vector_memory_used else {'reason':'ifunc-resolution'}
                            if lowering.resolved_ifuncs else {'reason':'unresolved-weak-symbols'}
                            if lowering.unresolved_weak_used else {'reason':'vscale-overflow-poison'}
                            if any(scale.bit_length()>integer_width(inst.type)
                                   for inst,scale in lowering.vscale_calls.items()) else {'reason':'gep-no-wrap'}
                            if lowering.standalone_gep_flags_used else {'reason':'pointer-samesign'}
                            if lowering.pointer_samesign_used else {'reason':'nonzero-null-pointer'}
                            if lowering.null_pointer_bits else {'reason':'assume-bundle-contracts'}
                            if any(lowering.assumptions.values()) or getattr(module,'_llvmfont_runtime_assumes',False)
                            else {'reason':'narrow-pointer-indices'}
                            if lowering.pointer_index_width<lowering.pointer_width and llvm.llvm_version_info<(22,)
                            else {'reason':'ptrtoaddr-provenance'} if lowering.address_only_casts
                            else {'reason':'ptrtoaddr-inferred-layout'}
                            if lowering.native_address_cast_used and not module.data_layout and lowering.pointer_index_width!=64
                            else {'reason':'variadic-calls'}
                            if lowering.variadic_ir_used else {'reason':'inalloca-stack-order'}
                            if lowering.inalloca_calls or lowering.inalloca_allocations else {'reason':'preallocated-arguments'}
                            if lowering.preallocated_setups else {'reason':'exception-handling'}
                            if lowering.exceptions_used else {'reason':'type-metadata'}
                            if lowering.type_checks else {'reason':'sizeless-lifetime-markers'}
                            if lowering.sizeless_lifetime_allocas else {'reason':'floating-bit-operations'}
                            if lowering.floating_bits_used else {'reason':'masked-memory-call-contracts'}
                            if lowering.masked_call_contracts_used else None)
    target = None
    if optimize and optimization_skipped is None:
        triple = module.triple
        if triple in ('','unknown-unknown-unknown'): triple = llvm.get_default_triple()
        llvm.initialize_all_targets()
        llvm.initialize_all_asmprinters()
        try:
            target = llvm.Target.from_triple(triple)
        except RuntimeError:
            optimization_skipped = {'reason':'target-unavailable','triple':triple}
    optimized = target is not None
    if optimized:
        # Passes must use the same fallback layout as circuit lowering. LLVM's
        # empty layout gives wide integers different aggregate/GEP spacing.
        if not module.data_layout: module.data_layout = str(lowering.layout)
        with target.create_target_machine() as machine:
            with llvm.create_pipeline_tuning_options(speed_level=1) as options:
                with llvm.create_pass_builder(machine,options) as builder:
                    with llvm.create_new_module_pass_manager() as passes:
                        passes.add_sroa_pass()
                        passes.add_instruction_combine_pass()
                        passes.add_simplify_cfg_pass()
                        passes.run(module,builder)
        module.verify()
        lowering = Lowering(module,limits,pointer_model,relative_addresses=lowering.relative_addresses)
        lowerings.append(lowering)
        entry = lowering.function_symbol(function)
        lowering.entry_vscale_bounds = entry_vscale_bounds
        lowering.prepare(entry)
    args,parameter_types,parameter_names,result_buffer,adapter = lowering.entry_arguments(entry,float_entry=float_entry)
    for item in lowering.initializers:
        lowering.invoke(lowering.functions[item['function']],[])
        lowering.stop_unwinding(1,'uncaught_exception')
    result = lowering.invoke(entry,args,copy_byval=False)
    lowering.stop_unwinding(1,'uncaught_exception')
    if result_buffer:
        pointer,typ = result_buffer
        result = lowering.memory_access(pointer,typ,lowering.live(1))
    lowering.finish_module()
    lowering.stop_unwinding(1,'uncaught_exception')
    lowering.check_compact_address_space()
    lowering.flag('trap.poison_result',lowering.any_poison(result),lowering.live(1))
    results = []
    entry_width = bit_width if float_entry else integer_width
    def flatten(value, typ, path=()):
        if isinstance(value,tuple):
            if str(typ)=='void': return
            start = len(results)
            for i,(x,t) in enumerate(zip(value,lowering.aggregate_elements(typ))): flatten(x,t,path+(i,))
            if typ.is_vector:
                adapter.setdefault('vector_results',[]).append({
                    'type':rewrite_byte_carriers(str(typ),prefix='b'),'path':list(path),
                    'results':list(range(start,len(results))),'order':'lane-first'})
        elif isinstance(value,Pointer): raise LLVMError('pointer results are unsupported')
        else:
            if byte_width(typ):
                if value.raw_bytes and not lowering.virtual_pointers:
                    c = lowering.c
                    tag = lowering.any_pointer_byte(value.raw_bytes)
                    if tag!=0:
                        lowering.flag('trap.pointer_as_integer',c.AND(tag,c.NOT(value.poison)),lowering.live(1))
            else:
                entry_width(typ)
            start = len(results)
            for offset in range(0,value.value.width,64): results.append(Value(value.value.bits[offset:offset+64]))
            if str(typ) in FLOAT_BIT_WIDTHS:
                adapter.setdefault('float_results',[]).append({'result':start,'path':list(path),'type':str(typ)})
            elif value.value.width>64:
                adapter.setdefault('wide_results',[]).append({
                    'type':str(typ) if str(typ) in EXTENDED_FLOAT_TYPES else f'i{value.value.width}',
                    'path':list(path),'results':list(range(start,len(results))),
                    'order':'least-significant-first'})
    flatten(result,result_buffer[1] if result_buffer else entry.global_value_type.get_function_return())
    limit_values = dict(vars(limits))
    if not lowering.heap_runtime_used: limit_values.pop('max_heap_alloc_bytes')
    if not lowering.musttail_calls: limit_values.pop('max_tail_calls')
    lifecycle = bool(lowering.destructors or lowering.destructor_runtime_used or lowering.dso_handle_used)
    if not lifecycle:
        for key in ('max_destructors','max_finalizer_steps'): limit_values.pop(key)
    return Program(lowering.c,results,lowering.flags,parameter_types,
                   [f'i{x.width}' for x in results],
                   {'language':'llvm','llvm_subset':'bounded-integer-v1','function':function,
                    'parameters':parameter_names,
                    'llvm_version':list(llvm.llvm_version_info), 'optimized':optimized,
                    **({'byte_order':'big'} if lowering.big_endian else {}),
                    **({'pointer_width':lowering.pointer_width} if lowering.pointer_width!=64 else {}),
                    **({'pointer_index_width':lowering.pointer_index_width} if lowering.pointer_index_width<64 else {}),
                    **({'optimization_skipped':optimization_skipped} if optimize and optimization_skipped else {}),
                    'limits':limit_values, 'lowered_instructions':lowering.lowered,
                    **({'destructor_runtime':'bounded-shape-local-v1','destructor_order':'reverse-registration-then-module-priority',
                        'destructor_targets':{str(arity):[lowering.symbol_key(f) for f in targets]
                                              for arity,targets in sorted(lowering.destructor_targets.items())}}
                       if lifecycle else {}),
                    **({'thread_destructor_runtime':'bounded-shape-local-v1',
                        'destructor_order':'thread-local-then-reverse-registration-then-module-priority'}
                       if lowering.thread_destructor_runtime_used else {}),
                    **({'destructors':lowering.destructors} if lowering.destructors else {}),
                    **({'dso_handle':'shape-local-token'} if lowering.dso_handle_used else {}),
                    **({'entry_abi':adapter} if adapter else {}),
                    **({'global_state':'fresh-per-shape','mutable_globals':sorted(lowering.mutable_globals)}
                       if lowering.mutable_globals else {}),
                    **({'thread_local_storage':'fresh-per-shape','thread_local_globals':dict(sorted(lowering.thread_local_globals.items()))}
                       if lowering.thread_local_globals else {}),
                    **({'pointer_model':'virtual-provenance-v1','virtual_address_shift':lowering.address_shift,
                        'pointer_origin_limit':256} if lowering.virtual_pointers else {}),
                    **({'virtual_address_region_shift':lowering.address_shift+lowering.address_identity_bits}
                       if lowering.compact_addresses and lowering.virtual_pointers else {}),
                    **({'type_metadata':'closed-module'} if lowering.type_checks else {}),
                    **({'pointer_memory':'virtual-provenance-v1' if lowering.virtual_pointers else 'opaque-provenance-v1'}
                       if lowering.pointer_memory_used else {}),
                    **({'atomic_memory_model':'single-thread-per-shape'} if lowering.atomic_memory_used else {}),
                    **({'atomic_memory_intrinsics':sorted(lowering.atomic_memory_intrinsics)}
                       if lowering.atomic_memory_intrinsics else {}),
                    **({'heap_memory_model':'bounded-fresh-identities-v1','heap_zero_size':'null',
                        'heap_realloc':'always-move','heap_uninitialized':'zero-refinement'}
                       if lowering.heap_runtime_used else {}),
                    **({'cxx_allocation_model':'itanium-heap-v1','cxx_new_zero_size':'unique-nonnull',
                        'cxx_max_alignment':1<<32} if lowering.cxx_heap_used else {}),
                    **({'cxx_nothrow_model':'bounded-null-failure-v1'} if lowering.cxx_nothrow_used else {}),
                    **({'cxx_nothrow_object':'module-local-tag-v1'} if lowering.cxx_nothrow_object_used else {}),
                    **({'cxx_placement_model':'nonallocating-identity-v1'} if lowering.cxx_placement_used else {}),
                    **({'cxx_guard_runtime':'single-thread-guard64'} if lowering.cxx_guards_used else {}),
                    **({'fixed_point_model':'scaled-integer-v1'} if lowering.fixed_point_used else {}),
                    **({'termination_model':'trap-stops-shape-v1','terminating_calls':sorted(lowering.terminators_used)}
                       if lowering.terminators_used else {}),
                    **({'ubsantrap_codes':sorted(lowering.ubsantrap_codes)} if lowering.ubsantrap_codes else {}),
                    **({'passthrough_intrinsics':sorted(lowering.passthrough_intrinsics)} if lowering.passthrough_intrinsics else {}),
                    **({'linker_relocation_symbols':sorted(lowering.linker_relocation_symbols)}
                       if lowering.linker_relocation_symbols else {}),
                    **({'annotation_model':'identity-and-local-marker-v1','annotation_intrinsics':sorted(lowering.annotation_intrinsics)}
                       if lowering.annotation_intrinsics else {}),
                    **({'floating_bits_model':'ieee-binary32-64-integer-entry-v1',
                        'floating_bit_intrinsics':sorted(lowering.floating_bit_intrinsics)}
                       if lowering.floating_bits_used else {}),
                    **({'fenv_library_calls':sorted(lowering.c_fenv_calls)} if lowering.c_fenv_calls else {}),
                    **({'floating_exception_status':'ieee-sticky-masked-v1'}
                       if (lowering.float_exception_ops or C_FP_STATUS_LIBRARY.keys() & lowering.c_fenv_calls or
                           C_FP_ENVIRONMENT_LIBRARY.keys() & lowering.c_fenv_calls or
                           any(name in X86_MXCSR_INTRINSICS or name in LOONGARCH_FCSR_INTRINSICS or name in ARM_FP_REGISTER_INTRINSICS or
                               name in AARCH64_FP_SYSREG_INTRINSICS or FP_ENVIRONMENT_INTRINSIC.fullmatch(name)
                               for name in lowering.floating_bit_intrinsics))
                       else {}),
                    **({'invariant_model':'conservative-regions-v1','invariant_intrinsics':sorted(lowering.invariant_intrinsics),
                        'invariant_regions':len(lowering.invariant_regions),'invariant_ends':len(lowering.invariant_ends)}
                       if lowering.invariant_intrinsics else {}),
                    **({'noalias_scope_model':'conservative-noop-v1',
                        'noalias_scope_declarations':len(lowering.noalias_scope_declarations),
                        'noalias_scopes':len(lowering.noalias_scopes),'noalias_domains':len(lowering.noalias_domains)}
                       if lowering.noalias_scope_declarations else {}),
                    **({'constant_query_model':'manifest-ir-constants','constant_query_intrinsics':sorted(lowering.constant_query_intrinsics)}
                       if lowering.constant_query_intrinsics else {}),
                    **({'check_control_policy':'enable-checks-widenable-true',
                        'check_control_intrinsics':sorted(lowering.check_control_intrinsics)} if lowering.check_control_intrinsics else {}),
                    **({'runtime_check_kinds':sorted(lowering.runtime_check_kinds)} if lowering.runtime_check_kinds else {}),
                    **({'ubsan_check_kinds':sorted(lowering.ubsan_check_kinds)} if lowering.ubsan_check_kinds else {}),
                    **({'dynamic_lifetime_model':'whole-object-bounded-stack-v1'} if lowering.dynamic_lifetime_used else {}),
                    **({'inrange_gep':'assumption-only'} if lowering.inrange_gep_used else {}),
                    **({'inert_personality_functions':sorted(lowering.inert_personality_functions)}
                       if lowering.inert_personality_functions else {}),
                    **({'exception_handling':'itanium-cxx'} if lowering.exceptions_used else {}),
                    **({'dynamic_cast':'itanium-cxx'} if lowering.dynamic_cast_used else {}),
                    **({'vector_structure_intrinsics':sorted(lowering.vector_structure_intrinsics)}
                       if lowering.vector_structure_intrinsics else {}),
                    **({'scalable_vector_scale':lowering.entry_vscale_bounds[0]} if lowering.scalable_vectors_used else {}),
                    **({'vector_length_policy':('min-count-scaled-vf' if lowering.scaled_vector_lengths else 'min-count-vf'),
                        'vector_length_intrinsics':sorted(lowering.vector_length_intrinsics)}
                       if lowering.vector_length_intrinsics else {}),
                    **({'vscale_values':sorted(set(lowering.vscale_calls.values()))}
                       if lowering.vscale_calls else {}),
                    **({'vector_search_intrinsics':sorted(lowering.vector_search_intrinsics)}
                       if lowering.vector_search_intrinsics else {}),
                    **({'partial_reduction_intrinsics':sorted(lowering.partial_reduction_intrinsics)}
                       if lowering.partial_reduction_intrinsics else {}),
                    **({'matrix_intrinsics':sorted(lowering.matrix_intrinsics)} if lowering.matrix_intrinsics else {}),
                    **({'histogram_intrinsics':sorted(lowering.histogram_intrinsics)} if lowering.histogram_intrinsics else {}),
                    **({'vp_intrinsics':sorted(lowering.vp_intrinsics)} if lowering.vp_intrinsics else {}),
                    **({'block_address_model':'function-local-labels-v1',
                        'block_addresses':{name:{label:identity for (owner,label),identity in sorted(lowering.block_ids.items()) if owner==name}
                                           for name in sorted({owner for owner,_ in lowering.block_ids})}}
                       if lowering.block_ids else {}),
                    **({'indirect_branches':[{'function':lowering.symbol_key(inst.function),
                                              'targets':[lowering.block_key(b) for b in targets]}
                                             for inst,targets in lowering.indirect_branches.items()]}
                       if lowering.indirect_branches else {}),
                    **({'function_addresses':{name:lowering.function_ids[name] for name in sorted(lowering.address_taken)}}
                       if lowering.address_taken else {}),
                    **({'library_function_addresses':sorted(name for name in lowering.address_taken if lowering.functions[name].is_declaration)}
                       if any(lowering.functions[name].is_declaration for name in lowering.address_taken) else {}),
                    **({'aliases':sorted(lowering.used_aliases)} if lowering.used_aliases else {}),
                    **({'ifunc_targets':dict(sorted(lowering.resolved_ifuncs.items()))} if lowering.resolved_ifuncs else {}),
                    **({'odr_definitions':dict(sorted(lowering.odr_definitions.items()))} if lowering.odr_definitions else {}),
                    **({'comdats':{name:lowering.comdats[name] for name in sorted(lowering.used_comdats)}} if lowering.used_comdats else {}),
                    **({'indirect_calls':[{'function':lowering.symbol_key(inst.function),'instruction':inst.name,'targets':[lowering.symbol_key(f) for f in targets],
                         **({'declared_targets':sorted(lowering.callee_constraints[inst])} if inst in lowering.callee_constraints else {})}
                         for inst,targets in lowering.call_targets.items()]} if lowering.indirect_calls else {}),
                    **({'constructors':lowering.initializers} if lowering.initializers else {})})


def build(source, output, **options):
    started = time.perf_counter()
    program = compile_ir(source,**options)
    manifest = emit_font(program.circuit,program.results,program.flags,
                         program.parameter_types,program.result_types,output,
                         font_family='LLVM GSUB Registers',extra=program.metadata,
                         compact_extensions=True, native_layout=True)
    # Timing belongs in benchmark reports, keeping paired manifests reproducible.
    build.last_seconds = time.perf_counter()-started
    return manifest
