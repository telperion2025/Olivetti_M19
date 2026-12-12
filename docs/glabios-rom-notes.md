# glabios-0-4-2-8f.ROM / -vf.ROM: identification and diff (2026-11-29)

Sources: `third_party/glabios/glabios-0-4-2-8f.ROM` and `third_party/glabios/glabios-0-4-2-vf.ROM`
(uploaded in commit feabc17, 2026-11-29). Both are 8192-byte (27C64-class)
ROM images.

## They are NOT Olivetti firmware [C]

Despite the filenames, both contain the strings:
`GLaBIOS [` / `Reboot the Past` / `(C) 2022-26 640KB Released under GPLv3`,
plus `Disk Boot Fail. You monster.`, `Press the Any Key...`, `8088`, `8087`,
`000 KB OK`, `IO PARITY`, `POST Error `, `Mono`, `COLD`/`WARM`, and US
keyboard rows (`1!2@...`, `QqWw...`, `AaSs...`). Reset vector at offset
0x1FF0: `EA 5B E0 00 F0` = jmp F000:E05B, with a build-date string `04/06/26`
next to it. GLaBIOS 0.4.2 is the open-source PC/XT-compatible BIOS from the
"Reboot the Past" project (640KB), GPLv3 — a modern replacement BIOS, not an
Olivetti original [C].

Consequence: these do **not** settle the BIOS "Resident Diagnostics Rev 3.62"
vs Wikipedia's "3.71" question [still TBD] — our archive.org `olivetti-m19-bios`
dump (`m-19/roms/bios-27128.bin.b64`, 16 KB, "Resident Diagnostics Rev 3.62")
remains the only genuine Olivetti M19 ROM the project uses [C].

## Diff results [C, byte-level]

- 8f vs vf: 4415 of 8192 bytes differ, in 164 runs (offsets start 0x49,
  dense 0x1D4-0x2FC region; reset-vector tail differs: 8f `...FE 8C`,
  vf `...FE C7`). The `8f`/`vf` suffixes are unresolved [TBD — likely
  font/keyboard-layout build variants of GLaBIOS].
- 8f vs our chargen `pcf3-2764.bin.b64`: 7714/8192 bytes differ (the GLaBIOS
  images are code, not a font ROM) — so they are not alternate M19 char
  generators either.
- Neither 8 KB image is contained in the 16 KB BIOS dump.

## Value for the project [S]

As a reference implementation of stock PC/XT BIOS behaviour (POST strings,
INT 10/13/16 semantics, keyboard IRQ1, "Press any key"), GLaBIOS 0.4.2 is a
useful cross-check oracle for phase-H conformance of our own BIOS model —
but it must not be loaded as M19 firmware.
