#!/usr/bin/env python3
# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Build a Paku Paku demo diskette for the M19.

Paku Paku (Jason M. Knight, 2011) is a Pac-Man-style game for a 4.77 MHz
8088 that draws in the CGA "160x100" 16-colour tweaked text mode: 80x100
rows of two scanlines (6845 R6 = 100, R9 = 1), each cell a 0xDD half block
whose foreground and background are two pixels. That makes it a good
showcase for the M19's CGA-compatible video. The author released it with
its source to the public domain, asking only for credit.

The game files are not committed here; download Paku Paku 1.6 yourself
(https://deathshadow.com/pakuPaku) and point this tool at the zip or at the
unpacked folder. It needs a bootable M19 DOS image to copy them onto (by
default the rebuilt DOS 3.20 disk, see docs/dos320/README.md), adds
PAKU.EXE and its .DAT files, and writes an AUTOEXEC.BAT that starts the
game. The output goes to disks/M19PAKU.img (git-ignored):

    python3 tools/mkpaku.py --paku ~/Downloads/paku_1_6.zip
    python3 -m m19 --disk disks/M19PAKU.img --window

Press Enter on the title screen to play; arrow keys move, Esc quits.
"""
import argparse
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from disk import load                  # noqa: E402
from m19.disk import Disk, DiskError   # noqa: E402

DEFAULT_DOS = ROOT / "disks" / "M19DOS320.b64"
DEFAULT_OUT = ROOT / "disks" / "M19PAKU.img"
AUTOEXEC = b"PAKU\r\n"


def paku_files(source):
    """Return {NAME: bytes} for PAKU.EXE and the .DAT files next to it."""
    source = Path(source)
    files = {}
    if source.is_dir():
        exe = [p for p in source.rglob("*") if p.name.upper() == "PAKU.EXE"]
        if not exe:
            raise SystemExit(f"mkpaku: no PAKU.EXE under {source}")
        for p in exe[0].parent.iterdir():
            if p.is_file() and (p.name.upper() == "PAKU.EXE"
                                or p.suffix.upper() == ".DAT"):
                files[p.name.upper()] = p.read_bytes()
        return files
    with zipfile.ZipFile(source) as z:
        names = [n for n in z.namelist()
                 if n.replace("\\", "/").rsplit("/", 1)[-1].upper() == "PAKU.EXE"]
        if not names:
            raise SystemExit(f"mkpaku: no PAKU.EXE in {source}")
        folder = names[0][: -len("PAKU.EXE")]
        for n in z.namelist():
            if not n.startswith(folder) or n.endswith("/"):
                continue
            base = n[len(folder):]
            if "/" in base:
                continue
            if base.upper() == "PAKU.EXE" or base.upper().endswith(".DAT"):
                files[base.upper()] = z.read(n)
    return files


def build(dos_image, files):
    """Copy the game onto a copy of dos_image; returns the new raw image."""
    d = Disk(bytearray(dos_image))
    for name, data in sorted(files.items()):
        if d.find(name) is not None:
            d.remove(name)
        d.add(name, data)
    if d.find("AUTOEXEC.BAT") is not None:
        d.remove("AUTOEXEC.BAT")
    d.add("AUTOEXEC.BAT", AUTOEXEC)
    return bytes(d.image)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--paku", required=True,
                    help="Paku Paku zip or unpacked folder (holds PAKU.EXE)")
    ap.add_argument("--dos", default=str(DEFAULT_DOS),
                    help="bootable M19 DOS image (raw, .b64 or IMD; "
                         "default: disks/M19DOS320.b64)")
    ap.add_argument("--out", default=str(DEFAULT_OUT),
                    help="raw image to write (default: disks/M19PAKU.img)")
    args = ap.parse_args(argv)

    if not Path(args.dos).exists():
        print(f"mkpaku: DOS image not found: {args.dos} (see ASSETS.md)",
              file=sys.stderr)
        return 2
    files = paku_files(args.paku)
    image, _ = load(args.dos)
    try:
        out = build(image, files)
    except DiskError as e:
        print(f"mkpaku: {e}", file=sys.stderr)
        return 2
    Path(args.out).write_bytes(out)
    print(f"wrote {args.out}: {', '.join(sorted(files))} + AUTOEXEC.BAT")
    return 0


if __name__ == "__main__":
    sys.exit(main())
