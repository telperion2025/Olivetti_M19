# M19 ROM images

Both dumps come from the Internet Archive item `olivetti-m19-bios`
("Olivetti M19 BIOS eprom dump (Resident Diagnostics 3.62)"), obtained
2026-11-27 via https://archive.org/download/olivetti-m19-bios/ — the same
dumping session 1000bit.it lists as PCFD/PCF3. They are stored here BASE64
encoded (`.b64`) because the project's text-only commit path silently
corrupts raw binary (documented lesson, M1.2b). Decode with:

    cd m-19/roms && python3 -c "import base64,sys; \
        open('bios-27128.bin','wb').write(base64.b64decode(open('bios-27128.bin.b64').read())); \
        open('pcf3-2764.bin','wb').write(base64.b64decode(open('pcf3-2764.bin.b64').read()))"

The tests decode them on the fly; no manual step is needed for the suite.

- `bios-27128.bin` — 16 KB 27128, the BIOS. Evidence: "COPYRIGHT (C)
  OLIVETTI 1985"; reset vector at offset 0x3FF0 = `EA 5B E0 00 F0`
  (JMP F000:E05B); date string "03/20/86". Revision 3.62 (Wikipedia cites
  3.71 for other units — two revisions existed [S]). [C] byte evidence.
- `pcf3-2764.bin` — 8 KB 2764, the character generator: 512 glyph slots at
  16-byte stride, 8x8 glyphs (the IBM smiling-face glyph at slot 1
  identifies the format). [C] byte evidence.

Copyright: Ing. C. Olivetti & C., S.p.A. (1985). Preserved here for the
project's documented-reconstruction work on a private, non-commercial
research repository.
