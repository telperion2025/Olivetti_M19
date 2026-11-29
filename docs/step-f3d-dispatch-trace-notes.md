# M5.1b2 step F3d — who reaches the drive-init/linker path? (2026-11-28)

Question from F3c: how is the drive-init routine at phys 0x2455 (which
walks phys 0x4102 then links via thunk phys 0x3FB3 -> linker phys 0x3FC1)
supposed to be reached before the banner print at phys 0x5C2B? All findings
from whole-boot probes (exec-count histograms per IP in CS=019E, write
watchers on SS:0x103 / SS:0x18B, INT 0x21 logger). Phys addresses; CS=019E
means phys = 0x19E0 + IP. No code changed.

## phys 0x2455 is the INT 21h AH=0x0D handler — and INT 21h is never called

The INT 21h entry is phys 0x2001 (AH range check) -> dispatcher phys
0x2050, which does `mov bl,ah; shl bx,1; ...; push cs:[0x73E+bx]; ...; ret`
at phys 0x20BB — a near-offset table at cs:0x73E = phys 0x211E.
Table entry AH=0x0D (phys 0x2138) = 0x0A75 -> **phys 0x2455**. So the
drive-init/linker routine is INT 21h AH=0x0D ("reset disk"), dispatched
only through INT 21h.

Whole-boot probe: **zero INT 0x21 calls** occur during the entire boot
(and zero executions of phys 0x2455). Execution counts over the whole
boot, all zero:

    find/create device   phys 0x4060 (IP 0x2680)   0
    SFT allocator        phys 0x3D9E (IP 0x23BE)   0
    AH=0x0D handler      phys 0x2455 (IP 0x0A75)   0
    link thunk           phys 0x3FB3 (IP 0x25D3)   0
    linker A / B         phys 0x3FC1 / 0x401C     0 / 0
    reloc trampoline     phys 0x1D20 (IP 0x0340)   0
    head writer          phys 0x1D66 (IP 0x0386)   0
    walk                 phys 0x4102 (IP 0x2722)   1  (step 676767, AL=0xFF)

## SS:0x103 keeps its on-disk value 0

Whole-boot write watch on phys 0x1AE3-0x1AE6 (SS:0x103) and 0x1B09-0x1B0C
(SS:0x129/0x12B): the only writers are the BIOS RAM test (F000:E21F/E238/
E256), the MSDOS.SYS DMA load (F000:EDFA, step 666022), and the trampoline
copy at step 671828 (9F7F:00C6, which writes the disk value 0). After that,
nothing writes it. The three code writers of SS:0x103 (phys 0x1D66, 0x3FD9,
0x4026) never execute. So the list head is 0 at every read.

## The single walk and what triggered it

The only execution of the walk (phys 0x4102, step 676767, AL=0xFF) is
called from phys 0x47BA — the tail of the terminate/reset routine at
phys 0x4775 ("close 0x14 handles via phys 0x57D4, then walk the list").
phys 0x4775 is entered via `jmp 0x4775` from phys 0x236A, the tail of the
INT 21h AH=0x00 entry (phys 0x2343). That path was reached from the banner
print: phys 0x5C2B `call 0x2503` (step 673012) prints CS:0x5D5 =
"\r\nMicrosoft MS-DOS version 2.11\r\n..."; the CR takes the print routine
(phys 0x2503) -> phys 0x4EDC -> ... -> CON out at phys 0x24C3
(`call 0x35ab` get-SFT(1), then `lds si,[si+0x19]`, `testb $0x10,...`,
`int 0x29` or device write) -> the get-SFT path (phys 0x57AE -> phys
0x57C2: ES=[SS:0x18B], DI=BX+0x18, checks [ES:DI]==0xFF) -> error/terminate
path (int 0x23 at step 676649, jmp phys 0x2001 = INT 21h entry at
676657) -> AH=0 tail -> phys 0x4775 -> walk -> IVT -> B021 (see F3b/F3c).

## The branch between the driver loop and the linker

Kernel init (phys 0x5A41) walks the IO.SYS device list (head at 0x70:0x0D,
saved to SS:0xFC/0xFE at phys 0x5A95/0x5A9A) and calls each driver's INIT
via R2 (phys 0x5C4E -> helper phys 0x2D27 -> lcalls at phys 0x2D33/0x2D3F)
— 16 calls, each returning ES:BX = 019E:012D / 019E:0147. It never links
them into SS:0x103. At list end, phys 0x5ABC `je 0x5B26` (step 672890,
SI=0xFFFF) jumps to the relocation/banner routine phys 0x5B26, which:

- computes the kernel's new segment DX = CS + 0x433 = 0x05D1
  (phys 0x5B6E-0x5B70, steps 672924-672926) and [0xF0]=0x4271 (kernel end),
- builds the SFT array at ES=CS=019E, IP 0x4330 (phys 0x5D10),
  phys 0x5B4B-0x5B66,
- sets SS:0x18B = 0x01C2 at phys 0x5C04 (step 672970) — the "DOS data
  segment" pointer used by get-SFT (phys 0x57C2 `mov es,[0x18b]`),
- patches IVT[0], IVT[0x30], and the segment words of IVT[0x20..0x28] to
  AX=0x19E (phys 0x5B91-0x5BCF, steps 672937-672949),
- prints the banner at phys 0x5C2B (step 673012) — **before** the relocation
  trampoline at phys 0x1D20 (reached only via `jmp 0x1D20` at phys 0x5C4B,
  after the print).

So the executed path never goes near the linker: the linker is only
reachable via INT 21h device/file operations (AH=0x0D, find/create phys
0x4060), and the first device operation of the boot is the banner's CON
write, which (with SS:0x103=0 and the SFT read from [0x18B]=0x01C2:0x18 —
an area that is zero because the SFT was built at 019E:0x4330, not at
0x1C2:0x18) returns a garbage "success" instead of failing, and the
resulting error path ends in the terminate walk with head=0 -> B021.

## Conclusion / next (F3e)

The linker never ran because nothing on the executed path calls it: the
driver loop (phys 0x5A9F-0x5B24) -> phys 0x5ABC -> phys 0x5B26 -> banner
print (phys 0x5C2B) -> device layer -> terminate walk (phys 0x4775 ->
0x4102), all with SS:0x103 = 0. The relocation trampoline that would both
set SS:0x103 (phys 0x1D66) and copy the kernel (phys 0x1D20) sits after
the banner print and never runs.

F3e: find why the banner CON write does not cleanly fail or reach
find/create (phys 0x4060). Concretely: get-SFT(1) at phys 0x57C2 reads
ES=[SS:0x18B]=0x01C2, DI=0x19; [0x1C2:0x19] = 0x00 (not 0xFF) so it returns
success with a garbage SFT entry, while the SFT array was built at
019E:0x4330 (phys 0x5D10). Determine what SS:0x18B should be at that point
(it is written 0x01C2 at phys 0x5C04 from DI; the relocation target segment
is 0x05D1) — i.e. whether phys 0x5C01-0x5C04's DI computation mis-executed
or the relocation order is wrong in our run.

## Tests

Docs-only step. Suite unchanged: `python3 -m unittest discover -s tests`
from m-19/ -> 116 tests, OK (5 skipped).
