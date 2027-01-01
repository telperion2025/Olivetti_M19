# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""CLI and headless-display tests — `python3 -m m19`.

The CLI is the project's first user-facing surface. These tests cover the
plumbing (screen geometry/render, artifact validation, exit codes) and one
real partial boot. The *complete* POST + DOS banner (8M steps, ~23s) is
covered by the accelerated boot probes in test_regress_m51b2.py; running
it here would dominate the suite, so the CLI test stops after 1.5M steps
and asserts the POST header lines.

Run from m-19/: python3 -m unittest discover -s tests -v
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from m19 import M19
from m19.display import geometry, screen_description, text_rows, text_screen

from m19assets import requires_roms_and_gtk

PKG = Path(__file__).resolve().parents[1]
TEXT_BASE = 0xB8000


def put(m, row, col, text, cols=40, attr=0x07):
    """Write a text run into the CGA plane at (row, col)."""
    for i, ch in enumerate(text):
        off = TEXT_BASE + 2 * (row * cols + col + i)
        m.mem.pwrite8(off, ord(ch))
        m.mem.pwrite8(off + 1, attr)


def run_cli(*args, timeout=120):
    return subprocess.run([sys.executable, "-m", "m19", *args],
                          cwd=PKG, capture_output=True, text=True,
                          timeout=timeout)


class TestDisplay(unittest.TestCase):
    """geometry()/text_rows(): the BIOS data area is the text authority."""

    def test_bda_40_columns_wins_over_cga_mode_register(self):
        # With BDA 0x449/0x44A = 01/40 the BDA must win over the CGA mode
        # register (the M19 boots 80-col via the 0x62 DIP bit, but the BDA
        # is still the text authority when explicitly set).
        m = M19()
        m.mem.pwrite8(0x449, 0x01)
        m.mem.pwrite8(0x44A, 40)
        m.video.mode = 0x28
        self.assertEqual(geometry(m), (40, 25))
        put(m, 2, 0, "HELLO")
        rows = text_rows(m)
        self.assertEqual(len(rows), 25)
        self.assertEqual(rows[2][:5], "HELLO")
        # right-trim + trailing blank rows dropped
        self.assertEqual(text_screen(m), "\n\nHELLO")

    def test_cp437_glyphs_and_control_cells(self):
        m = M19()
        m.mem.pwrite8(0x449, 0x01)
        m.mem.pwrite8(0x44A, 40)
        m.mem.pwrite8(TEXT_BASE, 0xB0)        # CP437 light shade
        m.mem.pwrite8(TEXT_BASE + 2, 0x01)    # control code -> blank
        m.mem.pwrite8(TEXT_BASE + 4, 0xDB)    # CP437 full block
        self.assertEqual(text_rows(m)[0][:3], "\u2591 \u2588")

    def test_uninitialised_bda_falls_back_to_video_mode(self):
        m = M19()           # BDA blank, CGA mode 0 = 80x25 text
        self.assertEqual(geometry(m), (80, 25))

    def test_screen_description_reports_graphics_mode(self):
        m = M19()
        self.assertEqual(screen_description(m), "80x25 text")
        m.video.mode = 0x1E       # 640-wide graphics (mode 0x40) [C]
        m.video.ctrl_3db = 0xA2   # 3DBh bit1 = 640x400 select [C]
        self.assertEqual(screen_description(m), "640x400 mono")


class TestCli(unittest.TestCase):
    def test_help(self):
        res = run_cli("--help")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Boot the Olivetti M19", res.stdout)
        self.assertIn("--watch", res.stdout)
        self.assertIn("--disk-b", res.stdout)
        self.assertIn("--save-disk-b", res.stdout)

    @requires_roms_and_gtk
    def test_bad_bios_is_a_config_error(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "bios.bin"
            bad.write_bytes(b"\x00" * 16)
            res = run_cli("--bios", str(bad), "--no-disk", "--steps", "1")
        self.assertEqual(res.returncode, 2)
        self.assertIn("16 KB", res.stderr)

    @requires_roms_and_gtk
    def test_missing_disk_is_a_config_error(self):
        res = run_cli("--disk", "/nonexistent/disk.imd", "--steps", "1")
        self.assertEqual(res.returncode, 2)
        self.assertIn("disk image not found", res.stderr)

    @requires_roms_and_gtk
    def test_blank_drive_b_is_created_and_can_be_saved(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "b-raw.img"
            res = run_cli("--no-disk", "--disk-b", str(Path(d) / "missing.img"),
                          "--save-disk-b", str(out), "--steps", "1")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("drive B starts blank", res.stderr)
            self.assertTrue(out.exists())
            self.assertEqual(out.stat().st_size, 40 * 2 * 9 * 512)
            self.assertEqual(out.read_bytes(), b"\xF6" * (40 * 2 * 9 * 512))

    @requires_roms_and_gtk
    def test_save_disk_writes_the_raw_image(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "a-raw.img"
            res = run_cli("--save-disk", str(out), "--steps", "1")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(out.stat().st_size, 40 * 2 * 9 * 512)

    @requires_roms_and_gtk
    def test_default_artifacts_resolve_and_summary_prints(self):
        res = run_cli("--steps", "2000")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("[m19]", res.stderr)
        self.assertIn("steps in", res.stderr)

    @requires_roms_and_gtk
    def test_partial_post_screen_renders(self):
        # ~2M steps, no disk: the POST header lines are on screen (80-col boot).
        res = run_cli("--no-disk", "--steps", "2000000")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Resident Diagnostics", res.stdout)
        self.assertIn("CPU (i8088)  Pass", res.stdout)
        self.assertIn("Interrupts   Pass", res.stdout)

    @requires_roms_and_gtk
    def test_frame_output_written(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "frame.ppm"
            res = run_cli("--steps", "2000", "--frame", str(out))
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertTrue(out.exists())
            self.assertTrue(out.read_bytes().startswith(b"P6\n"))
            self.assertIn("frame written", res.stderr)

    @requires_roms_and_gtk
    def test_no_autoexec_flag_wires_the_fat_patch(self):
        res = run_cli("--no-autoexec", "--steps", "2000")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("AUTOEXEC.BAT not found", res.stderr)


if __name__ == "__main__":
    unittest.main()
