#!/usr/bin/env python3
# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Inspect/edit an M19 FAT12 image (list, extract, add, remove).

Examples (from m-19/):
    python3 tools/disk.py list disks/M19DOS320.b64
    python3 tools/disk.py extract disks/M19DOS320.b64 HELLO.BAS /tmp/h.bas
    python3 tools/disk.py add disks/M19DOS320.b64 notes.txt NOTES.TXT --out /tmp/new.b64
    python3 tools/disk.py remove disks/M19DOS320.b64 NOTES.TXT --out /tmp/new.b64

Images may be raw or base64 `.b64`; IMD containers are decoded for inspection
and must be written out with --out (the tool does not re-encode IMD).
"""
import argparse
import base64
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from m19 import imd                    # noqa: E402
from m19.disk import Disk, DiskError   # noqa: E402


def load(path):
    data = Path(path).read_bytes()
    enc = "raw"
    if str(path).lower().endswith(".b64"):
        data = base64.b64decode(data)
        enc = "b64"
    if data[:4] == b"IMD ":
        return imd.parse(data).to_raw_image(), "imd"
    return data, enc


def save(image, path, enc):
    p = Path(path)
    if str(p).lower().endswith(".b64"):
        p.write_bytes(base64.encodebytes(image))
    else:
        p.write_bytes(image)


def target_out(args, enc):
    if args.out:
        return args.out
    if enc == "imd":
        raise SystemExit("IMD input cannot be edited in place; use --out")
    return args.image


def cmd_list(args):
    image, _ = load(args.image)
    d = Disk(image)
    for e in d.entries():
        kind = "VOL" if e["attr"] & 0x08 else "   "
        print(f"{e['name']:12s} {e['size']:7d} {kind} attr={e['attr']:02X} "
              f"first={e['first']}")
    print(f"-- {d.free_clusters()} free clusters, "
          f"{len(d.entries())}/{d.root_entries} root entries")
    return 0


def cmd_extract(args):
    image, _ = load(args.image)
    Disk(image).extract(args.name, args.output)
    print(f"extracted {args.name} -> {args.output}")
    return 0


def cmd_add(args):
    image, enc = load(args.image)
    d = Disk(image)
    d.add_file(args.file, args.name)
    out = target_out(args, enc)
    save(d.image, out, enc)
    print(f"added {args.name or Path(args.file).name} -> {out}")
    return 0


def cmd_remove(args):
    image, enc = load(args.image)
    d = Disk(image)
    d.remove(args.name)
    out = target_out(args, enc)
    save(d.image, out, enc)
    print(f"removed {args.name} -> {out}")
    return 0


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list")
    p.add_argument("image")
    p.set_defaults(fn=cmd_list)
    p = sub.add_parser("extract")
    p.add_argument("image")
    p.add_argument("name")
    p.add_argument("output")
    p.set_defaults(fn=cmd_extract)
    p = sub.add_parser("add")
    p.add_argument("image")
    p.add_argument("file")
    p.add_argument("name", nargs="?")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_add)
    p = sub.add_parser("remove")
    p.add_argument("image")
    p.add_argument("name")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_remove)
    args = ap.parse_args()
    try:
        return args.fn(args)
    except DiskError as e:
        print(f"disk: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
