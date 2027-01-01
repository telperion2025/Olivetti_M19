# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""M19 ROM support — BIOS + character generator (M5.1b0).

Sources (both obtained 2026-11-27):
- BIOS: 16 KB 27128 dump, "olivetti m19.BIN" from archive.org item
  `olivetti-m19-bios` ("Olivetti M19 BIOS eprom dump (Resident Diagnostics
  3.62)"). Contains "COPYRIGHT (C) OLIVETTI 1985" and the classic PC reset
  vector at offset 0x3FF0: EA 5B E0 00 F0 = JMP F000:E05B, plus the date
  string "03/20/86". Revision note: 3.62 here vs the 3.71 Wikipedia cites
  [S] — two BIOS revisions existed; this one is the dumped evidence.
- Chargen: 8 KB 2764 dump ("MBM2764-30 8514 107 AB PCF3.BIN", same archive.org
  item; the chip 1000bit lists as PCF3). 512 glyph slots at 16-byte stride,
  8x8 glyphs in the low bytes, high bytes zero; char 0x01 at offset 0x10 is
  the IBM smiling-face glyph. [C] (byte-level evidence)

Mapping doctrine [S]: PC/XT-style — the 16 KB ROM is mirrored through
0xF0000-0xFFFFF (four 16 KB windows) so that
  - the 8088 reset state CS=FFFF:IP=0000 fetches at FFFF0h → ROM offset
    0x3FF0 → JMP F000:E05B [C, byte evidence], and
  - segment F000:E05B → physical FE05Bh → ROM offset 0x205B.
"""

BIOS_SIZE = 0x4000
ROM_TOP = 0x100000  # 1 MB


class RomError(Exception):
    pass


def check_bios(rom):
    """Validate a 16 KB BIOS dump by its reset vector. [C] byte evidence."""
    if len(rom) != BIOS_SIZE:
        raise RomError("expected 16 KB (27128) BIOS image, got %d bytes" % len(rom))
    tail = rom[0x3FF0:0x3FF5]
    if bytes(tail) != bytes([0xEA, 0x5B, 0xE0, 0x00, 0xF0]):
        raise RomError("reset vector at 0x3FF0 is %s, expected EA 5B E0 00 F0 (JMP F000:E05B)"
                       % ' '.join('%02X' % b for b in tail))
    return True


def check_chargen(rom):
    """Validate the 8 KB chargen by the char-0x01 smiling-face glyph. [C]"""
    if len(rom) != 0x2000:
        raise RomError("expected 8 KB (2764) chargen image, got %d bytes" % len(rom))
    glyph = rom[0x10:0x18]
    if bytes(glyph) != bytes([0x7E, 0x81, 0xA5, 0x81, 0xBD, 0x99, 0x81, 0x7E]):
        raise RomError("glyph at slot 1 is not the IBM smiling face: %s"
                       % ' '.join('%02X' % b for b in glyph))
    return True


def install_bios(mem, rom):
    """Mirror the 16 KB BIOS through 0xF0000-0xFFFFF (PC doctrine). [S]"""
    check_bios(rom)
    for base in range(0xF0000, ROM_TOP, BIOS_SIZE):
        mem.m[base:base + BIOS_SIZE] = rom
    return True


class Chargen:
    """512-slot 8x8 font from the PCF3 2764. [C] byte evidence."""

    def __init__(self, rom):
        check_chargen(rom)
        self.rom = rom

    def glyph(self, code):
        """8 glyph rows for a character code (0-511)."""
        off = (code & 0x1FF) * 16
        return self.rom[off:off + 8]
