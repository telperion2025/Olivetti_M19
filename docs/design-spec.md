# M19 design specification — documented reconstruction

Doctrine: every implemented behaviour is traced to a source (see
`resources.md`), with [C]/[S]/[TBD] confidence marks. Nothing is guessed
silently; unknowns raise loudly or are flagged.

## Scope decision (M5.1a, first build)

The M19 is a PC/XT-compatible: most of the machine is *standard 1981-1984 IBM
PC hardware doctrine* (8088 CPU, 1 MB segmented address space, 8259 PIC, 8253
PIT, 8255 PPI, 6845-driven CGA video at B8000). What makes it an **M19** rather
than a generic clone is:

1. the compact design (onboard serial/parallel/video, miniature slots) —
   physical, not emulation-relevant at this stage;
2. **the video extension**: Plantronics Colorplus modes plus the special
   640x400 monochrome mode behind the 3DBh control register. [C]/[S]

Therefore the M5.1 build order:

- **M5.1a (this milestone): the core + the distinctive video.**
  - `cpu8088.py` — a from-scratch 8088 interpreter: full documented base
    instruction set (ALU, MOV, string ops with REP, MUL/DIV family, jumps,
    calls, INT/IRET, flag ops, shifts/rotates, segment:offset addressing,
    prefixes). V20 extension opcodes (BRKEM, ADD4S family etc.) are NOT
    implemented and raise loudly [TBD].
  - `memory.py` — 1 MB space, 20-bit physical addressing, segment register
    semantics, IVT at 0000:0000.
  - `video.py` — 6845-shaped CGA core (modes 0–6), Plantronics bank switching,
    the 3DBh M19 control register, and the 640x400 mono mode model.
  - `pic8259.py`, `pit8253.py`, `keyboard.py` — minimal documented organs.
  - `machine.py` — port bus, interrupt dispatch, run loop.
  - tests as the commit gate, as always.
- **M5.1b — ROM-level boot: DONE (ROM obtained 2026-11-27).** The 16 KB
  27128 "Resident Diagnostics 3.62" boots through POST and MS-DOS 2.11 to
  `A>`; see README/ROADMAP and the F3g note.
- **M5.1c — 640x400 layout: resolved [S].** Four 8 KB row-sets at
  B8000/BA000/BC000/BE000 (row y in bank y%4), matching 86Box's M19
  `m_xt_olivetti.c`/`vid_cga_olivetti.c` mode 40h and John Elliott's CGA
  notes; 3DBh bits beyond bit0 remain [TBD].

## CPU design

- Registers: AX/CX/DX/BX/SP/BP/SI/DI, segment regs ES/CS/SS/DS, IP, FLAGS
  (CF=bit0, PF=2, AF=4, ZF=6, SF=7, TF=8, IF=9, DF=10, OF=11). [C] (iAPX 86/88
  reference doctrine)
- All segment-default rules with 26/2E/36/3E overrides; stack via SS:SP. [C]
- String ops honour REP/REPNE and DF. [C]
- The 8-bit external bus of the 8088 (prefetch/queue timing) is not modelled
  yet [S]-simplification: 1 opcode = 1 counted step, like the Elea timing
  ledger's first pass. A cycle-accurate BIU model is a later decision.
- Timing is NOT the 4.77 MHz ledger yet [TBD]: instruction cycle counts need
  the iAPX 86/88 timing tables pass before any "real milliseconds" claims.

## Video design

CGA core [C]:
- 6845 CRTC at 3D4h/3D5h (index/data), mode register 3D8h, colour register
  3D9h, status 3DAh (bit0 = horizontal retrace for palette-change safety).
- Text modes 0–3: 16 KB at B8000, 80x25 (modes 2–3) / 40x25 (0–1), attribute
  bytes with standard IBM colours.
- Graphics modes 4–5: 320x200, 2 bits/pixel, interleaved even/odd 100-line
  bands at B800:0000/2000. Mode 6: 640x200, 1 bit/pixel, same interleave.

Plantronics Colorplus [C][S]:
- 32 KB at B8000 as two 16 KB planes (B8000, BC000), each in the CGA
  interleave. Control port 3DDh [S]: bit4 = 320x200x16 (plane 0 = red/green
  pair, plane 1 = blue/intensity pair), bit5 = 640x200x4 (one bit per plane
  into the CGA 4-colour palette), bit6 = swap planes for the CPU. Details
  and sources in reference-manual.md section 6.3.

M19 extension [C BIOS decode; family layout]:
- Control register at **3DBh**; the BIOS helper F000:F5DD writes
  `3DBh = AH|BL` on every video setup. AH is `0xA2` for mode `0x40` and
  `0xA0` for mode 6, so **bit1 selects 640x400** (bit0 is the caller's BL,
  bit7 is always set, bit2 echoes the 80-column/text flag). [C]
- The BIOS also exposes 3DEh (mode select 2, readable and reset-cleared) and
  3DFh (write-only extension latch). [C]
- 640x400 model [C for the M24/M21 family; M21/M24 Theory of Operation
  p.156]: 1 bit/pixel; **four 8 KB row-segments** at
  B8000/BA000/BC000/BE000 (line y in segment y%4, row y//4 within it,
  80 bytes/line, MSB-first); background black, foreground from 3D9h bits
  0-3. The BIOS mode number is `0x40` (it maps to the mode-6 parameter
  tables but sets 3DBh bit1).
- 47 Hz mono vs 60 Hz RGBi refresh modelled as a flag only (no CRT timing yet).

## Honest non-goals / open flags (M5.1 1.0)

- Floppy: µPD765-class controller with 360 KB drives, DMA reads *and* writes,
  FORMAT TRACK and write-protect; DOS `FORMAT B:`/`COPY` verified. Raw/IMD
  images only; no copy-protection or weak-sector modelling. [C]/[S]
- No 10 NET / Econet, no SCSI, no expansion box. [TBD]
- Keyboard: 8255 PPI port 60h scancode latch (held across the GW-BASIC →
  DOS → BIOS INT 09 chain) plus the serial 0x2A POST handshake; BIOS INT 09
  performs the translation. Full shifted ASCII works in DOS and GW-BASIC.
  [C]/[S]
- PIT channel 0 → PIC IRQ0 wired; speaker beeper [S]-stub.
- The V20: only if a source confirms the founder's unit had one would the
  V20 opcode extensions become M5.1 scope; base build is 8088. [TBD]

## Test doctrine

Same as the Elea 9003 suites: every test cites its source; conformance
vectors are hand-computed; unknowns documented in the test docstring. Run:
`cd m-19 && python3 -m unittest discover -s tests -v`

## Timing model

The machine loop advances the PIT from a coarse per-instruction estimate
(`cpu8088.step`: `2 + instruction length + port-I/O cost`), tuned so the
ROM's RT-Clock POST lands in its documented PIT window. This is not a
cycle-accurate 8088 bus model [TBD].

`m19/timing.py` adds an **optional diagnostic ledger**: base iAPX 86/88
costs for the common families plus the effective-address adders, recorded
per opcode when `cpu.ledger` is set. `tools/timing.py` reports the mix
(`LOOP`/`MOV`/`INC`/`JNZ`/`STOSW` dominate the 2M-step boot). The ledger is
[S] (8086 values; rep iterations and 8088 bus penalties approximated) and
does not feed the PIT yet; `tests/test_timing.py` covers the table and the
per-opcode recording.
