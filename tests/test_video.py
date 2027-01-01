# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""M5.1a tests — M19 video: CGA modes, Plantronics, the 640x400 mode.

Sources: CGA modes are IBM doctrine [C]; the M19 extension register 3DBh is
[S] (86Box issue #4739), and the 640x400 four-row-set layout is [S] from
John Elliott's CGA notes and 86Box's `vid_cga_olivetti.c` mode 40h. Exact
3DBh bit semantics remain [TBD] pending the Hardware-Informationen.
"""
import unittest
from m19 import M19


class TestVideoPorts(unittest.TestCase):
    def test_mode_register_rw(self):
        m = M19()
        m.port_out(0x3D8, 0x0A)  # mode 2 text
        self.assertEqual(m.video.mode, 0x0A)
        self.assertEqual(m.port_in(0x3D8, False), 0x0A)

    def test_m19_control_register_3db(self):
        # G2 decode [C]: 3DBh bit1 (written as 0xA2 for mode 0x40 vs 0xA0
        # for mode 6 by F000:F5DD) is the 640x400 select, together with
        # 3D8h bit4 (640-wide graphics)
        m = M19()
        m.port_out(0x3D8, 0x1E)          # mode 6/0x40: bit4 = 640-wide [C]
        self.assertFalse(m.video.hires400_active())
        m.port_out(0x3DB, 0xA2)          # mode 0x40 writes AH=0xA2 [C]
        self.assertTrue(m.video.hires400_active())
        self.assertEqual(m.port_in(0x3DB, False), 0xA2)
        m.port_out(0x3DB, 0xA0)          # mode 6 writes AH=0xA0 [C]
        self.assertFalse(m.video.hires400_active())

    def test_6845_crtc(self):
        m = M19()
        m.port_out(0x3D4, 0x00)   # index 0 = horizontal total
        m.port_out(0x3D5, 0x38)  # [C] CGA init value 38h for mode 3 text
        self.assertEqual(m.port_in(0x3D5, False), 0x38)

    def test_mode2_3de_readback_and_reset_clear(self):
        # G1 decode [C]: the M19 BIOS reads 3DEh at reset (F000:E082) and
        # expects it cleared by reset; model it as a readable latch init 0
        m = M19()
        self.assertEqual(m.port_in(0x3DE, False), 0x00)
        m.port_out(0x3DE, 0x48)
        self.assertEqual(m.port_in(0x3DE, False), 0x48)

    def test_ext_3df_write_only(self):
        # G1 decode [C]: 3DFh is only ever written (F000:F5FB, E092)
        m = M19()
        m.port_out(0x3DF, 0x10)
        self.assertEqual(m.video.ext_3df, 0x10)
        self.assertEqual(m.port_in(0x3DF, False), 0xFF)

    def test_3db_latch_rw(self):
        # G1 decode [C]: F000:F61D-F629 reads 3D8 twice then writes AH|BL
        # to 3DB on every video setup
        m = M19()
        m.port_out(0x3D8, 0x29)
        m.port_out(0x3DB, 0xA5)
        self.assertEqual(m.port_in(0x3D8, False), 0x29)
        self.assertEqual(m.port_in(0x3DB, False), 0xA5)


class TestResolutions(unittest.TestCase):
    def test_text_80x25(self):
        m = M19()
        m.port_out(0x3D8, 0x28)  # text mode, bit0=0 -> 80 cols, bit1=0 -> text [C]
        self.assertEqual(m.video.resolution(), (80, 25, "text"))

    def test_cga_320x200(self):
        m = M19()
        m.port_out(0x3D8, 0x0A)  # graphics bit set, 320x200 [C]
        # 0x0A: bit1 graphics=1? mode reg bit1 selects graphics; 0x0A = 1010b:
        # bit3=1 (video on), bit1=1 (graphics). OK.
        self.assertEqual(m.video.resolution()[2], "c4")

    def test_cga_640x200(self):
        m = M19()
        m.port_out(0x3D8, 0x1A)  # bit4 = 640x200 graphics [C]
        self.assertEqual(m.video.resolution(), (640, 200, "c2"))

    def test_plantronics_16color(self):
        m = M19()
        m.port_out(0x3D8, 0x0A)
        m.port_out(0x3DD, 0x10)  # ColorPlus 320x200x16 [S]
        self.assertEqual(m.video.resolution(), (320, 200, "c16"))

    def test_plantronics_4color_hires(self):
        m = M19()
        m.port_out(0x3D8, 0x1A)
        m.port_out(0x3DD, 0x20)  # ColorPlus 640x200x4 [S]
        self.assertEqual(m.video.resolution(), (640, 200, "c4hi"))
        m.port_out(0x3DD, 0x30)  # bit4 takes precedence [S seasip]
        self.assertEqual(m.video.resolution(), (320, 200, "c16"))

    def test_plantronics_needs_graphics_mode(self):
        m = M19()
        m.port_out(0x3D8, 0x29)  # text
        m.port_out(0x3DD, 0x10)
        self.assertEqual(m.video.resolution()[2], "text")

    def test_640x400_beats_plantronics(self):
        m = M19()
        m.port_out(0x3D8, 0x1E)
        m.port_out(0x3DB, 0xA2)
        m.port_out(0x3DD, 0x30)
        self.assertEqual(m.video.resolution(), (640, 400, "mono"))

    def test_640x400_mode(self):
        """The M19 640x400 mode: 3D8h bit4 (640-wide) + 3DBh bit1 (mode 0x40).
        [C BIOS decode, step-g1-notes.md]"""
        m = M19()
        m.port_out(0x3D8, 0x1E)  # 640-wide graphics (mode 6 or 0x40 value) [C]
        m.port_out(0x3DB, 0xA2)  # mode 0x40 [C]
        self.assertEqual(m.video.resolution(), (640, 400, "mono"))
        # same 3D8 with mode-6 3DB value -> 640x200, not 400 [C]
        m.port_out(0x3DB, 0xA0)
        self.assertEqual(m.video.resolution(), (640, 200, "c2"))


class TestColorPlus(unittest.TestCase):
    """Plantronics ColorPlus pixel packing [S: 86Box vid_cga_colorplus.c and
    MAME isa/cga.cpp agree; bits and plane addresses from seasip]."""

    def test_320x200x16_irgb_from_both_planes(self):
        m = M19()
        m.port_out(0x3D8, 0x0A)
        m.port_out(0x3DD, 0x10)
        # Pixel 3 of line 1 (odd line -> +0x2000): plane 0 pair 11 (R, G),
        # plane 1 pair 11 (B, I) -> 15 (white). Pixel 0: plane 0 01 (green).
        m.mem.pwrite8(0xB8000 + 0x2000, 0b01000011)
        m.mem.pwrite8(0xBC000 + 0x2000, 0b00000011)
        self.assertEqual(m.video.pixel_320x200(3, 1), 15)
        self.assertEqual(m.video.pixel_320x200(0, 1), 2)
        # Without ColorPlus the same byte reads as plain CGA 2-bit values.
        m.port_out(0x3DD, 0x00)
        self.assertEqual(m.video.pixel_320x200(3, 1), 3)
        self.assertEqual(m.video.pixel_320x200(0, 1), 1)

    def test_640x200x4_bits(self):
        m = M19()
        m.port_out(0x3D8, 0x1A)
        m.port_out(0x3DD, 0x20)
        m.mem.pwrite8(0xB8000 + 80 + 79, 0x01)   # line 2, last byte
        m.mem.pwrite8(0xBC000 + 80 + 79, 0x01)
        m.mem.pwrite8(0xBC000 + 0x2000, 0x80)    # line 1, pixel 0
        self.assertEqual(m.video.pixel_640x200x4(639, 2), 3)
        self.assertEqual(m.video.pixel_640x200x4(0, 1), 2)
        self.assertEqual(m.video.pixel_640x200x4(0, 0), 0)

    def test_plane_swap_moves_cpu_view(self):
        m = M19()
        m.port_out(0x3D8, 0x0A)
        m.port_out(0x3DD, 0x10)
        m.mem.pwrite8(0xB8000, 0xC0)             # plane 0, pixel 0 = R+G
        m.port_out(0x3DD, 0x50)                  # swap on
        # The CPU now sees plane 1 at B8000 and plane 0 at BC000.
        self.assertEqual(m.mem.pread8(0xB8000), 0x00)
        self.assertEqual(m.mem.pread8(0xBC000), 0xC0)
        m.mem.pwrite8(0xB8000, 0xC0)             # CPU writes plane 1
        self.assertEqual(m.video.plane(0)[0], 0xC0)
        self.assertEqual(m.video.plane(1)[0], 0xC0)
        self.assertEqual(m.video.pixel_320x200(0, 0), 15)
        m.port_out(0x3DD, 0x10)                  # swap off again
        self.assertEqual(m.mem.pread8(0xB8000), 0xC0)
        self.assertEqual(m.mem.pread8(0xBC000), 0xC0)

    def test_swap_ignored_outside_colorplus_graphics(self):
        m = M19()
        m.port_out(0x3D8, 0x29)                  # text mode
        m.mem.pwrite8(0xB8000, 0x41)
        m.port_out(0x3DD, 0x50)                  # swap + c16, but text
        self.assertEqual(m.mem.pread8(0xB8000), 0x41)
        m.port_out(0x3D8, 0x0A)                  # graphics: swap applies
        self.assertEqual(m.mem.pread8(0xBC000), 0x41)
        m.port_out(0x3D8, 0x29)                  # back to text: undone
        self.assertEqual(m.mem.pread8(0xB8000), 0x41)

    def test_swap_follows_640x400_select(self):
        """3DBh bit1 (640x400) overrides ColorPlus, so it must undo the swap
        at once; a later 3D8h write must not swap memory under the picture."""
        m = M19()
        m.port_out(0x3D8, 0x1E)
        m.port_out(0x3DB, 0xA0)                  # mode 6
        m.port_out(0x3DD, 0x60)                  # c4hi + swap
        m.port_out(0x3DB, 0xA2)                  # enter 640x400: swap off
        self.assertEqual(m.video.resolution(), (640, 400, "mono"))
        for i in range(80):
            m.mem.pwrite8(0xB8000 + i, 0xFF)     # row 0 all set
        m.port_out(0x3D8, 0x1E)
        self.assertTrue(all(m.video.pixel_640x400(x, 0) for x in range(640)))
        m.port_out(0x3DB, 0xA0)                  # back to 640x200: swap on
        self.assertEqual(m.mem.pread8(0xBC000), 0xFF)

    def test_palette4(self):
        m = M19()
        m.port_out(0x3D8, 0x2A)
        m.port_out(0x3D9, 0x30)
        self.assertEqual(m.video.palette4(), [0, 11, 13, 15])
        m.port_out(0x3D9, 0x04)
        self.assertEqual(m.video.palette4(), [4, 2, 4, 6])
        m.port_out(0x3D8, 0x2E)                  # mode 5 (3D8h bit2)
        self.assertEqual(m.video.palette4(), [4, 3, 4, 7])


class Test640x400Layout(unittest.TestCase):
    """[C family, M24/M21 ToO p.156] 640x400 layout: 32 KB at B8000-BFFFF as
    four 8K row-segments — line n at B8000 + 0x2000*(n mod 4) + (n//4)*80;
    1 bpp, bit7 = first pixel. Foreground from 3D9h bits 0-3."""

    def _setup(self):
        m = M19()
        m.port_out(0x3D8, 0x1E)   # 640-wide graphics [C]
        m.port_out(0x3DB, 0xA2)   # mode 0x40 [C]
        return m

    def test_pixel_top_left(self):
        m = self._setup()
        m.mem.pwrite8(0xB8000, 0x80)  # segment 0, line 0, first byte, msb
        self.assertEqual(m.video.pixel_640x400(0, 0), 1)
        self.assertEqual(m.video.pixel_640x400(1, 0), 0)

    def test_row_segments(self):
        # line n lives in segment n%4 at B8000+0x2000*(n%4) [C]
        m = self._setup()
        for n, base in ((1, 0xBA000), (2, 0xBC000), (3, 0xBE000)):
            m.mem.pwrite8(base, 0x80)
            self.assertEqual(m.video.pixel_640x400(0, n), 1)
            self.assertEqual(m.video.pixel_640x400(0, 0), 0)
            m.mem.pwrite8(base, 0x00)
        # line 4 wraps back to segment 0, second row: +80 bytes
        m.mem.pwrite8(0xB8000 + 80, 0x80)
        self.assertEqual(m.video.pixel_640x400(0, 4), 1)
        self.assertEqual(m.video.pixel_640x400(0, 0), 0)
        # line 5 -> segment 1, second row
        m.mem.pwrite8(0xBA000 + 80, 0x40)
        self.assertEqual(m.video.pixel_640x400(1, 5), 1)

    def test_row_four_wraps_to_bank_zero(self):
        # row 200 -> segment 0, offset (200//4)*80 = 4000
        m = self._setup()
        m.mem.pwrite8(0xB8000 + 50 * 80, 0x40)  # bit 6 -> x=1
        self.assertEqual(m.video.pixel_640x400(1, 200), 1)
        self.assertEqual(m.video.pixel_640x400(1, 0), 0)

    def test_bit7_is_first_pixel(self):
        m = self._setup()
        m.mem.pwrite8(0xB8000, 0x01)  # lsb set -> pixel 7 of the byte
        self.assertEqual(m.video.pixel_640x400(7, 0), 1)
        self.assertEqual(m.video.pixel_640x400(0, 0), 0)

    def test_foreground_from_3d9_bits0_3(self):
        m = self._setup()
        m.port_out(0x3D9, 0x2A)
        self.assertEqual(m.video.fg_640(), 0x0A)   # bits 0-3 only [C]

    def test_writes_via_cpu_reach_screen(self):
        # MOV AL,80h; MOV ES:[DI],AL (ES prefix 26h + 88 05) at B800:0000
        m2 = self._setup()
        m2.load(0x0100, 0x0000, bytes([0xB0, 0x80, 0x26, 0x88, 0x05, 0xF4]), ES=0xB800)
        m2.run(1000)
        self.assertEqual(m2.video.pixel_640x400(0, 0), 1)


class Test640x200Layout(unittest.TestCase):
    """[C] standard CGA 640x200: even lines at +0x0000, odd at +0x2000."""

    def test_interleave(self):
        m = M19()
        m.port_out(0x3D8, 0x1A)
        m.mem.pwrite8(0xB8000, 0x80)          # line 0, x=0
        m.mem.pwrite8(0xB8000 + 0x2000, 0x40)  # line 1, x=1
        m.mem.pwrite8(0xB8000 + 80, 0x20)      # line 2, x=2
        self.assertEqual(m.video.pixel_640x200(0, 0), 1)
        self.assertEqual(m.video.pixel_640x200(1, 1), 1)
        self.assertEqual(m.video.pixel_640x200(2, 2), 1)
        self.assertEqual(m.video.pixel_640x200(1, 0), 0)


class TestVideoStatusE1b(unittest.TestCase):
    """E1(b): 3DAh status retrace bits + 6845 cursor readback.

    The M19 BIOS print/scroll path polls the status port; the old model
    toggled only bit0, so a vsync wait (TEST AL,8) never saw bit3 [S model,
    step-e1-notes.md]."""

    def test_status_retrace_bits_alternate(self):
        m = M19()
        seen = set()
        for _ in range(8):
            v = m.port_in(0x3DA, False)
            self.assertEqual(v & ~0x09, 0)      # only bits 0 and 3 ever set
            seen.add(v)
        self.assertIn(0x01, seen)               # h-retrace phase seen
        self.assertIn(0x08, seen)               # v-retrace phase seen

    def test_crtc_cursor_regs_rw(self):
        m = M19()
        m.port_out(0x3D4, 0x0E)   # cursor high
        m.port_out(0x3D5, 0x12)
        m.port_out(0x3D4, 0x0F)   # cursor low
        m.port_out(0x3D5, 0x34)
        self.assertEqual(m.video.cursor_address(), 0x1234)
        m.port_out(0x3D4, 0x0F)
        self.assertEqual(m.port_in(0x3D5, False), 0x34)   # readback
        self.assertEqual(m.port_in(0x3D4, False), 0x0F)   # index readback

    def test_crtc_index_masked_on_read(self):
        m = M19()
        m.port_out(0x3D4, 0x2E)   # index has upper bits; readback masks to 5 bits
        self.assertEqual(m.port_in(0x3D4, False), 0x2E & 0x1F)


class TestMachine(unittest.TestCase):
    def test_port_reach_video_from_cpu(self):
        # MOV DX,3DBh; MOV AL,1; OUT DX,AL -> hi-res on
        m = M19()
        code = bytes([0xBA, 0xDB, 0x03,   # MOV DX,3DBh
                      0xB0, 0xA2,         # MOV AL,0xA2 (mode 0x40 value) [C]
                      0xEE,               # OUT DX,AL
                      0xF4])
        m.port_out(0x3D8, 0x1E)
        m.load(0x0100, 0x0000, code)
        m.run(1000)
        self.assertTrue(m.video.hires400_active())
        self.assertEqual(m.video.resolution(), (640, 400, "mono"))

    def test_hlt_stops_machine(self):
        m = M19()
        m.load(0x0100, 0x0000, bytes([0xF4]))
        self.assertEqual(m.run(100), "halt")
