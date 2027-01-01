# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Intel 8237 DMA controller model — M19 M5.1b1, for the FDC DRQ2 path.

PC/XT doctrine [C]: channels 0-3 (byte transfers on the XT's 8088), FDC on
channel 2, channel 0 = RAM refresh (not modelled here), channel 1 =
overlay/unused, channel 3 = HDD. Page registers: ch1 -> port 83h, ch2 ->
81h, ch3 -> 82h.

Register map [C 8237 datasheet]:
  00-07  base/current address (lo/hi via byte flip-flop) then
         base/current word count, channels 0-3 interleaved
  08      write: command reg; read: status reg (bits 3-0 = TC per channel)
  09      request reg (unused here)
  0A      single-channel mask (bits 1-0 channel, bit 2 = set mask)
  0B      mode reg (bits 7-6 mode, 5 decr, 4 auto-init, 3 read, 2-1-0 ch)
  0C      reset byte flip-flop
  0D      master clear (reset)
  0E      clear all masks
  0F      write all masks (bits 3-0)

The transfer model is honest-simplified [S]: the FDC streams one byte per
exec_byte() call and the DMA writes each at (page<<16)|address, counting
down; when the count wraps past zero the channel's TC status bit latches
and the FDC's read terminates. Demand-mode DRQ/DACK handshaking is
collapsed into the pump() loop — timing-accurate DMA is not on the boot
path.
"""

PAGE_PORTS = {0x81: 2, 0x82: 3, 0x83: 1}   # port -> channel [C XT]


class DMA8237:
    def __init__(self, mem):
        self.mem = mem
        self.addr = [0, 0, 0, 0]        # current address
        self.base_addr = [0, 0, 0, 0]
        self.count = [0, 0, 0, 0]       # current count (bytes remaining-1)
        self.base_count = [0, 0, 0, 0]
        self.page = [0, 0, 0, 0]        # 64K page (A16-A19... +A20 off) [S]
        self.mask = [True, True, True, True]
        self.mode = [0, 0, 0, 0]
        self.ff = False                 # byte flip-flop
        self.cmd = 0
        self.status = 0                 # bits 3-0: TC'd per channel
        self.temp = 0                   # temporary register (read at 0x0D; cleared by master clear)
        self.fdc = None                 # attached FloppyController (ch2)
        self._tc = [False, False, False, False]

    # ---------------- registers ----------------

    def port_read(self, port):
        if 0x00 <= port <= 0x07:
            ch = port >> 1
            if port & 1:                # current count
                return self.count[ch] & 0xFF if not self.ff else (self.count[ch] >> 8) & 0xFF
            return self.addr[ch] & 0xFF if not self.ff else (self.addr[ch] >> 8) & 0xFF
        if port == 0x08:
            return self.status & 0xFF
        if port == 0x0D:               # read temporary register (Intel 8237)
            return self.temp & 0xFF
        return 0xFF

    def port_write(self, port, v):
        v &= 0xFF
        if 0x00 <= port <= 0x07:
            ch = port >> 1
            if self.ff:
                hi = v
                if port & 1:
                    self.count[ch] = (self.count[ch] & 0x00FF) | (hi << 8)
                    self.base_count[ch] = self.count[ch]
                else:
                    self.addr[ch] = (self.addr[ch] & 0x00FF) | (hi << 8)
                    self.base_addr[ch] = self.addr[ch]
            else:
                if port & 1:
                    self.count[ch] = (self.count[ch] & 0xFF00) | v
                    self.base_count[ch] = self.count[ch]
                else:
                    self.addr[ch] = (self.addr[ch] & 0xFF00) | v
                    self.base_addr[ch] = self.addr[ch]
            self.ff = not self.ff
            return
        if port == 0x08:
            self.cmd = v
        elif port == 0x0A:              # single mask
            ch = v & 0x03
            self.mask[ch] = bool(v & 0x04)
        elif port == 0x0B:              # mode
            ch = v & 0x03
            self.mode[ch] = v
        elif port == 0x0C:              # reset flip-flop
            self.ff = False
        elif port == 0x0D:              # master clear
            self.ff = False
            self.mask = [True, True, True, True]
            self.status = 0
            self.temp = 0
        elif port == 0x0E:              # clear masks
            self.mask = [False, False, False, False]
        elif port == 0x0F:              # all masks
            self.mask = [bool(v & (1 << i)) for i in range(4)]
        elif port in PAGE_PORTS:
            self.page[PAGE_PORTS[port]] = v & 0x0F   # 1 MB space [S]

    # ---------------- transfer path ----------------

    def write_byte(self, ch, b):
        """Write one I/O-sourced byte to memory at the channel address.
        Returns True if this transfer raised terminal count."""
        self._tc[ch] = False
        phys = ((self.page[ch] & 0x0F) << 16) | self.addr[ch]
        self.mem.pwrite8(phys, b & 0xFF)
        self.addr[ch] = (self.addr[ch] + 1) & 0xFFFF
        cnt = (self.count[ch] - 1) & 0xFFFF
        self.count[ch] = cnt
        if cnt == 0xFFFF:               # wrapped: terminal count [C]
            self.status |= 1 << ch
            self._tc[ch] = True
            if self.mode[ch] & 0x10:    # auto-init reloads address too [C]
                self.addr[ch] = self.base_addr[ch]
                self.count[ch] = self.base_count[ch]
            else:
                self.count[ch] = self.base_count[ch]
            return True
        return False

    def read_byte(self, ch):
        """Read one memory-sourced byte for a memory->I/O transfer.
        Returns (byte, terminal_count)."""
        self._tc[ch] = False
        phys = ((self.page[ch] & 0x0F) << 16) | self.addr[ch]
        b = self.mem.pread8(phys)
        self.addr[ch] = (self.addr[ch] + 1) & 0xFFFF
        cnt = (self.count[ch] - 1) & 0xFFFF
        self.count[ch] = cnt
        if cnt == 0xFFFF:               # wrapped: terminal count [C]
            self.status |= 1 << ch
            self._tc[ch] = True
            if self.mode[ch] & 0x10:    # auto-init reloads address too [C]
                self.addr[ch] = self.base_addr[ch]
                self.count[ch] = self.base_count[ch]
            else:
                self.count[ch] = self.base_count[ch]
            return b, True
        return b, False

    def tc_latched(self, ch):
        return bool(self.status & (1 << ch))

    def clear_tc(self, ch):
        self.status &= ~(1 << ch)

    # ---------------- refresh path (ch0 / DRQ0) ----------------

    def refresh_pulse(self):
        """One DRQ0 refresh request: fake-transfer one byte on channel 0
        (the XT refresh is a dummy read; memory need not change), stepping
        the address and count. On TC, auto-init reloads both from base
        (mode bit 4); single-shot channels just latch TC. [C 8237/XT]"""
        if self.cmd & 0x04:             # controller disabled
            return
        if self.mask[0]:
            return
        self.addr[0] = (self.addr[0] + 1) & 0xFFFF
        cnt = (self.count[0] - 1) & 0xFFFF
        self.count[0] = cnt
        if cnt == 0xFFFF:               # wrapped: terminal count
            self.status |= 1            # ch0 TC status bit [C]
            self._tc[0] = True
            if self.mode[0] & 0x10:     # auto-init: reload address+count
                self.addr[0] = self.base_addr[0]
                self.count[0] = self.base_count[0]
            else:
                self.count[0] = self.base_count[0]
                self.mask[0] = True     # single-shot: mask on TC [C]

    # ---------------- pump ----------------

    def pump(self):
        """Service the FDC channel-2 demand until the data ends or TC latches.
        [S collapsed]"""
        if self.fdc is None:
            return
        # 8237 transfer type bits 3-2 [C]: 01 = "write" = I/O -> memory
        # (floppy reads); 10 = "read" = memory -> I/O (floppy writes).
        if self.mask[2]:
            return
        mode = self.mode[2] & 0x0C
        if mode == 0x00:
            # 8237 verify transfer: the FDC stream is consumed to generate
            # TC but memory is not written (DOS FORMAT's post-format verify
            # programs mode 0x42) [C 8237 transfer types].
            while True:
                b = self.fdc.exec_byte()
                if b is None:
                    self.fdc.finish_read(tc=False)
                    return
                _b, tc = self.read_byte(2)
                if tc:
                    self.fdc.finish_read(tc=True)
                    return
        elif mode == 0x04:
            while True:
                b = self.fdc.exec_byte()
                if b is None:
                    self.fdc.finish_read(tc=False)
                    return
                tc = self.write_byte(2, b)
                if tc:
                    self.fdc.finish_read(tc=True)
                    return
        elif mode == 0x08:
            while True:
                b, tc = self.read_byte(2)
                self.fdc.write_byte(b)
                if tc:
                    self.fdc.finish_write(tc=True)
                    return
