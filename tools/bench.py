#!/usr/bin/env python3
# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Benchmark the M19 core: tight JMP loop and a real BIOS/disk boot.

Run from m-19/ or anywhere:
    python3 tools/bench.py
    pypy3 tools/bench.py       # the interpreter change is the big win
"""
import base64
import platform
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from m19 import M19, imd  # noqa: E402


def read_b64(path):
    return base64.b64decode(Path(path).read_bytes())


def mips(machine, steps):
    t0 = time.perf_counter()
    for _ in range(steps):
        machine.tick()
    dt = time.perf_counter() - t0
    return steps / dt / 1e6, dt


def loop_bench(steps=2_000_000):
    m = M19()
    m.load(0x0100, 0, bytes([0xEB, 0xFE]))     # JMP $
    return mips(m, steps)


def boot_bench(steps=2_000_000):
    m = M19()
    m.install_roms(read_b64(ROOT / "roms" / "bios-27128.bin.b64"),
                   read_b64(ROOT / "roms" / "pcf3-2764.bin.b64"))
    image = imd.parse(read_b64(ROOT / "disks" / "M19GTK.IMD.b64")) \
        .to_raw_image()
    m.install_floppy(image)
    m.reset()
    return mips(m, steps)


def main():
    print(f"{platform.python_implementation()} {platform.python_version()} "
          f"on {platform.machine()}")
    for name, fn in (("tight JMP loop", loop_bench),
                     ("BIOS + disk boot", boot_bench)):
        rate, dt = fn()
        print(f"{name:20s} {rate:5.2f} M instructions/s  ({dt:.2f}s)")
    if platform.python_implementation() == "CPython":
        print("PyPy is the cheapest interpreter-level speedup; "
              "a dispatch-table core is the next structural step.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
