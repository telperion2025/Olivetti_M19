# M5.1b2 step D3(c) — run on past the keyboard phase; next park logged (2026-11-28)

Step plan D3(c): run on, log the next park position. Probe: real BIOS + GTK
disk, with probe-only fast-forwards (emulator untouched) over the finite
long poles, all bulk-executing exactly what the CPU would:
- RAM fill loops F000:E21F (`MOV AX,DI; STOSW; LOOP`, pattern=DI) and
  F000:E238 (pattern=~DI), verify loops F000:E22B/F000:E242 (BX advanced,
  CX=1 so one real check still runs)
- `REP MOVSW` at F000:F342 (F3 A5): slice-copy CX words DS:SI->ES:DI, CX=0,
  IP advanced past the instruction (an earlier probe bug that forgot the IP
  advance caused a false "park" — fixed)
- delay self-loops `LOOP $` (F000:D44D, F000:F1D9; CX>1000 -> CX=1) and the
  DEC BX/OR/JNZ delay (F000:F17D; BX>1000 -> BX=1)
- the bounded IRQ1 poll at F000:D4B7 (`OUT 021,FD; OUT 020,0A; IN 020; AND 2;
  JNZ; LOOP` — our model never raises IRQ1, so it always times out; CX>1000 ->
  CX=1). FINDING for D4: the M19 keyboard raises IRQ1 (this poll waits for
  it) — `Keyboard.press()` should also do `pic.raise_irq(1)`.

Park detection: full machine state (cs:ip + regs + flags) repeating with the
same period (2..4096 iterations) 4x.

## Result

- The keyboard phase now passes (D3(b) fix): INT 14h handshake rounds
  complete, zero visits to the old E8CC park loop in the verified runs.
- **Next park**: a deterministic 858-iteration cycle repeating indefinitely,
  centered on the **video-RAM block copy at F000:F32A-F34F (ROM 0x332A-0x334F,
  `REP MOVSW` at F000:F342, ES=DS=B800, BP=0x50 stride, AH block counter)**
  plus the **print path at F000:F5D1-F5DC**, park state CS:IP=F000:F5D1
  AX=0000 BX=0001 CX=0001 DX=1800 DS=0040. Per cycle: ~72 copy-loop
  iterations and ~15 print chars. Port traffic in the cycle is only the
  INT 10h print path: `IN 3D8`x2 = 0x28 at F000:F620/F621, `OUT 3DB` = 0x84/0x85
  at F000:F629, CRTC cursor `OUT 3D4=0E/0F` + `OUT 3D5` at F000:F2F9/F2FD.
  No port I/O in the copy loop itself.
- INT 13h (boot-strap) not reached (0 entries); INT 10h x101 by the park.
- Also seen just before: the optional-ROM checksum loop at F000:E53F
  (`LODSB; ADD AL,AH; LOOP`, CX=0x2000, ROM 0x253F).

## Reading

POST after the keyboard phase is repeatedly copying a block into video RAM
(B800) and printing — an exact-state cycle, i.e. a steady infinite loop in
our model. Prime suspect: our INT 10h teletype stub never advances the
cursor / never writes VRAM (known cosmetic gap, phase E1), so a print that
waits on cursor state or a scroll that re-copies a line may never terminate.
D4 should decode the caller of the F32A copy and the F5D1 print loop exit
condition (ROM 0x332A caller scan + ROM 0x35D1-0x35E8) and check what the
loop waits for.
