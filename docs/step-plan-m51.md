# M5.1 step plan — small single-session steps (written 2026-11-27)

> **Historical plan.** The M19 1.0 target is complete; the current suite is
> 252 tests (5 skipped) and the user/reference manuals are in this folder.
> The phase notes below are retained as the working record.

Working doctrine: the repo is the source of truth (the local sandbox resets between
sessions). Each step = one decode/trace, one small code delta, tests as the gate,
ONE commit. Every session starts with step 0.

## Step 0 — Tree hygiene (session opener, repeat every session)
Re-fetch m-19/ from GitHub, decode .b64 ROMs/disk, run python3 -m unittest
discover -s tests, confirm baseline green before touching anything.

## Phase D — keyboard unblock (current POST blocker)
- D1: reproduce the INT 16h matrix-scan park; confirm the 0xD76A-0xD771 port
  traffic observation. Docs-only commit at most.
- D2: trace where INT 16h's DX comes from (MOV DX,[BX+0] with DS=CS:[0xE544];
  scan tables at DS:[DX+0x7C]) and whether the RAM scan table was ever filled.
  Either the table is empty because an init step failed silently, or DX is a
  genuine high port address. Commit: decode notes.
- D3: fix whichever D2 exposes (unmodelled ports 0x78/0x7A/0xA0/0xF2 suspects,
  or the real keyboard-matrix port). Gate: POST advances past the keyboard
  phase. Commit: code + regression test.
- D4: decode all INT 16h AH paths (FF/0-3; near-call jump table CS:[0xE778]);
  model the scanner; cross-ref m-19/docs KEYB* driver files for the 86-key
  matrix. Gate: keyboard tests + POST reaches the next group. Commit: code+tests.

## Phase E — screen output
- E1: INT 10h teletype cursor advance + wrap + scroll (currently every POST
  char writes 0xB8000). Gate: full POST screen renders; compare against the
  documented real boot screen format. Commit: video.py + test.
- E2: decode/confirm the remaining POST lines live (RAM count, Parity, RT
  Clock, Optional ROM, Fixed Disk, Floppy (A:)). Commit: docs.

## Phase F — boot-strap (M5.1b2 finish line)
- F1: INT 13h boot-sector read via FDC + DMA ch2; assert 0x7C00 =
  E9 EF 00 4F 6C 69 76 65 74 74 69 (Getting-to-Know disk). Commit:
  tests/test_boot.py (skipUnless ROMs+disk present).
- F2: boot-sector handoff (jump to 07C0:0000, BPB parse). Commit.
- F3: IO.SYS loads (multi-sector INT 13h AH=02 through DMA). Gate: DOS kernel
  starts executing. Commit.

## Phase G — video fidelity (M5.1c, interleavable)
- G1: 640x400 memory layout from ROM decode (mode 40h switch).
- G2: full programmable 6845 CRTC modes + Plantronics plane select.
- G3: "16 shades of grey" question — needs Hardware-Informationen or ROM
  evidence.

## Phase H — conformance targets
- H1: MS-DOS 3.20 boot from the Dos-disk-1 image.
- H2: GW-BASIC Rev 3.16 runs a period .BAS program (emotional target).
- H3: timing ledger before any real-milliseconds claims.


## MICRO-STEPS (2026-11-28, Andrew: "break it up into even smaller steps")
Each sub-step is one probe or one small delta (~15-30 min of agent work); every
second sub-step can be a commit point. Sequence within phases D-H:

- D1: (a) fetch tree + suite baseline; (b) boot probe to the park, ip-histogram
  the park loop body; (c) dump every port read/write in the loop with values,
  confirm the 0xD76A-0xD771 observation. Commit: decode notes.
- D2: (a) single-step INT 16h entry, log DS/DX/BX around MOV DS,CS:[0xE544] and
  MOV DX,[BX+0]; dump CS:[0xE544] and the scan-table region; (b) log all writers
  of the table region, identify + decode the init routine that should fill it;
  (c) conclude why it is empty and name the fix; (d) apply fix, verify DX sane at
  the scan. Commit: code + regression test.
- D3: (a) decode the keyboard port protocol (OUT/IN sequences) from ROM;
  (b) implement minimal port behavior, keyboard phase passes (commit); (c) run
  on, log the next park position.
- D4: (a) decode AH=0/1 keystroke paths; (b) decode jump table CS:[0xE778];
  (c) model scanner + scancode injection + tests (commit); (d) cross-ref KEYB*
  drivers for the 86-key matrix, document it.
- E1: (a) decode which INT 10h functions the BIOS print routine uses + cursor
  storage; (b) cursor advance/wrap (commit); (c) scroll (commit); (d) full POST
  render vs documented real format.
- E2: (a) RAM-test group decode; (b) RT Clock ports decode + model; (c) Floppy
  (A:) line confirmation.
- F1: (a) trace Boot-Strap INT 13h call sequence; (b) FDC seek/read track 0
  live; (c) DMA ch2 wiring live test; (d) assert 0x7C00 = E9 EF 00 4F 6C 69 76
  65 74 74 69 + tests/test_boot.py (commit).
- F2: (a) 07C0:0000 handoff; (b) BPB parse.
- F3: (a) multi-sector INT 13h AH=02 reads; (b) DMA 64KB-boundary/page-register
  test; (c) run to first DOS kernel instruction, log divergence list.
- G: (a) 3DBh mode-40h switch confirmed [S] (ROM writes 0x95; 86Box
  `m_xt_olivetti.c` sets `ctrl_addr = 0x3DB`); (b) DONE 2026-11-29 — the
  four-row-set 640x400 layout is implemented and tested (`pixel_640x400`,
  tests/test_video.py, tests/test_frame.py); (c)-(e) open.
- H: (a) DONE 2026-11-29 — `tools/mkdos320.py` builds a 360 KB image from
  the uploaded Olivetti OEM 3.20 files (`IBMBIO.COM`/`IBMDOS.COM`), with
  the GTK boot sector's names patched; (b) DONE — boots (Rev 3.27);
  (c) DONE — GW-BASIC 3.16 `HELLO` prints `HELLO FROM M19`;
  (d) timing ledger still open.

Current position: E1(c) DONE 2026-11-28 — see docs/step-e1-notes.md:
the 858-cycle at F5D1 was NOT video: cpu8088 modrm mod=00/rm=110 (direct
address) defaulted to SS instead of DS, so the teletype read cols from
SS:0x4A (=0) instead of DS:0x4A (=0x28) and took the degenerate full-screen
scroll on every char. Fixed in cpu8088.py + TestModrmDefaultSeg (105 tests
green). Full POST now renders and reaches Boot-Strap: INT 13h live
(AH=00 reset, AH=02 reads; screen shows "640 kb RAM Pass", "RT Clock
Fail:LO", "Kb fail", "Floppy (A:) Not Ready", "Boot-Strap..."). Next:
E1(d) DONE 2026-11-28 - see docs/step-e1-notes.md: rendered POST matches the
ROM string table exactly (text/order/40-col layout, attr 0x07); TestPostRenderE1d
(wrap/scroll BIOS-level + full-POST snapshot) committed, 108 tests green.
F1(a) DONE 2026-11-28 - see docs/step-f1-notes.md: the AH=02 boot read failed
because of 5 FDC model bugs (MSR CB bit, _code after SENSE INT, READ_DATA code
0x06 not 0x02, reset-IRQ storm vs the BIOS's single SENSE per release, missing
IRQ6 at end of execution). Fixed in fdc.py + tests; boot sector now loads:
0x7C00 = E9 EF 00 "Olivetti", BIOS jumps to 0000:7C00, DOS kernel runs
(tests/test_boot.py). F2 DONE 2026-11-28 - see docs/step-f2-notes.md: handoff
BIOS -> 0000:7C00 -> boot sector far-jumps to 07C0:0112 (CS:0000 = boot
base), BPB at 0x7C0B is image-identical (512/2/1/2/112/720/FD/2/9/2/0)
and drives the root-dir read (sector 6 -> 0000:0500), then IO.SYS loads
(DOS kernel runs, CS:IP B021:7E43). TestBootHandoffF2 committed.
114 tests green. F3 DONE 2026-11-28 - see docs/step-f3-notes.md: all 11
INT 13h AH=02 reads byte-verified vs the image through DMA ch2 (multi-
sector, head/cyl crossing); 8237 64KB-wrap unit test added; kernel entry
B021:0000 reached at step 937413. Divergence: execution falls off the
loaded image at B021:7E43 (= phys 0xB8053, CGA text buffer, op 0x65)
[TBD, phase H]; POST still shows RT Clock Fail:LO / Kb fail.
116 tests green. F3b DONE 2026-11-28 - see docs/step-f3b-b021-notes.md:
the B021 far call is NOT a failed relocation - no code ever copies the
kernel to 0xB0210. The list head at 019E:0x103 is 0 when the walk at
019E:2722 runs (the device-list linker 019E:3FC1 never executed), so the
walk falls into the IVT, picks up the BIOS stub F000:FF23 from IVT[3],
and the LDS at 019E:1C9F reads ROM bytes at F000:FF35 as the far pointer
B021:E6C4 -> far call into empty video RAM (0xB0210) -> crash at phys
0xB8053 (text buffer, op 0x65). F3c DONE 2026-11-28 - see
docs/step-f3c-linker-trace-notes.md: the linker (phys 0x3FC1/0x401C, callers
phys 0x3D9E/0x3FB3/0x4060, all in phys 0x3D9E-0x4101) never executed; the
list head SS:0x103 has only 3 writers (phys 0x1D66/0x3FD9/0x4026), none ran,
so it stays 0. First read of SS:0x103 is the walk at phys 0x4102 (step
676767), reached via the CON write for the CR in the MS-DOS 2.11 banner
printed at phys 0x5C2B (M19GTK disk = DOS 2.11); head=0 -> IVT ->
IVT[3]=F000:FF23 -> ROM bytes at F000:FF35 = B021:E6C4 -> B021:0000.
F3d DONE 2026-11-28 - see docs/step-f3d-dispatch-trace-notes.md: phys 0x2455
is the INT 21h AH=0x0D handler (table at phys 0x211E); the boot makes zero
INT 21h calls, so it and all other linker callers (phys 0x3D9E/0x4060/0x3FB3)
never execute (whole-boot counts = 0), nor do the 3 SS:0x103 writers. The
single walk (phys 0x4102, step 676767) comes from the terminate path
(phys 0x4775) triggered by the banner print's CON write (phys 0x5C2B) with
SS:0x103 still 0 and SS:0x18B=0x01C2 pointing at an empty SFT. Next: F3e =
why the banner CON write doesn't cleanly fail / reach find/create phys
0x4060 - check the SS:0x18B computation at phys 0x5C04 vs the SFT built at
019E:0x4330 and the relocation target 0x05D1. Then phase G (640x400/mode-40h)
interleavable, or H (MS-DOS boot, GW-BASIC).
116 tests green (docs-only step, suite unchanged).

E1(a) done 2026-11-28 — see docs/step-e1-notes.md:
print path = ROM routine F000:E554 (LODSB/INT 10h AH=0E loop); per-cycle INT
10h calls AH=0E/0A/02/08/06; BIOS video data 0x449/0x44A/0x44C/0x44E/0x450;
park = one AH=0E stuck in bottom-row loop (cursor 0x40:0x50=0x1800) — fix is
emulator video fidelity: IN 3D8 semantics [TBD], 3DA/3D8 status, CRTC cursor
regs, 3DB/3DD. D4(c) pending (scanner/scancode injection, KEYB* cross-ref).

D4(a)/(b) done 2026-11-28 — see docs/step-d4-notes.md:
park = INT 10h teletype bottom-row scroll loop (cursor pinned 0x40:0x50=0x1800,
page size 0x40:0x4E=0 -> zero-length scrolls); root cause = video fidelity
(phase E1). Keyboard now raises IRQ1 on every delivered byte (98/95 tests).
D4(c): model scanner + scancode injection + tests, cross-ref KEYB* drivers.
Park cycle decoded: INT 10h teletype bottom-row loop (F000:F4B6-F4EE, from
print at F000:E564) -> AH=06 scroll -> F32A-F34F copy; F5D1 = INT 10h
dispatch tail (CALL [BP+0xF045], IRET F5DC). Cursor pinned at 0x40:0x50 =
0x1800 and page size 0x40:0x4E = 0 -> zero-length scrolls, char-at-cursor
constant, exact 858-period cycle forever. Root cause is video/INT 10h
fidelity (phase E1): 0x3D8 static in our model [TBD mode-vs-status], page
size never stored. D4(b): wire kbd -> pic.raise_irq(1). Probe ff's: RAM
fills E21F/E238, verifies E22B/E242, REP MOVSW F342, LOOP-$ delays
D44D/F1D9, BX delay F17D, IRQ1 poll D4B7.

E2 DONE 2026-11-28 - see docs/step-e2-notes.md: (a) RAM group F000:D515-D5E2
decoded - 10 x 64KB blocks DX=0x1000..0x9000 hard-capped at 0xA0 (640 kb),
word test + E218 fill/verify per block, 0x40:0x13 = DH*4, parity-latch
group via port 0x61 bit7/0x63 prints "Parity Installed"; (b) "RT Clock" is
the PIT rate test F000:D64E-D6C9 (INT 1A AH=1, then E1A9 on ch0 0x34/0x40
and ch2 0xB4/0x42 with the port-0x61 speaker gate toggled between; phase 3
of E1A9 needs the tick delta between two latches in [0x0A,0x1E]) - live boot
showed "Fail:LO" because the IN/OUT DX forms (0xEC-0xEF) were priced 0 port
cycles in the cycle model, collapsing the delta to 9 ticks; fix in
cpu8088.py (portio covers 0xEC-0xEF) -> POST now renders "RT Clock     Pass"
(commit f2ecff2, TestPortIOCycleModel + updated POST screen test);
(c) Floppy (A:) line F000:E494-E4D5 confirmed = 3x INT 13h AH=02 boot-sector
read to 0:7C00, " Ready" (F78B) on success / " Not Ready" (F787) after 3
fails, then INT 19h - live screen shows "Floppy (A:)  Ready". 119 tests
green (5 skipped). Remaining POST gap: "Kb fail" = D4(c)/(d). Next: D4(c)
scanner/scancode injection, or F3e (banner CON write / SS:0x18B=0x01C2 vs
SFT at 019E:0x4330), then phases G/H.

D4(c) DONE 2026-11-28 - see docs/step-d4c-notes.md: the POST keyboard test is
F000:E2C6-E333 (reached via D6CE jmp E2AD): PPI port-0x61 reset pulse (bits
6+7 driven then both released), wait IRR bit 1, IN 0x60 must be 0xAA (BAT
result) then 0x00, else "Kb fail" (E6F5). Keyboard.port_write was a no-op, so
IN 0x60 always returned 0. Fix in organs.py: port-0x61 tracking + reset
pulse (bits 6+7 both-set -> both-clear) queues 0xAA on the port-0x60 fifo
and raises IRQ1; ack pulses (bit 7 only) don't retrigger; press() injects
scancodes (D4b). POST screen no longer shows "Kb fail" - keyboard test
passes (commit c2707f6, TestKeyboardScanner, 122 tests OK, 5 skipped). Boot
now reaches the known B021 crash (op 0x65 at phys 0xB8053 = F3e blocker).
Next: D4(d) KEYB* 86-key matrix cross-ref, or F3e (banner CON write /
SS:0x18B=0x01C2 vs SFT at 019E:0x4330), then phases G/H.

D4(d) DONE 2026-11-28 - see docs/step-d4d-notes.md (docs only): 86-key matrix
per brochure ("86 tasti, layout famiglia PC Olivetti"); BIOS INT 09
(F000:E990) reads port 0x60 and translates via its own word table at
CS:0xCC61 (4 words/scancode = normal/shift/ctrl/alt, US QWERTY, F1-F10 and
keypad extended codes), buffer at 0x40:0x1A-0x3A, INT 16h F000:E82E reads
it. DOS 2.11 KEYBxx.COM drivers each carry two 13-byte-record tables (base
US @0x14, national layout @0x458) covering 74 scancodes
(0x01-0x1C,0x1E-0x29,0x2B-0x35,0x3B-0x44,0x47-0x53); KEYBIT matches
TASTIERA.OLI Italian legend. Emulator boundary stays at raw scancodes on
port 0x60 (D4(c)); KEYB tables are a DOS-level table swap, relevant only
for phase H. Suite unchanged: 122 tests OK (5 skipped). Next: F3e (banner
CON write / SS:0x18B=0x01C2 vs SFT at 019E:0x4330 -> B021 crash), then G/H.

F3e DONE 2026-11-28 - see docs/step-f3e-notes.md: SS:0x18B=0x01C2 is CORRECT
(DOS data segment = CS+0x24 paragraphs, computed at phys 0x5BF5-0x5C04; SFT
handle array at 0x1C2:0x18-0x2B initialized at 0x5C14-0x5C20; chain head
[SS:0xF4]:[SS:0xF6]=0007:019E). The banner CON write SUCCEEDS - get-SFT(1)
-> 019E:0x0010, attr 0xC3 -> INT 29h per char; it never fails, never needs
find/create 0x4060. The crash trigger is the output epilogue phys
0x45F7-0x4633: after the banner it runs int 23 (bare iret at 019E:0631)
then jmp 0x2001 with AX=0 -> AH=0 terminate (0x236A -> 0x4775) -> walk
[SS:0x103]=0 -> IVT -> B021:0000 (step 216119; zero int 0x21 in whole boot;
phys 0x5C4B/0x1D20 trampoline never reached). Open F3f: why the print path
ends in that epilogue instead of returning to phys 0x5C2E (check SS:0xDA
branch at 0x4F02 and the call-0x20F4 reg restore giving AX=0). 122 tests
OK (5 skipped).

F3f DONE 2026-11-28 - see docs/step-f3f-notes.md (code+tests): the banner
path was NOT ending in the epilogue by itself - every 4th char the
break-check (phys 0x45A7) does a CON ND-read and found phantom 0x0000 keys
in the BIOS buffer (INT 09 fired on spurious IRQ1s from the serial 0x2A
handshake bytes, read an empty port 0x60 as 0x00, and enqueued 0x0000; the
M19 CON driver at 0070:09C2 maps a null word to 0x03 = Ctrl-C), so the
Ctrl-C abort tail (0x45EF "^C" + CRLF -> 0x45F7 epilogue -> int 23 ->
jmp 0x2001 AX=0 -> terminate -> B021) ran mid-banner. Fix in organs.py:
serial 0x2A handshakes no longer raise IRQ1 (IRQ1 = PPI scancode only),
reset pulse queues [0xAA,0x00], drained port 0x60 reads 0xFF (INT 09
ignores 0xFF). Boot now passes the banner via the real CON path, runs the
relocation trampoline phys 0x1D20 (SS:0x103 writer 0x1D66 reached), fires
int 0x21; new stop at CS=05D1:0100 (relocated INT 21 vector CS:0x335/0x337
points at zeros) = open F3g. 124 tests OK (5 skipped).

F3g INVESTIGATED 2026-11-29 - see docs/step-f3g-notes.md (experiments, no code
change): the stop is the final SYSINIT iret at 019E:0x47E9 through
[CS:0x335/0x337]; the vector is rewritten to 05D1:0x100 at phys 0x477B/0x4780
(step 286397) from the IVT[0x22] lookup, and 05D1 = CS+0x433 paras (kernel
end). Zeroing the vector -> iret to 0000:0000 -> IVT executed as code ->
op 0x65 fault at phys 0x0041 (~60 steps) [C]. Repointing to 019E:0x0621
runs 43k more steps then faults at 012A:0004 [C]. Verbatim copy
019E->05D1 makes 05D1:0x100 = NUL device header -> fault at 05D1:0x12C [C].
Root cause: no code path in our emulation ever copies code into phys
0x5D10-0x9E40 (only reps: staging 0x2700->0x19E0, SFT move 0xBC, data-area
0x100-byte copies), so 05D1:0x100 = residue and executes as zeros -> 0x61 at
phys 0x5E1F. Follow-up: 0x70:0x86E is only the IO.SYS device-command stub
(no copy there); write8/16 hooks over the whole boot show the only bulk
writer into phys 0x5D10-0x9E40 is the staging rep movsw 0x2700->0x19E0
(9F7F:0xC6) + the 0x100-byte data copy (019E:0xB60) - the kernel self-copy
019E:0->05D1:0 never runs [C]; design expects it (PSP at 01C2:0 built by
call 0x2587, INT22=05D1:0x100 = trampoline 019E:0x340+0x4330). Open: why the
self-copy / COMMAND.COM load into 05D1:0x100 never runs [TBD]; secondary
anomaly [TBD]: final iret reads stack from [01C2:0x2E/0x30] = 0000:0000.
128 tests OK (5 skipped).
F3g ROOT CAUSE FOUND 2026-11-29 (round 2, docs/step-f3g-notes.md §8): 05D1:0x100
is the COMMAND.COM entry (05D1 = CS+0x433 = kernel end = the AH=48 block
05D1..0x9FFF), not a self-copy target. The stop is a divide-by-zero divert:
INT21 AH=3D open '\CONFIG.SYS' (9F7F:0x1CB, step 279352) -> path parser
phys 0x30D7 -> call 0x2fe3 at phys 0x31CE with ES:BP=019E:019E (CDS ptr
[SS:0x385]=3E89:2601 -> zeros; no Build-BPB cmd 2 ever dispatched through the
0x70 stub, only cmd 0 INIT) -> [0x374]=SPC=0 (step 279746) -> dir search
0x2EA1 -> call 0x2f4a (0x2EB9) -> call 0x35d2 (0x2F66) -> `div cl` at phys
0x35D6 (step 280605) -> INT 0 -> handler 019E:0x2C79 prints "\r\nDivide
overflow\r\n" via the 0x70 CON stub (the only CS=0x70 activity from step
280625: 437 instrs, IP 0x19D-0x33A) -> AH=4C exit -> final iret to
05D1:0x100 (zeros; no AH=4B ever, no INT13 reads after step 234404).
Next: why device INIT (cmd 0) leaves no valid DPB/CDS [TBD]. 192 tests OK
(5 skipped) after review round 2 (c95a3c3, 391a188).

G1 DONE 2026-11-29 - see docs/step-g1-notes.md (decode + small video.py fix):
M19 BIOS video ports decoded from static sites + a boot probe logging all
IN/OUT 0x3D0-0x3DF. 3D8 = mode select 1 (CGA bits, bit4 = 640x200/640x400
per M24/M21 ToO) and is READABLE (IN returns last written, 0x29 in mode 3);
3D9 = colour select (0x30, 0x3F for mode 6); 3DA status; 3D0/3D1 = 6845;
3DE = mode select 2, readable, reset-cleared (bit6 -> [0x40:0x16]); 3DF =
write-only extension latch; 3DB = M19 extension control latch written on
every video setup via F000:F5DD with AH|BL (AH in 0x84/0x94/0xA0/0xA2/0xA4,
bit7 set) - bit meanings still [TBD], our "bit0=640x400" guess [S] is not
confirmed by boot writes. M19 mode number 0x40 exists (F000:F60A) - likely
640x400 [S]; 640x400 layout [C family]: 4x8K row-segments B8000/BA000/
BC000/BE000, 1bpp bit7-first (M24/M21 ToO p.156). video.py: 3DE/3DF latches
added. 127 tests OK (5 skipped).

G2 DONE 2026-11-29 - see docs/step-g2-notes.md (code+tests): INT 10h AH=0
mode-set decoded (F000:F133-F241) - mode>=0x40 maps to table index 6, 3D8
value from CS:0xF124 (mode 6/0x40 -> 0x1E, bit4 = 640-wide), 6845 tables
at CS:0xF0E4 (40x25/80x25/graphics R6=100), display blanked via OUT 3D8<-0
during switch. 640x400 vs 640x200 = 3DBh bit1 (F5DD writes 0xA2 for mode
0x40, 0xA0 for mode 6) [C] - old "3DB bit0" guess retracted. video.py:
hires400_active = 3D8 bit4 & 3DB bit1; pixel_640x400 rewritten to the [C]
layout (line n -> B8000+0x2000*(n%4)+(n//4)*80, 1bpp bit7-first, fg = 3D9
bits 0-3); tests rewritten. 128 tests OK (5 skipped). Open G3: 3DB other
bits [TBD Hardware-Informationen], IVT[1Dh] custom 6845 table for 640x400.

G3 DONE 2026-11-29 - see docs/step-g3-notes.md (docs only, RE from BIOS):
Hardware-Informationen 04/071/M19/2.87 declared unobtainable; 3DBh bit map
reverse-engineered instead via per-mode INT 10h probes [C table]: bit7
always set; bit1 = 640x400 select (mode 0x40 -> 0xA2/0xA3, mode 6 ->
0xA0/0xA1); bit2 = 80-col-text echo (3D8&3==1); bit0 = caller BL; bit5
cleared on the [0x16]-bit6 path (0x84/0x94). 3DF = 00 then 10 (BH). No
code change needed - 3DBh stays an opaque latch except bit1. 128 tests OK.
