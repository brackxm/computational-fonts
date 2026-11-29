# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Read bitcode records used to preserve LLVM IR across reader versions."""

from dataclasses import dataclass
import re
from struct import unpack_from


LIFETIME_NAMES = ('llvm.lifetime.start.p0','llvm.lifetime.end.p0')
MASKED_WITH_ALIGNMENT = re.compile(r'llvm\.masked\.(load|store|gather|scatter)(?:\.|$)')
DIRECTIONAL_SPLICE = re.compile(r'llvm\.vector\.splice\.(left|right)(?:\.|$)')
_LEGACY_INTRINSIC_PREFIXES = tuple(name.encode() for name in LIFETIME_NAMES) + (b'llvm.masked.',)
_DIRECTIONAL_SPLICE_PREFIXES = (b'llvm.vector.splice.left',b'llvm.vector.splice.right')
_BLOCKINFO, _MODULE, _TYPES, _STRTAB = 0,8,17,23
_FUNCTION, _FUNCTION_TYPE = 8,21
_GLOBALVAR, _COMDAT, _ALIAS, _IFUNC = 7,12,14,18
# Optional partition string offsets in module v2 records.
_PARTITION_FIELDS = {_GLOBALVAR:16,_FUNCTION:19,_ALIAS:11,_IFUNC:8}
_CHAR6 = b'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._'
_FUNCTION_BLOCK, _ATOMICRMW_OLD, _ATOMICRMW = 12,38,59
_CONSTANTS, _CONSTANT_CAST, _INSTRUCTION_CAST = 11,11,3
_PTRTOINT, _PTRTOADDR = 9,13
# LLVM 22's IEEE extrema and the older opcodes used to carry them through LLVM 20.
_ATOMIC_EXTREMA = {19:(13,'fmaximum'),20:(14,'fminimum')}


def temporary_intrinsic_name(name, occupied):
    # Keep the encoded length and choose a name absent from the source.
    prefix = 'llvm.preserve.'
    serial = 0
    while True:
        suffix = format(serial,'x').zfill(len(name)-len(prefix))
        alias = prefix+suffix
        if not occupied(alias): return alias
        serial += 1


class BitcodeError(ValueError):
    pass


@dataclass
class Block:
    code: int
    width: int
    stream: 'Bitstream'


@dataclass
class Record:
    code: int
    values: list[int]
    blob: tuple[int,int] | None = None
    fields: list[tuple[int,int,int,int]] | None = None


class Bitstream:
    def __init__(self,data,start,end):
        self.data,self.pos,self.end = data,start,end

    def bits(self,width):
        end = self.pos+width
        if end>self.end:
            raise BitcodeError('truncated bitcode record')
        first = self.pos//8
        value = int.from_bytes(self.data[first:(end+7)//8],'little')>>(self.pos%8)
        self.pos = end
        return value & ((1<<width)-1)

    def vbr(self,width):
        value = 0
        more = 1<<(width-1)
        for shift in range(0,64,width-1):
            chunk = self.bits(width)
            value |= (chunk & (more-1))<<shift
            if not chunk & more:
                if value.bit_length()<=64: return value
                break
        raise BitcodeError('oversized bitcode VBR')

    def align(self):
        self.bits(-self.pos%32)

    def block(self):
        code,width = self.vbr(8),self.vbr(4)
        if not 2<=width<=32:
            raise BitcodeError('invalid bitcode abbreviation width')
        self.align()
        size = self.bits(32)*32
        end = self.pos+size
        if end>self.end:
            raise BitcodeError('truncated bitcode block')
        stream = Bitstream(self.data,self.pos,end)
        self.pos = end
        return Block(code,width,stream)

    def abbreviation(self):
        values = []
        for _ in range(self.vbr(5)):
            if self.bits(1):
                values.append((0,self.vbr(8)))
                continue
            kind = self.bits(3)
            if not 1<=kind<=5:
                raise BitcodeError('invalid bitcode abbreviation operand')
            width = self.vbr(5) if kind in (1,2) else 0
            if (kind==1 and width>64) or (kind==2 and not 2<=width<=32):
                raise BitcodeError('invalid bitcode operand width')
            values.append((kind,width))
        return values

    def scalar(self,kind,width):
        if kind==0: return width
        if kind==1: return self.bits(width)
        if kind==2: return self.vbr(width)
        if kind==4: return _CHAR6[self.bits(6)]
        raise BitcodeError('invalid bitcode scalar operand')

    def record_operand(self, kind, width, values, fields):
        start = self.pos
        values.append(self.scalar(kind,width))
        if fields is not None: fields.append((start,self.pos,kind,width))

    def abbreviated_record(self,operands,tracked):
        if not operands: raise BitcodeError('missing bitcode record code')
        code = self.scalar(*operands[0])
        values = []
        fields = [] if code in tracked else None
        blob = None
        for i,(kind,width) in enumerate(operands[1:],1):
            if kind==3:
                if i!=len(operands)-2 or operands[i+1][0] not in (1,2,4) or operands[i+1]==(1,0):
                    raise BitcodeError('invalid bitcode array operand')
                for _ in range(self.vbr(6)): self.record_operand(*operands[i+1],values,fields)
                break
            if kind==5:
                if i!=len(operands)-1:
                    raise BitcodeError('invalid bitcode blob operand')
                size = self.vbr(6)
                self.align()
                start = self.pos//8
                if size*8>self.end-self.pos:
                    raise BitcodeError('truncated bitcode blob')
                self.pos += size*8
                self.align()
                blob = start,size
                break
            self.record_operand(kind,width,values,fields)
        return Record(code,values,blob,fields)

    def entries(self,width,block_info,code=None,*,tracked=()):
        abbreviations = list(block_info.get(code,()))
        target = None
        while self.pos<self.end:
            tag = self.bits(width)
            if tag==0: return  # END_BLOCK
            if tag==1:
                if code==_BLOCKINFO: raise BitcodeError('nested block in bitcode BLOCKINFO')
                block = self.block()
                if block.code==_BLOCKINFO:
                    for _ in block.stream.entries(block.width,block_info,block.code): pass
                else:
                    yield block
                continue
            if tag==2:
                if code==_BLOCKINFO:
                    if target is None: raise BitcodeError('missing bitcode block ID')
                    block_info.setdefault(target,[]).append(self.abbreviation())
                else:
                    abbreviations.append(self.abbreviation())
                continue
            if tag==3:
                record_code = self.vbr(6)
                count = self.vbr(6)
                if record_code in tracked:
                    values,fields = [],[]
                    for _ in range(count): self.record_operand(2,6,values,fields)
                    record = Record(record_code,values,fields=fields)
                else:
                    record = Record(record_code,[self.vbr(6) for _ in range(count)])
            elif tag-4<len(abbreviations):
                record = self.abbreviated_record(abbreviations[tag-4],tracked)
            else:
                raise BitcodeError('unknown bitcode abbreviation')
            if code!=_BLOCKINFO:
                yield record
            elif record.code==1:  # SETBID
                if len(record.values)!=1: raise BitcodeError('invalid bitcode block ID')
                target = record.values[0]


def module_names(block, block_info):
    version = 0
    type_codes = []
    for entry in block.stream.entries(block.width,block_info,block.code):
        if isinstance(entry,Block):
            if entry.code==_TYPES:
                type_codes = [record for record in entry.stream.entries(entry.width,block_info,entry.code)
                              if isinstance(record,Record) and record.code not in (1,19)]
        elif entry.code==1:  # MODULE_CODE_VERSION
            if len(entry.values)!=1: raise BitcodeError('invalid bitcode module version')
            version = entry.values[0]
        elif version>=2 and (entry.code in _PARTITION_FIELDS or entry.code==_COMDAT):
            values = entry.values
            if len(values)<2: raise BitcodeError('missing bitcode name reference')
            arity = None
            if entry.code==_FUNCTION and len(values)>=5 and values[4] and values[2]<len(type_codes):
                typ = type_codes[values[2]]
                if typ.code==_FUNCTION_TYPE and len(typ.values)>=2:
                    arity = len(typ.values)-2
            yield values[0],values[1],arity,entry.code==_COMDAT
            field = _PARTITION_FIELDS.get(entry.code)
            if field is not None and len(values)>=field+2:
                yield values[field],values[field+1],None,True


def legacy_intrinsic(name, arity):
    return (arity>=2 and name in LIFETIME_NAMES or
            arity==4 and MASKED_WITH_ALIGNMENT.match(name))


def bitcode_stream(data):
    start,end = 0,len(data)
    if data.startswith(b'\xde\xc0\x17\x0b'):
        if len(data)<20: raise BitcodeError('truncated bitcode wrapper')
        start,size = unpack_from('<II',data,8)
        end = start+size
        if start<20 or end>len(data) or data[start:start+4]!=b'BC\xc0\xde':
            raise BitcodeError('invalid bitcode wrapper')
    payload = memoryview(data)[start:end]
    return start,Bitstream(payload,32,len(payload)*8)


def replace_record_field(output, base, field, value):
    start,end,kind,width = field
    size = end-start
    if kind==2:
        # Keep the same number of VBR chunks so function block offsets stay valid.
        encoded = 0
        continuation = 1<<(width-1)
        for at in range(0,size,width):
            chunk = value & (continuation-1)
            value >>= width-1
            if at+width<size: chunk |= continuation
            encoded |= chunk<<at
        if value: raise BitcodeError('atomic extrema opcode does not fit its bitcode operand')
    elif kind==1 and value.bit_length()<=size:
        encoded = value
    else:
        raise BitcodeError('unsupported atomic extrema opcode encoding')
    begin,finish = base+start//8,base+(end+7)//8
    shift = start%8
    original = int.from_bytes(output[begin:finish],'little')
    mask = ((1<<size)-1)<<shift
    output[begin:finish] = ((original & ~mask) | (encoded<<shift)).to_bytes(finish-begin,'little')


def module_records(stream):
    block_info = {}
    for module in stream.entries(2,block_info):
        if not isinstance(module,Block) or module.code!=_MODULE: continue
        module_info = {code:abbreviations.copy() for code,abbreviations in block_info.items()}
        yield module.stream.entries(module.width,module_info,module.code),module_info


def check_address_constants(block, block_info):
    for record in block.stream.entries(block.width,block_info,block.code):
        if isinstance(record,Record) and record.code==_CONSTANT_CAST and record.values[:1]==[_PTRTOADDR]:
            # Older readers can accept this record and return a poison constant.
            raise BitcodeError('ptrtoaddr constant expressions require the LLVM 22 reader')


def reject_newer_address_constants(data):
    _,stream = bitcode_stream(data)
    for entries,block_info in module_records(stream):
        for entry in entries:
            if not isinstance(entry,Block): continue
            if entry.code==_CONSTANTS:
                check_address_constants(entry,block_info)
            elif entry.code==_FUNCTION_BLOCK:
                for child in entry.stream.entries(entry.width,block_info,entry.code):
                    if isinstance(child,Block) and child.code==_CONSTANTS:
                        check_address_constants(child,block_info)


def skip_relative_value(values, slot):
    if slot>=len(values) or values[slot]>0xffffffff:
        raise BitcodeError('invalid bitcode value ID')
    # Forward references, including a zero delta, carry a type ID.
    return slot+(1 if 0<values[slot]<0x80000000 else 2)


def preserve_newer_instructions(data):
    """Make newer instructions readable and retain their exact operations."""
    start,stream = bitcode_stream(data)
    output = None
    counts = {'atomicrmw':0,'ptrtoint':0}
    operations = {key:{} for key in counts}
    for entries,module_info in module_records(stream):
        version = 0
        for function in entries:
            if isinstance(function,Record) and function.code==1 and len(function.values)==1:
                version = function.values[0]
            if not isinstance(function,Block) or function.code!=_FUNCTION_BLOCK: continue
            records = function.stream.entries(function.width,module_info,function.code,
                                              tracked=(_ATOMICRMW,_INSTRUCTION_CAST))
            for record in records:
                if not isinstance(record,Record) or not version: continue
                values = record.values
                if record.code in (_ATOMICRMW,_ATOMICRMW_OLD):
                    group = 'atomicrmw'
                    counts[group] += 1
                    if record.code==_ATOMICRMW_OLD: continue
                    slot = skip_relative_value(values,skip_relative_value(values,0))
                    if len(values)-slot not in (4,5): raise BitcodeError('invalid atomicrmw record')
                    replacement = _ATOMIC_EXTREMA.get(values[slot])
                elif record.code==_INSTRUCTION_CAST:
                    group = 'ptrtoint'
                    slot = skip_relative_value(values,0)+1
                    if len(values)-slot not in (1,2): raise BitcodeError('invalid cast record')
                    if values[slot] not in (_PTRTOINT,_PTRTOADDR): continue
                    counts[group] += 1
                    replacement = (_PTRTOINT,'ptrtoaddr') if values[slot]==_PTRTOADDR else None
                else:
                    continue
                if replacement is None: continue
                opcode,operations[group][counts[group]] = replacement
                if output is None: output = bytearray(data)
                replace_record_field(output,start,record.fields[slot],opcode)
    rewrites = {key:(counts[key],overrides) for key,overrides in operations.items() if overrides}
    return bytes(output) if output is not None else data,rewrites


def preserve_intrinsic_names(data, *, older_reader):
    """Alias declarations whose meaning would change during LLVM import."""
    prefixes = _DIRECTIONAL_SPLICE_PREFIXES if older_reader else _LEGACY_INTRINSIC_PREFIXES
    if not any(prefix in data for prefix in prefixes):
        return data,{},set()
    start,stream = bitcode_stream(data)
    output,renamed = None,{}
    auxiliary = set()
    block_info = {}
    references = []
    for block in stream.entries(2,block_info):
        if not isinstance(block,Block): continue
        if block.code==_MODULE:
            module_info = {code:abbreviations.copy() for code,abbreviations in block_info.items()}
            references.extend(module_names(block,module_info))
        if block.code!=_STRTAB: continue
        entries = list(block.stream.entries(block.width,block_info,block.code))
        if len(entries)!=1 or not isinstance(entries[0],Record) or entries[0].code!=1 or not entries[0].blob:
            raise BitcodeError('invalid bitcode string table')
        begin,length = entries[0].blob
        begin += start
        table = data[begin:begin+length]
        patches,other_ranges = {},set()
        for offset,size,arity,auxiliary_name in references:
            if not size: continue
            if offset+size>length: raise BitcodeError('invalid bitcode name reference')
            name = table[offset:offset+size]
            if arity is not None and name.startswith(prefixes) and name.isascii():
                spelling = name.decode('ascii')
                preserve = DIRECTIONAL_SPLICE.match(spelling) if older_reader else legacy_intrinsic(spelling,arity)
                if preserve:
                    patches[offset] = spelling
                    continue
            other_ranges.add((offset,offset+size,auxiliary_name))
        references.clear()
        for offset,name in patches.items():
            name_end = offset+len(name)
            shared = {(a,b,aux) for a,b,aux in other_ranges if a<name_end and offset<b}
            if shared-{(offset,name_end,True)}:
                raise BitcodeError('overlapping preserved intrinsic name in bitcode')
            replacement = temporary_intrinsic_name(name,lambda alias: alias.encode() in table or alias in renamed)
            if output is None: output = bytearray(data)
            output[begin+offset:begin+name_end] = replacement.encode()
            renamed[replacement] = name
            if shared:
                auxiliary.add(replacement)
    return bytes(output) if output is not None else data,renamed,auxiliary
