# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Decode register-only inline asm templates from verified LLVM IR."""

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class RegisterOperation:
    """An instruction that reads or updates its destination register."""

    operation: str
    width: int
    destination: int
    source_register: int | None
    source_immediate: int = 0

    @property
    def writes_output(self):
        return self.operation in SOURCE_WRITES or self.operation in FLAG_WRITES


@dataclass(frozen=True)
class Jump:
    condition: int | None
    destination: int


@dataclass(frozen=True)
class RegisterJump:
    register: int
    width: int
    bit: int | None
    nonzero: bool
    destination: int


@dataclass(frozen=True)
class Template:
    steps: tuple[RegisterOperation | Jump | RegisterJump, ...]
    output_widths: tuple[int, ...]
    tied_inputs: tuple[int | None, ...]


# x86 Jcc encodings, including the alternate spellings accepted by GAS.
CONDITIONS = {
    'jo': 0, 'jno': 1, 'jb': 2, 'jc': 2, 'jnae': 2, 'jae': 3, 'jnb': 3, 'jnc': 3,
    'je': 4, 'jz': 4, 'jne': 5, 'jnz': 5, 'jbe': 6, 'jna': 6, 'ja': 7, 'jnbe': 7,
    'js': 8, 'jns': 9, 'jp': 10, 'jpe': 10, 'jnp': 11, 'jpo': 11,
    'jl': 12, 'jge': 13, 'jnge': 12, 'jnl': 13, 'jle': 14, 'jng': 14, 'jg': 15, 'jnle': 15,
}
# The circuit represents Arm's C flag inverted in the carry condition pair.
ARM_CONDITIONS = {
    'vs': 0, 'vc': 1, 'cc': 2, 'lo': 2, 'cs': 3, 'hs': 3, 'eq': 4, 'ne': 5,
    'ls': 6, 'hi': 7, 'mi': 8, 'pl': 9, 'lt': 12, 'ge': 13, 'le': 14, 'gt': 15,
}
WIDTHS = {'b': 8, 'w': 16, 'l': 32, 'q': 64}
MODIFIER_WIDTHS = {'b': 8, 'w': 16, 'k': 32, 'q': 64}
OPERAND = re.compile(r'\$(?:([0-9]+)|\{([0-9]+)(?::([a-z]))?\})')
ARM_IMMEDIATE = re.compile(r'#(0[xX][0-9a-fA-F]+|[0-9]+)')
INTEGER_LITERAL = re.compile(r'[+-]?(?:0[xX][0-9a-fA-F]+|[0-9]+)')
INTEL_HEX_LITERAL = re.compile(r'[+-]?[0-9][0-9a-fA-F]*[hH]')
TEMPLATE_MARKERS = re.compile(r'\$\$|\$\(|\$\||\$\)|\$\{:comment\}')
BYTE_REVERSES = {'bswap': None, 'rev': None, 'rev16': 16, 'rev32': 32, 'rev64': 64}
SOURCE_WRITES = frozenset(('mov', 'not', *BYTE_REVERSES))
LOGICAL = frozenset(('and', 'or', 'xor'))
FLAG_WRITES = LOGICAL | {'add', 'sub', 'zero'}


def prepare_template(template, dialect, comment):
    """Choose the LLVM dialect alternatives before parsing the assembly text."""
    segments = []
    start = 0
    alternative = None
    for marker in TEMPLATE_MARKERS.finditer(template):
        selected = alternative in (None, dialect)
        if selected:
            segments.append(template[start:marker.start()])
        token = marker[0]
        if token == '$(':
            if alternative is not None:
                raise ValueError('nested inline asm dialect alternatives are unsupported')
            alternative = 0
        elif token in ('$|', '$)'):
            if alternative is None:
                raise ValueError('inline asm dialect alternative is missing its opening marker')
            alternative = None if token == '$)' else alternative + 1
        elif selected:
            segments.append(comment if token == '${:comment}' else token)
        start = marker.end()
    if alternative is not None:
        raise ValueError('unterminated inline asm dialect alternative')
    segments.append(template[start:])
    return ''.join(segments)


def integer_literal(spelling):
    digits = spelling.lstrip('+-')
    if digits.lower().startswith('0x'):
        return int(spelling, 16)
    if digits.startswith('0'):
        return int(spelling, 8)
    return int(spelling, 10)


def arm_logical_immediate(value, width):
    """Recognize a repeated bit pattern containing one circular run of ones."""
    full_mask = (1 << width) - 1
    for size in (2, 4, 8, 16, 32, 64):
        if size > width:
            break
        mask = (1 << size) - 1
        pattern = value & mask
        rotated = ((pattern << 1) & mask) | (pattern >> (size - 1))
        if (pattern ^ rotated).bit_count() == 2 and value == pattern * (full_mask // mask):
            return True
    return False


def decode(template, constraints, input_widths, constants, destination_count, *, arch, output_widths, intel):
    if intel and arch != 'x86_64':
        raise ValueError('Intel inline asm requires an x86-64 target')
    fields = constraints.split(',') if constraints else []
    output_count = len(output_widths)
    input_end = output_count + len(input_widths)
    outputs, inputs, rest = fields[:output_count], fields[output_count:input_end], fields[input_end:]
    labels, clobbers = rest[:destination_count], rest[destination_count:]
    if len(outputs) != output_count or any(item not in ('=r', '=&r') for item in outputs):
        raise ValueError('inline asm outputs require integer register constraints')
    if (len(inputs) != len(input_widths) or labels != ['!i'] * destination_count
            or any(not re.fullmatch(r'~\{[a-zA-Z0-9_.]+\}', item) for item in clobbers)):
        raise ValueError('inline asm requires register or constant inputs, label constraints, and optional clobbers')

    slots = list(range(input_end))
    tied = [None] * output_count
    for index, kind in enumerate(inputs):
        if kind == 'r':
            continue
        if kind == 'i':
            if constants[index] is None:
                raise ValueError('inline asm immediate constraints require integer constants')
            continue
        if not re.fullmatch(r'[0-9]+', kind):
            raise ValueError('inline asm requires register, constant, or tied inputs')
        output = int(kind)
        if (output >= output_count or tied[output] is not None
                or output_widths[output] != input_widths[index]):
            raise ValueError('inline asm tied input requires a unique output of matching width')
        tied[output] = index
        slots[output_count + index] = output
    widths = (*output_widths, *input_widths)
    kinds = ['r'] * output_count + inputs

    def register_index(reference):
        if reference is None:
            return None
        index = int(reference[1] or reference[2])
        return slots[index] if index < len(slots) else None

    def x86_register_width(token):
        reference = OPERAND.fullmatch(token)
        index = register_index(reference)
        if index is None or kinds[index] != 'r':
            raise ValueError(f'inline asm requires a register operand for {token}')
        return MODIFIER_WIDTHS.get(reference[3], widths[index])

    def operand(token, width, *, destination=False, wide_immediate=False):
        att_prefix = not intel and token.startswith('$$')
        spelling = token[2:] if att_prefix else token
        reference = OPERAND.fullmatch(spelling)
        if not destination and (intel or att_prefix) and INTEGER_LITERAL.fullmatch(spelling):
            value = integer_literal(spelling)
        elif not destination and intel and INTEL_HEX_LITERAL.fullmatch(spelling):
            value = int(spelling[:-1], 16)
        elif reference:
            index = register_index(reference)
            if index is None:
                raise ValueError(f'invalid inline asm input operand {token}')
            modifier = reference[3]
            if kinds[index] == 'r' and not att_prefix:
                if (width != widths[index] if modifier is None else
                        MODIFIER_WIDTHS.get(modifier) != width or width > widths[index]):
                    raise ValueError(f'inline asm register width does not match the instruction for {token}')
                return index, 0
            immediate_modifier = modifier in (None, 'c') if intel else modifier == ('c' if att_prefix else None)
            if kinds[index] != 'i' or destination or not immediate_modifier:
                raise ValueError(f'unsupported inline asm immediate operand {token}')
            value = constants[index - output_count]
        else:
            raise ValueError(f'unsupported inline asm operand {token}')

        # Arithmetic and comparisons with a 64-bit register sign-extend from imm32.
        sign_extended = width == 64 and not wide_immediate
        limit = 32 if sign_extended else width
        upper = 1 << (limit - int(sign_extended))
        if sign_extended and (1 << 63) <= value < (1 << 64):
            value -= 1 << 64
        if not -(1 << (limit - 1)) <= value < upper:
            raise ValueError(f'inline asm immediate is out of range for {width} bits')
        return None, value

    def label(token):
        reference = re.fullmatch(r'\$\{([0-9]+):l\}', token)
        index = int(reference[1]) - len(slots) if reference else -1
        if not 0 <= index < destination_count:
            raise ValueError('inline asm jump requires a declared indirect label operand')
        return index

    def aarch64_register(token):
        reference = OPERAND.fullmatch(token)
        index = register_index(reference)
        if index is None or kinds[index] != 'r' or reference[3] not in (None, 'w', 'x'):
            raise ValueError('inline asm requires an AArch64 register operand')
        return index, 32 if reference[3] == 'w' else 64

    def aarch64_jump(name, args):
        if name in ('b', 'b.al'):
            return Jump(None, label(args))
        if name.startswith('b.') and name[2:] in ARM_CONDITIONS:
            if not has_flags:
                raise ValueError('inline asm conditional branch requires a preceding cmp, cmn, or tst')
            return Jump(ARM_CONDITIONS[name[2:]], label(args))
        if name not in ('cbz', 'cbnz', 'tbz', 'tbnz'):
            raise ValueError(f'unsupported inline asm instruction {name}')
        operands = [token.strip() for token in args.split(',')]
        test_bit = name.startswith('t')
        if len(operands) != (3 if test_bit else 2):
            raise ValueError(f'inline asm {name} operand count is invalid')
        index, width = aarch64_register(operands[0])
        bit = None
        if test_bit:
            literal = ARM_IMMEDIATE.fullmatch(operands[1])
            if not literal:
                raise ValueError('inline asm bit test requires a constant bit index')
            bit = integer_literal(literal[1])
            if bit >= min(width, widths[index]):
                raise ValueError('inline asm bit test exceeds the defined register width')
        elif width > widths[index]:
            raise ValueError('inline asm zero test exceeds the defined register width')
        return RegisterJump(index, width, bit, name.endswith('nz'), label(operands[-1]))

    steps = []
    has_flags = False
    written = set()
    late_output_written = False

    def check_reads(*registers):
        for index in registers:
            if index is None:
                continue
            if index < output_count:
                if tied[index] is None and index not in written:
                    raise ValueError('inline asm reads a write-only output before assigning it')
            elif late_output_written:
                raise ValueError('inline asm requires an early-clobber output before reading other registers')

    def add_operation(operation, width, dest, source, immediate=0):
        nonlocal has_flags, late_output_written
        if operation in ('xor', 'sub') and dest == source:
            # These instructions set both the register and flags independently of its entry bits.
            operation, source = 'zero', None
        step = RegisterOperation(operation, width, dest, source, immediate)
        if step.writes_output:
            if dest >= output_count or (width != widths[dest] and (width, widths[dest]) != (32, 64)):
                raise ValueError('inline asm register writes require a full output register')
        if operation != 'zero':
            check_reads(source, None if operation in SOURCE_WRITES else dest)
        steps.append(step)
        has_flags |= operation not in SOURCE_WRITES
        if step.writes_output:
            written.add(dest)
            late_output_written |= outputs[dest] == '=r'

    def aarch64_operation(name, args):
        operands = [operand.strip() for operand in args.split(',')]
        if not 2 <= len(operands) <= 3:
            raise ValueError(f'inline asm {name} requires two operands')
        dest, width = aarch64_register(operands[0])
        if width > widths[dest]:
            raise ValueError(f'inline asm {name} exceeds the defined register width')
        if name in ('rev32', 'rev64') and width != 64:
            raise ValueError(f'inline asm {name} requires 64-bit registers')
        literal = ARM_IMMEDIATE.fullmatch(operands[1])
        if literal and name not in SOURCE_WRITES:
            value = integer_literal(literal[1])
            if name == 'tst':
                if len(operands) != 2 or not arm_logical_immediate(value, width):
                    raise ValueError('inline asm tst requires an encodable AArch64 bitmask')
            else:
                shift = re.fullmatch(r'lsl\s+#(0|12)', operands[2].lower()) if len(operands) == 3 else None
                if value > 4095 or len(operands) == 3 and not shift:
                    raise ValueError(f'inline asm {name} requires a 12-bit immediate with an optional lsl #12')
                if shift:
                    value <<= int(shift[1])
            add_operation(name, width, dest, None, value)
        else:
            source, source_width = aarch64_register(operands[1])
            if len(operands) != 2 or source_width != width or width > widths[source]:
                raise ValueError(f'inline asm {name} requires matching, defined register widths')
            add_operation(name, width, dest, source)

    comment = '#' if arch == 'x86_64' else '//'
    prepared = prepare_template(template, int(intel), comment)
    for line in prepared.splitlines():
        for statement in line.partition(comment)[0].split(';'):
            instruction = statement.split(None, 1)
            if not instruction:
                continue
            if arch not in ('x86_64', 'aarch64'):
                raise ValueError('inline asm instructions require an x86-64 or AArch64 target')
            name = instruction[0].lower()
            args = instruction[1].strip() if len(instruction) == 2 else ''
            if name == 'nop' and not args:
                continue
            if arch == 'aarch64':
                if name in ('mov', 'cmp', 'cmn', 'tst', 'rev', 'rev16', 'rev32', 'rev64'):
                    aarch64_operation(name, args)
                else:
                    jump = aarch64_jump(name, args)
                    if isinstance(jump, RegisterJump):
                        check_reads(jump.register)
                    steps.append(jump)
                continue
            operation = re.fullmatch(r'(cmp|test|movabs|mov|add|sub|and|or|xor)([bwlq]?)', name)
            if operation:
                operands = args.split(',')
                if len(operands) != 2:
                    raise ValueError(f'inline asm {name} requires two operands')
                mnemonic, suffix = operation.groups()
                if intel and suffix:
                    raise ValueError(f'inline asm Intel instruction {name} requires an unsuffixed mnemonic')
                dest_text, source_text = (token.strip() for token in (operands if intel else reversed(operands)))
                width = WIDTHS[suffix] if suffix else x86_register_width(dest_text)
                move = mnemonic in ('mov', 'movabs')
                source, immediate = operand(source_text, width, wide_immediate=move)
                dest, _ = operand(dest_text, width, destination=True)
                if mnemonic == 'movabs' and (width != 64 or source is not None):
                    raise ValueError('inline asm movabs requires a 64-bit register and an immediate')
                add_operation('mov' if move else mnemonic, width, dest, source, immediate)
            elif unary := re.fullmatch(r'(bswap|not)([bwlq]?)', name):
                mnemonic, suffix = unary.groups()
                if intel and suffix:
                    raise ValueError(f'inline asm Intel instruction {name} requires an unsuffixed mnemonic')
                width = WIDTHS[suffix] if suffix else x86_register_width(args)
                if mnemonic == 'bswap' and width not in (32, 64):
                    raise ValueError('inline asm bswap requires a 32- or 64-bit register')
                dest, _ = operand(args, width, destination=True)
                add_operation(mnemonic, width, dest, dest)
            elif name == 'jmp' or name in CONDITIONS:
                target = label(args)
                if name != 'jmp' and not has_flags:
                    raise ValueError('inline asm conditional jump requires a preceding cmp or test '
                                     'or a flag-setting register update')
                steps.append(Jump(CONDITIONS.get(name), target))
            else:
                raise ValueError(f'unsupported inline asm instruction {name}')
    return Template(tuple(steps), tuple(output_widths), tuple(tied))


def register_operation(circuit, operation, dest, source):
    if operation == 'mov':
        return source, None
    if operation == 'not':
        return circuit.bitwise('xor', source, circuit.const(-1, source.width)), None
    if operation in BYTE_REVERSES:
        return source.reverse_bytes(BYTE_REVERSES[operation]), None
    if operation in ('cmp', 'sub'):
        result = circuit.add(dest, source, True)
        carry = circuit.lt(dest, source)
        different_signs = circuit.XOR(dest.bits[-1], source.bits[-1])
        overflow = circuit.AND(different_signs, circuit.XOR(dest.bits[-1], result.bits[-1]))
    elif operation in ('add', 'cmn'):
        result = circuit.add(dest, source)
        carry = circuit.lt(result, dest)
        if operation == 'cmn':
            carry = circuit.NOT(carry)
        different_signs = circuit.XOR(dest.bits[-1], source.bits[-1])
        overflow = circuit.AND(circuit.NOT(different_signs), circuit.XOR(dest.bits[-1], result.bits[-1]))
    else:
        if operation == 'zero':
            result = circuit.const(0, dest.width)
        else:
            result = circuit.bitwise(operation if operation in LOGICAL else 'and', dest, source)
        carry = int(operation == 'tst')
        overflow = 0
    zero = circuit.NOT(circuit.nonzero(result))
    sign = result.bits[-1]
    odd = 0
    for bit in result.bits[:8]:
        odd = circuit.XOR(odd, bit)
    signed_less = circuit.XOR(sign, overflow)
    return result, (overflow, carry, zero, circuit.OR(carry, zero),
                    sign, circuit.NOT(odd), signed_less, circuit.OR(signed_less, zero))
