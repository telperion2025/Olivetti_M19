# M5.1b2 step D4(a) — decode of the F32A copy caller and the F5D1 print loop (2026-11-28)

Step plan D4(a): decode the caller of the F32A video-RAM block copy and the
F5D1 print loop — i.e. why the post-keyboard park cycle never exits.
Method [S]: probe run to the park (period 858, exact full-state repeat at
F000:F5D1), then one-period instruction trace with registers, INT 10h
call log, and BIOS-data/VRAM dumps. ROM bytes cited as ROM offset
(F000:IP -> ROM = (F0000+IP) & 0x3FFF).

## What F5D1 is

F000:F5D1-F5DC (ROM 0x35D1) is the **INT 10h dispatch tail**, executed on
every INT 10h call: `CLD; CS: CALL [BP+0xF045]` (per-function table at
CS:0xF045+BP) ... `POP BP; POP SI; POP DI; POP DS; POP ES; IRET` (IRET at
F5DC). Not a loop itself — the park anchor just sits inside INT 10h.

## The park cycle (per 858-iteration period, INT 10h call log)

```
AH=0E teletype   caller F000:E564   (the POST print routine)
AH=0A write char caller F000:F4AC
AH=02 set cursor caller F000:F4C7
AH=08 read char  caller F000:F4D2
AH=06 scroll up  caller F000:F4E4   -> runs the F32A-F34F block copy
```

State at the park: cursor 0x40:0x50 = **0x1800 (row 24 = bottom, col 0) and
never advances**; video mode 0x40:0x49 = 0x01 (40-col text), cols
0x40:0x4A = 0x28 (40); **video page size 0x40:0x4E = 0x0000**; CRTC cursor
regs 0x0A/0x0B = 0; ctrl_3db=0x85, mode reg 0x3D8=0x28 (static in our model).
VRAM row 0 = "6..." (a leftover char); the scroll copies do run (VRAM
changes across periods) but the cursor cell state cycles back exactly.

## The F32A caller chain

- No direct CALL/JMP into F32A from outside the region (ROM scan) — the
  copy loop F000:F32A-F34F (ROM 0x332A) is reached from the scroll setup at
  F000:F318-F326 (`PUSH DX,CX,BX; ...; CALL F507` computes SI/DI/CX from the
  window regs and page size [0x4E], then falls into F32A).
- F318-F326 is the body of **INT 10h AH=06 (scroll window up)**, whose
  caller is the teletype bottom-row handling at **F000:F4B6-F4EE** (ROM
  0x34B6-0x34EE): the AH=0E teletype loop (F4A0-F4AC: CR/BS handling, write
  char, col++ vs [0x4A]) reaches bottom row -> walks DL down (`DEC DL`,
  `OR DL,DL; JZ F4DC`) calling AH=02/AH=08 per column and AH=06 to scroll —
  and loops back into the scroll when DL hits 0.
- The teletype itself is called from the POST print routine at F000:E564.

## Why it never exits

The bottom-row loop's exit depends on the char read at the cursor
(AH=08, F000:F3E0 `ES: MOV AX,[DI]`) changing as lines scroll — but the
scroll computes its length from page size **0x40:0x4E = 0** (F512:
`MOV SI,[0x4E]`), so each scroll copies/fills nothing at the cursor cell,
the char there stays constant, the cursor stays 0x1800, and the whole
state machine cycles exactly (period 858) forever. On real hardware the
mode-set path stores the page size, so the scroll has real length and the
line clears.

Root-cause candidates for the emulator, in order:
1. **0x40:0x4E (page size) never stored** — the BIOS mode-set (INT 10h AH=0)
   stores it; our video model may make that path bail early (it reads
   IN 0x3D8 = static 0x28 in our model — the D1 [TBD] "0x3D8 mode vs
   status" flag — and/or 3DB). Fix in the video organ: correct 0x3D8/0x3DA
   status semantics so the mode-set completes and stores 0x44E.
2. Video retrace dynamics: our 0x3DA toggles bit0 on read, 0x3D8 is static;
   the print/scroll path reads 0x3D8 twice per char (F000:F620/F621) and
   ORs it into the 0x3DB write (0x84/0x85) — if 0x3D8 is really a status
   port on the M19, our static value can wedge or spin video waits.

Either way this is phase-E1 territory: make INT 10h video behave (mode set
stores page size + cursor advance + VRAM writes visible at B800), then the
scroll has length, the bottom line clears, and the park cycle breaks.

## D4(b) implementation (2026-11-28)

Keyboard is now wired to the PIC: `Keyboard(uart, pic)` delivers every
keyboard-originated byte (key press, 0x2A self-test at reset, THR reply,
line-init re-announce) via `_deliver()`, which does `uart.rx_byte()` **and
`pic.raise_irq(1)`** — the M19 keyboard asserts IRQ1 when it has data
[C: the POST poll at F000:D4B7 waits for IRR bit 1]. Tests
(`TestKeyboardIRQ1`): press raises IRQ1 (and still fills the PPI fifo),
all three handshake bytes raise IRQ1, and a pressed key with IF set
dispatches INT 09h through the IVT. Suite: 98/98 green.
