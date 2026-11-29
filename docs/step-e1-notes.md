# M5.1b2 step E1(a) — INT 10h print path decode (2026-11-28)

Step plan E1(a): decode which INT 10h functions the BIOS print routine uses
and where cursor state lives. Method [S]: probe to the park (exact-state
period 858 at F000:F5D1), full 2-period instruction trace, INT 10h call log,
watch on BIOS data 0x400-0x470, ROM scans/dumps. ROM offset = (F0000+IP) & 0x3FFF.

## The print path (all in BIOS ROM — the emulator only provides video ports)

- POST print routine **F000:E554-E56A** (ROM 0x2554): `PUSH AX,BX,SI,F; CLD;
  MOV BL,1; LODSB; OR AL,AL; JZ done; MOV AH,0E; INT 10h (at E562, caller
  E564); JMP loop` — prints a NUL-terminated string at DS:SI via teletype.
- INT 10h entry/dispatch: **F000:F59C** (STI; CMP AH,0x0F; dispatch via
  `CS: CALL [BP+0xF045]` at F5D2); tail **F000:F5D1-F5DC** = CLD; CALL
  [BP+0xF045]; POP BP/SI/DI/DS/ES; **IRET at F5DC**. F5D1 is inside every
  INT 10h call, not a loop.
- Per park cycle the BIOS calls (INT 10h log): **AH=0E** (teletype, from
  E564), **AH=0A** (write char at cursor, F4AC), **AH=02** (set cursor,
  F4C7/F4E4), **AH=08** (read char/attr at cursor, F4D2 -> F3E0
  `ES: MOV AX,[DI]`), **AH=06** (scroll up 1 line, F4E4 -> scroll body
  F318-F326 -> block copy **F32A-F34F** in B800 + space fill F35E-F38C).
- Teletype bottom-row handling: **F000:F4A0-F4EE** (ROM 0x34A0-0x34EE):
  CR/BS dispatch, write char, col++ vs [0x44A]; at bottom row walks DL and
  loops through AH=02/AH=08/AH=06 (`F4E6: OR DL,DL; JZ F4DC`, `F4EA: DEC
  DL; JMP F4B6`).
- Video-RAM checksum loop **F000:F61B-F63B** (`ES: MOV AL,[DI]; INC BX; CALL;
  DEC CX; JZ; ...; LOOP F61B` via F63B `JZ F61B`) also runs per cycle.
- Another inner loop: **F000:F43F-F443** (`LOOP F43F`, CX=1).

## BIOS video data (0x40 segment) — watched writes

0x449 mode (=0x01, 40-col), 0x44A cols (=0x28=40, mode-set stores from ROM
table CS:[SI+0xF11C] at F1FC), 0x44C page size (=0x0800, from table
CS:[SI+0xF114] stored at F207), 0x44E page offset (=0, page 0), 0x450
cursor pos per page (8 words; =0x1800 = row 24 col 0 at the park), 0x460
cursor shape, 0x462 active page, 0x465/0x466 mode/color. Mode set:
F1D0-F240 (ROM 0x31D0-0x3240) — writes mode to 0x3D8, color to 0x3D9,
programs CRTC via 0x3D4/0x3D5, clears 8 cursor slots, stores cols/page size.

## Video port traffic per printed char (the emulator's surface)

`IN 3D8` twice at F000:F620/F621 (helper F61C: CLI; MOV DX,3D8; IN; IN;
MOV DX,3DB; MOV AH,AL; OR AL,BL; OUT DX,AL), `OUT 3DB` = 0x84/0x85 at F629,
`OUT 3D4`=0x0E/0x0F + `OUT 3D5`=cursor hi/lo at F000:F2F9/F2FD (DX from
`MOV DX,[0x0063]`). Our model returns the static mode register for IN 3D8
(0x28) — on the M19 0x3D8 may be a status port [TBD, flagged in D1].

## Park mechanism (why E1 matters)

One AH=0E teletype call never returns: cursor pinned at 0x40:0x50 = 0x1800
(bottom row), so the bottom-row path loops AH=02/AH=08/AH=06 forever; the
char read at the cursor cell does not settle, the scroll copies run
(F32A), and the full machine state cycles exactly (period 858). The outer
print loop (E554) therefore never advances SI past the first bottom-row
char. Everything the loop needs is either BIOS-data (written by ROM code)
or video-port reads — so the fix is emulator-side video fidelity:
IN 0x3D8 semantics, 0x3DA/0x3D8 status bits, CRTC cursor regs, and 3DB/3DD
M19 registers (E1(b)/(c)).

## E1(b) implementation (2026-11-28)

video.py changes:
- **CRTC index bugfix [C]**: the index was masked `& 0x11`, so writes to
  6845 regs 0x0E/0x0F (cursor hi/lo — which the BIOS updates on every
  print, F2F9/F2FD) aliased onto regs 0x00/0x01 (horizontal total!). Index
  port is now the proper 5-bit 0-17 range; unimplemented regs read 0.
  Found by the new `test_crtc_cursor_regs_rw`.
- **0x3DA status [S]**: read now alternates h-retrace (bit0=1) and
  v-retrace (bit3=1) phases instead of toggling only bit0, so
  wait-for-vsync loops (TEST AL,8) see edges. Only bits 0 and 3 are ever
  returned.
- Added `Video.cursor_address()` = (crtc[0x0E]<<8)|crtc[0x0F].

Tests: TestVideoStatusE1b (status alternates 0x01/0x08 only; CRTC cursor
regs rw + index readback; index masking). Suite: 101/101 green.

Park probe re-run after the fix: park PERSISTS (same 858-period cycle at
F000:F5D1, cursor still 0x1800) — the loop is not waiting on 0x3DA. Next
(E1(c)): pin the exact exit condition of the bottom-row loop F4B6-F4EE
(executed-trace shows F4B6: MOV AH,0x18; F4B8: CMP; JZ F4C3; F4C3: AH=02
set-cursor INT 10h; F4C7: ...; F4CC: JNC; F4CE: AH=08 read-char INT 10h;
F4D2: AH=06 scroll INT 10h; F4E6-F4EB: restore+RET) — likely the
char-at-cursor comparison or a DL counter that never reaches its bound
because VRAM content at the cursor cycles instead of clearing.

## E1(c) implementation (2026-11-28) — root cause was a CPU modrm bug, not video

Chased the "F62F-F63B poll" first: it is NOT a loop. F5E0-F63F is an
attribute-select helper (straight-line, RET at F62E): reads [0x40:0x16]
bit6 -> F62F path picks OUT 3DB value 0x84 vs 0x94 from bit1 of
[B800:0x7F78] (the mode byte the mode-set stores at F1E3; values seen
0x0A/0x29/0x28), else (mode&3)==1 -> 0xA4, else 0xA0/A1/A2 by
[0x40:0x49]==0x40. Then F61B does the IN 3D8 x2 / OUT 3DB,AL|BL handshake
and RETs. Also corrected the earlier decode: teletype F4B6-F4EE does NOT
loop internally (F4E4-F4EB = restore regs + RET); the cycle was the
outer print loop + a degenerate scroll.

Real mechanism of the 858-cycle: the teletype bottom-row path fired on
EVERY char because `CMP DL,[0x4A]` (F4AE) and `MOV DL,[0x4A]` (F4D9) read
**SS:0x4A (=0)** instead of **DS:0x4A (=0x28=40 cols)**. Probe evidence:
hooking mem.pread8 during F000:F4D9 shows the data read going to phys
0x0034A (= SS 0x0030 + 0x4A), while DS=0x0040 and phys 0x44A=0x28.
Cause: cpu8088.py modrm() set seg="SS" for rm==6 and the
`mod==0 and rm==6` direct-address branch overrode `off` but not `seg`.
On a real 8088, mod=00/rm=110 is a direct address with default segment
**DS** [C]; SS applies only to BP-based encodings (rm 2/3/6, mod!=0).

With DL=0: F4AE col compare always "overflow" -> F4B4 DL=0 -> F4B6 DH==24
-> F4C3 path: AH=02 set cursor, AH=08 read char, AH=06 scroll with window
DX=18FF -> win cols DL=0xFF-0+1 wraps to 0 -> F507 gives BP=0, CX rows-only
-> the "scroll" runs REP MOVSW ~0x1800 words x 25 rows onto the same
address plus a full-32KB REP STOSW fill of B800 per printed char. That is
the exact 858-iteration register cycle at F5D1. The park detector's state
tuple missed outer progress because the print loop's SI sits on the stack
inside INT 10h — the machine was printing one char per 858 steps with the
screen blanked each time.

Fix [C] (cpu8088.py): in modrm(), mod==0 and rm==6 now sets
`seg = self._seg or default_seg` (all 13 callers pass "DS"; BP forms still
default to SS). Tests: TestModrmDefaultSeg in tests/test_cpu.py (direct
addr uses DS not SS, byte + word forms; segment override honoured; BP+disp
still SS). Suite: 105/105 green (5 skipped).

Verification (probe with the usual ff set, 12M steps): 858-park GONE.
POST now renders the full diagnostic screen:
"Resident Diagnostics / Rev 3.62 / CPU (i8088) Pass / ROM Module Pass /
DMA Timer Pass / DMA Control Pass / Interrupts Pass / 640 kb RAM Pass /
Parity Installed / RT Clock Fail:LO / Kb fail / Floppy (A:) Not Ready /
Boot-Strap..." and reaches the boot-strap: INT 13h fires (AH=00 DL=00
reset at F000:E462, AH=02 reads at F000:E479/E4B3; 1413 INT 13h calls by
12M steps, 117k INT 10h). Next phase: F1 (boot-strap INT 13h sequence,
FDC read track 0, assert 0x7C00 = E9 EF 00 "Olivetti"). Remaining known
gaps now on screen: "RT Clock Fail:LO" (E2(b) RTC ports), "Kb fail"
(D4(c) scanner/scancode injection), "Floppy (A:) Not Ready" (F1).

## E1(d) — full POST render vs the documented real format (2026-11-28)

The "documented real format" is the ROM's own diagnostic string table
(decoded from the committed BIOS, addresses are CS=F000 IPs):
banner F650 "\r\nResident Diagnostics\r\nRev 3.62\r\n\n"; test names
F6EF "CPU (i8088) ", F6FC "ROM Module  ", F709 "DMA Timer   ",
F716 "DMA Control ", F723 "Interrupts  ", F730 "Video Board ", F73D
"RT Clock    ", F756 "Printer ", F75F "Serial Comm."; suffixes F6E1
" Pass\r\n", F6E9 " Fail" (+":LO"/":HI" codes), F76C " kb RAM  ", F77A
"Floppy (A:) ", F787 " Not Ready\r\n", F674 "\rBoot-Strap...\r\n",
F685 "Boot-Strap DISK READ ERROR.\r", F25F "Optional ROM at ",
FD976/FD989 "Parity Installed/Not Installed", FE6F5 "Kb fail \r\n".

Rendered screen at the moment "Boot-Strap..." completes (probe, ff's
probe-side, ~895k steps; also encoded as a regression test):

    row 1  Resident Diagnostics          row 9  640 kb RAM   Pass
    row 2  Rev 3.62                      row 10 Parity Installed
    row 4  CPU (i8088)  Pass             row 11 RT Clock     Fail:LO
    row 5  ROM Module   Pass             row 12 Kb fail
    row 6  DMA Timer    Pass             row 14 Floppy (A:)  Not Ready
    row 7  DMA Control  Pass             row 15 Boot-Strap...
    row 8  Interrupts   Pass

Comparison verdict: EXACT match in text, order and 40-col layout against
the ROM strings; every attribute byte on the page is 0x07; mode 0x449=1,
cols 0x44A=0x28, page size 0x44C=0x800. Conditional ROM lines absent in
this configuration, correctly: "Video Board"/"Printer"/"Serial Comm."
(equipment 0x410=0x4D has no printer/serial bits) and "Optional ROM at "
(no option ROM scanned). The three non-Pass lines are organ gaps, not
render bugs: RT Clock Fail:LO (E2b RTC ports), Kb fail (D4c scanner),
Floppy (A:) Not Ready (F1). After the boot-strap read fails, row 16 gets
"Boot-Strap DISK READ ERROR." (F685) — phase F1 scope.

New decode while testing: cursor word 0x40:0x50 is stored PACKED as
(row<<8)|col (F554 unpacks: col=AL low, row=AH, VRAM offset
=(row*cols+col)*2) — corrects the old "0x1800 linear" note (0x1800 =
row 24 col 0).

Tests (TestPostRenderE1d in tests/test_regress_m51b2.py, ROM-gated):
- test_teletype_wraps_at_col_40 / test_teletype_scrolls_at_bottom_row:
  drive the real print routine F000:E554 with a 45-char string and assert
  VRAM + packed cursor (wrap to row 1; bottom-row scroll moves row 24 up
  to 23 and blanks row 24). The routine ends with a NEAR RET, so the test
  patches a HLT into the ROM mirror at F000:0100 as the return target.
- test_full_post_screen_matches_rom_string_table: full boot with the
  probe-side ff's, stops when row 15 == "Boot-Strap...", asserts all 25
  rows, attr 0x07 everywhere, mode/cols. ~3 s.
Suite: 108/108 green (5 skipped).
