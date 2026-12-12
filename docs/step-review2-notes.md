# Review round 2 — error fixes + edge tests (2026-11-29)

Second full review of `m-19/m19/` after the RCR/REP round, plus a dedicated
edge-test module `tests/test_edge.py` (57 tests). Gate: 192 tests OK
(5 skipped, ROM/disk-gated), boot test still reaches the F3g stop (CS=05D1).

## Real errors found and fixed

- `cpu8088.py` FF /3,/5 (CALL/JMP far) with mod==3: fell through to a
  memory access with off=None -> TypeError. Far forms need a m16:16 memory
  operand on the 8088; now raise UnimplementedOpcode [C #UD on 8088].
- `cpu8088.py` 0x8F (POP r/m16) and 0xC6/0xC7 (MOV r/m,imm) ignored the reg
  field; only reg==0 is valid on the 8088 -> now raise [C].
- `cpu8088.py` word IN/OUT (0xE5/0xED/0xE7/0xEF): a word access reads/writes
  port AND port+1 on the 8088; the old code touched one port only. Fixed in
  all four handlers [C]. (BIOS/kernel use byte forms only — verified in the
  disassembly — so boot behavior is unchanged.)
- `organs.py` PIC8259 had no ICW state machine: any 0x21 write was taken as
  IMR, so an ICW2/ICW4 write would corrupt the mask. Now: 0x20 write with
  bit4 = ICW1 starts the sequence (ICW2 base -> 0x21, then ICW3/ICW4 as
  requested), and only afterwards does 0x21 mean OCW1/IMR [C 8259A]. Safe
  for the M19 BIOS, which never sends ICW1 (checked in the ROM disasm: it
  only writes EOI 0x20 and IMR 0x21). ack() now uses the programmed base.
- `organs.py` PIT8253 accepted modes 6/7 but tick() never counted them;
  8253 silicon aliases 6->2 and 7->3 [C datasheet], now done at program time.

## Reviewed, NOT bugs (pinned by tests instead)

- AAS (0x3F): `AX-=6; AH-=1` is algebraically exactly `AX-=0x106`
  (borrow already accounts for the AH step) — the suspected double-decrement
  does not exist. Pinned by test_aas.
- REP vs LOOP CX=0: settled in the previous round — REP tests CX first
  (CX=0 -> 0 reps), LOOP decrements first (CX=0 -> 65536). Both pinned.
- Shift counts are masked to 5 bits (`n &= 0x1F`): correct for the M19's
  NEC V20 / 80186-style core [C], pinned by test_count_masked_to_5_bits_v20.
  *Superseded:* the BIOS POST reports `CPU (i8088)` and the design spec's
  base build is the 8088, so the default now uses the full CL count;
  `CPU.shift_count_mask = 0x1F` opts into V20 masking.
- PUSH SP pushes the pre-decrement value [C 8086], pinned.
  *Superseded:* that is 286 behaviour; the 8086/8088 push the decremented
  SP. Now pinned by test_push_sp_pushes_decremented. PUSHF/INT also push
  FLAGS with bits 12-15 set, as the 8088 does.
- PIC `highest()` masking with `~imr` is correct under Python ints
  (two's-complement bit n of ~imr is the complement of bit n of imr).

## Edge coverage added (tests/test_edge.py)

- Shifts/rotates: count 0 (no flags/write), 5-bit mask, counts beyond
  operand size (ROL by 9 = by 1, RCL by 9 = identity, RCR16 by 17 =
  identity), multi-bit RCR through carry, SHL/SHR/SAR results + CF/SF/ZF,
  OF on single rotates.
- Strings: DF=1 backward, REPE CMPS / REPNE SCAS stop conditions, MOVSW /
  STOSW, SI 64K wrap within segment, SS: override on LODS.
- LOOP family: JCXZ at CX=0/1, LOOPE stopping when the body clears ZF,
  LOOPNE while ZF clear (CX=0 -> 65536 is in test_cpu.py).
- Group FF/8F/C6/C7: INC mem preserves CF, CALL/JMP r/m16, far CALL/JMP via
  memory, invalid reg-field/mod==3 forms raise.
- Word IN/OUT port+1 semantics (stubbed port map), byte forms unchanged.
- PIC: full ICW1->ICW4 sequence then IMR, vector base in ack, masking, EOI.
- PIT: mode-3 double step, latch-on-read freeze + RW=both sequence,
  count 0 = 65536, LSB-only/MSB-only write sequences, modes 6/7 aliasing,
  modes 1/5 raise PITError.
- BCD: AAA/AAS/DAA/DAS adjust edges. Mul/div: CF/OF edges, DIV by zero and
  quotient overflow -> INT 0. Flags/misc: NEG 0 and 0x80, NOT preserves
  flags, PUSHF/POPF, SAHF/LAHF (bit1 always 1), PUSH SP, CBW/CWD, XLAT,
  XCHG. INT/IRET roundtrip with IF restore, INTO only when OF set.

## Still open (from review round 1, deliberately not changed)

FE2010 I/O decode ignores A10-A15 (mirrors), keyboard ports 0x62/0x63 read
0, x87 ESC raises, 0x60-0x6F raise as 80186+/V20-only. All are loud or
documented [S]; none affect the boot path.
