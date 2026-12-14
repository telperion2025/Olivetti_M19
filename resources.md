# M19 resources — curated facts and sources

Status: research-grade collection begun 2026-11-27. Confidence marks per project
doctrine: [C] confirmed (multiple/agreeing primary sources), [S] single source,
[TBD] unknown/awaiting confirmation.

## Identity

- Olivetti M19, personal computer, 1986, compact entry-level IBM-PC-compatible. [C]
- UK: introduced for the secondary-education market in competition with Acorn, and
  simultaneously rebadged as the **Acorn M19** (Econet connectivity; "LAN economica").
  France: **LogAbax Persona 1300** (sold by LogAbax). [C] (Wikipedia, citing
  Acorn User May 1986, Acorn M19 brochure July 1986, Silicium museum pages)
- Derivatives (1987): **ETV 500** (M19 at 8 MHz, two 720 KB 3.5" drives, ET-series
  typewriter as serial keyboard + daisywheel printer) and **ETV 260** (same
  mainboard inside a 35 cps daisywheel typewriter chassis, 20 MB SCSI/MFM disk);
  both boot into Olivetti's *SWS — Secretary's Work Station* word processor. [C]
  (Wikipedia, citing ETV museum pages)

## Hardware

- CPU: Intel 8088 or NEC V20 (μPD70108) at 4.77 MHz, or 8 MHz via the "dual
  speed kit" (user-selectable). Some units ship with the V20 installed (Wikipedia
  mainboard photo shows a NEC V20 + AMD P8259A PIC). [C]
- RAM: 256–640 KB. [C]
- BIOS: dumped ROM reads "**Resident Diagnostics Rev 3.62**" (signature string
  "Resident Diagnostics\r\nRev 3.62" at the reset-test block). Wikipedia says
  "Revision Diagnostics 3.71" [S] — 3.71 may be a later ROM revision or a
  Wikipedia error; the dump in `roms/` is 3.62 [C for the dump, TBD vs 3.71].
- Bus: PC/XT-class, but a compact system unit → only two miniature internal
  expansion slots; serial (RS-232) + Centronics parallel + video circuitry moved
  onto the motherboard. An external expansion box takes full-size cards. [C]
- In the monochrome configuration the MONITOR supplies the system power (no PSU
  or cooling fans in the case). [S] (Australian Personal Computer, June 1986)
- Storage: two 360 KB 5.25" floppies; internal SCSI controller + hard disk instead
  of the second floppy (10 MB Olivetti, 20 MB Acorn advertised). [C]

## Video (the distinctive part)

- CGA-compatible: modes 0–3 (text, 16K at B8000), 320x200 4-colour and 640x200
  1-colour graphics (modes 4–6). [C]
- **Plantronics Colorplus**: 320x200 with 16 colours and 640x200 with 4 colours
  (32 KB video RAM, plane/bank switching). [C]
- **Special 640x400 monochrome mode** with the appropriate mono monitor. [C]
  - The M19 video adapter has a control register on **port 3DBh** [S] (86Box
    issue #4739 discussion).
  - Mono screen is analog, refreshed at 47 Hz, so the video circuitry's pixel
    clock can cope with this mode; colour RGBi operation is standard 60 Hz. [S]
    (86Box issue #4739)
  - Mode-40h switch: an INT-driven mode selection distinct from standard CGA
    modes; 86Box currently leaves the machine at 640x200 (open bug, v4.2.1). [S]
  - 640x400 memory layout [S]: four row-sets, not two — rows 0,4,8,... at
    0B8000h, rows 1,5,9,... at 0BA000h, rows 2,6,10,... at 0BC000h, rows
    3,7,11,... at 0BE000h (John Elliott's CGA notes, Olivetti M24 section,
    which states later Olivetti machines incl. PCS support mode 40h the same
    way; corroborated for the M19 by 86Box issue #4739 + APP086, and
    implemented in 86Box `src/video/vid_cga_olivetti.c` mode 40h). Control
    register bit meanings beyond "3DBh is the M19 video control register"
    [TBD] — Hardware-Informationen still not obtained.
  - "16 shades of grey" [C]: APP086 (Acorn M19 manual) lists the text modes
    as 80x25 / 40x25 with "16 colours/'shades of grey'" — ordinary
    16-colour CGA attributes read as 16 grey levels on the 12in P39 mono
    monitor. See `docs/app086-acorn-m19-transcription.md`.
- Project-founder firsthand evidence: GW-BASIC on a real M19 in the late 1980s
  used the 640x400 mode and it read as a strikingly high-res display.
- Visual spot-check 2026-11-29 [S]: `tools/snapshot.py --program P0MENU`
  renders the GTK menu frame at 640x400 mono (large wordmark + four
  bordered menu cells). The archive.org `m-19-gtk` item's period
  screenshot `olivetti M19 Getting to know.jpg` (800x640) shows the
  same bordered GTK menu/wordmark family; the capture is not
  pixel-identical (different screen/scale), so the layout authority
  remains the 86Box M19 code + John Elliott notes above.

## Motherboard (Micro house / TULARC entry via stason.org; theretroweb.com/motherboards/s/olivetti-m19 mirrors the same data — its manual PDF is theretroweb.com/motherboard/manual/33044.pdf)

- Processor: 8088, 4.77/8 MHz selectable — jumper table: SW1/1-4 + FSH2/4 for
  4.77 MHz, SW1/5-8 + FSH1/3 for 8 MHz. [S] (Micro House; consistent with the
  "dual speed kit" [C])
- Onboard DRAM: 256 KB = one bank of nine 41256; 640 KB = two banks of 41256
  plus two banks of 4164. Jumper P2/P3: 256 KB = P2 closed/P3 open;
  640 KB = P2/P3 both closed. [S] — relevant to M5.1b: the memory map depends
  on strap position, 256 KB vs 640 KB machine.
- Board dimensions 330 x 218 mm. [S]
- Connections: speaker CN1, parallel CN2, serial CN3, video CN4, hard-disk
  interface CN5 — Micro House labels CN5 "IDE" [S], which conflicts with the
  SCSI story in the brochures [C]; treated as [TBD] which interface sits on
  CN5 (most likely the OEM SCSI or an OEM bridge).
- **Display configuration straps J1/J2: monochrome (J1 closed/J2 open),
  colour (J1 open/J2 closed), "external switch enabled" (both open).** [S]
  This is the hardware counterpart of the 47 Hz analog mono vs 60 Hz RGBi
  refresh split [S, 86Box #4739]: the board must be strapped for the monitor
  type. For the emulator: a mono-strapped machine + 3DBh enable = the
  640x400 mode is the expected hi-res path.
- Chipset and BIOS: "unidentified" even to Micro House. [S] — supports the
  from-scratch doctrine; no standard PC chipset docs exist to lean on.

## ROM inventory — OBTAINED 2026-11-27 [C for the dumps themselves]

The ROM dumps are on archive.org, item **`olivetti-m19-bios`** (found via the
archive.org advancedsearch API over curl — the download API works even where
the site UI blocks scraping):

- **BIOS, 16 KB**: https://archive.org/download/olivetti-m19-bios/olivetti%20m19.BIN
  (MBM27128 EPROM; matches the 1000bit.it `PCFD [27128 EPROM].BIN` entry).
  Identified as the BIOS: 8088 reset vector `EA 5B E0 00 F0` at linear 0xFFFF0
  (JMP F000:E05B), and the diagnostic banner "Resident Diagnostics Rev 3.62"
  plus strings like "ROM BASIC not available", "Boot-Strap DISK READ ERROR",
  "Illegal Interrupt No.", "Floppy (A:) Not Ready", "Press reset to re-boot".
  The real 3.62 ROM code now executes on the from-scratch emulator core
  (2000+ opcodes from reset, `m-19/tests/test_rom.py`).
- **Character generator, 8 KB**: https://archive.org/download/olivetti-m19-bios/MBM2764-30%208514%20107%20AB%20PCF3.BIN
  (MBM2764 EPROM; matches the 1000bit `PCF3 [2764 EPROM].BIN` entry).
  Identified as the chargen [C]: 512 glyphs at 16-byte stride, IBM-style
  8x8 patterns in the low 8 bytes (glyph 0x10 = the smiling face, the classic
  IBM CGA font evidence), second bank presumably 8x16/alt glyphs [S].
- Still unlocated: the two 82S129 bipolar PROMs (`PCF0`, `PQE1`, 32x8) —
  candidates memory/strapping decode, wait-state or video timing [TBD].
- 1000bit.it scheda.asp?id=256 remains the cross-reference (its four-chip list
  matches the archive.org item's chips 1:1) [S].

**Commit doctrine [C, learned the hard way]**: `push_files` corrupts binary
files (UTF-8 expansion of high bytes) — ROMs are committed as **base64
`.b64`** text files in `m-19/roms/` (decode instructions in
`m-19/roms/README.md`); byte-identity remote-vs-local is verified after every
push. The first raw-binary commit was corrupted and had to be deleted.

## Floppy software — OBTAINED AND PARSED 2026-11-27 [C]

All from olivrea.de (a WordPress Olivetti documentation archive; its Simple
Download Monitor endpoints `?sdm_process_download=1&download_id=N` are
curl-able with a browser UA):

- **"M19 Getting to Know" diskette** — download id 10739 (ZIP containing
  `M19GTK.IMD`, an ImageDisk 1.18 dump made 2017-02-07; same disk as
  archive.org item `m-19-gtk`). **Committed** as `m-19/disks/M19GTK.IMD.b64`
  and **fully parsed** by the new `m-19/m19/imd.py` (+ `tests/test_imd.py`):
  mode 04 = 300 kbps MFM, 40 cylinders x 2 heads x 9 sectors x 512 bytes =
  the standard 360 KB PC format; no missing sectors; track-0 sector
  interleave 2,3,...,9,1. Root directory: MS-DOS 2.x system files (IO.SYS
  7301 B, MSDOS.SYS 17176 B, COMMAND.COM 15957 B — byte-count match with
  the Customer Test disk, so the same DOS build [C]), GW-BASIC runtime
  BRUN10.EXE, the Olivetti tutorial suite (P0PROLO/P0MENU/P0DISPA/P0BOXES/
  P0VEDOT/P0DENTR/P0FLOPP/P0LOGO/P0KEYBO/P0HARDD/P0PRINT/P0ESPAN/P0PROGR
  .EXE + T_*.TXT chapter texts), TASTIERA.OLI keyboard file. 352/354
  clusters used. Boot sector OEM string "Olivetti"; the BPB is shifted ONE
  byte later than the standard DOS 3 layout [S OEM quirk — every field
  verified byte-by-byte in test_imd.py]. FIRST BOOT TARGET for M5.1b1.
- **"M19 Customer Test" diskette** — download id 10735 (extracted file
  set, not an image): IO.SYS, MSDOS.SYS, COMMAND.COM, ENG_TEST.EXE
  (76,320 B MZ executable), AUTOEXEC.BAT ("eng_test"). A factory
  diagnostic/demo disk booting the same MS-DOS 2.x build. Committed as
  `m-19/disks/m19cust-*.b64`. Second boot target + DOS conformance oracle.
- olivrea.de also holds "Getting to know M21" disks 1-2 (ids 10728/10730,
  IMD) — queued for the m-21 folder when that machine starts. Its two
  M19 collection exhibits ([S] owner pages) corroborate the base config
  (512 KB, 2x360 KB, 12in green, monitor supplies power) and the extended
  one (14in RGB, 4.77/8 MHz switch, 20 MB HDD, expansion box containing
  the PSU + one full-length 8-bit ISA slot).

## Andrew's uploaded materials (m-19/docs/) — uploaded 2026-11-27, verified

_These disk sets and the BIOS dumps are copyrighted Olivetti and Microsoft
software, kept for preservation (see `ASSETS.md`). The archive.org metadata
files from the BIOS item were removed in December 2026._

Andrew uploaded his own M19 materials directly to `m-19/docs/` (six folders,
raw binaries via the web UI — MD5-verified intact; the base64-push doctrine
applies only to API pushes):

- **Olivetti M19 BIOS EPROM dump** — MD5-identical to the archive.org ROMs
  and therefore to our committed `.b64` ROMs (BIOS `9946e28a...`, chargen
  `ef3d4d57...`) [C]. An independent verification of the ROM provenance.
- **Customer Test** — file set matching the olivrea.de download exactly.
- **getting to know the m19** — same file list as our decoded M19GTK.IMD,
  BUT a DIFFERENT PRESSING: four tutorial executables differ in size
  (P0DENTR 23,457 vs 23,969; P0HARDD 10,689 vs 10,721; P0ESPAN 16,401 vs
  16,625; P0LOGO 8,049 vs 8,065; system files identical) — so at least two
  revisions of the tutorial disk exist [C]. A file-by-file diff is queued.
- **Dos disk 1** — **NOT the family machine's own disk** (Andrew confirmed
  2026-11-27; individual provenance unknown — a period-correct M19 disk
  set, likely acquired/sourced separately): **Olivetti OEM MS-DOS 3.20**
  (IBMBIO.COM banner "Microsoft MS-DOS version 3.20" + "Copyright (C)
  Olivetti Inc., 1986"; IBMBIO.COM 17,672, IBMDOS.COM 28,480, COMMAND.COM
  23,644) + utilities (FORMAT, CHKDSK, DEBUG-free utils, DRIVER.SYS,
  VDISK.SYS...) + **"Olivetti Personal Computer - GW-BASIC Rev. 3.16"**
  (GWBASIC.EXE 82,464 — the exact GW-BASIC revision an M19 shipped with;
  Andrew's own childhood copy is not in hand) + three .BAS files: AE.BAS
  (5 bytes, empty GW-BASIC stub), **HIP HOP.BAS** and **PEROS.BAS**
  (tokenized GW-BASIC programs, author unknown — not from the family
  machine; decode queued, token table extractable from the GWBASIC.EXE).
- **dos disk 2** — DOS 3.20 supplemental disk (LINK.EXE, DEBUG.COM, EDLIN,
  EXE2BIN, FDISK...) + **OLIMENU** (Olivetti's menu system: OLM.EXE,
  OLIX.EXE, OLMTYPE.EXE, MAIN.MNU, OLM.DOC 27 KB, WELCOME).
- **Drivers** — Olivetti international keyboard-driver disk (KEYBUK/KEYBGR/
  KEYBIT/KEYBFR/KEYBSP/KEYBDA/KEYBNO/KEYBPO/KEYBSF/KEYBSG/KEYBFS + SPAIN1,
  PORTUGAL, NORDIC; AUTOEXEC: "autoexec file for configuring the keyboard"
  running `<keybit>`). Cross-reference material for the 86-key keyboard
  organ and TASTIERA.OLI [S].

## Operating systems

- MS-DOS 2.11 / 3.1, Concurrent DOS, UCSD p-System. [C]

## Networking

- Olivetti 10 NET (Olivetti's LAN) and "LAN economica" (Acorn Econet). [S]

## South Africa connection (project founder's machine)

- The family M19 was bought from **HBH Computers**, an Olivetti dealership in
  Durban run by Richard Hiam and the late Dale Berry, family friends.
- Wikipedia (unsourced, [citation needed]): Paul Maynes, a technician at HBH,
  designed — with SA Signals Manufacturing, also Durban — a 90-degree-bent bus
  extension card (purportedly a world first) to host a Seagate hard-disk
  controller in place of the second floppy (20 MB, later 40 MB). [S]

## Primary-source leads

- *Caratteristiche tecniche Personal Computer M19* (Olivetti, March 1986) — the
  technical brochure, code 39552, printing 3-86. **TRANScribed 2026-11-27** →
  `m-19/docs/brochure-39552-transcription.md` (confirms 640x400 mono-only [C];
  silent on the 3DBh register and pixel encoding).
- *Olivetti M19 Installation and Operations Guide* — listed at olivrea.de/handbuecher
  (English; scan not available there — lead only).
- *Olivetti M19 Hardware-Informationen*, 04/071/M19/2.87. [not yet obtained]
- Acorn *Personal Computer M19*, APP086 1st ed July 1986 — **OBTAINED and
  transcribed 2026-11-28** from 4corn.co.uk (OCR PDF) →
  `docs/app086-acorn-m19-transcription.md`. Confirms: 86-key layout [C],
  640x400 mono-only super-hi-res, Plantronics modes built-in (no expansion
  slot), mono 12in P39 (max 640x400) vs colour 14in RGB (max 640x200),
  210 ns cycle / 200 ns memory access at 4.77 MHz, 48 tpi 250 Kbit/s floppy,
  RS-232 50-9600 baud.
- John Elliott, *CGA Notes* (seasip.info/VintagePC/cga.html) — Olivetti
  M24 section documents the mode-40h 640x400 four-row-set layout at
  B8000/BA000/BC000/BE000 and Plantronics port 3DDh bit semantics; states
  later Olivetti machines support mode 40h. LOCATED 2026-11-28. [S]
- 86Box issue #4739 (github.com/86Box/86Box/issues/4739) — M19 video
  control register is port **3DBh**; mode 40h not honoured in 86Box v4.2.1
  (fixed in commit 91cf90c); mono screen analog 47 Hz vs colour RGBi 60 Hz;
  cites APP086 p.4 monitors section. LOCATED 2026-11-28. [S]
- 1000bit.it M19 page (scheda.asp?id=256) — EPROM inventory: PCF0/PQE1
  [82S129 PROM], PCF3 [2764], PCFD [27128 = our BIOS]. LOCATED 2026-11-28.
- win3x.org/uh19/motherboards/4088 — M19 manual + BIOS + jumper settings
  page (site blocks scraping; URL known). theretroweb.com M19 manual PDF:
  theretroweb.com/motherboard/manual/33044.pdf.
- minuszerodegrees.net/manuals/Olivetti/ — incl. "Appendix C - Video cards
  used in Olivetti computers.pdf". LOCATED 2026-11-28.
- archive.org item `olivetti-m19-bios` — already used for `roms/`; also
  carries `MBM2764-30 8514 107 AB PCF3.BIN` (8K, the PCF3 2764 chip).
- Nick Walker, "Olivetti M19", *Australian Personal Computer*, June 1986,
  pp. 68–76 (includes the monitor-PSU design note).
- Anthony Thompson, "BBC — Big Blue compatible", *Your Computer*, Sept 1986.
- 86Box `machine = m19` implementation + issue #4739 (640x400 mode bug).
- Total Hardware 1999 jumper settings page for the M19.

## Emulation doctrine note

From-scratch, per project doctrine. The CPU is PC/XT-class (8088 core; V20
extension opcodes [TBD]). The genuinely distinctive hardware is the video: the
3DBh control register and the 640x400 mode — that path is the emotional centre
of this machine and the conformance target. The BIOS ROM is now in hand
(Rev 3.62): the reset vector is mapped, real ROM code executes on the core,
and the road to a genuine ROM-level boot is open. NEXT for M5.1b: floppy
controller (MFE 1920, 360 KB) + INT 13h + PIT/PIC depth, so the "Getting to
Know" diskette and then MS-DOS can boot; the 640x400 memory layout [TBD]
awaits the Hardware-Informationen manual. GW-BASIC-on-real-hardware founder
memory remains the conformance oracle for the 640x400 mode.


## M5.1b2 live-BIOS POST decode findings (2026-11-27, commit 1acf4d4)

All addresses are 16 KB BIOS ROM offsets (linear & 0x3FFF; the 27128 is mirrored 4x across F0000-FFFFF). Confidence [C] = read straight out of the executing code path.

- POST group dispatch order [C]: CPU (i8088) -> ROM Module -> DMA Timer -> DMA Control -> Interrupts -> keyboard phase (later groups per strings table at 0x36xx/0x37xx: "Video Board", "Parity", "RT Clock", "Fixed Disk", "Floppy (A:)", "Boot-Strap").
- DMA Timer group (0x1352-0x1368 + common channel test 0x21B0-0x221F) [C]: PIT ch1 free-run count test, then rate test: latch ch1 twice (OUT 43h,40h), read lo/hi pairs into BX/CX, SUB BX,CX, require 10 <= delta <= 30 PIT ticks. Codes: 92 = delta>30, 91 = delta<10 (DEC AH), 93 = free-run timeout; group fail prints "DMA Timer   Fail:82" (b4 82 at 0x1355).
- DMA Control group (0x135E-0x137D) [C]: OUT 0Dh (master clear) -> MOV AH,83 (default) -> IN AL,0Dh must read 0 (8237 temp register) -> ch3 count write/read-back: MOV BX,0FFFFh, write FF,FF to port 07h, read back twice, CMP, repeat 0x10000 times. Group fail code 83.
- Refresh arm (0x16D0-0x16F4) [C]: DMA ch0 autoinit-read count FFFF + unmask; PIT ch1 mode 2 count 18 -> DRQ0 (DRAM refresh, M19-specific; ch0 = IRQ0 timer). Stack switch to 0030:0100; group results PUSHed at 0030:00FE-00FF (linear 0x3FE/0x3FF).
- Interrupts group (0x1444-0x147E) [C]: software INT 02/03/04 executed; handlers set bits in flag byte [0x006B]; MOV AL,[0x6B]/OR/JZ -> pass path; report prints "Interrupts" + " Fail" + hex code; both paths converge (MOV AH,87h; JMP) so POST continues either way.
- Keyboard phase (0x1722-0x1751 + INT 16h at 0x2739) [C]: port 0x61 speaker/gate bits, delay loops, IN 0x60 poll, then INT 16h. KEY DISCOVERY: M19 INT 16h is a custom matrix scanner — PUSH BP / CMP DX,4 / dispatch on AH (FF, 0-3), scan tables at DS:[DX+0x7C], near-call jump table at CS:[0xE778], OUT/IN at DX-derived ports (observed 0xD76A-0xD771 in flight). The XT-style 8255 port-0x60 keyboard model is WRONG for the M19; our stub passes phase 1 but hangs in the matrix scan waiting for non-0xFF. Needs keyboard-controller hardware doc [TBD].
- Emulator gap (cosmetic) [TBD]: INT 10h teletype stub does not advance the cursor; all POST chars write 0xB8000, so the screen shows only the last char. Message reconstruction = log chars written to 0xB8000 in order (~283 steps apart under the cycle model).
- 8088 cycle model is coarse (2 + instruction length + 12 per port-IO instruction) [S]: tuned so the BIOS rate window passes; BIOS rate tests are the timing oracle.

## New source documents uploaded 2026-11-29 (commit feabc17, m-19/docs/)

_Except for `Olivetti-M19-Brochure.pdf` and `33044.pdf`, these PDFs were removed
from the repository in December 2026 because they are third-party copyrighted
documents; the entries below remain as citations. The GLaBIOS ROMs moved to
`third_party/glabios/`._

- `33044.pdf` — TH99 card 33044 (M19 motherboard) [C].
- `faraday-xt-controller-fe2010-*.pdf`, `fe2010-*.pdf`, `pt8010af-vs-fe2010a-*.pdf`
  — Faraday FE2010/FE2010A gate-array datasheets + Proton clone notes.
  Extraction in `docs/fe2010-datasheet-notes.md`: port map 0x00-0x0F DMA /
  0x20-21 PIC / 0x40-43 PIT / 0x60-63 PIO / 0x81-83 DMA pages / 0xA0 NMI mask;
  I/O decode ignores A10-A15 (mirrors); 1 wait state on all I/O+DMA; KBD data
  reg 0x60 raises IRQ1 only when a char is present and is cleared by 0x61
  bit7 (confirms the F3f model); 0x61 bit6 = kbd clock; 0x62 = switch reg
  (VID0/VID1 video-type pins = mono/colour strap); 0x63 = config reg (RAM
  banks 1/2/3 = 256/512/640K, turbo bits on FE2010A). FE2010 has NO video
  logic — 0x3DBh/640x400 stay M19-specific [TBD, next lead:
  Olivetti_M21_M24_Theory_of_Operation_Nov84.pdf].
- `glabios-0-4-2-8f.ROM`, `glabios-0-4-2-vf.ROM` — NOT Olivetti: GLaBIOS 0.4.2
  (Reboot the Past, GPLv3, (C) 2022-26) reference XT BIOS, 8 KB each; see
  `docs/glabios-rom-notes.md`. Does not settle BIOS 3.62-vs-3.71 [TBD].
- `intel-iapx-8086-8088-and-80186-*-part-1/2-*.pdf` — Intel handbooks: cycle
  counts for the H3 timing ledger + authoritative 80186+ opcode list.
- `Olivetti-M19-Brochure.pdf` — original of brochure-39552-transcription.md.
- `Olivetti_M21_M24_Theory_of_Operation_Nov84.pdf` — M21/M24 (successor)
  theory of operation, 12 MB, not yet extracted — best lead for 0x3DBh /
  640x400 video [TBD].

## M21/M24 Theory of Operation extraction (2026-11-29)

`docs/m21-m24-theory-of-operation-notes.md` from
`m-19/docs/Olivetti_M21_M24_Theory_of_Operation_Nov84.pdf` (291 pp, Nov 1984,
internal Z): display RAM = 32K at B8000-BFFFF [C]; **640x400 = one 32K page,
4 x 8K row-segments at B8000/BA000/BC000/BE000 (line n at B8000+0x2000*(n mod 4)),
1 bpp bit7-first, bg black, fg = 16 colours/greys via 3D9 bits 0-3** [C —
upgrades the seasip note from [S]]; mode regs: 3D8 = mode1 (bit0 HRES 80x25,
bit1 GRAPH, bit3 VIDE enable, bit4 = 640x400/640x200, bit5 blink/bg-intensity),
3DE = mode2 (bit0 M20, bit2 SETSEL, bit3 PAGESEL, ...), 3D9 = colour select,
3D0/3D1 = 6845, 3DA status, 3DB/3DC light pen, 3DD LUT; 6845 values
scrambled by PAL+EPROM (table at A-9) so IBM register writes convert
transparently; "16 shades of grey" = 16-colour palette on the mono display
[C]. M19-specific 3DBh semantics still [TBD] — check against the M19 BIOS.

## G1: M19 BIOS video-port decode (2026-11-29)

`docs/step-g1-notes.md`: 3D8 readable mode-select (boot writes 0x29 = mode 3;
0x00 blanks during mode switch), 3D9 colour (0x30/0x3F), 3DE readable
mode-select-2 reset-cleared, 3DF write-only latch, 3DB = extension control
latch written every video setup (F000:F5DD, AH|BL, bit7 set) - bit meanings
[TBD]; M19 mode 0x40 likely 640x400 [S]; 640x400 layout [C family via M24/M21
ToO p.156]: B8000/BA000/BC000/BE000 8K segments, 1bpp bit7-first, fg 3D9 bits
0-3. Cross-check M19-specific 3DBh against the M19 Hardware-Informationen
when obtained [TBD].

## G2: 6845/640x400 render path (2026-11-29)

`docs/step-g2-notes.md`: mode 0x40 = 640x400 [C BIOS decode: 3D8=0x1E bit4
+ 3DB=0xA2 bit1; mode 6 = 0x1E + 3DB=0xA0 -> 640x200]. Layout [C family]:
line n -> B8000+0x2000*(n%4)+(n//4)*80, 1bpp bit7-first, fg=3D9 bits 0-3.
video.py implements it (hires400_active, pixel_640x400, fg_640). 128 tests
OK. Open: 3DB remaining bits, IVT[1Dh] 6845 table (R6=200) for 640x400
[TBD].

## G3: 3DBh reverse-engineered from BIOS (2026-11-29)

`docs/step-g3-notes.md`. Hardware-Informationen 04/071/M19/2.87 declared
unobtainable; bit map derived from per-mode INT 10h AH=0 probes instead:
3DB bit7 always set, bit1 = 640x400 (mode 0x40), bit2 = 80-col text echo,
bit0 = caller BL, bit5 path flag [C table, rest S]. Full per-mode table of
3D8/3DB/3D9/3DF writes recorded there. 128 tests OK.

## Plantronics ColorPlus register model (2026-12-14)

Earlier code guessed 3DDh bit0 = "second plane". Replaced with the model
from John Elliott, *Plantronics ColorPlus: Notes*
(seasip.info/VintagePC/plantronics.html, 2015) [S]: 3DDh bit4 = 320x200x16,
bit5 = 640x200x4, bit6 = swap planes, bit4 wins if both set; plane 0 at
B8000, plane 1 at BC000. Pixel packing taken from 86Box
`src/video/vid_cga_colorplus.c` and MAME `src/devices/bus/isa/cga.cpp`
(old Plantronics code, disabled with `#if 0`, so a weaker second
source), which agree [S]; the plane-swap model follows 86Box. 320x200x16 = plane 0
pair (R hi, G lo) + plane 1 pair (B hi, I lo); 640x200x4 = plane 0 bit0,
plane 1 bit1 into the CGA 4-colour palette. Elliott's prose assigns
"red" to plane 0 in 640x200x4, which does not match either emulator's
code; the code is followed. Not checked against M19 hardware: the M19 BIOS
never writes 3DDh during INT 10h mode sets (step G3 probe), so ColorPlus
modes are set by programs directly. Whether 3DDh reads back on the M19 is
unknown; the model returns the latch.

