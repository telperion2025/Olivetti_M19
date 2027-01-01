# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Tests for the µPD765 FDC + 8237 DMA — M5.1b1, built in gradual steps.

Step A: register behaviour (DOR/MSR), the reset-interrupt storm, drive
geometry, seek/recalibrate interrupt queue.
Step B: READ DATA through DMA channel 2, against the REAL Getting-to-Know
disk image (decoded on the fly from disks/M19GTK.IMD.b64).

Sources: µPD765/8272A command table and PC/XT port doctrine [C]; the
instant-seek/no-motor-delay simplifications are [S] and flagged in
fdc.py's module docstring. Every real-disk assertion was first verified
by hand against the decoded image.
"""

import base64
import os
import unittest

from m19.fdc import FloppyController, FloppyDrive, FloppyError
from m19.dma import DMA8237
from m19.machine import M19
from m19.imd import parse as imd_parse

from m19assets import requires_gtk

DISK = os.path.join(os.path.dirname(__file__), "..", "disks",
                    "M19GTK.IMD.b64")


class FakePIC:
    """Minimal PIC stand-in: records IRQs so tests can see them."""

    def __init__(self):
        self.raised = []

    def raise_irq(self, n):
        self.raised.append(n)


def load_raw_image():
    with open(DISK) as f:
        imd = imd_parse(base64.b64decode(f.read()))
    return imd.to_raw_image()


def wr(fdc, *bytes_):
    for b in bytes_:
        fdc.port_write(0x3F5, b)


def rd(fdc, n):
    return [fdc.port_read(0x3F5) for _ in range(n)]


class TestDrive(unittest.TestCase):
    def test_insert_rejects_wrong_size(self):
        d = FloppyDrive()
        with self.assertRaises(FloppyError):
            d.insert(b"\x00" * 1000)

    def test_geometry_bounds(self):
        d = FloppyDrive()
        d.insert(b"\x00" * (40 * 2 * 9 * 512))
        self.assertIsNone(d.read_sector(40, 0, 1))    # cylinder out
        self.assertIsNone(d.read_sector(0, 2, 1))     # head out
        self.assertIsNone(d.read_sector(0, 0, 0))    # sector 0 invalid
        self.assertIsNone(d.read_sector(0, 0, 10))    # sector 10 invalid
        self.assertEqual(len(d.read_sector(0, 0, 1)), 512)


class TestRegisters(unittest.TestCase):
    """Step A: DOR reset behaviour and the four-interrupt storm [S]."""

    def setUp(self):
        self.pic = FakePIC()
        self.fdc = FloppyController(self.pic)

    def test_msr_zero_in_reset(self):
        self.assertEqual(self.fdc.port_read(0x3F4), 0x00)

    def test_dor_release_queues_one_reset_interrupt(self):
        # The 8272A datasheet says one interrupt per drive after reset, but
        # the M19 BIOS issues a SINGLE SENSE_INTERRUPT per reset release
        # (F000:ECFB) and expects later SENSEs to return the last seek/recal
        # status — a 4-entry storm leaves stale IC=11 entries that fail the
        # seek check at F000:EED4 and the boot READ never goes out
        # [C boot trace, F1(a)]. So: one entry per release.
        self.fdc.port_write(0x3F2, 0x0C)   # DMA gate + release reset
        self.assertEqual(self.pic.raised, [6])
        self.assertEqual(self.fdc.port_read(0x3F4), 0x80)  # idle after
        wr(self.fdc, 0x08)                  # the one SENSE_INTERRUPT
        st0, pcn = rd(self.fdc, 2)
        self.assertEqual(st0, 0xC0)
        self.assertEqual(pcn, 0)
        # queue empty now: a second SENSE has no interrupt pending -> 0x80
        wr(self.fdc, 0x08)
        st0, _ = rd(self.fdc, 2)
        self.assertEqual(st0, 0x80)

    def test_dor_reset_assert_discards_pending_interrupts(self):
        self.fdc.port_write(0x3F2, 0x0C)
        wr(self.fdc, 0x07, 0x00)           # RECALIBRATE queues an IRQ
        self.assertEqual(len(self.fdc._irq_q), 2)  # reset entry + recal
        self.fdc.port_write(0x3F2, 0x08)   # assert reset again
        self.assertEqual(self.fdc._irq_q, [])      # discarded [C]
        self.fdc.port_write(0x3F2, 0x0C)   # release: one fresh entry
        wr(self.fdc, 0x08)
        st0, _ = rd(self.fdc, 2)
        self.assertEqual(st0, 0xC0)

    def test_dor_hold_reset_clears_state(self):
        self.fdc.port_write(0x3F2, 0x0C)
        wr(self.fdc, 0x03, 0xDF, 0x02)     # SPECIFY
        self.fdc.port_write(0x3F2, 0x00)    # back into reset
        self.assertEqual(self.fdc.port_read(0x3F4), 0x00)
        self.assertEqual(self.fdc.specify_nd, False)  # untouched, params kept [S]

    def test_invalid_command_returns_80(self):
        self.fdc.port_write(0x3F2, 0x0C)
        wr(self.fdc, 0x01)                 # no such command code
        # result phase: RQM|DIO|CB = 0xD0 [C datasheet; the M19 BIOS result
        # loop F000:EE17 reads 3F5 only while CB (0x10) is set]
        self.assertEqual(self.fdc.port_read(0x3F4), 0xD0)
        self.assertEqual(rd(self.fdc, 1), [0x80])
        self.assertEqual(self.fdc.port_read(0x3F4), 0x80)  # idle after drain

    def test_msr_command_phase_has_cb_no_dio(self):
        self.fdc.port_write(0x3F2, 0x0C)
        wr(self.fdc, 0x0F)                 # SEEK: first byte, params pending
        # command phase: RQM|CB = 0x90, DIO clear so the BIOS command
        # writer F000:EDEF (TEST MSR,0x40) will accept the write [C]
        self.assertEqual(self.fdc.port_read(0x3F4), 0x90)
        wr(self.fdc, 0x00, 0x00)           # unit, NCN
        self.assertEqual(self.fdc.port_read(0x3F4), 0x80)  # idle after

    def test_specify_stored(self):
        self.fdc.port_write(0x3F2, 0x0C)
        wr(self.fdc, 0x03, 0xDF, 0x02)
        self.assertEqual(self.fdc.specify_nd, False)
        self.assertEqual(self.fdc.port_read(0x3F4), 0x80)   # back to idle

    def test_sense_drive_status(self):
        self.fdc.port_write(0x3F2, 0x0C)
        wr(self.fdc, 0x04, 0x00)
        self.assertEqual(rd(self.fdc, 1), [0x20])   # ready, two-sided [S]

    @requires_gtk
    def test_read_id(self):
        self.fdc.port_write(0x3F2, 0x0C)
        wr(self.fdc, 0x08)
        rd(self.fdc, 2)                    # reset SENSE
        self.fdc.drives[0].insert(load_raw_image())
        self.fdc.pc[0] = 3
        wr(self.fdc, 0x0A, 0x00)           # READ ID, drive 0
        st0, st1, st2, c, h, r, n = rd(self.fdc, 7)
        self.assertEqual((st0, st1, st2), (0, 0, 0))
        self.assertEqual((c, h, r, n), (3, 0, 1, 2))

    def test_byte_after_paramless_command_starts_new_command(self):
        # regression: after SENSE_INTERRUPT (no params) the next 3F5 byte
        # must be decoded as a new command code, not swallowed as a
        # parameter of 08 - the M19 BIOS sends SPECIFY 03 right after the
        # reset SENSE_INTERRUPTs and then the READ; the stuck _code left a
        # stale result queued and every following command saw DIO=1
        self.fdc.port_write(0x3F2, 0x0C)
        wr(self.fdc, 0x08)                 # SENSE_INTERRUPT
        self.assertEqual(rd(self.fdc, 2), [0xC0, 0x00])
        wr(self.fdc, 0x03, 0xDF, 0x02)     # SPECIFY
        self.assertTrue(self.fdc.specify_nd is False)
        self.assertEqual(self.fdc._code, None)      # command completed
        self.assertEqual(self.fdc.port_read(0x3F4), 0x80)  # idle, no stale result


class TestSeek(unittest.TestCase):
    def setUp(self):
        self.pic = FakePIC()
        self.fdc = FloppyController(self.pic)
        self.fdc.port_write(0x3F2, 0x0C)
        for _ in range(4):                 # drain the reset storm
            wr(self.fdc, 0x08)
            rd(self.fdc, 2)
        self.pic.raised.clear()

    def test_recalibrate(self):
        self.fdc.pc[0] = 12               # pretend we were elsewhere
        wr(self.fdc, 0x07, 0x00)           # RECALIBRATE drive 0
        self.assertEqual(self.pic.raised, [6])
        wr(self.fdc, 0x08)
        st0, pcn = rd(self.fdc, 2)
        self.assertEqual(st0, 0x20)        # seek end | unit 0
        self.assertEqual(pcn, 0)

    def test_seek(self):
        wr(self.fdc, 0x0F, 0x00, 5)        # SEEK drive 0 -> cylinder 5
        self.assertEqual(self.pic.raised, [6])
        self.assertEqual(self.fdc.pc[0], 5)
        wr(self.fdc, 0x08)
        st0, pcn = rd(self.fdc, 2)
        self.assertEqual(st0, 0x20)
        self.assertEqual(pcn, 5)


class TestDMA(unittest.TestCase):
    def test_channel2_address_and_count(self):
        m = M19()
        d = m.dma
        d.port_write(0x0C, 0)              # clear flip-flop
        d.port_write(0x00, 0x00)           # ch0 addr lo
        d.port_write(0x00, 0x10)           # ch0 addr hi
        self.assertEqual(d.addr[0], 0x1000)
        d.port_write(0x0B, 0x46)           # ch2: single, read, (I/O->mem)
        self.assertEqual(d.mode[2], 0x46)
        d.port_write(0x0F, 0x0B)           # mask all except ch2? bit2 set->masked
        # 0x0B = 1011: ch2 unmasked, others masked [C]
        self.assertEqual(d.mask, [True, True, False, True])

    def test_write_byte_tc(self):
        m = M19()
        d = m.dma
        d.page[2] = 0
        d.addr[2] = 0x7C00
        d.count[2] = 2                    # 3 bytes then TC
        for i in range(3):
            tc = d.write_byte(2, 0xA0 + i)
        self.assertTrue(tc)
        self.assertEqual(m.mem.pread8(0x7C02), 0xA2)
        self.assertTrue(d.tc_latched(2))
        d.clear_tc(2)
        self.assertFalse(d.tc_latched(2))

    def test_address_wraps_within_64k_page(self):
        # 8237 [C]: the 16-bit address rolls over at 0xFFFF WITHIN the
        # 64 KB page; the page register does NOT auto-increment. The BIOS
        # must not program a transfer across the boundary (F3(b)); if it
        # does, bytes land at the wrapped address, not in the next page.
        m = M19()
        d = m.dma
        d.page[2] = 0x0B
        d.addr[2] = 0xFFF8
        d.count[2] = 15                   # 16 bytes then TC
        tc = False
        for i in range(16):
            tc = d.write_byte(2, 0x40 + i)
        self.assertTrue(tc)
        self.assertEqual(d.page[2], 0x0B)             # page unchanged
        for i in range(8):
            self.assertEqual(m.mem.pread8(0xBFFF8 + i), 0x40 + i)
        for i in range(8):                            # wrapped into the page
            self.assertEqual(m.mem.pread8(0xB0000 + i), 0x48 + i)
        self.assertEqual(d.addr[2], 0x0008)           # 0xFFF8 + 16 mod 0x10000


@requires_gtk
class TestWriteData(unittest.TestCase):
    """WRITE DATA / FORMAT through DMA channel 2 (memory -> I/O)."""

    def setUp(self):
        self.m = M19()
        self.m.install_floppy(load_raw_image())
        f = self.m.fdc
        f.port_write(0x3F2, 0x0C)          # motors + release reset
        for _ in range(4):
            wr(f, 0x08)
            rd(f, 2)
        wr(f, 0x03, 0xDF, 0x02)            # SPECIFY

    def _program_dma_write(self, addr, count):
        d = self.m.dma
        d.port_write(0x81, (addr >> 16) & 0x0F)
        d.port_write(0x0C, 0)
        d.port_write(0x04, addr & 0xFF)
        d.port_write(0x04, (addr >> 8) & 0xFF)
        d.port_write(0x05, count & 0xFF)
        d.port_write(0x05, (count >> 8) & 0xFF)
        d.port_write(0x0B, 0x4A)            # ch2 single, memory -> I/O
        d.port_write(0x0A, 0x02)            # unmask ch2

    def test_write_sector_through_dma(self):
        pattern = bytes((i * 7) & 0xFF for i in range(512))
        for i, b in enumerate(pattern):
            self.m.mem.pwrite8(0x50000 + i, b)
        self._program_dma_write(0x50000, 512 - 1)
        wr(self.m.fdc, 0x45, 0x00, 0x00, 0x00, 0x05, 0x02, 0x05, 0x2A, 0xFF)
        self.m.dma.pump()
        self.assertEqual(self.m.fdc.drives[0].read_sector(0, 0, 5), pattern)
        st0, st1, st2, c, h, r, n = rd(self.m.fdc, 7)
        self.assertEqual((st0, st1, st2), (0, 0, 0))
        self.assertEqual((c, h, r, n), (0, 0, 5, 2))
        self.assertTrue(self.m.pic.irr & (1 << 6))

    def test_write_protected_drive(self):
        self.m.fdc.drives[0].write_protect = True
        self._program_dma_write(0x50000, 512 - 1)
        wr(self.m.fdc, 0x45, 0x00, 0x00, 0x00, 0x05, 0x02, 0x05, 0x2A, 0xFF)
        self.m.dma.pump()
        st0, st1, *_ = rd(self.m.fdc, 7)
        self.assertEqual(st0 & 0xC0, 0x40)
        self.assertEqual(st1 & 0x02, 0x02)   # not writable

    def test_format_track_fills_sectors(self):
        wr(self.m.fdc, 0x0F, 0x00, 0x00)    # SEEK drive 0 to cylinder 0
        wr(self.m.fdc, 0x4D, 0x00, 0x02, 0x09, 0x2A, 0xF6)
        st0, st1, st2, c, h, r, n = rd(self.m.fdc, 7)
        self.assertEqual((st0, st1, st2), (0, 0, 0))
        self.assertEqual((c, h, r, n), (0, 0, 9, 2))
        for sector in range(1, 10):
            self.assertEqual(self.m.fdc.drives[0].read_sector(0, 0, sector),
                             b"\xF6" * 512)


@requires_gtk
class TestReadData(unittest.TestCase):
    """Step B: READ DATA through the machine bus, real disk [C]."""

    def setUp(self):
        self.m = M19()
        self.m.install_floppy(load_raw_image())
        f = self.m.fdc
        f.port_write(0x3F2, 0x0C)          # motors + release reset
        for _ in range(4):                 # drain the reset storm
            wr(f, 0x08)
            rd(f, 2)
        wr(f, 0x03, 0xDF, 0x02)            # SPECIFY

    def _program_dma(self, addr, count):
        d = self.m.dma
        d.port_write(0x81, (addr >> 16) & 0x0F)   # page register, ch2 [C]
        d.port_write(0x0C, 0)              # flip-flop reset
        d.port_write(0x04, addr & 0xFF)
        d.port_write(0x04, (addr >> 8) & 0xFF)
        d.port_write(0x05, count & 0xFF)
        d.port_write(0x05, (count >> 8) & 0xFF)
        d.port_write(0x0B, 0x46)            # ch2 single-mode read
        d.port_write(0x0A, 0x02)            # unmask ch2

    def test_read_boot_sector_to_7c00(self):
        """THE boot conformance: sector (0,0,1) lands at 0000:7C00."""
        self._program_dma(0x7C00, 512 - 1)
        wr(self.m.fdc, 0xE6, 0x00, 0x00, 0x00, 0x01, 0x02, 0x01, 0x2A, 0xFF)
        self.m.dma.pump()
        m = self.m.mem
        self.assertEqual(m.pread8(0x7C00), 0xE9)         # boot sector start
        self.assertEqual(m.pread16(0x7C01), 0x00EF)
        self.assertEqual(m.pread8(0x7C00 + 3), 0x4F)     # 'O' of "Olivetti"
        res = rd(self.m.fdc, 7)
        self.assertEqual(res[0], 0x00)     # ST0: normal termination, unit 0
        self.assertEqual(res[1], 0x00)     # ST1
        self.assertEqual(res[2], 0x00)     # ST2
        self.assertEqual(res[3:7], [0, 0, 1, 2])         # C H R N
        # end of execution phase must raise IRQ6 [C datasheet] - the M19
        # BIOS waits on INT 0Eh (0x40:0x3E bit7, F000:EF8D) before its
        # result loop; without it every boot read fails with status 0x80
        self.assertTrue(self.m.pic.irr & (1 << 6))

    def test_finish_read_st0_carries_head_and_unit(self):
        self._program_dma(0x7C00, 512 - 1)
        wr(self.m.fdc, 0xE6, 0x05, 0x00, 0x01, 0x01, 0x02, 0x01, 0x2A, 0xFF)
        self.m.dma.pump()                  # unit byte 0x05: head 1, drive 1
        st0 = rd(self.m.fdc, 1)[0]
        self.assertEqual(st0, 0x40 | 0x04 | 0x01)  # AT (drive 1 has no disk),
                                                   # head 1, unit 1 [C]

    def test_read_missing_sector_marks_nd(self):
        self._program_dma(0x7C00, 512 - 1)
        wr(self.m.fdc, 0xE6, 0x00, 0x00, 0x00, 10, 0x02, 9, 0x2A, 0xFF)
        self.m.dma.pump()                  # no execution phase: straight fail
        st0, st1, st2, c, h, r, n = rd(self.m.fdc, 7)
        self.assertEqual(st0 & 0xC0, 0x40)  # IC=01 abnormal termination
        self.assertEqual(st1 & 0x10, 0x10)  # ND: no data
        self.assertEqual(r, 10)

    def test_multisector_read_eot(self):
        """R=1..EOT=9: the whole track-0/head-0 DMA's in one command."""
        self._program_dma(0x50000, 9 * 512 - 1)
        wr(self.m.fdc, 0xE6, 0x00, 0x00, 0x00, 0x01, 0x02, 0x09, 0x2A, 0xFF)
        self.m.dma.pump()
        m = self.m.mem
        # sector 2 of track 0 head 0 starts at image offset 512
        img = load_raw_image()
        for off in (0, 512, 8 * 512):
            for i in (0, 1, 2, 511):
                self.assertEqual(m.pread8(0x50000 + off + i),
                                 img[off + i],
                                 f"byte {off+i} mismatch")
        st0, st1, st2, c, h, r, n = rd(self.m.fdc, 7)
        self.assertEqual((st0, st1, st2), (0, 0, 0))
        self.assertEqual((c, h, n), (0, 0, 2))
        self.assertEqual(r, 9)              # last sector transferred

    def test_read_no_disk_in_drive(self):
        self.m.fdc.drives[0].image = None
        self._program_dma(0x7C00, 512 - 1)
        wr(self.m.fdc, 0xE6, 0x00, 0x00, 0x00, 0x01, 0x02, 0x01, 0x2A, 0xFF)
        self.m.dma.pump()
        st0, st1, st2, *_ = rd(self.m.fdc, 7)
        self.assertEqual(st0 & 0xC0, 0x40)
        self.assertEqual(st1 & 0x10, 0x10)

    def test_verify_mode_discards_data(self):
        """DOS FORMAT's verify uses 8237 mode 0x42 (verify, no memory write)."""
        self._program_dma(0x7C00, 512 - 1)
        self.m.dma.port_write(0x0B, 0x42)   # ch2 verify
        wr(self.m.fdc, 0xE6, 0x00, 0x00, 0x00, 0x01, 0x02, 0x00, 0x2A, 0xFF)
        self.m.dma.pump()
        self.assertEqual(self.m.mem.pread8(0x7C00), 0x00)   # not written
        st0, st1, st2, *_ = rd(self.m.fdc, 7)
        self.assertEqual((st0, st1, st2), (0, 0, 0))

    def test_dma_masked_blocks_transfer(self):
        self._program_dma(0x7C00, 512 - 1)
        self.m.dma.port_write(0x0A, 0x06)  # re-mask channel 2
        wr(self.m.fdc, 0xE6, 0x00, 0x00, 0x00, 0x01, 0x02, 0x01, 0x2A, 0xFF)
        self.m.dma.pump()
        # FDC stream drained to nothing: no memory write happened
        self.assertEqual(self.m.mem.pread8(0x7C00), 0x00)


if __name__ == "__main__":
    unittest.main()
