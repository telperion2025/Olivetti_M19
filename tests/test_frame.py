"""Framebuffer output tests — PPM/PNG for the M19 video modes.

Covers the 640x400 mono layout (the M19 3DBh mode used by the GTK menu),
text rendering through the chargen, and the CLI `--frame` plumbing.
"""
import struct
import tempfile
import unittest
from pathlib import Path

from m19 import M19
from m19.frame import png_bytes, ppm_bytes, render_frame, write_frame


class FakeChargen:
    def glyph(self, code):
        return [0xFF] * 8          # solid 8x8 cell


def mono_machine():
    m = M19()
    m.video.mode = 0x1E             # 640-wide graphics (mode 0x40) [C]
    m.video.ctrl_3db = 0xA2         # 3DBh bit1 = 640x400 select [C]
    m.chargen = FakeChargen()
    return m


class TestFrame(unittest.TestCase):
    def test_640x400_mono_pixels_and_ppm(self):
        m = mono_machine()
        self.assertEqual(m.video.resolution(), (640, 400, "mono"))
        # Four row-sets: (0,0) bank0; (0,1) bank1 at +0x2000; (639,399)
        # bank3, row 99, byte 79 at +0x6000 + 99*80 + 79.
        m.mem.pwrite8(0xB8000, 0x80)
        m.mem.pwrite8(0xB8000 + 0x2000, 0x80)
        m.mem.pwrite8(0xB8000 + 0x6000 + 99 * 80 + 79, 0x01)
        w, h, rows = render_frame(m)
        self.assertEqual((w, h), (640, 400))
        self.assertEqual(rows[0][0], (255, 255, 255))
        self.assertEqual(rows[1][0], (255, 255, 255))
        self.assertEqual(rows[0][1], (0, 0, 0))
        self.assertEqual(rows[399][639], (255, 255, 255))
        ppm = ppm_bytes((w, h, rows))
        self.assertTrue(ppm.startswith(b"P6\n640 400\n255\n"))
        self.assertEqual(len(ppm), len(b"P6\n640 400\n255\n") + 640 * 400 * 3)

    def test_png_header(self):
        m = mono_machine()
        w, h, rows = render_frame(m)
        data = png_bytes((w, h, rows))
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(data[12:16], b"IHDR")
        self.assertEqual(struct.unpack(">II", data[16:24]), (640, 400))
        self.assertEqual(data[-8:], b"IEND" + struct.pack(">I", 0xAE426082))

    def test_640x200_frame(self):
        m = M19()
        m.port_out(0x3D8, 0x1A)
        m.mem.pwrite8(0xB8000, 0x80)
        w, h, rows = render_frame(m)
        self.assertEqual((w, h), (640, 200))
        self.assertEqual(rows[0][0], (255, 255, 255))

    def test_text_mode_renders_glyphs(self):
        m = M19()
        m.chargen = FakeChargen()
        m.mem.pwrite8(0x449, 0x01)     # mode 1
        m.mem.pwrite8(0x44A, 40)
        m.mem.pwrite8(0xB8000, ord("A"))
        w, h, rows = render_frame(m)
        self.assertEqual((w, h), (320, 200))
        self.assertEqual(rows[0][0], (255, 255, 255))
        self.assertEqual(rows[7][7], (255, 255, 255))

    def test_write_frame_suffixes(self):
        m = mono_machine()
        with tempfile.TemporaryDirectory() as d:
            ppm = Path(d) / "x.ppm"
            png = Path(d) / "x.png"
            write_frame(m, ppm)
            write_frame(m, png)
            self.assertTrue(ppm.read_bytes().startswith(b"P6\n"))
            self.assertTrue(png.read_bytes().startswith(b"\x89PNG"))
            with self.assertRaises(ValueError):
                write_frame(m, Path(d) / "x.bmp")


if __name__ == "__main__":
    unittest.main()
