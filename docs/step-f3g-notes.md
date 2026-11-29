# M5.1b2 step F3g — "can we just zero the 05D1:0100 vector?" (2026-11-29, experiments only, no code change)

> **Historical/superseded note.** This was a parallel investigation from the
> FE2010/GLA-BIOS probe branch. The actual 1.0 root cause and fix are in
> [`step-f3g-divide-overflow-notes.md`](step-f3g-divide-overflow-notes.md):
> the 8-bit `DEC` clobbered CF, so DOS divided by zero. The analysis below is
> retained as evidence about the boot layout and the 05D1 vector, not as the
> current diagnosis.

Question: the boot stops at CS=05D1:0100 (zeros -> op 0x61 at phys 0x5E1F)
because the relocated INT 21/terminate vector [CS:0x335/0x337] = 05D1:0100.
Would zeroing that vector and seeing what breaks help? Answer: **no** —
zeroing it crashes *earlier* (see §3). Method: whole-boot probes
(/tmp/f3g1.py, /tmp/f3g3.py, /tmp/f3g4.py, /tmp/f3g5.py, /tmp/f3g7.py) that
patch memory mid-boot and log CS transitions, INT calls, REP string ops,
all INT 13h reads, and writes into the 05D1 region.

## 1. What the F3g stop actually is [C]

The stop is the **final iret of MSDOS.SYS init**, at 019E:0x47E9 (phys
0x47E9), reached from the driver-init loop exit (0x275C ret -> 0x2DDD):

```
47bd: cli; movb $0,0x123; movb $0xff,0x125
47c8: mov 0x18b,%ds      ; DS = [CS:0x18B] = 01C2 (DOS data seg = CS+0x24 paras)
47cc: mov 0x30,%ss       ; SS = [01C2:0x30]  -- 0000 in our run [TBD, §5]
47d0: mov 0x2e,%sp       ; SP = [01C2:0x2E]  -- 0000 in our run
47d4: call 0x20f4        ; pop-all stub
47d7: pop ax; pop ax; pop ax
47da: mov $0xf202,%ax; push %ax; push %cs:0x337; push %cs:0x335; sti; iret
```

so control goes to [CS:0x335/0x337]. That vector is **(re)written late**:
phys 0x477B `mov %es,%ss:0x337` / 0x4780 `mov %bx,%ss:0x335` (019E:0x2D9B/
0x2DA0, step 286397-286398) store ES:BX = the IVT[0x22] lookup result =
**05D1:0x0100**. IVT[0x22] itself was set to 05D1:0x0100 at 0x5BB9/0x5BBF
(`movw $0x100,0x88; mov %dx,0x8a`) where DX = CS + 0x433 paras = 019E+0x433
= **05D1** (computed at 0x5B6E-0x5B70: kernel size 0x4330 bytes). Patching the
vector any earlier (e.g. at the trampoline entry phys 0x5C4B, step 268119) is
overwritten — [0x335/0x337] are 0000:0000 at 0x5C4B and only become
05D1:0100 at 0x477B. So the only effective patch point is >= phys 0x4785.

## 2. Disk/boot layout, re-derived from the image [C]

BPB: bps=512 spc=2 reserved=1 nfats=2 nroot=112 spf=2 spt=9 heads=2; root dir
at 0xA00, data at 0x1800. Files: IO.SYS clus 2 size 0x1C85 @0x1800;
MSDOS.SYS clus 10 size **0x4318** @0x3800; COMMAND.COM clus 27 size 0x3E55
@0x7C00. Boot chain (probe-verified): boot sector INT13-reads root dir to
0x500 and IO.SYS to 0x700, `ljmp 0070:0` (step 230427); the 0x70 loader reads
MSDOS.SYS to phys 0x2700-0x6B00 (five reads via 0070:06B0, steps 230945-
235098, byte-verified by the F3 test), builds a header at 01B8
([5]=0270, [9]=019E, [B]=0003, [D]=0070, [F]=A000), `ljmp 01B8:0` (step
235189); staging code (from IO.SYS @0x70:0x1555) copies itself to 9F7F after
a RAM-top scan ([cs:0xF]), copies 01B8 block -> 9F7F, then
`rep movsw CX=0x2800 DS=0270 ES=019E` (phys 0x2700->0x19E0, 0x5000 bytes,
step 235220), and enters the kernel at 019E:0 (step 235229).

## 3. Experiment: zero the vector -> instant crash in the IVT [C]

Patch at phys 0x4785 (right after the 0x477B/0x4780 stores): set
[019E:0x335]=0000, [019E:0x337]=0000. Result: the iret at 0x47E9 (step 287210)
goes to **0000:0000**, which executes the IVT bytes as code and faults on
op 0x65 at phys 0x0041 after ~60 steps (fault at step 287223,
bytes `65 f0 00 f0 4d...` = IVT[0x10]/[0x11] contents). So zeroing the vector
just moves the crash to the interrupt vector table. Not viable.

## 4. Experiments: repoint / copy the vector -> also fail [C]

- **Repoint to 019E:0x0621** (the live INT 21 dispatcher, IVT[0x21] =
  0621:019E): boot runs ~43k more steps (286398 -> 330065, further INT 21
  activity) then faults at CS=012A:0004 (phys 0x12A4, op 0x63). The iret
  enters 0x621 with AX=0xF202 (AH=0xF2 = invalid function), so the dispatcher
  does `mov $0,%al; iret` and irets into garbage on the SS=0000 stack. The
  vector is not the INT 21 handler; this target is wrong.
- **Verbatim kernel copy 019E:0 -> 05D1:0** (0x4318 bytes at phys 0x5C4B) +
  IVT segments 019E->05D1: 05D1:0x100 becomes kern[0x100] = the **NUL device
  header** (`00... 04 80 22 08 2d 08 "NUL"`) — executing it faults at
  05D1:0x12C (op 0xFF /7); moreover the trampoline's `jmp [05D1:0]`
  (phys 0x1DAA) then reads the copied header and lands at 0000:0000 ->
  IVT crash (op 0x65 at phys 0x41, step 272166). So the design does NOT
  expect a verbatim kernel image at 05D1:0x100 either.
- **Copy kern[0x240:] -> 05D1:0** (would put the trampoline at 05D1:0x100):
  same 0000:0000 IVT crash at step 269116 (the `jmp [05D1:0]` reads
  kern[0x240]=0000 -> IP=0). Not it either.

## 5. Root cause: nothing ever populates 05D1 with code in our emulation [C]

Every REP string op with CX>0x20 during the whole boot (CS!=F000, steps
>227000) is: 0x72 bytes 0070:10EB->0000:0600 (step 230481), 0x40 bytes
F000:F0A4->0000:05C0 (230627), 0x806 bytes 01B8:0->9F7F:0 (235208),
**0x5000 bytes 0270:0->019E:0** (235220), 0xBC bytes 019E:0x4318->0x4271
(SFT move, 268122), 0x100 bytes 01C2:0->05D2:0 (data area, 268159),
0x100 bytes 05D2:0->9F6F:0 (278624). **No copy ever writes code into phys
0x5D10-0x9E40** (the 05D1 segment). phys 0x5E10 (=05D1:0x100) therefore holds
staging-copied workspace residue (src 0x6B30) then the data-area copy value
019E:0x330-at-step-268159 = `01 00 00 00 00 00 d5 00 7f 9f 61 40`
(saved SP=00D5, SS=9F7F, entry 0x4061) — data, not code — and executes as
zeros until op 0x61 at phys 0x5E1F. That is the F3g stop.

The kernel clearly *intends* 05D1 = CS+0x433 paras as the relocation target
(DX at 0x5B70, IVT[0x22]=DX:0x100, final iret to DX:0x100, trampoline at
phys 0x1D20 switching stack to [CS:0x33A/0x33C], building the data area at
05D2 via call 0x2520, ending `jmp [05D1:0]` at 0x1DAA). Where the actual
019E->05D1 image copy is supposed to happen is **[TBD]** — no such copy
executes in our emulation, so either a code path diverged earlier (emulator
inaccuracy) or the copy lives in a path we have not reached (the staging
tail at 9F7F:0xCE-0xF1 does `lcall 0x70:0x86e`, copies 0x100 bytes to
9F6F:0, then `int 21 AH=50` — the set-PSP call of the COMMAND.COM exec
sequence). Secondary anomaly [TBD]: at the final iret the stack switch
reads [01C2:0x2E/0x30] = 0000:0000, so the iret runs with SS=0 SP=0x18.

## 6. Follow-up: is the copy at 0x70:0x86E? No — and no copy runs anywhere [C]

Probed (f3g8/f3g9/f3g10/f3g11): 0x70:0x86E is the IO.SYS **device-command
entry** (pusha; cld; dispatch; updates the DPB at 0x70:0x580; common exit
via 0x70:0x2AF) — the staging tail calls it once (9F7F:0xD8 `lcall 0x70:0x86e`,
step 269063) and it performs no copy. Hooking write8/write16 over the whole
boot: the ONLY bulk writer into phys 0x5D10-0x9E40 is the staging
`rep movsw CX=0x2800 DS=0270 ES=019E` at 9F7F:0xC6 (step 235220, 1640 word
writes land in 05D1 because dst 0x19E0+0x5000=0x69E0 overlaps 05D1:0), plus
128 words of data-area copy at 019E:0xB60 (01C2:0->05D2:0, step 268159).
Zero writes into 0x6A30+ after staging. So **no code path in our emulation
ever copies the kernel 019E->05D1** (neither rep nor manual loop).

Design intent from the kernel disasm [C]: the relocation block at
019E:0x426B-0x4270 (phys 0x5B26-0x5C4B) computes DX = CS+0x433 paras = 05D1,
builds the IVT with IVT[0x22]=DX:0x100, then call 0x2587 (phys 0x5C0F)
builds a **PSP at 01C2:0** (DS+0x24 paras) copying IVT[0x22..0x27] to
PSP+0xA.. — so the boot "program" is at PSP+0x100 = 01C2:0x100 =
019E:0x340 = the trampoline, and its INT 22 terminate vector is
05D1:0x100 = 019E:0x340 + 0x4330, i.e. **the trampoline relocated by exactly
the kernel size**. The trampoline itself (phys 0x1D20) only moves the
0xBC-byte SFT block (rep movsb SI=0x4318 DI=[0xf0]) — the 0x4318-byte
self-copy 019E:0->05D1:0 that the final iret relies on is the missing piece.
INT 21 trace during boot: AH=09 banner, AH=50 PSP=9F6F, AH=25, AH=0E,
AH=48 (BX=FFFF then BX=9A2E = alloc largest block ~ 0xA000-0x05D1, i.e. the
block starting at 05D1), AH=37, AH=3D open '\CONFIG.SYS' (not present on the
disk -> open fails) — no AH=4B exec and no INT 13 reads after step 234404,
so COMMAND.COM is never loaded into 05D1 either. Open: why the self-copy
(and/or the COMMAND.COM load into 05D1:0x100) never runs — likely a diverged
branch earlier in init [TBD].

## 7. Outcome

Zeroing/repointing/copying the 05D1:0100 vector all crash; the vector itself
is by-design (terminate vector = CS+size:0x100). F3g remains open on the real
question: **where should the 019E->05D1 relocation copy happen?** — answered
in §6: not at 0x70:0x86E (device-command stub) and not anywhere else in the
executed path; the design expects the kernel self-copy 019E:0->05D1:0
(trampoline then re-enters at 05D1:0x100). Probe scripts: /tmp/f3g1.py,
/tmp/f3g3.py, /tmp/f3g4.py, /tmp/f3g5.py, /tmp/f3g7.py, /tmp/f3g8-f3g11.py;
dumps: /tmp/f3g_kernel.bin (live 019E region), /tmp/kern_raw.bin (MSDOS.SYS
from image @0x3800), /tmp/iosys.bin (IO.SYS @0x1800). No code changed;
128 tests OK (5 skipped).

## 8. Root-cause round 2 (2026-11-29): the 05D1:0x100 stop is a divide-by-zero divert, not a missing copy [C]

Probes: /tmp/f3g_probe2.py (write watch over 0x5D00+ and IVT[0x22]),
f3g_probe4.py (last-25 instructions before the stop), f3g_probe5.py
(INT21/INT13 tail), f3g_probe6.py (CS transitions), f3g_probe7.py (INT21
histogram + 0070:1689 reach + INT13 targets), f3g_probe8.py (full CS=0x70
instruction trace -> /tmp/f3g_70_trace.txt), f3g_probe9.py (INT29 chars +
0x70 IP>=0x1394 hits), f3g_probe10.py (INT0 events), f3g_probe12/14/15.py
([0x374] writes with ES:BP context), f3g_probe13.py (step windows).
Disasm: /tmp/kern_raw.asm (MSDOS.SYS, --adjust-vma=0x19E0, labels=phys),
/tmp/iosys.asm (IO.SYS, --adjust-vma=0x70).

### 8.1 The PIC/CPU fixes are orthogonal — confirmed

Boot still stops at CS=05D1 IP=0x0100 at step 287211; phys 0x5E10 is still
00. Write history of phys 0x5E10: BIOS RAM test (~step 25k), boot buffer
(234906), staging `rep movsw` at 9F7F:0xC6 (step 235221: 0x5000 bytes
phys 0x2700->0x19E0 — the kernel file is only 0x4318 bytes, so the tail
landing at 0x5D10+ is copied from zeroed RAM past the image), PSP copy
01C2:0->05D2:0 at 019E:0xB60 (step 268160), two zero bytes at 0x5D11-12
(286426). No code is ever written there.

### 8.2 05D1:0x100 is the COMMAND.COM entry, by design

05D1 = 019E + 0x433 paragraphs = kernel end = first free segment = exactly
the block returned by INT21 AH=48 (BX=FFFF -> 9A2E paragraphs -> 05D1..0x9FFF,
top of 640K). The kernel's call 0x271b (AL=0x22) at phys 0x4778 returns
ES:BX = 05D1:0x100, stored to [CS:0x335/0x337] at phys 0x477B/0x4780 (step
286397). Final block phys 0x47BD-0x47E9: `cli; ...; mov ss,[0x30]; mov
sp,[0x2e]; call 0x20f4 (restore); mov ax,0xf202; push ax; push cs:0x337;
push cs:0x335; sti; iret` -> 05D1:0x100. PSP at 05D1:0, code at 05D1:0x100.
(This supersedes the §6/§7 "kernel self-copy 019E->05D1" framing: the iret
target is the command-processor entry, reached only after COMMAND.COM is
loaded there.)

### 8.3 CS=0x70 from step 280625 onward: only the CON write of an error message

437 instructions, IP 0x19D-0x33A only (max IP 0x33A). Path (vma = 0x70+IP):
0x20D prologue (save hdr ptr to 0x70:0x580/0x582, lret) -> 0x22E dispatch
entry (mov si,0x135) -> vma 0x2D5-0x296 (`lds bx,[0x580]`, command AL=[bx+1],
`jmp *cs:(si)`) -> command 8 (WRITE) -> vma 0x3A2 print-string via INT 29 ->
INT 29 handler vma 0x2C9 does INT 10 AH=0E (teletype) per char (~20
iterations, ~230 steps each) -> epilogue vma 0x2AF-0x2C8 lret -> 019E:0x1364
at step 286275. The printed string (captured via INT 29) is
**"\r\nDivide overflow\r\n"**. SYSINIT main never runs after 280625:
0x70 IP>=0x1394 (partition scan) hit only at steps 230861-231705 (before
the kernel call); the COMMAND.COM exec sites 0x70:0x1689 / 0x70:0x182D
(string '\COMMAND.COM' at 0x70:0x1BAD) are never reached (0070:1689 hit
count = 0 over the whole boot).

### 8.4 The derailment: INT 0 (divide by zero) at step 280605

INT0 events: step 25139 at F000:D424 (the deliberate BIOS POST divide test
— benign) and **step 280605 at 019E:0x1BF6 (phys 0x35D6)**:
`mov cl,[0x374]; div cl` with CL=[0x374]=0, inside routine phys 0x35D2
(cluster->sector). Live caller chain (steps 280580-280605):
0x2EA1 dir search -> `call 0x328e` (les bp,[0x370] -> ES:BP=F2E2:5EC6) ->
0x2EAF `cmpb $8,[0x345]; jne 0x2eb9` (skips call 0x2fe3) -> `call 0x2f4a`
at 0x2EB9 -> 0x2F4A: AX=[0x121]<<5, `div bx` at 0x2F61 (BX=[es:bp+2]&0xE0,
this one succeeds) -> **`call 0x35d2` at phys 0x2F66** -> 0x35D2 `div cl`
-> INT 0.

[0x374] was zeroed at **step 279746** by the default-DPB path phys 0x2FE3
(`mov [0x374],al` with AL=([es:bp+0xB]-[es:bp+0x10])&0xFF), called from
**phys 0x31CE** (`push ds; call 0x2fe3`) in the path parser phys 0x30D7,
invoked by the INT21 AH=3D open '\CONFIG.SYS' from 9F7F:0x1CB (return
9F7F:0x17F1). At that call **ES:BP = 019E:019E** (ES=CS, BP=0x19E; a BP-watch
shows BP became 0x19E at step 279001 via a mov-cs-to-bp site) — pointing at
kernel string data at 019E:0x19E (dump `6C 6F 77 0D 0A 13 A8 01 18 01 00
00 24 …` = "low\r\n…", the tail of the "Divide overflow" message), so
[bp+0xB]=0x2400, [bp+0x10]=0x2C00, AL=0. The CDS/DPB pointer [SS:0x385]
reads 3E89:2601 and points at all-zero memory (dumped live) — the drive
CDS/DPB was never populated: the only device command ever dispatched through
the 0x70 stub is cmd 0 (INIT) — whole-boot histogram {0x00: 39}; Build BPB
(cmd 2) never runs, so the boot-sector BPB (SPC=2 at 0x7C00) never lands in
a DPB.

INT 0 handler = IVT[0] = 019E:0x2C79 (phys 0x4659): prints "\r\nDivide
overflow\r\n" through the CON device (the entire CS=0x70 activity of 8.3),
then phys 0x4643: `AX=0x4C00` (AH=4C exit), `jmp 0x2001` -> INT21 dispatcher
-> exit path -> final block -> iret to 05D1:0x100.

### 8.5 Boot-wide facts

Whole-boot INT21 AH histogram: {09, 0E, 25, 37, 3D, 48 x2, 50} — no AH=4B.
No INT13 AH=02 reads after step 234404 (last MSDOS.SYS chunk to 0x5B00);
COMMAND.COM (cluster 27 @ image offset 0x7C00) is never read.

### 8.6 Conclusion / next probe

F3g's zero 05D1:0x100 vector is a **symptom**. The real blocker: the first
DOS-level file access (AH=3D open '\CONFIG.SYS') divides by [0x374]=0
because the drive CDS/DPB was never initialized (no Build-BPB through the
0x70 device stub; the 0x2FE3 call got ES:BP=019E:019E instead of the CDS
pointer [SS:0x385]=3E89:2601->zeros), INT 0 diverts to the AH=4C exit path,
and the exit irets to the never-loaded COMMAND.COM entry 05D1:0x100.
Next probe: trace the device cmd-0 (INIT) dispatch through the 0x70 stub and
what the SFT driver header returns — i.e. why no valid DPB/CDS is produced.
No code changed this round; 192 tests OK (5 skipped).
