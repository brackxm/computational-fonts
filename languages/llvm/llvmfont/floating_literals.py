# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Translate LLVM 23 text literals into exact spellings for older readers."""

from decimal import Decimal
import re


class FloatingLiteralError(ValueError):
    pass


# (encoded width, exponent width, precision). x87 stores the integral bit.
FORMATS = {
    'half': (16,5,11),
    'bfloat': (16,8,8),
    'float': (32,8,24),
    'double': (64,11,53),
    'x86_fp80': (80,15,64),
    'fp128': (128,15,113),
}
TYPES = frozenset((*FORMATS,'ppc_fp128'))
NAME = r'[-a-zA-Z$._0-9]'
STRING = r'"(?:[^"\\]|\\.)*"'
HEX = r'[0-9a-fA-F]'
LITERAL_END = r'(?![-a-zA-Z$._0-9:])'
LONG_DECIMAL = re.compile(r'[0-9]{512}|[eE][+-]?[0-9]{5}')
TOKEN = re.compile(
    rf'(?P<opaque>;[^\r\n]*|{STRING}|[%@$!](?:{STRING}|{NAME}+)|{NAME}+:)'
    rf'|(?P<raw>f0x{HEX}+){LITERAL_END}'
    rf'|(?P<special>[+-](?:inf|qnan|s?nan\(0x{HEX}+\))){LITERAL_END}'
    rf'|(?P<hex>[+-]?0x{HEX}+\.{HEX}*[pP][+-]?[0-9]+){LITERAL_END}'
    rf'|(?P<decimal>[+-]?[0-9]+\.[0-9]*(?:[eE][+-]?[0-9]+)?){LITERAL_END}'
    rf'|(?P<open>[\[{{(<])|(?P<close>[\]}})>])|(?P<word>{NAME}+)'
)


def rounded_binary(numerator, denominator, shift, precision, minimum, maximum):
    """Round a nonzero positive ratio times 2**shift to a binary format."""
    exponent = numerator.bit_length()-denominator.bit_length()
    if ((numerator < denominator<<exponent) if exponent>=0 else (numerator<<-exponent < denominator)):
        exponent -= 1
    exponent += shift
    if exponent>maximum: raise FloatingLiteralError('floating-point constant overflowed type')
    if exponent<minimum-precision: raise FloatingLiteralError('floating-point constant underflowed type')
    step = max(exponent,minimum)-precision+1
    scale = shift-step
    if scale>=0: numerator <<= scale
    else: denominator <<= -scale
    rounded,remainder = divmod(numerator,denominator)
    doubled = remainder<<1
    if doubled>denominator or doubled==denominator and rounded & 1: rounded += 1
    if not rounded: raise FloatingLiteralError('floating-point constant underflowed type')
    if rounded.bit_length()>precision:
        rounded >>= 1
        step += 1
        if step+precision-1>maximum: raise FloatingLiteralError('floating-point constant overflowed type')
    return rounded,step


def pack_binary(typ, significand, step, negative):
    width,exponent_width,precision = FORMATS[typ]
    bias = (1<<(exponent_width-1))-1
    exponent = step+precision-1+bias if significand.bit_length()==precision else 0
    fraction_width = width-exponent_width-1
    return (int(negative)<<(width-1)) | (exponent<<fraction_width) | (significand & ((1<<fraction_width)-1))


def special_bits(typ, value, negative):
    inf = value=='inf'
    signaling = value.startswith('snan')
    payload = int(value[value.index('(')+3:-1],16) if value.endswith(')') else 0
    if typ=='ppc_fp128':
        # LLVM parses in 106-bit precision and converts its NaN to the
        # high double. The conversion quiets signaling NaNs.
        payload &= (1<<104)-1
        if signaling and not payload: payload = 1<<103
        payload >>= 53
        signaling = False
        typ = 'double'
    width,exponent_width,precision = FORMATS[typ]
    fraction_width = width-exponent_width-1
    significand = 0
    if not inf:
        quiet = 1<<(precision-2)
        significand = payload & (quiet-1)
        if signaling: significand = significand or quiet>>1
        else: significand |= quiet
    if typ=='x86_fp80': significand |= 1<<(precision-1)
    return (int(negative)<<(width-1)) | (((1<<exponent_width)-1)<<fraction_width) | significand


def bounded_exponent(text, length):
    # A larger exponent cannot be canceled by a significand of this length
    # in any supported format.
    limit = 4*length+20000
    magnitude = text.lstrip('+-').lstrip('0')
    value = limit if len(magnitude)>len(str(limit)) else min(int(magnitude or '0'),limit)
    return -value if text.startswith('-') else value


def finite_ratio(value, kind):
    separator = 'p' if kind=='hex' else 'e'
    mantissa,_,exponent = value.lower().partition(separator)
    whole,_,fraction = mantissa.partition('.')
    scale = bounded_exponent(exponent,len(value))
    if kind=='hex': return int(whole[2:]+fraction,16),1,scale-4*len(fraction)

    digits = (whole+fraction).lstrip('0')
    if not digits: return 0,1,0
    scale -= len(fraction)
    adjusted = len(digits)+scale-1
    if adjusted>5000: raise FloatingLiteralError('floating-point constant overflowed type')
    if adjusted<-5000: raise FloatingLiteralError('floating-point constant underflowed type')
    # Midpoints between supported values terminate in at most 17,000
    # significant decimal digits. A sticky digit preserves which side of
    # any midpoint a longer literal lies on.
    if len(digits)>17000:
        tail = digits[17000:]
        digits = digits[:17000]+str(int(bool(tail.strip('0'))))
        scale += len(tail)-1
    numerator = int(Decimal(digits))
    return (numerator*10**scale,1,0) if scale>=0 else (numerator,10**-scale,0)


def finite_bits(typ, value, kind, negative):
    numerator,denominator,shift = finite_ratio(value,kind)
    if typ=='ppc_fp128':
        if not numerator: return int(negative)<<63
        significand,step = rounded_binary(numerator,denominator,shift,106,-969,1023)
        # APFloat accepts a finite value in the 106-bit intermediate even
        # if conversion of its high part rounds to binary64 infinity.
        hi,hi_step = rounded_binary(significand,1,step,53,-1022,1024)
        high_bits = pack_binary('double',hi,hi_step,negative)
        if hi_step==1024-52: return high_bits
        common = min(step,hi_step)
        remainder = (significand<<(step-common))-(hi<<(hi_step-common))
        if not remainder: return high_bits
        lo,lo_step = rounded_binary(abs(remainder),1,common,53,-1022,1023)
        return high_bits | (pack_binary('double',lo,lo_step,negative ^ (remainder<0))<<64)

    width,exponent_width,precision = FORMATS[typ]
    if not numerator: return int(negative)<<(width-1)
    maximum = (1<<(exponent_width-1))-1
    rounded,step = rounded_binary(numerator,denominator,shift,precision,1-maximum,maximum)
    return pack_binary(typ,rounded,step,negative)


def legacy_literal(typ, bits):
    if typ=='float':
        # Float's old hex spelling carries a double. Widen the bits,
        # including a signaling NaN's payload, without host FP arithmetic.
        sign = (bits>>31)<<63
        exponent = (bits>>23) & 255
        fraction = bits & ((1<<23)-1)
        if exponent==255:
            return f'0x{sign | (2047<<52) | (fraction<<29):016X}'
        if not exponent and not fraction: return f'0x{sign:016X}'
        if exponent:
            significand,step = (1<<23)|fraction,exponent-150
        else:
            significand,step = fraction,-149
        pad = 53-significand.bit_length()
        bits = pack_binary('double',significand<<pad,step-pad,bool(sign))
    if typ in ('fp128','ppc_fp128'):
        prefix = 'L' if typ=='fp128' else 'M'
        return f'0x{prefix}{bits & ((1<<64)-1):016X}{bits>>64:016X}'
    prefix = {'half':'H','bfloat':'R','x86_fp80':'K'}.get(typ,'')
    width = 64 if typ=='float' else FORMATS[typ][0]
    return f'0x{prefix}{bits:0{width//4}X}'


def normalize_floating_literals(source, *, long_decimals_only=False):
    """Keep enclosing operand types for untyped RHS and PHI values."""
    if long_decimals_only and not LONG_DECIMAL.search(source): return source
    if not re.search(r'f0x|0x[0-9a-fA-F]+\.|[+-](?:inf|qnan|s?nan\()|[0-9]\.',source):
        return source
    types = [None]
    pieces = []
    position = 0
    for match in TOKEN.finditer(source):
        kind,value = match.lastgroup,match[0]
        if kind=='word':
            if value in TYPES: types[-1] = value
        elif kind=='open':
            types.append(types[-1])
        elif kind=='close':
            if len(types)>1: types.pop()
        elif kind in ('raw','special','hex','decimal'):
            if long_decimals_only and (kind!='decimal' or not LONG_DECIMAL.search(value)): continue
            typ = types[-1]
            if typ is None:
                if long_decimals_only: raise FloatingLiteralError('floating-point literal requires a floating operand type')
                continue  # LLVM diagnoses a literal with no floating operand type.
            if kind=='raw':
                width = 128 if typ=='ppc_fp128' else FORMATS[typ][0]
                if (len(value)-3)*4!=width:
                    raise FloatingLiteralError('float hex literal has incorrect number of bits')
                bits = int(value[3:],16)
            else:
                negative = value.startswith('-')
                unsigned = value.lstrip('+-')
                bits = special_bits(typ,unsigned,negative) if kind=='special' else finite_bits(typ,unsigned,kind,negative)
            pieces.extend((source[position:match.start()],legacy_literal(typ,bits)))
            position = match.end()
    return ''.join((*pieces,source[position:])) if pieces else source
