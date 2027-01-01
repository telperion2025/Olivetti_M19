# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""FAT12 disk editor for the M19's 360 KB images.

Reads/writes the root directory and FAT of a raw image (the same geometry the
DOS 3.20 builder uses). Enough to inspect a disk, extract files, and add or
remove files without rebuilding the image. Cluster allocation is first-fit;
the two system files keep their contiguous layout because they are already
allocated before any edit.

Timestamp for new entries: 1986-12-22 12:00 (the DOS 3.20 system-file date).
"""

import struct

from .dosdisk import parse_bpb
from .fat import name83


class DiskError(Exception):
    pass


class Disk:
    def __init__(self, image):
        self.image = bytearray(image)
        (self.bps, self.spc, self.reserved, self.nfats, self.root_entries,
         self.total, self.media, self.spf) = parse_bpb(self.image)
        self.root_off = (self.reserved + self.nfats * self.spf) * self.bps
        self.data_sec = (self.reserved + self.nfats * self.spf +
                         (self.root_entries * 32 + self.bps - 1) // self.bps)
        self.cluster_size = self.spc * self.bps
        self.cluster_count = (self.total - self.data_sec) // self.spc
        self.last_cluster = 1 + self.cluster_count
        self.fat_off = self.reserved * self.bps

    # ---- FAT ----
    def fat_get(self, c):
        off = self.fat_off + c + c // 2
        v = self.image[off] | (self.image[off + 1] << 8)
        return (v >> 4) if c & 1 else (v & 0xFFF)

    def fat_set(self, c, value):
        off = self.fat_off + c + c // 2
        if c & 1:
            self.image[off] = (self.image[off] & 0x0F) | ((value << 4) & 0xF0)
            self.image[off + 1] = (value >> 4) & 0xFF
        else:
            self.image[off] = value & 0xFF
            self.image[off + 1] = (self.image[off + 1] & 0xF0) | \
                ((value >> 8) & 0x0F)
        # mirror into every FAT copy
        for i in range(1, self.nfats):
            copy = self.fat_off + i * self.spf * self.bps
            self.image[copy + c + c // 2] = self.image[off]
            self.image[copy + c + c // 2 + 1] = self.image[off + 1]

    def chain(self, first):
        out = []
        c = first
        seen = set()
        while 2 <= c < 0xFF8 and c not in seen:
            seen.add(c)
            out.append(c)
            c = self.fat_get(c)
        return out

    # ---- root directory ----
    def entries(self):
        out = []
        for i in range(self.root_entries):
            off = self.root_off + i * 32
            e = self.image[off:off + 32]
            if not e or e[0] == 0:
                break
            if e[0] == 0xE5:
                continue
            name = bytes(e[0:8]).decode("ascii", "replace").rstrip()
            ext = bytes(e[8:11]).decode("ascii", "replace").rstrip()
            attr = e[11]
            first = struct.unpack_from("<H", e, 26)[0]
            size = struct.unpack_from("<I", e, 28)[0]
            out.append({
                "name": name + ("." + ext if ext and not (attr & 0x08) else ""),
                "raw": bytes(e[0:11]),
                "attr": attr,
                "first": first,
                "size": size,
                "offset": off,
            })
        return out

    def find(self, name):
        key = name83(name)
        for e in self.entries():
            if e["raw"] == key:
                return e
        return None

    def _free_root_slot(self):
        for i in range(self.root_entries):
            off = self.root_off + i * 32
            if self.image[off] in (0x00, 0xE5):
                return off
        raise DiskError("root directory is full")

    def free_clusters(self):
        return sum(1 for c in range(2, self.last_cluster + 1)
                   if self.fat_get(c) == 0)

    # ---- file operations ----
    def read(self, name):
        e = self.find(name)
        if e is None:
            raise DiskError(f"{name} not found")
        data = bytearray()
        for c in self.chain(e["first"]):
            off = self.data_sec * self.bps + (c - 2) * self.cluster_size
            data += self.image[off:off + self.cluster_size]
        return bytes(data[:e["size"]])

    def add(self, name, data, attr=0x20):
        if self.find(name) is not None:
            raise DiskError(f"{name} already exists")
        nclusters = (len(data) + self.cluster_size - 1) // self.cluster_size
        free = [c for c in range(2, self.last_cluster + 1)
                if self.fat_get(c) == 0]
        if nclusters > len(free):
            raise DiskError(f"not enough free clusters for {name}")
        clusters = free[:nclusters]
        first = clusters[0] if clusters else 0
        for i, c in enumerate(clusters):
            self.fat_set(c, clusters[i + 1] if i + 1 < len(clusters) else 0xFFF)
            off = self.data_sec * self.bps + (c - 2) * self.cluster_size
            chunk = data[i * self.cluster_size:(i + 1) * self.cluster_size]
            self.image[off:off + self.cluster_size] = \
                chunk.ljust(self.cluster_size, b"\0")
        off = self._free_root_slot()
        e = bytearray(32)
        e[0:11] = name83(name)
        e[11] = attr
        struct.pack_into("<HH", e, 22, 12 << 11,
                         ((1986 - 1980) << 9) | (12 << 5) | 22)
        struct.pack_into("<H", e, 26, first)
        struct.pack_into("<I", e, 28, len(data))
        self.image[off:off + 32] = e
        return first

    def remove(self, name):
        e = self.find(name)
        if e is None:
            raise DiskError(f"{name} not found")
        for c in self.chain(e["first"]):
            self.fat_set(c, 0)
        self.image[e["offset"]] = 0xE5

    def add_file(self, path, name=None, attr=0x20):
        from pathlib import Path
        p = Path(path)
        return self.add(name or p.name, p.read_bytes(), attr)

    def extract(self, name, path):
        from pathlib import Path
        Path(path).write_bytes(self.read(name))
