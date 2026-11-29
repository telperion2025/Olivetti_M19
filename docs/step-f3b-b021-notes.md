# M5.1b2 step F3b — the B021 "relocation" investigation (2026-11-28)

F3 ended at CS:IP = B021:0000 with execution falling off the end at
B021:7E43 = phys 0xB8053 (text buffer, opcode 0x65 -> UnimplementedOpcode).
Question: what is B021, and why is nothing loaded there?

Method: 13 probe passes (full boot with pwrite8-level write watchers over
0xA0000-0xC7FFF / 0xB0000-0xB7FFF / 0x70000-0xEFFFF / the 019E data area,
CS:IP ring buffers, per-step register traces around 019E:1C00-1CB0 and
019E:2700-2780, live code dumps disassembled with objdump). Step numbers
below count CPU steps (c.steps), so they differ from the F3 notes'
loop-iteration counts. No emulator code was changed.

## Finding 1 — the only block moves that actually happen

INT 13h load layout (all byte-verified in F3): boot sector -> 0x7C00,
root dir -> 0x0500, IO.SYS -> 0x0700-0x2700 (seg 0x70), FAT -> 0x6400,
MSDOS.SYS -> 0x2700-0x6B00 (seg 0x270).

Then 0070:1479 -> 01B8:0000 (a trampoline in IO.SYS at phys 0x1B80).
IO.SYS programs its parameter block at 01B8:0000 (phys 0x1B80) at
0070:120B-0x123E:

    +0x05 = 0x0270   (source segment: MSDOS.SYS)
    +0x09 = 0x019E   (dest = 0x70 + 0x12E paras, i.e. compact MSDOS.SYS
                      right after IO.SYS)
    +0x0B = 3, +0x0D = 0x70 (CS)
    +0x0F = INT 12h << 6 = 0xA000   (0070:1934-0x193A)

The trampoline copies 0x806 bytes to 0x9F7F0 (= 0xA000 - 0x81 paras, top
of 640 KB) and lret's to 9F7F:00B1, which does `rep movsw` of 0x5000 bytes
from 0270:0000 to 019E:0000 (phys 0x19E0-0x69E0) and lcall's 019E:0000
(MSDOS.SYS init, entry jmp at 019E:0000 -> 019E:4061).

INT 12h is always 640 here: the BIOS RAM test caps at DH=0xA0
(F000:D56E `cmp $0xa0,%dh; jb`), so 0x40:0x13 = 0x0280 (written at
F000:D59F). So "top of memory" for the OEM DOS is 0xA000 segments —
B021 never comes from INT 12h.

**Write-watch result: nothing ever writes to 0xB0000-0xB7FFF after POST.**
The only writes to that range in the whole boot are the POST blank-fill at
F000:D865 (ES=0xB000, `rep stos` 0x800 words of 0x0720 -> 0xB0000-0xB0FFF).
No string op with ES/DS=0xB021, and no general-purpose register ever
holds 0xB021 outside the BIOS. The only block copies after the last disk
read are the 2054-byte stub copy to 0x9F7F0 and the MSDOS.SYS copy to
0x19E0 (both accounted for above).

## Finding 2 — where the B021 pointer really comes from

MSDOS.SYS init runs a driver-init loop: 019E:1347-1353 far-calls each
driver's entries at 0070:019D, 0070:01AE, ... (16 calls; each returns
ES:BX = 019E:012D / 019E:0147 — device headers built at SS:0x12D).

Then 019E:2722 walks a structure list:

    019E:2722  lds di,[0x103]        ; list head at DS=019E:0x103
    ...        walk next ptrs at [di] until di==0xFFFF
    019E:413D  (helper) ... les bp,[di+0xC]   at 019E:2772

**The head at 019E:0x103 is 0** — phys 0x1AE3 is only ever written by the
MSDOS.SYS disk copy (which puts 0 there, MSDOS.SYS+0x103 = 0 on the image)
and the linker routines that would store it (019E:3FC1 builder, stores at
019E:3FD9 / 019E:4026 / 019E:386) never executed (execution counts: 0).
With head = 0000:0000 the walk lands at phys 0 = the IVT, and the helper
reads [di+0xC] = IVT[3]. The BIOS sets IVT[3]=IVT[4]=IVT[6]=IVT[7] =
F000:FF23 and IVT[5] = F000:FF54 (default stubs). So:

    019E:2772  les bp,[di+0xC]  -> BP=0xFF23, ES=0xF000

The routine at 019E:1C8D then does `pop ds` (pops the pushed ES = F000)
and at 019E:1C9F:

    3E C5 76 12   lds si, ds:[bp+0x12]   ; DS=F000, BP=0xFF23
                  -> reads F000:FF35 = phys 0xFFF35 = ROM[0x3F35]
                  = C4 E6 21 B0 -> SI=0xE6C4, DS=0xB021

Then 019E:1347 `mov ax,[si+6]` reads [B021:E6CA] = 0 (empty memory),
stores SS:[0x143]=0, SS:[0x145]=0xB021, and 019E:1353 `lcall ss:[0x143]`
jumps to **B021:0000**.

So the far pointer B021:E6C4 is ROM-resident data: F000:FF23 is a
0x26-byte block at EPROM offset 0x3F23 (followed by 0xCF padding, code
resumes at 0x3F50) whose +0x12 field is the far pointer B021:E6C4. Any ROM
mapping that covers the reset vector at FFFF0 reads the same bytes at
F000:FF35 on real hardware.

## Finding 3 — execution at B021:0000

B021:0000 = phys 0xB0210, inside the 32 KB graphics/video window at
B0000-B7FFF (POST cleared B0000-B0FFF with the 0x0720 blank pattern; the
text buffer is at B8000, cleared by F000:F1BD, written by F000:F442).
Execution runs through the `20 07` filler for 0x7E43 bytes until phys
0xB8053 (start of POST text in the text buffer) -> opcode 0x65 ->
UnimplementedOpcode.

## Conclusion

B021 is **not** a relocation target that a copy failed to fill. No code
path executed so far ever copies the kernel to 0xB0210 (no writes, no
string ops, no register ever holds 0xB021 outside the BIOS). The B021 far
call is a garbage pointer chase: the structure-list head at 019E:0x103 is
0 when the walk at 019E:2722 runs (the linker never ran), so the walk
falls into the IVT, picks up the BIOS default stub F000:FF23 from IVT[3],
and the routine at 019E:1C9F reads ROM bytes at F000:FF35 as the far
pointer B021:E6C4 -> far call into empty video RAM -> crash at the text
buffer edge (0xB8053, op 0x65).

## Open question for the fix step (F3c)

Why did the device-list linker (019E:3FC1, called from 019E:3DC1 / 0x3E03 /
0x3FB6 / 0x40EA) never run, leaving 019E:0x103 = 0? The driver-init loop
returned valid header pointers (ES:BX = 019E:012D / 019E:0147), so the
link step should have executed after each call. Next: trace the caller of
the walk at 019E:2722 and the branch between the driver loop (around
019E:1260-0x1400) and the linker — i.e. find the exact point where the
emulated run diverges from the path that would populate 019E:0x103.

## Tests

No code change in this step (investigation only). Suite unchanged:
`python3 -m unittest discover -s tests` from m-19/ -> 116 tests, 0 failures
(5 skipped).
