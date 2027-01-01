# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""F3g harness — call MSDOS.SYS routines directly at their load segment.

The real MSDOS.SYS (from disks/M19GTK.IMD.b64) is loaded at segment 019E and
runs with a 1:1 file-offset ↔ segment-offset mapping, so the kernel's
`SETROOTSRCH` (file offset 0x1603) and the `DirRead` divide site (0x1BF2) can
be exercised in isolation. This is the fast harness that came out of the F3g
divide-overflow investigation (root cause: the 8-bit DEC CF bug in cpu8088;
see docs/step-f3g-divide-overflow-notes.md). Run from m-19/:
python3 -m unittest discover -s tests
"""
import base64
import os
import struct
import unittest

from m19 import M19, imd

DISK_B64 = os.path.join(os.path.dirname(__file__), os.pardir,
                        'disks', 'M19GTK.IMD.b64')
KERNEL_SEG = 0x019E
CLUSFAC, SECCLUSPOS = 0x0374, 0x036B
CLUSNUM, DIRSEC, DIRSTART = 0x0393, 0x0395, 0x0397


def _decode(path):
    with open(path, 'r') as f:
        return base64.b64decode(f.read())


def _fat_file(raw, wanted):
    """Extract one file from a FAT12 image (enough for MSDOS.SYS)."""
    bps = struct.unpack_from('<H', raw, 0x0B)[0]
    spc = raw[0x0D]
    res = struct.unpack_from('<H', raw, 0x0E)[0]
    nfats = raw[0x10]
    rootent = struct.unpack_from('<H', raw, 0x11)[0]
    spf = struct.unpack_from('<H', raw, 0x16)[0]

    root_off = (res + nfats * spf) * bps
    data_sec = res + nfats * spf + (rootent * 32 + bps - 1) // bps
    fat = raw[res * bps:(res + spf) * bps]

    def chain(start):
        out, c, seen = [], start, set()
        while 2 <= c < 0xFF8 and c not in seen:
            seen.add(c)
            out.append(c)
            off = c + c // 2
            v = fat[off] | (fat[off + 1] << 8)
            c = (v >> 4) if (c & 1) else (v & 0xFFF)
        return out

    for i in range(rootent):
        e = raw[root_off + i * 32:root_off + i * 32 + 32]
        if e[0] in (0, 0xE5):
            continue
        name = e[0:8].decode('ascii', 'replace').rstrip()
        ext = e[8:11].decode('ascii', 'replace').rstrip()
        if f"{name}.{ext}" != wanted:
            continue
        cl = struct.unpack_from('<H', e, 26)[0]
        size = struct.unpack_from('<I', e, 28)[0]
        out = bytearray()
        for c in chain(cl):
            off = (data_sec + (c - 2) * spc) * bps
            out += raw[off:off + spc * bps]
        return bytes(out[:size])
    raise AssertionError(f"{wanted} not found in the image")


@unittest.skipUnless(os.path.exists(DISK_B64), "M19GTK disk image not present")
class TestF3gKernelHarness(unittest.TestCase):
    def setUp(self):
        raw = imd.parse(_decode(DISK_B64)).to_raw_image()
        self.kernel = _fat_file(raw, 'MSDOS.SYS')
        # SETROOTSRCH is at file offset 0x1603; the divide site at 0x1BF2.
        self.assertEqual(self.kernel[0x1603:0x1607], bytes.fromhex('16 1F 33 C0'))
        self.assertEqual(self.kernel[0x1BF2:0x1BF8],
                         bytes.fromhex('8A 0E 74 03 F6 F1'))

    def _machine(self):
        m = M19()
        m.mem.load_bytes(KERNEL_SEG, 0, self.kernel)
        c = m.cpu
        c.sreg.update({"CS": KERNEL_SEG, "DS": KERNEL_SEG,
                       "ES": KERNEL_SEG, "SS": KERNEL_SEG})
        c.r["SP"] = 0x4314
        m.mem.write16(KERNEL_SEG, 0x4314, 0xFFFF)   # sentinel return
        return m, c

    def _run_to(self, m, c, ip, max_steps=40):
        for _ in range(max_steps):
            if c.ip == ip:
                return
            m.tick()
        self.fail(f"IP {ip:04X} not reached (at {c.sreg['CS']:04X}:{c.ip:04X})")

    def test_setrootsrch_with_a_valid_dpb_sets_nonzero_clusfac(self):
        """DIR.ASM SETROOTSRCH: CLUSFAC = first_sector - dir_sector."""
        m, c = self._machine()
        dpb = 0x3000
        m.mem.write8(KERNEL_SEG, dpb, 0)              # dpb_drive
        m.mem.write16(KERNEL_SEG, dpb + 0x0B, 7)      # dpb_first_sector
        m.mem.write16(KERNEL_SEG, dpb + 0x10, 3)      # dpb_dir_sector
        c.r["BP"] = dpb
        c.ip = 0x1603
        self._run_to(m, c, 0xFFFF)                    # through PUSH SS/.../RET

        self.assertEqual(m.mem.read8(KERNEL_SEG, CLUSFAC), 4)
        self.assertEqual(m.mem.read16(KERNEL_SEG, DIRSEC), 3)
        self.assertEqual(m.mem.read16(KERNEL_SEG, DIRSTART), 0)
        self.assertEqual(m.mem.read16(KERNEL_SEG, CLUSNUM), 0xFFFF)
        self.assertEqual(m.mem.read8(KERNEL_SEG, SECCLUSPOS), 0)

    def test_dirread_divides_by_a_valid_clusfac_without_int0(self):
        """DISK.ASM DirRead: MOV CL,[CLUSFAC]; DIV CL — 0 divides cleanly."""
        m, c = self._machine()
        m.mem.write8(KERNEL_SEG, CLUSFAC, 4)
        c.r["AX"] = 0
        c.ip = 0x1BF2
        ints = []
        orig = c.interrupt
        c.interrupt = lambda v, *a: (ints.append(v), orig(v, *a))[1]
        self._run_to(m, c, 0x1BFC)            # through MOV [SECCLUSPOS],AH
        self.assertEqual(ints, [])
        self.assertEqual(c.r["AX"], 0)        # quotient 0, remainder 0
        self.assertEqual(m.mem.read8(KERNEL_SEG, SECCLUSPOS), 0)

    def test_the_f3g_repro_uses_bp_equals_cs_and_divides_by_zero(self):
        """Symptom repro: a stale BP=CS makes CLUSFAC 0 and DirRead traps.

        The real cause was the 8-bit DEC CF bug in cpu8088: GETTHISDRV's
        `DEC AL` left CF set, DEFPATH took the "bad drive" branch and skipped
        FATREAD. See test_cpu.test_inc_dec8_preserve_carry. This test keeps
        the SETROOTSRCH/DirRead harness honest for the bad-pointer case.
        """
        m, c = self._machine()
        c.r["BP"] = KERNEL_SEG                  # MOV BP,CS at 019E:4199
        c.ip = 0x1603
        self._run_to(m, c, 0xFFFF)
        self.assertEqual(m.mem.read8(KERNEL_SEG, CLUSFAC), 0)

        ints = []
        orig = c.interrupt
        c.interrupt = lambda v, *a: (ints.append(v), orig(v, *a))[1]
        c.ip = 0x1BF2
        m.tick()                                # MOV CL,[0374]
        m.tick()                                # DIV CL -> INT 0
        self.assertEqual(ints, [0])


if __name__ == "__main__":
    unittest.main()
