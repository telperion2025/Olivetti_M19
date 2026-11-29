# M5.1b2 step D3(a) — INT 14h keyboard port protocol, decoded (2026-11-28)

Step plan D3(a): decode the keyboard port protocol (OUT/IN sequences) from
the ROM. Method [S]: probe run to step 2,020,600 with the RAM fast-forward
(see step-d2-notes.md), port tracing + INT logging; ROM bytes dumped for the
handler regions. Everything below cross-checked trace-vs-ROM.

## Vectors and tables [C]

- IVT[14h] = **F000:E739** (ROM 0x2739) — INT 14h serial entry.
- IVT[16h] = **F000:E82E** (ROM 0x282E) — INT 16h lives here (the roadmap's
  "INT 16h at ROM 0x2739+" was off by one function); it never fires during
  POST (0 entries in 40M steps, step-d2-notes.md).
- COM base: BIOS data word 0x400 = **0x3F8** (COM1); the INT 14h dispatcher
  (E739) does `MOV DS,CS:[0xE544]` (DS=0x0040), reads the port number from
  DX, loads the base from 0x40:2*port, then dispatches through the table at
  CS:0xE778.
- POST keyboard routine prologue (F000:D798-D7BB) pokes PPI 0x61
  (`OUT 061` = 80,00,00,40,00,40,00,40) and does `IN 060` — the XT-style
  port-60 read also happens, but the real data path is the UART.

## POST keyboard handshake (caller F000:D7C2-D800, from step-d2-notes.md)

INT 14h calls observed (DX=0 = COM1):

| step | AH | AL | meaning |
|---|---|---|---|
| 2,019,918 | 00 | E3 | init COM1: AL=0xE3 = 9600 baud 8N1 |
| 2,020,059 | 02 | F0 | read char → got 0x2A (reset self-test byte) |
| 2,020,152 | 01 | 91 | transmit 0x91 (echo/handshake) |
| 2,020,235 | 02 | 91 | read char → got 0x2A (keyboard ACK) |

## Port-level protocol (empirical trace [C], handler bytes ROM 0x2780-0x2934)

**AH=0 init** (handler ~F000:E780-E7B5):
```
OUT 3FB = 80     ; LCR: DLAB=1
OUT 3F8 = 0C     ; divisor lo = 12  (9600 baud; AL=0xE3 -> 12 via table)
OUT 3F9 = 00     ; divisor hi
OUT 3FB = 03     ; LCR: 8N1, DLAB=0
OUT 3F9 = 00     ; IER = 0
OUT 3FC = 01     ; MCR: DTR=1          <-- keyboard wake-up signal
IN  3FD          ; LSR
IN  3FE          ; MSR (0xF0: DCD|RI|DSR|CTS in our model)
```

**AH=1 transmit** (F000:E8EB-E90E, `52 50 B0 03 83 C2 04 EE B4 30 42 42
E8 CD FF 75 13 B4 20 4A E8 C5 FF 75 0B 58 5A 8A D8 E8 B1 FF 8A C3 EE C3`):
```
OUT 3FC = 03     ; MCR: DTR|RTS
poll IN 3FD until THRE (bit5)     ; helper F000:E8BC reads LSR/MSR
OUT 3F8 = AL     ; THR: the char (0x91 in POST)
OUT 3FC = 01     ; MCR back to DTR
```

**AH=2 receive** (wait loop F000:E8C8-E8DB — the D2 park; read at E92D-E934):
```
F000:E8BC helper: ADD DX,5; IN AL,DX (LSR); MOV AH,AL; INC DX; IN AL,DX (MSR); RET
F000:E8CC: IN AL,DX (LSR) ; MOV BH,AL ; AND AH,AL ; CMP AL,AH
           JZ E8DD (DR set -> done) ; LOOP E8CC ; DEC BL ; JNZ E8CC   <-- spins here
F000:E92F: AND AH,0x0E ; POP DX ; IN AL,DX (RBR) ; RET    ; AL = received byte
           error path: OR AH,0x80
```
Park condition: LSR bit0 (DR) never sets. In our model LSR=0x60 forever once
the rx queue is empty.

**AH=3 status**: writes MCR=3, reads LSR into AH / MSR into AL.

## Why round 2 parks, and the D3(b) fix

- Our `Keyboard` queues 0x2A once at reset (`self_test_done`) and on every
  THR write (`on_serial_tx`). Round 1 consumed both (init-read + echo-reply).
- Round 2's `INT 14h AH=0` init writes **MCR=0x01 (DTR)** at `OUT 3FC=01` —
  on the real M19 keyboard this DTR pulse is the wake-up that makes the
  keyboard re-send its 0x2A self-test byte. Our UART ignores MCR writes, so
  the rx queue stays empty and AH=2 spins at F000:E8CC forever.
- **Fix for D3(b) [C-supported]**: in `UART8250.port_write`, when the MCR
  (port +4) is written with DTR set (bit0), have the keyboard queue the
  0x2A handshake (`rx_byte(0x2A)`), same as the existing THR reply. Keep the
  reset-time announce. Gate: real BIOS passes the keyboard phase without
  manual injection (regression test drives to the park with the RAM
  fast-forward and asserts it leaves F000:E8CC after `OUT 3FC=01`).

## UART state after round 1 [C trace]

lcr=03 (8N1), ier=00, mcr=01 (DTR), divisor=0x000C (9600 baud), rx empty.

## D3(b) implementation (2026-11-28)

Fix: `UART8250.port_write` now calls `line_init_cb` when the LCR is written
with DLAB=1 (the first write of every INT 14h AH=0 init); the machine wires
it to `Keyboard.on_line_init()`, which queues the 0x2A handshake — the real
keyboard re-announces its self-test byte when the host (re)initializes the
line. (Chosen over a DTR-edge trigger because round 2's `OUT 3FC=01` finds
DTR already set; the DLAB write happens exactly once per init.) Reset-time
announce and THR reply are unchanged.

Tests (`tests/test_regress_m51b2.py`): organ level — LCR/DBAB write queues
0x2A, plain LCR and divisor writes do not; BIOS level —
`TestPostKeyboardPhaseD3b` drives the real POST keyboard routine at
F000:D7C2 with an empty rx queue and asserts both handshake reads at
F000:E934 return 0x2A (pre-fix: first read parks at F000:E8CC, zero reads).
Suite: 95/95 green.
