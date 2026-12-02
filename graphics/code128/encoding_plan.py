# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Compile a finite table for shortest-path Code 128 shaping."""

from dataclasses import dataclass


START = {"A": 103, "B": 104, "C": 105}
LATCH = {"A": 101, "B": 100, "C": 99}
FUNCTIONS = {0xE101: 102, 0xE102: 97, 0xE103: 96}
UPPER_INPUTS = (*range(0xA0, 0x100), *range(0xE180, 0xE1A0))

# P means that Code Set C has saved the first digit of a pair.
MODES = tuple((name, upper) for name in "BACP" for upper in (False, True))
MODE_INDEX = {mode: index for index, mode in enumerate(MODES)}
BASE_MODES = MODES[:6]
END_COSTS = (0,) * len(BASE_MODES) + (None,) * 2


@dataclass(frozen=True)
class Action:
    prefix: tuple[int, ...]
    consumed_in: str
    next_mode: tuple[str, bool]

    @property
    def cost(self):
        return len(self.prefix) + (self.next_mode[0] != "P")


def input_byte(codepoint):
    if 0x2400 <= codepoint <= 0x241F:
        return codepoint - 0x2400
    if codepoint == 0x2421:
        return 127
    if 0xE180 <= codepoint <= 0xE19F:
        return codepoint - 0xE100
    return codepoint


def input_kind(codepoint):
    if codepoint in FUNCTIONS:
        return ("FNCOne" if FUNCTIONS[codepoint] == 102 else "FNCAB", False)
    byte = input_byte(codepoint)
    low = byte & 127
    if 48 <= byte <= 57:
        return ("Digit", False)
    return ("OnlyA" if low < 32 else "OnlyB" if low > 95 else "Shared", byte >= 128)


def byte_symbol(byte, code_set):
    low = byte & 127
    if code_set == "A" and low < 32:
        return low + 64
    return low - 32


def mode_paths():
    """Shortest sequences that change mode without consuming data."""
    paths = {(mode, mode): () for mode in BASE_MODES}
    for mode in BASE_MODES:
        code_set, upper = mode
        for target, symbol in LATCH.items():
            if target != code_set:
                paths[mode, (target, upper)] = (symbol,)
        if code_set != "C":
            paths[mode, (code_set, not upper)] = (LATCH[code_set],) * 2
    for via in BASE_MODES:
        for start in BASE_MODES:
            for end in BASE_MODES:
                before, after = paths.get((start, via)), paths.get((via, end))
                if before is None or after is None:
                    continue
                direct = paths.get((start, end))
                if direct is None or len(before) + len(after) < len(direct):
                    paths[start, end] = before + after
    assert len(paths) == len(BASE_MODES) ** 2
    return paths


def available_actions(mode, kind, paths):
    name, input_upper = kind
    if mode[0] == "P":
        return (Action((), "C", ("C", mode[1])),) if name == "Digit" else ()

    actions = []
    for target in BASE_MODES:
        code_set, mode_upper = target
        prefix = paths[mode, target]
        if name.startswith("FNC"):
            if code_set != "C" or name == "FNCOne":
                actions.append(Action(prefix, code_set, target))
        elif code_set == "C":
            if name == "Digit":
                actions.append(Action(prefix, "C", ("P", mode_upper)))
        else:
            other = "B" if code_set == "A" else "A"
            shift = name == "Only" + other
            if mode_upper != input_upper:
                prefix += (LATCH[code_set],)  # Single FNC4; mode is unchanged.
            if shift:
                prefix += (98,)
            actions.append(Action(prefix, other if shift else code_set, target))
    # Prefer consuming in the current mode when equal-cost paths exist.
    return sorted(actions, key=lambda a: (a.cost, a.prefix, MODE_INDEX[a.next_mode]))


def plan_for_kinds(kinds):
    """Enumerate relative suffix costs and the best action per input/mode.

    Completing a C pair costs one symbol. Its first digit costs zero and
    enters P. All ordinary modes can reach one another with at most four
    symbols, so subtracting the minimum leaves a finite set of vectors.
    """
    paths = mode_paths()
    options = {kind: [available_actions(mode, kind, paths) for mode in MODES] for kind in kinds}
    vectors = [END_COSTS]
    indices = {END_COSTS: 0}
    decisions = {}
    for right in vectors:
        right_index = indices[right]
        for kind in kinds:
            costs, chosen = [], []
            for actions in options[kind]:
                best_cost, best_action = None, None
                for action in actions:
                    tail = right[MODE_INDEX[action.next_mode]]
                    if tail is None:
                        continue
                    candidate = action.cost + tail
                    if best_cost is None or candidate < best_cost:
                        best_cost, best_action = candidate, action
                costs.append(best_cost)
                chosen.append(best_action)
            minimum = min(cost for cost in costs[:len(BASE_MODES)] if cost is not None)
            left = tuple(None if cost is None else cost - minimum for cost in costs)
            if left not in indices:
                indices[left] = len(vectors)
                vectors.append(left)
            decisions[kind, right_index] = (indices[left], chosen)
    return vectors, decisions


def start_mode(costs):
    return min("BAC", key=lambda mode: costs[MODE_INDEX[mode, False]])
