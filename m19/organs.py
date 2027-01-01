# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Minimal documented organs for the M19 build (M5.1a). All [S]-stub level:
present enough behaviour to run conformance programs, no full hardware
modelling yet. See design-spec.md honest non-goals."""

from collections import deque

# 8259A PIC: the M19 mainboard carries an AMD P8259A [C, Wikipedia photo].


class PIC8259:
    """Edge: IRQ0..7, fixed priority (0 highest), IRR/IMR, ISR set on ack. [C]
    PC/XT doctrine: ICW2 maps IRQ n to vector 08h+n."""

    def __init__(self):
        self.imr = 0
        self.irr = 0
        self.isr = 0
        self.icw2 = 0x08  # PC doctrine default [C]
        self._icw_next = 0      # 0 = command mode; 2/3/4 = ICW2/3/4 expected [C]
        self._icw3_needed = False
        self._icw4_needed = False

    def raise_irq(self, n):
        self.irr |= 1 << n

    def highest(self):
        """Highest-priority pending IRQ (0-7) or None. O(1) bit mask."""
        m = self.irr & ~self.isr & ~self.imr & 0xFF
        return (m & -m).bit_length() - 1 if m else None

    def ack(self):
        n = self.highest()
        if n is None:
            return None
        self.irr &= ~(1 << n)
        self.isr |= 1 << n
        return self.icw2 + n

    def eoi(self):
        # non-specific EOI: clear highest ISR bit [C]
        for n in range(8):
            if self.isr & (1 << n):
                self.isr &= ~(1 << n)
                break

    def port_read(self, port):
        if port in (0x20,):
            return self.irr & ~self.imr & 0xFF
        if port == 0x21:
            return self.imr
        return 0

    def port_write(self, port, v):
        v &= 0xFF
        if port == 0x20:
            if v & 0x10:  # ICW1: start init sequence [C 8259A datasheet]
                self._icw_next = 2
                self._icw3_needed = not (v & 0x02)   # SNGL=0 -> ICW3 follows
                self._icw4_needed = bool(v & 0x01)   # IC4=1 -> ICW4 follows
                self.imr = self.irr = self.isr = 0
                return
            if v & 0x20:  # non-specific EOI (OCW2) [C]
                self.eoi()
            return
        if port == 0x21:
            if self._icw_next == 2:      # ICW2: vector base [C]
                self.icw2 = v
                self._icw_next = 3 if self._icw3_needed else (4 if self._icw4_needed else 0)
                return
            if self._icw_next == 3:      # ICW3: cascade/slave mask [C]
                self._icw_next = 4 if self._icw4_needed else 0
                return
            if self._icw_next == 4:      # ICW4: mode [C]
                self._icw_next = 0
                return
            self.imr = v                 # OCW1 in command mode [C]


# 8253-5 PIT — full three-channel down-counter model (M5.1b1 step D).
#
# Rewritten after the real BIOS POST taught us the M19 wiring, by decoding
# the "DMA Timer" test at ROM F000:E1A9 [C, from the dump]:
#   - the test programs CH1 mode 2 count 256, then latches+reads the
#     counter in a loop, ANDing every observed value into BX until BX=0 —
#     it verifies the counter free-runs through different values;
#   - on success the SAME routine reprograms CH1 mode 2 count 18 (12h) —
#     the RAM-refresh period. So on the M19: REFRESH = PIT CH1 -> DRQ0 ->
#     DMA ch0 auto-init, NOT IBM XT's ch0 wiring. [C from ROM code]
#   - ch0 stays the system timer -> IRQ0, ch2 the speaker. [S]


class PITError(Exception):
    pass


class PIT8253:
    """Intel 8253-5 timer. Semantics [C datasheet]: control word
    SC/RW/MODE/BCD; latch-on-read command (RW=00); LSB-only / MSB-only /
    both access sequences with byte flip-flops; count 0 = 65536; modes 0
    (interrupt on terminal count), 2 (rate generator), 3 (square wave),
    4 (software strobe). Hardware-triggered modes 1/5 raise loudly [TBD].

    [S] timing: one tick(n) decrements by n (mode 3 by 2n); the machine
    feeds 1 tick per 4 CPU steps (4.77/1.19 MHz) — rate approximation,
    not cycle-accurate. Gate pins assumed high. BCD not implemented
    (binary mode only — the BIOS never programs BCD).
    """

    def __init__(self, pic):
        self.pic = pic
        self.cnt = [0, 0, 0]          # counting element
        self.cr = [0, 0, 0]           # mode-register count (reload value)
        self.mode = [0, 0, 0]
        self.rw = [0, 0, 0]           # 1=lo, 2=hi, 3=both
        self.armed = [False, False, False]
        self.out = [False, False, False]
        self._latch = [None, None, None]   # latched count (or None)
        self._r_ff = [False, False, False]
        self._w_ff = [False, False, False]
        # refresh hook: called on every ch1 reload (DRQ0 pulse) [C M19]
        self.refresh_pulse = None

    # ---------------- programming ----------------

    def port_write(self, port, v):
        v &= 0xFF
        if 0x40 <= port <= 0x42:
            ch = port - 0x40
            if self.rw[ch] == 3:
                if not self._w_ff[ch]:
                    self.cr[ch] = (self.cr[ch] & 0xFF00) | v
                    self._w_ff[ch] = True
                    return
                self.cr[ch] = (self.cr[ch] & 0x00FF) | (v << 8)
                self._w_ff[ch] = False
            elif self.rw[ch] == 1:      # LSB only (MSB zeroed) [C datasheet]
                self.cr[ch] = v
            elif self.rw[ch] == 2:      # MSB only
                self.cr[ch] = (self.cr[ch] & 0x00FF) | (v << 8)
            else:
                return                  # no access mode programmed [S]
            self._arm(ch)
            return
        if port == 0x43:
            sc = (v >> 6) & 3
            rw = (v >> 4) & 3     # RL field = bits 5-4 [C datasheet]
            if sc == 3:
                return                   # illegal on the 8253 [C]
            if rw == 0:
                self._latch[sc] = self.cnt[sc]     # counter latch [C]
                self._r_ff[sc] = False
                return
            mode = (v >> 1) & 7
            if mode in (1, 5):
                raise PITError(f"hardware-triggered mode {mode} is [TBD]")
            if mode in (6, 7):
                mode -= 4   # 8253 silicon aliases modes 6/7 to 2/3 [C datasheet]
            self.mode[sc] = mode
            self.rw[sc] = rw
            self._w_ff[sc] = False
            self._r_ff[sc] = False
            self.armed[sc] = False       # disarmed until a count is written
            # OUT initial states after control-word write [C datasheet]
            self.out[sc] = mode in (2, 3)
            return

    def _arm(self, ch):
        self.armed[ch] = True
        self._latch[ch] = None
        eff = self._reload_eff(ch)
        self.cnt[ch] = eff
        if self.mode[ch] == 0:
            self.out[ch] = False

    def _reload_eff(self, ch):
        return 65536 if self.cr[ch] == 0 else self.cr[ch]

    def port_read(self, port):
        if 0x40 <= port <= 0x42:
            ch = port - 0x40
            val = self.cnt[ch] if self._latch[ch] is None else self._latch[ch]
            if self.rw[ch] == 1:
                self._latch[ch] = None
                return val & 0xFF
            if self.rw[ch] == 2:
                self._latch[ch] = None
                return (val >> 8) & 0xFF
            if self.rw[ch] == 3:
                if not self._r_ff[ch]:
                    self._r_ff[ch] = True
                    return val & 0xFF
                self._r_ff[ch] = False
                self._latch[ch] = None     # hi read releases the latch [C]
                return (val >> 8) & 0xFF
            return val & 0xFF

    # ---------------- counting ----------------

    def tick(self, ticks):
        armed = self.armed
        modes = self.mode
        cnts = self.cnt
        outs = self.out
        crs = self.cr
        for ch in (0, 1, 2):
            if not armed[ch]:
                continue
            mode = modes[ch]
            if mode == 0:
                c = cnts[ch]
                if c:
                    c = c - ticks
                    if c < 0:
                        c = 0
                    cnts[ch] = c
                    if c == 0:
                        outs[ch] = True
                        if ch == 0:
                            self.pic.raise_irq(0)   # IRQ0 on TC [C PC]
                continue
            if mode == 2 or mode == 3:
                c = cnts[ch] - (2 * ticks if mode == 3 else ticks)
                if c <= 0:
                    eff = crs[ch] or 65536
                    while c <= 0:
                        c += eff
                        if mode == 2:
                            outs[ch] = False        # one-clock low pulse [S]
                            outs[ch] = True
                        else:
                            outs[ch] = not outs[ch]
                        if ch == 0:
                            self.pic.raise_irq(0)   # timer tick [C PC]
                        if ch == 1 and self.refresh_pulse:
                            self.refresh_pulse()     # DRQ0: refresh [C M19]
                cnts[ch] = c
                continue
            if mode == 4:
                c = cnts[ch]
                if c:
                    c = c - ticks
                    if c < 0:
                        c = 0
                    cnts[ch] = c
                    if c == 0:
                        outs[ch] = True          # strobe [S]
                        if ch == 0:
                            self.pic.raise_irq(0)
                continue


class Keyboard:
    """M19 keyboard: BOTH the 8255 PPI port-60h scan-code FIFO (POST reads
    IN 0x60 at ROM 0x17BB) and a serial link through the 8250 UART at
    0x3F8 ([C] from BIOS decode: INT 14h AH=2 reads keys from COM1; POST
    ROM 0x17C2-0x17F8 expects the keyboard's 0x2A handshake byte).
    press() injects a key into both channels; the keyboard answers
    every host-to-keyboard byte (THR write) with 0x2A, announces 0x2A at
    power-up, and re-announces 0x2A when the host initializes the serial
    line (LCR write with DLAB=1, the start of every INT 14h AH=0 init)
    [C BIOS trace, step-d3-notes.md]. IRQ1 is raised only when a scancode
    lands in the PPI port-0x60 fifo (press(), or the port-0x61 reset pulse):
    the serial 0x2A handshake bytes must NOT raise IRQ1 [C F3f: a spurious
    IRQ1 made BIOS INT 09 (F000:E990) read an empty port 0x60 as 0x00 and
    enqueue phantom 0x0000 keys; the M19 CON driver (0070:09C2) maps a null
    key to 0x03 = Ctrl-C, so DOS's break-check aborted the boot]."""

    HANDSHAKE = 0x2A
    DEFAULT_KEY_SPACING = 3000      # CPU ticks between queued bytes [S]

    def __init__(self, uart=None, pic=None):
        self.fifo = []
        self.uart = uart
        self.pic = pic
        self.p61 = 0            # last PPI port-B (0x61) value
        self.bat_ok = 0xAA      # self-test (BAT) result byte [C]
        self.key_queue = deque()  # paced multi-byte sequences (shift/key/break)
        self.key_spacing = self.DEFAULT_KEY_SPACING
        self._key_ticks = 0
        # The 8255 port-A scancode is a LATCH: during one IRQ1 service
        # GW-BASIC's INT 09 handler reads 0x60, then chains to DOS's
        # wrapper -> BIOS INT 09, and all three must see the same make
        # code [C, traced: 0E3D:5FB0 -> 0070:02A5 -> F000:E987]. A FIFO
        # that pops on every read gave the BIOS 0xFF, so the BDA buffer
        # stayed empty and GW-BASIC never saw a key.
        self.latch = None       # current scancode held while IRQ1 is in service

    def enqueue(self, codes, spacing=None):
        """Queue scancodes to be delivered one at a time by pump()."""
        if spacing is not None:
            self.key_spacing = spacing
        if not self.key_queue:
            self._key_ticks = self.key_spacing
        self.key_queue.extend(codes)

    def pump(self):
        """Deliver at most one queued byte every key_spacing ticks. [S]"""
        if not self.key_queue:
            return
        self._key_ticks += 1
        if self._key_ticks < self.key_spacing:
            return
        self._key_ticks = 0
        self.press(self.key_queue.popleft())

    def _deliver(self, b):
        """A byte arrives from the keyboard on the serial line: UART rx
        only — it does not assert PIC IRQ1 [C F3f, see class docstring]."""
        if self.uart is not None:
            self.uart.rx_byte(b & 0xFF)

    def press(self, scancode):
        self.fifo.append(scancode & 0xFF)
        self._deliver(scancode)
        if self.pic is not None:
            self.pic.raise_irq(1)

    def self_test_done(self):
        """Keyboard power-up self-test result: announces 0x2A on the
        serial line ([C] POST waits for 0x2A via INT 14h AH=2)."""
        self._deliver(self.HANDSHAKE)

    def on_serial_tx(self, v):
        """Host sent a byte to the keyboard; it replies with the 0x2A
        handshake ([C] ROM 0x17E1-0x17F6 expects 0x2A/0x67 back)."""
        self._deliver(self.HANDSHAKE)

    def on_line_init(self):
        """Host initialized the serial line (LCR written with DLAB=1): the
        keyboard re-announces its 0x2A self-test byte. Without this, the
        second POST keyboard round parks in the INT 14h AH=2 RX poll at
        F000:E8CC forever [C, step-d2/d3 notes]."""
        self._deliver(self.HANDSHAKE)

    def port_read(self, port):
        if port == 0x60:
            # The keyboard holds the make code on port A while its IRQ1 is
            # being serviced, so GW-BASIC's INT 09, the DOS wrapper and the
            # BIOS INT 09 all read the same byte. Outside interrupt service
            # a read drains the next queued byte, and an empty queue reads
            # 0xFF (idle lines) [C F3f: BIOS INT 09 treats 0xFF as "nothing"
            # (F000:E9BA -> EOI only, no buffer write)].
            if self.pic is not None and (self.pic.isr & 0x02):
                if self.latch is None and self.fifo:
                    self.latch = self.fifo.pop(0)
                return self.latch if self.latch is not None else 0xFF
            self.latch = None
            return self.fifo.pop(0) if self.fifo else 0xFF
        if port == 0x61:
            return self.p61
        if port == 0x62:
            # FE2010 switch register: 8255 port-C emulation + emulated DIP
            # switch [C fe2010 notes]. Bit 1 is the 80/40-column select the
            # BIOS tests at F000:E0AB right after setting mode 3 (3D8=0x29):
            # bit1 clear -> it rewrites 3D8=0x28 (mode 1, 40 cols); bit1 set
            # -> it keeps mode 3 (80 cols). The M19 boots 80x25, so the DIP
            # reads 0x02. Bits 6/7 (I/O check / parity error) read clear.
            return 0x02
        return 0

    def port_write(self, port, v):
        if port != 0x61:
            return
        prev = self.p61
        self.p61 = v & 0xFF
        # PPI port B bits 6+7 gate the keyboard clock/data lines. A reset
        # pulse (both lines driven, then both released) makes the keyboard
        # run its self-test and deliver 0xAA then 0x00 on port 0x60 with
        # IRQ1 [C ROM F000:E2C6-E333: pulse 0x61, wait IRR bit 1, IN 0x60
        # must read 0xAA (F000:E2A3), the later IN 0x60 must read 0x00
        # (F000:E314)]. A bare acknowledge pulse (bit 7 only) must not
        # retrigger it; it releases the scancode latch instead.
        if (prev & 0xC0) == 0xC0 and (self.p61 & 0xC0) == 0:
            self.latch = None
            self.fifo[:] = [self.bat_ok, 0x00]
            if self.pic is not None:
                self.pic.raise_irq(1)
        elif (prev & 0x80) and not (self.p61 & 0x80):
            self.latch = None          # handler acknowledged the scancode


# 8250 UART — the M19 keyboard lives on COM1 (0x3F8) [C from BIOS decode]:
# INT 16h keys arrive via RBR; POST handshakes the keyboard with 0x2A
# through INT 14h. Register semantics [C NS8250/INS8250 datasheet, PC/XT
# doctrine]: RBR/THR at +0, IER +1, IIR +2 (read), LCR +3 (DLAB bit 7),
# MCR +4, LSR +5, MSR +6, SCR +7; divisor latch visible at +0/+1 when
# DLAB=1. LSR: THRE|TEMT idle 0x60, DR (bit 0) while receive data waits.


class UART8250:
    """8250 asynchronous serial interface at a fixed base port."""

    def __init__(self):
        self.lcr = 0x00
        self.ier = 0x00
        self.mcr = 0x00
        self.scr = 0x00
        self.dll = 0x00
        self.dlm = 0x00
        self.rx = []          # receive FIFO (ours: unbounded [S])
        self.last_rx = 0x00   # RBR keeps the last byte after empty [C-ish]
        self.tx_cb = None     # set by machine: called with each THR byte
        self.line_init_cb = None  # set by machine: called on LCR DLAB=1 write

    def rx_byte(self, b):
        self.rx.append(b & 0xFF)

    def _lsr(self):
        lsr = 0x60           # THRE | TEMT: transmitter always ready [S]
        if self.rx:
            lsr |= 0x01       # DR: data ready
        return lsr

    def port_read(self, port):
        r = port & 7
        if self.lcr & 0x80:   # DLAB set: divisor latch at +0/+1
            if r == 0:
                return self.dll
            if r == 1:
                return self.dlm
        if r == 0:            # RBR
            if self.rx:
                self.last_rx = self.rx.pop(0)
            return self.last_rx
        if r == 1:
            return self.ier
        if r == 2:            # IIR: no interrupt pending [S]
            return 0x01
        if r == 3:
            return self.lcr
        if r == 4:
            return self.mcr
        if r == 5:
            return self._lsr()
        if r == 6:
            # MSR: keyboard asserts DCD/RI/DSR/CTS, no deltas [S]
            return 0xF0
        if r == 7:
            return self.scr
        return 0xFF

    def port_write(self, port, v):
        v &= 0xFF
        r = port & 7
        if self.lcr & 0x80:
            if r == 0:
                self.dll = v
                return
            if r == 1:
                self.dlm = v
                return
        if r == 0:            # THR
            if self.tx_cb is not None:
                self.tx_cb(v)
        elif r == 1:
            self.ier = v
        elif r == 2:
            pass              # FCR is 16550-only; 8250 ignores it [C]
        elif r == 3:
            self.lcr = v
            if (v & 0x80) and self.line_init_cb is not None:
                self.line_init_cb()   # line (re)init: keyboard announces 0x2A
        elif r == 4:
            self.mcr = v
        elif r == 7:
            self.scr = v
