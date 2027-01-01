# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""FAT12 disk editor tests: list, extract, add, remove, free space."""
import base64
import os
import tempfile
import unittest
from pathlib import Path

from m19.disk import Disk, DiskError

ROOT = Path(__file__).resolve().parents[1]
IMAGE = ROOT / "disks" / "M19DOS320.b64"
PEROS_SRC = ROOT / "docs" / "Dos disk 1" / "PEROS.BAS"


@unittest.skipUnless(IMAGE.exists(), "M19DOS320 image not built")
class TestDisk(unittest.TestCase):
    def setUp(self):
        self.d = Disk(base64.b64decode(IMAGE.read_bytes()))

    def test_list_and_read_files(self):
        names = [e["name"] for e in self.d.entries()]
        self.assertIn("IBMBIO.COM", names)
        self.assertIn("GWBASIC.EXE", names)
        self.assertIn("HIPHOP.BAS", names)
        self.assertIn("PEROS.BAS", names)

    @unittest.skipUnless(PEROS_SRC.exists(), "DOS disk 1 sources not present")
    def test_read_matches_source(self):
        self.assertEqual(self.d.read("PEROS.BAS"), PEROS_SRC.read_bytes())

    def test_add_read_remove_multicluster(self):
        free0 = self.d.free_clusters()
        data = bytes(range(256)) * 12           # 3072 bytes -> 3 clusters
        self.d.add("NEW.TXT", data)
        self.assertEqual(self.d.read("NEW.TXT"), data)
        self.assertEqual(self.d.free_clusters(), free0 - 3)
        with self.assertRaises(DiskError):
            self.d.add("NEW.TXT", b"dup")
        self.d.remove("NEW.TXT")
        self.assertIsNone(self.d.find("NEW.TXT"))
        self.assertEqual(self.d.free_clusters(), free0)

    def test_extract(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "hello.bas"
            self.d.extract("HELLO.BAS", out)
            self.assertIn(b"HELLO FROM M19", out.read_bytes())

    def test_cli_list(self):
        import subprocess
        import sys
        r = subprocess.run([sys.executable, "tools/disk.py", "list",
                            str(IMAGE)], cwd=ROOT, capture_output=True,
                           text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("IBMBIO.COM", r.stdout)


if __name__ == "__main__":
    unittest.main()
