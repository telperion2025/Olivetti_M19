# M5.1c step G1 — M19 BIOS writes to 0x3D8/0x3DB/0x3DE (+0x3DF) decoded (2026-11-29)

Question: what do the M19 BIOS's writes to the video control ports mean —
esp. 0x3DBh, which the M24/M21 Theory of Operation calls "clear light pen".
Method: static scan of the BIOS disasm for the port constants
(`mov $0x3d8/0x3db/0x3de/0x3df,%dx` sites) plus a whole-boot probe logging
every IN/OUT on 0x3D0-0x3DF with CS:IP and values. BIOS labels = ROM offset
+ 0xC000. Cross-referenced with the M24/M21 ToO register tables
(docs/m21-m24-theory-of-operation-notes.md). Code: video.py gains readable
3DEh latch (reset-cleared) and a 3DFh write-only latch; 3D8h/3DBh readback
already modelled. Tests: TestVideoPorts additions.

## Static sites (BIOS ROM)

- **F000:E07E-E0A0 — reset video init**: `IN 3DE` -> AL=(3DE&0x40)|0x08 ->
  [0x40:0x16]; if 3DE bit6 set, `OUT 3DF <- 0`; then `IN 3D8` twice,
  `OUT 3DE <- AL` (write-back preserving bit6, setting bit3). So **3DEh is
  readable on the M19 and reset-cleared** [C]; bit6 = read into [0x40:0x16]
  bit6 (M24/M21: bit6 = UNDERLINE). 3DFh exists on the M19 [C].
- **F000:F162-F223 — INT 10h AH=0 mode set**: programs the 6845 via
  3D4/3D5 from a table at CS:0xF1xx, `OUT 3D8 <- 0` (blank, VIDE=0) at
  F177, delay, then `OUT 3D8 <- mode byte` at F1EB/FA12 (mode 3 -> 0x29 =
  HRES|VIDE|BLINK, the CGA mode-3 value), stores it at [B800:0x7F78],
  `OUT 3D9 <- 0x30` (colour select default; 0x3F for mode 6) at F223.
- **F000:F5DD-F62E — video-register write helper** (called on every 6845
  access with BX=0x1001 or 0x0000): if [0x40:0x16] bit6 clear:
  `OUT 3DF <- ([B800:0x7F8A]&0x20)|BH`; AH = 0xA4 if [B800:0x7F78]&3==1,
  else 0xA2 if [0x40:0x49]==0x40 else 0xA0. If bit6 set (F62F path):
  AH = 0x84 if [B800:0x7F78]&2 else 0x94. Then `IN 3D8` twice (F620/F621),
  `OUT 3DB <- AH|BL` (F629). **So 3DBh is the M19's extension control
  latch, rewritten on every video setup; bit7 is always set** [C].
- **F000:F8EF-F92A — INT 10h dispatch**: `IN 0x62`, tests bit7 (-> error
  halt F000:FA41) and bit6; `IN 3DE`, dispatch on DX against
  0x3DE/0x3D0/0x3D1/0x3D8 (register-write routing).

## Boot-time ground truth (probe, phys = F000:IP)

- 6845 init via 3D4/3D5: R0-R12 values 19,08,02,09,0F,0A,0E,0B,0F,0C,00,
  0D,0E,0F,00... at FF197/FF19A.
- `OUT 3D8 <- 0x29` at FF1EC (mode 3 set), `OUT 3DF <- 0x10` at FF5FC,
  `IN 3D8 -> 0x29` x2 then `OUT 3DB <- 0xA5` at FF621-FF62A,
  `OUT 3D9 <- 0x30` at FF224.
- Reset init: `IN 3DE -> FF` (our old model's default — wrong; real chip
  resets to 0), `OUT 3DF <- 0`, `IN 3D8 -> 0x29` x2, `OUT 3DE <- 0x00`.
  Later `OUT 3DB <- 0x84` at FF62A (bit6-set path).
- `OUT 3D8 <- 0x00` at FF178 (blank during mode switch) [C].

## Conclusions

- 0x3D8 = mode select 1, CGA-style bits (HRES/GRAPH/BW/VIDE/**bit4 =
  640x200-and-640x400**/BLINK per M24/M21 ToO p.143 [C family]), **readable**
  on the M19 (IN returns last written) [C boot trace].
- 0x3D9 = colour select [C]; 0x3DA = status [C]; 0x3D0/0x3D1 = 6845 [C].
- 0x3DB = M19 extension control latch [C it exists and is written as above];
  **bit meanings [TBD]** — our current "bit0 = 640x400" is only [S]
  (86Box #4739) and is NOT consistent with boot writes (0xA5 written in
  text mode 3). Needs the M19 Hardware-Informationen.
- 0x3DE = mode select 2, readable, reset-cleared [C]; family bits
  (M20/SETSEL/PAGESEL/UNDERLINE...) [C M24/M21], M19 usage: bit6 latched
  into [0x40:0x16] at reset [C].
- 0x3DF = write-only M19 extension latch [C].
- The M19 has a **mode number 0x40** (BIOS tests [0x40:0x49]==0x40 at
  F000:F60A) — likely the 640x400 mode entry [S]; 640x400 memory layout
  itself is [C for the family]: four 8K row-segments at B8000/BA000/
  BC000/BE000, 1 bpp bit7-first, fg from 3D9 bits 0-3 (M24/M21 ToO p.156).

## Emulator changes

video.py: 3DEh readable latch (init 0, cleared by reset semantics),
3DFh write-only latch; 3D8h/3DBh readback unchanged. Tests: +3 in
TestVideoPorts (3DE readback/reset-clear, 3DF write-only, 3D8/3DB rw).
Suite: 127 tests OK (5 skipped).
