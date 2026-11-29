# M24/M21 Theory of Operation — extraction focused on the M19-relevant parts (2026-11-29)

Source: `m-19/docs/Olivetti_M21_M24_Theory_of_Operation_Nov84.pdf` — "Olivetti
L1 M24/M21 Theory of Operation", first edition November 1984, distribution
Internal (Z), 291 PDF pages, OCR-extracted 2026-11-29 (page cites below are
PDF page numbers, with the manual's printed page in brackets). The M24/M21
are the 8086 successors of the M19 (8088, 1983); the display-controller
family is shared, so this is our best [C] source for the M19 video path.
Applicability to the M19 itself is [S] — M19-specific differences (e.g.
port 0x3DBh, which 86Box treats specially for the M19) must be verified
against our own M19 BIOS ROM.

## System memory map (PDF p.76, printed 2-48) [C]

- B0000-B7FFF 64 KB reserved; **B8000-BFFFF = 32 KB display-controller video
  memory** (arbitrated, on the display board — not motherboard RAM).
- FC000-FFFFF ROM (16 KB boot ROM on M24/M21).

## Motherboard I/O map (PDF p.75, printed 2-47) [C]

0x000-00F 8237A-5 DMA; 0x020-021 8259A PIC; 0x040-043 8253-5 PIT;
0x050-053 Z8530 serial; 0x060-063 emulated 8255A-5 PPI; 0x064 keyboard 8041A;
0x066-067 system configuration; 0x070-07F clock/calendar chip (RTC — the
"RT Clock" POST group's hardware); 0x0F0-0FF system ID PROM; **0x3D0-3DF
display controller**; 0x3F0-3F7 FDC; 0x3F8-3FF 8250 async.
(M19 note [S]: our BIOS decode shows the M19 keyboard on PPI 0x60/0x61 plus a
serial channel at 0x3F8 — the M24/M21 moved the keyboard to an 8041A at
0x64. Port 0x3F8 is COM1 on both.)

## Display controller characteristics (PDF p.133, printed 5-1) [C]

- Two basic modes: alphanumeric (40x25 or 80x25, 8x16 cell) and APA
  graphics. Graphics resolutions: **640x400 monochrome**, 640x200 IBM mono,
  320x200 IBM colour, 512x256 M20 (with APB Z8000 board).
- "In the colour mode, 4 colours chosen from a palette of 16 can be
  displayed simultaneously. In the case of a monochrome monitor, instead of
  different colours, **various shades of grey** are displayed." — this is
  the brochure's "16 shades of grey" [C].
- 32 KB arbitrated display RAM, one graphics bit plane (option board adds
  up to 3 more planes + LUT); 6845 CRTC, non-interlacing, pixel clock
  24/12/19 MHz depending on mode.
- IBM char set in 4K ROM; 8K ROM adds a second (international) charset,
  software-switchable (SETSEL, 3DE bit 2).

## Display I/O registers (PDF p.143, printed 5-11) [C]

Decoded by an LS138 when A9-A4 = 0x3D:

| Addr | Register |
|---|---|
| 3D8 | MODE SELECT 1 (write-only, 6 bit, cleared by reset) |
| 3D9 | COLOUR SELECT (write-only, 6 bit) |
| 3DA | STATUS (read) |
| 3DB | CLEAR LIGHT PEN |
| 3DC | LATCH SET LIGHT PEN |
| 3D0/3D1 | 6845 register port (A0 = address/data select) |
| 3DE | MODE SELECT 2 (write-only, 8 bit, cleared by reset) |
| 3DD | LOOK-UP TABLE |

**Mode Select 1 (3D8)** [C]: bit0 HRES (1 = 80x25 alpha), bit1 GRAPH (1 =
all graphics modes), bit2 BW (not connected on M24/M21), bit3 VIDE (0
blanks the display, 1 enables), **bit4 640x200BW (1 = 640x400 AND 640x200
graphics)**, bit5 BLINK/-BI (alpha only: 1 = attr bit7 is blink, 0 = attr
bit7 is background intensity).

**Mode Select 2 (3DE)** [C]: bit0 M20 (non-IBM modes; in alpha mode allows
access to all 16K chars regardless of PAGESEL), bit1 DEGAUSS, bit2 SETSEL
(alternate charset), bit3 PAGESEL (2nd 16K / 2nd screen page in IBM modes),
bit4 -IMODE0, bit5 IMODE1 (monitor mode signals), bit6 UNDERLINE (colour
alpha), bit7 Z8000CLKE.

**Colour Select (3D9)** [C]: bits0-2 = B/G/R — 320x200 background, and
640x400/640x200 foreground; bit3 I (intensity); bit4 ALTBACK (320x200 fg
intensity); bit5 = 320x200 palette set (1: bg+cyan/magenta/white, 0:
bg+green/red/yellow).

## Memory maps (PDF pp.136, 155-157, printed 5-4..5-25) [C]

- Text: 80-col page = 4000 bytes, pages at 4K intervals; 40-col = 2000
  bytes, 2K intervals; 8 or 16 pages in the 32K.
- 320x200 (p.155): buffer at B8000, 2 bits/pixel (C1C0), 2 pages (2nd needs
  PAGESEL).
- 640x200 (pp.155-156): IBM-compatible addressing, 16K, 1 bit/pixel, bit7 =
  first pixel of the byte, bg black, fg = one of 16 colours/greys from 3D9
  bits 0-3.
- **640x400 (p.156, Fig 5-12): buffer at B8000, 32K total, ONE page,
  organized as 4 segments of 8K — "line 0 at B8000, line 1 at BA000, line 2
  at BC000, line 3 at BE000" — each segment holds every fourth line.** 1
  bit/pixel (bit7 first), bg black, fg = 16 colours/greys via 3D9 bits 0-3.
  This upgrades the seasip CGA note from [S] to [C] for the Olivetti family.
- 512x256 M20 mode (p.157): pages at B8000 and BC000.
- DRAM address mux (p.142): column-address selector by mode — alpha:
  MA12+PAGESEL; M20: MA12+MA13; graphics: RA1+PAGESEL; **640x400: RA0+RA1**
  (the 6845 row counter bits steer the segment).

## 6845 / scrambler (PDF pp.150, 238) [C]

- The controller translates IBM 6845 register values into its own via the
  "scrambler" (PAL 16R4 + scrambler EPROM); full EPROM contents tabulated at
  PDF p.238 (printed A-9): R0 40x25=39 / 80x25=73, R3, R4 alpha/graph,
  R7 alpha/graph, R8 interlace, R9 = (ADDR*2)+1 / (ADDR*80)*2+1,
  R10 = address mod 0x20 mixing, R11 = (ADDR-B00)*2, R12-15 = ADDR mod 0x100.
  Programs that write IBM-standard 6845 values are transparently converted —
  so our 6845 model should emulate at the IBM register level and let the
  scrambler mapping be applied when computing scan timing.
- Mode circuit (p.165): PCLK2 = 24 MHz (graphics), PCLK3 = system clock
  (24 MHz, or 19 MHz in 512x256) when HRES or 640x200BW set, else 12 MHz;
  PCLK4 = 12 MHz.
- Graphics output stage (pp.158-159): in 640-wide modes the foreground
  colour comes from the colour-select register via a 74S163 counter;
  background forced black.

## What this settles for the M19 emulator

- 640x400 layout [C for the family]: B8000/BA000/BC000/BE000 8K row-sets,
  1 bpp, bit7-first, 32K single page, fg from 3D9 bits0-3.
- "16 shades of grey" [C]: 16-colour palette rendered as greys on the mono
  display; in text mode attr bit7 = blink or background intensity (3D8 bit5).
- Mode register semantics at 3D8/3DE/3D9 [C]; 6845 at 3D0/3D1; video RAM
  window B8000-BFFFF [C].
- Open for the M19 specifically [TBD]: port 0x3DBh (M24/M21 doc says
  light-pen clear; 86Box's M19 driver uses 3DBh differently — verify against
  the M19 BIOS ROM, e.g. what POST/INT 10h writes there), and whether the
  M19 has the M20/512x256 mode or the 3DD LUT.
