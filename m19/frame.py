"""Framebuffer image output — PPM/PNG for the M19's video modes.

The text runner (`python3 -m m19`) covers text modes; this module renders the
video model's pixels (and text via the character generator) so graphics
programs such as the GTK `P0LOGO.EXE` in the M19's 640x400 mono mode can be
inspected. No third-party dependencies: PPM (P6) and 8-bit RGB PNG are
written with the standard library's zlib.

Supported surfaces:
- `mono` 640x400 (M19 3DBh mode)     — 1 bit/pixel, white on black
- `c2`   640x200                     — 1 bit/pixel
- `c4`   320x200                     — CGA palette 1 (black/cyan/magenta/white)
- `c16`  320x200                     — 16-colour CGA/EGA palette
- `text` 40/80x25                    — 8x8 glyphs from the PCF3 chargen

Text attributes are ignored (white on black). The video model exposes
`pixel_640x400`/`pixel_320x200` as the readout oracles; this module only
turns those bits into files.
"""

import struct
import zlib

from .display import geometry
from .video import CGA_TEXT_BASE

# Standard CGA 4-colour palette 1 and the 16-colour CGA/EGA set.
PALETTE4 = [(0, 0, 0), (0, 170, 170), (170, 0, 170), (170, 170, 170)]
PALETTE16 = [
    (0, 0, 0), (0, 0, 170), (0, 170, 0), (0, 170, 170),
    (170, 0, 0), (170, 0, 170), (170, 85, 0), (170, 170, 170),
    (85, 85, 85), (85, 85, 255), (85, 255, 85), (85, 255, 255),
    (255, 85, 85), (255, 85, 255), (255, 255, 85), (255, 255, 255),
]


def _render_text(machine):
    cols, rows = geometry(machine)
    w, h = cols * 8, rows * 8
    out = [[(0, 0, 0)] * w for _ in range(h)]
    mem = machine.mem
    chargen = machine.chargen
    for row in range(rows):
        for col in range(cols):
            code = mem.pread8(CGA_TEXT_BASE + 2 * (row * cols + col))
            glyph = chargen.glyph(code) if chargen else bytes(8)
            for gy, bits in enumerate(glyph):
                py = row * 8 + gy
                line = out[py]
                for gx in range(8):
                    if bits & (0x80 >> gx):
                        line[col * 8 + gx] = (255, 255, 255)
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
    if kind == "c2":
        out = []
        for y in range(h):
            out.append([(255, 255, 255) if machine.video.pixel_640x200(x, y)
                        else (0, 0, 0) for x in range(w)])
        return w, h, out
    if kind in ("c4", "c16"):
        palette = PALETTE4 if kind == "c4" else PALETTE16
        out = []
        for y in range(h):
            out.append([palette[machine.video.pixel_320x200(x, y)]
                        for x in range(w)])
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
