# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Build a bootable 360 KB FAT12 image for the M19 from extracted DOS files.

The M19's GTK boot sector loads `IO.SYS` + `MSDOS.SYS` by name; the uploaded
Olivetti OEM MS-DOS 3.20 set uses `IBMBIO.COM` + `IBMDOS.COM`. The builder
patches the boot sector's two 11-byte name literals (same length) and lays the
files out contiguously, with the two system files first as DOS expects.

Geometry is read from the boot sector's BPB, so the builder also works for
other 360 KB-style images with the same Olivetti boot record. Root entries use
a fixed 1986-12-22 12:00 timestamp.
"""

import base64
import struct
from pathlib import Path

from . import imd
from .fat import name83

DEFAULT_TIME = (12 << 11)          # 12:00:00
DEFAULT_DATE = ((1986 - 1980) << 9) | (12 << 5) | 22


def parse_bpb(boot):
    """Return (bps, spc, reserved, nfats, root_entries, total, media, spf)."""
    bps = struct.unpack_from("<H", boot, 0x0B)[0]
    spc = boot[0x0D]
    reserved = struct.unpack_from("<H", boot, 0x0E)[0]
    nfats = boot[0x10]
    root_entries = struct.unpack_from("<H", boot, 0x11)[0]
    total = struct.unpack_from("<H", boot, 0x13)[0]
    if total == 0:
        total = struct.unpack_from("<I", boot, 0x20)[0]
    media = boot[0x15]
    spf = struct.unpack_from("<H", boot, 0x16)[0]
    if not (bps and spc and spf and nfats and root_entries and total):
        raise ValueError("incomplete BPB in boot sector")
    return bps, spc, reserved, nfats, root_entries, total, media, spf


def _fat_set(fat, n, value):
    off = n + n // 2
    if n & 1:
        fat[off] = (fat[off] & 0x0F) | ((value << 4) & 0xF0)
        fat[off + 1] = (value >> 4) & 0xFF
    else:
        fat[off] = value & 0xFF
        fat[off + 1] = (fat[off + 1] & 0xF0) | ((value >> 8) & 0x0F)


def build_image(boot, files, timestamp=(DEFAULT_TIME, DEFAULT_DATE)):
    """Build the image.

    `boot` is the 512-byte boot record; `files` is a list of
    (8.3 name, bytes, attribute) with the two system files first. Returns a
    bytearray of `total_sectors * bytes_per_sector`.
    """
    bps, spc, reserved, nfats, root_entries, total, media, spf = parse_bpb(boot)
    if len(boot) != bps:
        raise ValueError(f"boot sector is {len(boot)} bytes, BPB says {bps}")
    if len(files) > root_entries:
        raise ValueError("more files than root-directory entries")

    root_sec = reserved + nfats * spf
    root_off = root_sec * bps
    data_sec = root_sec + (root_entries * 32 + bps - 1) // bps
    cluster_size = spc * bps
    max_clusters = (total - data_sec) // spc
    if max_clusters <= 0:
        raise ValueError("no data area in image")

    img = bytearray(total * bps)
    boot = bytearray(boot)
    # The Olivetti boot record compares the first two root entries against
    # these 11-byte literals; names are the same length, so patch in place.
    for pat, (name, _data, _attr) in zip((b"IO      SYS", b"MSDOS   SYS"),
                                        files[:2]):
        off = boot.find(pat)
        if off >= 0:
            boot[off:off + 11] = name83(name)
    img[:bps] = boot

    fat = bytearray(spf * bps)
    _fat_set(fat, 0, 0xFF0 | media)
    _fat_set(fat, 1, 0xFFF)

    next_cluster = 2
    entries = []
    for name, data, attr in files:
        nclusters = (len(data) + cluster_size - 1) // cluster_size
        if nclusters == 0:
            first = 0
        else:
            first = next_cluster
            clusters = list(range(next_cluster, next_cluster + nclusters))
            next_cluster += nclusters
            if next_cluster - 2 > max_clusters:
                raise ValueError(f"image full at {name}")
            for i, c in enumerate(clusters):
                _fat_set(fat, c, clusters[i + 1] if i + 1 < len(clusters)
                         else 0xFFF)
                off = data_sec * bps + (c - 2) * cluster_size
                img[off:off + cluster_size] = data[i * cluster_size:
                                                    (i + 1) * cluster_size
                                                    ].ljust(cluster_size, b"\0")
        e = bytearray(32)
        e[0:11] = name83(name)
        e[11] = attr
        struct.pack_into("<HH", e, 22, timestamp[0], timestamp[1])
        struct.pack_into("<H", e, 26, first)
        struct.pack_into("<I", e, 28, len(data))
        entries.append(bytes(e))

    for i in range(nfats):
        off = (reserved + i * spf) * bps
        img[off:off + len(fat)] = fat
    for i, e in enumerate(entries):
        img[root_off + i * 32:root_off + (i + 1) * 32] = e
    return img


def write_b64(image, path):
    """Write the image as a base64 text artifact (repo convention)."""
    Path(path).write_bytes(base64.encodebytes(image))


def build_dos320(root):
    """Build the DOS 3.20 + GW-BASIC test image from the repo's sources."""
    root = Path(root)
    boot = imd.parse(base64.b64decode(
        (root / "disks" / "M19GTK.IMD.b64").read_bytes())).to_raw_image()[:512]
    src = root / "docs" / "Dos disk 1"
    hello = (root / "docs" / "dos320" / "HELLO.BAS").read_bytes()
    hello = hello.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    files = [
        ("IBMBIO.COM", (src / "IBMBIO.COM").read_bytes(), 0x27),
        ("IBMDOS.COM", (src / "IBMDOS.COM").read_bytes(), 0x27),
        ("COMMAND.COM", (src / "COMMAND.COM").read_bytes(), 0x20),
        ("GWBASIC.EXE", (src / "GWBASIC.EXE").read_bytes(), 0x20),
        ("HELLO.BAS", hello, 0x20),
        ("FORMAT.COM", (src / "FORMAT.COM").read_bytes(), 0x20),
        ("SYS.COM", (src / "SYS.COM").read_bytes(), 0x20),
        # Period programs from the uploaded disk set. The original name has
        # a space; DOS 8.3 needs a contiguous base name.
        ("PEROS.BAS", (src / "PEROS.BAS").read_bytes(), 0x20),
        ("HIPHOP.BAS", (src / "HIP HOP.BAS").read_bytes(), 0x20),
    ]
    return build_image(boot, files)
