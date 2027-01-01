# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""M19 video: CGA core + Plantronics Colorplus + the 640x400 mono mode.

Sources and confidence marks in resources.md / design-spec.md. Summary:
- 6845-shaped CGA at 3D4h/3D5h, mode 3D8h, colour 3D9h, status 3DAh. [C]
- Plantronics ColorPlus [S, two emulators agree; see resources.md]: 32 KB
  at B8000 as two 16 KB planes (plane 0 at B8000, plane 1 at BC000), each
  laid out like CGA graphics memory (even lines +0000, odd lines +2000).
  Control register 3DDh, written after setting an ordinary CGA graphics mode:
    bit4 = 320x200 16 colours: per pixel, plane 0 gives a 2-bit pair
           (high bit = red, low bit = green) and plane 1 a pair
           (high bit = blue, low bit = intensity) -> IRGB index.
    bit5 = 640x200 4 colours: per pixel, plane 0 gives bit0 and plane 1
           bit1 of a 2-bit index into the normal CGA 4-colour palette
           (3D9h background/palette/intensity, 3D8h bit2 = cyan/red/white).
    bit6 = swap planes for the CPU: plane 1 appears at B8000, plane 0 at
           BC000 (only while bit4 or bit5 is set and 3D8h is in graphics).
  bit4 wins if both bit4 and bit5 are set; neither = plain CGA.
  Sources: John Elliott's ColorPlus notes (seasip.info/VintagePC/
  plantronics.html) for the bits and plane addresses; 86Box
  vid_cga_colorplus.c for the pixel packing and the swap; MAME
  isa/cga.cpp's disabled (#if 0) Plantronics code packs pixels the same way.
- M19 extension register 3DBh [C BIOS decode, docs/step-g1-notes.md]: the
  BIOS helper F000:F5DD writes 3DBh = AH|BL on every video setup; AH is
  0xA2 when the current mode ([0x40:0x49]) is 0x40, else 0xA0 (mode 6) /
  0xA4 / 0x84 / 0x94 in the other paths — bit7 always set. So **3DBh bit1
  = the M19 640x400 select** (mode 0x40 writes 0xA2, plain 640x200 mode 6
  writes 0xA0; both have 3D8h = 0x1E with bit4 set). Earlier "bit0 =
  640x400" guess was wrong [S retracted — boot writes 0xA5 in text mode 3].
- 640x400 layout [C for the M24/M21 family, M24/M21 ToO p.156]: 32 KB at
  B8000-BFFFF in four 8K row-segments — line n at B8000 + 0x2000*(n mod 4)
  + (n//4)*80, 1 bpp, bit7 = first pixel, bg black, fg from 3D9h bits 0-3.
  M19 640x400 is mode number 0x40 (BIOS F000:F1BD maps it to the mode-6
  parameter tables, F000:F60A tests [0x40:0x49]==0x40) [C].
"""

CGA_TEXT_BASE = 0xB8000


class Video:
    def __init__(self, mem):
        self.mem = mem
        self.mode = 0          # 3D8h
        self.color = 0         # 3D9h
        self.status = 0        # 3DAh status (bit0 h-retrace, bit3 v-retrace) [C]
        self._vsync_phase = False
        self.crtc_index = 0
        self.crtc = [0] * 18   # 6845 registers [C] doctrine
        self.ctrl_3db = 0      # M19 extension register [S]
        self.bank_3dd = 0      # Plantronics ColorPlus control 3DDh [S]
        self._planes_swapped = False   # 3DDh bit6 applied to the CPU view
        self.mode2_3de = 0     # 3DEh mode select 2: readable, cleared by reset [C]
        self.ext_3df = 0       # 3DFh write-only extension latch [C BIOS decode]

    # ---- port bus (3D0h-3DFh) ----
    def port_read(self, port):
        if port in (0x3D4, 0x3D0):
            return self.crtc_index
        if port in (0x3D5, 0x3D1):
            idx = self.crtc_index
            return self.crtc[idx] if idx < 18 else 0
        if port == 0x3D8:
            return self.mode
        if port == 0x3D9:
            return self.color
        if port == 0x3DA:
            # Status register [C]: bit0 = horizontal retrace, bit3 = vertical
            # retrace. No CRT timing model yet, so each read alternates the
            # phase [S] — wait-for-vsync loops (TEST AL,8) see edges instead
            # of a stuck bit, which is what the M19 BIOS scroll/print path
            # polls (step-e1-notes.md).
            self._vsync_phase = not self._vsync_phase
            self.status = 0x08 if self._vsync_phase else 0x01
            return self.status
        if port == 0x3DB:
            return self.ctrl_3db
        if port == 0x3DD:
            return self.bank_3dd
        if port == 0x3DE:
            return self.mode2_3de
        if port == 0x3DF:
            return 0xFF          # write-only [C BIOS decode]
        return 0xFF

    def cursor_address(self):
        """6845 cursor location: reg 0Eh = high, 0Fh = low [C]. The BIOS
        updates it via OUT 3D4/3D5 on every print (F000:F2F9/F2FD)."""
        return ((self.crtc[0x0E] & 0x3F) << 8) | self.crtc[0x0F]

    def port_write(self, port, v):
        if port in (0x3D4, 0x3D0):
            self.crtc_index = v & 0x1F   # 6845 index port is 5 bits, regs 0-17
        elif port in (0x3D5, 0x3D1):
            idx = self.crtc_index
            if idx < 18:
                self.crtc[idx] = v & 0xFF
        elif port == 0x3D8:
            self.mode = v & 0x3F
            self._sync_plane_swap()
        elif port == 0x3D9:
            self.color = v & 0x3F
        elif port == 0x3DB:
            self.ctrl_3db = v & 0xFF
            self._sync_plane_swap()   # 640x400 overrides ColorPlus
        elif port == 0x3DD:
            self.bank_3dd = v & 0xFF
            self._sync_plane_swap()
        elif port == 0x3DE:
            self.mode2_3de = v & 0xFF
        elif port == 0x3DF:
            self.ext_3df = v & 0xFF

    # ---- mode queries (the conformance surface) ----
    def is_text(self):
        return not (self.mode & 2) and not self.hires400_active()

    def is_graphics(self):
        return bool(self.mode & 2)

    def hires_640x200(self):
        """3D8h bit4 set (640-wide graphics) without the 3DBh 640x400 bit."""
        return bool(self.mode & 0x10)

    def hires400_active(self):
        """The M19 640x400 mono mode: 3D8h bit4 (640-wide) AND 3DBh bit1
        (mode 0x40). [C BIOS decode: F5DD writes 3DB=0xA2 for mode 0x40,
        0xA0 for mode 6; both get 3D8=0x1E from the F124 table.]"""
        return bool(self.mode & 0x10) and bool(self.ctrl_3db & 0x02)

    def fg_640(self):
        """Foreground colour/grey for 640-wide modes: 3D9h bits 0-3 [C family,
        M24/M21 ToO p.156: 'one of sixteen colours or shades of grey as
        chosen by bits 0-3 of the colour select register']."""
        return self.color & 0x0F

    def colorplus_mode(self):
        """The active ColorPlus extra mode: "c16" (320x200x16), "c4hi"
        (640x200x4) or None. Needs 3D8h graphics; 3DDh bit4 wins over bit5
        [S seasip + 86Box]. The M19 640x400 mode takes precedence."""
        if not self.mode & 2 or self.hires400_active():
            return None
        if self.bank_3dd & 0x10:
            return "c16"
        if self.bank_3dd & 0x20:
            return "c4hi"
        return None

    def _sync_plane_swap(self):
        """Apply 3DDh bit6 to the CPU view of video RAM.

        On the card the swap is an address XOR (A14) on CPU accesses
        [86Box vid_cga_colorplus.c]. Memory here has no I/O hooks, so the
        same effect is had by exchanging the two 16 KB halves whenever the
        swap turns on or off: the CPU keeps reading and writing B8000-BFFFF
        directly, and plane(i) knows which half holds which display plane.
        """
        want = bool(self.bank_3dd & 0x40) and self.colorplus_mode() is not None
        if want != self._planes_swapped:
            m = self.mem.m
            lo = CGA_TEXT_BASE
            hi = CGA_TEXT_BASE + 0x4000
            m[lo:hi], m[hi:hi + 0x4000] = m[hi:hi + 0x4000], m[lo:hi]
            self._planes_swapped = want

    def palette4(self):
        """The CGA 4-colour palette as four 16-colour indices [C, IBM CGA].

        Entry 0 is the background, 3D9h bits 0-3. Entries 1-3 are
        green/red/brown (3D9h bit5 clear), cyan/magenta/white (bit5 set) or
        cyan/red/white (3D8h bit2, the mode 5 "colour burst off" palette);
        3D9h bit4 selects the bright versions. ColorPlus 640x200x4 uses the
        same palette [86Box vid_cga_colorplus.c]."""
        if self.mode & 0x04:
            fg = (3, 4, 7)
        elif self.color & 0x20:
            fg = (3, 5, 7)
        else:
            fg = (2, 4, 6)
        bright = 8 if self.color & 0x10 else 0
        return [self.color & 0x0F] + [c | bright for c in fg]

    def resolution(self):
        """Returns (w, h, kind) for the current state.

        kind: text, mono (640x400), c2 (640x200x2), c4 (320x200x4),
        c16 (ColorPlus 320x200x16), c4hi (ColorPlus 640x200x4)."""
        if self.hires400_active():
            return (640, 400, "mono")      # [C] the M19 mode
        if self.is_graphics():
            cp = self.colorplus_mode()
            if cp == "c16":
                return (320, 200, "c16")
            if cp == "c4hi":
                return (640, 200, "c4hi")
            if self.mode & 0x10:
                return (640, 200, "c2")
            return (320, 200, "c4")
        cols = 40 if (self.mode & 1) else 80
        return (cols, 25, "text")

    # ---- framebuffer readout (test oracle) ----
    def vram(self):
        """32 KB window at B8000 (both Plantronics planes)."""
        return bytes(self.mem.m[CGA_TEXT_BASE:CGA_TEXT_BASE + 0x8000])

    def plane(self, i):
        """Display plane i (0 or 1) as 16 KB, whatever the CPU swap."""
        half = (i & 1) ^ (1 if self._planes_swapped else 0)
        base = CGA_TEXT_BASE + 0x4000 * half
        return bytes(self.mem.m[base:base + 0x4000])

    def _plane_byte(self, i, offset):
        half = (i & 1) ^ (1 if self._planes_swapped else 0)
        return self.mem.m[CGA_TEXT_BASE + 0x4000 * half + offset]

    def pixel_640x400(self, x, y):
        """[C family, M24/M21 ToO p.156] 640x400 layout: the 32 KB buffer at
        B8000 is four 8K row-segments; segment s holds lines s, s+4, s+8...
        (line n at B8000 + 0x2000*(n mod 4) + (n//4)*80). 1 bit/pixel,
        bit7 = first pixel of the byte; background black, foreground from
        3D9h bits 0-3 (fg_640())."""
        if not (0 <= x < 640 and 0 <= y < 400):
            raise ValueError("outside 640x400")
        offset = 0x2000 * (y & 3) + (y >> 2) * 80 + (x >> 3)
        byte = self.mem.m[CGA_TEXT_BASE + offset]
        return (byte >> (7 - (x & 7))) & 1

    def pixel_640x200(self, x, y):
        """CGA 640x200 1-bit [C]: even lines at +0x0000, odd at +0x2000."""
        if not (0 <= x < 640 and 0 <= y < 200):
            raise ValueError("outside 640x200")
        offset = (y // 2) * 80 + (0x2000 if y & 1 else 0) + (x // 8)
        byte = self.mem.m[CGA_TEXT_BASE + offset]
        return (byte >> (7 - (x % 8))) & 1

    def pixel_320x200(self, x, y):
        """CGA modes 4/5 interleave [C]: a 2-bit palette entry (0-3).
        In ColorPlus 320x200x16 the result is a 16-colour IRGB index: plane 0
        supplies red (high bit of the pair) and green (low bit), plane 1
        blue (high) and intensity (low) [S, 86Box + MAME agree]."""
        if not (0 <= x < 320 and 0 <= y < 200):
            raise ValueError("outside 320x200")
        offset = (y // 2) * 80 + (0x2000 if y & 1 else 0) + (x // 4)
        shift = 6 - 2 * (x % 4)
        p0 = (self._plane_byte(0, offset) >> shift) & 3
        if self.colorplus_mode() != "c16":
            return p0
        p1 = (self._plane_byte(1, offset) >> shift) & 3
        red, green = p0 >> 1, p0 & 1
        blue, intensity = p1 >> 1, p1 & 1
        return (intensity << 3) | (red << 2) | (green << 1) | blue

    def pixel_640x200x4(self, x, y):
        """ColorPlus 640x200x4: a 2-bit palette entry, bit0 from plane 0 and
        bit1 from plane 1, 1 bit per pixel per plane, MSB first, CGA
        interleave [S, 86Box + MAME agree; seasip's prose names the planes
        the other way round]."""
        if not (0 <= x < 640 and 0 <= y < 200):
            raise ValueError("outside 640x200")
        offset = (y // 2) * 80 + (0x2000 if y & 1 else 0) + (x // 8)
        shift = 7 - (x % 8)
        b0 = (self._plane_byte(0, offset) >> shift) & 1
        b1 = (self._plane_byte(1, offset) >> shift) & 1
        return (b1 << 1) | b0
