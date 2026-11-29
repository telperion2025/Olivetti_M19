# M5.1b2 step D4(c) — keyboard scanner model + scancode injection (2026-11-28)

Goal: make the POST keyboard test pass so the "Kb fail" line disappears.
ROM references are F000:xxxx (ROM offset = xxxx).

## What the POST keyboard test actually is

The "Kb fail" line (string F000:E6F5 = "Kb fail \r\n", alt E700 = "Kb fail
- test on AA") is printed ONLY from F000:E329/E31A, inside the routine at
F000:E2C6, which the RT-Clock tail reaches via `F000:D6CE jmp E2AD -> E2C6`.
Decoded test sequence [C]:

1. E2C6-E2ED: DS=ES=0x40, CLI, then the PPI port-0x61 reset pulse:
   IN 0x61; OR 0xC0, OUT; delay (CX=0 loop); AND 0x3F, OUT; delay x2;
   OR 0xC0, OUT; AND 0x7F, OUT — i.e. drive keyboard clock+data lines
   (bits 6+7), release both, drive again, release the clock.
2. E2EE `call E28E`: OUT 0x21=0xFD (unmask IRQ1), OUT 0x20=0x0A (OCW3 read
   IRR), poll `IN 0x20 & 2` (IRR bit 1) up to 64K times; on IRQ1:
   `IN 0x60` -> AL (scancode), EOI (OUT 0x20=0x20), CLC. Timeout -> STC.
3. E2F1/E301: timeout or AL != **0xAA** -> print "Kb fail \r\n".
   (0xAA = keyboard self-test/BAT result.)
4. E305-E318: another port-0x61 pulse (ack), delay, `IN 0x60` must be
   **0x00** (fifo drained), else "Kb fail - test on AA".
5. E333+: pass — init the BIOS keyboard buffer (0x40:0x1A/0x1C = 0x1E,
   0x80, 0x82 = 0x3E), clear shift flags 0x17/0x18, then the option-ROM
   scan (CS:0xE270 port list, OUT 0xA5 / IN / cmp) and COM-port detect,
   on to the Floppy (A:) test at E494.

So on real hardware the port-0x61 reset pulse makes the keyboard run its
self-test, raise IRQ1, and put 0xAA in the port-0x60 FIFO.

## The gap and the fix (commit c2707f6)

`Keyboard.port_write` was a no-op and `port_read(0x60)` returned 0 unless
`press()` had been called, so step 3 always failed -> "Kb fail".

Model added in `m19/organs.py` (Keyboard):

- port 0x61 writes are tracked (`p61`); port 0x61 reads return the last
  written value.
- A write that takes bits 6+7 from both-set to both-clear (the reset
  pulse) appends the BAT result 0xAA to the port-0x60 fifo and raises
  IRQ1. A bare acknowledge pulse (bit 7 only, bit 6 still set) does NOT
  retrigger — that is what makes the second `IN 0x60` read 0x00.
- `press(scancode)` (already present from D4(b)) injects a scancode into
  the port-0x60 fifo and raises IRQ1 — the scancode-injection path the
  INT 16h/KEYB* side will use (D4(d) cross-ref pending).

## Verification

- New `TestKeyboardScanner` (tests/test_regress_m51b2.py): reset pulse ->
  IRQ1 + 0xAA then 0x00 on port 0x60; ack pulse -> no retrigger;
  press(0x1E) -> 0x01...0x1E on port 0x60.
- `TestPostRenderE1d.test_full_post_screen_matches_rom_string_table`: the
  "Kb fail" row is gone; POST screen is now banner + CPU/ROM/DMA Timer/
  DMA Control/Interrupts/640 kb RAM/Parity Installed/RT Clock Pass,
  blank, "Floppy (A:)  Ready", "Boot-Strap...". The test's break condition
  now scans all rows for "Boot-Strap..." (the screen got one row shorter).
- Full gate: 122 tests OK (5 skipped).

Note: with the keyboard test passing, the boot now runs past POST into
INT 19h -> boot sector -> IO.SYS -> MS-DOS 2.11 banner and reaches the
known B021 crash (op 0x65 at phys 0xB8053) — that is the F3e blocker
(docs/step-f3b/f3c/f3d notes), unchanged by this step.

## D4(d) remains

Cross-ref the KEYB* drivers in m-19/docs/Drivers for the 86-key matrix and
the INT 16h translation (make/break, shift states) — the INT 09h path
that fills the 0x40:0x1A buffer is a separate decode from this POST
self-test.
