# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""NEC µPD765 / Intel 8272A floppy-disk controller model — M19 M5.1b1.

PC/XT doctrine wiring [C, the M19 is an XT-class machine with a standard
FDC at 3F0-3F7]:
  3F0/3F1  not used by the chip (open bus on the XT)
  3F2      Digital Output Register: bits 7-4 motor enable per drive,
           bit 3 DMA/interrupt gate, bit 2 FDC reset (0 = held in reset),
           bits 1-0 drive select
  3F4      Main Status Register (read only)
  3F5      Data register: command bytes in, result bytes out
  3F6/3F7  not on the XT (AT data-rate register / DIR); open bus here [S]

Implemented commands [C µPD765 command table] — the set the M19
"Resident Diagnostics" BIOS exercises at boot, plus the write/format path
for DOS:
  SPECIFY (03), SENSE_DRIVE_STATUS (04), RECALIBRATE (07),
  SENSE_INTERRUPT_STATUS (08), READ ID (0A), SEEK (0F),
  READ DATA (06), WRITE DATA (05), WRITE DELETED DATA (09),
  READ DELETED DATA (0C), FORMAT TRACK (0D).
READ_TRACK/SCAN raise loudly [TBD] — not on the boot or DOS copy path.

Command first-byte decode: bits 7-5 are MT/MF/SK, the low 5 bits are the
command code. Unknown codes put the chip into result phase with a single
ST0=80h byte (invalid command) [C datasheet behaviour].

Honest [S] simplifications:
  - seek/recalibrate complete instantly (no per-cylinder stepping delay);
    the completion interrupt is queued on the same write that issues the
    command, so the BIOS's polling loop still sees IRQ6 + SENSE_INTERRUPT
    results in the right order
  - no motor spin-up delay: a drive with its DOR motor bit on is at speed
  - the FDC READY pin is tied active (true PC/XT wiring: drive-ready is
    not connected to the FDC) [C] — so "no data" (missing sector) is the
    only read failure mode
  - a reset-exit (DOR bit2 0->1) queues ONE interrupt; the 8272A
    datasheet's per-drive storm is not what the M19 BIOS expects (it
    issues a single SENSE_INTERRUPT per reset release, F000:ECFB) [C]
  - DMA mode only: a READ/WRITE DATA with the SPECIFY ND (non-DMA) flag set
    raises loudly (the PC BIOS never sets it)
  - READ/WRITE DELETED DATA share the plain-sector path: a raw 360 KB image
    has no stored data-address-mark bit [S]; FORMAT TRACK fills sectors
    1..SC with the command's D byte at the programmed N size [C]
"""

# µPD765 command codes are bits 4-0 of the first byte; MT/MFM/SK live in
# bits 7-5 (the M19 BIOS sends 0xE6 for READ DATA = MT|MFM|SK|0x06) [C]
READ_TRACK = 0x02
WRITE_DATA = 0x05
READ_DATA = 0x06
WRITE_DELETED = 0x09
READ_ID = 0x0A
READ_DELETED = 0x0C
FORMAT = 0x0D
SCAN_EQUAL = 0x11
SCAN_LOW = 0x19
SCAN_HIGH = 0x1D

_CMD_SHAPE = {
    READ_DATA: (8, 7),
    WRITE_DATA: (8, 7),
    WRITE_DELETED: (8, 7),
    READ_DELETED: (8, 7),
    FORMAT: (5, 7),
    0x03: (2, 0),   # SPECIFY
    0x04: (1, 1),   # SENSE DRIVE STATUS
    0x07: (1, 0),   # RECALIBRATE
    0x08: (0, 2),   # SENSE INTERRUPT STATUS
    READ_ID: (1, 7),
    0x0F: (2, 0),   # SEEK
}
_LOUD = (READ_TRACK, SCAN_EQUAL, SCAN_LOW, SCAN_HIGH)  # [TBD]


class FloppyError(Exception):
    pass


class FloppyDrive:
    """One 5.25" MFE 1920-class drive (48 tpi double density) [C brochure].

    Holds a flat PC-order raw image (cyl, head, sector 1..n); the IMD
    parser's to_raw_image() output drops straight in.
    """

    def __init__(self, cylinders=40, heads=2, sectors=9, sector_size=512):
        self.cylinders = cylinders
        self.heads = heads
        self.sectors = sectors
        self.sector_size = sector_size
        self.image = None       # bytearray or None (no disk inserted)
        self.write_protect = False

    def insert(self, raw_image):
        expected = (self.cylinders * self.heads * self.sectors
                    * self.sector_size)
        if len(raw_image) != expected:
            raise FloppyError(f"image is {len(raw_image)} bytes, "
                              f"drive geometry wants {expected}")
        self.image = bytearray(raw_image)

    @property
    def has_disk(self):
        return self.image is not None

    def read_sector(self, cyl, head, sector):
        if (self.image is None
                or not (0 <= cyl < self.cylinders)
                or not (0 <= head < self.heads)
                or not (1 <= sector <= self.sectors)):
            return None
        idx = ((cyl * self.heads + head) * self.sectors + (sector - 1))
        off = idx * self.sector_size
        return bytes(self.image[off:off + self.sector_size])

    def write_sector(self, cyl, head, sector, data):
        if (self.image is None or self.write_protect
                or not (0 <= cyl < self.cylinders)
                or not (0 <= head < self.heads)
                or not (1 <= sector <= self.sectors)):
            return False
        if len(data) != self.sector_size:
            return False
        idx = ((cyl * self.heads + head) * self.sectors + (sector - 1))
        off = idx * self.sector_size
        self.image[off:off + self.sector_size] = data
        return True

    def format_track(self, cyl, head, sectors, sector_size, fill):
        if (self.image is None or self.write_protect
                or sector_size != self.sector_size
                or not (0 <= cyl < self.cylinders)
                or not (0 <= head < self.heads)
                or not (1 <= sectors <= self.sectors)):
            return False
        for sector in range(1, sectors + 1):
            if not self.write_sector(cyl, head, sector,
                                     bytes([fill & 0xFF]) * sector_size):
                return False
        return True


class FloppyController:
    """µPD765 core: command/result state machine over the 3F5 data register.

    IRQ6 is raised on seek/recalibrate completion and on the reset-exit
    storm; READ DATA execution streams through DMA8237 channel 2 (the
    PC/XT DRQ2 line) [C].
    """

    def __init__(self, pic, dma=None, drives=4):
        self.pic = pic
        self.dma = dma
        self.drives = [FloppyDrive() for _ in range(drives)]
        # Digital Output Register + reset state
        self.dor = 0x00
        self._in_reset = True      # power-on: held until DOR bit 2 is set
        self._dor_motor_only_reset_seen = False
        # present-cylinder registers (PCN) per drive
        self.pc = [0] * drives
        # interrupt queue: (st0, pcn) pairs awaiting SENSE_INTERRUPT
        self._irq_q = []
        # SPECIFY [S]: byte1 = SRT<<4 | HUT, byte2 = HLT<<1 | ND
        self.specify_nd = False
        # command phase buffer + state
        self._cmd = []             # parameter bytes after the first byte
        self._code = None          # first-byte command code
        self._results = []         # result bytes awaiting CPU read
        self._state = "idle"       # idle | command | result
        # READ DATA execution state
        self._read_buf = b""
        self._read_pos = 0
        self._read_hdr = None      # (C, H, R, N) for the running read
        # WRITE DATA execution state
        self._write_buf = bytearray()
        self._write_hdr = None     # (unit, C, H, R, N, EOT, size)

    # ---------------- interrupts ----------------

    def _raise_irq(self, st0, pcn):
        self._irq_q.append((st0 & 0xFF, pcn & 0xFF))
        self.pic.raise_irq(6)     # PC/XT: FDC -> IRQ6 [C]

    # ---------------- DOR (3F2) ----------------

    def _write_dor(self, v):
        was_in_reset = self._in_reset
        self.dor = v & 0xFF
        self._in_reset = not (self.dor & 0x04)
        if self._in_reset:
            # Abort any phases and zero the PCNs [C datasheet reset state].
            # Reset also discards pending interrupts [C].
            self._cmd = []
            self._code = None
            self._results = []
            self._state = "idle"
            self._read_buf = b""
            self._read_hdr = None
            self._write_buf = bytearray()
            self._write_hdr = None
            self._irq_q = []
            for n in range(len(self.pc)):
                self.pc[n] = 0
        elif was_in_reset:
            # Leaving reset queues ONE interrupt. The 8272A datasheet says
            # one per drive, but the M19 BIOS issues a single
            # SENSE_INTERRUPT per reset release (F000:ECFB) and expects
            # later SENSEs to return the last seek/recal status; a 4-entry
            # storm leaves stale IC=11 entries that fail the seek check at
            # F000:EED4 and the boot READ is never sent [C boot trace].
            self._raise_irq(0xC0, self.pc[0])

    # ---------------- Main Status Register (3F4) ----------------

    def _msr(self):
        if self._in_reset:
            return 0x00           # chip dead while held in reset [C]
        m = 0x80                   # RQM: data register serviceable [S]
        if self._state == "result":
            m |= 0x50              # CB + DIO: result phase, FDC -> CPU [C datasheet]
        elif self._state in ("command", "execution"):
            m |= 0x10              # CB: command busy [C datasheet] - the M19 BIOS
                                   # result loop (F000:EE17) reads 3F5 only while
                                   # CB is set, and its command writer (F000:EDEF)
                                   # refuses to write while DIO is set
        return m

    # ---------------- 3F5 command/result ----------------

    def _data_write(self, v):
        v &= 0xFF
        if self._state == "result":
            # A write during result phase starts a new command [C datasheet]
            self._results = []
            self._state = "idle"
        if self._code is None:
            code = v & 0x1F
            if code in _LOUD:
                raise FloppyError(f"command {code:02X} (read-track/scan "
                                  "family) is [TBD]")
            if code not in _CMD_SHAPE:
                # invalid command: result phase = single ST0 80h [C]
                self._results = [0x80]
                self._state = "result"
                return
            self._code = code
            self._cmd = []
            if _CMD_SHAPE[code][0] == 0:
                self._code = None       # command complete: next byte is a new
                                        # command code, not a parameter (the M19
                                        # BIOS sends SPECIFY 03 right after the
                                        # reset SENSE_INTERRUPTs) [C]
                self._run(code, [])     # SENSE_INTERRUPT: no parameter bytes
            else:
                self._state = "command"
            return
        self._cmd.append(v)
        if len(self._cmd) >= _CMD_SHAPE[self._code][0]:
            params = self._cmd
            self._cmd = []
            code = self._code
            self._code = None
            self._run(code, params)
            if self._state == "command":
                self._state = "idle"   # command with no result/execution phase
                                        # releases CB [C datasheet]

    def _data_read(self):
        if not self._results:
            return 0x00            # reading with no result pending [S]
        b = self._results.pop(0)
        if not self._results:
            self._state = "idle"
        return b

    # ---------------- command execution ----------------

    def _run(self, code, params):
        if code == 0x03:           # SPECIFY
            self.specify_nd = bool(params[1] & 0x01)
            # ND (non-DMA) mode is not modelled: the PC BIOS never sets it.
            return
        if code == 0x08:           # SENSE INTERRUPT STATUS
            if self._irq_q:
                st0, pcn = self._irq_q.pop(0)
            else:
                st0, pcn = 0x80, 0  # no interrupt pending: invalid [S]
            self._results = [st0, pcn]
            self._state = "result"
            return
        if code == 0x07:           # RECALIBRATE (params: unit<<2 | hd? just unit)
            unit = params[0] & 0x03
            if unit >= len(self.drives):
                self._results = [0x80]
                self._state = "result"
                return
            self.pc[unit] = 0      # step to track 0 [S instant]
            self._raise_irq(0x20 | unit, 0)   # ST0: seek end | unit [C]
            return
        if code == 0x0F:           # SEEK
            unit = params[0] & 0x03
            ncyl = params[1] & 0xFF
            if unit >= len(self.drives):
                self._results = [0x80]
                self._state = "result"
                return
            self.pc[unit] = ncyl   # [S instant]
            self._raise_irq(0x20 | unit, ncyl)
            return
        if code == 0x04:           # SENSE DRIVE STATUS
            self._results = [0x20]  # two-sided bit; ready/track0 bits [S]
            self._state = "result"
            return
        if code == READ_ID:
            unit = params[0] & 0x03
            drive = self.drives[unit] if unit < len(self.drives) else None
            if drive is None or not drive.has_disk:
                st0, st1, st2 = 0x48, 0x00, 0x00   # not ready [S]
            else:
                st0, st1, st2 = 0x00, 0x00, 0x00
            self._results = [st0, st1, st2,
                            self.pc[unit], 0, 1, 2]   # C H R N [S: R=1 N=2]
            self._state = "result"
            return
        if code == READ_DATA:
            self._run_read(params)
            return
        if code == READ_DELETED:
            self._run_read(params, deleted=True)
            return
        if code in (WRITE_DATA, WRITE_DELETED):
            self._run_write(params)
            return
        if code == FORMAT:
            self._run_format(params)
            return
        raise FloppyError(f"unhandled command {code:02X}")

    def _run_read(self, p, deleted=False):
        """READ DATA: p = [unit|head, C, H, R, N, EOT, GPL, DTL]."""
        if self.specify_nd:
            raise FloppyError("non-DMA READ DATA is [TBD]")
        unit = p[0] & 0x03
        hdr_head = (p[0] >> 2) & 0x01
        c, h, r, n, eot = p[1], p[2], p[3], p[4], p[5]
        size = 128 << (n & 0x07) if n < 7 else 0xFF9   # DTL fallback [S]
        drive = self.drives[unit] if unit < len(self.drives) else None

        # Stream sectors R..EOT on head h at cylinder c [C multi-sector read]
        buf = bytearray()
        st1 = 0x00
        cur_r = r
        while True:
            data = drive.read_sector(c, h, cur_r) if drive else None
            if data is None:
                # sector not found: ND bit in ST1, abnormal termination [C]
                st1 |= 0x10
                st0 = 0x40 | (hdr_head << 2) | unit   # IC=01 AT [C]
                self._results = [st0, st1, 0x00, c, h, cur_r, n]
                self._state = "result"
                self._raise_irq(st0, c)   # execution-phase end raises IRQ6 [C]
                return
            if len(data) != size:
                # size mismatch vs N: read short [S] — treat as no data
                st1 |= 0x10
                st0 = 0x40 | (hdr_head << 2) | unit
                self._results = [st0, st1, 0x00, c, h, cur_r, n]
                self._state = "result"
                self._raise_irq(st0, c)
                return
            buf += data
            if cur_r >= eot:
                break
            cur_r += 1
        if len(buf) > 0x10000:
            raise FloppyError("read buffer overflow — EOT/GPL sanity")
        # Execution: DMA transfer to memory via channel 2 until TC [C].
        # The real chip streams byte-by-byte with DRQ2; the DMA's word
        # count (set by the BIOS to length-1) raises terminal count.
        self._read_buf = bytes(buf)
        self._read_pos = 0
        self._read_hdr = (unit, c, h, r, n)
        self._state = "execution"

    def _run_write(self, p):
        """WRITE DATA: p = [unit|head, C, H, R, N, EOT, GPL, DTL]."""
        if self.specify_nd:
            raise FloppyError("non-DMA WRITE DATA is [TBD]")
        unit = p[0] & 0x03
        head = (p[0] >> 2) & 0x01
        c, h, r, n, eot = p[1], p[2], p[3], p[4], p[5]
        size = 128 << (n & 0x07) if n < 7 else 0xFF9
        drive = self.drives[unit] if unit < len(self.drives) else None
        if drive is None or not drive.has_disk:
            self._results = [0x48 | unit, 0x00, 0x00, c, h, r, n]
            self._state = "result"
            self._raise_irq(self._results[0], c)
            return
        if drive.write_protect:
            st0 = 0x40 | (head << 2) | unit
            self._results = [st0, 0x02, 0x00, c, h, r, n]
            self._state = "result"
            self._raise_irq(st0, c)
            return
        self._write_buf = bytearray()
        self._write_hdr = (unit, c, h, r, n, eot, size)
        self._state = "execution"

    def write_byte(self, b):
        """One memory-sourced byte from the DMA during WRITE DATA."""
        if self._state == "execution" and self._write_hdr is not None:
            self._write_buf.append(b & 0xFF)

    def finish_write(self, tc):
        """Write the DMA-collected bytes to the sectors R..EOT."""
        if self._state != "execution" or self._write_hdr is None:
            return
        unit, c, h, r, n, eot, size = self._write_hdr
        drive = self.drives[unit] if unit < len(self.drives) else None
        st1 = 0x00
        last_r = r - 1
        pos = 0
        for sector in range(r, eot + 1):
            chunk = bytes(self._write_buf[pos:pos + size])
            if len(chunk) == 0:
                break                        # DMA ended before EOT (normal TC)
            if len(chunk) != size:
                st1 |= 0x10                  # partial final sector: ND
                break
            if drive is None or not drive.write_sector(c, h, sector, chunk):
                st1 |= 0x02                  # not writable
                break
            pos += size
            last_r = sector
        if last_r < r:
            st1 |= 0x10                      # nothing written
        st0 = (h << 2) | unit | (0x40 if st1 else 0x00)
        self._results = [st0, st1, 0x00, c, h, last_r if last_r >= r else r, n]
        self._state = "result"
        self._write_buf = bytearray()
        self._write_hdr = None
        self._raise_irq(st0, c)

    def _run_format(self, p):
        """FORMAT TRACK: p = [unit|head, N, SC, GPL, D]."""
        unit = p[0] & 0x03
        head = (p[0] >> 2) & 0x01
        n = p[1] & 0x07
        sectors = p[2] & 0xFF
        fill = p[4] & 0xFF
        size = 128 << n
        c = self.pc[unit] if unit < len(self.pc) else 0
        drive = self.drives[unit] if unit < len(self.drives) else None
        if drive is None or not drive.has_disk:
            self._results = [0x48 | unit, 0x00, 0x00, c, head, sectors, n]
            self._state = "result"
            self._raise_irq(self._results[0], c)
            return
        ok = drive.format_track(c, head, sectors, size, fill)
        st1 = 0x00 if ok else 0x02
        st0 = (head << 2) | unit | (0x40 if st1 else 0x00)
        self._results = [st0, st1, 0x00, c, head, sectors, n]
        self._state = "result"
        self._raise_irq(st0, c)

    # ---------------- execution phase ----------------

    def exec_byte(self):
        """Stream one byte to the DMA; called by the DMA on DRQ2 service.
        Returns the byte, or None at end-of-data (the DMA then stops)."""
        if self._state != "execution":
            return None
        if self._read_pos >= len(self._read_buf):
            return None
        b = self._read_buf[self._read_pos]
        self._read_pos += 1
        return b

    @property
    def executing(self):
        """True while a READ/WRITE DATA command is streaming through DMA."""
        return self._state == "execution"

    def finish_read(self, tc):
        """End of execution phase (DMA terminal count or EOT). Result bytes
        are built from where the stream actually stopped [C]."""
        if self._state != "execution":
            return
        unit, c, h, r, n = self._read_hdr
        # next sector after the last one transferred
        done = self._read_pos
        last_r = r + max(0, (done // (128 << n)) - 1) if done else r - 1
        if not tc:
            # DMA stopped without terminal count — should not happen in
            # a well-set BIOS transfer; record honestly [S]
            pass
        st0 = (h << 2) | unit      # IC=00 normal termination + unit [C]
        st1 = 0x00
        st2 = 0x00
        self._results = [st0, st1, st2, c, h, (last_r & 0xFF) if done else r, n]
        self._state = "result"
        self._read_buf = b""
        self._read_hdr = None
        self._raise_irq(st0, c)    # end of execution phase raises IRQ6 [C]
                                   # (the M19 BIOS waits on the INT 0Eh flag
                                   # 0x40:0x3E bit7 at F000:EF8D before its
                                   # result-phase read loop F000:EE03)

    # ---------------- ports ----------------

    def port_read(self, port):
        if port == 0x3F4:
            return self._msr()
        if port == 0x3F5:
            return self._data_read()
        return 0xFF               # 3F0/3F1/3F6/3F7: open bus [S]

    def port_write(self, port, v):
        v &= 0xFF
        if port == 0x3F2:
            self._write_dor(v)
        elif port == 0x3F5:
            self._data_write(v)
        # 3F4 read-only; others not wired [S]
