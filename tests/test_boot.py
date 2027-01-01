# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""M5.1b2 F1(a)/(d): the real BIOS boot-strap INT 13h AH=02 read.

Boots the real machine (BIOS ROM + GTK disk, decoded on the fly) with
probe-side fast-forwards over the finite long poles only (RAM fill/verify
loops, REP MOVSW at F342, LOOP-$ delays, IRQ1 poll, motor delay) — the
emulator itself is untouched. Asserts the boot sector lands at 0000:7C00
with the expected bytes and that execution leaves the BIOS for 0000:7C00.

Before the F1(a) FDC fixes this read failed with status 0x20/0x80 and the
BIOS printed "Boot-Strap DISK READ ERROR." (docs/step-f1-notes.md):
- MSR never carried CB (0x10), so the BIOS result loop (F000:EE17) read
  zero result bytes and the command writer (F000:EDEF) saw DIO=1
- a byte after a param-less command (SENSE INT 08) was swallowed as a
  parameter, leaving a stale result queued
- READ DATA was coded 0x02 (READ TRACK); the BIOS sends 0xE6 -> 0x06
- each DOR reset release queued 4 storm IRQs and reset-assert didn't
  discard them; stale IC=11 entries failed the seek check (F000:EED4)
- finish_read never raised IRQ6 (the BIOS waits on 0x40:0x3E bit7,
  F000:EF8D) and ST0 lacked the unit bits

Run from m-19/: python3 -m unittest discover -s tests
"""
import base64
import os
import unittest

from m19 import M19, imd
from m19.display import text_screen
from m19.disk import Disk
from m19.fat import hide_root_entry
from m19.live import scancodes, typed_scancodes

ROM_DIR = os.path.join(os.path.dirname(__file__), os.pardir, 'roms')
DISK_DIR = os.path.join(os.path.dirname(__file__), os.pardir, 'disks')
BIOS_B64 = os.path.join(ROM_DIR, 'bios-27128.bin.b64')
CHARGEN_B64 = os.path.join(ROM_DIR, 'pcf3-2764.bin.b64')
DISK_B64 = os.path.join(DISK_DIR, 'M19GTK.IMD.b64')
DISK320_B64 = os.path.join(DISK_DIR, 'M19DOS320.b64')


def _decode(path):
    with open(path, 'r') as f:
        return base64.b64decode(f.read())


def _ff(m):
    """Probe-side fast-forwards over finite long poles (emulator untouched)."""
    c = m.cpu
    if c.sreg["CS"] != 0xF000:
        return False
    ip = c.ip
    phys = ((0xF000 << 4) + ip) & 0xFFFFF
    b0 = m.mem.pread8(phys)
    if ip in (0xE22B, 0xE242) and c.r["CX"] > 16:
        n = c.r["CX"]
        c.r["BX"] = (c.r["BX"] + 2 * (n - 1)) & 0xFFFF
        c.r["CX"] = 1
        c.last_cycles = 6 * n
        return False
    if ip == 0xE238 and c.r["CX"] > 16:
        n = c.r["CX"]; es = c.sreg["ES"]; di = c.r["DI"]
        for i in range(n):
            off = (di + 2 * i) & 0xFFFF
            m.mem.write16(es, off, (~off) & 0xFFFF)
        c.r["AX"] = (~((di + 2 * (n - 1)) & 0xFFFF)) & 0xFFFF
        c.r["DI"] = (di + 2 * n) & 0xFFFF; c.r["CX"] = 0; c.ip = 0xE23F
        c.last_cycles = 4 * n
        return True
    if ip == 0xE21F and c.r["CX"] > 16:
        n = c.r["CX"]; es = c.sreg["ES"]; di = c.r["DI"]
        for i in range(n):
            off = (di + 2 * i) & 0xFFFF
            m.mem.write16(es, off, off)
        c.r["AX"] = (di + 2 * (n - 1)) & 0xFFFF
        c.r["DI"] = (di + 2 * n) & 0xFFFF; c.r["CX"] = 0; c.ip = 0xE224
        c.last_cycles = 3 * n
        return True
    if ip == 0xF342 and b0 == 0xF3 and m.mem.pread8(phys + 1) == 0xA5 \
            and not c.getf(10):
        cx0 = c.r["CX"]
        n = (cx0 or 65536) * 2
        ss = c.sreg[c._seg or "DS"]; es = c.sreg["ES"]
        si, di = c.r["SI"], c.r["DI"]
        mem = m.mem.m
        while n > 0:
            sp = ((ss << 4) + si) & 0xFFFFF
            dp = ((es << 4) + di) & 0xFFFFF
            chunk = min(n, 0x10000 - si, 0x10000 - di, 0x100000 - sp, 0x100000 - dp)
            mem[dp:dp + chunk] = mem[sp:sp + chunk]
            si = (si + chunk) & 0xFFFF; di = (di + chunk) & 0xFFFF
            n -= chunk
        c.r["SI"] = si; c.r["DI"] = di; c.r["CX"] = 0
        c.ip = (ip + 2) & 0xFFFF
        c.last_cycles = 4 * (0x10000 if cx0 == 0 else cx0)
        return True
    if b0 == 0xE2 and m.mem.pread8(phys + 1) == 0xFE and c.r["CX"] > 1000:
        n = c.r["CX"]; c.r["CX"] = 1; c.last_cycles = 4 * n
        return False
    if ip == 0xD4B7 and c.r["CX"] > 1000:
        n = c.r["CX"]; c.r["CX"] = 1; c.last_cycles = 6 * n
        return False
    if ip == 0xF17D and c.r["BX"] > 1000:
        n = c.r["BX"]; c.r["BX"] = 1; c.last_cycles = 3 * n
        return False
    # motor spin-up delay in INT 13h (F000:ED54: CX=0x1F4 delay loop)
    if ip == 0xED57 and c.r["CX"] > 16:
        n = c.r["CX"]; c.r["CX"] = 1; c.last_cycles = 6 * n
        return False
    return False


def _run_to(m, marker, limit=2_000_000):
    """Tick (with the probe fast-forwards) until `marker` is on screen."""
    for it in range(limit):
        if _ff(m):
            continue
        m.tick()
        if it % 500 == 0 and marker in text_screen(m):
            return True
    return False


def _type_text(m, text, gap=3000):
    for ch in text:
        for code in scancodes(ch, ch):
            m.kbd.press(code)
        for _ in range(gap):
            m.tick()


def _enter(m, gap=3000):
    m.kbd.press(0x1C)
    for _ in range(gap):
        m.tick()


def _type_queue(m, text, spacing=3000):
    """Type through the paced key queue one key event at a time."""
    for ch in text:
        codes = typed_scancodes(ch, ch)
        m.kbd.enqueue(codes, spacing=spacing)
        for _ in range(len(codes) * spacing + spacing):
            m.tick()


@unittest.skipUnless(os.path.exists(BIOS_B64) and os.path.exists(CHARGEN_B64)
                     and os.path.exists(DISK_B64),
                     "ROM/disk images not present in m-19/")
class TestBootSector(unittest.TestCase):
    """The boot-strap: INT 13h AH=02 (0,0,1) -> 0000:7C00, then JMP there."""

    def test_boot_sector_loads_and_executes(self):
        m = M19()
        m.install_roms(_decode(BIOS_B64), _decode(CHARGEN_B64))
        m.install_floppy(imd.parse(_decode(DISK_B64)).to_raw_image())
        m.reset()
        c = m.cpu
        saw_read = [False]
        oi = c.interrupt

        def intr(v, *a):
            if v == 0x13 and (c.r["AX"] >> 8) == 0x02 and (c.r["DX"] & 0xFF) == 0:
                saw_read[0] = True
            return oi(v, *a)

        c.interrupt = intr
        it = 0; idle = 0; left = 0
        while it < 1_500_000:
            it += 1
            m._pit_cycles += c.last_cycles
            if m._pit_cycles >= 4:
                n = m._pit_cycles // 4; m._pit_cycles -= 4 * n; m.pit.tick(n)
            m.dma.pump()
            if m.pic.highest() is not None and c.getf(9):
                if c.halted:
                    c.halted = False
                c.intr_pending.append(m.pic.ack())
            if c.halted:
                c.last_cycles = 2; idle += 1
                if idle > 100000:
                    break
                continue
            idle = 0
            if not _ff(m):
                if c.sreg["CS"] not in (0xF000, 0xFFFF):
                    left = c.steps          # first step outside the BIOS
                    break
                c.step()
        self.assertTrue(saw_read[0], "no INT 13h AH=02 DL=0 was issued")
        self.assertGreater(left, 0, "execution never left the BIOS ROM")
        self.assertEqual((c.sreg["CS"], c.ip), (0x0000, 0x7C00))
        mem = m.mem
        self.assertEqual(mem.pread8(0x7C00), 0xE9)               # JMP +0x00EF
        self.assertEqual(mem.pread16(0x7C01), 0x00EF)
        self.assertEqual(bytes(mem.pread8(0x7C03 + i) for i in range(8)),
                         b"Olivetti")                            # OEM string


@unittest.skipUnless(os.path.exists(BIOS_B64) and os.path.exists(CHARGEN_B64)
                     and os.path.exists(DISK_B64),
                     "ROM/disk images not present in m-19/")
class TestBootHandoffF2(unittest.TestCase):
    """F2: the 07C0 handoff + BPB parse by the boot sector.

    Trace evidence (docs/step-f2-notes.md): the BIOS jumps to 0000:7C00;
    the boot sector (E9 EF 00 "Olivetti") then far-jumps to 07C0:0112 so
    CS:0000 = the boot base 0x7C00, reads the BPB at 0x7C0B, computes the
    root-directory start (reserved + nfats*spf = 1 + 2*2 = sector 6) and
    issues INT 13h AH=02 CL=6 DH=0 to 0000:0500 (the root directory), then
    loads IO.SYS. The BPB in memory matches the image byte-for-byte:
    bps=512 spc=2 res=1 nfats=2 root=112 tot=720 media=FD spf=2 spt=9
    heads=2 hidden=0 (a textbook 360 KB BPB).
    """

    def test_handoff_to_07c0_and_bpb(self):
        m = M19()
        m.install_roms(_decode(BIOS_B64), _decode(CHARGEN_B64))
        img = imd.parse(_decode(DISK_B64)).to_raw_image()
        m.install_floppy(img)
        m.reset()
        c = m.cpu
        first_leave = [None]
        saw_rootdir_read = [False]
        oi = c.interrupt

        def intr(v, *a):
            if v == 0x13 and (c.r["AX"] >> 8) == 0x02 and (c.r["DX"] & 0xFF) == 0 \
                    and (c.r["CX"] & 0xFF) == 6 and (c.r["DX"] >> 8) == 0 \
                    and c.sreg["ES"] == 0x0000 and c.r["BX"] == 0x0500:
                saw_rootdir_read[0] = True   # root dir (sector 6) -> 0000:0500
            return oi(v, *a)

        c.interrupt = intr
        saw_07c0 = [False]
        it = 0; idle = 0
        while it < 1_500_000 and not saw_rootdir_read[0]:
            it += 1
            m._pit_cycles += c.last_cycles
            if m._pit_cycles >= 4:
                n = m._pit_cycles // 4; m._pit_cycles -= 4 * n; m.pit.tick(n)
            m.dma.pump()
            if m.pic.highest() is not None and c.getf(9):
                if c.halted:
                    c.halted = False
                c.intr_pending.append(m.pic.ack())
            if c.halted:
                c.last_cycles = 2; idle += 1
                if idle > 100000:
                    break
                continue
            idle = 0
            if not _ff(m):
                cs = c.sreg["CS"]
                if cs not in (0xF000, 0xFFFF) and first_leave[0] is None:
                    first_leave[0] = (cs, c.ip)
                if cs == 0x07C0:
                    saw_07c0[0] = True      # boot sector running at 07C0:xxxx
                c.step()
        # (a) handoff: BIOS -> 0000:7C00 -> boot sector switches to 07C0
        self.assertEqual(first_leave[0], (0x0000, 0x7C00))
        self.assertTrue(saw_07c0[0])
        # (b) BPB: boot sector bytes at 0x7C00, image-identical
        mem = m.mem
        self.assertEqual(bytes(mem.pread8(0x7C00 + i) for i in range(3)),
                         b"\xE9\xEF\x00")
        self.assertEqual(bytes(mem.pread8(0x7C03 + i) for i in range(8)),
                         b"Olivetti")
        self.assertEqual(bytes(mem.pread8(0x7C0B + i) for i in range(25)),
                         img[0x0B:0x0B + 25])
        self.assertEqual((mem.pread16(0x7C0B), mem.pread8(0x7C0D),
                          mem.pread16(0x7C0E), mem.pread8(0x7C10),
                          mem.pread16(0x7C11), mem.pread16(0x7C13),
                          mem.pread8(0x7C15), mem.pread16(0x7C16),
                          mem.pread16(0x7C18), mem.pread16(0x7C1A),
                          mem.pread16(0x7C1C)),
                         (512, 2, 1, 2, 112, 720, 0xFD, 2, 9, 2, 0))
        # root directory read driven by the BPB math (sector 6 -> 0x0500)
        self.assertTrue(saw_rootdir_read[0])


@unittest.skipUnless(os.path.exists(BIOS_B64) and os.path.exists(CHARGEN_B64)
                     and os.path.exists(DISK_B64),
                     "ROM/disk images not present in m-19/")
class TestDosKernelF3(unittest.TestCase):
    """F3: multi-sector INT 13h AH=02 reads through DMA ch2, byte-verified
    against the image, and on into the DOS shell.

    Probe evidence (docs/step-f3-notes.md): 11 reads (boot sector, root
    dir, IO.SYS, MSDOS.SYS chunks with AL up to 9 crossing head/cylinder
    boundaries) all land byte-identical via DMA ch2. After F3f (phantom
    Ctrl-C fix, docs/step-f3f-notes.md) the DOS banner prints through the
    real CON path and the relocation trampoline at phys 0x1D20 runs. The
    old 05D1 stop was a symptom of the F3g 8-bit DEC CF bug; with that
    fixed the boot continues to the prompt (TestDosPromptF3g asserts it).
    """

    def test_multisector_reads_and_kernel_entry(self):
        m = M19()
        m.install_roms(_decode(BIOS_B64), _decode(CHARGEN_B64))
        img = imd.parse(_decode(DISK_B64)).to_raw_image()
        m.install_floppy(img)
        m.reset()
        c = m.cpu

        def secoff(cc, h, r):
            return ((cc * 2 + h) * 9 + (r - 1)) * 512

        cur = [None]
        oi = c.interrupt

        def intr(v, *a):
            if v == 0x13 and (c.r["AX"] >> 8) == 0x02 and (c.r["DX"] & 0xFF) == 0:
                cur[0] = (c.r["DX"] >> 8, c.r["CX"] >> 8, c.r["CX"] & 0xFF,
                          c.r["AX"] & 0xFF, (c.sreg["ES"] * 16 + c.r["BX"]) & 0xFFFFF)
            return oi(v, *a)

        c.interrupt = intr
        fdc = m.fdc
        orun = fdc._run
        lastcmd = [None]

        def run2(code, params):
            if code == 0x06:
                lastcmd[0] = list(params)
            return orun(code, params)

        fdc._run = run2
        verified = []
        ofin = fdc.finish_read

        def fin2(tc):
            r = ofin(tc)
            if tc and cur[0] and lastcmd[0]:
                p = lastcmd[0]
                dh, ch, cl, al, tgt = cur[0]
                cc, hh, rr0 = p[1], p[2], p[3]
                ok = True
                for i in range(al * 512):
                    k, j = divmod(i, 512)
                    cc2, hh2, rr2 = cc, hh, rr0 + k
                    while rr2 > 9:
                        rr2 -= 9; hh2 += 1
                    while hh2 > 1:
                        hh2 -= 2; cc2 += 1
                    if m.mem.pread8(tgt + i) != img[secoff(cc2, hh2, rr2) + j]:
                        ok = False
                        break
                verified.append(ok)
                cur[0] = None
            return r

        fdc.finish_read = fin2
        reached_tramp = [False]
        it = 0; idle = 0
        while it < 1_200_000:
            it += 1
            m._pit_cycles += c.last_cycles
            if m._pit_cycles >= 4:
                n = m._pit_cycles // 4; m._pit_cycles -= 4 * n; m.pit.tick(n)
            m.dma.pump()
            if m.pic.highest() is not None and c.getf(9):
                if c.halted:
                    c.halted = False
                c.intr_pending.append(m.pic.ack())
            if c.halted:
                c.last_cycles = 2; idle += 1
                if idle > 100000:
                    break
                continue
            idle = 0
            if not _ff(m):
                cs = c.sreg["CS"]
                ph = ((cs << 4) + c.ip) & 0xFFFFF
                if cs == 0x019E and ph == 0x1D20:
                    reached_tramp[0] = True      # relocation trampoline [F3f]
                if it % 500 == 0 and "Command v. 2.11" in text_screen(m):
                    break                     # shell reached (F3g DEC fix)
                c.step()
        self.assertTrue(reached_tramp[0],
                        "relocation trampoline phys 0x1D20 never ran [F3f]")
        # With the F3g DEC-CF fix the boot no longer stops at 05D1; the
        # full prompt/AUTOEXEC run is asserted by TestDosPromptF3g.
        self.assertGreaterEqual(len(verified), 10)   # 11 reads in the probe
        self.assertTrue(all(verified),
                        "some INT 13h AH=02 reads did not match the image")


@unittest.skipUnless(os.path.exists(BIOS_B64) and os.path.exists(CHARGEN_B64)
                     and os.path.exists(DISK_B64),
                     "ROM/disk images not present in m-19/")
class TestDosPromptF3g(unittest.TestCase):
    """F3g: the full boot reaches the MS-DOS 2.11 prompt and runs AUTOEXEC.

    Uses the same probe fast-forwards as the earlier boot tests (only the
    BIOS's finite RAM/verify and delay loops). The step that made this work
    was not a probe: `GETTHISDRV` (019E:1BDE) relies on DEC not touching CF,
    so the 8-bit group-5 DEC bug was fixed in cpu8088._grp45 (see
    test_cpu.test_inc_dec8_preserve_carry). Before that fix the kernel took
    DEFPATH's carry path, skipped FATREAD, and divided by CLUSFAC=0.
    """

    def _boot(self, until):
        m = M19()
        m.install_roms(_decode(BIOS_B64), _decode(CHARGEN_B64))
        m.install_floppy(imd.parse(_decode(DISK_B64)).to_raw_image())
        m.reset()
        it = 0
        while it < 1_000_000:
            it += 1
            if _ff(m):
                continue
            m.tick()
            if it % 500 == 0 and until in text_screen(m):
                break
        return m

    def test_full_boot_reaches_prompt_and_runs_autoexec(self):
        m = self._boot("A>ECHO OFF")
        screen = text_screen(m)
        self.assertIn("Microsoft MS-DOS version 2.11", screen)
        self.assertIn("Command v. 2.11", screen)
        self.assertIn("A>ECHO OFF", screen)      # AUTOEXEC.BAT ran
        self.assertNotIn("Divide overflow", screen)

    def _run_until(self, m, marker, limit=1_000_000):
        for it in range(limit):
            if _ff(m):
                continue
            m.tick()
            if it % 500 == 0 and marker in text_screen(m):
                return
        self.fail(f"marker {marker!r} not reached")

    def test_no_autoexec_prompt_runs_dir(self):
        raw = bytearray(imd.parse(_decode(DISK_B64)).to_raw_image())
        self.assertTrue(hide_root_entry(raw, "AUTOEXEC.BAT"))
        m = M19()
        m.install_roms(_decode(BIOS_B64), _decode(CHARGEN_B64))
        m.install_floppy(bytes(raw))
        m.reset()
        self._run_until(m, "Enter new date:")
        m.kbd.press(0x1C)                     # accept default date
        for _ in range(3000):
            m.tick()
        self._run_until(m, "Enter new time:")
        m.kbd.press(0x1C)                     # accept default time
        for _ in range(3000):
            m.tick()
        self._run_until(m, "A>")
        for ch in "dir":
            for code in scancodes(ch, ch):
                m.kbd.press(code)
            for _ in range(3000):
                m.tick()
        m.kbd.press(0x1C)                     # Enter
        for _ in range(500_000):
            m.tick()
        screen = text_screen(m)
        self.assertIn("A>dir", screen)
        self.assertIn("COMMAND  COM", screen)
        self.assertNotIn("Invalid date", screen)
        self.assertNotIn("Divide overflow", screen)

    def test_keyboard_reaches_the_bios_buffer(self):
        # The live front end feeds set-1 scancodes into kbd.press(); the BIOS
        # INT 09 handler must enqueue the key (ASCII, scancode) in BDA 0x41E.
        m = self._boot("A>")
        m.kbd.press(0x20)                         # 'd'
        for _ in range(3000):
            m.tick()
        cells = [(m.mem.pread8(0x41E + i * 2),
                  m.mem.pread8(0x41E + i * 2 + 1)) for i in range(16)]
        self.assertIn((0x64, 0x20), cells)        # ASCII 'd', scancode 0x20


@unittest.skipUnless(os.path.exists(BIOS_B64) and os.path.exists(CHARGEN_B64)
                     and os.path.exists(DISK320_B64),
                     "ROM/DOS 3.20 images not present in m-19/")
class TestDos320GWBASIC(unittest.TestCase):
    """Phase H: the rebuilt DOS 3.20 image boots and runs GW-BASIC 3.16."""

    def test_boot_dos320_and_run_hello(self):
        m = M19()
        m.install_roms(_decode(BIOS_B64), _decode(CHARGEN_B64))
        m.install_floppy(_decode(DISK320_B64))
        m.reset()
        self.assertTrue(_run_to(m, "Enter new date"))
        _enter(m)                              # accept default date
        self.assertTrue(_run_to(m, "Enter new time"))
        _enter(m)                              # accept default time
        self.assertTrue(_run_to(m, "A>"))
        _type_queue(m, "GWBASIC")
        _enter(m)
        self.assertTrue(_run_to(m, "Ok", 3_000_000))
        _type_queue(m, 'RUN "HELLO"')          # full shifted ASCII in BASIC
        _enter(m)
        self.assertTrue(_run_to(m, "HELLO FROM M19", 3_000_000))
        screen = text_screen(m)
        self.assertIn("HELLO FROM M19", screen)
        self.assertNotIn("FATAL", screen)

    def test_gwbasic_line_editor_accepts_shift_and_edit_keys(self):
        """Regression: the 0x60 latch must feed GW-BASIC -> DOS -> BIOS."""
        m = M19()
        m.install_roms(_decode(BIOS_B64), _decode(CHARGEN_B64))
        m.install_floppy(_decode(DISK320_B64))
        m.reset()
        self.assertTrue(_run_to(m, "Enter new date"))
        _enter(m)
        self.assertTrue(_run_to(m, "Enter new time"))
        _enter(m)
        self.assertTrue(_run_to(m, "A>"))
        _type_queue(m, "GWBASIC")
        _enter(m)
        self.assertTrue(_run_to(m, "Ok", 3_000_000))
        _type_queue(m, 'PRINT "M19"')
        _enter(m)
        self.assertTrue(_run_to(m, "M19", 2_000_000))
        screen = text_screen(m)
        self.assertIn('PRINT "M19"', screen)
        self.assertNotIn("FATAL", screen)


@unittest.skipUnless(os.path.exists(BIOS_B64) and os.path.exists(CHARGEN_B64)
                     and os.path.exists(DISK320_B64),
                     "ROM/DOS 3.20 images not present in m-19/")
class TestFloppyWriteDos(unittest.TestCase):
    """DOS FORMAT B: + COPY to B through the writable FDC/DMA path."""

    def _boot(self, b_image=None):
        m = M19()
        m.install_roms(_decode(BIOS_B64), _decode(CHARGEN_B64))
        m.install_floppy(_decode(DISK320_B64))
        if b_image is not None:
            m.fdc.drives[1].insert(b_image)
        m.reset()
        self.assertTrue(_run_to(m, "Enter new date"))
        _enter(m)
        self.assertTrue(_run_to(m, "Enter new time"))
        _enter(m)
        self.assertTrue(_run_to(m, "A>"))
        return m

    def test_format_and_copy_to_second_drive(self):
        m = self._boot(b"\xF6" * (40 * 2 * 9 * 512))
        _type_queue(m, "FORMAT B:")
        _enter(m)
        self.assertTrue(_run_to(m, "strike ENTER", 8_000_000))
        for _ in range(200_000):
            m.tick()
        _enter(m)
        self.assertTrue(_run_to(m, "Format another", 10_000_000))
        formatted = bytes(m.fdc.drives[1].image)
        self.assertEqual(formatted[0], 0xEB)          # DOS 3.20 boot sector
        self.assertEqual(Disk(formatted).entries(), [])

        m2 = self._boot(formatted)
        _type_queue(m2, "COPY HELLO.BAS B:")
        _enter(m2)
        self.assertTrue(_run_to(m2, "copied", 5_000_000))
        d = Disk(bytes(m2.fdc.drives[1].image))
        self.assertIn("HELLO.BAS", [e["name"] for e in d.entries()])
        self.assertEqual(d.read("HELLO.BAS"),
                         b'10 PRINT "HELLO FROM M19"\r\n20 END\r\n')

    def test_dos_prompt_accepts_shifted_ascii(self):
        # Full ASCII (quotes) through the paced keyboard queue at the DOS
        # prompt. GW-BASIC's line editor uses the same latch path.
        m = M19()
        m.install_roms(_decode(BIOS_B64), _decode(CHARGEN_B64))
        m.install_floppy(_decode(DISK320_B64))
        m.reset()
        self.assertTrue(_run_to(m, "Enter new date"))
        _enter(m)
        self.assertTrue(_run_to(m, "Enter new time"))
        _enter(m)
        self.assertTrue(_run_to(m, "A>"))
        _type_queue(m, 'ECHO "HI"')
        _enter(m)
        for _ in range(300_000):
            m.tick()
        screen = text_screen(m)
        self.assertIn('"HI"', screen)
        self.assertNotIn("FATAL", screen)


if __name__ == "__main__":
    unittest.main()
