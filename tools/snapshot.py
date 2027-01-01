#!/usr/bin/env python3
# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Boot a program on the GTK disk and write its final video frame.

Example (from m-19/):
    python3 tools/snapshot.py --program P0MENU --out /tmp/p0menu.png

The GTK AUTOEXEC is hidden in memory so the tool can type a program at a
clean A> prompt. The image is written with `m19/frame.py` (PNG or PPM).
"""
import argparse
import base64
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from m19 import M19, imd                       # noqa: E402
from m19.display import text_screen            # noqa: E402
from m19.fat import hide_root_entry            # noqa: E402
from m19.frame import write_frame              # noqa: E402
from m19.live import typed_scancodes           # noqa: E402


def read_b64(path):
    return base64.b64decode(Path(path).read_bytes())


def run_to(m, marker, limit=12_000_000):
    for it in range(limit):
        m.tick()
        if it % 1000 == 0 and marker in text_screen(m):
            return True
    return False


def key(m, ch, spacing=3000):
    for code in typed_scancodes(ch, ch):
        m.kbd.enqueue([code], spacing=spacing)
        for _ in range(spacing + 1):
            m.tick()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--disk", default=str(ROOT / "disks" / "M19GTK.IMD.b64"))
    ap.add_argument("--program", default="P0MENU")
    ap.add_argument("--steps", type=int, default=3_000_000,
                    help="steps after the program starts (default: %(default)s)")
    ap.add_argument("--out", default="m19-snapshot.png")
    args = ap.parse_args()

    image = bytearray(imd.parse(read_b64(args.disk)).to_raw_image())
    hide_root_entry(image, "AUTOEXEC.BAT")
    m = M19()
    m.install_roms(read_b64(ROOT / "roms" / "bios-27128.bin.b64"),
                   read_b64(ROOT / "roms" / "pcf3-2764.bin.b64"))
    m.install_floppy(bytes(image))
    m.reset()

    for marker in ("Enter new date", "Enter new time"):
        if not run_to(m, marker):
            print(f"timeout waiting for {marker}", file=sys.stderr)
            return 2
        m.kbd.press(0x1C)
        for _ in range(3000):
            m.tick()
    if not run_to(m, "A>"):
        print("timeout waiting for A>", file=sys.stderr)
        return 2
    for ch in args.program:
        key(m, ch)
    m.kbd.press(0x1C)
    for _ in range(3000):
        m.tick()

    t0 = time.perf_counter()
    for _ in range(args.steps):
        m.tick()
    w, h = write_frame(m, args.out)
    print(f"{w}x{h} {m.video.resolution()[2]} -> {args.out} "
          f"({time.perf_counter() - t0:.1f}s after {args.program})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
