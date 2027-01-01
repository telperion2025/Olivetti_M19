# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Tests for the ImageDisk parser — M5.1b.

Runs against the REAL "M19 Getting to Know" dump, decoded on the fly from
the base64 file in m-19/disks/ (binary artifacts are committed as base64;
see ROADMAP standing conventions). Source: olivrea.de download id 10739
(= archive.org item m-19-gtk). Confidence [C]: every assertion was first
verified by hand against the dump bytes.
"""

import base64
import os
import struct
import unittest

from m19.imd import parse, IMDError

from m19assets import requires_gtk

DISK = os.path.join(os.path.dirname(__file__), "..", "disks", "M19GTK.IMD.b64")


def load_disk_bytes():
    with open(DISK) as f:
        return base64.b64decode(f.read())


@requires_gtk
class TestRealDump(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.imd = parse(load_disk_bytes())

    def test_header_comment(self):
        self.assertIn("IMD 1.18", self.imd.comment)
        self.assertIn("M19", self.imd.comment)

    def test_byte_exact_consumption(self):
        # parse() raises on trailing bytes, so reaching here means the
        # whole 355,731-byte file was consumed by valid track records.
        self.assertEqual(len(load_disk_bytes()), 355731)

    def test_geometry_is_360kb_pc(self):
        # 40 cylinders x 2 heads x 9 sectors x 512 bytes = 368,640 B.
        self.assertEqual(self.imd.geometry(), (40, 2, 9, 512))

    def test_all_tracks_mfm(self):
        # Mode 4 = 300 kbps MFM — the 5.25" DD recording the MFE 1920
        # drive reads (brochure: 250 Kbit/s transfer, 48 tpi [C]).
        self.assertEqual({t.mode for t in self.imd.tracks}, {4})

    def test_no_missing_sectors(self):
        for t in self.imd.tracks:
            self.assertEqual(t.missing, [], f"cyl {t.cylinder} head {t.head}")

    def test_raw_image_size(self):
        self.assertEqual(len(self.imd.to_raw_image()), 368640)

    def test_boot_sector_dos_bpb(self):
        # Sector (0,0,1) is the DOS boot sector; OEM string "Olivetti".
        # NOTE [S]: this OEM's BPB is shifted ONE byte later than the
        # standard DOS 3 layout (an extra 00 after the reserved-sectors
        # count): bps at 11, spc 13, res 14, then nfats at 16, rootents
        # 17, totsec 19, media 21, spf 22, spt 24, heads 26. Every value
        # below was verified byte-by-byte against the dump.
        boot = self.imd.read_sector(0, 0, 1)
        self.assertEqual(boot[3:11], b"Olivetti")
        self.assertEqual(struct.unpack("<H", boot[11:13])[0], 512)   # bps
        self.assertEqual(boot[13], 2)                              # spc
        self.assertEqual(boot[14], 1)                              # reserved
        self.assertEqual(boot[16], 2)                              # nfats
        self.assertEqual(struct.unpack("<H", boot[17:19])[0], 112)  # rootents
        self.assertEqual(struct.unpack("<H", boot[19:21])[0], 720)  # totsec
        self.assertEqual(boot[21], 0xFD)                            # media
        self.assertEqual(struct.unpack("<H", boot[22:24])[0], 2)    # sec/FAT
        self.assertEqual(struct.unpack("<H", boot[24:26])[0], 9)    # spt
        self.assertEqual(struct.unpack("<H", boot[26:28])[0], 2)    # heads

    def test_interleave(self):
        # The dump's sector map is 2,3,4,...,9,1 — physical 2:1-style skew.
        self.assertEqual(self.imd.track(0, 0).sector_map,
                         [2, 3, 4, 5, 6, 7, 8, 9, 1])

    def test_root_dir_has_dos_and_tutorial(self):
        raw = self.imd.to_raw_image()
        root = raw[(1 + 2 * 2) * 512:][:112 * 32]
        names = set()
        for off in range(0, len(root), 32):
            e = root[off:off + 32]
            if e[0] == 0:
                break
            names.add(e[:8].decode("latin-1").rstrip())
        for expected in ("IO", "MSDOS", "COMMAND", "BRUN10", "AUTOEXEC"):
            self.assertIn(expected, names)
        # The tutorial chapters: P0PRINT, P0MENU, ... and the keyboard file.
        self.assertIn("TASTIERA", names)


class TestSynthetic(unittest.TestCase):
    def test_compressed_sector(self):
        # Hand-built IMD: 1 track, 1 sector, compressed (type 2) fill 0xE7.
        img = b"IMD 1.18:  test\r\n\x1a" + bytes([3, 0, 0, 1, 2, 1]) + \
              bytes([2, 0xE7])
        imd = parse(img)
        self.assertEqual(imd.read_sector(0, 0, 1), b"\xe7" * 512)

    def test_unavailable_sector(self):
        img = b"IMD 1.18:  test\r\n\x1a" + bytes([3, 0, 0, 1, 2, 1]) + b"\x00"
        imd = parse(img)
        self.assertIsNone(imd.read_sector(0, 0, 1))
        raw = imd.to_raw_image()
        self.assertEqual(raw, b"\xf6" * 512)   # padded with MFM filler

    def test_head_map_flag(self):
        # Head byte bit 7 => per-sector head map follows the sector map.
        img = b"IMD 1.18:  test\r\n\x1a" + \
              bytes([3, 0, 0x80, 1, 2, 1, 0]) + bytes([2, 0xAA])
        imd = parse(img)
        t = imd.tracks[0]
        self.assertEqual(t.head_map, [0])
        self.assertEqual(imd.read_sector(0, 0, 1), b"\xaa" * 512)

    def test_truncated_raises(self):
        with self.assertRaises(IMDError):
            parse(b"IMD 1.18:  test\r\n\x1a" + bytes([3, 0, 0, 1, 2, 1]))

    def test_not_imd_raises(self):
        with self.assertRaises(IMDError):
            parse(b"garbage")

    def test_field_order_guard(self):
        # The M19GTK dump taught the lesson: MODE, CYL, HEAD, NSEC, SECSZ.
        # A parser with nsec/secsz swapped sees secszcode=9 -> must raise.
        img = b"IMD 1.18:  test\r\n\x1a" + bytes([3, 0, 0, 2, 9])
        with self.assertRaises(IMDError):
            parse(img)


if __name__ == "__main__":
    unittest.main()
