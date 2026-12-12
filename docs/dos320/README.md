# M19 DOS 3.20 test image

`M19DOS320.b64` (in `disks/`) is a 360 KB bootable image built from the
uploaded period Olivetti OEM MS-DOS 3.20 set and GW-BASIC 3.16:

- `docs/Dos disk 1/IBMBIO.COM` (17,672 bytes; "Microsoft MS-DOS version 3.20
  Rev. 3.27 12/22/1986")
- `docs/Dos disk 1/IBMDOS.COM` (28,480)
- `docs/Dos disk 1/COMMAND.COM` (23,644)
- `docs/Dos disk 1/GWBASIC.EXE` (82,464; "GW-BASIC Rev. 3.16")
- `docs/Dos disk 1/PEROS.BAS` (267; period tokenized program)
- `docs/Dos disk 1/HIP HOP.BAS` (1,175; included as `HIPHOP.BAS` because
  DOS 8.3 needs a contiguous base name)
- `HELLO.BAS` (this folder)

The boot record is the Olivetti 360 KB record from `disks/M19GTK.IMD.b64`,
with its `IO.SYS` / `MSDOS.SYS` name literals patched to `IBMBIO.COM` /
`IBMDOS.COM` (same 11-byte field). The builder is `m19/dosdisk.py`; regenerate
with:

```bash
cd m-19
python3 tools/mkdos320.py
```

Boot it interactively:

```bash
python3 -m m19 --disk disks/M19DOS320.b64 --window --no-autoexec
# press Enter twice for date/time, then:
# GWBASIC HELLO
# RUN
```

GW-BASIC's line editor mishandles the BIOS shift path in the current
keyboard model [TBD], so the test loads `HELLO` on the DOS command line
(no quotes needed) and then uses `RUN`. Full shifted ASCII (for example
`ECHO "HI"`) works at the DOS prompt.

The image also carries the uploaded period programs: `GWBASIC PEROS` and
`GWBASIC HIPHOP` load them (both draw graphics; `HELLO` is the deterministic
test). `tools/disk.py` can list, extract, add, or remove files on this or any
other M19 FAT12 image.

The regression test in `tests/test_boot.py::TestDos320GWBASIC` boots the same
image, runs GW-BASIC, and asserts `HELLO FROM M19`. Neither the image nor
its DOS 3.20 source files are distributed with this repository: keep your own
copies in `docs/Dos disk 1/` (git-ignored) and build the image locally. The
DOS 3.20 tests skip when they are missing.
