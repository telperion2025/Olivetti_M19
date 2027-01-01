# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""M5.1b0 tests — ROM identification, BIOS mapping, real reset, chargen.

The ROM images live base64-encoded in m-19/roms/ (archive.org item
`olivetti-m19-bios`, obtained 2026-11-27; provenance in roms/README.md).
Byte-level facts asserted here are [C] evidence.

Run from m-19/: python3 -m unittest discover -s tests -v
"""
import base64
import os
import unittest
from m19 import M19, rom

ROM_DIR = os.path.join(os.path.dirname(__file__), os.pardir, 'roms')
BIOS = os.path.join(ROM_DIR, 'bios-27128.bin')
CHARGEN = os.path.join(ROM_DIR, 'pcf3-2764.bin')
BIOS_B64 = BIOS + '.b64'
CHARGEN_B64 = CHARGEN + '.b64'


def _decode_if_needed(bin_path, b64_path):
    """Decode the base64 ROM into the binary path if absent. [C] integrity"""
    if not os.path.exists(bin_path) and os.path.exists(b64_path):
        with open(b64_path, 'r') as f:
            data = base64.b64decode(f.read())
        with open(bin_path, 'wb') as f:
            f.write(data)
    return open(bin_path, 'rb').read()


@unittest.skipUnless(os.path.exists(BIOS) and os.path.exists(CHARGEN),
                     "ROM images not present in m-19/roms/")
class TestRoms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bios = _decode_if_needed(BIOS, BIOS_B64)
        cls.cg = _decode_if_needed(CHARGEN, CHARGEN_B64)

    def test_bios_identification(self):
        # [C] byte evidence: copyright string, reset vector, date stamp
        self.assertIn(b'COPYRIGHT (C)   OLIVETTI 1985', self.bios)
        self.assertEqual(list(self.bios[0x3FF0:0x3FF5]),
                         [0xEA, 0x5B, 0xE0, 0x00, 0xF0])  # JMP F000:E05B
        self.assertIn(b'03/20/86', self.bios[0x3FE0:0x4000])
        rom.check_bios(self.bios)

    def test_chargen_identification(self):
        # [C] 512 slots at 16-byte stride; char 1 = IBM smiling face
        rom.check_chargen(self.cg)
        self.assertEqual(list(self.cg[0x10:0x18]),
                         [0x7E, 0x81, 0xA5, 0x81, 0xBD, 0x99, 0x81, 0x7E])
        # 'A' (0x41) glyph is a plausible letter shape, not zeros
        a = list(self.cg[0x41 * 16:0x41 * 16 + 8])
        self.assertNotEqual(a, [0] * 8)
        self.assertEqual(a, [0x30, 0x78, 0xCC, 0xCC, 0xFC, 0xCC, 0xCC, 0x00])

    def test_bios_mapping_and_reset_fetch(self):
        m = M19()
        m.install_roms(self.bios, self.cg)
        m.reset()
        # 8088 reset: CS=FFFF IP=0000 -> first fetch at physical FFFF0h [C]
        first = m.mem.pread8(0xFFFF0)
        self.assertEqual(first, 0xEA)  # the JMP far opcode at the reset vector
        c = m.cpu
        c.step()
        # after JMP F000:E05B: CS=F000, IP=E05B [C] (byte evidence in the dump)
        self.assertEqual(c.sreg['CS'], 0xF000)
        self.assertEqual(c.ip, 0xE05B)

    def test_reset_runs_into_bios_without_unimplemented(self):
        m = M19()
        m.install_roms(self.bios, self.cg)
        m.reset()
        # Run 2000 opcodes into the real BIOS: every decoded instruction must
        # be in our implemented base-8088 set (no UnimplementedOpcode), which
        # is the honest meaning of this test — M5.1b0 covers the entry path.
        for _ in range(2000):
            if m.cpu.halted:
                break
            m.cpu.step()
        self.assertGreater(m.cpu.steps, 100)

    def test_chargen_glyph_api(self):
        m = M19()
        m.install_roms(self.bios, self.cg)
        g = m.chargen.glyph(0x41)
        self.assertEqual(list(g), [0x30, 0x78, 0xCC, 0xCC, 0xFC, 0xCC, 0xCC, 0x00])
        # glyph code beyond 255: slot 0x100+0x41 (the Olivetti extended set)
        g2 = m.chargen.glyph(0x141)
        self.assertEqual(len(g2), 8)
