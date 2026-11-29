# M5.1b2 step F3g — the "Divide overflow": an 8-bit DEC CF bug (fixed 2026-11-29)

Status: **fixed.** The unaccelerated boot printed `Divide overflow` after the
DOS banner. Root cause: the emulator's **8-bit group-5 `DEC` clobbered CF**,
and real 8086 `INC`/`DEC` do not touch CF. DOS's `GETTHISDRV` relies on that:
its `DEC AL` left CF=1, the caller read CF as "bad drive", skipped `FATREAD`,
and the path parser ran with `THISDPB` unset → `CLUSFAC=0` → `DIV CL` → INT 0.

With the fix the full boot reaches the **MS-DOS 2.11 prompt** and runs
`AUTOEXEC.BAT` (`ECHO OFF / CLS / P0LOGO.EXE`, which switches the M19 into
640x400 mono).

## 1. Symptom (before the fix)

Full 8M-step boot, screen after the banner:

```
Divide overflow
```

Two INT 0s occurred:

| step | site | cause |
|---|---|---|
| 684,581 | `F000:D424` | POST "Interrupts" self-test: `MOV BH,9; DIV CH` with `CX=0` — **intentional** |
| 7,890,988 | `019E:1BF8` | kernel `MOV CL,[0374]; DIV CL` with `CL=0` — the fault |

After the second INT 0 the handler printed `Divide overflow`, terminated, and
execution fell into the `05D1` frontier (opcode 0x61 at `05D1:010F`).

## 2. The failing routine is `DirRead`

`MSDOS.SYS` from `disks/M19GTK.IMD.b64` is loaded at segment `019E` with a
**1:1 file-offset ↔ segment-offset mapping** (verified at 0x1603/0x192), so
source matching is exact.

- `019E:1BF2` = `DirRead` (DISK.ASM "DIRREAD -- READ A DIRECTORY SECTOR"):
  `MOV CL,[CLUSFAC]; DIV CL`.
- Globals: `CLUSFAC`=`0x0374`, `SECCLUSPOS`=`0x036B`, `CLUSNUM`=`0x0393`,
  `DIRSEC`=`0x0395`, `DIRSTART`=`0x0397`.
- `019E:1603` = `SETROOTSRCH` (DIR.ASM 455-470):
  `CLUSFAC = low byte (ES:[BP+0B] - ES:[BP+10])` =
  `dpb_first_sector - dpb_dir_sector`.

At the fault `ES:BP = 019E:019E`, `BP` still held the CS value set by
`019E:4199 MOV BP,CS`; `ES:[BP+0B]/[BP+10]` read the `"low\r\n"` tail of the
`Divide overflow` message, yielding `0xF800 & 0xFF = 0`.

## 3. The actual bug: `DEC AL` set CF

`GETTHISDRV` at `019E:1BDE` (DISK.ASM):

```
1BDE: CMP BYTE PTR [NUMIO],AL   ; CF=0 for drive A (NUMIO=2)
1BE3: JB  1BDD                  ; retc if NUMIO < AL
1BE5: DEC AL                    ; FE C8 — must NOT touch CF
1BE7: JNS 1BED
1BE9: MOV AL,[CURDRV]
1BED: MOV [THISDRV],AL
1BF1: RET
```

`GETTHISDRV` is called from `DEFPATH` at `019E:1740`; the caller tests the
carry flag at `1743: JB 16F6` (bad drive) and only then reaches the
`CALL FATREAD` at `1747`. In the emulator, `DEC AL` (opcode `FE C8`, 8-bit
group 5) routed through `_sub`, which set CF=1. `DEFPATH` therefore took the
"bad drive" branch, skipped `FATREAD` (0x222A), and `THISDPB` (`0x0370`) was
written **zero times** for the whole boot. `BP` stayed at `CS` and the path
parser divided by zero.

The 16-bit `INC/DEC` paths in `cpu8088.py` already saved/restored CF; the
8-bit `0xFE` path did not. That was the entire bug.

## 4. Fix and tests

- `m19/cpu8088.py` `_grp45` `0xFE`: save and restore CF around `_add`/`_sub`
  for `INC/DEC rm8` (matching the 16-bit paths and the x86 rule).
- `tests/test_cpu.py::test_inc_dec8_preserve_carry`: both directions
  (`STC; DEC AL` keeps CF=1; `CLC; INC AL` keeps CF=0).
- `tests/test_boot.py::TestDosPromptF3g`: full boot (the same probe
  fast-forwards) reaches `Command v. 2.11`, `A>ECHO OFF`, and contains no
  `Divide overflow`.
- `tests/test_f3g.py`: the fast kernel-routine harness (`SETROOTSRCH` with a
  valid DPB → `CLUSFAC=4`; `DirRead` divides cleanly; `BP=CS` repro).

## 5. Evidence from before the fix

A probe that forced `BP=0x4271`, `ES=019E` on entry to `SETROOTSRCH` removed
the divide and the run continued into segment `5474` — confirming the DPB
pointer was the *immediate* symptom, but that patch was masking the CPU bug,
not fixing it. After the real fix, no patch is needed.

## 6. Corrected earlier conclusions

- The F3d observation "FATREAD never runs / THISDPB never set" was true in
  the buggy run; this CF bug is why. With the fix `FATREAD` runs and sets
  `THISDPB`.
- The earlier segment-copy hypothesis was wrong: `3A17` was empty memory and
  `3A17`/`397C` on the stack were return IPs, not a second kernel copy. The
  call chain is all within `019E`: INT 21 AH=3D → `0x3972` (Access_path) →
  `0x16F7` (GetPath) → ROOTPATH → SETROOTSRCH.
- The initial stack transiently reaches low addresses during the trampoline;
  the DPB list was intact at the fault and the boot now completes, so this is
  not a blocker. Exact stack bounds are still worth checking [TBD].

## 7. Current frontier

The boot now reaches `A>` and AUTOEXEC runs `CLS` then `P0LOGO.EXE`. This
note originally recorded the video state as BDA mode 6 / `3DBh` bit0; the
later G1-G3 decode (`step-g1-notes.md`–`step-g3-notes.md`) established that
**3DBh bit1** selects 640x400 (mode `0x40`), while P0LOGO selects mode 6 /
640x200. `--frame out.png` writes the active mode (PPM/PNG via
`m19/frame.py`) and `--window` opens a live Tk view with keyboard input
(`m19/live.py`); shift injection and the performance pass were completed
later.
