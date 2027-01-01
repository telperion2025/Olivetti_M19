# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Paku Paku demo-disk recipe (tools/mkpaku.py) on a synthetic 360 KB disk."""
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from m19 import dosdisk
from m19.disk import Disk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import mkpaku  # noqa: E402


def blank_360k():
    boot = bytearray(512)
    boot[0:3] = b"\xEB\x34\x90"
    boot[3:11] = b"TEST    "
    struct.pack_into("<HBHBHHBHHHI", boot, 11,
                     512, 2, 1, 2, 112, 720, 0xFD, 2, 9, 2, 0)
    boot[510:512] = b"\x55\xAA"
    return dosdisk.build_image(bytes(boot), [
        ("AUTOEXEC.BAT", b"ECHO OFF\r\n", 0x20)])


FILES = {"PAKU.EXE": b"MZ" + bytes(5000), "SPRITES.DAT": bytes(6720),
         "MAP.DAT": bytes(566)}


class TestMkPaku(unittest.TestCase):
    def check(self, image):
        d = Disk(bytearray(image))
        for name, data in FILES.items():
            self.assertEqual(d.read(name), data)
        self.assertEqual(d.read("AUTOEXEC.BAT"), b"PAKU\r\n")
        self.assertIsNone(d.find("README.HTM"))

    def test_from_folder_and_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "paku_1_6"
            folder.mkdir()
            for name, data in FILES.items():
                (folder / name).write_bytes(data)
            (folder / "README.HTM").write_bytes(b"<html>")
            zpath = Path(tmp) / "paku.zip"
            with zipfile.ZipFile(zpath, "w") as z:
                for p in folder.iterdir():
                    z.write(p, f"PAKU_1_6/{p.name}")
            self.check(mkpaku.build(blank_360k(), mkpaku.paku_files(folder)))
            self.check(mkpaku.build(blank_360k(), mkpaku.paku_files(zpath)))

    def test_cli_writes_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "g"
            folder.mkdir()
            for name, data in FILES.items():
                (folder / name).write_bytes(data)
            dos = Path(tmp) / "dos.img"
            dos.write_bytes(blank_360k())
            out = Path(tmp) / "out.img"
            rc = mkpaku.main(["--paku", str(folder), "--dos", str(dos),
                              "--out", str(out)])
            self.assertEqual(rc, 0)
            self.check(out.read_bytes())

    def test_missing_dos_image(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc = mkpaku.main(["--paku", tmp, "--dos", str(Path(tmp) / "x")])
            self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
