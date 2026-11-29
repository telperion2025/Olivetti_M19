# M5.1b2 step F3c — trace: why the device-list linker (phys 0x3FC1) never ran (2026-11-28)

Address convention: CS=019E maps to phys 0x19E0+IP, so "019E:3FC1" as a
*physical* address is segment IP 0x25E1. Below, phys addresses are used
(phys 0x3FC1 = the linker entry). All findings from full-boot probes with
per-step IP traces in CS=019E (steps 666957-676900), write watchers on
SS:0x103 (phys 0x1AE3), and live-image disassembly. No code changed.

## The linker and all its callers — verified never executed

The linker that populates the list head SS:0x103:

- phys 0x3FC1 "link node if absent": stores head at phys 0x3FD9
  (`mov %cx,%ss:0x103`)
- phys 0x401C "prepend node": stores head at phys 0x4026
  (`mov %di,%ss:0x103`)

Callers of linker A (phys 0x3FC1): phys 0x3DC1 and 0x3E03 (inside the
SFT-alloc routine at phys 0x3D9E, which itself is called from phys 0x3800
and 0x38B3), phys 0x3FB6 (thunk at phys 0x3FB3: `les si,[di]; call 0x3FC1`;
the thunk is called from phys 0x247A — the drive-init routine at phys
0x2455 — plus 0x3881, 0x3A4D, 0x3C7A), and phys 0x40EA (inside the
find/create-device routine at phys 0x4060, which walks SS:0x129 then
SS:0x103 at phys 0x4069/0x407E and calls the helper at phys 0x413D on a
miss).

Dynamic histogram of executed IPs in CS=019E over the whole window:
**zero executions** for every IP in 0x23BE-0x2721 (phys 0x3D9E-0x4101),
i.e. the SFT-allocator, both linkers, the thunk, and the find/create
routine (phys 0x4060) all never ran; nor did their callers
(IP 0x0A9A/0x1E20/0x1EA1/0x1ED3/0x206D/0x229A/0x2680).

The only writers of SS:0x103 (phys 0x1AE3) in the whole kernel are phys
0x1D66 (final relocation trampoline), 0x3FD9 and 0x4026 (the linkers).
None executed; the value in memory is the on-disk 0 (the MSDOS.SYS copy
at step 671828 wrote 0 there). So the list head is 0 at every read.

## The branch: driver loop goes straight to the banner, skipping the linker

Boot flow in MSDOS.SYS init (entry 019E:0000 -> jmp 019E:4061):

1. phys 0x5A9F-0x5AC6: char-device loop — `lds si,[si]; call 0x5C4E` (R2:
   builds a request header at SS:0x12D, calls the driver via phys 0x2D27
   -> lcalls at phys 0x2D33/0x2D3F into 0070:01xx) — 16 driver calls,
   each returning ES:BX = 019E:012D / 019E:0147. No linking happens here.
2. phys 0x5AB7-0x5B24: block-device loop — for each, DPB loop at
   phys 0x5AE5-0x5B20 calling phys 0x2773 (BPB parse), storing the device
   header at DPB+0x12 (phys 0x5B0D/0x5B11). No call to the drive-init
   routine phys 0x2455 on this path either.
3. phys 0x5ABC `je 0x5B26` (taken at step 672890, SI=0xFFFF) ->
   relocation/banner setup at phys 0x5B26: builds the SFT array
   (phys 0x5B4B-0x5B66), patches IVT[0] and IVT[0x30] to the new kernel
   segment (phys 0x5B91-0x5BA5), sets SS:0x18B (phys 0x5C04).
4. phys 0x5C0F `call 0x2587`, then phys 0x5C2B `call 0x2503` (step
   673012) — prints the banner at CS:0x5D5 =
   "\r\nMicrosoft MS-DOS version 2.11\r\nCopyright ..." (the M19GTK disk
   is MS-DOS **2.11**, not 3.20). The first char is CR -> the print
   routine (phys 0x2503, IP 0x0B23) takes the CON write path:
   call 0x4EDC (CR) -> phys 0x45A7 device request -> phys 0x35AB ->
   phys 0x57AE SFT lookup with ES=[SS:0x18B]=0x01C2 -> ... ->
   phys 0x47BA `call 0x4102` (step 676767): **the first read of SS:0x103**,
   still 0.
5. With head=0 the walk at phys 0x4102 lands at phys 0 (the IVT), and the
   helper at phys 0x413D does `les bp,[di+0xC]` at phys 0x4152 (step
   676788) reading IVT[3] = F000:FF23 -> BP=0xFF23, ES=F000. The routine
   at phys 0x366D then executes `lds si,ds:[bp+0x12]` at phys 0x367F ->
   reads F000:FF35 = ROM[0x3F35] = C4 E6 21 B0 -> far pointer B021:E6C4 ->
   lcall at phys 0x2D33 -> **B021:0000** (step 676855) -> crash at phys
   0xB8053 (op 0x65).

The relocation trampoline that would set SS:0x103 (phys 0x1D66) is only
reached via `jmp 0x1D20` at phys 0x5C4B — the tail of the phys 0x5B26
routine *after* the banner print. The print never returned (it diverged
into the device layer and crashed at B021 first), so phys 0x5C2E-0x5C4B
and 0x1D20 never executed.

## Conclusion

The linker never ran because all its callers live in the device
find/create/init path, and the boot's first use of the device list is the
CON write for the CR in the MS-DOS 2.11 banner (phys 0x5C2B, step 673012
-> walk at phys 0x4102, step 676767) — with SS:0x103 still 0, because
nothing had linked the first device yet. The B021 far call is the
downstream garbage-pointer chase (head=0 -> IVT[3]=F000:FF23 -> ROM bytes
at F000:FF35 read as B021:E6C4).

Open question for the fix step (F3d): on the executed path, who is
supposed to call the drive-init routine at phys 0x2455 (walk 0x4102 ->
SS:0x129/0x12B=FFFF -> call 0x3F8A -> link via thunk 0x3FB3) before the
banner print? It has no direct call site in the image (no `call 0x2455`
/ far-pointer reference), so it is entered indirectly (dispatch table) or
from a branch not taken in our run. Next: find the dispatch/branch that
reaches phys 0x2455, and check the branch condition values in our trace
(e.g. at phys 0x5ABC, 0x5AC6, and the INT-21h dispatch around phys
0x2BE2-0x2CCB) against what real hardware would produce.

## Tests

Docs-only step. Suite unchanged: `python3 -m unittest discover -s tests`
from m-19/ -> 116 tests, OK (5 skipped).
