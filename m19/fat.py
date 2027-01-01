# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""FAT12 root-directory helpers for the M19's 360 KB floppy images.

Only what the diagnostics need today: locate a root-directory entry and mark
it deleted (first byte 0xE5) in an in-memory image. This lets the CLI boot a
clean DOS prompt without editing the committed disk image on disk.

The BPB fields are read from the boot sector; the root directory starts at
`reserved + fats * sectors_per_fat` and holds `root_entries` 32-byte entries.
Names are matched in the 8.3 form, uppercase.
"""

import struct


def root_dir(raw):
    """Return (byte offset, entry count, bytes per sector) of the root dir."""
    bps = struct.unpack_from("<H", raw, 0x0B)[0]
    reserved = struct.unpack_from("<H", raw, 0x0E)[0]
    nfats = raw[0x10]
    root_entries = struct.unpack_from("<H", raw, 0x11)[0]
    sectors_per_fat = struct.unpack_from("<H", raw, 0x16)[0]
    start = (reserved + nfats * sectors_per_fat) * bps
    return start, root_entries, bps


def name83(name):
    """'AUTOEXEC.BAT' -> b'AUTOEXECBAT' (8.3, uppercase, space padded)."""
    base, _, ext = name.upper().partition(".")
    return (base.ljust(8)[:8] + ext.ljust(3)[:3]).encode("ascii")


def find_root_entry(image, name):
    """Byte offset of a root-dir entry, or None."""
    start, count, _ = root_dir(image)
    key = name83(name)
    for i in range(count):
        off = start + i * 32
        if off + 32 > len(image):
            break
        first = image[off]
        if first == 0x00:          # end of allocated directory
            break
        if first == 0xE5:          # deleted
            continue
        if bytes(image[off:off + 11]) == key:
            return off
    return None


def hide_root_entry(image, name):
    """Mark a root-dir entry deleted in a mutable image. Returns True if found."""
    off = find_root_entry(image, name)
    if off is None:
        return False
    image[off] = 0xE5
    return True
