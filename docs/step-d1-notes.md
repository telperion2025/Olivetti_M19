# M5.1b2 step D1 — boot-probe decode notes (2026-11-28)

Step plan: `step-plan-m51.md` D1 — (a) fetch tree + suite baseline, (b) boot
probe to the park + IP-histogram of the park loop body, (c) dump every port
read/write in the loop with values, confirm the 0xD76A-0xD771 observation.

Probe method [S]: real BIOS + chargen decoded from `roms/*.b64`, the
Getting-to-Know disk inserted via `imd.parse(...).to_raw_image()`, `M19()`
reset, custom run loop mirroring `M19.run` (PIT 4 CPU-cycles/tick, DMA pump,
PIC dispatch), `mem.in_port/out_port` wrapped to log
(step, ip-at-step-start, dir, port, value), per-step (cs:ip) ring buffer,
`cpu.interrupt` wrapped to log vectors. Runs: 2.5M and 6M steps
(~10k steps/s in this interpreter). Probe script is scratch (not committed);
this file is the D1 commit (decode notes only, per the plan).

## (a) Baseline

Tree at `159b511`, clean, up to date with origin/main.
`python3 -m unittest discover -s tests` from `m-19/`: **91 tests, OK (5 skipped)**.

## (b) Boot probe — where the machine actually is at 6M steps

**No infinite park exists within 6M steps.** A full-state repeat detector
(cs:ip + all regs + flags, same period 3×, period ≤ 4096) fired once at step
1,471,168 (period 1981, state F000:F47F AX=0069 BX=0901 CX=0000 DX=0020) —
a **false positive**: the anchor recurred only 3× in the next 200k steps and
the RAM-loop exit IP was hit 98 times, so it is deterministic progress, not a
deadlock.

The machine is grinding through the **RAM test** the whole time. Tail
histogram (last 200k steps of the 6M run), all in segment F000:

| cs:ip | ROM off | bytes | decode | hits/200k |
|---|---|---|---|---|
| E238 | 2238 | `8B C7 F7 D0 AB E2 F9` | `MOV AX,DI; NOT AX; STOSW; LOOP E238` — fill [ES:DI]=~DI | 32768 |
| E23A/E23C/E23D | 223A-223D | (same loop body) | | 32768 each |
| E22B | 222B | `8B 07 3B C3 75 2C 43 43 E2 F6` | `MOV AX,[BX]; CMP AX,BX; JNZ E25D; INC BX; INC BX; LOOP E22B` — verify [BX]==BX | 8102 |
| E242 | 2242 | `8B 07 F7 D0 3B C3 75 0F 43 43 E2 F4` | `MOV AX,[BX]; NOT AX; CMP AX,BX; JNZ; INC BX×2; LOOP E242` — verify [BX]==~BX | 2902 |

Setup at ROM 0x2224: `8E DA` MOV DS,DX; `33 DB` XOR BX,BX; `B9 00 80` MOV
CX,0x8000 — one 64 KB segment per pass, two pattern passes (fill+verify ×
2). Observed progress: DX (segment) walked 0x0000 → 0x2000 (2.5M steps) →
0x7000 (6M steps), CX counting down normally (e.g. 0x0C3F at 2.5M with
[BX]==BX holding, AX=BX-2 mid-loop). **The RAM loops do no port I/O** —
the tight 6-IP loop just *looks* like a park; it is ~0.8M steps per 64 KB
segment, ~8M+ steps for 640 KB.

## (c) Port traffic in the active window (last steps of the 6M run)

Exclusively the **INT 10h print path** (INT 10h fired 944× in 6M steps;
callers F000:F4E4/F4AC/F4C7/F4D2 = ROM 0x34AC-0x34E4 print routine,
F000:E564 = ROM 0x2564):

```
ip=F620  IN  3D8 = 28        ; ROM 0x3620: EC  (helper F000:F61C: CLI; MOV DX,03D8;
ip=F621  IN  3D8 = 28        ;   IN AL,DX; IN AL,DX; MOV DX,03DB; MOV AH,AL; OR AL,BL;
ip=F629  OUT 3DB = 84|85     ;   OUT DX,AL — reads 0x3D8 twice, pokes 0x3DB)
ip=F2F9  OUT 3D4 = 0E        ; ROM 0x32F3: MOV DX,[0063] (=03D4); OUT DX,AL → CRTC index
ip=F2FD  OUT 3D5 = 00        ;   OUT DX,AL → CRTC data (cursor hi/lo regs 0E/0F)
ip=F2F9  OUT 3D4 = 0F
ip=F2FD  OUT 3D5 = 00
```

Whole-run port summary (6M steps): `IN 020` ×65536 all `00` with `OUT 020`
×65537 (`0A`/`13`) — one bounded 64K-iteration PIC poll that never saw an IRR
bit (IMR had 0xFF); PIT `IN 041`/`OUT 041`/`OUT 043`; PPI `OUT 061`
(speaker gate); DMA `OUT 001`; video `OUT 3D8` ×6 (`00,0A,29,28`), `OUT 3DB`
×426 (`84,85,A0,A1,A5`), `OUT 3D4/3D5` CRTC programming, `OUT 3DF` ×5.
Interrupt histogram: **INT 10h ×944, INT 00/01/02/03/04 ×1 each (the
Interrupts POST test), INT 08h ×0** (IRQ0 masked — IMR 0xFF — for the whole
run; IF was set, F=0x0200).

## The 0xD76A-0xD771 observation — NOT reproduced

- F000:D76A-D771 (ROM 0x176A-0x1771) was executed **2 times in 6M steps** —
  transient passes, not a park. **INT 16h was never invoked** (0 entries).
- The roadmap's "POST advances to the keyboard phase / INT 16h matrix-scan
  park at 0xD76A-0xD771" is therefore **not confirmed by this probe**; the
  keyboard phase lies beyond the RAM test, i.e. beyond ~8M steps at the
  current ~10k steps/s interpreter speed.
- POST screen: B8000 is empty — our INT 10h teletype stub never writes VRAM
  (known cosmetic gap, phase E1).

## New observations worth flagging

- **M19 port 0x3D8 semantics [TBD]**: the print path reads 0x3D8 twice per
  character and ORs the result into the 0x3DB write (0x28 → 0x84/0x85). Our
  model returns the last-written CGA *mode* register (0x28) forever; on real
  M19 hardware 0x3D8 may be a *status* register (the M19 moved/added video
  registers — 3DB control is M19-specific). If 0x3D8 is status, our static
  read could wedge any BIOS wait-for-bit loop that uses it. Relevant to
  phases D/G.
- The single 65536-iteration `IN 020` poll returning 0x00 every time is a
  wait-for-interrupt that timed out — worth identifying in D2 (which POST
  group, which IRQ was expected).

## Implication for D2

D2's premise (single-step the INT 16h entry at ~0xD76A) needs either a much
longer run (~15M+ steps) or a probe-level fast-forward past the RAM test
(e.g. probe-only: pre-fill RAM with the expected patterns so the verify
loops pass quickly — documented as a probe technique, never in the emulator).
The immediate "park-like" loops are the RAM fill/verify loops at
ROM 0x222B-0x224C (F000:E22B-E24C) with zero port traffic.
