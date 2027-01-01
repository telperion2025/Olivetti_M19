# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""DOS 3.20 image builder tests — geometry, FAT chains, committed artifact."""
import base64
import os
import struct
import unittest
from pathlib import Path

from m19 import dosdisk, imd
from m19.fat import name83

ROOT = Path(__file__).resolve().parents[1]
GTK = ROOT / "disks" / "M19GTK.IMD.b64"
SRC = ROOT / "docs" / "Dos disk 1"
HELLO = ROOT / "docs" / "dos320" / "HELLO.BAS"
COMMITTED = ROOT / "disks" / "M19DOS320.b64"


def need_sources():
    return all(p.exists() for p in
               (GTK, SRC / "IBMBIO.COM", SRC / "IBMDOS.COM",
                SRC / "COMMAND.COM", SRC / "GWBASIC.EXE", HELLO, SRC / "FORMAT.COM",
                SRC / "SYS.COM", SRC / "PEROS.BAS", SRC / "HIP HOP.BAS"))


def read_root(image):
    bps, spc, res, nfats, rootent, total, media, spf = dosdisk.parse_bpb(image)
    off = (res + nfats * spf) * bps
    out = []
    for i in range(rootent):
        e = image[off + i * 32:off + (i + 1) * 32]
        if not e or e[0] == 0:
            break
        if e[0] != 0xE5:
            out.append((bytes(e[0:11]), e[11],
                        struct.unpack_from("<H", e, 26)[0],
                        struct.unpack_from("<I", e, 28)[0]))
    return out


def read_file(image, wanted):
    bps, spc, res, nfats, rootent, total, media, spf = dosdisk.parse_bpb(image)
    data_sec = (res + nfats * spf +
                (rootent * 32 + bps - 1) // bps)
    cluster = spc * bps
    fat = image[res * bps:(res + spf) * bps]

    def next_cluster(c):
        off = c + c // 2
        v = fat[off] | (fat[off + 1] << 8)
        return (v >> 4) if c & 1 else (v & 0xFFF)

    for name, _attr, first, size in read_root(image):
        if name != name83(wanted):
            continue
        out = bytearray()
        c = first
        while 2 <= c < 0xFF8:
            off = data_sec * bps + (c - 2) * cluster
            out += image[off:off + cluster]
            c = next_cluster(c)
        return bytes(out[:size])
    raise AssertionError(f"{wanted} not found")


@unittest.skipUnless(need_sources(), "DOS 3.20 sources not present")
class TestDosDisk(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.image = dosdisk.build_dos320(ROOT)

    def test_geometry_root_and_boot_names(self):
        bps, spc, res, nfats, rootent, total, media, spf = \
            dosdisk.parse_bpb(self.image)
        self.assertEqual(len(self.image), total * bps)
        self.assertEqual((bps, spc, res, nfats, rootent, total, media, spf),
                         (512, 2, 1, 2, 112, 720, 0xFD, 2))
        self.assertEqual(bytes(self.image[0x34:0x3F]), b"IBMBIO  COM")
        self.assertEqual(bytes(self.image[0x3F:0x4A]), b"IBMDOS  COM")
        names = [n for n, *_ in read_root(self.image)]
        self.assertEqual(names, [b"IBMBIO  COM", b"IBMDOS  COM",
                                 b"COMMAND COM", b"GWBASIC EXE",
                                 b"HELLO   BAS", b"FORMAT  COM", b"SYS     COM",
                                 b"PEROS   BAS", b"HIPHOP  BAS"])

    def test_system_and_program_files_read_back(self):
        for src, size in (("IBMBIO.COM", 17672), ("IBMDOS.COM", 28480),
                          ("COMMAND.COM", 23644), ("GWBASIC.EXE", 82464)):
            self.assertEqual(read_file(self.image, src),
                             (SRC / src).read_bytes())
        self.assertIn(b"HELLO FROM M19",
                      read_file(self.image, "HELLO.BAS"))
        self.assertEqual(read_file(self.image, "FORMAT.COM"),
                         (SRC / "FORMAT.COM").read_bytes())
        self.assertEqual(read_file(self.image, "PEROS.BAS"),
                         (SRC / "PEROS.BAS").read_bytes())
        self.assertEqual(read_file(self.image, "HIPHOP.BAS"),
                         (SRC / "HIP HOP.BAS").read_bytes())

    def test_committed_image_matches_builder(self):
        if not COMMITTED.exists():
            self.skipTest("disks/M19DOS320.b64 not built")
        self.assertEqual(base64.b64decode(COMMITTED.read_bytes()),
                         self.image)


if __name__ == "__main__":
    unittest.main()
