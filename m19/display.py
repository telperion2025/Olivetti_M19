# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Headless text-screen readout — the CLI's display, also usable as a test oracle.

The M19's CGA text plane lives at B8000h as (character, attribute) pairs.
Geometry comes from the BIOS data area (mode 0x449, columns 0x44A): the real
M19 BIOS posts 40x25 in mode 1 without setting the CGA 80/40 bit in 3D8h, so
the BDA is authoritative. Only the text plane is rendered here; graphics
modes fall back to an 80x25 text view of the same memory so the caller still
sees whatever the BIOS last printed.

Characters are decoded from IBM code page 437 (the M19's character generator
is the IBM-style PCF3 dump, see rom.py), so box drawing and accented glyphs
survive the trip to a UTF-8 terminal. Control codes (0x00-0x1F, 0x7F) and
the blank cell render as spaces. Attributes (colour/blink) are ignored.
"""

from .video import CGA_TEXT_BASE

FALLBACK_COLS = 80
FALLBACK_ROWS = 25

# CGA text modes [C]. The M19 BIOS picks the boot text mode from the FE2010
# switch register (port 0x62, read at F000:E0AB): with the DIP 80-col bit
# set (0x62 = 0x02) it keeps mode 3 / 80 columns (3D8=0x29). The BDA
# (0x449/0x44A), not the emulated CGA register, is the authority for the
# text geometry here.
TEXT_MODES = {0, 1, 2, 3, 7}


def geometry(machine):
    """Return (columns, rows) for the current text view.

    Prefers the BIOS data area (mode 0x449, columns 0x44A): the real M19
    BIOS posts 40x25 without setting the CGA 80/40 bit. Falls back to the
    video model when the BDA is not yet initialised (early POST).
    """
    mem = machine.mem
    mode = mem.pread8(0x449)
    cols = mem.pread8(0x44A)
    if mode in TEXT_MODES and cols in (40, 80):
        return cols, 25
    cols, _rows, kind = machine.video.resolution()
    if kind == "text":
        return cols, 25
    return FALLBACK_COLS, FALLBACK_ROWS


def text_rows(machine):
    """The screen as a list of strings, one per row, trailing blanks kept."""
    cols, rows = geometry(machine)
    mem = machine.mem
    out = []
    for row in range(rows):
        line = []
        for col in range(cols):
            code = mem.pread8(CGA_TEXT_BASE + 2 * (row * cols + col))
            if code < 0x20 or code == 0x7F:
                line.append(" ")
            elif code < 0x7F:
                line.append(chr(code))
            else:
                line.append(bytes([code]).decode("cp437"))
        out.append("".join(line))
    return out


def text_screen(machine):
    """The screen as text: rows right-trimmed, trailing blank rows dropped."""
    rows = [line.rstrip() for line in text_rows(machine)]
    while rows and not rows[-1]:
        rows.pop()
    return "\n".join(rows)


def screen_description(machine):
    """A one-line description of the active video surface for the CLI."""
    cols, rows, kind = machine.video.resolution()
    if kind == "text":
        c, r = geometry(machine)
        return f"{c}x{r} text"
    return f"{cols}x{rows} {kind}"
