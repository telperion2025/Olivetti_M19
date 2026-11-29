# M5.1b2 step F3e — the banner CON write does NOT fail; the crash is the terminate epilogue (2026-11-28)

Question from F3d: why doesn't the DOS 2.11 banner CON write cleanly fail
or reach find/create (phys 0x4060)? Concretely: is SS:0x18B=0x01C2 (written
at phys 0x5C04) consistent with the SFT built at 019E:0x4330?
Method: whole-boot probes with per-IP event logging around the banner print
(phys 0x5C2B), get-SFT (phys 0x35AB/0x57AE/0x57C2/0x5783), the CON-out
(phys 0x24C3), the epilogue (phys 0x45F7-0x4633), the terminate walk
(phys 0x4775/0x47BA/0x4102), and a whole-boot INT 21h counter. Phys
addresses; CS=019E means phys = 0x19E0 + IP. No code changed.

## 1. SS:0x18B = 0x01C2 is CORRECT — it is the DOS data segment

phys 0x5BF1-0x5C04:
```
push cs; pop ds            ; DS = CS = 019E
push cs; pop es            ; ES = CS
mov ax,0x22A; add ax,0xF; shr ax,4   ; AX = 0x23 paragraphs
mov di,ds; add ax,di; inc di         ; DI = 019E + 0x23 + 1 = 0x01C2
mov [0x18B],di                       ; SS:0x18B = 0x01C2 = DOS data segment
```
call 0x2587 (phys 0x5C0F) then builds the DOS data area at segment 0x01C2
(copies IVT[0x22..0x27] to 0x1C2:0x0A, stores [0xE3] at 0x1C2:0x02), and
phys 0x5C14-0x5C20 initializes the **SFT handle->entry pointer array at
0x1C2:0x18-0x2B**: word 0 at 0x18, byte 0 at 0x1A, then 0x11 bytes of 0xFF
(0x1B-0x2B = free). get-SFT (phys 0x57C2) does `ES=[SS:0x18B]; DI=BX+0x18`,
so handle 1 reads [0x1C2:0x19] = 0 (index 0, valid). The SFT entries
themselves are the chain built at 019E:0x4330 (phys 0x5B4B-0x5B66, stride
0x5E) — the chain head is [SS:0xF4]:[SS:0xF6] = 0x0007:019E (on-disk image
value at offset 0xF4, segment set to CS at phys 0x5C24). F3d's hypothesis
("SFT read from an empty area at 0x1C2:0x18") is disproven: the area was
initialized and the walk works.

## 2. The banner CON write SUCCEEDS (via INT 29h)

Per banner char (probe steps 213533-215666, chars 0x0D,0x0A,'&','C'...):
phys 0x24C3 (CON out) -> `BX=1; call 0x35AB` -> get-SFT OK (CF=0) ->
SI = 019E:0x0010 -> `testb $0x80,[SI+0x18]` = 0xC3 -> device ->
`lds si,[si+0x19]` -> `testb $0x10,[si+4]` set -> **INT 29h** -> clc.
So every banner character is written through the real device path; the
write does not fail and never needs find/create (phys 0x4060).

## 3. The actual crash trigger: the output epilogue re-enters INT 21 with AH=0

Whole-boot INT 21h counter: **zero `int 0x21` instructions** (the phys
0x2001 entry at step 215922 is reached by a near `jmp 0x2001`, not an
int). After the banner's last char the trace goes:

```
215882 phys 0x24E6 clc            ; CON out done
215885-88 0x4F00-0x4F08          ; pop si/ds; testb $0xff,ss:0xda; je -> taken
215889 phys 0x4ED9 ret            ; returns into phys 0x45F7 (IP 0x2C17)
215890-909 phys 0x45F7-0x4609    ; push ss/pop ds; cmpb $0,[ss:0x126] (=0) -> je 0x4603
                                    ; cli; sp=[0x365]; ss=[0x367]; call 0x20F4 (reg restore)
215913 phys 0x4620 int 0x23       ; IVT[0x23]=019E:0631 = bare IRET (phys 0x2011)
215915-921 phys 0x4622-0x4633    ; mov [0x367],ax (=0); cmp [0x3ca],sp (equal) ->
215922 phys 0x2001 (jmp, AX=0)   ; -> AH=0 tail phys 0x2343 -> 0x236A -> 0x4775 terminate
216031 phys 0x47BA -> 0x4102     ; close-all walk with [SS:0x103]=0 -> 0 -> IVT ->
216119 CS=B021:0000              ; crash (op 0x65 at phys 0xB8053)
```

So F3e's answer: **the CON write is fine; the boot dies because the output
epilogue at phys 0x45F7-0x4633 falls into `int 23` + `jmp 0x2001` with
AX=0** (the AX=0 comes from call 0x20F4 restoring a never-saved reg area,
since 0x2BF4 was entered by a plain call, not `int 21`), which runs the
terminate path 0x4775 -> walk [SS:0x103]. [SS:0x103] is still 0 because its
writers (relocation trampoline phys 0x1D66, linker phys 0x3FD9/0x4026) never
executed — the trampoline at phys 0x1D20 is only reachable via `jmp 0x1D20`
at phys 0x5C4B, which is AFTER the banner print and is never reached
(verified: phys 0x5C4B/0x1D20 = 0 executions in the whole boot).

## 4. Open question for F3f

Why does the banner print path (phys 0x5C2B `call 0x2503` -> per-char
0x4EDC -> 0x24C3 -> 0x24EE/0x2BF4) end in the 0x45F7 epilogue instead of
returning to phys 0x5C2E? Candidates: the `testb $0xff,ss:0xda; je 0x4ED9`
branch at phys 0x4F02 (what sets SS:0xDA), and the reg-restore via
call 0x20F4 yielding AX=0 at phys 0x4633. On real hardware this path must
return to 0x5C2E and proceed to the relocation at 0x5C4B.

## Tests

Docs-only step. Suite unchanged: `python3 -m unittest discover -s tests`
from m-19/ -> 122 tests, OK (5 skipped).
