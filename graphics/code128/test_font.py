# Copyright 2026 Michael Brackx
# SPDX-License-Identifier: Apache-2.0
"""Verify shaping from raw text and measure the resulting barcode outlines."""

from heapq import heappop, heappush
from itertools import product
from pathlib import Path
import random
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree
from zipfile import ZipFile

from fontTools.ttLib import TTFont
import uharfbuzz as hb

from build import BYTE_ALIAS_BASE, FONT, MAX_GS1_LENGTH, MAX_LENGTH, build_font


class Code128Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        path = Path(temp.name) / "rebuilt.ttf"
        build_font(path)
        cls.engines = []
        for artifact in (FONT, path):
            font = TTFont(artifact)
            cls.addClassCleanup(font.close)
            cls.engines.append((font, hb.Font(hb.Face(artifact.read_bytes()))))

    def shape(self, engine, source, **features):
        if not source:
            return []
        font, shaper = engine
        buffer = hb.Buffer()
        buffer.add_str(source)
        buffer.guess_segment_properties()
        hb.shape(shaper, buffer, features)
        return [(font.getGlyphName(info.codepoint), position.x_advance, position.x_offset)
                for info, position in zip(buffer.glyph_infos, buffer.glyph_positions)]

    def assert_barcode(self, engine, source, **features):
        shaped = self.shape(engine, source, **features)
        metadata = ("code128.cost", "code128.mode")
        for name, advance, offset in shaped:
            if name.startswith(metadata):
                self.assertEqual((advance, offset), (0, 0))
                self.assertEqual(engine[0]["glyf"][name].numberOfContours, 0)
        shaped = [entry for entry in shaped if not entry[0].startswith(metadata)]
        self.assertEqual(shaped[0], ("code128.quiet", 200, 0))
        self.assertEqual(shaped[-1], ("code128.quiet", 200, 0))
        symbols = []
        for name, advance, offset in shaped[1:-1]:
            self.assertEqual(offset, 0)
            if name.startswith("code128.bar"):
                symbol = int(name.removeprefix("code128.bar"))
                self.assertEqual(advance, 260 if symbol == 106 else 220)
                symbols.append(symbol)
            else:
                self.assertTrue(name.startswith("code128.sum"), name)
                self.assertEqual(advance, 0)
                self.assertEqual(engine[0]["glyf"][name].numberOfContours, 0)
        self.assertIn(symbols[0], (103, 104, 105))
        self.assertEqual(symbols[-1], 106)
        start, *data = symbols[:-2]
        self.assertEqual(symbols[-2], (start + sum(i * value for i, value in enumerate(data, 1))) % 103)
        return start, data, symbols[-2]

    def decode(self, start, symbols):
        decoded = []
        code_set = {103: "A", 104: "B", 105: "C"}[start]
        upper_latched = False
        upper_shift = False
        shift = False
        for value in symbols:
            upper = 128 if upper_latched != upper_shift else 0
            data_set = ("B" if code_set == "A" else "A") if shift else code_set
            if value == 102:
                decoded.append("\ue101")
            elif code_set == "C":
                if value in (100, 101):
                    code_set = "B" if value == 100 else "A"
                else:
                    decoded.append(f"{value:02}")
            elif value < 96:
                plain = value - 64 if data_set == "A" and value >= 64 else value + 32
                decoded.append(chr(plain + upper))
                upper_shift = shift = False
            elif value == 99:
                code_set = "C"
            elif value == (101 if code_set == "A" else 100):
                if upper_shift:
                    upper_latched = not upper_latched
                upper_shift = not upper_shift
            elif value in (100, 101):
                code_set = "B" if value == 100 else "A"
            elif value == 98:
                shift = True
            elif value in (96, 97):
                decoded.append("\ue103" if value == 96 else "\ue102")
        return "".join(decoded)

    def minimum_symbols(self, text):
        # Independent shortest-path oracle. It works on the whole input with
        # two-byte C edges and explicit mode transitions, rather than the
        # generator's normalized backwards vectors or split digit pairs.
        queue = [(0, 0, mode, False) for mode in "ABC"]
        distance = {}
        while queue:
            cost, i, mode, upper = heappop(queue)
            node = i, mode, upper
            if node in distance:
                continue
            distance[node] = cost
            if i == len(text):
                return cost
            for other in "ABC":
                if mode != other:
                    heappush(queue, (cost + 1, i, other, upper))
            c = text[i]
            if c == "\ue101" or (mode != "C" and c in "\ue102\ue103"):
                heappush(queue, (cost + 1, i + 1, mode, upper))
            elif mode == "C":
                if i + 1 < len(text) and all(ch in "0123456789" for ch in text[i:i + 2]):
                    heappush(queue, (cost + 1, i + 2, mode, upper))
            elif ord(c) < 256:
                byte = ord(c)
                base = byte % 128
                needs_shift = base >= 96 if mode == "A" else base < 32
                needs_fnc4 = upper != (byte >= 128)
                heappush(queue, (cost + 1 + needs_shift + needs_fnc4, i + 1, mode, upper))
            if mode != "C":
                heappush(queue, (cost + 2, i, mode, not upper))
        raise AssertionError("Input has no encoding")

    def test_all_input_symbols_lengths_and_checksum_residues(self):
        alphabet = "".join(map(chr, range(32, 127)))
        randomizer = random.Random(128)
        pairs = {(104 + ord(a) - 32 + 2 * (ord(b) - 32)) % 103: a + b
                 for a in alphabet[:12] for b in alphabet}
        examples = list(alphabet) + list(pairs.values())
        examples += ["".join(randomizer.choices(alphabet, k=length)) for length in range(1, MAX_LENGTH + 1)]
        examples += ["ASSET-004217", "ASSET-004218", "00-bin.A7", "a" * MAX_LENGTH, "01" * (MAX_LENGTH // 2)]
        for engine in self.engines:
            residues = set()
            for source in examples:
                with self.subTest(source=source):
                    start, symbols, checksum = self.assert_barcode(engine, source)
                    self.assertEqual(self.decode(start, symbols), source)
                    residues.add(checksum)
            self.assertEqual(residues, set(range(103)))

    def test_numeric_compression_matches_minimum_symbol_count(self):
        runs = ["01234567890123456789"[:n] for n in range(1, 21)]
        examples = [template.format(run) for template in ("{}", "{}X", "X{}X", "X{}")
                    for run in runs]
        examples += [a + "z" + b for a in runs[:10] for b in runs[:10]]
        for engine in self.engines:
            for source in examples:
                with self.subTest(source=source):
                    start, symbols, _ = self.assert_barcode(engine, source)
                    self.assertEqual(self.decode(start, symbols), source)
                    self.assertEqual(len(symbols), self.minimum_symbols(source))

    def test_extended_bytes_control_pictures_and_functions(self):
        source = ("".join(map(chr, range(0x2400, 0x2420))) + "\u2421"
                  + "".join(map(chr, range(0xE180, 0xE1A0)))
                  + "".join(map(chr, range(0xA0, 0x100))) + "\ue102\ue103")
        expected = ("".join(map(chr, range(32))) + "\x7f"
                    + "".join(map(chr, range(128, 256))) + "\ue102\ue103")
        for engine in self.engines:
            for i in range(0, len(source), MAX_LENGTH):
                start, symbols, _ = self.assert_barcode(engine, source[i:i + MAX_LENGTH])
                self.assertEqual(self.decode(start, symbols), expected[i:i + MAX_LENGTH])
            start, symbols, _ = self.assert_barcode(engine, "\ue180" * MAX_LENGTH)
            self.assertEqual((start, len(symbols)), (103, MAX_LENGTH + 2))
            self.assertEqual(self.decode(start, symbols), "\x80" * MAX_LENGTH)

    def test_start_a_and_persistent_switches_to_set_a(self):
        examples = (
            ("␀␁A", 103, [64, 65, 33]),
            ("xyz␀␁x␂␃xyz", 104, [88, 89, 90, 101, 64, 65, 98, 88, 66, 67, 100, 88, 89, 90]),
            ("12345678␀␁␂", 105, [12, 34, 56, 78, 101, 64, 65, 66]),
            ("xyz␁xyz", 104, [88, 89, 90, 98, 65, 88, 89, 90]),
        )
        controls = {0x2400 + byte: byte for byte in range(32)}
        for engine in self.engines:
            for source, expected_start, expected_symbols in examples:
                with self.subTest(source=source):
                    start, symbols, _ = self.assert_barcode(engine, source)
                    self.assertEqual((start, symbols), (expected_start, expected_symbols))
                    self.assertEqual(self.decode(start, symbols), source.translate(controls))

    def test_browser_byte_aliases_cover_all_256_values(self):
        alphabet = bytes(range(256))
        examples = [alphabet[i:i + MAX_LENGTH] for i in range(0, len(alphabet), MAX_LENGTH)]
        examples.extend((b"A\x00\x80\xff \xa0\xad123456", b"\x00\xff" * (MAX_LENGTH // 2)))
        for engine in self.engines:
            for data in examples:
                source = "".join(chr(BYTE_ALIAS_BASE + byte) for byte in data)
                start, symbols, _ = self.assert_barcode(engine, source)
                self.assertEqual(self.decode(start, symbols), data.decode("latin-1"))
                self.assertEqual(len(symbols), self.minimum_symbols(data.decode("latin-1")))

    def test_checksum_at_the_longest_encoding(self):
        data = b"\xff\x80" * 2 + b"z\x80" * 61 + b"z\x00"
        source = "".join(chr(BYTE_ALIAS_BASE + byte) for byte in data)
        for engine in self.engines:
            start, symbols, _ = self.assert_barcode(engine, source)
            self.assertEqual(len(symbols), 257)
            self.assertEqual(self.decode(start, symbols), data.decode("latin-1"))

    def test_persistent_fnc4_can_span_numeric_mode_and_shift_one_low_byte(self):
        examples = (
            ("éé", [100, 73] * 2),
            ("ééé", [100, 100, 73, 73, 73]),
            ("éééé", [100, 100] + [73] * 4),
            ("X" + "é" * 4 + "X", [56, 100, 100] + [73] * 4 + [100, 56]),
            ("X" + "é" * 5 + "X", [56, 100, 100] + [73] * 5 + [100, 56]),
            ("é" * 5 + "123456", [100, 100] + [73] * 5 + [99, 12, 34, 56]),
            ("123456" + "é" * 3, [12, 34, 56, 100, 100, 100, 73, 73, 73]),
            ("é" * 5 + "x" + "é" * 5, [100, 100] + [73] * 5 + [100, 88] + [73] * 5),
            ("é" * 5 + "123456" + "é" * 5, [100, 100] + [73] * 5 + [99, 12, 34, 56, 100] + [73] * 5),
        )
        for engine in self.engines:
            for source, expected in examples:
                with self.subTest(source=source):
                    start, symbols, _ = self.assert_barcode(engine, source)
                    self.assertEqual(symbols, expected)
                    self.assertEqual(self.decode(start, symbols), source)
                    self.assertEqual(len(symbols), self.minimum_symbols(source))

    def test_shortest_paths_preserve_mixed_payloads_and_checksums(self):
        randomizer = random.Random(100)
        alphabet = "xA09éøØÖ\ue180\ue19f\u2401\u2421\ue102\ue103"
        examples = [
            "é" * 5 + "123456" + "\ue180éé" + "Z" + "ÿ" * 8 + "\u2401",
            "ab" + "é" * 6 + "\ue102" + "é" * 6 + "\ue103" + "ø" * 8,
            "\u2400" * 3 + "xxx12345678" + "\u2401" * 8,
            "\ue181é\ue19f",
        ]
        examples.extend(
            "".join(randomizer.choices(alphabet, k=length))
            for length in range(1, MAX_LENGTH + 1)
        )
        examples.extend("".join(chars) for chars in product("0AxÉé\ue180\u2401\ue102", repeat=3))
        byte_values = {0xe180: 0x80, 0xe181: 0x81, 0xe19f: 0x9f, 0x2400: 0, 0x2401: 1, 0x2421: 0x7f}
        for engine in self.engines:
            for source in examples:
                with self.subTest(source=source):
                    start, symbols, _ = self.assert_barcode(engine, source)
                    expected = source.translate(byte_values)
                    self.assertEqual(self.decode(start, symbols), expected)
                    self.assertEqual(len(symbols), self.minimum_symbols(expected))

    def test_gs1_fnc1_and_length(self):
        cases = ("0109506000134352", "010950600013435210BATCH\ue10117271231",
                 "10123456\ue10117271231", "80100614141PART#42\ue10180111",
                 "99" + "1" * (MAX_GS1_LENGTH - 2))
        for engine in self.engines:
            for data in cases:
                start, symbols, _ = self.assert_barcode(engine, "\ue100" + data)
                self.assertEqual(symbols[0], 102)
                self.assertEqual(self.decode(start, symbols), "\ue101" + data)
                self.assertEqual(len(symbols), 1 + self.minimum_symbols(data))
            start, symbols, _ = self.assert_barcode(engine, "\ue10010123456\ue10117271231")
            self.assertEqual((start, symbols), (105, [102, 10, 12, 34, 56, 102, 17, 27, 12, 31]))

    def test_ascii_gs1_stylistic_set_preserves_ordinary_brackets_and_bars(self):
        cases = ("]010950600013435210BATCH|17271231", "]80100614141PART#42|80111")
        for engine in self.engines:
            for ascii_source in cases:
                private_source = "\ue100" + ascii_source[1:].replace("|", "\ue101")
                self.assertEqual(self.assert_barcode(engine, ascii_source, ss01=True),
                                 self.assert_barcode(engine, private_source))
                start, symbols, _ = self.assert_barcode(engine, ascii_source)
                self.assertEqual(self.decode(start, symbols), ascii_source)
            invalid = "]011234|"
            self.assertEqual(self.shape(engine, invalid, ss01=True),
                             self.shape(engine, invalid, calt=False))

    def test_browser_gs1_aliases_do_not_require_stylistic_set_one(self):
        examples = ("00106141411234567897", "010950600013435210BATCH|17271231",
                    "80100614141PART#42|80111")
        for engine in self.engines:
            for data in examples:
                with self.subTest(data=data):
                    source = "\ue100" + "".join("\ue101" if c == "|" else chr(BYTE_ALIAS_BASE + ord(c))
                                               for c in data)
                    start, symbols, _ = self.assert_barcode(engine, source, ss01=False)
                    self.assertEqual(symbols[0], 102)
                    self.assertEqual(self.decode(start, symbols), "\ue101" + data.replace("|", "\ue101"))

    def test_native_caption_sits_below_matching_bars_without_changing_their_positions(self):
        source = "A 000123456789éøØ"
        caption_names = ["u0041", "u0020", "p00", "p01", "p23", "p45", "p67", "p89",
                         "u00E9", "u00F8", "u00D8"]
        prefix = "code128.captionMark."
        for engine in self.engines:
            font, _ = engine
            with_caption = self.shape(engine, source, ss02=True)
            self.assertEqual([entry for entry in with_caption if not entry[0].startswith(prefix)],
                             self.shape(engine, source))
            marks = [name.removeprefix(prefix) for name, _, _ in with_caption if name.startswith(prefix)]
            self.assertEqual(marks, caption_names)
            for index, (name, advance, offset) in enumerate(with_caption):
                if name.startswith(prefix):
                    self.assertEqual((advance, offset), (0, 0))
                    self.assertTrue(with_caption[index + 1][0].startswith("code128.bar"))
                    glyph = font["glyf"][name]
                    if name != prefix + "u0020":
                        self.assertGreater(glyph.numberOfContours, 0)
                        self.assertLess(glyph.yMax, 0)
                        self.assertGreaterEqual(glyph.xMin, 0)
                        self.assertLessEqual(glyph.xMax, 220)
            too_long = "X" * (MAX_LENGTH + 1)
            self.assertEqual(self.shape(engine, too_long, ss02=True),
                             self.shape(engine, too_long, calt=False))

    def test_abc_scanline_matches_standard_symbol_patterns(self):
        # A known barcode with Start B, A, B, C, checksum 1, and Stop.
        # Sample the actual outlines at the centre of each module, rather
        # than trusting a glyph name to describe its bars.
        expected_widths = ("211214", "111323", "131123", "131321", "222122", "2331112")
        expected = "0" * 10 + "".join(
            "".join(("1" if i % 2 == 0 else "0") * int(width)
                    for i, width in enumerate(pattern))
            for pattern in expected_widths
        ) + "0" * 10
        for engine in self.engines:
            font, _ = engine
            actual = []
            for name, advance, _ in self.shape(engine, "ABC"):
                coordinates, contours, _ = font["glyf"][name].getCoordinates(font["glyf"])
                bars = []
                begin = 0
                for end in contours:
                    points = coordinates[begin:end + 1]
                    self.assertEqual(sorted(set(y for _, y in points)), [0, 1280])
                    bars.append((min(x for x, _ in points), max(x for x, _ in points)))
                    begin = end + 1
                actual.extend("1" if any(left < x < right for left, right in bars) else "0"
                              for x in range(10, advance, 20))
            self.assertEqual("".join(actual), expected)

    def test_invalid_runs_never_draw_partial_barcodes(self):
        examples = ("", "Q" * (MAX_LENGTH + 1), chr(BYTE_ALIAS_BASE + 0xff) * (MAX_LENGTH + 1),
                    "ABCΩDEF", "ΩABC", "ABCΩ", "ABC\tDEF", "ABC\nDEF",
                    "ABC\u200dDEF", "ABC\ue101DEF", "\ue100A192", "\ue100",
                    "\ue10001X@9", "\ue10001X\ue101", "\ue10001X\ue101\ue10110",
                    "\ue10099" + "1" * (MAX_GS1_LENGTH - 1))
        for engine in self.engines:
            for source in examples:
                with self.subTest(source=source):
                    self.assertEqual(self.shape(engine, source), self.shape(engine, source, calt=False))
            self.assertNotEqual(self.shape(engine, "ASSET-004217"),
                                self.shape(engine, "ASSET-004217", calt=False))

    def test_font_omits_incomplete_device_metric_tables(self):
        for font, _ in self.engines:
            self.assertNotIn("hdmx", font)
            self.assertNotIn("LTSH", font)

    def test_specimen_embeds_font_and_keeps_raw_ids(self):
        path = FONT.with_name("code128.odt")
        with ZipFile(path) as document:
            self.assertEqual(document.read("Fonts/computational.ttf"), FONT.read_bytes())
            text = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
            style = text + "style-name"
            paragraphs = list(ElementTree.fromstring(document.read("content.xml")).iter(text + "p"))
            self.assertEqual([p.text for p in paragraphs if p.get(style) == "Rendered"],
                             ["ASSET-004217", "00-bin.A7", "000123456789", "CAFÉ-ÁÉÍÓÚ"])
            self.assertTrue(any("Contextual Alternates enabled" in (p.text or "") for p in paragraphs))


if __name__ == "__main__":
    unittest.main()
