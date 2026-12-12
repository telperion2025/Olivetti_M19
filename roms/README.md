# M19 ROM images

The Olivetti ROMs are copyrighted (Ing. C. Olivetti & C., S.p.A., 1985) and
are kept here for preservation only; they are not covered by the project's
MIT licence and will be removed on request from the rights holder (see
`../ASSETS.md`). If they are missing, re-create them with:

    python3 tools/fetch_roms.py                 # from archive.org
    python3 tools/fetch_roms.py --from-dir DIR  # from local copies

The script verifies each file's SHA-1. Tests that need them skip when they
are missing.

Both dumps come from the Internet Archive item `olivetti-m19-bios`
("Olivetti M19 BIOS eprom dump (Resident Diagnostics 3.62)"),
https://archive.org/download/olivetti-m19-bios/ — the same dumping session
1000bit.it lists as PCFD/PCF3.

- `bios-27128.bin.b64` — from `olivetti m19.BIN`, 16 KB 27128, the BIOS
  (SHA-1 908681f8d56991b14dcdebbaae27181df50a6849). Evidence: "COPYRIGHT (C)
  OLIVETTI 1985"; reset vector at offset 0x3FF0 = `EA 5B E0 00 F0`
  (JMP F000:E05B); date string "03/20/86". Revision 3.62 (Wikipedia cites
  3.71 for other units — two revisions existed [S]). [C] byte evidence.
- `pcf3-2764.bin.b64` — from `MBM2764-30 8514 107 AB PCF3.BIN`, 8 KB 2764,
  the character generator (SHA-1 dd76fcb1da849065eed41ba69ed8a04e10522a23):
  512 glyph slots at 16-byte stride, 8x8 glyphs (the IBM smiling-face glyph
  at slot 1 identifies the format). [C] byte evidence.
