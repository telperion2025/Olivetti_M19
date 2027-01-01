# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""FAT12 root-directory helper tests (in-memory disk diagnostics)."""
import base64
import os
import unittest

from m19 import imd
from m19.fat import find_root_entry, hide_root_entry, name83

DISK_B64 = os.path.join(os.path.dirname(__file__), os.pardir,
                        'disks', 'M19GTK.IMD.b64')


def raw_image():
    with open(DISK_B64, 'r') as f:
        return bytearray(imd.parse(base64.b64decode(f.read())).to_raw_image())


@unittest.skipUnless(os.path.exists(DISK_B64), "M19GTK disk image not present")
class TestFatRoot(unittest.TestCase):
    def test_name83(self):
        self.assertEqual(name83("AUTOEXEC.BAT"), b"AUTOEXECBAT")
        self.assertEqual(name83("command.com"), b"COMMAND COM")
        self.assertEqual(name83("INDICE"), b"INDICE     ")

    def test_find_and_hide_autoexec(self):
        img = raw_image()
        off = find_root_entry(img, "AUTOEXEC.BAT")
        self.assertIsNotNone(off)
        self.assertEqual(bytes(img[off:off + 11]), b"AUTOEXECBAT")
        self.assertTrue(hide_root_entry(img, "AUTOEXEC.BAT"))
        self.assertIsNone(find_root_entry(img, "AUTOEXEC.BAT"))
        self.assertEqual(img[off], 0xE5)

    def test_missing_file(self):
        img = raw_image()
        self.assertIsNone(find_root_entry(img, "NOFILE.TXT"))
        self.assertFalse(hide_root_entry(img, "NOFILE.TXT"))


if __name__ == "__main__":
    unittest.main()
