# FE2010 / FE2010A / PT8010AF gate-array extraction (2026-11-29)

Sources (uploaded to `m-19/docs/` in commit feabc17, 2026-11-29, via GitHub
web upload):
- `faraday-xt-controller-fe2010-675752a817053303162764.pdf` — 23-page scan
  of the original Faraday FE2010 datasheet (T-52-33-03/T-52-33-15, via
  ICminer) [C]
- `fe2010-description-pages-656a148cbbf92436850256.pdf` — 2-page FE2010
  product overview (chip-replacement chart: replaces 8284A/8288/8259A/
  8237A/8253/8255A + glue, 49-71 components) [C]
- `fe2010-and-fe2010a-description-695eab7d0ca0c643829137.pdf` — 4-page
  FE2010A write-up: I/O map, port 0x60-0x63 register semantics, config
  register incl. turbo speeds [C]
- `pt8010af-vs-fe2010a-695eab7d0ae16463752539.pdf` — Proton PT8010AF clone
  notes: same pinout as FE2010A; PIT-ch1 read and refresh-disable (0x54)
  quirks; IORDY sampling difference [S, author's measurements]

The M19's "custom gate array" (APC review) is very plausibly an FE2010-class
chip — this settles the peripheral-core port semantics [C]:

## I/O map (FE2010 p.16; FE2010A write-up p.1) [C]

| Addr | Resource |
|---|---|
| 0x00-0x0F | 8237A-compatible DMA (ch0 = DRAM refresh) |
| 0x20-0x21 | 8259A-compatible PIC |
| 0x40-0x43 | 8253-compatible PIT (ch0 -> IRQ, ch1 -> refresh DMA, ch2 -> speaker) |
| 0x60 | Keyboard Data Register (read-only) |
| 0x61 | Control Register (8255 Port B emulation, read returns last written value) |
| 0x62 | Switch Register (8255 Port C emulation + emulated DIP switch) |
| 0x63 | Configuration Register (write-only) |
| 0x81-0x83 | DMA page registers (81=ch2, 82=ch3, 83=ch1; bits 0-3 = A16-A19) |
| 0xA0 | NMI mask register (bit 7 = enable NMI) |

I/O decode ignores the upper 6 address lines (A10-A15 don't-care) -> ports
mirror every 0x400 [C]. Wait-state generator inserts **1 wait state on all
CPU I/O and DMA cycles** [C, p.9] — feeds the phase-H3 timing ledger.

## Keyboard port — confirms the F3f model [C]

- "When a character is in the Keyboard Data Register, interrupt 1 will be
  sent to the Interrupt Controller" (FE2010A write-up p.2) — **IRQ1 fires
  only when a scancode is actually present**, exactly the F3f fix
  (docs/step-f3f-notes.md).
- KBD data register cleared by setting bit 7 of 0x61 (1 then 0) = the ack
  pulse [C].
- 0x61 bits [C]: 0 gate speaker timer, 1 gate speaker data, 2 switch select,
  3 n/u (FE2010A: bits 2/3 swapped vs IBM PC), 4 parity-check disable, 5
  I/O-check disable, 6 enable keyboard clock, 7 clear KBD register. Driving
  bits 6+7 then releasing both = enable clock + clear register -> keyboard
  runs BAT and delivers 0xAA — matches the ROM F000:E2C6-E333 expectation
  our scanner model implements.

## Switch / configuration registers [C]

- 0x62 read is muxed on bits 0-3 by 0x61 bit 2; bits 4-5 = Timer 2 output,
  bit 6 = I/O check, bit 7 = parity error. Bits 4-5 of the *write* value are
  the VID0/VID1 **video-type pins**: 00 none, 01 40x25 colour, 10 80x25
  colour, 11 mono (or mono+colour) [C, pin 12/13 table] — this is the M19
  mono/colour strap (stason J1/J2).
- 0x63 config (write-only, locked by bit 3 until reset): bit 0 parity enable,
  bit 1 8087 present, bits 2+4 = on-board RAM banks: 1 bank = 256K,
  2 banks = 512K, 3 banks = 640K [C] — matches the stason P2/P3 DRAM-size
  jumpers (256/640K) and the 41256/4164 bank notes. FE2010A adds bit 5 =
  fast mode (0 RAM wait states) and bits 6/7 = CPU clock 4.77 / 7.15 /
  9.54 MHz; pin 16 XSEL selects 14.31818 vs 28.63636 MHz crystal [C].
  (M19 runs 4.77/8 MHz per stason SW1+FSH — the "8 MHz" is an M19-specific
  strap, not FE2010A turbo.)
- A64K pin (11): RAM type 64K vs 256K chips [C]. NRAMS decode (pin 5):
  4 banks of 64K = 256K, 4 banks of 256K = 640K, 1 bank of 256K = 256K [C].
- ROM decode: NBIOCS = top 8K (FE000-FFFF), NEPSL = top 64K (F0000-FFFF)
  [C].

## What this does NOT cover [TBD]

The FE2010 has **no video controller and no port 0x3DB** — video (CGA/
Colorplus/MDA) sits on the expansion bus. So the M19's 0x3DBh control
register and the 640x400 layout are M19-specific logic outside this chip;
the better lead is `Olivetti_M21_M24_Theory_of_Operation_Nov84.pdf` (also in
`m-19/docs/`, not yet extracted) plus the seasip CGA notes [S].

## PT8010AF notes [S]

Proton PT8010AF = FE2010A clone, same pinout; author-measured differences:
refresh disable via 0x54 write behaves differently; PIT ch1 (0x41) reads
return 0x00-0x0F on PT8010AF vs 0x10/0x05 on FE2010A; IORDY sampled later
on PT8010AF (matters for video wait states at 9.54 MHz turbo).
