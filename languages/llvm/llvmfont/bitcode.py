# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Read bitcode records used to preserve LLVM IR across reader versions."""

from dataclasses import dataclass
import re
from struct import pack, unpack_from


LIFETIME_NAMES = ('llvm.lifetime.start.p0','llvm.lifetime.end.p0')
MASKED_WITH_ALIGNMENT = re.compile(r'llvm\.masked\.(load|store|gather|scatter)(?:\.|$)')
DIRECTIONAL_SPLICE = re.compile(r'llvm\.vector\.splice\.(left|right)(?:\.|$)')
_LEGACY_INTRINSIC_PREFIXES = tuple(name.encode() for name in LIFETIME_NAMES) + (b'llvm.masked.',)
_DIRECTIONAL_SPLICE_PREFIXES = (b'llvm.vector.splice.left',b'llvm.vector.splice.right')
_BLOCKINFO, _MODULE, _TYPES, _STRTAB = 0,8,17,23
_DATA_LAYOUT = 3
_INTEGER_TYPE, _BYTE_TYPE = 7,27
BYTE_TYPE_BASE = 1024
MAX_BYTE_WIDTH = 256
_TYPE_TABLE_HEADERS, _SEQUENTIAL_TYPES = (1,19),(11,12)
_SET_CONSTANT_TYPE, _DATA_CONSTANTS = 1,(8,9,22)
_BYTE_CONSTANT_CODES = {35:4,36:5}  # BYTE/WIDEBYTE to INTEGER/WIDE_INTEGER.
_FUNCTION, _FUNCTION_TYPE = 8,21
_PARAMATTR_GROUP, _ATTR_GROUP_ENTRY = 10,3
_VALUE_SYMTAB, _VST_OFFSET, _VST_FNENTRY = 14,13,3
DENORMAL_FPENV_KIND = 106
DENORMAL_ATTR_NAMES = ('denormal-fp-math','denormal-fp-math-f32')
DENORMAL_MODES = ('ieee','preserve-sign','positive-zero','dynamic')
MODERN_ENUM_ATTRS = {105:'nocreateundeforpoison',107:'nooutline',109:'noipa'}
MODERN_ATTRIBUTE_KINDS = (DENORMAL_FPENV_KIND,*MODERN_ENUM_ATTRS)
_GLOBALVAR, _COMDAT, _ALIAS, _IFUNC = 7,12,14,18
# Optional partition string offsets in module v2 records.
_PARTITION_FIELDS = {_GLOBALVAR:16,_FUNCTION:19,_ALIAS:11,_IFUNC:8}
_CHAR6 = b'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._'
_FUNCTION_BLOCK, _ATOMICRMW_OLD, _ATOMICRMW = 12,38,59
_CONSTANTS, _CONSTANT_CAST, _INSTRUCTION_CAST = 11,11,3
_PTRTOINT, _PTRTOADDR = 9,13
_BITCAST = 11
_INT_TO_FLOAT_CASTS = {5:'uitofp',6:'sitofp'}
# Fast-math bitcode uses bits 1–7. UIToFP shifts them up one bit for nneg.
CAST_FAST_MATH_FLAGS = ('nnan','ninf','nsz','arcp','contract','afn','reassoc')
# Exact extrema and the older opcodes used to carry them through earlier readers.
_ATOMIC_EXTREMA = {19:(13,'fmaximum'),20:(14,'fminimum'),
                   21:(13,'fmaximumnum'),22:(14,'fminimumnum')}
_ATOMIC_ELEMENTWISE = 1<<5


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


class NativeByteBitcodeRequired(BitcodeError):
    """A byte record needs an LLVM reader that understands the original types."""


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
    code_field: tuple[int,int,int,int] | None = None


@dataclass
class Abbreviation:
    operands: list[tuple[int,int]]
    literal_code: tuple[int,int,int,int] | None


class Bitstream:
    def __init__(self,data,start,end):
        self.data,self.start,self.pos,self.end = data,start,start,end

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
        literal_code = None
        for _ in range(self.vbr(5)):
            if self.bits(1):
                start = self.pos
                value = self.vbr(8)
                if not values: literal_code = (start,self.pos,2,8)
                values.append((0,value))
                continue
            kind = self.bits(3)
            if not 1<=kind<=5:
                raise BitcodeError('invalid bitcode abbreviation operand')
            width = self.vbr(5) if kind in (1,2) else 0
            if (kind==1 and width>64) or (kind==2 and not 2<=width<=32):
                raise BitcodeError('invalid bitcode operand width')
            values.append((kind,width))
        return Abbreviation(values,literal_code)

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

    def abbreviated_record(self,abbreviation,tracked,track_codes):
        operands = abbreviation.operands
        if not operands: raise BitcodeError('missing bitcode record code')
        code_start = self.pos
        code = self.scalar(*operands[0])
        code_field = None
        if code in track_codes:
            code_field = abbreviation.literal_code or (code_start,self.pos,*operands[0])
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
        return Record(code,values,blob,fields,code_field)

    def entries(self,width,block_info,code=None,*,tracked=(),track_codes=()):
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
                code_start = self.pos
                record_code = self.vbr(6)
                code_field = (code_start,self.pos,2,6) if record_code in track_codes else None
                count = self.vbr(6)
                if record_code in tracked:
                    values,fields = [],[]
                    for _ in range(count): self.record_operand(2,6,values,fields)
                    record = Record(record_code,values,fields=fields)
                else:
                    record = Record(record_code,[self.vbr(6) for _ in range(count)])
                record.code_field = code_field
            elif tag-4<len(abbreviations):
                record = self.abbreviated_record(abbreviations[tag-4],tracked,track_codes)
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
        if value: raise BitcodeError('replacement does not fit its bitcode operand')
    elif kind==1 and value.bit_length()<=size:
        encoded = value
    elif kind==4 and value in _CHAR6:
        encoded = _CHAR6.index(value)
    else:
        raise BitcodeError('unsupported bitcode replacement operand encoding')
    begin,finish = base+start//8,base+(end+7)//8
    shift = start%8
    original = int.from_bytes(output[begin:finish],'little')
    mask = ((1<<size)-1)<<shift
    output[begin:finish] = ((original & ~mask) | (encoded<<shift)).to_bytes(finish-begin,'little')


def module_records(stream, *, tracked=()):
    block_info = {}
    for module in stream.entries(2,block_info):
        if not isinstance(module,Block) or module.code!=_MODULE: continue
        module_info = {code:abbreviations.copy() for code,abbreviations in block_info.items()}
        yield module.stream.entries(module.width,module_info,module.code,tracked=tracked),module_info


def normalize_null_pointer_layout(layout):
    """Keep the layout's encoded length by turning null flags into leading zeroes."""
    null_ones = False

    def replace(match):
        nonlocal null_ones
        flags,space = match.groups()
        null_flags = [flag for flag in flags if flag in 'oz']
        if len(null_flags)>1:
            raise BitcodeError('only one null pointer representation flag may be specified')
        if not space.strip('0'): null_ones = null_flags==['o']
        return 'p'+flags.replace('o','').replace('z','')+'0'*len(null_flags)+space

    compatible = re.sub(r'(?:^|(?<=-))p([ueoz]*)([0-9]*)(?=[:(])',replace,layout)
    return compatible,null_ones


def preserve_null_pointer_layout_bitcode(data):
    base,stream = bitcode_stream(data)
    output = None
    null_ones = False
    for records,_ in module_records(stream,tracked=(_DATA_LAYOUT,)):
        for record in records:
            if not isinstance(record,Record) or record.code!=_DATA_LAYOUT: continue
            if any(value>255 for value in record.values):
                raise BitcodeError('invalid bitcode data layout character')
            layout = bytes(record.values).decode('latin1')
            compatible,null_ones = normalize_null_pointer_layout(layout)
            if compatible!=layout:
                if output is None: output = bytearray(data)
                for before,after,field in zip(layout,compatible,record.fields):
                    if before!=after: replace_record_field(output,base,field,ord(after))
    return data if output is None else bytes(output),null_ones


def record_block(width, records):
    """Write a block length and word-aligned payload of unabbreviated records."""
    data = bytearray()
    pending = bits = 0

    def emit(value, size):
        nonlocal pending,bits
        pending |= value<<bits
        bits += size
        while bits>=8:
            data.append(pending & 255)
            pending >>= 8
            bits -= 8

    def vbr(value):
        while value>=32:
            emit((value & 31) | 32,6)
            value >>= 5
        emit(value,6)

    for code,values in records:
        emit(3,width)
        vbr(code)
        vbr(len(values))
        for value in values: vbr(value)
    emit(0,width)  # END_BLOCK
    if bits: emit(0,8-bits)
    data.extend(b'\0'*(-len(data)%4))
    return pack('<I',len(data)//4)+data


def function_attribute_markers(occupied):
    markers = {}
    for name in ('denormal_fpenv',*MODERN_ENUM_ATTRS.values()):
        marker = 'llvmfont.compat.'+name
        while marker in occupied: marker += '.'
        markers[name] = marker
    return markers


def decode_attribute_group(values):
    """Split a PARAMATTR_GRP_CODE_ENTRY into complete attribute encodings."""
    if len(values)<2: raise BitcodeError('invalid bitcode attribute group')
    pos = 2
    while pos<len(values):
        begin = pos
        tag = values[pos]
        pos += 1
        name = None
        if tag in (0,1,5,6):  # Enum, integer, and optional type ID.
            pos += 2 if tag in (1,6) else 1
        elif tag in (3,4):  # Null-terminated key and optional value.
            try: end = values.index(0,pos)
            except ValueError: raise BitcodeError('unterminated bitcode attribute name') from None
            name = bytes(byte & 255 for byte in values[pos:end])
            pos = end+1
            if tag==4:
                try: pos = values.index(0,pos)+1
                except ValueError: raise BitcodeError('unterminated bitcode attribute value') from None
        elif tag in (7,8):  # Constant range or range list.
            prefix = 3 if tag==8 else 2
            if pos+prefix>len(values): raise BitcodeError('truncated bitcode range attribute')
            count = values[pos+1] if tag==8 else 1
            bit_width = values[pos+prefix-1]
            pos += prefix
            if count>len(values)-pos: raise BitcodeError('truncated bitcode range attribute')
            for _ in range(count):
                if pos>=len(values): raise BitcodeError('truncated bitcode range attribute')
                if bit_width<=64:
                    pos += 2
                else:
                    words = values[pos]
                    pos += 1+(words & 0xffffffff)+(words>>32)
        else:
            raise BitcodeError('invalid bitcode attribute tag')
        if pos>len(values): raise BitcodeError('truncated bitcode attribute')
        yield name,values[begin:pos]


def preserve_modern_attribute_group(values, attributes, markers):
    result = values[:2]
    converted = {}
    for _,entry in attributes:
        if entry[:2]==[1,DENORMAL_FPENV_KIND]:
            packed = entry[2]
            if packed>255: raise BitcodeError('invalid denormal_fpenv bitcode value')
            name = 'denormal_fpenv'
            value = ','.join(DENORMAL_MODES[(packed>>shift) & 3] for shift in (0,2,4,6))
        elif entry[0]==0 and entry[1] in MODERN_ENUM_ATTRS:
            name,value = MODERN_ENUM_ATTRS[entry[1]],'1'
        else:
            result.extend(entry)
            continue
        if values[1]!=0xffffffff: raise BitcodeError(f'{name} requires a function attribute position')
        converted[name] = value
    for name,value in converted.items():
        result.extend((4,*markers[name].encode('ascii'),0,*value.encode('ascii'),0))
    return result if converted else values


def preserve_modern_function_attributes_bitcode(data):
    """Downlevel LLVM 23 function attributes while keeping lazy-reader offsets valid."""
    _,stream = bitcode_stream(data)
    occupied = set()
    groups = {}
    for entries,block_info in module_records(stream):
        for block in entries:
            if not isinstance(block,Block) or block.code!=_PARAMATTR_GROUP: continue
            records = []
            for record in block.stream.entries(block.width,block_info,block.code):
                if not isinstance(record,Record) or record.code!=_ATTR_GROUP_ENTRY or record.blob is not None:
                    raise BitcodeError('unsupported bitcode attribute group record')
                attributes = list(decode_attribute_group(record.values))
                occupied.update(name.decode('latin1') for name,_ in attributes if name is not None)
                records.append((record,attributes))
            groups[block.stream.start] = block.width,records
    markers = function_attribute_markers(occupied)
    replacements = {}
    for start,(width,records) in groups.items():
        converted = []
        for record,attributes in records:
            values = preserve_modern_attribute_group(record.values,attributes,markers)
            converted.append((record.code,values))
        if any(values is not record.values for (_,values),(record,_) in zip(converted,records)):
            replacements[start] = record_block(width,converted)
    if not replacements: return data,{}
    return replace_module_prefix_blocks(data,replacements),markers


def replace_module_prefix_blocks(data, replacements):
    """Replace module-prefix blocks and fix the lazy reader's word offsets."""
    base,stream = bitcode_stream(data)
    payload = bytearray(stream.data)
    patches = []
    block_info = {}
    for module in stream.entries(2,block_info):
        if not isinstance(module,Block) or module.code!=_MODULE: continue
        module_info = {code:abbreviations.copy() for code,abbreviations in block_info.items()}
        entries = module.stream.entries(module.width,module_info,module.code,tracked=(_VST_OFFSET,))
        module_patches = []
        vst = vst_offset = None
        shift = 0
        offset_blocks_started = False
        for entry in entries:
            if isinstance(entry,Record):
                if entry.code==_VST_OFFSET: vst_offset = entry
                continue
            if entry.code in (_FUNCTION_BLOCK,_VALUE_SYMTAB):
                offset_blocks_started = True
                if entry.code==_VALUE_SYMTAB: vst = entry
            replacement = replacements.get(entry.stream.start)
            if replacement is None: continue
            if offset_blocks_started:
                raise BitcodeError('rewritten bitcode blocks must precede function bodies')
            start,end = entry.stream.start//8-4,entry.stream.end//8
            shift += (len(replacement)-(end-start))//4
            module_patches.append((start,end,replacement))
        if not module_patches: continue
        if shift and vst is not None:
            records = []
            for record in vst.stream.entries(vst.width,module_info,vst.code):
                if not isinstance(record,Record) or record.blob is not None:
                    raise BitcodeError('unsupported bitcode value symbol table record')
                values = record.values
                if record.code==_VST_FNENTRY:
                    if len(values)<2 or values[1]+shift<=0:
                        raise BitcodeError('invalid bitcode function offset')
                    values = [values[0],values[1]+shift,*values[2:]]
                records.append((record.code,values))
            module_patches.append((vst.stream.start//8-4,vst.stream.end//8,record_block(vst.width,records)))
        if shift and vst_offset is not None:
            if vst is None or len(vst_offset.values)!=1 or vst_offset.fields[0][2:]!=(1,32):
                raise BitcodeError('unsupported bitcode symbol table offset')
            replace_record_field(payload,0,vst_offset.fields[0],vst_offset.values[0]+shift)
        words = (module.stream.end-module.stream.start)//32
        words += sum((len(chunk)-(end-start))//4 for start,end,chunk in module_patches)
        length = module.stream.start//8-4
        patches.extend(((length,length+4,pack('<I',words)),*module_patches))
    for start,end,chunk in reversed(patches):
        payload[start:end] = chunk
    if not base: return bytes(payload)
    return bytes(data[:12]+pack('<I',len(payload))+data[16:base]+payload+data[base+stream.end//8:])


def preserve_byte_types_bitcode(data):
    """Use distinct integer carriers for byte types in the old bitcode reader."""
    base,stream = bitcode_stream(data)
    replacements = {}
    output = None
    for entries,block_info in module_records(stream):
        module_entries = list(entries)
        blocks = [entry for entry in module_entries if isinstance(entry,Block)]
        for block in blocks:
            if block.code!=_TYPES: continue
            types = list(block.stream.entries(block.width,block_info,block.code))
            entries = [record for record in types if isinstance(record,Record) and record.code not in _TYPE_TABLE_HEADERS]
            byte_types = {i for i,record in enumerate(entries) if record.code==_BYTE_TYPE}
            if not byte_types: continue
            packed = {i for i,record in enumerate(entries) if record.code in _SEQUENTIAL_TYPES and
                      len(record.values)>=2 and record.values[1] in byte_types}
            pointers = {i for i,record in enumerate(entries) if record.code in (8,25)}
            symbols = sum(isinstance(entry,Record) and entry.code in (_GLOBALVAR,_FUNCTION,_ALIAS,_IFUNC)
                          for entry in module_entries)
            records = []
            for record in types:
                if not isinstance(record,Record) or record.blob is not None:
                    raise BitcodeError('unsupported bitcode type record containing byte values')
                code,values = record.code,record.values
                if code==_BYTE_TYPE:
                    if len(values)!=1 or not 1<=values[0]<=MAX_BYTE_WIDTH:
                        raise BitcodeError(f'byte types require a width from 1 to {MAX_BYTE_WIDTH} bits')
                    code,values = _INTEGER_TYPE,[BYTE_TYPE_BASE+values[0]]
                elif (code==_INTEGER_TYPE and len(values)==1 and
                      BYTE_TYPE_BASE<values[0]<=BYTE_TYPE_BASE+MAX_BYTE_WIDTH):
                    raise BitcodeError('integer type collides with a byte type carrier')
                records.append((code,values))
            replacements[block.stream.start] = record_block(block.width,records)
            if output is None: output = bytearray(data)
            for child in blocks:
                if child.code==_CONSTANTS:
                    preserve_byte_constants(child,block_info,output,base,byte_types,packed,pointers,symbols)
                elif child.code==_FUNCTION_BLOCK:
                    for entry in child.stream.entries(child.width,block_info,child.code):
                        if isinstance(entry,Block) and entry.code==_CONSTANTS:
                            preserve_byte_constants(entry,block_info,output,base,byte_types,packed,pointers,symbols)
    if not replacements: return data,False
    return replace_module_prefix_blocks(output,replacements),True


def preserve_byte_constants(block, block_info, output, base, byte_types, packed, pointers, symbols):
    current_type = None
    raw_types = byte_types|packed
    records = block.stream.entries(block.width,block_info,block.code,
                                   tracked=(_CONSTANT_CAST,),track_codes=_BYTE_CONSTANT_CODES)
    for record in records:
        if not isinstance(record,Record): continue
        if record.code==_SET_CONSTANT_TYPE and len(record.values)==1:
            current_type = record.values[0]
        elif record.code in _BYTE_CONSTANT_CODES:
            if current_type not in byte_types: raise BitcodeError('byte constant has an invalid type')
            replace_record_field(output,base,record.code_field,_BYTE_CONSTANT_CODES[record.code])
        elif current_type in packed and record.code in _DATA_CONSTANTS:
            raise NativeByteBitcodeRequired('compact byte aggregate literal')
        elif record.code==_CONSTANT_CAST and len(record.values)==3:
            opcode,source,value = record.values
            if opcode==_BITCAST and (current_type in raw_types or source in raw_types):
                if current_type in byte_types and source in pointers and value<symbols:
                    # Keep the symbol reference and result type. Lowering recovers
                    # the original byte cast from this otherwise invalid combination.
                    replace_record_field(output,base,record.fields[0],_PTRTOINT)
                else:
                    raise NativeByteBitcodeRequired('native byte constant cast')


def check_address_constants(block, block_info):
    for record in block.stream.entries(block.width,block_info,block.code):
        if isinstance(record,Record) and record.code==_CONSTANT_CAST and record.values[:1]==[_PTRTOADDR]:
            # Older readers can accept this record and return a poison constant.
            raise BitcodeError('ptrtoaddr constant expressions require the LLVM 22 reader')


def skip_relative_value(values, slot):
    if slot>=len(values) or values[slot]>0xffffffff:
        raise BitcodeError('invalid bitcode value ID')
    # Forward references, including a zero delta, carry a type ID.
    return slot+(1 if 0<values[slot]<0x80000000 else 2)


def preserve_newer_instructions(data, *, older_reader):
    """Make newer instructions readable and retain their exact operations."""
    start,stream = bitcode_stream(data)
    output = None
    counts = dict.fromkeys(('atomicrmw','ptrtoint',*_INT_TO_FLOAT_CASTS.values()),0)
    operations = {key:{} for key in counts}
    for entries,module_info in module_records(stream):
        version = 0
        for function in entries:
            if isinstance(function,Record) and function.code==1 and len(function.values)==1:
                version = function.values[0]
            if older_reader and isinstance(function,Block) and function.code==_CONSTANTS:
                check_address_constants(function,module_info)
            if not isinstance(function,Block) or function.code!=_FUNCTION_BLOCK: continue
            tracked = (_ATOMICRMW,_INSTRUCTION_CAST) if older_reader else (_ATOMICRMW,)
            records = function.stream.entries(function.width,module_info,function.code,tracked=tracked)
            for record in records:
                if older_reader and isinstance(record,Block) and record.code==_CONSTANTS:
                    check_address_constants(record,module_info)
                if not isinstance(record,Record) or not version: continue
                values = record.values
                if record.code in (_ATOMICRMW,_ATOMICRMW_OLD):
                    group = 'atomicrmw'
                    counts[group] += 1
                    if record.code==_ATOMICRMW_OLD: continue
                    slot = skip_relative_value(values,skip_relative_value(values,0))
                    if len(values)-slot not in (4,5): raise BitcodeError('invalid atomicrmw record')
                    encoded = values[slot]
                    elementwise = bool(encoded & _ATOMIC_ELEMENTWISE)
                    opcode = encoded & ~_ATOMIC_ELEMENTWISE
                    exact = None
                    if older_reader or opcode>=21:
                        opcode,exact = _ATOMIC_EXTREMA.get(opcode,(opcode,None))
                    replacement = (opcode,(exact,elementwise)) if exact or elementwise else None
                elif record.code==_INSTRUCTION_CAST:
                    slot = skip_relative_value(values,0)+1
                    if len(values)-slot not in (1,2): raise BitcodeError('invalid cast record')
                    group = _INT_TO_FLOAT_CASTS.get(values[slot])
                    if group:
                        counts[group] += 1
                        if len(values)==slot+2:
                            bits = values[slot+1]>>int(group=='uitofp')
                            flags = [name for bit,name in enumerate(CAST_FAST_MATH_FLAGS,1) if bits & (1<<bit)]
                            if flags: operations[group][counts[group]] = ' '.join(flags)
                        continue
                    if not older_reader: continue
                    group = 'ptrtoint'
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
