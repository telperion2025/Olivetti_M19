# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""M5.1 review-round-2 edge tests — 8088 CPU core, PIC, PIT, port I/O.

Companion to test_cpu.py: boundary conditions of the instruction groups the
review pass touched (shifts/rotates count edges, REP/LOOP CX=0, FF/8F/C6/C7
reg-field rules, word IN/OUT port+1, PIC ICW sequence, PIT mode aliases and
latch/RW sequences, BCD adjust, mul/div fault edges, flag ops, INT/IRET).

Sources: iAPX 86/88 doctrine [C] for 8088 semantics; V20/80186 mask shift
counts to 5 bits [C NEC V20 / Intel 80186]; 8259A ICW/OCW sequence and
8253 control-word/latch/RW + mode 6/7 aliasing [C datasheets]. Run from
m-19/: python3 -m unittest discover -s tests
"""
import unittest

from m19 import M19
from m19.cpu8088 import CF, AF, ZF, SF, OF, DF, IF_, UnimplementedOpcode
from m19.organs import PIC8259, PIT8253, PITError


def make(code, **regs):
    """Build a machine with `code` at 0100:0000; caller fills memory, then
    calls m.run(n)."""
    m = M19()
    m.load(0x0100, 0x0000, bytes(code), **regs)
    return m


def run(code, steps=2000, **regs):
    m = make(code, **regs)
    m.run(steps)
    return m


class TestShiftEdges(unittest.TestCase):
    def test_count0_leaves_value_and_flags(self):
        # SHL AX,CL with CL=0: no write, no flags [C]
        m = run([0xF9, 0xD3, 0xC0, 0xF4], AX=0x1234, CX=0)   # STC; SHL AX,CL
        self.assertEqual(m.cpu.r["AX"], 0x1234)
        self.assertEqual(m.cpu.getf(CF), 1)

    def test_count_masked_to_5_bits_v20(self):
        # V20/80186 mask the count to 5 bits: CL=0x20 -> 0 (no-op),
        # CL=0x21 -> 1 [C]. Opt-in via shift_count_mask; 8088 is default.
        m = make([0xD3, 0xC0, 0xF4], AX=0x0001, CX=0x20)       # SHL AX,CL
        m.cpu.shift_count_mask = 0x1F
        m.run(2000)
        self.assertEqual(m.cpu.r["AX"], 0x0001)
        m = make([0xD3, 0xC0, 0xF4], AX=0x0001, CX=0x21)
        m.cpu.shift_count_mask = 0x1F
        m.run(2000)
        self.assertEqual(m.cpu.r["AX"], 0x0002)
        self.assertEqual(m.cpu.getf(CF), 0)

    def test_count_full_cl_on_8088(self):
        # Intel 8088 uses the whole CL count [C iAPX 86/88]: SHL AX by
        # 0x20 or 0x21 clears AX; the classic 8088-vs-V20/186 probe.
        m = run([0xD3, 0xE0, 0xF4], AX=0x0001, CX=0x20)        # SHL AX,CL
        self.assertEqual(m.cpu.r["AX"], 0x0000)
        m = run([0xD3, 0xE0, 0xF4], AX=0x0001, CX=0x21)
        self.assertEqual(m.cpu.r["AX"], 0x0000)
        self.assertEqual(m.cpu.getf(CF), 0)
        self.assertEqual(m.cpu.getf(ZF), 1)
        m = run([0xD2, 0xF8, 0xF4], AX=0x0080, CX=0xFF)  # SAR AL,CL
        self.assertEqual(m.cpu.get8("AL"), 0xFF)
        self.assertEqual(m.cpu.getf(CF), 1)

    def test_rol_by_9_is_rol_by_1(self):
        m = run([0xD2, 0xC0, 0xF4], AX=0x81, CX=9)             # ROL AL,CL
        self.assertEqual(m.cpu.get8("AL"), 0x03)
        self.assertEqual(m.cpu.getf(CF), 1)

    def test_rcl_by_9_is_identity_cf_unchanged(self):
        m = run([0xD2, 0xD0, 0xF4], AX=0x80, CX=9)             # RCL AL,CL
        self.assertEqual(m.cpu.get8("AL"), 0x80)
        self.assertEqual(m.cpu.getf(CF), 0)

    def test_rcr16_by_17_is_identity(self):
        m = run([0xD3, 0xD8, 0xF4], AX=0x0001, CX=17)          # RCR AX,CL
        self.assertEqual(m.cpu.r["AX"], 0x0001)
        self.assertEqual(m.cpu.getf(CF), 0)

    def test_rcr_al_by_2_through_carry(self):
        # AL=0x03, CF=1, RCR x2 -> AL=0xC0, CF=1
        m = run([0xF9, 0xD2, 0xD8, 0xF4], AX=0x03, CX=2)       # STC; RCR AL,CL
        self.assertEqual(m.cpu.get8("AL"), 0xC0)
        self.assertEqual(m.cpu.getf(CF), 1)

    def test_shl_ax_1_carry_out(self):
        m = run([0xD1, 0xE0, 0xF4], AX=0x8000)                 # SHL AX,1
        self.assertEqual(m.cpu.r["AX"], 0)
        self.assertEqual(m.cpu.getf(CF), 1)
        self.assertEqual(m.cpu.getf(ZF), 1)

    def test_sar_keeps_sign_shr_clears(self):
        m = run([0xD0, 0xF8, 0xF4], AX=0x80)                   # SAR AL,1
        self.assertEqual(m.cpu.get8("AL"), 0xC0)
        self.assertEqual(m.cpu.getf(SF), 1)
        m = run([0xD0, 0xE8, 0xF4], AX=0x80)                   # SHR AL,1
        self.assertEqual(m.cpu.get8("AL"), 0x40)
        self.assertEqual(m.cpu.getf(CF), 0)

    def test_of_on_single_rotate(self):
        m = run([0xD0, 0xC0, 0xF4], AX=0x40)                   # ROL AL,1
        self.assertEqual(m.cpu.get8("AL"), 0x80)
        self.assertEqual(m.cpu.getf(OF), 1)    # MSB of result != CF out
        m = run([0xD0, 0xC8, 0xF4], AX=0x01)                   # ROR AL,1
        self.assertEqual(m.cpu.get8("AL"), 0x80)
        self.assertEqual(m.cpu.getf(OF), 1)


class TestStringEdges(unittest.TestCase):
    def test_df1_backward_movsb(self):
        m = make([0xFD, 0xF3, 0xA4, 0xF4], SI=0x1003, DI=0x2003, CX=3,
                 DS=0x0100, ES=0x0200)
        m.mem.pwrite8(0x2001, 0xA1); m.mem.pwrite8(0x2002, 0xA2)
        m.mem.pwrite8(0x2003, 0xA3)
        m.run(100)
        self.assertEqual(m.mem.pread8(0x4001), 0xA1)   # ES:0x2001 <- DS:0x1001
        self.assertEqual(m.mem.pread8(0x4003), 0xA3)
        self.assertEqual(m.cpu.r["SI"], 0x1000)
        self.assertEqual(m.cpu.r["DI"], 0x2000)
        self.assertEqual(m.cpu.r["CX"], 0)
        self.assertEqual(m.cpu.getf(DF), 1)

    def test_repe_cmps_stops_on_mismatch(self):
        m = make([0xF3, 0xA6, 0xF4], SI=0x1000, DI=0x1000, CX=3,
                 DS=0x0100, ES=0x0200)
        for a, v in ((0x2000, 1), (0x2001, 2), (0x2002, 3),
                     (0x3000, 1), (0x3001, 9), (0x3002, 9)):
            m.mem.pwrite8(a, v)
        m.run(100)
        self.assertEqual(m.cpu.r["CX"], 1)          # stopped after byte 2
        self.assertEqual(m.cpu.r["SI"], 0x1002)
        self.assertEqual(m.cpu.getf(ZF), 0)

    def test_repne_scas_stops_on_match(self):
        m = make([0xF2, 0xAE, 0xF4], AX=0x05, DI=0x1000, CX=3, ES=0x0200)
        for a, v in ((0x3000, 1), (0x3001, 2), (0x3002, 5)):
            m.mem.pwrite8(a, v)
        m.run(100)
        self.assertEqual(m.cpu.r["CX"], 0)
        self.assertEqual(m.cpu.r["DI"], 0x1003)
        self.assertEqual(m.cpu.getf(ZF), 1)

    def test_movsw_stosw(self):
        m = make([0xF3, 0xA5, 0xF4], SI=0x1000, DI=0x2000, CX=2,
                 DS=0x0100, ES=0x0200)
        m.mem.pwrite16(0x2000, 0xBEEF); m.mem.pwrite16(0x2002, 0x1234)
        m.run(100)
        self.assertEqual(m.mem.pread16(0x4000), 0xBEEF)
        self.assertEqual(m.mem.pread16(0x4002), 0x1234)
        self.assertEqual(m.cpu.r["SI"], 0x1004)
        self.assertEqual(m.cpu.r["DI"], 0x2004)
        m2 = make([0xF3, 0xAB, 0xF4], AX=0x1234, DI=0x0100, CX=2, ES=0x0200)
        m2.run(100)
        self.assertEqual(m2.mem.pread16(0x2100), 0x1234)
        self.assertEqual(m2.mem.pread16(0x2102), 0x1234)
        self.assertEqual(m2.cpu.r["DI"], 0x0104)

    def test_si_wraps_within_segment(self):
        m = make([0xF3, 0xA4, 0xF4], SI=0xFFFF, DI=0x0100, CX=2,
                 DS=0x0300, ES=0x0200)
        m.mem.pwrite8(0x12FFF, 0x77); m.mem.pwrite8(0x3000, 0x88)  # DS:0xFFFF, DS:0x0000
        m.run(100)
        self.assertEqual(m.mem.pread8(0x2100), 0x77)   # DS:0xFFFF
        self.assertEqual(m.mem.pread8(0x2101), 0x88)   # DS:0x0000 (wrapped)
        self.assertEqual(m.cpu.r["SI"], 0x0001)

    def test_lods_segment_override_ss(self):
        m = make([0x36, 0xAC, 0xF4], SI=0x0010, DS=0x0100, SS=0x0200)
        m.mem.pwrite8(0x1010, 0x55)      # DS:0x10
        m.mem.pwrite8(0x2010, 0x77)      # SS:0x10
        m.run(100)
        self.assertEqual(m.cpu.get8("AL"), 0x77)   # SS: override won


class TestLoopEdges(unittest.TestCase):
    def test_jcxz_taken_at_cx0(self):
        code = [0xE3, 0x01, 0xF4, 0xB0, 0x5A, 0xF4]   # jcxz +1 -> MOV AL,5A
        m = run(code, CX=0)
        self.assertEqual(m.cpu.get8("AL"), 0x5A)     # jumped over HLT
        m = run(code, CX=1)
        self.assertEqual(m.cpu.get8("AL"), 0x00)     # fell through to HLT

    def test_loope_stops_when_body_clears_zf(self):
        # INC AL; LOOPE -4: INC sets ZF=0 after first pass -> one iteration
        m = run([0xFE, 0xC0, 0xE1, 0xFC, 0xF4], CX=3)
        self.assertEqual(m.cpu.get8("AL"), 1)
        self.assertEqual(m.cpu.r["CX"], 2)

    def test_loopne_runs_while_zf_clear(self):
        m = run([0xFE, 0xC0, 0xE0, 0xFC, 0xF4], CX=3)
        self.assertEqual(m.cpu.get8("AL"), 3)
        self.assertEqual(m.cpu.r["CX"], 0)


class TestGrp45Edges(unittest.TestCase):
    def test_inc_mem_preserves_cf(self):
        m = make([0xF9, 0xFF, 0x06, 0x00, 0x10, 0xF4], DS=0x0100)
        m.mem.pwrite16(0x2000, 5)
        m.run(100)
        self.assertEqual(m.mem.pread16(0x2000), 6)
        self.assertEqual(m.cpu.getf(CF), 1)         # INC does not touch CF

    def test_call_jmp_rm16(self):
        m = make([0xFF, 0x16, 0x00, 0x10, 0xF4], DS=0x0100, SS=0x0200, SP=0x0100)
        m.mem.pwrite16(0x2000, 0x0200)       # [0x1000] = target
        m.mem.pwrite8(0x1200, 0xF4)          # HLT at 0100:0200
        m.run(100)
        self.assertEqual(m.cpu.ip, 0x0201)   # HLT at 0100:0200 executed
        self.assertEqual(m.mem.read16(m.cpu.sreg["SS"], m.cpu.r["SP"]), 4)
        m2 = make([0xFF, 0x26, 0x00, 0x10, 0xF4], DS=0x0100)
        m2.mem.pwrite16(0x2000, 0x0300)
        m2.mem.pwrite8(0x1300, 0xF4)         # HLT at 0100:0300
        m2.run(100)
        self.assertEqual(m2.cpu.ip, 0x0301)

    def test_call_jmp_far_via_memory(self):
        m = make([0xFF, 0x1E, 0x00, 0x10, 0xF4], DS=0x0100)
        m.mem.pwrite16(0x2000, 0x0300); m.mem.pwrite16(0x2002, 0x9000)
        m.mem.pwrite8(0x90300, 0xF4)         # HLT at 9000:0300
        m.run(100)
        self.assertEqual((m.cpu.ip, m.cpu.sreg["CS"]), (0x0301, 0x9000))
        m2 = make([0xFF, 0x2E, 0x00, 0x10, 0xF4], DS=0x0100)
        m2.mem.pwrite16(0x2000, 0x0400); m2.mem.pwrite16(0x2002, 0xA000)
        m2.mem.pwrite8(0xA0400, 0xF4)        # HLT at A000:0400
        m2.run(100)
        self.assertEqual((m2.cpu.ip, m2.cpu.sreg["CS"]), (0x0401, 0xA000))

    def test_ff_far_reg_operand_raises(self):
        with self.assertRaises(UnimplementedOpcode):
            run([0xFF, 0xD8, 0xF4])                  # CALL far AX: #UD on 8088
        with self.assertRaises(UnimplementedOpcode):
            run([0xFF, 0xE8, 0xF4])                  # JMP far AX: #UD on 8088

    def test_8f_reg_field_must_be_zero(self):
        with self.assertRaises(UnimplementedOpcode):
            run([0x8F, 0xC8, 0xF4])                  # POP with reg=1: invalid
        m = make([0x8F, 0x06, 0x00, 0x10, 0xF4], DS=0x0100, SP=0x0100, SS=0x0200)
        m.mem.pwrite16(0x2100, 0xABCD)               # SS:SP
        m.run(100)
        self.assertEqual(m.mem.pread16(0x2000), 0xABCD)  # popped to DS:0x1000
        self.assertEqual(m.cpu.r["SP"], 0x0102)

    def test_c6_c7_reg_field_must_be_zero(self):
        with self.assertRaises(UnimplementedOpcode):
            run([0xC7, 0xC8, 0x34, 0x12, 0xF4])       # reg=1 invalid
        m = make([0xC6, 0x06, 0x00, 0x10, 0x7F, 0xF4], DS=0x0100)
        m.run(100)
        self.assertEqual(m.mem.pread8(0x2000), 0x7F)
        m2 = make([0xC7, 0x06, 0x00, 0x10, 0x34, 0x12, 0xF4], DS=0x0100)
        m2.run(100)
        self.assertEqual(m2.mem.pread16(0x2000), 0x1234)


class TestPortWordIO(unittest.TestCase):
    def test_in_ax_imm_reads_port_and_port_plus_1(self):
        m = M19()
        seen = []
        m.mem.in_port = lambda port, w: (seen.append(port), port & 0xFF)[1]
        m.load(0x0100, 0x0000, bytes([0xE5, 0x10, 0xF4]))
        m.run(100)
        self.assertEqual(m.cpu.r["AX"], 0x1110)       # AL=0x10, AH=0x11
        self.assertEqual(seen, [0x10, 0x11])

    def test_in_ax_dx_reads_dx_and_dx_plus_1(self):
        m = M19()
        m.mem.in_port = lambda port, w: port & 0xFF
        m.load(0x0100, 0x0000, bytes([0xED, 0xF4]), DX=0x0030)
        m.run(100)
        self.assertEqual(m.cpu.r["AX"], 0x3130)

    def test_out_dx_ax_writes_both_ports(self):
        m = M19()
        outs = []
        m.mem.out_port = lambda port, v: outs.append((port, v & 0xFF))
        m.load(0x0100, 0x0000, bytes([0xEF, 0xF4]), DX=0x0020, AX=0xABCD)
        m.run(100)
        self.assertEqual(outs, [(0x20, 0xCD), (0x21, 0xAB)])

    def test_out_imm_ax_writes_both_ports(self):
        m = M19()
        outs = []
        m.mem.out_port = lambda port, v: outs.append((port, v & 0xFF))
        m.load(0x0100, 0x0000, bytes([0xE7, 0x40, 0xF4]), AX=0x1234)
        m.run(100)
        self.assertEqual(outs, [(0x40, 0x34), (0x41, 0x12)])

    def test_byte_in_out_unchanged(self):
        m = M19()
        seen = []
        m.mem.in_port = lambda port, w: (seen.append(port), port & 0xFF)[1]
        m.load(0x0100, 0x0000, bytes([0xE4, 0x10, 0xF4]), AX=0x7700)
        m.run(100)
        self.assertEqual(m.cpu.r["AX"], 0x7710)       # only AL written
        self.assertEqual(seen, [0x10])


class TestPic8259(unittest.TestCase):
    def test_icw_sequence_then_imr(self):
        pic = PIC8259()
        pic.port_write(0x20, 0x11)       # ICW1: IC4=1, cascade mode
        self.assertEqual(pic._icw_next, 2)
        pic.port_write(0x21, 0x40)       # ICW2: vector base
        self.assertEqual(pic.icw2, 0x40)
        self.assertEqual(pic.imr, 0)     # ICW2 must NOT touch the IMR
        pic.port_write(0x21, 0x04)       # ICW3
        self.assertEqual(pic._icw_next, 4)
        pic.port_write(0x21, 0x01)       # ICW4
        self.assertEqual(pic._icw_next, 0)
        pic.port_write(0x21, 0xFE)       # now OCW1: IMR
        self.assertEqual(pic.imr, 0xFE)
        pic.raise_irq(0)
        self.assertEqual(pic.ack(), 0x40)   # base + n
        pic.raise_irq(1)
        self.assertIsNone(pic.highest())     # IRQ1 masked by IMR 0xFE
        pic.port_write(0x20, 0x20)       # non-specific EOI
        self.assertEqual(pic.isr, 0)

    def test_icw1_single_no_icw4(self):
        pic = PIC8259()
        pic.port_write(0x20, 0x12)       # ICW1: SNGL=1, IC4=0 -> ICW2 only
        pic.port_write(0x21, 0x08)
        self.assertEqual(pic.icw2, 0x08)
        self.assertEqual(pic._icw_next, 0)
        pic.port_write(0x21, 0xFF)       # already command mode -> IMR
        self.assertEqual(pic.imr, 0xFF)

    def test_imr_masks_and_readback(self):
        pic = PIC8259()
        pic.port_write(0x21, 0xF0)       # mask IRQ4-7 only
        self.assertEqual(pic.port_read(0x21), 0xF0)
        pic.raise_irq(5)
        self.assertIsNone(pic.highest())   # IRQ5 masked
        pic.raise_irq(0)
        self.assertEqual(pic.ack(), 0x08 + 0)  # IRQ0 passes


class TestPit8253(unittest.TestCase):
    def _pit(self):
        return PIT8253(PIC8259())

    def test_mode3_counts_double_step(self):
        pit = self._pit()
        pit.port_write(0x43, 0x36)               # ch0, RW=both, mode 3
        pit.port_write(0x40, 100); pit.port_write(0x40, 0)
        self.assertEqual(pit.cnt[0], 100)
        pit.tick(10)                              # mode 3: 2x ticks
        self.assertEqual(pit.cnt[0], 80)

    def test_latch_command_freezes_read(self):
        pit = self._pit()
        pit.port_write(0x43, 0x34)               # ch0, RW=both, mode 2
        pit.port_write(0x40, 100); pit.port_write(0x40, 0)
        pit.tick(10)
        self.assertEqual(pit.cnt[0], 90)
        pit.port_write(0x43, 0x00)               # latch ch0
        self.assertEqual(pit.port_read(0x40), 90)   # LSB of latch
        self.assertEqual(pit.port_read(0x40), 0)    # MSB, latch released
        pit.tick(10)
        self.assertEqual(pit.port_read(0x40), 80)   # live count again

    def test_count_zero_means_65536(self):
        pit = self._pit()
        pit.port_write(0x43, 0x34)
        pit.port_write(0x40, 0); pit.port_write(0x40, 0)
        self.assertEqual(pit.cnt[0], 65536)

    def test_rw_lsb_only_zeroes_msb(self):
        pit = self._pit()
        pit.port_write(0x43, 0x36)
        pit.port_write(0x40, 0x34); pit.port_write(0x40, 0x12)   # cr=0x1234
        pit.port_write(0x43, 0x14)               # RW=LSB only
        pit.port_write(0x40, 0xAB)
        self.assertEqual(pit.cr[0], 0x00AB)
        self.assertEqual(pit.cnt[0], 0xAB)

    def test_rw_msb_only_keeps_lsb(self):
        pit = self._pit()
        pit.port_write(0x43, 0x36)
        pit.port_write(0x40, 0x34); pit.port_write(0x40, 0x12)   # cr=0x1234
        pit.port_write(0x43, 0x24)               # RW=MSB only
        pit.port_write(0x40, 0xCD)
        self.assertEqual(pit.cr[0], 0xCD34)

    def test_modes_6_7_alias_to_2_3(self):
        pit = self._pit()
        pit.port_write(0x43, 0x7C)               # ch1 mode 6
        self.assertEqual(pit.mode[1], 2)
        pit.port_write(0x43, 0x7E)               # ch1 mode 7
        self.assertEqual(pit.mode[1], 3)
        # and mode 6 actually counts like mode 2:
        pit.port_write(0x43, 0x7C)
        pit.port_write(0x41, 5); pit.port_write(0x41, 0)
        pit.tick(5)
        self.assertEqual(pit.cnt[1], 5)          # wrapped after TC

    def test_hardware_triggered_modes_raise(self):
        pit = self._pit()
        with self.assertRaises(PITError):
            pit.port_write(0x43, 0x32)           # mode 1
        with self.assertRaises(PITError):
            pit.port_write(0x43, 0x5A)           # mode 5


class TestBcd(unittest.TestCase):
    def test_aaa(self):
        m = run([0x37, 0xF4], AX=0x000B)          # AAA
        self.assertEqual(m.cpu.r["AX"], 0x0101)  # +0x106, AL &= 0xF
        self.assertEqual(m.cpu.getf(AF), 1)
        self.assertEqual(m.cpu.getf(CF), 1)

    def test_aas(self):
        m = run([0x3F, 0xF4], AX=0x000B)          # AAS
        self.assertEqual(m.cpu.r["AX"], 0xFF05)  # == AX - 0x106, AL &= 0xF
        self.assertEqual(m.cpu.getf(AF), 1)
        self.assertEqual(m.cpu.getf(CF), 1)

    def test_daa(self):
        m = run([0x27, 0xF4], AX=0x009A)          # DAA
        self.assertEqual(m.cpu.get8("AL"), 0x00) # 0x9A + 6 + 0x60 wraps
        self.assertEqual(m.cpu.getf(CF), 1)
        self.assertEqual(m.cpu.getf(AF), 1)
        self.assertEqual(m.cpu.getf(ZF), 1)

    def test_das(self):
        m = run([0x2F, 0xF4], AX=0x009A)          # DAS
        self.assertEqual(m.cpu.get8("AL"), 0x34) # 0x9A - 6 - 0x60
        self.assertEqual(m.cpu.getf(CF), 1)
        self.assertEqual(m.cpu.getf(AF), 1)


class TestMulDivEdges(unittest.TestCase):
    def test_mul8_overflow_flags(self):
        m = run([0xF6, 0xE3, 0xF4], AX=0x00FF, BX=0x00FF)   # MUL BL
        self.assertEqual(m.cpu.r["AX"], 0xFE01)
        self.assertEqual(m.cpu.getf(CF), 1)
        self.assertEqual(m.cpu.getf(OF), 1)

    def test_imul8_negative_no_overflow(self):
        m = run([0xF6, 0xEB, 0xF4], AX=0x00FF, BX=0x0002)   # IMUL BL (-1 * 2)
        self.assertEqual(m.cpu.r["AX"], 0xFFFE)
        self.assertEqual(m.cpu.getf(CF), 0)
        self.assertEqual(m.cpu.getf(OF), 0)

    def test_div_by_zero_raises_int0(self):
        m = M19()
        c = m.cpu
        vecs = []
        oi = c.interrupt
        c.interrupt = lambda v, *a: (vecs.append(v), oi(v, *a))[1]
        m.mem.pwrite16(0x00, 0x0010)          # IVT[0] = 0100:0010
        m.mem.pwrite16(0x02, 0x0100)
        m.mem.pwrite8(0x1010, 0xF4)           # handler: HLT
        m.load(0x0100, 0x0000, bytes([0xF6, 0xF7, 0xF4]), BX=0)  # DIV BH, BH=0
        m.run(200)
        self.assertIn(0, vecs)

    def test_div_word_overflow_raises_int0(self):
        m = M19()
        c = m.cpu
        vecs = []
        oi = c.interrupt
        c.interrupt = lambda v, *a: (vecs.append(v), oi(v, *a))[1]
        m.mem.pwrite16(0x00, 0x0010); m.mem.pwrite16(0x02, 0x0100)
        m.mem.pwrite8(0x1010, 0xF4)
        m.load(0x0100, 0x0000, bytes([0xF7, 0xF1, 0xF4]), AX=0xFFFF, DX=0xFFFF, CX=1)
        m.run(200)
        self.assertIn(0, vecs)                # 0xFFFFFFFF / 1 does not fit


class TestFlagAndMisc(unittest.TestCase):
    def test_neg_zero_and_min(self):
        m = run([0xF6, 0xD8, 0xF4], AX=0)                   # NEG AL
        self.assertEqual(m.cpu.get8("AL"), 0)
        self.assertEqual(m.cpu.getf(CF), 0)
        self.assertEqual(m.cpu.getf(ZF), 1)
        m = run([0xF6, 0xD8, 0xF4], AX=0x80)                # NEG 0x80
        self.assertEqual(m.cpu.get8("AL"), 0x80)
        self.assertEqual(m.cpu.getf(CF), 1)
        self.assertEqual(m.cpu.getf(OF), 1)

    def test_not_preserves_flags(self):
        m = run([0xF9, 0xF6, 0xD0, 0xF4], AX=0x0F)          # STC; NOT AL
        self.assertEqual(m.cpu.get8("AL"), 0xF0)
        self.assertEqual(m.cpu.getf(CF), 1)

    def test_pushf_popf_roundtrip(self):
        m = run([0x9C, 0xF9, 0x9D, 0xF4])                   # PUSHF; STC; POPF
        self.assertEqual(m.cpu.getf(CF), 0)                 # restored

    def test_sahf_lahf_roundtrip(self):
        m = run([0xB4, 0xC5, 0x9E, 0x9F, 0xF4])             # MOV AH,0xC5; SAHF; LAHF
        self.assertEqual(m.cpu.get8("AH"), 0xC7)   # low flags byte has bit1=1 always
        self.assertEqual(m.cpu.getf(CF), 1)
        self.assertEqual(m.cpu.getf(ZF), 1)
        self.assertEqual(m.cpu.getf(SF), 1)

    def test_push_sp_pushes_decremented(self):
        # 8086/8088 push the NEW (decremented) SP; the 286+ push the old
        # value [C Intel 80286 PRM, "differences from the 8086"].
        m = run([0x54, 0xF4], SP=0x0100, SS=0x0200)          # PUSH SP (0x54)
        self.assertEqual(m.cpu.r["SP"], 0x00FE)
        self.assertEqual(m.mem.pread16(0x20FE), 0x00FE)

    def test_pushf_upper_bits_read_as_ones(self):
        # 8086/8088 FLAGS bits 12-15 always read 1 [C]: the standard
        # 8086-vs-286 probe must see F000h after trying to clear them.
        code = [0x9C, 0x58,             # PUSHF; POP AX
                0x25, 0xFF, 0x0F,       # AND AX,0FFFh
                0x50, 0x9D,             # PUSH AX; POPF
                0x9C, 0x58,             # PUSHF; POP AX
                0xF4]
        m = run(code, SP=0x0100, SS=0x0200)
        self.assertEqual(m.cpu.r["AX"] & 0xF000, 0xF000)
        self.assertEqual(m.cpu.r["AX"] & 0x002A, 0x0002)    # bit1=1, bits3/5=0

    def test_int_pushes_flags_image(self):
        # INT pushes the same FLAGS image as PUSHF (upper nibble set) [C]
        m = make([0xCD, 0x20], SP=0x0100, SS=0x0200)       # INT 20h
        m.mem.set_ivt(0x20, 0x0000, 0x0300)
        m.mem.pwrite8(0x3000, 0xF4)
        m.run(10)
        self.assertEqual(m.mem.pread16(0x20FE) & 0xF002, 0xF002)
        self.assertEqual(m.cpu.f & 0xF000, 0)               # internal stays clean

    def test_cbw_cwd(self):
        m = run([0xB0, 0x80, 0x98, 0xF4])                   # AL=0x80; CBW
        self.assertEqual(m.cpu.r["AX"], 0xFF80)
        m = run([0xB8, 0x00, 0x80, 0x99, 0xF4])             # AX=0x8000; CWD
        self.assertEqual(m.cpu.r["DX"], 0xFFFF)

    def test_xlat(self):
        m = make([0xD7, 0xF4], AX=0x03, BX=0x0010, SI=0x0003, DS=0x0100)
        m.mem.pwrite8(0x1013, 0x77)
        m.run(100)
        self.assertEqual(m.cpu.get8("AL"), 0x77)

    def test_xchg_ax_reg(self):
        m = run([0x93, 0xF4], AX=1, BX=2)                   # XCHG AX,BX
        self.assertEqual(m.cpu.r["AX"], 2)
        self.assertEqual(m.cpu.r["BX"], 1)


class TestIntEdges(unittest.TestCase):
    def _machine_with_int21_handler(self):
        m = M19()
        m.mem.pwrite16(0x21 * 4, 0x0050)          # IVT[0x21] = 9000:0050
        m.mem.pwrite16(0x21 * 4 + 2, 0x9000)
        m.mem.load_bytes(0x9000, 0x0050, bytes([0xCF]))   # handler: IRET
        return m

    def test_int_pushes_and_clears_if(self):
        m = self._machine_with_int21_handler()
        m.cpu.setf(IF_, True)
        m.load(0x0100, 0x0000, bytes([0xCD, 0x21, 0xB0, 0x7E, 0xF4]))
        m.run(200)
        # INT 0x21 at 0100:0000 returns to 0100:0002 -> MOV AL,0x7E runs
        self.assertEqual(m.cpu.get8("AL"), 0x7E)
        self.assertEqual((m.cpu.sreg["CS"], m.cpu.ip), (0x0100, 0x0005))  # +HLT
        self.assertEqual(m.cpu.getf(IF_), 1)             # restored by IRET

    def test_into_taken_only_when_of_set(self):
        def build():
            m = M19()
            m.mem.pwrite16(4 * 4, 0x0060)         # IVT[4] = 9000:0060
            m.mem.pwrite16(4 * 4 + 2, 0x9000)
            m.mem.load_bytes(0x9000, 0x0060, bytes([0xB0, 0x5A, 0xCF]))
            return m
        m = build()
        m.cpu.setf(OF, True)
        m.load(0x0100, 0x0000, bytes([0xCE, 0xF4]))
        m.run(200)
        self.assertEqual(m.cpu.get8("AL"), 0x5A)         # INTO fired
        m2 = build()
        m2.cpu.setf(OF, False)
        m2.load(0x0100, 0x0000, bytes([0xCE, 0xF4]))
        m2.run(200)
        self.assertEqual(m2.cpu.get8("AL"), 0x00)        # not taken


if __name__ == "__main__":
    unittest.main()
