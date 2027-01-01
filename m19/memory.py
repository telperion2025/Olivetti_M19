# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""1 MB physical memory with 8088 segment:offset semantics, for the M19.

[C] 8088 doctrine: physical = (seg << 4) + off, 20-bit wrap; 8-bit external bus
(read16/write16 are two bus cycles [C], modelled as two 8-bit accesses so the
odd/even cycle behaviour of the real chip is at least representable).
"""

IVT_BASE = 0x000


class Memory:
    SIZE = 0x100000  # 1 MB [C]

    def __init__(self):
        self.m = bytearray(self.SIZE)
        self.in_port = None   # set by machine
        self.out_port = None

    # ---- physical ----
    def pread8(self, addr):
        return self.m[addr & 0xFFFFF]

    def pread16(self, addr):
        return self.m[addr & 0xFFFFF] | (self.m[(addr + 1) & 0xFFFFF] << 8)

    def pwrite8(self, addr, v):
        self.m[addr & 0xFFFFF] = v & 0xFF

    def pwrite16(self, addr, v):
        self.pwrite8(addr, v)
        self.pwrite8(addr + 1, v >> 8)

    # ---- segment:offset ----
    def phys(self, seg, off):
        return ((seg << 4) + (off & 0xFFFF)) & 0xFFFFF

    def read8(self, seg, off):
        return self.pread8(self.phys(seg, off))

    def write8(self, seg, off, v):
        self.pwrite8(self.phys(seg, off), v)

    def read16(self, seg, off):
        a = self.phys(seg, off)
        # two 8-bit bus cycles [C] 8088 8-bit bus
        return self.pread8(a) | (self.pread8(a + 1) << 8)

    def write16(self, seg, off, v):
        a = self.phys(seg, off)
        self.pwrite8(a, v)
        self.pwrite8(a + 1, v >> 8)

    # ---- loader helper for conformance programs ----
    def load_bytes(self, seg, off, data):
        for i, b in enumerate(data):
            self.pwrite8(self.phys(seg, off + i), b)

    def set_ivt(self, vector, off, seg):
        self.pwrite16(vector * 4, off)
        self.pwrite16(vector * 4 + 2, seg)
