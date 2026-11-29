# M5.1c step G3 — 3DBh bit map reverse-engineered from the M19 BIOS (2026-11-29)

The Hardware-Informationen 04/071/M19/2.87 is not obtainable [decision
2026-11-29], so 3DBh was reverse-engineered from the BIOS ROM instead:
static decode of the F000:F5DD helper (see step-g1-notes.md) plus a dynamic
probe that boots the real BIOS past video init and issues INT 10h AH=0 for
every mode, logging all writes to 3D8-3DF. Docs-only step; no code change
needed (3DBh stays an opaque latch except bit1, which the render uses).

## Per-mode write table [C, probe ground truth]

| mode | 3D8 | 3DB initial (BX=0) | 3DB final (BX=1001) | 3D9 | 3DF |
|---|---|---|---|---|---|
| 0 | 2C | A0 | A1 | 30 | 00 -> 10 |
| 1 | 28 | A0 | A1 | 30 | 00 -> 10 |
| 2 | 2D | A0 | A5 | 30 | 00 -> 10 |
| 3 | 29 | A0 | A5 | 30 | 00 -> 10 |
| 4 | 2A | A0 | A1 | 30 | 00 -> 10 |
| 5 | 2E | A0 | A1 | 30 | 00 -> 10 |
| 6 | 1E | A0 | A1 | 3F | 00 -> 10 |
| 7 | 29 | A0 | A5 | 3F | 00 -> 10 |
| 0x40 | 1E | A2 | A3 | 3F | 00 -> 10 |

(3D8 values are the standard CGA mode-register bytes from CS:0xF124;
3D9 = 0x30 for modes 0-5, 0x3F for graphics modes 6/7/0x40 — F000:F210-F223.)

## 3DBh bit map [bit1 = C, rest = S correlation]

- bit7 (0x80): always set on every 3DB write.
- bit5 (0x20): set on the normal path (0xA0 family); cleared on the
  [0x40:0x16]-bit6 path (0x84/0x94) — that path is taken when 3DEh bit6
  was set at reset (latched to [0x40:0x16] at F000:E086).
- bit2 (0x04): set when (3D8 & 3) == 1, i.e. 3D8 = 0x29/0x2D = modes
  2/3/7 = 80-column text (3D8 bit0 HRES). Also always set on the
  0x84/0x94 path. Inference [S]: echoes the 80-col/text flag.
- **bit1 (0x02): the 640x400 select** [C] — set only for mode 0x40
  (F000:F60A tests [0x40:0x49]==0x40 -> AH=0xA2; mode 6 -> 0xA0).
- bit0 (0x01): = BL, the caller's BX low bit — 0 in the initial blanking
  write (BX=0), 1 in the final mode-set write (BX=0x1001). [S] per-call
  flag from the F5DD helper (likely display-enable/page).
- 0x84/0x94 path values: 0x84 = bit7|bit2; 0x94 = bit7|bit4|bit2 where
  bit4 set when [B800:0x7F78]&2 (even 3D8 values = graphics modes).

## 3DFh [C]

Written 0x00 in the BX=0 call, then ([B800:0x7F8A]&0x20)|BH in the
BX=0x1001 call (observed 0x10) — F000:F5F6-F5FB. Write-only; bit4 = BH.

## Emulator status

video.py keeps 3DBh as a latch; `hires400_active()` uses bit1 [C]. No other
bit affects rendering in the decoded paths, and the BIOS never reads 3DBh
back during boot, so the [S] bits above are documentation only. If GW-BASIC
or the Customer Test disk ever misbehaves in 640x400, revisit bits 0/2/5
here first. Suite unchanged: 128 tests OK (5 skipped).
