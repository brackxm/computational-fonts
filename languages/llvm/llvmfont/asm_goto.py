# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Decode branch-only asm goto templates from verified LLVM IR."""

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Comparison:
    operation: str
    width: int
    destination: int
    source_register: int | None
    source_immediate: int = 0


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


# x86 Jcc encodings, including the alternate spellings accepted by GAS.
CONDITIONS = {
    'jo': 0, 'jno': 1, 'jb': 2, 'jc': 2, 'jnae': 2, 'jae': 3, 'jnb': 3, 'jnc': 3,
    'je': 4, 'jz': 4, 'jne': 5, 'jnz': 5, 'jbe': 6, 'jna': 6, 'ja': 7, 'jnbe': 7,
    'js': 8, 'jns': 9, 'jp': 10, 'jpe': 10, 'jnp': 11, 'jpo': 11,
    'jl': 12, 'jge': 13, 'jnge': 12, 'jnl': 13, 'jle': 14, 'jng': 14, 'jg': 15, 'jnle': 15,
}
WIDTHS = {'b': 8, 'w': 16, 'l': 32, 'q': 64}
MODIFIER_WIDTHS = {'b': 8, 'w': 16, 'k': 32, 'q': 64}
OPERAND = re.compile(r'\$(?:([0-9]+)|\{([0-9]+)(?::([a-z]))?\})')


def decode(template, constraints, widths, constants, destination_count, *, arch):
    fields = constraints.split(',') if constraints else []
    count = len(widths)
    inputs, rest = fields[:count], fields[count:]
    labels, clobbers = rest[:destination_count], rest[destination_count:]
    if (len(inputs) != count or any(item not in ('r', 'i') for item in inputs)
            or labels != ['!i'] * destination_count
            or any(not re.fullmatch(r'~\{[a-zA-Z0-9_.]+\}', item) for item in clobbers)):
        raise ValueError('asm goto requires register or constant inputs, label constraints, and optional clobbers')
    if any(kind == 'i' and constant is None for kind, constant in zip(inputs, constants)):
        raise ValueError('asm goto immediate constraints require integer constants')

    def operand(token, width, *, destination=False):
        literal = re.fullmatch(r'\$\$([+-]?(?:0[xX][0-9a-fA-F]+|[0-9]+))', token)
        reference = OPERAND.fullmatch(token)
        if literal and not destination:
            spelling = literal[1]
            value = int(spelling, 16 if 'x' in spelling.lower() else 10)
        elif reference:
            index = int(reference[1] or reference[2])
            if index >= count:
                raise ValueError(f'invalid asm goto input operand {token}')
            modifier = reference[3]
            if inputs[index] == 'r':
                if (width != widths[index] if modifier is None else
                        MODIFIER_WIDTHS.get(modifier) != width or width > widths[index]):
                    raise ValueError(f'asm goto register width does not match the instruction for {token}')
                return index, 0
            if destination or modifier is not None:
                raise ValueError(f'unsupported asm goto immediate operand {token}')
            value = constants[index]
        else:
            raise ValueError(f'unsupported asm goto operand {token}')

        # A 64-bit CMP/TEST takes an immediate sign-extended from 32 bits.
        limit = 32 if width == 64 else width
        upper = 1 << (limit - int(width == 64))
        if not -(1 << (limit - 1)) <= value < upper:
            raise ValueError(f'asm goto immediate is out of range for {width} bits')
        return None, value

    def label(token):
        reference = re.fullmatch(r'\$\{([0-9]+):l\}', token)
        index = int(reference[1]) - count if reference else -1
        if not 0 <= index < destination_count:
            raise ValueError('asm goto jump requires a declared indirect label operand')
        return index

    def aarch64_jump(name, args):
        if name == 'b':
            return Jump(None, label(args))
        if name not in ('cbz', 'cbnz', 'tbz', 'tbnz'):
            raise ValueError(f'unsupported asm goto instruction {name}')
        operands = [token.strip() for token in args.split(',')]
        test_bit = name.startswith('t')
        if len(operands) != (3 if test_bit else 2):
            raise ValueError(f'asm goto {name} operand count is invalid')
        register = OPERAND.fullmatch(operands[0])
        index = int(register[1] or register[2]) if register else count
        if index >= count or inputs[index] != 'r' or register[3] not in (None, 'w', 'x'):
            raise ValueError('asm goto register test requires a register input')
        width = 32 if register[3] == 'w' else 64
        bit = None
        if test_bit:
            literal = re.fullmatch(r'#(0[xX][0-9a-fA-F]+|[0-9]+)', operands[1])
            if not literal:
                raise ValueError('asm goto bit test requires a constant bit index')
            bit = int(literal[1], 16 if 'x' in literal[1].lower() else 10)
            if bit >= min(width, widths[index]):
                raise ValueError('asm goto bit test exceeds the defined register width')
        elif width > widths[index]:
            raise ValueError('asm goto zero test exceeds the defined register width')
        return RegisterJump(index, width, bit, name.endswith('nz'), label(operands[-1]))

    steps = []
    compared = False
    comment = '#' if arch == 'x86_64' else '//'
    for line in template.splitlines():
        for statement in line.partition(comment)[0].split(';'):
            instruction = statement.split(None, 1)
            if not instruction:
                continue
            if arch not in ('x86_64', 'aarch64'):
                raise ValueError('asm goto instructions require an x86-64 or AArch64 target')
            name = instruction[0].lower()
            args = instruction[1].strip() if len(instruction) == 2 else ''
            if name == 'nop' and not args:
                continue
            if arch == 'aarch64':
                steps.append(aarch64_jump(name, args))
                continue
            comparison = re.fullmatch(r'(cmp|test)([bwlq])', name)
            if comparison:
                operands = args.split(',')
                if len(operands) != 2:
                    raise ValueError(f'asm goto {name} requires two operands')
                width = WIDTHS[comparison[2]]
                source, immediate = operand(operands[0].strip(), width)
                dest, _ = operand(operands[1].strip(), width, destination=True)
                steps.append(Comparison(comparison[1], width, dest, source, immediate))
                compared = True
            elif name == 'jmp' or name in CONDITIONS:
                target = label(args)
                if name != 'jmp' and not compared:
                    raise ValueError('asm goto conditional jump requires a preceding cmp or test')
                steps.append(Jump(CONDITIONS.get(name), target))
            else:
                raise ValueError(f'unsupported asm goto instruction {name}')
    return tuple(steps)


def condition_flags(circuit, operation, dest, source):
    if operation == 'cmp':
        result = circuit.add(dest, source, True)
        carry = circuit.lt(dest, source)
        overflow = circuit.AND(circuit.XOR(dest.bits[-1], source.bits[-1]),
                               circuit.XOR(dest.bits[-1], result.bits[-1]))
    else:
        result = circuit.bitwise('and', dest, source)
        carry = overflow = 0
    zero = circuit.NOT(circuit.nonzero(result))
    sign = result.bits[-1]
    odd = 0
    for bit in result.bits[:8]:
        odd = circuit.XOR(odd, bit)
    signed_less = circuit.XOR(sign, overflow)
    return (overflow, carry, zero, circuit.OR(carry, zero),
            sign, circuit.NOT(odd), signed_less, circuit.OR(signed_less, zero))
