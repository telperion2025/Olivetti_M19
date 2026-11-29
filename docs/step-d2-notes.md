# M5.1b2 step D2 — long-probe decode notes: the real keyboard-phase park (2026-11-28)

Step plan: `step-plan-m51.md` D2 — trace where the keyboard-phase park lives,
where DX/DS come from, and name the fix. D1 (`step-d1-notes.md`) showed no
INT 16h park exists within 6M steps; this step ran the long probe to the
actual park.

## Probe method [S]

Real BIOS + chargen (`roms/*.b64`) + GTK disk (`imd`), `M19()` reset, custom
run loop (PIT 4 cycles/tick, DMA pump, PIC dispatch), `mem.in_port/out_port`
and `cpu.interrupt` wrapped for port/INT tracing, per-step (cs:ip) ring.
Probe-only fast-forward (emulator untouched, deterministic replay): the
RAM-test loops are bulk-executed exactly as the CPU would — fill loop
F000:E238 (STOSW [ES:DI]=~DI, CX words) and verify loops F000:E22B / F000:E242
(BX advanced past CX-1 words, CX=1 so one real iteration still runs). This
reaches the park at ~4.04M steps instead of ~40M. Park = 6-IP loop confirmed
by 500k-step tail histogram; injection test re-ran to the park and pressed a
key.

## Findings

### The park
- Parked from step ~4,040,400 onward in a 6-instruction loop at
  **F000:E8CC–E8D5 (ROM 0x28CC–0x28D5)** — inside the **INT 14h AH=2 (read
  character)** handler — polling `IN AL,0x3FD` (UART LSR of COM1). Tail of a
  40M-step run: only those 6 IPs execute; the only port traffic is
  `IN 3FD = 0x60` (THRE|TEMT, **DR=0**) forever.
- Loop body (ROM 0x28C8): `33 DB` XOR BX,BX; `87 CB` XCHG BX,CX;
  `EC` IN AL,DX (DX=0x3FD); `8A F8` MOV BH,AL; `22 C4` AND AH,AL;
  `3A C4` CMP AL,AH; `74 08` JZ E8DD (exit); `E2 F5` LOOP E8CC;
  `FE CB` DEC BL; `75 F1` JNZ E8CC. It spins while the LSR data-ready bit
  never sets; with IRQ0 masked (IMR=0xFF, INT 08h never fires) there is no
  timeout — the loop relies on the keyboard delivering a byte.
- **Injection test [C]**: at the park (step 4.2M, cs:ip=F000:E8CF, LSR=0x60,
  rx empty), `m.kbd.press(0x2A)` (one byte into the UART) makes the loop exit
  immediately (E8D3→E8DD→…), INT 14h AH=2 returns AL=0x2A, and POST continues
  through the keyboard-test caller — final trace reaches F000:D7F1 with
  AX=0x002A (CMP AL,0x2A matched). **One keyboard byte unblocks the park.**

### The POST keyboard protocol (F000:D7C2–D800 = ROM 0x17C2–0x17F8) [C byte decode]

```
D7C2: PUSH DX; PUSH AX
D7C4: MOV AH,0; MOV AL,0xE3; MOV DX,0; INT 14h   ; init COM1: 9600 8N1
D7CD: CALL E8E1                                    ; RX-with-retry wrapper
D7D0: MOV AH,2; INT 14h                            ; read char
D7D4: TEST AH,0x9E; JNZ D7D0                       ; retry on line error
D7D9: CMP AL,0x2A; JNZ D7D0                        ; wait for 0x2A (kbd self-test OK)
D7DD: CALL E8E1; POP AX; PUSH AX; MOV AL,AH
D7E4: MOV AH,1; INT 14h                            ; echo a byte to the keyboard
D7E8: MOV AH,2; INT 14h                            ; read char
D7EC: TEST AH,0x9E; JNZ D7E8
D7F1: CMP AL,0x2A; JZ D7FD; CMP AL,0x67; JNZ D7E8  ; expect 0x2A or 0x67 (ACK)
D7FD: STC ... D7FE: POP AX; POP DX; RET
```

INT 14h entries observed (caller F000:D7CD/D7D4/D7E8/D7EC): step 2,019,918
AH=0; 2,020,059 AH=2; 2,020,152 AH=1; 2,020,235 AH=2 — **round 1 passed**
using the reset-time 0x2A; then step 4,040,230 AH=0; 4,040,371 AH=2 —
**round 2 parks**, because our keyboard model queued 0x2A only once
(`Keyboard.self_test_done()` at reset) and INT 14h AH=0 (port init) does not
make the keyboard re-announce it. On real hardware the keyboard sends its
0x2A self-test result when (re)initialized.

### The plan's INT 16h premise — revised
- `CS:[0xE544]` = **0x0040** (BIOS data segment; ROM 0x2544 word `40 00`);
  the `MOV DS,CS:[0xE544]` is at **F000:E542** (ROM 0x2542). So DS=0x0040 at
  the scan, as PC doctrine expected.
- **INT 16h was never entered in 40M steps** (0 entries). The old
  "0xD76A–0xD771 INT 16h matrix-scan park" observation is revised: the
  keyboard POST code is at F000:D7C2–D800 and the actual park is the
  **INT 14h AH=2 RX poll at F000:E8CC** — the M19 keyboard is the serial
  keyboard on COM1 (0x3F8), not an 8255 matrix scan. (Consistent with the
  8250 organ added in commit 5b309ea.)

## The fix (for D3)

Make the keyboard model deliver its bytes on the wire the way the real one
does — minimally: **re-queue the 0x2A self-test/ACK byte when the host
initializes the port** (INT 14h AH=0 path: divisor-latch / LCR / MCR writes
at 0x3F8-0x3FF), in addition to the existing reply-on-THR. Verified by the
injection test that one byte is enough to pass the phase. Gate for D3:
keyboard phase passes without manual injection; regression test drives the
real BIOS to the park with the RAM fast-forward and asserts it leaves
F000:E8CC after port init.
