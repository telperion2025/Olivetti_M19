# Transcription: APP086 (1st ed) — Acorn Personal Computer M19 (July 1986)

Source: Acorn Computers Ltd, *Acorn Personal Computer M19*, APP086 first
edition July 1986, printed by Howards Printers (Slough) Ltd. — the Acorn
re-badge manual/brochure for the Olivetti M19 (UK education market).
Obtained 2026-11-28 as OCR text from 4corn (Centre for Computing History
mirror): https://www.4corn.co.uk/archive/docs/AMPAPP/150/APP086%20(1st%20ed)%20-%20Acorn%20Personal%20Computer%20M19%20(1986)-opt.pdf

Confidence: printed specs below are [C] primary source; the OCR fetch is [S]
(spot-check against the PDF if a number is load-bearing). The same document
is cited by [86Box issue #4739](https://github.com/86Box/86Box/issues/4739)
for the M19 monitors section (p.4) — 47 Hz mono / 60 Hz colour refresh.

---

## Specifications (verbatim, condensed)

- **CPU**: 16-bit 8088, 4.77 MHz clock (upgrade option 8 MHz, user
  selectable via "dual speed kit" DSK 1921). Cycle time 210 ns; memory
  access time 200 ns; 8-bit internal bus.
- **Memory**: 256K RAM standard, expandable to 512K/640K (kit AIM 04).
  Bootstrap **16K ROM** with automatic power-on diagnostics for main system
  functions.
- **Display controller** (integrated, monochrome and colour):
  - alphanumeric: **80 x 25 and 40 x 25 characters, 16 colours/'shades of
    grey'**, reverse, underline, high intensity and blinking.
  - graphics: **super high resolution 640 x 400 pixels, monochrome only**;
    Plantronics high resolution 640 x 200, 4 colours; standard high
    resolution 640 x 200, 2 colours/'shades of grey'; Plantronics low
    resolution 320 x 200, 16 colours; standard low resolution 320 x 200,
    4 colours. Note: "Plantronics modes do not require the use of the
    expansion slots."
- **Monitors**: monochrome 12" green P39 phosphor, antiglare, graphics
  resolution max **640 x 400**; colour 14" RGB, graphics max 640 x 200
  (colour monitor does NOT support the 640x400 mode).
- **Sound**: sound circuitry with built-in loudspeaker and volume control.
- **Keyboard**: PC industry standard, **86 key layout**, detachable 1.2 m
  extendable coiled cable, tactile feedback, low profile, sculptured layout,
  3-level inclination, **full n-key roll-over**, housing for mouse
  interface (AIM 06).
- **Printer**: 8-bit parallel Centronics. **Serial**: EIA RS-232C / CCITT
  V.24, software-selectable 50-9600 baud.
- **Mass storage**: 360K slim 5.25" DS/DD floppy (48 tpi, 250 Kbit/s
  transfer, 93 ms average access incl. settling); optional 20 MB slim hard
  disc (1 x 3.5" platter, 2 heads, 306 tracks, 600 tpi, 18 ms track-to-track,
  96 ms average, SCSI controller board).
- **Dimensions**: basic unit 322 x 82 x 382 mm; display 304 x 240 x 310 mm;
  keyboard 466 x 28 x 195 mm; expansion box 135 x 82 x 382 mm.
- **System options**: AIM 20 = two 360K floppies + mono monitor (one mains
  lead — the mono monitor carries the PSU); AIM 10 = +20 MB hard disc
  instead of second floppy; AIM 25/AIM 15 = colour monitor variants with an
  extra full-size expansion slot (I/O box).

## Why this document matters for the emulator

- Confirms the **86-key keyboard** [C] (matches the Olivetti brochure
  "86 tasti") — settles the D4(d) matrix count.
- Answers G3 ("16 shades of grey"): the text modes are 16-colour attribute
  modes that read as 16 shades of grey on the P39 mono monitor [C].
- Confirms 640x400 is **monochrome-only** and that Plantronics modes are
  built in (no expansion card) [C].
- Gives H3 timing-ledger numbers: 210 ns cycle, 200 ns memory access at
  4.77 MHz [C].
- Floppy geometry: 48 tpi / 250 Kbit/s / 93 ms — useful for the FDC model.
