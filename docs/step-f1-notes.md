# M5.1b2 step F1(a) — boot-strap INT 13h AH=02 trace + FDC fixes (2026-11-28)

Goal: why does the boot-strap read fail ("Floppy (A:) Not Ready" ->
"Boot-Strap DISK READ ERROR.")? Method: full-boot probe with port/INT/
FDC-internal tracing (ff's probe-side only), ROM disassembly of the
INT 13h handler and boot-strap caller.

## The boot-strap sequence (ROM decode [C])

Boot-strap caller F000:E44C-E4C0: mask IRQ0/1 (OUT 021,~3), INT 13h AH=00
(at E460), then AX=0201 DX=0001 CX=1 ES=0 BX=7C00 INT 13h (E477 — a DL=1
probe read), print "Floppy (A:) ..." (F77A + F787), then a retry loop
BP=3: AX=0201 DX=0 CX=1 ES=0 BX=7C00 INT 13h (E4B1) — read (C0,H0,R1) to
0000:7C00, up to 3 tries; on success JMP 0000:7C00.

INT 13h entry F000:EC59; dispatch JMP CS:[AH*2+0xEC95]: AH=0 -> ECC6,
AH=2 -> ED4A. AH=00 (ECC6): CLI, unmask IRQ6 (OUT 021,~0x40), DOR
3F2 <- 08 then 0C (reset release), STI, ONE SENSE_INT (EF82 = EF8D wait
IRQ flag [0x3E] bit7 + send 08 + result loop EE0C), then SPECIFY
(03 + two bytes from the INT 1Eh table at 0x78). AH=02 (ED4A): motor on
(EC30 -> OUT 3F2), motor delay (ED54, CX=0x1F4), DMA ch2 setup (EE56:
OUT 0C/0B/81/0A/04/05 — mode 0x46, addr 7C00, count 0x01FF), then EEB0:
RECAL (07)+unit, wait IRQ, SENSE INT, check ST0 [0x42] IC bits, SEEK
(0F)+unit|head+NCN, wait IRQ, SENSE INT, check again; then send READ
(0xE6 = MT|MFM|SK|06) + unit + CH + DH&0x7F + CL + table bytes (EOT GPL
DTL via EDE2 from 0x78 table); EDD9 EF8D wait IRQ6 flag; EDDC EE0C reads
the 7 result bytes; status -> [0x41], CMC, return.

INT 0Eh handler (IVT[0Eh]=F000:EF57): EOI (OUT 020,0x66), set
[0x3E] |= 0x80, IRET — it does NOT sense; the FDC interrupt queue is only
drained by explicit SENSE INT commands.

## Root causes found (all in our FDC model, fdc.py) — fixed

1. **MSR never set CB (bit4, 0x10).** The BIOS result loop (F000:EE17)
   reads 3F5 only while CB is set; with MSR stuck at 0x80/0xC0 it read
   zero result bytes, leaving state=result, so the command writer
   (F000:EDEF, TEST MSR,0x40) saw DIO=1 and failed every command with
   status 0x20. Fix [C datasheet]: command/execution -> MSR 0x90,
   result -> 0xD0.
2. **_code not cleared after a param-less command.** After SENSE INT (08)
   the next 3F5 byte (the BIOS sends SPECIFY 03 right after, F000:ECFE)
   was swallowed as a "parameter" of 08, re-queuing a stale result.
   Fix: clear _code when a shape-0 command runs.
3. **READ_DATA coded 0x02 (that's READ TRACK); READ ID coded 0x0E.** The
   BIOS sends 0xE6 -> masked code 0x06 -> "invalid command" (ST0=0x80).
   Fix [C command table]: READ_DATA=0x06, READ_ID=0x0A, READ_TRACK=0x02.
4. **Reset storm poisoned the interrupt queue.** Each DOR reset release
   queued 4 IRQs (0xC0|n) and reset-assert didn't discard the queue; the
   BIOS does only ONE SENSE INT per release (F000:ECFB), so stale IC=11
   entries came back from later SENSE INTs and failed the seek check at
   F000:EED4 (TESTB [0x42],0xC0) — the READ was never sent. Fix [C BIOS
   evidence]: reset assert discards _irq_q; release queues ONE (0xC0).
5. **finish_read never raised IRQ6 and ST0 lacked unit bits.** The BIOS
   waits for the INT 0Eh flag ([0x3E] bit7, F000:EF8D) before its result
   loop; without IRQ6 every read would time out with 0x80. Fix: IRQ6 at
   end of execution (also on _run_read error paths), st0=(h<<2)|unit.

## Verification

Full-boot probe: AH=02 DL=0 sends READ (06 00 00 00 01 02 08 2A FF),
DMA ch2 streams 512 bytes, FIN tc=True res=00 00 00 00 00 01 02
(normal), BIOS jumps to 0000:7C00; `0x7C00 = E9 EF 00 4F 6C 69 76 65 74
74 69` ("Olivetti"); the boot sector then issues multi-sector INT 13h
AH=02 reads (CL=6, CL=4/DH=1/AL=6, ...) and the DOS kernel executes
(CS:IP reached B021:7E43 within 4M steps). POST line is now
"Floppy (A:)  Ready" (snapshot test updated).

Tests: test_fdc.py updated (MSR 0x90/0xD0, one-interrupt reset, reset
discards queue, byte-after-paramless-command, ST0 head/unit bits, IRQ6
on finish, READ sent as the real 0xE6 byte); NEW tests/test_boot.py
boots to 0000:7C00 and asserts E9 EF 00 + "Olivetti" (~2.2 s).
Suite: 113/113 green (5 skipped).

Next: F1(b/c) are effectively proven live by this trace (FDC seek/read +
DMA ch2); F2: 07C0:0000 handoff already happens (boot sector runs), BPB
parse, then F3 multi-sector reads through DOS.
