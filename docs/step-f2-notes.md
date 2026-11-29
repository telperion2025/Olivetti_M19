# M5.1b2 step F2 — 07C0 handoff + BPB parse (2026-11-28)

After the F1(a) FDC fixes the boot-strap read succeeds; F2 traces what the
boot sector does with it. Probe: full boot, log CS:IP after leaving the
BIOS + every INT 13h.

## (a) The handoff

- BIOS INT 13h AH=02 loads sector (C0,H0,R1) to 0000:7C00 and far-jumps
  there: first CS:IP outside the ROM = **0000:7C00** (step 924593 in the
  probe), executing `E9 EF 00` (JMP +0xEF -> 0000:7CF2).
- The boot sector then runs a far jump **0000:7D10 -> 07C0:0112** (step
  924611): it switches CS to 07C0 so that CS:0000 = the boot base
  (phys 0x7C00) and continues at 07C0:xxxx. That is the "07C0:0000
  handoff": the boot code addresses itself as 07C0:offset with BX=7C00.
- No relocation to 0x0600 happens on this disk's boot sector; it runs in
  place at 07C0:xxxx.

## (b) BPB parse

Boot sector at 0x7C00: `E9 EF 00` + OEM "Olivetti\0" at 0x7C03, BPB at
0x7C0B. In-memory BPB is byte-identical to the IMD image's sector 0
(asserted in tests/test_boot.py): bps=512, spc=2, reserved=1, nfats=2,
root entries=112, total=720, media=0xFD, spf=2, spt=9, heads=2,
hidden=0 — a textbook 360 KB 40x2x9x512 BPB.

The boot sector uses it: reserved + nfats*spf = 1 + 4 = sector 5... the
trace shows the first data read is INT 13h AH=02 **CH=0 CL=6 DH=0 AL=1
ES=0000 BX=0500** — sector 6 = the root directory (sector 1 = boot,
2-5 = two FATs, 6+ = root dir) loaded to 0x0500 to find the IO.SYS
directory entry; then IO.SYS sectors are read to 0000:0700+ (CL=4 DH=1
AL=06 etc.) and execution passes to the DOS kernel (CS:IP reached
B021:7E43 within 4M steps).

## Tests

tests/test_boot.py: TestBootHandoffF2 — boots, asserts first leave is
0000:7C00, that CS reaches 07C0, the 0x7C00 bytes + 25 BPB bytes match
the image, the decoded BPB tuple equals (512,2,1,2,112,720,0xFD,2,9,2,0),
and the BPB-driven root-directory read (AH=02 CL=6 -> 0000:0500) fires.
Suite: 114/114 green (5 skipped).

Next: F3 — multi-sector INT 13h reads through DMA ch2 (64 KB boundary /
page-register check), run to the first DOS kernel instruction, log the
divergence list.
