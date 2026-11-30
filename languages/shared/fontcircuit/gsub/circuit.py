"""Reusable bit-register IR and native GSUB Boolean-circuit backend.

Gates read earlier wires using mark-filtered chained contextual substitutions.
Every resolved wire keeps its identity on the tape. The runtime checks that
every gate completed before decoding the outputs. A gate has at most sixteen
local truth-table entries.
"""
from __future__ import annotations
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from typing import Callable, Iterable
import hashlib
import json
import sys

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString


MAX_POST_GLYPHS = (1<<16)-258+2


class ResourceLimit(ValueError):
    """Compilation exceeded an explicitly configured finite resource budget."""


@dataclass(frozen=True)
class Wire:
    kind: str
    sources: tuple[int, ...] = ()
    table: tuple[int, ...] = ()
    argument: int = -1
    bit: int = -1
    constant: int = 0


@dataclass(frozen=True)
class Value:
    bits: tuple[int, ...]  # little-endian wire IDs, not runtime integers

    @property
    def width(self) -> int:
        return len(self.bits)

    def reverse_bytes(self, group_width: int | None = None) -> Value:
        """Reverse the bytes inside each group without changing their bit order."""
        if group_width is None:
            group_width = self.width
        if group_width < 8 or group_width % 8 or self.width % group_width:
            raise ValueError('byte reversal requires whole byte groups')
        return Value(tuple(
            bit
            for group in range(0, self.width, group_width)
            for offset in range(group_width - 8, -1, -8)
            for bit in self.bits[group + offset : group + offset + 8]
        ))


DEFAULT_MAX_GATES = 24000
MAX_GATES = 32000


class Circuit:
    def __init__(self, max_gates: int = DEFAULT_MAX_GATES):
        if not 1 <= max_gates <= MAX_GATES:
            raise ValueError(f'max_gates must be between 1 and {MAX_GATES}')
        self.max_gates = max_gates
        self.wires = [Wire('constant', constant=0), Wire('constant', constant=1)]
        self.cache: dict[tuple, int] = {}
        self.gate_count = 0

    def const(self, value: int, width: int) -> Value:
        return Value(tuple((value >> i) & 1 for i in range(width)))

    def argument(self, index: int, width: int) -> Value:
        ids = []
        for bit in range(width):
            ids.append(len(self.wires))
            self.wires.append(Wire('argument', argument=index, bit=bit))
        return Value(tuple(ids))

    def known(self, value: Value) -> int | None:
        if all(x in (0, 1) for x in value.bits):
            return sum(x << i for i, x in enumerate(value.bits))
        return None

    def conflicting_requirements(self, *requirements: tuple[int, int], split_disjunction: bool = True) -> bool:
        """Prove a conflict by propagation and one disjunction split."""
        known = {0: 0, 1: 1}
        pending = []
        disjunction = None
        for index, required in requirements:
            if index in known:
                if known[index] != required:
                    return True
                continue
            known[index] = required
            pending.append(index)
        while pending:
            index = pending.pop()
            wire = self.wires[index]
            if wire.kind != 'gate':
                continue
            inputs = [(source, len(wire.sources) - i - 1) for i, source in enumerate(wire.sources)]
            rows = [row for row, result in enumerate(wire.table) if result == known[index]]
            for source, shift in inputs:
                if source in known:
                    rows = [row for row in rows if (row >> shift & 1) == known[source]]
            if not rows:
                return True
            if (split_disjunction and len(inputs) > 1 and len(rows) == len(wire.table) - 1 and rows[0] == 1
                    and (disjunction is None or index > disjunction)):
                # Prefer a merged execution predicate over the gates that
                # compute its branch conditions.
                disjunction = index
            for source, shift in inputs:
                if source in known:
                    continue
                possible = {row >> shift & 1 for row in rows}
                if len(possible) == 1:
                    known[source] = possible.pop()
                    pending.append(source)
        if disjunction is None:
            return False
        return all(self.conflicting_requirements(*requirements, (source, 1), split_disjunction=False)
                   for source in self.wires[disjunction].sources)

    def gate(self, sources: Iterable[int], fn: Callable[..., int]) -> int:
        original = tuple(sources)
        unique = tuple(sorted(set(original) - {0, 1}))
        if len(unique) > 4:
            raise ValueError('a primitive gate may read at most four dynamic bits')
        table = []
        for values in product((0, 1), repeat=len(unique)):
            env = {0: 0, 1: 1, **dict(zip(unique, values))}
            table.append(int(bool(fn(*(env[x] for x in original)))))
        # Remove irrelevant inputs, including unused arms of a constant mux.
        while True:
            removed = False
            for i in range(len(unique)):
                step = 1 << (len(unique) - 1 - i)
                if all(table[j] == table[j | step] for j in range(len(table)) if not j & step):
                    table = [table[j] for j in range(len(table)) if not j & step]
                    unique = unique[:i] + unique[i + 1:]
                    removed = True
                    break
            if not removed:
                break
        if not unique:
            return table[0]
        if len(unique) == 1 and table == [0, 1]:
            return unique[0]
        key = (unique, tuple(table))
        if key in self.cache:
            return self.cache[key]
        if self.gate_count >= self.max_gates:
            raise ResourceLimit(f'Boolean circuit exceeds max_gates={self.max_gates}')
        output = len(self.wires)
        self.wires.append(Wire('gate', unique, tuple(table)))
        self.cache[key] = output
        self.gate_count += 1
        return output

    def NOT(self, a): return self.gate((a,), lambda a: 1 - a)
    def AND(self, a, b): return self.gate((a, b), lambda a, b: a & b)
    def OR(self, a, b): return self.gate((a, b), lambda a, b: a | b)
    def XOR(self, a, b): return self.gate((a, b), lambda a, b: a ^ b)
    def MUX(self, c, a, b): return self.gate((c, a, b), lambda c, a, b: a if c else b)

    def mux(self, condition: int, yes: Value, no: Value) -> Value:
        if yes.width != no.width:
            raise ValueError('select value width mismatch')
        return Value(tuple(self.MUX(condition, a, b) for a, b in zip(yes.bits, no.bits)))

    def bitwise(self, op: str, a: Value, b: Value) -> Value:
        if a.width != b.width:
            raise ValueError('integer operand width mismatch')
        fn = {'and': self.AND, 'or': self.OR, 'xor': self.XOR}[op]
        return Value(tuple(fn(x, y) for x, y in zip(a.bits, b.bits)))

    def add(self, a: Value, b: Value, subtract: bool = False) -> Value:
        if a.width != b.width:
            raise ValueError('integer operand width mismatch')
        carry = int(subtract)
        out = []
        for x, y in zip(a.bits, b.bits):
            if subtract:
                out.append(self.gate((x, y, carry), lambda x, y, c: x ^ (1-y) ^ c))
                carry = self.gate((x, y, carry), lambda x, y, c: (x & (1-y)) | (x & c) | ((1-y) & c))
            else:
                out.append(self.gate((x, y, carry), lambda x, y, c: x ^ y ^ c))
                carry = self.gate((x, y, carry), lambda x, y, c: (x & y) | (x & c) | (y & c))
        return Value(tuple(out))

    def nonzero(self, a: Value, *, fan_in: int = 2) -> int:
        """Reduce bits with OR gates of up to fan_in inputs."""
        if not 2 <= fan_in <= 4:
            raise ValueError('OR reduction fan-in must be between two and four')
        layer = list(a.bits)
        while len(layer) > 1:
            groups = (layer[i:i+fan_in] for i in range(0, len(layer), fan_in))
            layer = [self.gate(group, lambda *bits: any(bits)) if len(group)>1 else group[0] for group in groups]
        return layer[0] if layer else 0

    def add_subtract(self, a: Value, b: Value, subtract: int) -> Value:
        """Add or subtract b according to one runtime bit, without a mux per bit."""
        if a.width != b.width:
            raise ValueError('integer operand width mismatch')
        carry = subtract
        out = []
        for i, (x, y) in enumerate(zip(a.bits, b.bits)):
            sources = (x, y, carry, subtract)
            out.append(self.gate(sources, lambda x,y,c,s: x ^ y ^ s ^ c))
            if i + 1 < a.width:
                carry = self.gate(sources, lambda x,y,c,s:
                                  (x & (y ^ s)) | (x & c) | ((y ^ s) & c))
        return Value(tuple(out))

    def add_if(self, a: Value, b: Value, condition: int) -> Value:
        """Conditionally add b in paired four-input sum/carry gates."""
        if a.width != b.width:
            raise ValueError('integer operand width mismatch')
        carry = 0
        out = []
        for i, (x, y) in enumerate(zip(a.bits, b.bits)):
            sources = (x, y, carry, condition)
            out.append(self.gate(sources, lambda x,y,c,t: x ^ (y & t) ^ c))
            if i + 1 < a.width:
                carry = self.gate(sources, lambda x,y,c,t:
                                  (x & y & t) | (x & c) | (y & t & c))
        return Value(tuple(out))

    def eq(self, a: Value, b: Value) -> int:
        return self.NOT(self.nonzero(self.bitwise('xor', a, b)))

    def lt(self, a: Value, b: Value, signed: bool = False) -> int:
        if a.width != b.width:
            raise ValueError('comparison operand width mismatch')
        borrow = 0
        for i, (x, y) in enumerate(zip(a.bits, b.bits)):
            if signed and i == a.width-1:
                borrow = self.gate((x,y,borrow), lambda x,y,c: (x & (1-y)) | ((1-(x^y)) & c))
            else:
                borrow = self.gate((x,y,borrow), lambda x,y,c: ((1-x) & y) | ((1-(x^y)) & c))
        return borrow

    def compare(self, op: str, a: Value, b: Value) -> Value:
        if op in ('eq', 'ne'):
            v = self.eq(a,b)
            if op == 'ne': v = self.NOT(v)
        else:
            signed = op.endswith('_s')
            if op.startswith(('gt', 'le')): a,b = b,a
            v = self.lt(a,b,signed)
            if op.startswith(('le','ge')): v = self.NOT(v)
        return Value((v,) + (0,)*31)

    def shift(self, op: str, a: Value, b: Value) -> Value:
        width = a.width
        if width & (width-1):
            raise ValueError('barrel shifter requires a power-of-two width')
        bits = a.bits
        for level in range(width.bit_length()-1):
            distance = 1 << level
            if op == 'shl': other = (0,)*distance + bits[:-distance]
            elif op == 'shr_u': other = bits[distance:] + (0,)*distance
            elif op == 'shr_s': other = bits[distance:] + (bits[-1],)*distance
            elif op == 'rotl': other = bits[-distance:] + bits[:-distance]
            elif op == 'rotr': other = bits[distance:] + bits[:distance]
            else: raise ValueError(op)
            bits = tuple(self.MUX(b.bits[level], new, old) for new,old in zip(other,bits))
        return Value(bits)

    def mul(self, a: Value, b: Value) -> Value:
        """Truncated multiplication with partial products fused into the adder.

        A row adds (a & multiplier_bit) at its bit offset. Four-input gates
        compute sum/carry directly, without storing a separate AND wire for
        each partial product. The completed low bits bypass subsequent rows.
        """
        if a.width != b.width:
            raise ValueError('integer operand width mismatch')
        acc = self.const(0,a.width)
        for i, bit in enumerate(b.bits):
            tail = self.add_if(Value(acc.bits[i:]), Value(a.bits[:a.width-i]), bit)
            acc = Value(acc.bits[:i] + tail.bits)
        return acc

    def widening_mul(self, a: Value, b: Value) -> Value:
        """Compute the exact unsigned product at twice the operand width."""
        if a.width != b.width:
            raise ValueError('integer operand width mismatch')
        width = a.width

        def resize(value, bits):
            return Value(value.bits[:bits] + (0,)*max(0,bits-value.width))

        square = a==b
        if square and width<=32:
            # A diagonal term x[i]**2 is x[i] in column 2*i. Each
            # off-diagonal product occurs twice, one column higher.
            result = self.const(0,2*width)
            for i,bit in enumerate(a.bits):
                offset = 2*i
                row = resize(Value((1,0)+a.bits[i+1:]),2*width-offset)
                tail = self.add_if(Value(result.bits[offset:]),row,bit)
                result = Value(result.bits[:offset]+tail.bits)
            return result
        # The partial-product adder is cheaper than splitting small operands.
        if width<=24:
            return self.mul(resize(a,2*width),resize(b,2*width))
        a_constant, b_constant = self.known(a), self.known(b)
        if a_constant is not None and b_constant is not None:
            return self.const(a_constant*b_constant,2*width)
        if a_constant is not None:
            a,b = b,a
            b_constant = a_constant
        # A sparse constant multiplier needs only a few rows. Dense
        # constants still benefit from splitting.
        if b_constant is not None and b_constant.bit_count()<=4:
            return self.mul(resize(a,2*width),resize(b,2*width))

        # Karatsuba splitting finds the cross terms with a third smaller
        # multiplication. The cross term fits in width+1 bits even when the
        # two halves have different widths.
        split = (width+1)//2
        a_low, a_high = Value(a.bits[:split]), Value(a.bits[split:])
        b_low, b_high = Value(b.bits[:split]), Value(b.bits[split:])
        low = self.widening_mul(a_low,b_low)
        high = self.widening_mul(a_high,b_high)
        sum_width = split+1
        a_sum = self.add(resize(a_low,sum_width),resize(a_high,sum_width))
        b_sum = a_sum if square else self.add(resize(b_low,sum_width),resize(b_high,sum_width))
        combined = self.widening_mul(a_sum,b_sum)
        cross_width = width+1
        cross = self.add(resize(combined,cross_width),resize(low,cross_width),subtract=True)
        cross = self.add(cross,resize(high,cross_width),subtract=True)
        outer = Value(low.bits+high.bits)
        upper = self.add(Value(outer.bits[split:]),resize(cross,2*width-split))
        return Value(outer.bits[:split]+upper.bits)

    def count(self, op: str, a: Value) -> Value:
        n = a.width.bit_length()
        count = self.const(0,n)
        seen = 0
        bits = a.bits[::-1] if op == 'clz' else a.bits
        for bit in bits:
            if op == 'popcnt': inc = bit
            else:
                seen = self.OR(seen,bit)
                inc = self.NOT(seen)
            count = self.add(count, Value((inc,) + (0,)*(n-1)))
        return Value(count.bits + (0,)*(a.width-n))


    def unsigned_divmod(self, a: Value, b: Value) -> tuple[Value,Value]:
        """Integer division; the calling frontend supplies its error predicates."""
        if a.width != b.width: raise ValueError('division width mismatch')
        width=a.width
        # Exact wire identities, not runtime-value specialization. These
        # eliminate a quadratic divider while retaining the caller's trap
        # predicate for a zero divisor.
        known_divisor=self.known(b)
        if known_divisor == 1:
            return a, self.const(0,width)
        if self.known(a) == 0:
            return self.const(0,width), self.const(0,width)
        if a.bits == b.bits:
            return self.const(1,width), self.const(0,width)
        # A zero-extended narrow calculation needs only its live low bits.
        # This is structural specialization: inspect constant wire IDs, never
        # runtime arguments or precomputed input/output pairs.
        active=width
        while active>1 and a.bits[active-1]==0 and b.bits[active-1]==0:
            active-=1
        if active<width:
            q,r=self.unsigned_divmod(Value(a.bits[:active]),Value(b.bits[:active]))
            padding=(0,)*(width-active)
            return Value(q.bits+padding),Value(r.bits+padding)
        if known_divisor is None:
            return self._restoring_divmod(a, b)
        # For a nonzero constant d, each completed step has 0 <= r < d.
        # The next shifted remainder needs only d.bit_length() + 1 bits,
        # even when the dividend is a full-width i64. This is a bound on
        # intermediate wires, not a specialization on invocation arguments.
        remainder_width=known_divisor.bit_length() if known_divisor else width
        remainder=self.const(0,remainder_width+1)
        divisor=Value(b.bits[:remainder_width]+(0,))
        quotient=[0]*width
        for i in reversed(range(width)):
            remainder=Value((a.bits[i],)+remainder.bits[:remainder_width])
            take=self.NOT(self.lt(remainder,divisor))
            remainder=self.mux(take,self.add(remainder,divisor,True),remainder)
            quotient[i]=take
        return Value(tuple(quotient)),Value(remainder.bits[:remainder_width]+(0,)*(width-remainder_width))

    def _restoring_divmod(self, a: Value, b: Value) -> tuple[Value,Value]:
        """Grow the remainder one bit per step and fuse subtraction/selection.

        After k dividend bits, the remainder fits k bits. A divisor with any
        nonzero bit above k cannot be subtracted; suffix ORs detect that case.
        Compute borrows first, then choose each difference bit directly in a
        four-input gate, without separate difference and mux registers. The
        last borrow and the high-divisor test fold into the quotient decision;
        its matching top remainder gate shares the same four inputs.
        """
        width = a.width
        high = [0] * (width + 1)
        for i in reversed(range(1,width)):
            high[i] = self.OR(b.bits[i], high[i + 1])
        remainder = Value(())
        quotient = [0] * width
        for k,i in enumerate(reversed(range(width)),1):
            shifted = Value((a.bits[i],) + remainder.bits)
            quotient[i],remainder = self._restore_step(shifted,b,high[k])
        return Value(tuple(quotient)), remainder

    def _restore_step(self, shifted: Value, divisor: Value, high: int = 0) -> tuple[int,Value]:
        """Subtract the divisor when it fits and return the quotient bit."""
        borrow_out = lambda x,y,c: ((1-x) & (y | c)) | (y & c)
        borrows = [0]
        for x,y in zip(shifted.bits[:-1],divisor.bits):
            borrows.append(self.gate((x,y,borrows[-1]),borrow_out))
        top = (shifted.bits[-1],divisor.bits[shifted.width-1],borrows[-1],high)
        take = self.gate(top,lambda x,y,c,h: not (h or borrow_out(x,y,c)))
        low = tuple(self.gate((x,y,c,take),lambda x,y,c,t: (x ^ y ^ c) if t else x)
                    for x,y,c in zip(shifted.bits[:-1],divisor.bits,borrows))
        last = self.gate(top,lambda x,y,c,h:
                         x if h or borrow_out(x,y,c) else x ^ y ^ c)
        return take,Value(low+(last,))

    def unsigned_remainder(self, dividend: Value, divisor: Value) -> Value:
        """Reduce a wide dividend for a nonzero divisor at divisor width."""
        split = dividend.width-divisor.width
        if split<0:
            raise ValueError('remainder requires a dividend at least as wide as the divisor')
        _,remainder = self.unsigned_divmod(Value(dividend.bits[split:]),divisor)
        padded = Value(divisor.bits+(0,))
        for bit in reversed(dividend.bits[:split]):
            shifted = Value((bit,)+remainder.bits)
            _,restored = self._restore_step(shifted,padded)
            remainder = Value(restored.bits[:-1])
        return remainder

    def fractional_divmod(self, remainder: Value, divisor: Value, bits: int) -> tuple[Value,Value]:
        """Return quotient and remainder for (remainder << bits) / divisor.

        The inputs have equal width and satisfy 0 <= remainder < divisor.
        """
        padded = Value(divisor.bits+(0,))
        quotient = [0]*bits
        for index in reversed(range(bits)):
            shifted = Value((0,)+remainder.bits)
            quotient[index],restored = self._restore_step(shifted,padded)
            remainder = Value(restored.bits[:-1])
        return Value(tuple(quotient)), remainder

    def nonrestoring_fractional_divmod(self, remainder: Value, divisor: Value,
                                      bits: int) -> tuple[Value,Value]:
        """Divide (remainder << bits) by divisor using paired adder gates.

        As in fractional_divmod, the inputs have equal width and
        0 <= remainder < divisor. A negative partial remainder is the
        unsigned remainder minus the divisor. Shifting and adding the
        divisor in the next step folds that correction into the trial.
        """
        if self.known(remainder)==0:
            return self.const(0,bits),remainder
        padded_divisor = Value(divisor.bits+(0,))
        partial = Value(remainder.bits+(0,))
        quotient = [0]*bits
        subtract = 1
        for index in reversed(range(bits)):
            # Each new partial remainder is in [-divisor, divisor). The
            # shifted intermediate can wrap at this width without changing
            # the result of the subsequent addition or subtraction.
            shifted = Value((0,)+partial.bits[:-1])
            partial = self.add_subtract(shifted,padded_divisor,subtract)
            subtract = self.NOT(partial.bits[-1])
            quotient[index] = subtract
        restored = self.add_if(Value(partial.bits[:-1]),divisor,partial.bits[-1])
        return Value(tuple(quotient)),restored

    def unsigned_sqrtrem(self, value: Value) -> tuple[Value,Value]:
        """Return floor(sqrt(value)) and the remainder after squaring it."""
        if value.width % 2:
            value = Value(value.bits + (0,))
        root = Value(())
        remainder = Value((0,))
        for index in reversed(range(0,value.width,2)):
            shifted = Value(value.bits[index:index+2] + remainder.bits)
            # Appending a one costs (2*root+1)^2 - (2*root)^2.
            trial = Value((1,0) + root.bits + (0,))
            next_bit,restored = self._restore_step(shifted,trial)
            root = Value((next_bit,) + root.bits)
            # After the step, the remainder is at most 2*root.
            remainder = Value(restored.bits[:-1])
        return root,remainder

    def materialize(self, value: Value) -> Value:
        """Copy to canonical output cells inside GSUB, never in the host decoder."""
        outputs=[]
        for source in value.bits:
            if self.gate_count >= self.max_gates:
                raise ResourceLimit(f'output materialization exceeds max_gates={self.max_gates}')
            outputs.append(len(self.wires))
            self.wires.append(Wire('gate',(source,),(0,1)))
            self.gate_count+=1
        return Value(tuple(outputs))

    def reachable(self, outputs: Iterable[int]) -> list[int]:
        live = {i for i,wire in enumerate(self.wires) if wire.kind == 'argument'}
        todo = list(outputs)
        while todo:
            i = todo.pop()
            if i in live: continue
            live.add(i)
            todo.extend(self.wires[i].sources)
        return sorted(live)

    def evaluate_for_test(self, args: list[int]) -> list[int]:
        """Circuit oracle for exhaustive unit tests; NEVER called by the shaper."""
        values = []
        for wire in self.wires:
            if wire.kind == 'constant': v = wire.constant
            elif wire.kind == 'argument': v = (args[wire.argument] >> wire.bit) & 1
            else:
                index = 0
                for source in wire.sources: index = (index << 1) | values[source]
                v = wire.table[index]
            values.append(v)
        return values


def glyph(wire: int, value: int | str) -> str:
    return f'w{wire}_{value}'


def emit_font(circuit: Circuit, results: list[Value], flags: dict[str,int],
              parameter_types: list[str], result_types: list[str], path: str | Path,
              *, extra: dict | None = None, lookup_batch_size: int | None = None,
              lookup_coalescing: bool | None = None,
              font_family: str | None = None,
              compact_extensions: bool = False,
              native_layout: bool = False) -> dict:
    """Emit ordered gate lookups and an ABI manifest.

    lookup_coalescing=None tries separate subtables before sharing adjacent
    groups; True forces the shared tier and False disables it.
    """
    results=[circuit.materialize(value) for value in results]
    flags={name:circuit.materialize(Value((wire,))).bits[0] for name,wire in flags.items()}
    roots = [bit for value in results for bit in value.bits] + list(flags.values())
    live = circuit.reachable(roots)
    names = ['.notdef','space']
    for i in live:
        names.extend((glyph(i,0),glyph(i,1)))
        if circuit.wires[i].kind == 'gate': names.append(glyph(i,'u'))
    gate_marker = None
    # .notdef and space are standard Macintosh names. Format 2 of the post
    # table assigns every register name a uint16 index starting at 258.
    if len(names)>MAX_POST_GLYPHS:
        # A shared completion marker saves one glyph ID per gate, while
        # still allowing the runtime to detect an unfinished gate.
        compact = [name for name in names if not name.endswith('_u')]+['gate.done']
        if len(compact)<=MAX_POST_GLYPHS:
            names,gate_marker = compact,'gate.done'
        elif len(names)>=65535:
            raise ResourceLimit('OpenType glyph-count limit exceeded')
        else:
            raise ResourceLimit('OpenType post glyph-name index limit exceeded')
    abi_version = 2 if gate_marker else 1
    abi = f'wasm-gsub-registers-v{abi_version}'
    # Machine registers use empty glyph outlines and a fixed PUA mapping.
    fb = FontBuilder(1000,isTTF=True)
    fb.setupGlyphOrder(names)
    fb.setupCharacterMap({32:'space', **{0xF0000+i:name for i,name in enumerate(names[2:])}})
    fb.setupGlyf({name:TTGlyphPen(None).glyph() for name in names})
    fb.setupHorizontalMetrics({name:(0,0) for name in names})
    fb.setupHorizontalHeader(ascent=800,descent=-200)
    font_names = {'familyName':'Wasm GSUB Registers','styleName':'Regular',
                      'uniqueFontIdentifier':abi,
                      'fullName':'Wasm GSUB Registers','psName':'WasmGSUBRegisters'}
    if font_family is not None:
        font_names.update(familyName=font_family, fullName=font_family,
                          uniqueFontIdentifier=f"{font_family.replace(' ', '')}-v{abi_version}",
                          psName=font_family.replace(' ', ''),
                          copyright='Copyright 2026 Michael Brackx',
                          licenseDescription='Licensed under the Apache License, Version 2.0.',
                          licenseInfoURL='https://www.apache.org/licenses/LICENSE-2.0')
    fb.setupNameTable(font_names)
    fb.setupOS2(sTypoAscender=800,sTypoDescender=-200,usWinAscent=800,usWinDescent=200)
    fb.setupPost(); fb.setupMaxp()
    fb.font['head'].created=fb.font['head'].modified=2082844800
    fb.font.recalcTimestamp=False
    from .tables import attach_tables
    gates,lookup_count,packing=attach_tables(fb.font,circuit,live,names,batch_size=lookup_batch_size,
                                           coalesce=lookup_coalescing,gate_marker=gate_marker)
    if compact_extensions:
        sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
        try:
            from fontbuild import compact_layout
        except ModuleNotFoundError as exc:
            if exc.name != 'fontbuild':
                raise
            # Copied language/shared directories retain their original layout.
        else:
            compact_layout(fb.font, preserve_headers=None)
    if native_layout:
        sys.path.insert(0, str(Path(__file__).resolve().parents[4]))
        try:
            from fontbuild import compact_native_layout
        except ModuleNotFoundError as exc:
            if exc.name != 'fontbuild':
                raise
        else:
            compact_native_layout(fb.font)
    path = Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    try:
        fb.save(str(path))
    except Exception as exc:
        from fontTools.ttLib.tables.otBase import OTLOffsetOverflowError
        if isinstance(exc, (OTLOffsetOverflowError, RecursionError)):
            raise ResourceLimit('font layout capacity exceeded; reduce compilation bounds') from exc
        raise
    manifest = {
        'abi':abi,
        'parameter_types':parameter_types,
        'result_types':result_types, 'tape':[
            {'wire':i,'kind':circuit.wires[i].kind,'argument':circuit.wires[i].argument,
             'bit':circuit.wires[i].bit,'constant':circuit.wires[i].constant} for i in live],
        'results':[list(value.bits) for value in results], 'flags':flags,
        'metrics':{'wires':len(live),'gates':gates,'glyphs':len(names),
                   'lookups':lookup_count,'font_bytes':path.stat().st_size,**packing},
        'font_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
    }
    if extra: manifest.update(extra)
    path.with_suffix('.json').write_text(json.dumps(manifest,indent=2)+'\n')
    return manifest
