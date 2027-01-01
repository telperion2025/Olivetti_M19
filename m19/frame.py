# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Framebuffer image output — PPM/PNG for the M19's video modes.

The text runner (`python3 -m m19`) covers text modes; this module renders the
video model's pixels (and text via the character generator) so graphics
programs such as the GTK `P0LOGO.EXE` in the M19's 640x400 mono mode can be
inspected. No third-party dependencies: PPM (P6) and 8-bit RGB PNG are
written with the standard library's zlib.

Supported surfaces:
- `mono` 640x400 (M19 3DBh mode)     — 1 bit/pixel, white on black
- `c2`   640x200                     — 1 bit/pixel, foreground from 3D9h
- `c4`   320x200                     — CGA 4-colour palette from 3D9h/3D8h
- `c16`  320x200                     — Plantronics ColorPlus, 16 colours
- `c4hi` 640x200                     — Plantronics ColorPlus, 4 colours in
  the CGA palette
- `text` 40/80 columns               — 8x8 glyphs from the PCF3 chargen in
  the 16 CGA colours, with the 6845 row count and row height honoured
  (so the 80x100 "160x100" tweaked mode renders too)

The video model exposes
`pixel_640x400`/`pixel_640x200`/`pixel_320x200`/`pixel_640x200x4` as the
readout oracles; this module only
turns those bits into files.
"""

import struct
import zlib

from .display import geometry
from .video import CGA_TEXT_BASE

# The 16 CGA RGBI colours (colour 6 is brown on a real CGA monitor).
PALETTE16 = [
    (0, 0, 0), (0, 0, 170), (0, 170, 0), (0, 170, 170),
    (170, 0, 0), (170, 0, 170), (170, 85, 0), (170, 170, 170),
    (85, 85, 85), (85, 85, 255), (85, 255, 85), (85, 255, 255),
    (255, 85, 85), (255, 85, 255), (255, 255, 85), (255, 255, 255),
]


def text_cell_geometry(machine):
    """Return (rows, lines_per_row) for the text plane from the 6845.

    R6 (vertical displayed) gives the character rows and R9 (max scan line)
    the scanlines per row [C 6845]. The M19 programs R9 = 15 for its 400-line
    text, but the PCF3 glyphs are 8 lines, so rows taller than 8 lines are
    drawn with the 8-line glyph (the frame stays 200 lines, as before).
    Rows shorter than 8 lines show only the top R9+1 glyph lines: this is
    the CGA "160x100" trick (R9 = 1, R6 = 100, half-block 0xDD/0xDE cells),
    used by Paku Paku and other 16-colour CGA text-mode games. Before the
    BIOS programs the CRTC (R6 = 0) the standard 25 rows x 8 lines apply.
    """
    crtc = machine.video.crtc
    rows, lines = crtc[6] & 0x7F, (crtc[9] & 0x1F) + 1
    if rows == 0 or rows * min(lines, 8) > 200:
        return 25, 8
    return rows, min(lines, 8)


def _render_text(machine):
    """Text through the chargen, in the 16 CGA colours.

    Attribute bits 0-3 are the foreground. Bits 4-7 are the background when
    3D8h bit 5 (blink enable) is clear; with blink enabled, bit 7 is blink
    and the background is bits 4-6. Blinking cells are drawn steady. The
    display start address (R12/R13) is honoured, wrapping in the 16 KB
    text page.
    """
    cols, _ = geometry(machine)
    rows, lines = text_cell_geometry(machine)
    w, h = cols * 8, rows * lines
    out = []
    mem = machine.mem
    chargen = machine.chargen
    video = machine.video
    bg_mask = 0x07 if video.mode & 0x20 else 0x0F
    start = ((video.crtc[12] & 0x3F) << 8 | video.crtc[13]) * 2
    blank = bytes(8)
    glyphs = {}
    for row in range(rows):
        band = [[] for _ in range(lines)]
        for col in range(cols):
            off = (start + 2 * (row * cols + col)) & 0x3FFF
            code = mem.pread8(CGA_TEXT_BASE + off)
            attr = mem.pread8(CGA_TEXT_BASE + off + 1)
            fg = PALETTE16[attr & 0x0F]
            bg = PALETTE16[(attr >> 4) & bg_mask]
            glyph = glyphs.get(code)
            if glyph is None:
                glyph = glyphs[code] = chargen.glyph(code) if chargen else blank
            for gy in range(lines):
                bits = glyph[gy]
                band[gy].extend(fg if bits & (0x80 >> gx) else bg
                                for gx in range(8))
        out.extend(band)
    return w, h, out


def render_frame(machine):
    """Return (width, height, rows) with rows[y][x] = (r, g, b)."""
    w, h, kind = machine.video.resolution()
    if kind == "text":
        return _render_text(machine)
    if kind == "mono":
        out = []
        for y in range(h):
            out.append([(255, 255, 255) if machine.video.pixel_640x400(x, y)
                        else (0, 0, 0) for x in range(w)])
        return w, h, out
    video = machine.video
    if kind == "c2":
        # CGA mode 6: background black, foreground 3D9h bits 0-3 [C].
        fg = PALETTE16[video.fg_640()]
        out = []
        for y in range(h):
            out.append([fg if video.pixel_640x200(x, y) else (0, 0, 0)
                        for x in range(w)])
        return w, h, out
    if kind in ("c4", "c16", "c4hi"):
        if kind == "c16":
            palette, pixel = PALETTE16, video.pixel_320x200
        else:
            palette = [PALETTE16[i] for i in video.palette4()]
            pixel = (video.pixel_640x200x4 if kind == "c4hi"
                     else video.pixel_320x200)
        out = []
        for y in range(h):
            out.append([palette[pixel(x, y)] for x in range(w)])
        return w, h, out
    raise ValueError(f"unsupported video mode: {kind}")


def ppm_bytes(frame):
    w, h, rows = frame
    header = f"P6\n{w} {h}\n255\n".encode("ascii")
    return header + b"".join(bytes(v for px in row for v in px) for row in rows)


def _chunk(kind, data):
    return (struct.pack(">I", len(data)) + kind + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))


def png_bytes(frame):
    w, h, rows = frame
    raw = b"".join(b"\x00" + bytes(v for px in row for v in px) for row in rows)
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)  # 8-bit RGB
    return (b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", ihdr)
            + _chunk(b"IDAT", zlib.compress(raw, 9))
            + _chunk(b"IEND", b""))


def write_frame(machine, path):
    """Write the active frame; the suffix selects `.png` or `.ppm`."""
    frame = render_frame(machine)
    suffix = str(path).lower().rsplit(".", 1)[-1] if "." in str(path) else ""
    if suffix == "png":
        data = png_bytes(frame)
    elif suffix == "ppm":
        data = ppm_bytes(frame)
    else:
        raise ValueError("frame path must end in .png or .ppm")
    with open(path, "wb") as f:
        f.write(data)
    return frame[0], frame[1]
