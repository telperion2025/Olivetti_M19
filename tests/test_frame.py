# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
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


class BlockChargen:
    """0xDD = left half block, 0xDB = full block, everything else blank."""

    def glyph(self, code):
        if code == 0xDD:
            return [0xF0] * 8
        if code == 0xDB:
            return [0xFF] * 8
        return [0x00] * 8


def text80_machine():
    m = M19()
    m.chargen = BlockChargen()
    m.mem.pwrite8(0x449, 0x03)     # mode 3
    m.mem.pwrite8(0x44A, 80)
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
        m.port_out(0x3D9, 0x3F)        # the BIOS's mode 6 value: white
        m.mem.pwrite8(0xB8000, 0x80)
        w, h, rows = render_frame(m)
        self.assertEqual((w, h), (640, 200))
        self.assertEqual(rows[0][0], (255, 255, 255))
        m.port_out(0x3D9, 0x0E)        # foreground = 3D9h bits 0-3 [C]
        self.assertEqual(render_frame(m)[2][0][0], (255, 255, 85))

    def test_cga_320x200_palette_from_3d9(self):
        m = M19()
        m.port_out(0x3D8, 0x2A)        # mode 4
        m.port_out(0x3D9, 0x30)        # BIOS value: palette 1, bright
        m.mem.pwrite8(0xB8000, 0b00011011)   # pixels 0,1,2,3
        rows = render_frame(m)[2]
        self.assertEqual(rows[0][:4], [(0, 0, 0), (85, 255, 255),
                                       (255, 85, 255), (255, 255, 255)])
        m.port_out(0x3D9, 0x01)        # palette 0, dim, blue background
        rows = render_frame(m)[2]
        self.assertEqual(rows[0][:4], [(0, 0, 170), (0, 170, 0),
                                       (170, 0, 0), (170, 85, 0)])

    def test_colorplus_320x200x16_frame(self):
        m = M19()
        m.port_out(0x3D8, 0x0A)
        m.port_out(0x3DD, 0x10)
        # First pixel: plane 0 pair 10 (red), plane 1 pair 01 (intensity)
        # -> bright red. Second pixel: plane 1 pair 10 -> blue.
        m.mem.pwrite8(0xB8000, 0b10000000)
        m.mem.pwrite8(0xBC000, 0b01100000)
        w, h, rows = render_frame(m)
        self.assertEqual((w, h), (320, 200))
        self.assertEqual(rows[0][0], (255, 85, 85))
        self.assertEqual(rows[0][1], (0, 0, 170))

    def test_colorplus_640x200x4_frame(self):
        m = M19()
        m.port_out(0x3D8, 0x1A)
        m.port_out(0x3D9, 0x30)        # cyan/magenta/white, bright
        m.port_out(0x3DD, 0x20)
        m.mem.pwrite8(0xB8000, 0b10100000)   # plane 0: pixels 0 and 2
        m.mem.pwrite8(0xBC000, 0b01100000)   # plane 1: pixels 1 and 2
        w, h, rows = render_frame(m)
        self.assertEqual((w, h), (640, 200))
        self.assertEqual(rows[0][:4], [(85, 255, 255), (255, 85, 255),
                                       (255, 255, 255), (0, 0, 0)])

    def test_text_mode_renders_glyphs(self):
        m = M19()
        m.chargen = FakeChargen()
        m.mem.pwrite8(0x449, 0x01)     # mode 1
        m.mem.pwrite8(0x44A, 40)
        m.mem.pwrite8(0xB8000, ord("A"))
        m.mem.pwrite8(0xB8001, 0x07)   # light grey on black
        w, h, rows = render_frame(m)
        self.assertEqual((w, h), (320, 200))
        self.assertEqual(rows[0][0], (170, 170, 170))
        self.assertEqual(rows[7][7], (170, 170, 170))

    def test_text_attributes_give_cga_colours(self):
        m = text80_machine()
        m.mem.pwrite8(0xB8000, 0xDD)   # left half block
        m.mem.pwrite8(0xB8001, 0x1E)   # yellow on blue
        _, _, rows = render_frame(m)
        self.assertEqual(rows[0][0], (255, 255, 85))
        self.assertEqual(rows[0][3], (255, 255, 85))
        self.assertEqual(rows[0][7], (0, 0, 170))     # right half: blue
        self.assertEqual(rows[0][8], (0, 0, 0))   # next cell, attribute 0

    def test_blink_bit_is_background_intensity_when_blink_off(self):
        m = text80_machine()
        m.mem.pwrite8(0xB8000, 0x20)   # space: all background
        m.mem.pwrite8(0xB8001, 0xC0)   # bit 7 + red
        m.video.mode = 0x29            # blink enabled: bg = red
        self.assertEqual(render_frame(m)[2][0][0], (170, 0, 0))
        m.video.mode = 0x09            # blink disabled: bg = light red
        self.assertEqual(render_frame(m)[2][0][0], (255, 85, 85))

    def test_160x100_tweaked_text_mode(self):
        # Paku Paku's mode: 80x100 rows of 2 scanlines (R6 = 100, R9 = 1),
        # each cell a 0xDD half block giving two 4-pixel-wide pixels.
        m = text80_machine()
        m.video.crtc[6] = 100
        m.video.crtc[9] = 1
        m.video.mode = 0x09
        cell = 2 * (99 * 80 + 79)      # last cell of row 99
        m.mem.pwrite8(0xB8000 + cell, 0xDD)
        m.mem.pwrite8(0xB8000 + cell + 1, 0x9C)   # light red | light blue
        w, h, rows = render_frame(m)
        self.assertEqual((w, h), (640, 200))
        self.assertEqual(rows[198][632], (255, 85, 85))
        self.assertEqual(rows[199][639], (85, 85, 255))

    def test_m19_16_line_rows_keep_8_line_glyphs(self):
        m = text80_machine()
        m.video.crtc[6] = 25
        m.video.crtc[9] = 15           # the M19 BIOS text setting
        self.assertEqual(render_frame(m)[:2], (640, 200))

    def test_start_address_scrolls_the_text_page(self):
        m = text80_machine()
        m.video.crtc[12], m.video.crtc[13] = 0x00, 80   # start at row 1
        m.mem.pwrite8(0xB8000 + 160, 0xDB)              # full block, row 1
        m.mem.pwrite8(0xB8000 + 161, 0x0F)
        self.assertEqual(render_frame(m)[2][0][0], (255, 255, 255))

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
