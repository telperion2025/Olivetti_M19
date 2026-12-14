# M19 disk images

The disk images are Olivetti and Microsoft software, kept here for
preservation. They are not covered by the project's MIT licence and will be
removed on request from a rights holder (see `../ASSETS.md`). They are stored
as base64 `.b64` files. To re-create them, install the GTK disk from
a downloaded `.IMD` with `python3 tools/fetch_roms.py --gtk PATH_OR_URL`, and
build the DOS 3.20 image with `python3 tools/mkdos320.py`. Decode with e.g. `base64 -d M19GTK.IMD.b64 > M19GTK.IMD`
(macOS: `base64 -D -i M19GTK.IMD.b64 -o M19GTK.IMD`), or use
`m19.imd.parse()` directly on the decoded bytes — the test suite
(`tests/test_imd.py`) decodes on the fly.

## M19GTK.IMD.b64 — "M19 Getting to Know" training diskette

- Provenance: olivrea.de software page, Simple Download Monitor id 10739
  ("olivetti M19, Getting To Know The M19"), downloaded 2026-11-27.
  Same disk as archive.org item `m19-gtk` (ImageDisk dump made
  2017-02-07 02:21:27 with ImageDisk 1.18; comment: "olivetti M19 Getting
  to know the M19").
- ImageDisk format, mode 04 = 300 kbps MFM, 40 cylinders x 2 heads x 9
  sectors x 512 bytes = 360 KB PC format (media byte FDh). No missing
  sectors; sector interleave on track 0 is 2,3,...,9,1.
- Contents (root directory): MS-DOS 2.x system files (IO.SYS 7301 B,
  MSDOS.SYS 17176 B, COMMAND.COM 15957 B — IO.SYS/MSDOS.SYS sizes match
  the Customer Test disk's exactly, so both are the same DOS build
  [C]); GW-BASIC runtime BRUN10.EXE; the Olivetti tutorial suite:
  P0PROLO/P0MENU/P0DISPA/P0BOXES/P0VEDOT/P0DENTR/P0FLOPP/P0LOGO/
  P0KEYBO/P0HARDD/P0PRINT/P0ESPAN/P0PROGR .EXE with T_*.TXT chapter
  texts; TASTIERA.OLI (keyboard file, 50 B). 352 of 354 clusters used.
- Boot sector OEM string: "Olivetti"; BPB is one byte shifted vs the
  standard DOS 3 layout [S OEM quirk — verified byte-by-byte, see
  test_imd.py].
- Role in the project: FIRST BOOT TARGET for M5.1b — once the floppy
  controller + INT 13h exist, the emulator should boot this disk and
  run the Getting-to-Know tutorial, exactly as the 1986 customer would.

## m19cust-*.b64 — "M19 Customer Test" diskette (file set)

- Provenance: olivrea.de software page, download id 10735 ("olivetti M19,
  Customer Test"), downloaded 2026-11-27.
- Files (not an image — the site distributes the extracted file set):
  IO.SYS, MSDOS.SYS, COMMAND.COM, ENG_TEST.EXE (MZ executable, 76,320 B),
  AUTOEXEC.BAT ("eng_test"). A factory diagnostic/demo disk: boots the
  same MS-DOS 2.x build (IO.SYS 7301 B, MSDOS.SYS 17176 B) and runs the
  engineering test. Second boot target + a DOS conformance oracle.

## Leads

- olivrea.de also holds "Getting to know M21" disks 1 and 2 (download
  ids 10728/10730, IMD) — for the M21 folder when that machine starts.
- The English "M19 Installation and Operations Guide" is listed on
  olivrea.de/handbuecher but marked n/a there (scan not available).
