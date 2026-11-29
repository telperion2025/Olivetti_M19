# Step E2 notes — remaining POST lines, decoded and confirmed live (2026-11-28)

Scope: phase E2 of `docs/step-plan-m51.md` — (a) RAM-test group decode,
(b) RT Clock ports decode + model, (c) Floppy (A:) line confirmation.
ROM references are F000:xxxx (= ROM offset xxxx, `objdump -D -b binary -m
i8086 --adjust-vma=0xC000` labels in /tmp/bios.asm).

## E2(a) — RAM-test group (F000:D515-D5E2), prints "640 kb RAM   Pass"

- D515-D522: BP=0x40 (KB counter, first 64 KB assumed good), SI =
  word at 0x40:0x72 (reset flag) − 0x1234, then 0x40:0x72 = 0.
- D526-D571: block loop. DX = 0x1000 (segment), ES = DX each iteration
  (jb back to D529); DH (high byte of DX) steps 0x00,0x10,…,0x90 and
  `cmp dh,0xA0; jb` hard-caps the test at segment 0xA000 = **640 KB**.
  Per 64 KB block (DX += 0x1000 via `add dh,0x10`):
  - D52B-D53A: word test at ES:0 — read AX, write ~AX, read back, cmp,
    write AX back; mismatch -> D60D (error report: " Fail" + AH=0x88
    extended-memory call + port 0x61 bit 2 beep + number print, then
    back to D57D).
  - D543: `call E218` — fill ES:0..0xFFFF (CX=0x8000 words) with AX=DI,
    verify each word == BX, then fill with ~DI and verify again
    (E218-E258), finally `rep stos` 0 to leave the block clear; returns
    ZF set on success (`or ax,ax` at E256).
  - On success: BP += 0x40, print CR + number (AX=BP via E5BF, BX=3) +
    " kb RAM  " (F76C) — overwrites the same line each block, so only
    the final value 640 = 0x280 stays on screen.
  - D563-D568: when DH==0x20 (256 KB mark) `call D770` — prints the
    "Parity Installed" line (see below).
- D573-D57D: SI≠0 (reset flag was set) -> print " Pass\r\n" (F6E1);
  `call D770` again, then fall through to the RT Clock test.
- D580-D59F: memory-size word 0x40:0x13 = DH*4 KB; if not 0 and not
  0x280 (640), query AH=0x88 (extended memory) via D801; store at
  0x40:0x13.
- D5A2-D5E2: parity-latch group — port 0x61 bit 4 cleared, port 0x63 = 0;
  then for 6 segments (CL=6, AX rotated/anded with 0x3FF) `call D5E4`:
  save DS:0, write 0, read back, `in 0x61` & 0x80 (parity-check latch),
  write 1, read, check again, restore. Any latch trip -> D5D4 (set port
  0x61 bit 4, port 0x63 = 1, print the error string at D989); clean ->
  print the installed string at D976 and continue to D64E.
  Our emulator's port 0x61 bit 7 never trips, so the line renders as
  "Parity Installed" — matches the live POST screen.

Live confirmation: POST row 9 = "640 kb RAM   Pass", row 10 =
"Parity Installed" (asserted in TestPostRenderE1d).

## E2(b) — RT Clock line (F000:D64E-D6C9), prints "RT Clock     Pass"

Despite the name this is the **PIT rate test** (gated by INT 1Ah AH=1,
which just zeroes the BIOS tick counter):

- D64E-D659: BX=CX=0; INT 1Ah AH=1; print "RT Clock    " (F73D).
- D65C-D664: AL=0x34 (ch0, lsb+msb, mode 2), DX=0x40 -> `call E1A9`;
  jne -> fail.
- D666-D682: port 0x61 speaker gate — save in BX, set bit 0 / clear bit 1,
  OUT; AL=0xB4 (ch2, mode 2), DX=0x42 -> `call E1A9` (ch2 runs with the
  speaker gate open); restore port 0x61 = BX & 0xFC; jne -> fail.
  (Our PIT assumes gates high, so the gate toggle is a no-op for timing.)
- D684-D69C: restore ch0 mode 3 count 0 (IRQ0 at 18.2 Hz) and ch2 mode 3
  count 0x254 (speaker).
- D6A0-D6C9: fail path — " Fail" (F6E9) + suffix from table F746+
  (AH&0xF)*4: ":LO" (F74A, delta < 10), ":HI" (F74E, delta > 30), ":NR"
  (F752, phase-1/2 no-convergence AH=0x93 -> "3" -> F752+... ). Success
  -> " Pass\r\n".

E1A9 (F000:E1A9-E217) per channel (AL = control word, DX = data port):
- phase 1 (E1AB-E1CC): program count 0x0100, then latch+read lo/hi in a
  LOOP, ANDing every observed value into BX until BX==0 (counter must
  free-run through values with every bit seen 0); timeout -> AH=0x93.
- phase 2 (E1CD-E1EC): program count 0 (=65536), latch+read until
  OR == 0xFFFF; timeout -> AH=0x93.
- phase 3 (E1ED-E217): latch, IN lo/IN hi -> BX; latch again, IN lo/IN
  hi -> CX; `sub bx,cx` = PIT ticks elapsed between the two latch
  commands (only 2 INs + 3 MOV/AND + 1 OUT between them); require
  **0x0A <= BX <= 0x1E**, else AH=0x92 (>0x1E, ":HI") or AH=0x91
  (<0x0A, ":LO"); AH=0 on success.

### Root cause of the live "Fail:LO" and the fix (commit f2ecff2)

Probe evidence (per-instruction cycle dump around the ch2 call):
latch1 captured cnt=0xFFCB at cycle 413210, latch2 captured 0xFFC2 at
cycle 413248 — only 38 CPU cycles between the two `OUT 0x43`, i.e. 9 PIT
ticks (4 cycles/tick), one short of the 0x0A floor. The span holds
IN(3) + MOV(4) + IN(3) + MOV(4) + MOV(4) + AND(4) + OUT(16): the two
`IN AL,(DX)` (opcode 0xEC) were priced **3 cycles** because the cycle
model's port-I/O surcharge only covered 0xE4-0xE7 (imm8-port forms) and
0x6C-0x6F, missing the DX-port forms 0xEC-0xEF. On a real 8088 IN/OUT
via DX pay the same bus turnaround (~12+ cycles), giving ~48-62 cycles
= 12-15 ticks, inside [0x0A,0x1E].

Fix: `cpu8088.py` portio range extended to `0xE4-0xE7 or 0xEC-0xEF or
0x6C-0x6F`. With it, the phase-3 delta measures 15 ticks for both the
ch0 and ch2 legs and POST renders **"RT Clock     Pass"**.

Tests: `tests/test_cpu.py` TestPortIOCycleModel (imm8 and DX forms both
pay 2+ilen+12; BIOS F000:E1ED-E205 replayed on ch2 lands BX in
[0x0A,0x1E]); TestPostRenderE1d expected screen updated to
"RT Clock     Pass". Suite: 119 tests OK (5 skipped).

## E2(c) — Floppy (A:) line (F000:E494-E4D5), prints "Floppy (A:)  Ready"

- E494-E497: print "Floppy (A:) " (F77A).
- E49A-E4B9: BP=3 retries — INT 13h AH=02, AL=1 sector, CX=0001 (track 0
  head 0 sector 1), DX=0 (drive A:), ES:BX=0000:7C00 — the boot-sector
  read. CF clear (jae E4C0) = success; after 3 failures print
  " Not Ready\r\n" (F787), on success print " Ready\r\n" (F78B).
- E4C6-E4D5: delay (E5F0), CLI, SS=0x30 SP=0x0100, STI, **INT 19h**
  (boot-strap) — so this POST line is literally the boot read that F1
  traced byte-for-byte; "Floppy (A:)  Ready" on the live screen confirms
  the FDC+DMA path end-to-end.

Live confirmation: POST row 14 = "Floppy (A:)  Ready" (asserted in
TestPostRenderE1d).

## POST screen after E2 (all asserted in TestPostRenderE1d)

```
Resident Diagnostics
Rev 3.62

CPU (i8088)  Pass
ROM Module   Pass
DMA Timer    Pass
DMA Control  Pass
Interrupts   Pass
640 kb RAM   Pass
Parity Installed
RT Clock     Pass
Kb fail                  <- D4(c) pending: scanner/scancode injection
Floppy (A:)  Ready
Boot-Strap...
```
