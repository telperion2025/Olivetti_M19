#!/usr/bin/env python3
# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Report the estimated iAPX 86/88 instruction mix for a boot run.

The ledger is diagnostic: the PIT keeps the coarse `last_cycles` model, this
table only classifies/estimates the executed instructions. Run from m-19/:
    python3 tools/timing.py --steps 2000000
"""
import argparse
import base64
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from m19 import M19, imd              # noqa: E402
from m19.timing import Ledger         # noqa: E402


def read_b64(path):
    return base64.b64decode(Path(path).read_bytes())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", type=int, default=2_000_000)
    args = ap.parse_args()
    m = M19()
    m.install_roms(read_b64(ROOT / "roms" / "bios-27128.bin.b64"),
                   read_b64(ROOT / "roms" / "pcf3-2764.bin.b64"))
    m.install_floppy(imd.parse(
        read_b64(ROOT / "disks" / "M19GTK.IMD.b64")).to_raw_image())
    m.reset()
    m.cpu.enable_ledger(Ledger())
    for _ in range(args.steps):
        m.tick()
    led = m.cpu.ledger
    print(f"steps {led.steps:,}  estimated iAPX cycles {led.total_cycles:,}  "
          f"cycles/step {led.total_cycles / max(1, led.steps):.2f} [S]")
    print(f"{'op':>4} {'count':>10} {'cycles':>12}")
    for op, count, cycles in led.top(15):
        print(f"{op:02X}   {count:10,} {cycles:12,}")


if __name__ == "__main__":
    main()
