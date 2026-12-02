# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Build a Code 128 font that encodes asset IDs during OpenType shaping."""

import argparse
from collections import defaultdict
from copy import deepcopy
from pathlib import Path
import sys

from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.transformPen import TransformPen
from fontTools.pens.ttGlyphPen import TTGlyphPen

from encoding_plan import (BASE_MODES, FUNCTIONS, START, UPPER_INPUTS, byte_symbol,
                           input_byte, input_kind, plan_for_kinds, start_mode)

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "decoders" / "shared"))
from font_metadata import DEFAULT_BASE, load_base_font, mark_modified_font, replace_font_names


FONT = Path(__file__).resolve().with_name("code128-font.ttf")
FAMILY = "Code 128 Encoder"
MAX_LENGTH = 128
MAX_GS1_LENGTH = 48
# Staying in A or B, choose the set with fewer SHIFTs (at most half the
# bytes). Start unlatched or spend two FNC4s to latch, whichever needs fewer
# FNC4s overall (at most half the bytes plus one). GS1 always fits in Set B
# with one function symbol in addition to its data.
MAX_SYMBOLS = max(2 * MAX_LENGTH + 1, MAX_GS1_LENGTH + 1)
MODULUS = 103
STOP = 106
GS1 = 0xE100
BYTE_ALIAS_BASE = 0xE200
# Include "#" from GS1 character set 39 alongside the set 82 punctuation.
GS1_PUNCTUATION = '!"#%&\'()*+,-./:;<=>?_'
ASCII_GS1_MARKER = "code128.asciiGS1Marker"
ASCII_GS1_SEPARATOR = "code128.asciiGS1Separator"
MODULE = 20  # Font units in the 2048-unit Roboto base.
QUIET_MODULES = 10
BAR_HEIGHT = 1280

# Alternating bar/space widths, indexed by symbol value, from GS1 General
# Specifications 24.0, figure 5.4.3.2-1. The stop symbol has a seventh element.
PATTERNS = """
212222 222122 222221 121223 121322 131222 122213 122312 132212 221213
221312 231212 112232 122132 122231 113222 123122 123221 223211 221132
221231 213212 223112 312131 311222 321122 321221 312212 322112 322211
212123 212321 232121 111323 131123 131321 112313 132113 132311 211313
231113 231311 112133 112331 132131 113123 113321 133121 313121 211331
231131 213113 213311 213131 311123 311321 331121 312113 312311 332111
314111 221411 431111 111224 111422 121124 121421 141122 141221 112214
112412 122114 122411 142112 142211 241211 221114 413111 241112 134111
111242 121142 121241 114212 124112 124211 411212 421112 421211 212141
214121 412121 111143 111341 131141 114113 114311 411113 411311 113141
114131 311141 411131 211412 211214 211232 2331112
""".split()


def bar(value):
    return f"code128.bar{value:03d}"


def state(value):
    return f"code128.sum{value:03d}"


def weight(parity, value):
    return f"code128.weight{parity}.{value:03d}"


def token(value):
    return f"code128.token{value:03d}"


def tagged(codepoint):
    return f"code128.tag{codepoint:04X}"


def suffix_cost(index):
    return f"code128.cost{index:03d}"


def mode_glyph(mode, digit=None):
    code_set, upper = mode
    return f"code128.mode{code_set}{int(upper)}" + ("" if digit is None else f".{digit}")


def kind_class(kind):
    return f"Kind{kind[0]}{int(kind[1])}"


def caption_token(label):
    return f"code128.captionToken.{label}"


def caption_mark(label):
    return f"code128.captionMark.{label}"


def caption_glyph(glyph_set, cmap, text):
    """Draw the caption from the left edge of its corresponding data bar."""
    pen = TTGlyphPen(None)
    width = 11 * MODULE / len(text)
    for index, character in enumerate(text):
        source = glyph_set[cmap[ord(character)]]
        recording = DecomposingRecordingPen(glyph_set)
        source.draw(recording)
        scale = min(0.094, (width - 12) / source.width)
        left = index * width + (width - source.width * scale) / 2
        recording.replay(TransformPen(pen, (scale, 0, 0, scale, left, -225)))
    return pen.glyph()


def pattern_glyph(pattern):
    pen = TTGlyphPen(None)
    x = 0
    for index, width in enumerate(map(int, pattern)):
        end = x + width * MODULE
        if index % 2 == 0:
            pen.moveTo((x, 0))
            pen.lineTo((x, BAR_HEIGHT))
            pen.lineTo((end, BAR_HEIGHT))
            pen.lineTo((end, 0))
            pen.closePath()
        x = end
    return pen.glyph(), x


def emit_plan(groups, vectors, decisions, captions, lookup, stage):
    def cost_context(indices):
        return "[" + " ".join(suffix_cost(i) for i in indices) + "]"

    lookup("AppendEndCosts", (f"sub {tagged(cp)} by {tagged(cp)} {suffix_cost(0)};"
                              for points in groups.values() for cp in points))
    stage("PlanEnd", ["ignore sub @Tagged' @Tagged;", "sub @Tagged' lookup AppendEndCosts;"])
    stage("PlanSlots", (f"sub {tagged(cp)} by code128.planSlot {tagged(cp)};"
                        for points in groups.values() for cp in points))

    # Right-to-left substitutions store the minimum suffix costs before
    # each input glyph without consuming the glyph or changing its cluster.
    reverse_costs = defaultdict(list)
    for (kind, right), (left, _) in decisions.items():
        reverse_costs[kind, left].append(right)
    stage("SuffixCosts", (
        f"rsub code128.planSlot' @{kind_class(kind)} {cost_context(rights)} by {suffix_cost(left)};"
        for (kind, left), rights in reverse_costs.items()
    ), extension=True)

    start_vectors = defaultdict(list)
    for i, vector in enumerate(vectors):
        start_vectors[start_mode(vector)].append(i)
    start_rules = []
    for code_set, indices in start_vectors.items():
        start = START[code_set]
        prefix = f"code128.quiet {bar(start)} {state(start % MODULUS)}"
        mode = mode_glyph((code_set, False))
        name = f"Start{code_set}"
        lookup(name, [f"sub code128.begin by {prefix} {mode};",
                      f"sub code128.beginGS1 by {prefix} {token(102)} {mode};"])
        start_rules.append(f"sub [code128.begin code128.beginGS1]' lookup {name} {cost_context(indices)};")
    stage("EmitStart", start_rules)

    def write_action(cp, action):
        glyphs = [token(value) for value in action.prefix]
        if action.next_mode[0] == "P":
            # Retain the actual first digit; only the second digit makes a bar.
            glyphs.append(mode_glyph(action.next_mode, cp - ord("0")))
        else:
            if cp in FUNCTIONS:
                glyphs.append(token(FUNCTIONS[cp]))
            else:
                value = byte_symbol(input_byte(cp), action.consumed_in)
                label = f"u{cp:04X}"
                if label in captions:
                    assert captions[label][0] == value
                glyphs.append(caption_token(label) if label in captions else token(value))
            glyphs.append(mode_glyph(action.next_mode))
        return " ".join(glyphs)

    # The forward pass reads the mode left by the previous position and
    # the suffix costs on the right, and emits the chosen symbols.
    choices = defaultdict(list)
    for (kind, right), (_, actions) in decisions.items():
        for mode, action in zip(BASE_MODES, actions):
            choices[mode, kind, action].append(right)
    action_names = {}
    emit_rules = []
    for (mode, kind, action), rights in choices.items():
        key = (kind, action)
        if key not in action_names:
            name = f"Action{len(action_names)}"
            action_names[key] = name
            lookup(name, (f"sub {tagged(cp)} by {write_action(cp, action)};" for cp in groups[kind]))
        emit_rules.append(f"sub {mode_glyph(mode)} @Cost @{kind_class(kind)}' "
                          f"lookup {action_names[key]} {cost_context(rights)};")
    for upper in (False, True):
        for first in range(10):
            name = f"CompletePair{int(upper)}{first}"
            lookup(name, (f"sub {tagged(ord('0') + second)} by "
                          f"{caption_token(f'p{10 * first + second:02d}')} {mode_glyph(('C', upper))};"
                          for second in range(10)))
            emit_rules.append(f"sub {mode_glyph(('P', upper), first)} @Cost @KindDigit0' lookup {name};")
    stage("EmitData", emit_rules, extension=True)


def features(source, gs1_marker, original, captions, groups, vectors, decisions, metadata):
    weights = [[weight(parity, value) for value in range(MODULUS)] for parity in (0, 1)]
    states = [state(value) for value in range(MODULUS)]
    gs1_data = [glyph for cp, glyph in source.items()
                if 48 <= cp <= 57 or 65 <= cp <= 90 or 97 <= cp <= 122
                or chr(cp) in GS1_PUNCTUATION]
    separators = (source[0xE101], ASCII_GS1_SEPARATOR)
    gs1_body = [*gs1_data, *separators]
    ordinary = [glyph for cp, glyph in source.items() if cp != 0xE101]
    rules = ["languagesystem DFLT dflt;", "languagesystem latn dflt;"]
    for name, glyphs in (
        ("Source", source.values()), ("Ordinary", ordinary),
        ("Unsupported", sorted(set(original) - set(ordinary))),
        ("GS1Lead", [source[cp] for cp in range(48, 58)]),
        ("GS1Data", gs1_data), ("GS1Body", gs1_body),
        ("GS1Marker", [gs1_marker, ASCII_GS1_MARKER]),
        ("Separator", separators),
        ("GS1Unsupported", sorted(set(original) - set(gs1_body))),
        ("Original", original),
        ("Tagged", [tagged(cp) for cp in source]),
        ("Cost", [suffix_cost(index) for index in range(len(vectors))]),
        ("Symbol", [token(value) for value in range(MODULUS)]),
        ("Data", [bar(value) for value in range(MODULUS)]), ("State", states),
        ("Invisible", [*metadata, *(caption_mark(label) for label in captions)]),
        ("Even", weights[0]), ("Odd", weights[1]), ("Weight", weights[0] + weights[1]),
        *((kind_class(kind), [tagged(cp) for cp in points]) for kind, points in groups.items()),
    ):
        rules.append(f"@{name} = [{' '.join(glyphs)}];")

    def lookup(name, body, *, extension=False):
        modifier = " useExtension" if extension else ""
        rules.append(f"lookup {name}{modifier} {{")
        rules.extend(body)
        rules.append(f"}} {name};")

    active = []

    def stage(name, body, *, extension=False):
        lookup(name, body, extension=extension)
        active.append(name)

    # Some applications split a text run at private-use characters. Optional
    # ss01 lets editors shape the same GS1 syntax with ASCII input instead.
    lookup("GS1Syntax", [f"sub {source[ord(']')]} by {ASCII_GS1_MARKER};",
                         f"sub {source[ord('|')]} by {ASCII_GS1_SEPARATOR};"])
    lookup("Seed", (f"sub {glyph} by code128.begin {glyph};" for glyph in ordinary))
    lookup("SeedGS1", (f"sub {marker} by code128.beginGS1;"
                       for marker in (gs1_marker, ASCII_GS1_MARKER)))
    bad_separators = ("code128.badSeparator", "code128.badAsciiSeparator")
    lookup("BadSeparator", (f"sub {good} by {bad};" for good, bad in zip(separators, bad_separators)))
    stage("CheckSeparator", ["ignore sub @Separator' @GS1Data;",
                             "sub @Separator' lookup BadSeparator;"])
    # Accept a whole shaping run, including its length and character range.
    guards = ["ignore sub @Original @Ordinary';",
              "ignore sub @Ordinary'" + " @Ordinary" * MAX_LENGTH + ";"]
    guards.extend("ignore sub @Ordinary'" + " @Ordinary" * i + " @Unsupported;"
                  for i in range(MAX_LENGTH))
    stage("Begin", [*guards, "sub @Ordinary' lookup Seed;"], extension=True)
    guards = ["ignore sub @Original @GS1Marker';",
              "ignore sub @GS1Marker'" + " @GS1Body" * (MAX_GS1_LENGTH + 1) + ";"]
    guards.extend("ignore sub @GS1Marker'" + " @GS1Body" * i + " @GS1Unsupported;"
                  for i in range(MAX_GS1_LENGTH + 1))
    stage("BeginGS1", [*guards, "sub @GS1Marker' lookup SeedGS1 @GS1Lead @GS1Lead;"], extension=True)
    stage("RestoreSeparator", (f"sub {bad} by {good};" for good, bad in zip(separators, bad_separators)))
    lookup("Tag", [*(f"sub {glyph} by {tagged(cp)};" for cp, glyph in source.items()),
                   f"sub {ASCII_GS1_SEPARATOR} by {tagged(0xE101)};"])
    stage("TagRun", [f"sub [code128.begin code128.beginGS1 @Tagged] "
                     f"[@Source {ASCII_GS1_SEPARATOR}]' lookup Tag;"])
    stage("RestoreAscii", [f"sub {ASCII_GS1_MARKER} by {source[ord(']')]};",
                           f"sub {ASCII_GS1_SEPARATOR} by {source[ord('|')]};"])

    emit_plan(groups, vectors, decisions, captions, lookup, stage)

    # Optional marks are emitted before their corresponding bar. They add no
    # advance, including when a final checksum is inserted after the last bar.
    lookup("PrintCaption", (f"sub {caption_token(label)} by {caption_mark(label)} {token(value)};"
                            for label, (value, _) in captions.items()))
    stage("FlattenCaptionTokens", (f"sub {caption_token(label)} by {token(value)};"
                                   for label, (value, _) in captions.items()))

    # Each pass visits only the next unnumbered glyph. Alternating the
    # weight class prevents the pass from propagating its own position.
    for position in range(1, MAX_SYMBOLS + 1):
        # Both the modulo-103 weights and their parity repeat after 206.
        weight_position = (position - 1) % (2 * MODULUS) + 1
        if position == weight_position:
            lookup(f"Weight{position}", (
                f"sub {token(value)} by {bar(value)} {weight(position % 2, position * value % MODULUS)};"
                for value in range(MODULUS)
            ), extension=True)
        previous = "@State" if position == 1 else ("@Odd" if position % 2 == 0 else "@Even")
        stage(f"Position{position}", ["lookupflag IgnoreMarks;",
                                    f"sub {previous} @Symbol' lookup Weight{weight_position};"])

    # One forward pass replaces each position's weighted value with its
    # running sum. The previous sum is two glyphs back, before the data bar.
    for total in range(MODULUS):
        lookup(f"Add{total}", [
            f"sub @Even by [{' '.join(states[total:] + states[:total])}];",
            f"sub @Odd by [{' '.join(states[total:] + states[:total])}];",
        ])
    stage("Accumulate", [
        "lookupflag IgnoreMarks;",
        *(
        f"sub {state(total)} @Data @Weight' lookup Add{total};"
        for total in range(MODULUS)
        ),
    ], extension=True)

    lookup("Suffix", (
        f"sub {state(value)} by {bar(value)} {bar(STOP)} code128.quiet;"
        for value in range(MODULUS)
    ))
    # Intermediate states have no width or ink. Only the last one draws
    # the checksum and stop. A remaining input or weight prevents finishing.
    stage("Finish", ["lookupflag IgnoreMarks;",
                      "ignore sub @State' [@Data @Original @Weight @Symbol @Tagged];",
                      "sub @State' lookup Suffix;"])
    rules.extend(["table GDEF { GlyphClassDef , , @Invisible, ; } GDEF;",
                  "feature ss01 { lookup GS1Syntax; } ss01;",
                  "feature ss02 { lookup PrintCaption; } ss02;",
                  "feature calt {", *(f"lookup {name};" for name in active), "} calt;"])
    return "\n".join(rules)


def build_font(output=FONT):
    output = Path(output)
    with load_base_font(DEFAULT_BASE, output) as font:
        cmap = font.getBestCmap()
        order = list(font.getGlyphOrder())
        # Roboto's device-width and linear-threshold caches are indexed by
        # glyph ID. They have no records for the new, unhinted bar glyphs.
        for tag in ("GSUB", "GPOS", "GDEF", "kern", "hdmx", "LTSH"):
            if tag in font:
                del font[tag]

        def append(name, glyph, advance):
            font["glyf"][name] = glyph
            font["hmtx"].metrics[name] = (advance, 0)
            order.append(name)

        blank = TTGlyphPen(None).glyph
        codepoints = (*range(32, 127), *UPPER_INPUTS, *range(0x2400, 0x2420), 0x2421, *FUNCTIONS)
        source = {}
        for cp in (*codepoints, GS1):
            name = cmap.get(cp)
            if name is None or name in source.values():
                name = f"code128.input{cp:04X}"
                outline = cmap.get(cp, ".notdef")
                append(name, deepcopy(font["glyf"][outline]), font["hmtx"][outline][0])
                for table in font["cmap"].tables:
                    if table.isUnicode() and hasattr(table, "cmap"):
                        table.cmap[cp] = name
            source[cp] = name
        gs1_marker = source.pop(GS1)
        # A contiguous private-use alphabet keeps browser hex input in one
        # shaping run even when it mixes control and printable bytes.
        aliases = {BYTE_ALIAS_BASE + input_byte(cp): name
                   for cp, name in source.items() if cp not in FUNCTIONS}
        for table in font["cmap"].tables:
            if table.isUnicode() and hasattr(table, "cmap"):
                table.cmap.update(aliases)
        for name in ("code128.badSeparator", "code128.badAsciiSeparator",
                     ASCII_GS1_MARKER, ASCII_GS1_SEPARATOR):
            append(name, blank(), 0)
        original = tuple(order)
        for value, pattern in enumerate(PATTERNS):
            append(bar(value), *pattern_glyph(pattern))
        captions = {
            f"u{cp:04X}": (byte_symbol(input_byte(cp), "B"), chr(cp))
            for cp in (*range(32, 127), *range(0xA0, 0x100))
        }
        captions.update({f"p{value:02d}": (value, f"{value:02d}") for value in range(100)})
        glyph_set = font.getGlyphSet()
        for label, (_, label_text) in captions.items():
            append(caption_token(label), blank(), 0)
            append(caption_mark(label), caption_glyph(glyph_set, source, label_text), 0)
        groups = defaultdict(list)
        for cp in source:
            groups[input_kind(cp)].append(cp)
        vectors, decisions = plan_for_kinds(sorted(groups))
        metadata = (
            "code128.planSlot", *(suffix_cost(i) for i in range(len(vectors))),
            *(mode_glyph(mode) for mode in BASE_MODES),
            *(mode_glyph(("P", upper), digit) for upper in (False, True) for digit in range(10)),
        )
        for name in (
            *(tagged(cp) for cp in source), *(token(value) for value in range(MODULUS)),
            "code128.begin", "code128.beginGS1", *metadata,
        ):
            append(name, blank(), 0)
        append("code128.quiet", blank(), QUIET_MODULES * MODULE)
        for value in range(MODULUS):
            append(state(value), blank(), 0)
            for parity in (0, 1):
                append(weight(parity, value), blank(), 0)

        font.setGlyphOrder(order)
        addOpenTypeFeaturesFromString(font, features(source, gs1_marker, original, captions, groups, vectors, decisions, metadata))
        replace_font_names(font, {1: FAMILY, 2: "Regular", 3: "Code128Encoder",
                                  4: FAMILY, 6: "Code128Encoder", 16: FAMILY,
                                  17: "Regular"})
        mark_modified_font(font, "Code 128", kind="encoder")
        output.parent.mkdir(parents=True, exist_ok=True)
        font.recalcTimestamp = False
        font.save(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=FONT)
    args = parser.parse_args()
    build_font(args.output)


if __name__ == "__main__":
    main()
