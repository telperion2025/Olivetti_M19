# M5.1b2 step F3 — multi-sector INT 13h reads, DMA boundary, kernel entry (2026-11-28)

After F1(a)/F2 the boot path works. F3 traces the full DOS load. Probe:
full boot to 1M steps, logging every INT 13h AH=02, every FDC command,
DMA ch2 programming, and CS:IP segment changes; each completed read is
byte-compared against the IMD image at finish_read time.

## (a) Multi-sector INT 13h AH=02 reads — all byte-perfect

11 reads, all ST0=normal, all byte-identical to the image (incl. reads
crossing head/cylinder boundaries, e.g. C1 H0 R1 AL=9 spans into C1 H1):

    step=764865  C0 H0 R1 AL=1 -> 07C00   (boot sector, BIOS retry 1)
    step=909521  C0 H0 R1 AL=1 -> 07C00   (boot sector, accepted)
    step=924623  C0 H0 R6 AL=1 -> 00500   (root directory)
    step=925378  C0 H1 R4 AL=6 -> 00700   (IO.SYS start)
    step=926098  C1 H0 R1 AL=9 -> 01300   (IO.SYS rest, crosses to H1)
    step=926814  C1 H1 R1 AL=1 -> 02500
    step=928130  C0 H0 R2 AL=2 -> 06400   (FAT)
    step=929319  C1 H1 R2 AL=8 -> 02700   (MSDOS.SYS)
    step=930076  C2 H0 R1 AL=9 -> 03700
    step=930833  C2 H1 R1 AL=9 -> 04900
    step=931589  C3 H0 R1 AL=8 -> 05B00

FDC command per read: `E6 unit|hd C H R N=2 EOT GPL=2A DTL=FF` (EOT from
the INT 1Eh table); DMA ch2 mode 0x46, count = AL*512-1, page 0. The
8237 streams until TC and finish_read raises IRQ6; the BIOS result loop
reads 7 result bytes with ST0=00. (An earlier probe "FAIL" was a bug in
the probe's sector math, not the emulator — unit-level and corrected
probe both give 0 mismatches.)

## (b) DMA 64 KB boundary

No boot read crosses a 64 KB page boundary (max transfer 9*512). The 8237
wraps the 16-bit address WITHIN the page (page register not auto-
incremented) [C] — encoded as test_address_wraps_within_64k_page
(page 0x0B, addr 0xFFF8, 16 bytes -> 0xBFFF8..0xBFFFF then 0xB0000..).

## (c) First DOS kernel instruction + divergence list

Segment path: BIOS F000 -> 0000:7C00 -> 07C0:0112 (boot) -> 0070:xxxx
(IO.SYS, relocated to seg 0x70) -> 01B8:0000 / 019E:xxxx (MSDOS.SYS init)
-> far jump SS:[0x0143] at 019E:1353 -> **B021:0000 (first DOS kernel
instruction, step 937413)**.

Divergence list (for phase H):
1. ~16k instructions after B021:0000, execution falls through past the
   loaded image: B021:7E43 = phys 0xB8053, inside the CGA text buffer
   (bytes 07 73 07 69 ... = "side" with attr 07), opcode 0x65 ->
   UnimplementedOpcode. I.e. the far pointer at 019E:0143 (B021:0000)
   pointed at memory that does not hold the kernel in our run — either a
   relocation step is mis-modelled or MSDOS.SYS lands elsewhere. [TBD]
2. POST lines "RT Clock  Fail:LO" (E2(b) RTC ports) and "Kb fail"
   (D4(c) scanner/scancode injection) remain.
3. Screen shows "^C" at row 16 during kernel init.

## Tests

- tests/test_fdc.py: test_address_wraps_within_64k_page (F3(b)).
- tests/test_boot.py: TestDosKernelF3 boots to CS:IP=B021:0000 and asserts
  every INT 13h AH=02 read (>=10) matched the image byte-for-byte at
  DMA terminal count (~4 s).
Suite: 116/116 green (5 skipped).

Next: phase G (640x400 layout / mode-40h switch) is interleavable; H needs
the B021 relocation question resolved, then MS-DOS 3.20 boot + GW-BASIC.
