# Olivetti M19 Emulator — User Manual

This manual is for people who want to **run** the emulator: boot the machine,
type at the DOS prompt, use GW-BASIC, format a floppy, take screenshots, and
recover when something goes wrong. For the internal design, port maps, device
models, and API reference, see the companion
[`reference-manual.md`](reference-manual.md).

The emulator is a from-scratch reconstruction of the **Olivetti M19** (1986),
an entry-level IBM-PC/XT-compatible desktop computer. It executes the real M19
BIOS ROM, boots real MS-DOS disk images, and runs the period GW-BASIC 3.16.
No MAME, PCem, 86Box, or other emulator is wrapped or called.

- Status: **M19 1.0 functional**.
- Test suite: **252 tests, 5 skipped**. The five skips are the raw-ROM tests
  (`test_rom.py`), which need decoded `.bin` files; the committed `.b64`
  artifacts are sufficient for the boot/DOS/GW-BASIC/FDC/video tests.
- Reference host: CPython 3.15 on macOS/arm64; Linux is supported by the same
  code. Peripherals other than the keyboard, video, floppy, serial POST
  handshake, PIT, PIC, and DMA are outside the 1.0 scope.

---

## 1. What works

| Area | Status |
|---|---|
| Real BIOS POST | Passes (CPU, ROM, DMA timer/control, interrupts, keyboard, video, RAM, PIT/RT clock) |
| MS-DOS 2.11 ("Getting to Know" disk) | Boots to `A>`, runs `AUTOEXEC.BAT`, P0LOGO (CGA/640×400 video path) |
| Rebuilt Olivetti OEM MS-DOS 3.20 | Boots to `A>`, `DIR`, `FORMAT`, `COPY`, `SYS` |
| GW-BASIC 3.16 | Interactive; full shifted ASCII; `RUN "HELLO"` and `PRINT "M19"` |
| Floppy reads | 360 KB, 40 cylinders × 2 heads × 9 sectors × 512 bytes |
| Floppy writes | WRITE DATA, FORMAT TRACK, write-protect, DMA memory→I/O |
| Video | CGA text/graphics, Plantronics Colorplus, M19 640x400 mono |
| Keyboard | 86-key set-1 scancodes, shift make/break, paced queue, live window |
| Screenshots | Text and pixel frames to PPM/PNG; GTK program snapshots |
| Timing | Coarse per-instruction model plus an optional diagnostic iAPX ledger |

Deferred beyond 1.0: NEC V20 opcode extensions, SCSI/hard-disk emulation,
cycle-accurate 8088 bus timing, and the "16 shades of grey" / composite-video
question. These are documented in the reference manual rather than guessed at.

---

## 2. Requirements and installation

### 2.1 Requirements

- **Python 3.10 or newer** (developed and benchmarked on CPython 3.15).
- No third-party Python packages are required for the emulator or the headless
  runner.
- **Tkinter** is required only for `--window`. On macOS, the python.org
  installer includes it; on Debian/Ubuntu install `python3-tk`.
- The repository checkout already contains the ROMs and disk images the
  defaults use. They are committed as base64 `.b64` text files, not raw
  binaries (see §9).

### 2.2 Getting the code

```bash
git clone https://github.com/telperion2025/Olivetti-History-and-Emulation.git
cd Olivetti-History-and-Emulation/m-19
```

All commands below are run from the `m-19/` directory.

### 2.3 Sanity check

```bash
python3 -m unittest discover -s tests
```

Expected: `OK (skipped=5)` when the hardware images are present. The five skips
are `TestRoms`, which requires decoded raw `.bin` ROMs; the boot, DOS,
GW-BASIC, FDC, DMA, video, and CLI tests still run from the committed `.b64`
artifacts.

---

## 3. Quick start

### 3.1 Headless boot to DOS

```bash
python3 -m m19
```

This runs the real BIOS POST and boots the default "Getting to Know the M19"
diskette (`disks/M19GTK.IMD.b64`) to the MS-DOS 2.11 prompt. It stops after
8,000,000 CPU instructions (about 10 seconds on the reference host) and prints
the final CP437 text screen on stdout. A one-line summary goes to stderr:

```
[m19] 8,000,000 steps in 10.2s (0.78 M instr/s), CS:IP=..., screen 80x25 text, stopped on step limit
```

Because the default boot reaches `AUTOEXEC.BAT`, the screen normally shows the
P0LOGO tutorial rather than a bare prompt. Add `--no-autoexec` to hide
`AUTOEXEC.BAT` in the in-memory image and stop at a clean `A>`.

### 3.2 Interactive window

```bash
python3 -m m19 --window
```

A Tk window opens with the live screen, a menu bar and a status bar. Type
with the host keyboard; the emulator maps keys to M19 scancodes. Everything
else is in the menus: insert or eject disks, save a changed disk, paste text,
pause, reset, and zoom. `-w` is short for `--window`. Close the window to
stop; if a disk has unsaved changes you are asked whether to save it first.
See [section 5](#5-the-live-window) for details.

### 3.3 Clean DOS prompt

```bash
python3 -m m19 --window --no-autoexec
```

The BIOS asks for the date and time; press **Enter** twice to accept the
defaults, then use the `A>` prompt. `DIR` lists the disk.

### 3.4 DOS 3.20 and GW-BASIC

```bash
python3 -m m19 --disk disks/M19DOS320.b64 --window
```

Press Enter twice at the date/time prompts, then:

```text
A>GWBASIC
Ok
RUN "HELLO"
HELLO FROM M19
Ok
```

`GWBASIC HELLO` also works: GW-BASIC loads and runs `HELLO.BAS` from the
command line. The interactive `RUN "HELLO"` path exercises the shifted
keyboard and the full GW-BASIC line editor.

---

## 4. Command-line reference

```text
python3 -m m19 [options]
```

| Option | Default | Meaning |
|---|---|---|
| `--bios PATH` | `roms/bios-27128.bin.b64` | 16 KB 27128 BIOS dump (raw or `.b64`) |
| `--chargen PATH` | `roms/pcf3-2764.bin.b64` | 8 KB 2764 character generator (raw or `.b64`) |
| `--disk PATH` | `disks/M19GTK.IMD.b64` | Drive A image (IMD or raw, raw or `.b64`) |
| `--disk-b PATH` | none | Drive B image; a missing path starts as a blank unformatted 360 KB image |
| `--save-disk PATH` | none | Write drive A's current raw image on exit |
| `--save-disk-b PATH` | none | Write drive B's current raw image on exit |
| `--no-disk` | off | Leave drive A empty (ROM POST only) |
| `--no-autoexec` | off | Mark `AUTOEXEC.BAT` deleted in memory and boot to a clean `A>` |
| `--steps N` | `8000000` headless / unlimited with `--window` | Stop after N CPU instructions |
| `-w`, `--window` | off | Open the Tk window |
| `--scale N` | 0 = fit the screen | Window zoom over 640x400 (also View menu) |
| `--fps N` | `15` | Window refresh rate |
| `--seconds N` | none | Stop after N wall-clock seconds |
| `--halt-idle N` | `200000` | Stop after N idle HLT slots |
| `--frame PATH` | none | Write the final frame as `.png` or `.ppm` |
| `--watch` | off | Redraw the text screen as it changes |
| `--interval N` | `0.5` | Seconds between `--watch` updates |

### 4.1 Exit codes

| Code | Meaning |
|---|---|
| `0` | Normal completion (step/time/HALT limit reached) |
| `2` | Bad input/configuration (missing file, bad ROM, malformed IMD) |
| `3` | Emulator fault (an unimplemented opcode or internal consistency error) |

A config error prints a single `m19: ...` line on stderr. An emulator fault
prints the faulting `CS:IP`; please include that line in any bug report.

### 4.2 Useful invocations

```bash
# Quick partial POST (about 3 seconds)
python3 -m m19 --steps 2000000

# Run AUTOEXEC/P0LOGO and save the active frame
python3 -m m19 --steps 12000000 --frame logo.png

# Watch the POST text appear
python3 -m m19 --watch

# No disk: BIOS ROM tests only
python3 -m m19 --no-disk

# Custom media
python3 -m m19 --bios other.bin --chargen pcf3.bin --disk other.imd
```

`--steps` counts 8088 instructions, not wall-clock time. Because the
interpreter is much faster than the original 4.77 MHz machine in some
instruction mixes and much slower in others, use the printed instruction rate
as a guide rather than as a cycle-accurate clock.

---

## 5. The live window

```bash
python3 -m m19 --window
python3 -m m19 --window --scale 2
python3 -m m19 --window --fps 30
```

The window shows the current video surface, a menu bar and a status bar.

Every video mode is shown at the shape of the M19's 640x400 monitor: 640x200
modes (80-column text, CGA hi-res, ColorPlus 640x200) are line-doubled and
320x200 modes (40-column text, CGA/ColorPlus 320x200) are pixel-doubled, so
text and graphics keep their real proportions. The window then picks the
largest zoom that fits your screen (`--scale N` or the View menu overrides
it). **F11** toggles full screen (Esc also leaves it).

**Menus**

| Menu | Items |
| --- | --- |
| File | Insert Disk in A:/B: (IMD, raw or `.b64`), Insert Blank Disk in B:, Save Disk A:/B: As…, Eject Disk A:/B:, Save Screenshot… (PNG/PPM), Quit |
| Edit | Paste Text (types the clipboard into the M19, at the pace the program reads keys), Copy Screen Text |
| Machine | Pause (**F12**), Reset (cold boot, disks stay in the drives), Send Ctrl+Alt+Del, Send Ctrl+Break |
| View | Zoom 1×–4×, Full Screen (**F11**), Status Bar |
| Help | Keyboard and Controls, About |

F10 and Alt+letter belong to the M19 (GW-BASIC uses them), so the menu bar is
opened with the mouse.

**Status bar**

The status bar shows whether the machine is Running, Paused or Stopped, the
emulation speed in million instructions per second, the video mode, and the
disk in each drive. A dot (●) before a drive means its motor is on; a `*`
after the disk name means it has changes that have not been saved.

**Disks and unsaved changes**

Disks are edited in memory. If you close the window, eject a disk or insert
another one while a disk has unsaved changes, the window asks whether to save
it to an image file first. Images are saved as raw 360 KB `.img` files; the
suggested name sits next to the original. A drive named with `--save-disk` or
`--save-disk-b` is written to that path automatically on close, as before.

If the emulator hits an error, it stops and says so in a dialog instead of
closing, so you can still save your disks or reset.

### 5.1 Keyboard behaviour

- Host key events are translated to **set-1 IBM PC scancodes**.
- Letters, digits, punctuation, Enter, Space, Backspace, Tab, Escape, arrows,
  Home/End, PgUp/PgDn, Insert/Delete and F1–F10 are mapped.
- Ctrl and Alt combinations send the Ctrl/Alt make code, the key, and the
  break code, so Ctrl+C, Ctrl+S and Alt+letter work. Ctrl+Pause sends
  Ctrl+Break; Pause alone pauses the emulator, as F12 does.
- Uppercase letters and shifted symbols send an explicit shift make code, the
  key, and a shift break code. This is what makes `"`, `:`, `?`, and uppercase
  text work in DOS and GW-BASIC.
- Multi-byte sequences are paced through a queue so the emulated BIOS can
  service each scancode; they do not collapse into one interrupt.
- The port-0x60 scancode is latched while IRQ1 is being serviced. This matters
  because GW-BASIC's INT 09 handler reads port 0x60 and then chains to DOS and
  the BIOS, all of which must see the same make code.
- F11 and F12 are host keys (full screen, pause) and are not sent; the M19
  keyboard has no F11/F12.

The window does
not emulate the M19's speaker, serial ports beyond the keyboard POST
handshake, parallel port, or SCSI/hard-disk interface.

### 5.2 Performance

The interpreter runs at roughly **0.8 million instructions per second** on the
reference CPython 3.15/arm64 host. The full 8M-step boot takes about 10 seconds.
Rendering is capped by `--fps`; the emulator runs a batch of instructions
between redraws. Raising `--fps` makes the display smoother but reduces the
emulated instruction throughput. Closing the window stops the machine.

---

## 6. Working with floppy images

### 6.1 Image formats

The emulator accepts three forms:

1. **Raw sector images** — exactly 368,640 bytes for a 360 KB disk
   (40 cylinders × 2 heads × 9 sectors × 512 bytes).
2. **ImageDisk (`.IMD`)** — decoded by `m19/imd.py`. The repository's
   `M19GTK.IMD.b64` is an ImageDisk 1.18 dump of the tutorial disk.
3. **Base64 text (`.b64`)** — the repository's committed form for binary
   artifacts. The loader detects base64 automatically. This avoids the
   binary-corruption problem of pushing raw bytes through some file APIs.

When an IMD is loaded it is converted to a raw in-memory image. Floppy writes
always operate on that raw image.

### 6.2 Drive A and drive B

By default only drive A is populated. `--disk-b PATH` adds a second drive:

```bash
python3 -m m19 --disk disks/M19DOS320.b64 --disk-b work.img --window
```

If `work.img` does not exist, the emulator creates a **blank unformatted
360 KB image in memory** and prints:

```
m19: drive B starts blank in memory (work.img)
```

`FORMAT B:` then has a disk to format. This is the easiest way to exercise the
writable FDC without preparing an image first.

### 6.3 Saving changes

Floppy writes mutate the in-memory image only. To keep them, name an output
path:

```bash
python3 -m m19 \
  --disk disks/M19DOS320.b64 \
  --disk-b work.img \
  --save-disk-b work.img \
  --window
```

On exit, drive B's raw image is written to `work.img`. Use `--save-disk` for
drive A. Saving always writes a **raw 360 KB image**, even if the input was an
IMD or `.b64`; the emulator does not re-encode ImageDisk or base64. Keep the
original artifact if you need it in its original form.

If you point `--save-disk` at the input `.b64` path, the file will become raw
binary and will no longer be a valid base64 artifact. Use a separate output
path unless you deliberately want a raw image.

### 6.4 Walkthrough: format drive B and copy a file

1. Start with the DOS 3.20 image and a blank B:

   ```bash
   python3 -m m19 --disk disks/M19DOS320.b64 \
     --disk-b work.img --save-disk-b work.img --window
   ```

2. Press **Enter** twice for date/time.

3. At `A>` type:

   ```text
   FORMAT B:
   ```

   When prompted, press **Enter** to confirm. The emulator's FDC executes
   FORMAT TRACK and the DOS verify pass. You should see a report like:

   ```text
   Format complete

       362496 bytes total disk space
       362496 bytes available on disk

   Format another (Y/N)?
   ```

   Answer `N`.

4. Copy a file:

   ```text
   COPY HELLO.BAS B:
   ```

   DOS reports `1 File(s) copied`.

5. Close the window. `work.img` now contains a formatted FAT12 disk with
   `HELLO.BAS`.

You can inspect the saved image with the disk tool:

```bash
python3 tools/disk.py list work.img
python3 tools/disk.py extract work.img HELLO.BAS hello.bas
```

### 6.5 Walkthrough: run a period program

The DOS 3.20 image carries `PEROS.BAS` and `HIPHOP.BAS` as well as
`HELLO.BAS`. From `A>`:

```text
GWBASIC
Ok
LOAD "PEROS"
Ok
RUN
```

The programs are tokenized GW-BASIC and run in the CGA/640×400-capable video
path where they request graphics.

### 6.6 Write protection

`FloppyDrive.write_protect` is a model flag. The CLI does not currently expose
a write-protect switch; tests set it directly. A write attempt on a protected
drive returns a controller "not writable" result (ST1 bit 1), which DOS reports
as a write failure.

---

## 7. GW-BASIC

The rebuilt DOS 3.20 image includes Olivetti's **GW-BASIC Rev. 3.16**,
`GWBASIC.EXE` (82,464 bytes), matching the revision shipped with the M19.

### 7.1 Start and run

```text
A>GWBASIC
Ok
RUN "HELLO"
HELLO FROM M19
Ok
```

`HELLO.BAS` is:

```basic
10 PRINT "HELLO FROM M19"
20 END
```

### 7.2 Type a program

```text
Ok
10 PRINT "M19"
20 GOTO 10
RUN
```

Press Ctrl+C, or use Machine > Send Ctrl+Break, to stop a looping program.
To enter a longer listing, copy it on the host and use Edit > Paste Text.
The Tk front end does not model key release, auto-repeat, Caps Lock,
standalone modifiers, or the numeric keypad beyond `KP_Enter`.

### 7.3 Editing keys

GW-BASIC's line editor receives the same BIOS INT 16h keys as DOS. Backspace,
Enter, arrows, and the function keys are mapped. Shifted characters work
because the window sends shift make/break around the key, and because port
0x60 is latched across the INT 09 chain (GW-BASIC → DOS → BIOS).

---

## 8. Screenshots, frames, and snapshots

### 8.1 Final frame

```bash
python3 -m m19 --steps 12000000 --frame logo.png
python3 -m m19 --steps 2000000 --frame post.ppm
```

`--frame` writes the frame at the end of the run. Text modes render through
the character generator; graphics modes render as pixels. PNG output has no
third-party dependency.

### 8.2 Watch the POST

```bash
python3 -m m19 --watch
```

Redraws the text screen at `--interval` seconds (default 0.5) while the boot
progresses. Useful for seeing which POST group is reached.

### 8.3 Program snapshots

`tools/snapshot.py` boots a GTK tutorial program and writes its active frame
(the program may select 640×200 CGA or 640×400; the tool prints the actual
resolution):

```bash
python3 tools/snapshot.py --program P0MENU --out p0menu.png
python3 tools/snapshot.py --program P0LOGO --out p0logo.png
```

This is how the emulator's video layout was visually compared with the
period screenshot in the archive.org `m-19-gtk` item.

---

## 9. Artifacts and provenance

These artifacts are third-party copyrighted material kept as base64 `.b64`
text for preservation (see `../ASSETS.md`, including removal on request);
`python3 tools/fetch_roms.py` can re-fetch and verify the ROMs:

- `roms/bios-27128.bin.b64` — 16 KB MBM27128 BIOS, "Resident Diagnostics
  Rev 3.62".
- `roms/pcf3-2764.bin.b64` — 8 KB MBM2764 character generator.
- `disks/M19GTK.IMD.b64` — "Getting to Know the M19" 360 KB ImageDisk dump.
- `disks/m19cust-*.b64` — the M19 Customer Test disk file set.
- `disks/M19DOS320.b64` — rebuilt bootable Olivetti OEM MS-DOS 3.20 +
  GW-BASIC 3.16 + `FORMAT.COM`/`SYS.COM` + `HELLO.BAS` + `PEROS.BAS` +
  `HIPHOP.BAS`.

The BIOS/chargen dumps were independently verified against Andrew's uploaded
EPROM dumps (MD5-identical). Provenance, checksums, and source URLs are in
`resources.md` and `docs/`.

`tools/mkdos320.py` rebuilds `M19DOS320.b64` from the uploaded Olivetti OEM
DOS 3.20 file set. It is deterministic; run it from `m-19/` if you change the
file list. The resulting image is validated by `tests/test_dosdisk.py`.

---

## 10. Utility tools

All tools are run from `m-19/`.

### 10.1 `tools/disk.py` — FAT12 image editor

```bash
python3 tools/disk.py list disks/M19DOS320.b64
python3 tools/disk.py extract disks/M19DOS320.b64 HELLO.BAS hello.bas
python3 tools/disk.py add work.img FILE.BAS
python3 tools/disk.py remove work.img FILE.BAS
```

Operates on raw or `.b64` images. The underlying API is `m19/disk.py`
(`Disk`, `read_file`, `write_file`, `delete_file`, directory iteration).

### 10.2 `tools/timing.py` — optional iAPX ledger

```bash
python3 tools/timing.py --steps 2000000
```

Runs the boot with the diagnostic instruction/cycle ledger enabled and reports
the opcode mix and estimated iAPX 86/88 cycles. This is **diagnostic only**;
the PIT still uses the emulator's coarse per-instruction model. See the
reference manual's timing chapter for why the ledger is not a cycle-accurate
claim.

### 10.3 `tools/bench.py` — throughput

```bash
python3 tools/bench.py
```

Reports a tight `JMP` loop rate and a BIOS + disk boot rate. Use it to compare
hosts or interpreter changes.

### 10.4 `tools/snapshot.py` — GTK program frame

See §8.3.

### 10.5 `tools/mkdos320.py` — rebuild the DOS image

```bash
python3 tools/mkdos320.py
```

Writes `disks/M19DOS320.b64`. Inputs live under `docs/dos320/` (the uploaded
Olivetti OEM DOS 3.20 file set) and `docs/` for the period `.BAS` files.

---

## 11. Troubleshooting

### The window does not open

`--window` needs Tkinter. Test with:

```bash
python3 -c "import tkinter; print(tkinter.TkVersion)"
```

On Debian/Ubuntu: `sudo apt install python3-tk`. On macOS, use the python.org
framework build. On a headless server, use the headless runner or `--frame`.

### `m19: disk image not found`

`--disk` requires an existing file. `--disk-b` is the exception: a missing
path is created as a blank in-memory image. Check the path and whether the
artifact is committed (the default disk is `disks/M19GTK.IMD.b64`).

### The boot stops at a HALT or at the step limit

The default headless limit is 8,000,000 instructions. If you want the
AUTOEXEC/P0LOGO phase, use `--steps 12000000`. A `halt` stop after the DOS
prompt is normal when the machine is idle; raise `--halt-idle` if you want it
to wait longer for an interrupt.

### Typing does nothing in GW-BASIC

Make sure you are using the current build. GW-BASIC input depends on the
port-0x60 latch model: GW-BASIC's INT 09 handler reads the scancode first,
then chains to DOS and the BIOS. If you run an older build, shift sequences
can end in `FATAL: Internal Stack Failure` and ordinary typing can be lost.
`python3 -m unittest tests.test_boot.TestDos320GWBASIC` is the regression
gate.

### Floppy writes disappear

Writes are in memory. Use `--save-disk` or `--save-disk-b` to write the raw
image on exit, as in §6.3.

### "Disk full" or "Invalid media" when copying

The rebuilt DOS 3.20 image is a 360 KB disk and already contains DOS,
GW-BASIC, `FORMAT`, `SYS`, and the sample programs. There may not be room for
large files. Format a second drive with `--disk-b` and copy there.

### A `.b64` file no longer loads

If you saved a raw image over a `.b64` path, the file is now raw binary. The
loader auto-detects raw vs base64, but the file is no longer a valid base64
artifact for the repository. Restore it from git or rebuild with
`tools/mkdos320.py`.

### Performance is lower than expected

The interpreter is pure Python. `--fps` affects window throughput; lower it
if you care more about emulated speed than smooth redraws. PyPy is the
cheapest interpreter-level speedup; a dispatch-table core is the structural
next step. `tools/bench.py` gives a reproducible number.

### Reporting a fault

Include:

- the command line,
- the `m19:` error line (with `CS:IP` for code 3),
- the host OS/Python version,
- whether the default artifacts or custom images were used.

---

## 12. Limits of the 1.0 model

These are deliberate boundaries, not hidden bugs:

- **V20**: the core implements the 8088 base instruction set. NEC V20
  extension opcodes raise an unimplemented-opcode fault rather than guessing.
  Some real M19s shipped with a V20; the dumped BIOS and the 1.0 tests use the
  8088 path.
- **SCSI/hard disk**: not modelled. The M19 could take an internal SCSI disk
  or an expansion box; 1.0 boots floppies only.
- **Cycle accuracy**: the CPU/PIT model is tuned for the BIOS POST rate tests,
  not for instruction-by-instruction 4.77 MHz bus timing. The iAPX ledger is
  diagnostic.
- **Composite/16-grey video**: the 640×400 mode is modelled as 1 bit/pixel
  with the four-row-segment layout and foreground from `3D9h` bits 0–3;
  the brochure's "16 shades of grey" is not fully explained by the available
  sources and is flagged [TBD]. 640×400 is selected by `3DBh` bit1 together
  with `3D8h` bit4 (mode `0x40`).
- **Other peripherals**: speaker beeper is a stub; serial/parallel ports are
  present only as far as the keyboard POST handshake needs; no networking.
- **Copy protection / weak sectors**: raw and IMD images only; no flux-level
  or protected-disk modelling.

The reference manual records the exact simplifications and confidence marks
for each subsystem.

---

## 13. Where to read more

- [`reference-manual.md`](reference-manual.md) — architecture, port/memory
  maps, device models, API, tests, provenance.
- [`project-history.md`](project-history.md) — how the emulator was built,
  milestone by milestone, including the bugs that shaped the model.
- [`design-spec.md`](design-spec.md) — the original documented-reconstruction
  plan and its [C]/[S]/[TBD] decisions.
- `step-*.md` — detailed decode/trace notes for every boot milestone.
- `../resources.md` — curated historical sources, ROM/disk provenance, and
  hardware facts.
- `../README.md` — the short project overview.

Confidence marks used throughout the project:

- **[C]** confirmed by at least two agreeing sources or by executing code /
  byte-level evidence;
- **[S]** single source or a documented simplification;
- **[TBD]** unknown, deferred, or awaiting a source.

---

## 14. Credits and provenance

The emulator is a from-scratch project. Historical sources include Olivetti's
March 1986 M19 technical brochure (Cod. 39552), the Acorn M19 APP086 manual,
John Elliott's CGA notes, the 86Box M19 implementation and issue #4739, the
archive.org `olivetti-m19-bios` ROM item, the olivrea.de M19 disk archive, and
Andrew's uploaded EPROM/disk materials. Exact URLs and checksums are in
`resources.md`.

The BIOS and character generator are the real Olivier ROMs; the DOS 3.20
image is rebuilt from a period Olivetti OEM DOS 3.20 file set plus GW-BASIC
3.16. The "Getting to Know" disk is a period ImageDisk dump. No copyrighted
ROM or disk content is generated by the emulator itself.
