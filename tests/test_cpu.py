# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""M5.1a conformance tests — 8088 CPU core.

Every test cites its source: the base 8088 instruction semantics are iAPX
86/88 / IBM PC-XT doctrine [C]; hand-computed vectors below. Run from m-19/:
python3 -m unittest discover -s tests -v
"""
import unittest
from m19 import M19, Memory, CPU


def fresh(seg=0x0100, off=0x0000):
    m = M19()
    return m


class TestALU(unittest.TestCase):
    def _run(self, code, **regs):
        m = M19()
        m.load(0x0100, 0x0000, code, **regs)
        m.run(1000)
        return m.cpu

    def test_add_ax_imm_sets_carry(self):
        # ADD AX, 0x0001 with AX=0xFFFF -> 0x0000, CF=1 ZF=1
        c = self._run(bytes([0x05, 0x01, 0x00, 0xF4]), AX=0xFFFF)
        self.assertEqual(c.r["AX"], 0)
        self.assertEqual(c.getf(0), 1)  # CF
        self.assertEqual(c.getf(6), 1)  # ZF

    def test_add_of_flag_signed_overflow(self):
        # ADD AX, 0x7FFF with AX=0x0001 -> 0x8000: OF=1 SF=1
        c = self._run(bytes([0x05, 0xFF, 0x7F, 0xF4]), AX=0x0001)
        self.assertEqual(c.r["AX"], 0x8000)
        self.assertEqual(c.getf(11), 1)  # OF
        self.assertEqual(c.getf(7), 1)   # SF

    def test_sub_ax_imm_borrow(self):
        # SUB AX, 0x0005 with AX=0x0003 -> 0xFFFE, CF=1
        c = self._run(bytes([0x2D, 0x05, 0x00, 0xF4]), AX=0x0003)
        self.assertEqual(c.r["AX"], 0xFFFE)
        self.assertEqual(c.getf(0), 1)

    def test_adc_uses_carry_in(self):
        # STC; ADC AX, 0 -> AX=1
        c = self._run(bytes([0xF9, 0x15, 0x00, 0x00, 0xF4]), AX=0)
        self.assertEqual(c.r["AX"], 1)

    def test_cmp_no_writeback(self):
        # CMP AX, 5 with AX=5: ZF set, AX unchanged
        c = self._run(bytes([0x3D, 0x05, 0x00, 0xF4]), AX=5)
        self.assertEqual(c.r["AX"], 5)
        self.assertEqual(c.getf(6), 1)

    def test_alu_rm_reg_direction(self):
        # ADD [BX], AX (00 e0 = mod3 rm=AX reg=AX): 2+3=5
        c = self._run(bytes([0x01, 0xC0, 0xF4]), AX=2)  # modrm C0: reg=AX rm=AX
        self.assertEqual(c.r["AX"], 4)  # ADD AX,AX = 2+2
        # 0x03 C0: ADD AX, AX (reg <- reg+rm)
        c = self._run(bytes([0x03, 0xC0, 0xF4]), AX=7)
        self.assertEqual(c.r["AX"], 14)

    def test_group1_add_rm8_imm(self):
        # 80 07 05: ADD [BX], imm8 (mod0 rm=BX): mem[DS:BX] += 5
        c = self._run(bytes([0x80, 0x07, 0x05, 0xF4]), AX=0, BX=0x200)
        m = c.mem
        self.assertEqual(m.read8(c.sreg["DS"], 0x200), 5)

    def test_neg(self):
        # F7 D8: NEG AX with AX=5 -> 0xFFFB, CF=1
        c = self._run(bytes([0xF7, 0xD8, 0xF4]), AX=5)
        self.assertEqual(c.r["AX"], 0xFFFB)
        self.assertEqual(c.getf(0), 1)

    def test_inc_dec8_preserve_carry(self):
        # [C] INC/DEC never affect CF. GETTHISDRV (DOS) relies on this:
        # CMP NUMIO,AL leaves CF=0; DEC AL must not turn it into "bad drive".
        # STC; MOV AL,0; DEC AL -> AL=FF, CF still 1
        c = self._run(bytes([0xF9, 0xB0, 0x00, 0xFE, 0xC8, 0xF4]))
        self.assertEqual(c.r["AX"] & 0xFF, 0xFF)
        self.assertEqual(c.getf(0), 1)
        # CLC; MOV AL,FF; INC AL -> AL=00, CF still 0 (and ZF set)
        c = self._run(bytes([0xF8, 0xB0, 0xFF, 0xFE, 0xC0, 0xF4]))
        self.assertEqual(c.r["AX"] & 0xFF, 0)
        self.assertEqual(c.getf(0), 0)
        self.assertEqual(c.getf(6), 1)


class TestMovJumps(unittest.TestCase):
    def _run(self, code, **regs):
        m = M19()
        m.load(0x0100, 0x0000, code, **regs)
        m.run(1000)
        return m.cpu

    def test_mov_reg_imm_and_reg_rm(self):
        # B8 34 12 (MOV AX,1234); 89 07 (MOV [BX],AX)
        c = self._run(bytes([0xB8, 0x34, 0x12, 0x89, 0x07, 0xF4]), BX=0x300)
        self.assertEqual(c.r["AX"], 0x1234)
        self.assertEqual(c.mem.read16(c.sreg["DS"], 0x300), 0x1234)

    def test_jz_taken_and_not_taken(self):
        # CMP AX,AX (3B C0); JZ +2 (74 02); MOV AL,1 (B0 01); JMP short -? ...
        # taken: 3B C0 74 02 B0 01 B3?? -> after JZ skip MOV AL,1; HLT
        c = self._run(bytes([0x3B, 0xC0, 0x74, 0x02, 0xB0, 0x01, 0xF4]))
        self.assertEqual(c.get8("AL"), 0)  # JZ taken, MOV skipped
        # not taken: CMP AX,1 with AX=2
        c = self._run(bytes([0x3D, 0x01, 0x00, 0x74, 0x02, 0xB0, 0x01, 0xF4]), AX=2)
        self.assertEqual(c.get8("AL"), 1)

    def test_call_ret(self):
        # E8 03 00 (CALL +3); F4 (HLT) at +5... layout:
        # 0: E8 03 00  3: B3?? no: 3: F4 (never reached? no—CALL returns here)
        # 3: F4? Let's: 0: E8 03 00  3: F4  4: B0 42  6: C3
        # CALL pushes return IP=3, jumps to IP=3+3=6 -> C3 RET -> back to 3 -> HLT
        # AL must be 0x42 only if we put MOV before RET... simpler:
        # 0: E8 03 00  3: F4  4: B0 42 6: F4 7: C3
        # return IP = 3, target = 4+3 = 7? off by ip arithmetic — compute:
        # after E8 fetch, ip=3, rel=+3 -> target 6.
        code = bytes([0xE8, 0x03, 0x00,   # 0: CALL 6
                      0xF4,               # 3: HLT (back here after RET)
                      0xB0, 0x42,        # 4: MOV AL,42h (skipped marker)
                      0xB0, 0x07, 0xC3])  # 6: MOV AL,7; 8: RET
        c = self._run(code)
        self.assertEqual(c.get8("AL"), 7)

    def test_loop(self):
        # XOR CX,CX is 0; MOV CX,5 (B9 05 00); 2: INC AX (0x40); LOOP -3 (E2 FD)
        c = self._run(bytes([0xB9, 0x05, 0x00, 0x40, 0xE2, 0xFD, 0xF4]))
        self.assertEqual(c.r["AX"], 5)
        self.assertEqual(c.r["CX"], 0)

    def test_loop_cx0_means_65536(self):
        # LOOP decrements CX BEFORE testing it, so CX=0 -> 65536 iterations
        # [C 8086 LOOP quirk; unlike REP, which tests first]. LOOP $ (E2 FE)
        # with CX=0: 65536 executions, then falls through to HLT (F4).
        m = M19()
        m.load(0x0100, 0x0000, bytes([0xE2, 0xFE, 0xF4]), CX=0)
        m.run(70000)
        c = m.cpu
        self.assertEqual(c.r["CX"], 0)
        self.assertEqual(c.steps, 65537)   # 65536 x LOOP + 1 x HLT


class TestModrmDefaultSeg(unittest.TestCase):
    # mod=00 rm=110 is a direct address and defaults to DS [C]; the SS
    # default applies only to BP-based encodings (rm=010/011/110 with
    # mod!=00). Regression for the M19 BIOS teletype path F000:F4D9/F4AE
    # (MOV/CMP DL,[0x4A]) reading SS:0x4A instead of the BIOS data DS:0x4A.
    def test_direct_address_uses_ds_not_ss(self):
        m = M19()
        m.mem.pwrite8(0x02234, 0xAA)  # DS:0x1234 (DS=0x0100)
        m.mem.pwrite8(0x03234, 0xBB)  # SS:0x1234 (SS=0x0200)
        m.load(0x0100, 0x0000, bytes([0x8A, 0x16, 0x34, 0x12, 0xF4]), DS=0x0100, SS=0x0200)
        m.run(100)
        self.assertEqual(m.cpu.get8("DL"), 0xAA)

    def test_direct_address_uses_ds_not_ss_word(self):
        m = M19()
        m.mem.pwrite16(0x02234, 0xBEEF)  # DS:0x1234
        m.mem.pwrite16(0x03234, 0x1234)  # SS:0x1234
        m.load(0x0100, 0x0000, bytes([0x8B, 0x06, 0x34, 0x12, 0xF4]), DS=0x0100, SS=0x0200)
        m.run(100)
        self.assertEqual(m.cpu.r["AX"], 0xBEEF)

    def test_direct_address_honours_segment_override(self):
        m = M19()
        m.mem.pwrite8(0x02234, 0xAA)  # DS:0x1234 (DS=0x0100)
        m.mem.pwrite8(0x04234, 0xCC)  # CS:0x1234 (CS=0x0300)
        m.load(0x0300, 0x0000, bytes([0x2E, 0x8A, 0x16, 0x34, 0x12, 0xF4]), DS=0x0100)
        m.run(100)
        self.assertEqual(m.cpu.get8("DL"), 0xCC)

    def test_bp_displacement_still_uses_ss(self):
        m = M19()
        m.mem.pwrite8(0x02014, 0xBB)  # SS:0x0014 (SS=0x0200, BP=0x0010)
        m.mem.pwrite8(0x01014, 0xAA)  # DS:0x0014 (must not be read)
        m.load(0x0100, 0x0000, bytes([0x8A, 0x56, 0x04, 0xF4]), DS=0x0100, SS=0x0200, BP=0x0010)
        m.run(100)
        self.assertEqual(m.cpu.get8("DL"), 0xBB)


class TestStrings(unittest.TestCase):
    def _run(self, code, **regs):
        m = M19()
        m.load(0x0100, 0x0000, code, **regs)
        m.run(5000)
        return m.cpu

    def test_rep_stosb(self):
        # fill ES:DI.. with AL, CX=0x10 bytes
        c = self._run(bytes([0xF3, 0xAA, 0xF4]), AX=0x2A2A, DI=0x500, CX=0x10)
        for i in range(0x10):
            self.assertEqual(c.mem.read8(c.sreg["ES"], 0x500 + i), 0x2A)
        self.assertEqual(c.r["DI"], 0x510)

    def test_rep_movsb(self):
        # copy 8 bytes DS:SI -> ES:DI
        c = self._run(bytes([0xF3, 0xA4, 0xF4]), SI=0x1000, DI=0x2000, CX=8)
        for i in range(8):
            self.assertEqual(
                c.mem.read8(c.sreg["ES"], 0x2000 + i),
                c.mem.read8(c.sreg["DS"], 0x1000 + i))
        self.assertEqual(c.r["DI"], 0x2008)

    def test_rep_movsb_cx0_means_zero_iterations(self):
        # REP tests CX BEFORE each iteration: CX=0 -> zero copies [C Intel
        # 8086/8088 REP; the real MSDOS.SYS parser at 019E:0x2EB5 runs
        # `rep stosb` with CX=0 on every "X.YYY\0" filename parse and must
        # not clobber memory]. The CX=0 -> 65536 quirk is LOOP's, not REP's
        # (see test_loop_cx0_means_65536).
        m = M19()
        m.load(0x0100, 0x0000, bytes([0xF3, 0xA4, 0xF4]), SI=0x1000, DI=0x2000, CX=0)
        m.mem.pwrite8(0x1000, 0x77)
        m.mem.pwrite8(0x2000, 0x00)
        m.run(5000)
        c = m.cpu
        self.assertEqual(c.r["CX"], 0)
        self.assertEqual(c.r["SI"], 0x1000)     # untouched
        self.assertEqual(c.r["DI"], 0x2000)     # untouched
        self.assertEqual(c.mem.pread8(0x2000), 0x00)  # nothing copied

    def test_rep_movsb_small_cx_unchanged(self):
        # control: CX=3 still copies exactly 3 bytes
        c = self._run(bytes([0xF3, 0xA4, 0xF4]), SI=0x1000, DI=0x2000, CX=3)
        self.assertEqual(c.r["DI"], 0x2003)
        self.assertEqual(c.r["CX"], 0)

    def test_repe_cmpsb_stops_on_mismatch(self):
        # compare two 8-byte buffers differing at byte 5; CX should stop at 2
        m = M19()
        # buffers at 0x3000/0x4000 (NOT 0x1000: that is the CS base of the
        # program itself — first draft collided with its own code)
        m.load(0x0100, 0x0000, bytes([0xF3, 0xA6, 0xF4]), SI=0x3000, DI=0x4000, CX=8)
        m.mem.load_bytes(0x0000, 0x3000, bytes([1, 2, 3, 4, 5, 0xAA, 7, 8]))
        m.mem.load_bytes(0x0000, 0x4000, bytes([1, 2, 3, 4, 5, 0xBB, 7, 8]))
        m.run(5000)
        c = m.cpu
        self.assertEqual(c.r["CX"], 2)  # matched 6 bytes, stopped after the mismatch at index 5
        self.assertEqual(c.getf(6), 0)  # ZF clear


class TestMulDiv(unittest.TestCase):
    def _run(self, code, **regs):
        m = M19()
        m.load(0x0100, 0x0000, code, **regs)
        m.run(1000)
        return m.cpu

    def test_mul8(self):
        # F6 E1: MUL CL with AL=0x10 CL=0x10 -> AX=0x100; AH!=0 so CF=OF=1 [C]
        c = self._run(bytes([0xF6, 0xE1, 0xF4]), AX=0x10, CX=0x10)
        self.assertEqual(c.r["AX"], 0x100)
        self.assertEqual(c.getf(0), 1)
        # small product: AL=0x10 CL=0x02 -> AX=0x20, AH=0 -> CF=0
        c = self._run(bytes([0xF6, 0xE1, 0xF4]), AX=0x10, CX=0x02)
        self.assertEqual(c.r["AX"], 0x20)
        self.assertEqual(c.getf(0), 0)

    def test_imul_signed_negative(self):
        # F7 EB: IMUL BX with AX=-3 BX=5 -> DX:AX = -15 (DX=0xFFFF AX=0xFFF1)
        c = self._run(bytes([0xF7, 0xEB, 0xF4]), AX=0xFFFD, BX=5)
        self.assertEqual(c.r["AX"], 0xFFF1)
        self.assertEqual(c.r["DX"], 0xFFFF)
        self.assertEqual(c.getf(0), 0)  # -15 fits in 16 bits: no overflow

    def test_div16(self):
        # F7 F1: DIV CX with DX:AX=0x00012345 CX=0x100 -> AX=0x123 DX=0x45
        c = self._run(bytes([0xF7, 0xF1, 0xF4]), AX=0x2345, DX=1, CX=0x100)
        self.assertEqual(c.r["AX"], 0x123)
        self.assertEqual(c.r["DX"], 0x45)

    def test_idiv_truncates_toward_zero(self):
        # F7 F9: IDIV CX with DX:AX=-7 CX=2 -> q=-3 r=-1 (AX=0xFFFD DX=0xFFFF)
        c = self._run(bytes([0xF7, 0xF9, 0xF4]), AX=0xFFF9, DX=0xFFFF, CX=2)
        self.assertEqual(c.r["AX"], 0xFFFD)
        self.assertEqual(c.r["DX"], 0xFFFF)

    def test_div_by_zero_interrupts(self):
        m = M19()
        m.load(0x0100, 0x0000, bytes([0xF6, 0xF1, 0xF4]), AX=1, CX=0)  # DIV CL
        # vector 0 handler: HLT-ish marker: point IVT0 at F000:0000 with 0xF4
        m.mem.set_ivt(0, 0x0000, 0xF000)
        m.mem.pwrite8(0xF0000, 0xF4)
        m.run(1000)
        self.assertTrue(m.cpu.halted)
        self.assertEqual(m.cpu.sreg["CS"], 0xF000)


class TestShifts(unittest.TestCase):
    def _run(self, code, **regs):
        m = M19()
        m.load(0x0100, 0x0000, code, **regs)
        m.run(1000)
        return m.cpu

    def test_shl_ax_1(self):
        # D1 E0: SHL AX,1 with 0x8000 -> 0, CF=1 ZF=1
        c = self._run(bytes([0xD1, 0xE0, 0xF4]), AX=0x8000)
        self.assertEqual(c.r["AX"], 0)
        self.assertEqual(c.getf(0), 1)

    def test_sar_preserves_sign(self):
        # D1 F8: SAR AX,1 with 0x8000 -> 0xC000, CF=0
        c = self._run(bytes([0xD1, 0xF8, 0xF4]), AX=0x8000)
        self.assertEqual(c.r["AX"], 0xC000)
        self.assertEqual(c.getf(0), 0)

    def test_ror8_by_cl(self):
        # D2 C8: ROR AL,CL with AL=0x81 CL=1 -> 0xC0, CF=0 (msb out=1->CF set)
        # 0x81 ror1 = 0xC0; CF = LSB of original = 1
        c = self._run(bytes([0xD2, 0xC8, 0xF4]), AX=0x81, CX=1)
        self.assertEqual(c.get8("AL"), 0xC0)
        self.assertEqual(c.getf(0), 1)

    def test_rol8_cf(self):
        # D0 C0: ROL AL,1 with AL=0x80 -> 0x01, CF=1 (bit7 rotated out)
        c = self._run(bytes([0xD0, 0xC0, 0xF4]), AX=0x80)
        self.assertEqual(c.get8("AL"), 0x01)
        self.assertEqual(c.getf(0), 1)

    def test_rcl8_cf(self):
        # D0 D0: RCL AL,1 with AL=0x80, CF=1 -> 0x01, CF=1 (old MSB out)
        m = M19()
        m.load(0x0100, 0x0000, bytes([0xD0, 0xD0, 0xF4]), AX=0x80)
        m.cpu.setf(0, True)
        m.run(1000)
        c = m.cpu
        self.assertEqual(c.get8("AL"), 0x01)
        self.assertEqual(c.getf(0), 1)

    def test_rcr8_cf_rotated_out_bit(self):
        # D0 D8: RCR AL,1. CF must become the bit rotated OUT of the bottom
        # (old bit0), not the old CF. Regression: code used r&sign (old CF).
        # AL=0x01, CF=0 -> AL=0x00, CF=1
        m = M19()
        m.load(0x0100, 0x0000, bytes([0xD0, 0xD8, 0xF4]), AX=0x01)
        m.cpu.setf(0, False)
        m.run(1000)
        self.assertEqual(m.cpu.get8("AL"), 0x00)
        self.assertEqual(m.cpu.getf(0), 1)
        # AL=0x80, CF=1 -> AL=0xC0, CF=0 (old bit0 was 0)
        m = M19()
        m.load(0x0100, 0x0000, bytes([0xD0, 0xD8, 0xF4]), AX=0x80)
        m.cpu.setf(0, True)
        m.run(1000)
        self.assertEqual(m.cpu.get8("AL"), 0xC0)
        self.assertEqual(m.cpu.getf(0), 0)

    def test_rcr8_by_cl_2(self):
        # D2 D8: RCR AL,CL with AL=0x05, CL=2, CF=0 -> AL=0x81, CF=0 (bit1 out)
        c = self._run(bytes([0xD2, 0xD8, 0xF4]), AX=0x05, CX=2)
        self.assertEqual(c.get8("AL"), 0x81)
        self.assertEqual(c.getf(0), 0)


class TestInterrupts(unittest.TestCase):
    def test_int_and_iret(self):
        m = M19()
        # CD 21 (INT 21h) then F4
        m.load(0x0100, 0x0000, bytes([0xCD, 0x21, 0xF4]))
        # handler at F000:0100: B0 7F (MOV AL,7Fh) CF (IRET)
        m.mem.set_ivt(0x21, 0x0100, 0xF000)
        m.mem.load_bytes(0xF000, 0x0100, bytes([0xB0, 0x7F, 0xCF]))
        m.run(1000)
        c = m.cpu
        self.assertEqual(c.get8("AL"), 0x7F)
        self.assertTrue(c.halted)
        self.assertEqual(c.sreg["CS"], 0x0100)  # back in user code

    def test_pic_irq0_via_pit(self):
        m = M19()
        # STI; HLT; handler marks AL=1
        m.load(0x0100, 0x0000, bytes([0xFB, 0xF4]))
        m.mem.set_ivt(8, 0x0100, 0xF000)  # IRQ0 -> vector 08h [C] PC doctrine
        m.mem.load_bytes(0xF000, 0x0100, bytes([0xB0, 0x01, 0xCF]))
        # program ch0 mode 2 count 1 through the real ports [C 8253]
        m.pit.port_write(0x43, 0x34)   # ch0, lsb+msb, mode 2
        m.pit.port_write(0x40, 1)
        m.pit.port_write(0x40, 0)
        m.run(1000)
        self.assertEqual(m.cpu.get8("AL"), 1)


class TestPortIOCycleModel(unittest.TestCase):
    """E2(b): all four IN/OUT forms pay the port-I/O bus cost in the cycle
    model. The M19 BIOS RT-clock test (ROM F000:E1A9 phase 3) latches a PIT
    channel twice with only two IN (DX) between the latch commands and
    requires the tick delta in [0x0A, 0x1E]; with the DX forms (0xEC-0xEF)
    priced at zero port cost the delta collapses to 9 ticks -> "Fail:LO"
    (docs/step-e2-notes.md)."""

    def _one(self, code, **regs):
        m = M19()
        m.load(0x0100, 0x0000, code, **regs)
        m.cpu.step()
        return m.cpu

    def test_in_out_imm8_pay_portio(self):
        c = self._one(bytes([0xE4, 0x42]))            # IN AL,0x42
        self.assertEqual(c.last_cycles, 2 + 2 + 12)
        c = self._one(bytes([0xE6, 0x43, 0x00]))      # OUT 0x43,AL
        self.assertEqual(c.last_cycles, 2 + 2 + 12)

    def test_in_out_dx_pay_portio(self):
        c = self._one(bytes([0xEC]), DX=0x42)         # IN AL,(DX)
        self.assertEqual(c.last_cycles, 2 + 1 + 12)
        c = self._one(bytes([0xEE]), DX=0x42)         # OUT (DX),AL
        self.assertEqual(c.last_cycles, 2 + 1 + 12)

    def test_pit_latch_pair_delta_in_bios_window(self):
        # ROM F000:E1ED-E205 replayed on ch2 (AL=0xB4 ctrl, DX=0x42):
        # program mode 2 count 0, then latch / IN,IN / latch / IN,IN /
        # SUB CX,BX must land in [0x0A, 0x1E] ticks [C, real-BIOS decode]
        m = M19()
        code = bytes([
            0xB4, 0xB4,             # mov ah,0xB4   (ch2, lsb+msb, mode 2)
            0xBA, 0x42, 0x00,       # mov dx,0x42
            0x8A, 0xC4,             # mov al,ah
            0xE6, 0x43,             # out 0x43,al
            0x32, 0xC0,             # xor al,al
            0xEE,                   # out (dx),al   (lo)
            0xEE,                   # out (dx),al   (hi; count 0 = 65536)
            0x8A, 0xC4, 0x24, 0xC0, 0xE6, 0x43,   # latch ch2
            0xEC, 0x8A, 0xD8,       # in al,(dx); mov bl,al
            0xEC, 0x8A, 0xF8,       # in al,(dx); mov bh,al
            0x8A, 0xC4, 0x24, 0xC0, 0xE6, 0x43,   # latch ch2 again
            0xEC, 0x8A, 0xC8,       # in al,(dx); mov cl,al
            0xEC, 0x8A, 0xE8,       # in al,(dx); mov ch,al
            0x2B, 0xD9,             # sub bx,cx
            0xF4,                   # hlt
        ])
        m.load(0x0100, 0x0000, code)
        m.run(1000)
        c = m.cpu
        self.assertTrue(c.halted)
        self.assertGreaterEqual(c.r["BX"], 0x0A)
        self.assertLessEqual(c.r["BX"], 0x1E)
