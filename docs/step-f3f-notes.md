# M5.1b2 step F3f — root cause of the B021 crash: phantom Ctrl-C keys from spurious IRQ1 (2026-11-28)

Question from F3e: why does the banner print path end in the abort epilogue
(phys 0x45F7-0x4633) instead of returning to phys 0x5C2E? Method: whole-boot
probes with per-step logging of the char-output path (0x4EDC/0x4F02/0x4ED9),
the break-check (0x45A7-0x4633), every INT 09/INT 16 with the BIOS keyboard
buffer (0x40:0x1A/0x1C) contents, and every IN 0x60/0x3F8. The CON device
driver turned out to live at segment 0x0070 (dumped at runtime, disassembled
to /tmp/condev.asm). Code changed: `m19/organs.py` Keyboard (see §4).

## 1. The banner path itself is innocent — the break-check aborts mid-print

phys 0x5C2B `call 0x2503` prints the banner string (lodsb until '$') via
per-char `call 0x4edc` -> `call 0x24c3` (CON out) -> INT 29h, and returns to
0x5C2E normally. BUT every 4th char, 0x4EEB (`incb ss:0xde; andb $3;
jne`) calls the DOS break-check at 0x45A7. That routine does a CON
non-destructive read (`mov $1,%ah; call 0x2bf4` = device command 5) and a
CON read (`xor ah,ah; call 0x2bf4` = command 4), then tests AL:
0x13=Ctrl-S, 0x10=Ctrl-P, 0x0E=Ctrl-N (all just toggle ss:0xDA and return),
**0x03=Ctrl-C -> 0x45EF prints "^C" (0x45F1) + CR LF (0x45F4) and FALLS INTO
the abort epilogue 0x45F7** (restore SS:SP from 0x365/0x367, call 0x20F4,
int 0x23, jmp 0x2001 with AX=0 -> terminate walk with SS:0x103=0 -> B021).
So 0x45F7 is not a print epilogue at all — it is the Ctrl-C abort tail of
the break-check, reached because the CON read returned AL=0x03.

## 2. Where the 0x03 comes from: phantom 0x0000 keys in the BIOS buffer

The CON driver at 0070:09B9 maps the keystroke word:
```
9b9: cmp $0x7200,%ax ; jne 9c2
9be: mov $0x10,%al   ; -> Ctrl-P
9c2: cmp $0x0,%ax    ; jne 9c9
9c7: mov $0x3,%al    ; null word (0x0000) -> 0x03 = Ctrl-C  [C]
```
The BIOS keyboard buffer held THREE words, all 0x0000 (head 0x1E -> tail
0x24, drained one per break-check). BIOS INT 09 (F000:E990) reads
`in $0x60` at E996/E998; our Keyboard raised IRQ1 for the SERIAL 0x2A
handshake bytes too (`_deliver` -> `pic.raise_irq(1)`), so INT 09 fired 4
times while the port-0x60 fifo was empty, read 0x00, and the translation
table walk wrote 0x0000 into the buffer (write path 0xEBB0). On real
hardware the serial handshake does not assert PIC IRQ1 — IRQ1 is the PPI
scancode interrupt — so no phantom keys exist there.

## 3. Fix (organs.py Keyboard)

- `_deliver()` (serial channel: power-up 0x2A, line-init re-announce, THR
  reply) no longer raises IRQ1 — UART rx only.
- `press(scancode)` queues the fifo byte AND raises IRQ1 (real scancode).
- port-0x61 reset pulse queues `[0xAA, 0x00]` (ROM F000:E2C6-E333 expects
  IN 0x60 == 0xAA at E2A3 then == 0x00 at E314) and raises IRQ1.
- drained port-0x60 reads return 0xFF (idle lines); INT 09 treats 0xFF as
  "nothing" (F000:E9BA -> 0xEBC6 = EOI + ack pulses, no buffer write), so a
  stray IRQ1 can never enqueue a phantom key.

## 4. Result — the boot gets past B021

Whole-boot probe after the fix: POST renders as before (no "Kb fail");
phys 0x5C4B `jmp 0x1D20` reached (step ~260310), the relocation trampoline
0x1D20 runs (rep movsb 0xBC bytes, SFT fixups) and the SS:0x103 writer at
0x1D66 executes; the banner prints char-by-char through the real path
(019E:1353 -> CON strategy 0070:019D / interrupt 0070:01AE -> INT 29 ->
BIOS F000:F065); `int 0x21` now fires (8 times). New stop: the INT 21 entry
trampoline 0x47BD irets through CS:0x335/0x337 = **05D1:0100**, which is
zeros (executing them hits op 0x61 at phys 0x5E1E). Open F3g: why the
relocated INT 21 vector points at an unfilled segment (kernel copy/entry
segment mismatch).

## Tests

`python3 -m unittest discover -s tests` from m-19/ -> 124 tests, OK
(5 skipped). New/updated: TestKeyboardScanner (reset pulse queues
0xAA,0x00; drained read 0xFF; press raises IRQ1; serial handshake does
not), TestKeyboardIRQ1.test_handshake_bytes_do_not_raise_irq1 (reversed
from the D4(b) guess), TestDosKernelF3.test_multisector_reads_and_kernel_entry
now asserts the 0x1D20 trampoline ran and the boot reaches CS=0x05D1
instead of stopping at B021.
