# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""M5.1b2 regression tests — bugs found by the real M19 BIOS POST.

Each test cites the BIOS evidence that exposed it:
- The DMA Timer rate test (ROM 0x21B0-0x221F, executes at FD1Bx-FE21x)
  computes latch deltas with `2B D9` SUB BX,CX. Our core computed
  rm-reg instead of reg-rm, so BX=0xFFE7-CX=0xFFDF gave 0xFFF8 instead
  of 0x0008 — POST printed "DMA Timer Fail:82" [C, real-BIOS decode].
- The DMA Control test (ROM 0x135E-0x137D) does OUT 0Dh (master clear)
  then IN AL,0Dh and requires 0: on the Intel 8237, reading port 0Dh
  returns the temporary register, which master clear resets [C datasheet;
  BIOS `E4 0D / 0A C0 / 75 72` requires zero].
Run from m-19/: python3 -m unittest discover -s tests -v
"""
import base64
import os
import unittest
from m19 import M19, imd
from m19.dma import DMA8237

ROM_DIR = os.path.join(os.path.dirname(__file__), os.pardir, 'roms')
BIOS_B64 = os.path.join(ROM_DIR, 'bios-27128.bin.b64')
CHARGEN_B64 = os.path.join(ROM_DIR, 'pcf3-2764.bin.b64')
DISK_B64 = os.path.join(os.path.dirname(__file__), os.pardir, 'disks', 'M19GTK.IMD.b64')


def _decode(path):
    with open(path, 'r') as f:
        return base64.b64decode(f.read())


class TestSubOperandOrder(unittest.TestCase):
    """0x2A/0x2B SUB reg,r/m computed r/m-reg (operands swapped) [C BIOS bug]."""

    def _run(self, code, **regs):
        m = M19()
        m.load(0x0100, 0x0000, code, **regs)
        m.run(64)
        return m.cpu

    def test_sub_bx_cx_reg_rm(self):
        # 2B D9: SUB BX,CX with BX=0xFFE7, CX=0xFFDF -> 0x0008, CF=0.
        # Exact BIOS vector: real-BIOS rate-delta computation.
        c = self._run(bytes([0xBB, 0xE7, 0xFF, 0xB9, 0xDF, 0xFF, 0x2B, 0xD9, 0xF4]),
                      AX=0x0000)
        self.assertEqual(c.r["BX"], 0x0008)
        self.assertEqual(c.getf(0), 0)  # no borrow

    def test_sub_bx_cx_borrow(self):
        # 2B D9 with BX=0x0100, CX=0x01FF -> 0xFF01, CF=1.
        c = self._run(bytes([0xBB, 0x00, 0x01, 0xB9, 0xFF, 0x01, 0x2B, 0xD9, 0xF4]))
        self.assertEqual(c.r["BX"], 0xFF01)
        self.assertEqual(c.getf(0), 1)

    def test_sub_rm_reg_unchanged_direction(self):
        # 28 CB: SUB BX,CX (r/m <- reg - rm... no: r/m <- r/m - reg):
        # 28 CB means SUB BX,CX with BX as rm: BX = BX - CX (unchanged from before).
        c = self._run(bytes([0xBB, 0xFF, 0x00, 0xB9, 0x0F, 0x00, 0x28, 0xCB, 0xF4]))
        self.assertEqual(c.r["BX"], 0x00F0)

    def test_cmp_reg_rm_flags_only(self):
        # 3B C3: CMP AX,BX with AX=0x1234, BX=0x0F0F -> result not stored,
        # CF=0 ZF=0 SF=0 (1234-0F0F = 0325).
        c = self._run(bytes([0xB8, 0x34, 0x12, 0xBB, 0x0F, 0x0F, 0x3B, 0xC3, 0xF4]))
        self.assertEqual(c.r["AX"], 0x1234)  # CMP must not write AX
        self.assertEqual(c.r["BX"], 0x0F0F)
        self.assertEqual(c.getf(0), 0)
        self.assertEqual(c.getf(6), 0)

    def test_cmp_reg_rm_borrow(self):
        # 3B C3 with AX=0, BX=1 -> CF=1 (0 < 1 unsigned), SF=1.
        c = self._run(bytes([0xB8, 0x00, 0x00, 0xBB, 0x01, 0x00, 0x3B, 0xC3, 0xF4]))
        self.assertEqual(c.getf(0), 1)
        self.assertEqual(c.getf(7), 1)

    def test_sbb_reg_rm_borrow_chain(self):
        # 1B C3: SBB AX,BX with AX=5, BX=3, CF=1 -> 5-3-1 = 1.
        c = self._run(bytes([0xB8, 0x05, 0x00, 0xBB, 0x03, 0x00, 0xF9, 0x1B, 0xC3, 0xF4]))
        self.assertEqual(c.r["AX"], 0x0001)


class TestDMA8237TempRegister(unittest.TestCase):
    """BIOS DMA Control test: IN AL,0Dh must return 0 after master clear [C]."""

    def _dma(self):
        d = DMA8237(None)
        return d

    def test_master_clear_resets_temp(self):
        d = self._dma()
        d.temp = 0xA5
        d.port_write(0x0D, 0x00)          # master clear
        self.assertEqual(d.port_read(0x0D), 0x00)

    def test_temp_readable_at_0x0d(self):
        d = self._dma()
        d.temp = 0x5A
        self.assertEqual(d.port_read(0x0D), 0x5A)

    def test_status_still_at_0x08(self):
        d = self._dma()
        self.assertEqual(d.port_read(0x08), 0x00)


class TestTrapFlag(unittest.TestCase):
    """8086 single-step trap: TF set -> INT 1 after the next instruction [C].

    M19 BIOS "Interrupts" POST test is entered through this trap: the
    div-zero handler at ROM 0x1426 does PUSH BX; POPF with BX=0x0900
    (TF|OF), and the following JMP is intercepted by the INT 1 trap
    (ROM 0x1422-0x1436 cascade decoded from the BIOS ROM).
    """

    def test_tf_traps_to_vector_1(self):
        # vector 1 -> HLT at 0000:0200; POPF sets TF, next instruction
        # executes, then INT 1 must fire (trap lands, not the fall-through).
        m = M19()
        m.mem.set_ivt(1, 0x0200, 0x0000)
        m.load(0x0000, 0x0200, bytes([0xF4]))               # HLT
        m.load(0x0100, 0x0000, bytes([
            0xB8, 0x00, 0x01,   # MOV AX, 0x0100 (TF|reserved bits)
            0x50,               # PUSH AX
            0x9D,               # POPF        -> TF set
            0xB0, 0x01,         # MOV AL, 1   (executes, no trap yet)
            0xF4,               # HLT (never reached via fall-through)
        ]))
        m.run(200)
        c = m.cpu
        self.assertTrue(c.halted)                # trapped into the vector
        self.assertEqual(c.sreg["CS"], 0x0000)
        self.assertEqual(c.ip, 0x0201)            # past the handler HLT
        self.assertEqual(c.getf(8), 0)           # TF cleared in handler [C]

    def test_popf_delay_no_trap_after_setting_tf(self):
        # The POPF that sets TF must not itself trap (one-instruction
        # delay): vector 1 points at HLT; if POPF trapped immediately
        # we would halt before executing the MOV AL.
        m = M19()
        m.mem.set_ivt(1, 0x0200, 0x0000)
        m.load(0x0000, 0x0200, bytes([0xF4]))
        m.load(0x0100, 0x0000, bytes([
            0xB8, 0x00, 0x01, 0x50, 0x9D, 0xB0, 0x02, 0xF4]))
        m.run(200)
        c = m.cpu
        self.assertTrue(c.halted)
        self.assertEqual(c.get8("AL"), 0x02)     # MOV AL,2 ran before trap

    def test_iret_clearing_tf_stops_trap_loop(self):
        # A trap handler that masks TF in the stacked flags before IRET
        # stops the trap loop (standard 8086 single-step handler idiom):
        # IRET alone would restore TF=1 from the trap frame and re-trap.
        m = M19()
        m.mem.set_ivt(1, 0x0200, 0x0000)
        m.load(0x0000, 0x0200, bytes([
            0x55,                   # PUSH BP
            0x8B, 0xEC,             # MOV BP, SP
            0x81, 0x66, 0x06,       # AND [BP+6], ...
            0xFF, 0xFE,             #   ... 0xFEFF  (clear TF in frame)
            0x5D,                   # POP BP
            0xCF]))                 # IRET
        m.load(0x0100, 0x0000, bytes([
            0xB8, 0x00, 0x01, 0x50, 0x9D,   # set TF
            0xB0, 0x03,                     # MOV AL,3  <- trap fires after
            0xF4]))                         # HLT reached after IRET
        m.run(200)
        c = m.cpu
        self.assertTrue(c.halted)
        self.assertEqual(c.sreg["CS"], 0x0100)
        self.assertEqual(c.ip, 0x0008)      # past the HLT
        self.assertEqual(c.get8("AL"), 3)
        self.assertEqual(c.getf(8), 0)     # frame TF masked: no re-trap


class TestUART8250(unittest.TestCase):
    """8250 at COM1 0x3F8 — the M19 serial keyboard channel [C BIOS decode]."""

    def _uart(self):
        from m19.organs import UART8250
        return UART8250()

    def test_divisor_latch_via_dlab(self):
        u = self._uart()
        u.port_write(0x3FB, 0x80)          # LCR: DLAB=1
        u.port_write(0x3F8, 0x0C)          # divisor lo (9600 baud)
        u.port_write(0x3F9, 0x00)
        self.assertEqual(u.port_read(0x3F8), 0x0C)
        u.port_write(0x3FB, 0x03)          # 8N1, DLAB=0
        self.assertEqual(u.lcr, 0x03)

    def test_lsr_dr_and_rbr_pop(self):
        u = self._uart()
        self.assertEqual(u.port_read(0x3FD) & 0x01, 0)   # idle: no DR
        u.rx_byte(0x2A)                     # keyboard handshake byte
        self.assertEqual(u.port_read(0x3FD) & 0x01, 1)  # DR set
        self.assertEqual(u.port_read(0x3F8), 0x2A)       # RBR reads it
        self.assertEqual(u.port_read(0x3FD) & 0x01, 0)   # DR cleared

    def test_thr_transmit_callback(self):
        u = self._uart()
        sent = []
        u.tx_cb = sent.append
        u.port_write(0x3F8, 0x87)           # POST sends the fail-code byte
        self.assertEqual(sent, [0x87])
        self.assertEqual(u.port_read(0x3FD) & 0x60, 0x60)  # THRE|TEMT

    def test_keyboard_handshake_wiring(self):
        m = M19()
        # reset announces the 0x2A self-test byte on COM1
        m.reset()
        self.assertEqual(m.uart.port_read(0x3FD) & 0x01, 1)
        self.assertEqual(m.uart.port_read(0x3F8), 0x2A)
        # a host transmit gets answered with 0x2A
        m.port_out(0x3F8, 0x87)
        self.assertEqual(m.uart.port_read(0x3F8), 0x2A)
        # key presses arrive on both the PPI FIFO and the UART
        m.kbd.press(0x39)
        self.assertEqual(m.uart.port_read(0x3F8), 0x39)
        self.assertEqual(m.kbd.port_read(0x60), 0x39)


class TestKeyboardLineInit(unittest.TestCase):
    """D3(b): the keyboard re-announces 0x2A when the host initializes the
    serial line — an LCR write with DLAB=1, the first write of every
    INT 14h AH=0 init [C BIOS trace, docs/step-d3-notes.md]. Without it the
    2nd POST keyboard round parks in the AH=2 RX poll at F000:E8CC."""

    def test_lcr_dlab_write_queues_handshake(self):
        m = M19()
        m.reset()
        m.uart.port_read(0x3F8)                 # consume the reset-time 0x2A
        self.assertEqual(m.uart.port_read(0x3FD) & 0x01, 0)
        m.port_out(0x3FB, 0x80)                 # LCR: DLAB=1 (line init)
        self.assertEqual(m.uart.port_read(0x3FD) & 0x01, 1)   # DR set
        m.port_out(0x3FB, 0x03)                 # DLAB back off to read RBR
        self.assertEqual(m.uart.port_read(0x3F8), 0x2A)

    def test_lcr_without_dlab_does_not_queue(self):
        m = M19()
        m.reset()
        m.uart.port_read(0x3F8)                 # consume the reset-time 0x2A
        m.port_out(0x3FB, 0x03)                 # LCR: 8N1, DLAB=0
        self.assertEqual(m.uart.port_read(0x3FD) & 0x01, 0)

    def test_divisor_writes_queue_nothing_extra(self):
        m = M19()
        m.reset()
        m.uart.port_read(0x3F8)                 # consume the reset-time 0x2A
        m.port_out(0x3FB, 0x80)                 # one announce
        m.port_out(0x3F8, 0x0C)                 # divisor lo (DLAB set)
        m.port_out(0x3F9, 0x00)                 # divisor hi
        m.port_out(0x3FB, 0x03)                 # DLAB off
        self.assertEqual(m.uart.port_read(0x3F8), 0x2A)
        self.assertEqual(m.uart.port_read(0x3FD) & 0x01, 0)   # drained


class TestKeyboardIRQ1(unittest.TestCase):
    """D4(b)/F3f: IRQ1 is raised only when a scancode lands in the PPI
    port-0x60 fifo (press(), or the port-0x61 reset pulse) [C: POST at
    F000:D4B7 does OUT 021,0xFD then polls IN 020 & 2 = IRR bit 1]. The
    serial 0x2A handshake bytes (power-up announce, line-init, THR reply)
    must NOT raise IRQ1 [C F3f: a spurious IRQ1 made INT 09 read an empty
    port 0x60 as 0x00 and enqueue phantom 0x0000 keys -> CON maps them to
    Ctrl-C -> DOS aborted the boot]."""

    def test_press_raises_irq1(self):
        m = M19()
        m.reset()
        m.pic.irr = 0
        m.kbd.press(0x39)
        self.assertTrue(m.pic.irr & 0x02)      # IRQ1 pending
        self.assertEqual(m.kbd.port_read(0x60), 0x39)   # PPI fifo too

    def test_handshake_bytes_do_not_raise_irq1(self):
        m = M19()
        m.reset()
        m.pic.irr = 0
        m.port_out(0x3FB, 0x80)                # line init -> 0x2A
        self.assertFalse(m.pic.irr & 0x02)
        m.port_out(0x3FB, 0x03)                # DLAB off
        m.port_out(0x3F8, 0x91)                # THR write -> reply 0x2A
        self.assertFalse(m.pic.irr & 0x02)
        m.kbd.self_test_done()                 # power-up 0x2A announce
        self.assertFalse(m.pic.irr & 0x02)

    def test_irq1_dispatches_int09(self):
        m = M19()
        m.reset()
        m.mem.set_ivt(0x09, 0x0200, 0x0000)    # INT 09h -> HLT handler
        m.load(0x0000, 0x0200, bytes([0xF4]))
        m.load(0x0100, 0x0000, bytes([0xFB, 0xF4]))   # STI; HLT
        m.pic.imr = 0
        m.pic.irr = 0
        m.kbd.press(0x39)
        m.run(200)
        c = m.cpu
        self.assertTrue(c.halted)
        self.assertEqual((c.sreg["CS"], c.ip), (0x0000, 0x0201))


class TestKeyboardScanner(unittest.TestCase):
    """D4(c): the scanner model - a PPI port-0x61 reset pulse (bits 6+7
    driven then both released) makes the keyboard run its self-test and
    deliver 0xAA on port 0x60 with IRQ1 [C ROM F000:E2C6-E2EE: after the
    pulse it waits for IRR bit 1, IN 0x60 == 0xAA, then IN 0x60 == 0x00].
    A bare acknowledge pulse (bit 7 only) must not retrigger, and
    press() injects a scancode into the port-0x60 fifo. F3f: only scancode
    bytes raise IRQ1 — the serial 0x2A handshake must not (a spurious IRQ1
    made INT 09 read an empty port 0x60 and enqueue phantom 0x0000 keys,
    which the CON driver maps to Ctrl-C and DOS aborts); a drained fifo
    reads 0xFF, which INT 09 ignores (F000:E9BA)."""

    def test_reset_pulse_queues_bat_result_and_irq1(self):
        m = M19()
        m.reset()
        m.pic.irr = 0
        m.port_out(0x61, 0xC0)          # drive clock+data lines
        self.assertFalse(m.pic.irr & 0x02)
        m.port_out(0x61, 0x00)          # release both -> self-test runs
        self.assertTrue(m.pic.irr & 0x02)           # IRQ1 pending
        self.assertEqual(m.port_in(0x60, 1), 0xAA)  # BAT result
        self.assertEqual(m.port_in(0x60, 1), 0x00)  # trailing zero
        self.assertEqual(m.port_in(0x60, 1), 0xFF)  # drained: idle lines

    def test_ack_pulse_does_not_retrigger(self):
        m = M19()
        m.reset()
        m.port_out(0x61, 0xC0)
        m.port_out(0x61, 0x00)          # reset pulse -> 0xAA then 0x00
        self.assertEqual(m.port_in(0x60, 1), 0xAA)
        m.pic.irr = 0
        m.port_out(0x61, 0xC0)
        m.port_out(0x61, 0x40)          # ack pulse: bit 7 only -> no BAT
        self.assertFalse(m.pic.irr & 0x02)
        self.assertEqual(m.port_in(0x60, 1), 0x00)

    def test_press_injects_scancode_on_port60(self):
        m = M19()
        m.reset()
        m.kbd.press(0x1E)               # 'A' make code
        self.assertEqual(m.port_in(0x60, 1), 0x1E)
        self.assertEqual(m.port_in(0x60, 1), 0xFF)

    def test_press_raises_irq1(self):
        m = M19()
        m.reset()
        m.pic.irr = 0
        m.kbd.press(0x1E)
        self.assertTrue(m.pic.irr & 0x02)

    def test_serial_handshake_does_not_raise_irq1(self):
        m = M19()
        m.reset()
        m.uart.rx.clear()               # drop the reset-time 0x2A
        m.pic.irr = 0
        m.kbd.self_test_done()          # power-up 0x2A announce
        m.kbd.on_serial_tx(0x87)        # host byte -> 0x2A reply
        m.kbd.on_line_init()            # LCR DLAB=1 -> 0x2A re-announce
        self.assertFalse(m.pic.irr & 0x02)
        self.assertEqual(m.uart.rx, [0x2A, 0x2A, 0x2A])


@unittest.skipUnless(os.path.exists(BIOS_B64) and os.path.exists(CHARGEN_B64),
                     "ROM images not present in m-19/roms/")
class TestPostKeyboardPhaseD3b(unittest.TestCase):
    """Drive the REAL BIOS POST keyboard routine (F000:D7C2 = ROM 0x17C2)
    directly: INT 14h AH=0 init, read until 0x2A, echo, read until 0x2A/0x67.
    With the rx queue empty (post-round-1 state) it must still complete —
    the line-init announce provides the 0x2A. Before the D3(b) fix it parked
    in the INT 14h AH=2 RX poll at F000:E8CC [C, docs/step-d2-notes.md]."""

    def test_keyboard_routine_completes_without_injection(self):
        m = M19()
        m.install_roms(_decode(BIOS_B64), _decode(CHARGEN_B64))
        m.reset()
        m.pic.imr = 0xFF                       # no IRQ1 dispatch in this test
        # BIOS data the INT 14h dispatcher reads: COM1 base + IVT[14h]
        m.mem.pwrite16(0x400, 0x3F8)
        m.mem.set_ivt(0x14, 0xE739, 0xF000)
        # consume the reset-time 0x2A: only the line-init announce can serve
        m.uart.port_read(0x3F8)
        # trace RBR reads inside the INT 14h AH=2 handler (F000:E934)
        rbr_reads = []
        real_in = m.port_in

        def trace_in(port, w):
            v = real_in(port, w)
            if (port & 0xFFFF) == 0x3F8 and m.cpu.sreg["CS"] == 0xF000 \
                    and m.cpu.ip == 0xE934:
                rbr_reads.append(v)
            return v

        m.mem.in_port = trace_in
        c = m.cpu
        c.sreg["CS"] = 0xF000
        c.ip = 0xD7C2
        c.sreg["SS"] = 0x1000
        c.r["SP"] = 0x0300
        c.sreg["DS"] = 0x0040
        c.r["DX"] = 0x0000
        m.run(50000)
        # the handshake needs TWO successful reads (self-test 0x2A, then
        # 0x2A/0x67 ACK after the echo); before the D3(b) fix the first read
        # parked at F000:E8CC and rbr_reads stayed empty
        self.assertGreaterEqual(len(rbr_reads), 2)
        self.assertEqual(rbr_reads[0], 0x2A)
        self.assertIn(rbr_reads[1], (0x2A, 0x67))


@unittest.skipUnless(os.path.exists(BIOS_B64) and os.path.exists(CHARGEN_B64),
                     "ROM images not present in m-19/roms/")
class TestPostRenderE1d(unittest.TestCase):
    """E1(d): the rendered POST screen vs the ROM's own diagnostic strings.

    The documented real format is the ROM string table itself: banner at
    F000:F650 ("\\r\\nResident Diagnostics\\r\\nRev 3.62\\r\\n\\n"), test names
    F000:F6EF-F77A, suffixes " Pass\\r\\n" (F6E1) / " Fail" (F6E9) /
    " Not Ready\\r\\n" (F787), "\\rBoot-Strap...\\r\\n" (F674). After the E1(c)
    modrm fix the emulator renders this line-for-line in 40-col mode 1 with
    attribute 0x07 (docs/step-e1-notes.md, E1(d) section)."""

    def _video_ready(self, m):
        m.pic.imr = 0xFF
        m.mem.pwrite8(0x410, 0x00)       # equipment video bits 00 -> ES=B800
        m.mem.pwrite8(0x449, 0x01)       # mode 1 (40x25 text)
        m.mem.pwrite8(0x44A, 40)         # columns
        m.mem.pwrite16(0x44C, 0x0800)    # page size
        m.mem.pwrite16(0x44E, 0)         # page offset
        m.mem.pwrite16(0x450, 0)         # cursor position, page 0
        m.mem.pwrite8(0x462, 0)          # active page
        m.mem.pwrite16(0x463, 0x03D4)    # CRTC port base
        m.mem.pwrite8(0x465, 0x28)
        m.mem.pwrite8(0x466, 0x30)
        m.mem.set_ivt(0x10, 0xF59C, 0xF000)

    def _print(self, m, text, cursor=0):
        # drive the real BIOS print routine F000:E554 (LODSB / INT 10h
        # AH=0E loop, ends with a NEAR RET at E56A); the fake return IP
        # points at a HLT patched into the ROM mirror at F000:0100
        m.mem.load_bytes(0x0200, 0x0000, text + b"\x00")
        m.mem.pwrite8(0xF0100, 0xF4)     # HLT at F000:0100 (ROM mirror)
        m.mem.pwrite16(0x101FE, 0x0100)  # near-return IP onto the stack
        c = m.cpu
        c.sreg["CS"] = 0xF000
        c.ip = 0xE554
        c.sreg["DS"] = 0x0200
        c.r["SI"] = 0
        c.sreg["SS"] = 0x1000
        c.r["SP"] = 0x01FE
        m.mem.pwrite16(0x450, cursor)
        m.run(30000)

    @staticmethod
    def _row(m, r):
        return bytes(m.mem.pread8(0xB8000 + r * 80 + col * 2) for col in range(40))

    def test_teletype_wraps_at_col_40(self):
        m = M19()
        m.install_roms(_decode(BIOS_B64), _decode(CHARGEN_B64))
        m.reset()
        self._video_ready(m)
        text = bytes(range(0x41, 0x41 + 45))  # 45 chars
        self._print(m, text)
        self.assertEqual(m.mem.pread16(0x450), 0x0105)   # cursor = (row<<8)|col
        self.assertEqual(self._row(m, 0), text[:40])
        self.assertEqual(self._row(m, 1)[:5], text[40:])

    def test_teletype_scrolls_at_bottom_row(self):
        m = M19()
        m.install_roms(_decode(BIOS_B64), _decode(CHARGEN_B64))
        m.reset()
        self._video_ready(m)
        text = bytes(range(0x41, 0x41 + 45))
        self._print(m, text, cursor=0x1800)              # row 24 col 0 packed
        self.assertEqual(m.mem.pread16(0x450), 0x1805)   # still bottom row
        self.assertEqual(self._row(m, 23), text[:40])    # row 24 scrolled up
        self.assertEqual(self._row(m, 24)[:5], text[40:])
        self.assertEqual(self._row(m, 24)[5:], b" " * 35)

    @unittest.skipUnless(os.path.exists(DISK_B64), "GTK disk image not present")
    def test_full_post_screen_matches_rom_string_table(self):
        m = M19()
        m.install_roms(_decode(BIOS_B64), _decode(CHARGEN_B64))
        m.install_floppy(imd.parse(_decode(DISK_B64)).to_raw_image())
        m.reset()
        c = m.cpu

        def ff():
            # probe-side fast-forwards over the finite long poles (RAM
            # fill/verify loops, REP MOVSW at F342, LOOP-$ delays, IRQ1
            # poll); the emulator itself is untouched (step-d3c-notes.md)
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
            return False

        def row(r):
            # 80-col text: row stride is 160 bytes (BDA 0x44A = 80)
            return "".join(chr(m.mem.pread8(0xB8000 + r * 160 + col * 2))
                           if 32 <= m.mem.pread8(0xB8000 + r * 160 + col * 2) < 127
                           else " " for col in range(80)).rstrip()

        it = 0; idle = 0
        while it < 2_000_000:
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
                if idle > 200000:
                    break
                continue
            idle = 0
            if not ff():
                if it % 256 == 0 and any(row(r) == "Boot-Strap..." for r in range(25)):
                    break
                c.step()
        expected = [
            "",
            "Resident Diagnostics",
            "Rev 3.62",
            "",
            "CPU (i8088)  Pass",
            "ROM Module   Pass",
            "DMA Timer    Pass",
            "DMA Control  Pass",
            "Interrupts   Pass",
            "640 kb RAM   Pass",
            "Parity Installed",
            "RT Clock     Pass",      # E2(b): IN/OUT-DX port cost -> PIT delta in window
            "",                       # D4(c): keyboard self-test passes, no "Kb fail" line
            "Floppy (A:)  Ready",     # FDC status path works after F1(a) fixes
            "Boot-Strap...",
        ] + [""] * 10
        self.assertEqual([row(r) for r in range(25)], expected)
        attrs = set(m.mem.pread8(0xB8000 + r * 160 + col * 2 + 1)
                    for r in range(25) for col in range(80))
        self.assertEqual(attrs, {0x07})
        # DIP switch bit1 (port 0x62 = 0x02) selects 80-col: the BIOS keeps
        # mode 3 (3D8=0x29) instead of dropping to mode 1 / 40 cols.
        self.assertEqual(m.mem.pread8(0x449), 0x03)
        self.assertEqual(m.mem.pread8(0x44A), 80)


if __name__ == "__main__":
    unittest.main()
