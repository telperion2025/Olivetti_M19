# M5.1c step G2 — 6845 / 640x400 render path implemented (2026-11-29)

Follows G1 (docs/step-g1-notes.md). Decode of the INT 10h AH=0 mode-set
(F000:F133-F241) pinned down how the BIOS drives the video hardware, and
video.py now renders the 640x400 mode on the confirmed layout.

## Mode-set decode (BIOS, labels = ROM offset + 0xC000) [C]

- F133: if equipment flag [0x40:0x10] bit5 clear, fall through; mode AL ->
  [0x40:0x49]; 3D4 -> [0x40:0x63].
- F14E: AL=[0x40:0x16]; if bit6 set, the 6845 parameter table comes from
  the far pointer at 0000:0074 (IVT[1Dh], software-installed); else the
  built-in table at CS:0xF0E4 (16-byte entries): F0E4 = 40x25 text
  (R0=2F R1=28 R6=19...), F0F4 = 80x25 text (R0=5F R1=50), F104 =
  graphics (R0=2F R1=28 R4=64 R6=64 -> 100 lines). 6845 written via
  3D4/3D5 at FF197/FF19A.
- F172/F177: `OUT 3D8 <- 0` blanks the display during the switch.
- F1BD: **mode >= 0x40 maps to table index 6** (`cmp $0x40,%si; jb; mov
  $6,%si`) — so mode 0x40 shares the mode-6 parameter tables.
- F1C5: 3D8 value = CS:0xF124[mode] = 2C 28 2D 29 2A 2E 1E 29 for modes
  0-7 — the standard CGA mode-register values; mode 6/0x40 -> **0x1E**
  (bit4 = 640-wide). Stored to [0x40:0x65] and [B800:0x7F78], then
  `OUT 3D8` at F1EB.
- F1F6/F202: columns = CS:0xF11C[mode] (28/50), page size = CS:0xF114
  word (0x800/0x1000/0x4000...).
- F210-F223: colour select 3D9 <- 0x30 (0x3F for mode 6).
- F5DD helper (called per video-register write): writes 3DF <-
  ([B800:0x7F8A]&0x20)|BH, then 3DB <- AH|BL where **AH=0xA2 iff
  [0x40:0x49]==0x40** (F60A), else 0xA0 (mode 6), 0xA4 if
  [B800:0x7F78]&3==1, and 0x84/0x94 on the [0x16]-bit6 path.

## Consequences for the emulator [C]

- 640x400 vs 640x200 is selected by **3DBh bit1** (0xA2 vs 0xA0), with
  3D8h bit4 set in both (0x1E). The old "3DBh bit0" guess [S] is retracted
  (boot writes 0xA5 in text mode 3).
- 640x400 framebuffer layout [C family, M24/M21 ToO p.156]: 32 KB at
  B8000-BFFFF, four 8K row-segments; **line n at B8000 + 0x2000*(n mod 4)
  + (n//4)*80**, 1 bpp, bit7 = first pixel; bg black; fg = 3D9h bits 0-3
  (16 colours / grey shades on the mono display).

## Code changes (video.py, tests)

- `hires400_active()` = 3D8 bit4 AND 3DB bit1 [C]; `hires_640x200()` = bit4
  alone; `resolution()` returns (640,400,"mono") only for the 0x40 mode —
  the 86Box "stuck at 640x200" bug class is covered by a test.
- `pixel_640x400(x,y)` rewritten to the segment layout (was the [S]
  two-plane model); `fg_640()` = 3D9 & 0x0F.
- Tests: Test640x400Layout rewritten to the [C] layout (segment per
  line%4, row stride 80, bit7-first, fg bits); mode-select test covers
  0xA2 vs 0xA0; machine-level OUT-to-3DB test updated.
- Suite: 128 tests OK (5 skipped).

## Open for G3 [TBD]

- 3DBh bits other than bit1 (bit7 always set on writes; bit5, bit2, bit0=BL
  — likely sync/page/blank controls): need the M19 Hardware-Informationen.
- Whether mode 0x40 installs a custom 6845 table via IVT[1Dh] (R6=200) —
  the built-in graphics table has R6=100; software (GW-BASIC) presumably
  pokes IVT[1Dh] before setting mode 0x40.
