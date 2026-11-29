# M19 Emulator — Project History and Design Diary

This document tells the story of how the M19 emulator was built: the order of
milestones, the bugs that shaped the model, the evidence used at each step, and
the doctrine lessons that came out of the work. It is a narrative companion to
the precise [`reference-manual.md`](reference-manual.md) and the practical
[`user-manual.md`](user-manual.md).

The project uses confidence marks throughout:

- **[C]** confirmed by two agreeing sources, byte-level evidence, or executing
  the real code;
- **[S]** single source, inference, or a documented simplification;
- **[TBD]** unknown, deferred, or awaiting a source.

Dates are the dates of the commits/work, not claims about when the historical
machine was designed.

---

## 1. Before the emulator: the machine and the evidence

The Olivetti M19 is a compact 1986 entry-level IBM-PC/XT-compatible desktop:
Intel 8088 or NEC V20 at 4.77 MHz (8 MHz with the optional dual-speed kit),
256–640 KB RAM, CGA/Plantronics video with a special 640×400 monochrome mode,
one or two 360 KB 5.25" floppy drives, and an optional 10 MB SCSI hard disk. In
the UK it was also sold as the **Acorn M19**; in France as the **LogAbax
Persona 1300**. The ETV 260/500 word processors derive from it. See
`../resources.md` and `brochure-39552-transcription.md` for the source trail.

The project did not begin from a generic PC emulator. It began from a
deliberate constraint: **execute the real M19 BIOS**, not a synthetic BIOS,
and reconstruct only what the evidence supports. That decision drove the entire
architecture.

Three evidence windfalls unlocked the build:

1. **The ROMs** — the 16 KB MBM27128 BIOS ("Resident Diagnostics Rev 3.62")
   and the 8 KB MBM2764 character generator, obtained from the archive.org
   item `olivetti-m19-bios` and independently MD5-matched against Andrew's
   uploaded EPROM dumps.
2. **The disks** — the "Getting to Know the M19" 360 KB ImageDisk dump, the
   M19 Customer Test file set, and a period Olivetti OEM MS-DOS 3.20 +
   GW-BASIC 3.16 file set.
3. **The documents** — Olivetti's March 1986 technical brochure (Cod. 39552),
   the Acorn M19 APP086 manual, John Elliott's CGA notes, the 86Box M19
   implementation and issue #4739, and the BIOS itself as a disassembly
   oracle.

The BIOS was not treated as a black box. Its POST groups, print path, floppy
commands, keyboard protocol, and crash paths were decoded from the executing
code and recorded in `step-*.md` notes. Every emulator fix was tied to a
specific observed failure.

---

## 2. M5.1a — the core (2026-11-27)

The first milestone built the machine from scratch:

- `cpu8088.py` — an 8088 interpreter covering the documented base instruction
  set, with segment overrides, REP/REPNE string operations, the full ALU
  family, MUL/DIV, shifts/rotates, interrupts, and the single-step trap.
- `memory.py` — a 1 MB physical space with 20-bit wrap and 8088 segment:offset
  addressing; 16-bit accesses are modelled as two 8-bit bus cycles.
- `video.py` — a 6845-shaped CGA core, Plantronics Colorplus plane select, and
  the M19 3DBh control register.
- `organs.py` — PIC 8259, PIT 8253, and an initial keyboard/UART model.
- `machine.py` — the port bus, interrupt dispatch, and the tick/run loop.

The first suite was 38 tests. The CPU intentionally raises `UnimplementedOpcode`
for NEC V20 extensions and 80186+ forms rather than guessing. That decision
survives into 1.0.

The initial video work already identified the M19's distinctive path: a
640×400 monochrome mode behind port 3DBh, with the memory layout unresolved at
that point.

---

## 3. M5.1b0 — the real BIOS runs (2026-11-27)

The ROMs arrived and were committed as base64 `.b64` artifacts. The emulator
mapped the 16 KB BIOS through `F0000–FFFFF` in four 16 KB windows, matching the
8088 reset state:

```
CS=FFFF, IP=0000 -> physical FFFF0 -> ROM offset 3FF0
EA 5B E0 00 F0    JMP F000:E05B
F000:E05B         physical FE05B -> ROM offset 205B
```

The character generator was validated by its first glyph: character 0x01 at
offset 0x10 is the IBM smiling face (`7E 81 A5 81 BD 99 81 7E`). That is
strong byte-level evidence that the 8 KB dump is the right chip.

The first real-BIOS test ran 2000+ opcodes from reset. The suite grew to 43
tests.

### Doctrine lesson: binary artifacts are base64

A raw-binary commit was corrupted by a file-push path that performed UTF-8
expansion on high bytes. The ROMs were re-committed as base64 text and
byte-identity was verified. Every binary artifact in the repository now follows
that rule.

A second, subtler lesson followed: some file-read paths truncate at 64,000
characters. Two large `.b64` files were silently truncated and had to be
reassembled from chunks. The repository convention is now to verify large
artifacts by directory listing (blob SHA + size), not just by fetching content.

---

## 4. M5.1b1 — floppy, DMA, and the first boot target (2026-11-27)

The floppy path was built in three steps:

1. **ImageDisk parser** (`imd.py`) — a full parser for Dave Dunfield's
   ImageDisk 1.18 format. The real GTK dump decoded to the standard 360 KB
   geometry (40 cylinders × 2 heads × 9 sectors × 512 bytes), with a valid
   MS-DOS 2.x BPB (OEM "Olivetti", media `FDh`) and a readable FAT12 root
   directory. The parse is byte-exact against the real 355,731-byte dump.
   - The field order is `MODE, CYL, HEAD, NSEC, SECSZ`: sector **count** before
     sector **size code**. Getting it backwards silently misaligns the map.
2. **µPD765 FDC** (`fdc.py`) — DOR, Main Status Register, the 3F5
   command/result state machine, reset behaviour, SPECIFY, SENSE INTERRUPT
   STATUS, RECALIBRATE, SEEK, SENSE DRIVE STATUS, READ ID, and READ DATA.
   IRQ6 and DRQ2 wiring follow PC/XT doctrine.
3. **8237 DMA** (`dma.py`) — channels, base/current address and count, page
   registers, mask/mode registers, terminal count, auto-init, and the channel-2
   pump that streams FDC bytes to memory. Channel 0 refresh is driven by PIT
   channel 1 (an M19-specific wiring discovered in the BIOS POST).

The boot target was the GTK diskette: read track 0 through INT 13h AH=02 into
`0000:7C00`, then jump to the boot sector. That target drove the next phase.

---

## 5. M5.1b2 — making the real POST pass

This was the longest phase. The BIOS POST is a sequence of hardware tests, and
each failing test exposed a missing or wrong device behaviour. The work was
broken into small steps (D = keyboard, E = screen, F = boot-strap) with a
decode note and a test at each step.

### 5.1 CPU and DMA timer bugs

- **ALU direction bug**: the `SUB`/`SBB`/`CMP` `reg,r/m` forms computed
  `rm - reg` instead of `reg - rm`. The BIOS DMA Timer rate test
  (`SUB BX,CX`) produced `0xFFF8` instead of `0x0008`. Fixed; the POST moved
  on.
- **8237 temporary register**: the BIOS DMA Control test writes the master
  clear port and expects the temporary register to read 0, then writes/reads
  back channel 3's count 65,536 times. The register and clear semantics were
  added.
- **PIT cycle model**: the BIOS "RT Clock" test latches PIT channel 0 twice
  with two `IN DX` instructions between and requires the delta to fall in a
  window. The `0xEC–0xEF` port-I/O forms were priced at zero cycles, collapsing
  the delta to 9; pricing them at the bus cost made the test pass.

### 5.2 The keyboard was not an XT keyboard

The original model assumed the IBM XT 8255 port-0x60 scancode path. The BIOS
hung in a matrix-scan loop. Decoding the ROM showed a custom INT 16h path and
an INT 14h serial handshake on COM1 (0x3F8). The keyboard model was split:

- PPI port 0x60 for scancodes and IRQ1;
- an 8250 UART for the POST handshake byte `0x2A`;
- a port-0x61 reset pulse that makes the keyboard run its self-test and deliver
  `0xAA` then `0x00`.

The serial handshake bytes must **not** raise IRQ1. A spurious IRQ1 made BIOS
INT 09 read an empty port 0x60 as `0x00`, enqueue a phantom null key, and the
DOS CON driver mapped that to Ctrl-C. This produced a mysterious abort in the
middle of the DOS banner; the fix was to keep IRQ1 exclusively for PPI
scancodes.

### 5.3 The screen path

The print path is a ROM loop using INT 10h AH=0E. Early on, every character
was written to `B8000` because the cursor never advanced. Decoding the teletype
path found a real CPU bug: the ModR/M form `mod=00, rm=110` is a **direct
address** and defaults to DS, not SS. The emulator used SS, read the column
count from the wrong place, and took a degenerate full-screen scroll on every
character. Fixing the segment default made the full POST render, matching the
ROM string table in text, order, and 40-column layout.

### 5.4 The boot-strap

Five FDC bugs blocked the first INT 13h boot-sector read:

1. the Main Status Register's CB bit was wrong;
2. the command code was lost after SENSE INTERRUPT;
3. READ DATA used command 0x06 instead of the BIOS's expected decode;
4. the reset interrupt storm produced stale SENSE entries (the BIOS expects a
   single interrupt per reset release);
5. the end-of-execution IRQ6 was missing.

With those fixed, the boot sector loaded:

```
0x7C00: E9 EF 00 4F 6C 69 76 65 74 74 69   ; "Olivetti"
```

The BIOS jumped to `0000:7C00`; the boot sector parsed its BPB and loaded
`IO.SYS`/`MSDOS.SYS`. Multi-sector INT 13h reads, head/cylinder crossings, and
the 64 KB DMA wrap were verified against the image.

### 5.5 The B021 crash and the phantom Ctrl-C

After the boot sector, execution eventually crashed at physical `0xB8053`
(video RAM). The investigation went through several hypotheses:

- the kernel was not relocated (it was not supposed to be at B021);
- a device-list linker never ran;
- the terminate path walked an empty list head into the IVT.

The real trigger was the **DOS break-check**: every fourth character, the
console driver performs a non-destructive read and found phantom `0x0000` keys
in the BIOS buffer. Those came from spurious IRQ1s on the serial `0x2A`
handshake. The BIOS read an empty port 0x60 as `0x00` and enqueued it; the M19
CON driver maps null to Ctrl-C. The banner was aborted mid-print. Keeping the
serial handshake off IRQ1 fixed the boot path and let the DOS banner print
through the real CON driver.

### 5.6 The 8-bit DEC bug

The last boot blocker was not a device at all. DOS's `GETTHISDRV` does an
8-bit `DEC AL`; the emulator's group-5 `DEC` clobbered CF. DOS then thought the
drive was bad, skipped `FATREAD`, left `THISDPB` unset, and divided by
`CLUSFAC=0` (`Divide overflow`). Preserving CF across `INC/DEC rm8` fixed the
boot and produced the first real MS-DOS 2.11 prompt.

This is the canonical example of the project's method: a device-level symptom
(divide overflow during boot) had a CPU-flags root cause.

---

## 6. Phase G — the 640×400 mode

The M19's distinctive video mode is 640×400 monochrome, selected through port
3DBh. The layout was initially inferred from the Olivetti M24 mode-40h family:
four 8 KB row-sets at `B8000`, `BA000`, `BC000`, `BE000`, row `y` in bank
`y % 4`, 80 bytes per line, 1 bit per pixel MSB-first. That model was [S] and
initially guessed that 3DBh **bit0** enabled the mode.

A later decode pass tightened this considerably:

- The BIOS mode-set path (`F000:F133–F241`) maps mode number `0x40` to the
  mode-6 parameter tables and writes `3D8h = 0x1E` (640-wide).
- The helper at `F000:F5DD` writes `3DBh = AH|BL` on every video setup. It
  writes `0xA2` for mode `0x40` and `0xA0` for plain mode 6. **3DBh bit1 is
  the 640×400 select**, not bit0.
- The BIOS also exposes `3DEh` (mode select 2, readable and reset-cleared) and
  `3DFh` (a write-only extension latch).
- The M21/M24 *Theory of Operation* (November 1984, p.156) confirms the
  four-row-segment layout and that the foreground is chosen by `3D9h` bits
  0–3 (16 colours / grey shades on the mono monitor).
- Per-mode INT 10h probes (`step-g3-notes.md`) produced the full 3DBh write
  table, including bit7 always set and bit0 = the caller's BL.

The emulator now uses `hires400_active() = (3D8h bit4) and (3DBh bit1)`,
renders the four-row-segment layout, and exposes `fg_640()`. The earlier
bit0 model was retracted. A snapshot of the GTK `P0MENU` program actually
selects **mode 6 / 640×200** in our run (the tool prints `640x200 c2`), so the
earlier “640×400 menu” label was wrong; the 640×400 path is covered by direct
mode-`0x40` tests and the period monitor capability, not by that snapshot.

The brochure's "16 shades of grey" is still an open question. The 1-bit
640×400 mode plus a 4-bit foreground selector does not by itself explain 16
grey levels; the emulator flags this as [TBD] rather than inventing a
multi-level pixel format.

---

## 7. Phase H — DOS 3.20, GW-BASIC, and the writable floppy

The period DOS 3.20 file set used `IBMBIO.COM`/`IBMDOS.COM`, while the GTK boot
sector looked for `IO.SYS`/`MSDOS.SYS`. `tools/mkdos320.py` patches the two
11-byte name literals in the boot sector and lays the files out contiguously,
with the two system files first. The resulting 360 KB image boots to `A>` and
runs GW-BASIC 3.16.

The first GW-BASIC conformance target was `GWBASIC HELLO` followed by `RUN`.
That worked because GW-BASIC loads and runs `HELLO.BAS` from its command line;
it did **not** prove interactive input. When shifted input was typed inside
GW-BASIC, the emulator eventually printed:

```
FATAL: Internal Stack Failure, System Halted.
```

The diagnosis is one of the more interesting findings of the project:

1. GW-BASIC installs its own INT 09 handler at `0E3D:5F95`.
2. That handler reads port `0x60`, then chains through `INT 0xEF` to the DOS
   stack-switch wrapper at `0070:02A5`, which far-calls the BIOS INT 09 at
   `F000:E987`.
3. All three handlers must see the **same make code**.
4. The original keyboard model was a FIFO that popped on every read. The first
   handler consumed the code; the BIOS saw `0xFF`; the BDA keyboard buffer
   stayed empty; GW-BASIC's editor never received the key.

The fix was to model port 0x60 as a **scancode latch held while IRQ1 is in
service**. Outside interrupt service a read drains the next queued byte, which
preserves the POST self-test semantics; inside the IRQ1 chain the latch is
stable until the handler acknowledges it with a port-0x61 pulse. Interactive
GW-BASIC then accepted `RUN "HELLO"` and `PRINT "M19"` with full shifted ASCII,
with no FATAL.

An earlier attempt to solve this with a serial-first/PPI-fallback keyboard
route was abandoned: a test using `GWBASIC HELLO` had produced a false positive
because GW-BASIC auto-runs the named program, so the serial path appeared to
work when it did not. The real fix came from tracing the INT 09 chain.

### 7.1 Floppy writes

DOS `FORMAT B:` initially failed with "Drive not ready" and then "Unable to
write BOOT". The write path exposed three gaps:

1. **No WRITE DATA / FORMAT TRACK** — the FDC raised loudly for the whole
   write/format family.
2. **No DMA memory→I/O** — channel 2 only handled I/O→memory (floppy reads).
3. **No verify mode** — DOS's post-format verify programs the 8237 verify
   transfer (mode `0x42`), which consumes the FDC stream but does not write
   memory. The pump ignored it.

The implementation added mutable `bytearray` images, write-protect handling,
WRITE DATA/WRITE DELETED/READ DELETED/FORMAT TRACK, DMA memory→I/O, and verify
mode. A multi-sector write bug also surfaced: DOS sends one sector with EOT=9
and relies on terminal count, so `finish_write` must stop at the DMA-supplied
sectors rather than treating the missing EOT sectors as an error.

`FORMAT B:` then completed (362,496 bytes total/available) and `COPY HELLO.BAS
B:` produced a readable FAT12 file.

### 7.2 Making it usable from the CLI

The final 1.0 usability gap was that the window had no drive B and no way to
save changed images. `--disk-b` now inserts a second drive (a missing path
starts as a blank unformatted 360 KB image), and `--save-disk`/`--save-disk-b`
write the changed raw images on exit. This makes the FORMAT/COPY workflow
reachable without writing test code.

---

## 8. Performance work

The first full 8M-step boot took about 23 seconds on CPython. Three changes
brought it to about 10 seconds (~0.8 M instructions/s):

1. Inlined instruction fetch and a cached CS per step.
2. O(1) PIC pending-IRQ selection instead of scanning.
3. A tick fast path: skip `dma.pump()` unless the FDC is executing, use local
   PIT channel lists, compute PIT reloads only on wrap, and keep the hot PIC
   check inline.

The optional iAPX timing ledger originally added a per-step check. It is now
installed by wrapping `_exec`, so the default path pays nothing when the ledger
is disabled.

`tools/bench.py` records a tight-loop rate and a real BIOS+disk boot rate.
PyPy remains the cheapest interpreter-level speedup; a dispatch-table core is
the structural step.

---

## 9. The 1.0 test suite

The suite grew with the machine:

| Stage | Tests |
|---|---:|
| M5.1a core | 38 |
| real BIOS from reset | 43 |
| ImageDisk parser + ROM | 58 |
| FDC/DMA first path | 75 |
| boot probes and POST | 98–124 |
| DOS prompt / interactive DOS | 162 |
| DOS 3.20 + GW-BASIC | 173 |
| writable FDC + keyboard latch | 180 |
| drive B + image save | 182 |
| manuals + READ ID regression | 183 |
| docs/FE2010 merge (video bit1, CPU/PIC/PIT edge fixes) | 252 |

The five skips are the `TestRoms` tests, which require decoded raw `.bin`
ROMs; the committed `.b64` artifacts cover the boot, DOS, GW-BASIC, FDC, DMA,
video, FAT, IMD, CLI, and regression tests.

---

## 10. Doctrine lessons that shaped the repository

1. **Execute the real ROM.** Synthetic BIOS stubs would have hidden the very
   behaviours that make the M19 interesting (serial keyboard, 3DBh video,
   custom POST).
2. **Trace before fixing.** Every major fix has a `step-*.md` note with ROM
   addresses, observed values, and the discriminating experiment. Several
   early hypotheses (B021 relocation, keyboard matrix) were wrong and were
   recorded as such.
3. **Binary artifacts are base64.** Raw binary pushes corrupted data; large
   base64 pushes truncated at 64,000 characters. Verify by blob SHA + size.
4. **Tests are the commit gate.** Every code delta comes with a regression test;
   every historical claim carries a confidence mark.
5. **Fail loudly on unknowns.** V20 opcodes, unsupported FDC commands, and
   unmodelled PIT modes raise instead of silently producing plausible garbage.
6. **A false positive is worse than a gap.** The `GWBASIC HELLO` episode is
   documented because it looked like success and delayed the real keyboard fix.

---

## 11. Commit landmarks

| Commit | Milestone |
|---|---|
| `73bb2a1` | M5.1a core (38 tests) |
| `07e46dd` | Real BIOS runs from reset |
| `293e173` | ROMs committed as base64 |
| `50e7d07` | ImageDisk parser |
| `73dada1` | FDC + DMA first path |
| `1acf4d4` | POST passes DMA timer/control; CPU SUB fix |
| `c2707f6` | Keyboard self-test / port-0x61 reset |
| `c3ce9f6` | ModR/M direct-address segment fix |
| `d054d3b` | Boot-sector read fixed (five FDC bugs) |
| `b351d13` | Multi-sector INT 13h verified |
| `abe4000` | Phantom Ctrl-C fixed (serial handshake off IRQ1) |
| `6b554ae` | 8-bit DEC CF fix; DOS 2.11 prompt |
| `adedaa1` | Headless CLI, frames, live Tk window |
| `ec45858` | 640×400 four-bank layout; DOS 3.20 + GW-BASIC |
| `81e00d3` | Shift/break keyboard + paced queue |
| `4c674c5` | Performance fast path |
| `c6a911d` | 640×400 menu validation + snapshot tool |
| `aaf2052` | FAT12 disk tool + period .BAS files |
| `b3fe46d` | Diagnostic iAPX ledger |
| `24bffea` | Zero-cost ledger when disabled |
| `830ae74` | Writable FDC + GW-BASIC keyboard latch |
| `1586869` | Drive B + save images; M5.1 marked complete |
| `c1f0841` | Merge docs/FE2010: 3DBh bit1 video, CPU/PIC/PIT edge fixes (252 tests) |

The full source history is in git; the per-step decode notes are the detailed
appendix to this narrative.
