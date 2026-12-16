# M19 (1986)

**Status: M19 1.0 complete — boots MS-DOS 2.11 and rebuilt DOS 3.20, runs
GW-BASIC interactively, and formats/copies floppy images.** The real BIOS
boots, POST passes, DOS 2.11 loads, and `AUTOEXEC.BAT` runs (`ECHO OFF / CLS /
P0LOGO.EXE`). The last boot blocker was an emulator CPU bug, not a kernel gap:
the 8-bit `DEC` clobbered CF, so DOS's `GETTHISDRV` read "bad drive", skipped
`FATREAD`, and divided by `CLUSFAC=0`. Fixed in `cpu8088._grp45`; full trace in
`docs/step-f3g-divide-overflow-notes.md`. GTK programs render through the CGA
and M19 640x400 video paths; `--frame out.png` writes the frame (PPM/PNG, no
dependencies), and `--window` opens a live Tk view. Keys go to the Keyboard
organ as set-1 make codes (letters, digits, punctuation, Enter, Space,
Backspace, Esc, arrows, F1-F10), paced through a key queue so multi-byte
shift sequences do not coalesce; uppercase and shifted symbols send
shift make/break, so full ASCII works at the DOS prompt **and in GW-BASIC's
line editor**. Port 0x60 is modelled as a scancode latch held for the whole
IRQ1 chain (GW-BASIC INT 09 → DOS wrapper → BIOS INT 09), so every handler
sees the same make code. Interactive DOS is verified: `--no-autoexec` boots a
clean `A>`, the date/time prompts accept Enter, and `DIR` lists the GTK disk.
Floppy images are writable: the FDC implements WRITE DATA and FORMAT TRACK
with DMA memory→I/O, so DOS `FORMAT B:` and `COPY HELLO.BAS B:` work.
`--disk-b` inserts a second drive (a missing path starts blank) and
`--save-disk`/`--save-disk-b` write the changed raw images on exit. The
640×400 mode uses the BIOS-decoded `3DBh` bit1 select and the M24/M21
four-row-segment layout (see `docs/step-g1-notes.md`–`step-g3-notes.md`).
A rebuilt 360 KB **DOS 3.20**
image (Olivetti OEM Rev 3.27) boots too and carries GW-BASIC 3.16,
`FORMAT.COM`/`SYS.COM`, `HELLO.BAS`, and the period `PEROS.BAS`/`HIPHOP.BAS`
(`tools/mkdos320.py`, `docs/dos320/`).

`m19/` package: 8088 CPU core (full base instruction set; V20 extensions
raise loudly [TBD]), 1 MB segment:offset memory, CGA + Plantronics Colorplus
+ the 640x400 mono video model with the 3DBh M19 control register [C],
PIC/PIT/DMA/keyboard/FDC organs, machine port bus, and a headless
`python3 -m m19` runner. Tests: `cd m-19 && python3 -m unittest discover -s tests`.

## Run it

The Olivetti ROMs and disk images in `roms/` and `disks/` are
third-party copyrighted material kept for preservation; see
[`ASSETS.md`](ASSETS.md). If they are ever removed, `python3
tools/fetch_roms.py` downloads the ROMs from the Internet Archive.

From this folder:

```bash
python3 -m m19                    # full boot: POST + DOS prompt, ~10 s
python3 -m m19 --watch            # same, with the screen drawn as it progresses
python3 -m m19 --steps 2000000    # quick partial POST (~3 s)
python3 -m m19 --steps 12000000   # run AUTOEXEC/P0LOGO (640x400 graphics)
python3 -m m19 --steps 12000000 --frame logo.png   # save the final frame
python3 -m m19 --window           # live Tk window + keyboard (unlimited)
python3 -m m19 --window --scale 2 # 1280x800 window
python3 -m m19 --window --no-autoexec # clean A> prompt (Enter for date/time)
python3 -m m19 --disk disks/M19DOS320.b64 --window  # Enter date/time; GWBASIC; RUN "HELLO"
python3 -m m19 --disk disks/M19DOS320.b64 --disk-b work.img --save-disk-b work.img --window
                                   # drive B starts blank; FORMAT B:; saves the result
python3 -m m19 --no-disk          # ROM POST only, drive A empty
```

The screen is printed as CP437 text on stdout; a one-line summary (steps,
wall time, instruction rate, stop reason) goes to stderr. `--frame out.png`
(or `.ppm`) writes the final frame with no third-party dependencies: text
modes render through the chargen in the 16 CGA colours (honouring the 6845
row count and row height, so the CGA "160x100" tweaked mode works), and the
640x400 mono / CGA graphics modes render as pixels, so the GTK `P0LOGO` screen is viewable. Exit codes: 0 ok,
2 bad input/configuration, 3 emulator fault. `--bios`, `--chargen` and
`--disk` accept raw binaries or the repo's `.b64` form; IMD images are
decoded automatically. With no arguments the runner uses the in-repo
artifacts in `roms/` and `disks/`.

Performance: the interpreter runs at ~0.8 M instructions/s on CPython 3.15;
the full 8M-step boot now takes ~10 s (down from ~23 s after the tick/PIT/DMA
fast paths). `python3 tools/bench.py` reports a tight-loop and boot rate.
PyPy is the cheapest next lever; a dispatch-table core is the structural step.

## Mac app

Each push to `main` builds `M19.app` on GitHub Actions (workflow
`macos-app`, artifacts **M19-macOS-arm64** for Apple Silicon and
**M19-macOS-intel** for Intel Macs), and a `v*` tag attaches both zips to
that GitHub release. The app needs no Python install:
it bundles the interpreter, Tk, and the ROMs and disks from `roms/` and
`disks/`. Double-clicking it opens the live window (`--window --scale 2`) on
the default Getting to Know disk; errors show in a dialog.

The app is ad-hoc signed but not notarised, so the first launch is blocked
by Gatekeeper. Right-click (Control-click) **M19** → **Open** → **Open**, or
run `xattr -dr com.apple.quarantine M19.app`. A local build matches the
architecture of the Python that runs `build_app.sh`.

From a terminal the bundled binary takes the usual options:

```bash
M19.app/Contents/MacOS/M19 --disk disks/M19DOS320.b64 --window --scale 2
```

To build it locally on a Mac with python.org Python (or Homebrew
`python-tk`): `sh macos/build_app.sh` → `dist/M19.app` and
`dist/M19-macOS.zip`.

## Showcase game: Paku Paku

[Paku Paku](https://deathshadow.com/pakuPaku) (Jason M. Knight, 2011) is a
public-domain Pac-Man-style game written for a 4.77 MHz 8088 in the CGA
160x100 16-colour tweaked text mode. Download Paku Paku 1.6, then build a
demo disk from your DOS image and boot it:

```bash
python3 tools/mkpaku.py --paku path/to/paku_1_6.zip   # -> disks/M19PAKU.img
python3 -m m19 --disk disks/M19PAKU.img --window       # Enter to play
```

The game's Turbo Pascal runtime checks the CPU with `PUSHF`, so it needs the
8088 flag-image behaviour (upper flag bits set); with a 286/386-style flag
image it takes its 386 code path and faults on the first `66h` prefix.

## Documentation

- [`docs/user-manual.md`](docs/user-manual.md) — running the emulator: CLI,
  window, disks, DOS, GW-BASIC, screenshots, tools, troubleshooting.
- [`docs/reference-manual.md`](docs/reference-manual.md) — architecture,
  memory/port maps, device models, API, formats, tests, provenance.
- [`docs/development-guide.md`](docs/development-guide.md) — changing the
  emulator, trace methodology, artifacts, tests, release checks.
- [`docs/project-history.md`](docs/project-history.md) — the milestone and
  bug-hunt narrative behind the current models.
- [`docs/README.md`](docs/README.md) — the full documentation index.

## Artifacts

- `roms/` — where the 16 KB 27128 BIOS ("Resident Diagnostics 3.62") and the
  8 KB 2764 character generator, base64-encoded (Olivetti copyright; see
  `ASSETS.md`). `tools/fetch_roms.py` can re-download and verify them.
- `disks/` — where the "Getting to know the M19" 360 KB diskette
  (`M19GTK.IMD.b64`, decoded by `m19/imd.py`) and the rebuilt Olivetti OEM
  MS-DOS 3.20 + GW-BASIC 3.16 image (`M19DOS320.b64`, built by
  `tools/mkdos320.py`; see `docs/dos320/README.md`), plus the Customer Test
  file set (Olivetti/Microsoft copyright; see `ASSETS.md`).
- `third_party/glabios/` — GLaBIOS 0.4.2 reference ROMs (GPLv3, not Olivetti
  firmware).
- `docs/` — the [documentation index](docs/README.md), the
  [user manual](docs/user-manual.md), [reference manual](docs/reference-manual.md),
  [project history](docs/project-history.md), the design spec, source
  transcriptions, and the step notes for each boot-probe milestone.
- `tools/snapshot.py` — boot a GTK program and write its active frame
  (`python3 tools/snapshot.py --program P0MENU --out p0menu.png`) for visual
  comparison with period captures.
- `tools/disk.py` — list/extract/add/remove files on an M19 FAT12 image
  (`python3 tools/disk.py list disks/M19DOS320.b64`).
- `tools/timing.py` — optional iAPX 86/88 instruction/cycle mix for a run
  (`python3 tools/timing.py --steps 2000000`); diagnostic only, the PIT keeps
  the coarse model [TBD].

Machine history: this M19 folder records the founder's own machine — bought
from HBH Computers (Durban), learned on with GW-BASIC in the late 1980s.

Olivetti's compact entry-level IBM-PC-compatible: 8088 or NEC V20 at 4.77/8 MHz,
256-640 KB RAM, two 360 KB floppy drives (10/20 MB SCSI hard disk optional),
CGA + Plantronics Colorplus graphics plus a special 640x400 monochrome mode,
MS-DOS 2.11/3.1, Concurrent DOS and UCSD p-System. Sold in UK schools as the
rebadged Acorn M19 (Econet), in France as the LogAbax Persona 1300; the
ETV 260/500 word processors were M19 derivatives running SWS. [C]

Facts, source leads, and open decisions for this machine live in the root
[`machines-catalog.md`](../machines-catalog.md).

## License

The emulator code, tools, tests and the project's own documentation are
released under the [MIT License](LICENSE). The Olivetti and Microsoft firmware and
software and the M19 reference documents kept in this repository are not
covered by this licence. They remain their owners' property, are not needed
to use the emulator, and will be removed on request from a rights holder; see
[`ASSETS.md`](ASSETS.md). The GLaBIOS ROMs in
`third_party/glabios/` are GPLv3.
