#!/usr/bin/env python3
# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Build disks/M19DOS320.b64 from the uploaded DOS 3.20 + GW-BASIC files.

Run from m-19/ (or anywhere): python3 tools/mkdos320.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from m19.dosdisk import build_dos320, write_b64  # noqa: E402


def main():
    image = build_dos320(ROOT)
    out = ROOT / "disks" / "M19DOS320.b64"
    write_b64(image, out)
    print(f"wrote {out} ({len(image)} bytes, {len(image) // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
