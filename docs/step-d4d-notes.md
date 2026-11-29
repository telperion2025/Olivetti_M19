# M5.1b2 step D4(d) — KEYB* driver cross-ref, the 86-key matrix (2026-11-28)

Docs-only step. Sources: `m-19/docs/Drivers/KEYB*.COM` (MS-DOS 2.11 KEYB
programs shipped on the Getting-to-Know disk), the M19 BIOS ROM
(F000:xxxx = ROM offset xxxx), `docs/getting to know the m19/TASTIERA.OLI`,
and `docs/brochure-39552-transcription.md`.

## The 86-key matrix

- Brochure: "TASTIERA: industry standard, 86 tasti, layout famiglia PC
  Olivetti" — 86 physical keys, Olivetti PC-family layout.
- Scancode coverage: the make codes run 0x01-0x55 with the modifier gaps
  (0x1D Ctrl, 0x2A/0x36 Shift L/R, 0x38 Alt, 0x3A CapsLock, 0x45/0x46,
  0x54/0x55). Translatable keys in the BIOS/KEYB tables: 74
  (0x01-0x1C, 0x1E-0x29, 0x2B-0x35, 0x3B-0x44, 0x47-0x53) + 5 modifiers =
  79 codes; the remaining physical keys (e.g. the extra national-layout
  keys on the Italian board) bring the legend to 86.
- `TASTIERA.OLI` (Italian legend on the Getting-to-Know disk):
  `1234567890?ì< / QWERTYUIOPê+ / ASDFGHJKLò sofà... ZXCVBNM;:-` (CP437
  high bytes 0x8D=ì, 0x8A=ê, 0x95=ò, 0x85=à, 0x97=ù) — matches KEYBIT
  below.

## BIOS side (ROM) — the translation table the emulator already runs

- INT 09h handler at F000:E990: `IN 0x60` -> AL; special-cases
  Ctrl+Alt+F1/F2 (0x3B/0x3C) and 0xFF; otherwise looks up a **word table
  at CS:0xCC61** (ROM offset 0x0C61): `BX = scancode*4 - 1 - state_offset`
  where the state offset is derived from the shift flags at 0x40:0x17
  (alt bit 3 -> no dec, ctrl bit 2 -> dec, etc.), so each scancode has
  **4 words = normal / shift / ctrl / alt**. Low byte of the word =
  ASCII (0xCD = no translation, 0xC4-0xC7 = modifier/special markers),
  high byte = extended scancode for F1-F10 (0x68-0x71) and keypad keys.
  Result is pushed as (ascii, scancode) into the BIOS keyboard buffer at
  0x40:0x1A-0x3A.
- Table contents (decoded from ROM 0x0C61) = US QWERTY: sc 0x02 '1'/'!',
  0x10 'q'/'Q'/ctrl 0x11, 0x1E 'a'/'A', 0x3B-0x44 F1-F10 (hi 0x68-0x71),
  keypad 0x47-0x53 (hi 0x38-0x54), etc. — i.e. the M19 BIOS ships the
  standard PC/XT translation table.
- INT 16h at F000:E82E: AH=0/1 read that buffer (E886: STI; wait via E895
  on 0x40:0x1A vs 0x40:0x1C, read via E8AF), AH=0xFF/0xFE are status/LED
  paths; dispatch through the near-call table CS:0xE778 (D4(b) note).

So at the emulator level the D4(c) scanner model is the right boundary:
`press(scancode)` puts the raw make code on port 0x60 + IRQ1, and the real
BIOS INT 09 does the translation through its own ROM table.

## DOS side — the KEYB*.COM drivers (docs/Drivers/)

Each KEYBxx.COM (4233 bytes, KEYBPO 4243) contains the install code plus
**two full translation tables**: a base US table at file offset 0x14 and
the national layout table at 0x458. Each table is a chain of **13-byte
records**, one per key, in scancode order within blocks:
0x01-0x1C (28), 0x1E-0x29 (12), 0x2B-0x35 (11), 0x3B-0x44 F1-F10 (10),
0x47-0x4B (5), 0x4C-0x53 (8) = 74 records. Record layout (verified against
US QWERTY): 6 pairs (ascii, tag) + 1 flag byte; the first four pairs are
normal / shift / ctrl / alt (0xFF = none), flag bit 7 (0x80) marks
caps-lock-sensitive letter keys.

Per-layout differences vs the base table (layout table only):

| file  | differing scancodes (layout vs base) |
|-------|--------------------------------------|
| KEYBUK | 0x03, 0x04 (\" / £ on the 2/3 keys) |
| KEYBGR | 0x03-0x0D, 0x15, 0x1A, 0x1B (ß, ä, ö, ü, Ä, Ö, Ü …) |
| KEYBFR | 0x02-0x0D, 0x10, 0x11, 0x1A, 0x1B (AZERTY: a/q swap, é, è, ç …) |
| KEYBIT | 0x03, 0x04, 0x08, 0x0C, 0x0D, 0x1A, 0x1B (2=\" 3=£ 7=/ 0x0C='?' 0x0D=0x8D ì 0x1A=0x8A ê 0x1B='+') — matches TASTIERA.OLI |
| KEYBDA/NO/FS/SP/PO/SG/SF | digit-row + 0x1A/0x1B (+0x15 on GR/SF/SG) variants |

KEYBIT vs TASTIERA.OLI cross-ref: legend row1 "1234567890?ì" =
sc 0x02-0x0D with 0x0C='?', 0x0D=0x8D (ì); row2 "QWERTYUIOPê+" =
sc 0x10-0x1B with 0x1A=0x8A (ê), 0x1B='+'; consistent with the
Olivetti PC-family layout.

## Emulator impact

None needed for M5.1b2: the scanner model from D4(c) injects raw scancodes
on port 0x60, and the unmodified BIOS INT 09/INT 16 path (ROM table at
F000:CC61) does translation in the emulator. The KEYB* tables are a
DOS-level replacement of that table — relevant later for phase H if a
program loads a KEYB driver (it hooks INT 09h/INT 16h and swaps the
table pointer), at which point we would model the hook, not the tables.
