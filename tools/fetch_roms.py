#!/usr/bin/env python3
# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Fetch the Olivetti M19 ROMs (and optionally the GTK disk) into the repo.

The Olivetti BIOS and character-generator ROMs are copyrighted and are not
distributed with this repository. This script downloads them from the
Internet Archive item `olivetti-m19-bios`, checks their SHA-1 against the
values below, and writes them base64-encoded to the paths the emulator and
the tests expect:

    roms/bios-27128.bin.b64
    roms/pcf3-2764.bin.b64
    disks/M19GTK.IMD.b64        (only with --gtk or M19_GTK_URL)

These paths are git-ignored. Usage:

    python3 tools/fetch_roms.py                  # download the ROMs
    python3 tools/fetch_roms.py --from-dir DIR   # use local copies instead
    python3 tools/fetch_roms.py --gtk PATH_OR_URL  # also install the GTK disk

The GTK disk can also come from the M19_GTK_URL environment variable (CI
uses a repository variable of that name when one is set). Existing files with
the right checksum are left alone.
"""
import argparse
import base64
import hashlib
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "https://archive.org/download/olivetti-m19-bios/"

# name on archive.org -> (destination, size, sha1 published by archive.org)
ROMS = {
    "olivetti m19.BIN": (
        ROOT / "roms" / "bios-27128.bin.b64", 16384,
        "908681f8d56991b14dcdebbaae27181df50a6849"),
    "MBM2764-30 8514 107 AB PCF3.BIN": (
        ROOT / "roms" / "pcf3-2764.bin.b64", 8192,
        "dd76fcb1da849065eed41ba69ed8a04e10522a23"),
}

# "olivetti M19, Getting To Know The M19" ImageDisk dump (olivrea.de id 10739,
# archive.org item m19-gtk).
GTK = (ROOT / "disks" / "M19GTK.IMD.b64", 355731,
       "c83c2b6948e4de680a7ce7c3e8e6436351b86213")


def sha1(data):
    return hashlib.sha1(data).hexdigest()


def already_installed(dest, digest):
    if not dest.exists():
        return False
    try:
        return sha1(base64.b64decode(dest.read_bytes())) == digest
    except ValueError:
        return False


def read_source(src):
    if "://" in src:
        with urllib.request.urlopen(src, timeout=120) as r:
            return r.read()
    return Path(src).read_bytes()


def install(src, dest, size, digest):
    if already_installed(dest, digest):
        print(f"ok       {dest.relative_to(ROOT)} (already present)")
        return True
    try:
        data = read_source(src)
    except OSError as e:
        print(f"FAILED   {dest.relative_to(ROOT)}: {src}: {e}", file=sys.stderr)
        return False
    if len(data) != size or sha1(data) != digest:
        print(f"FAILED   {dest.relative_to(ROOT)}: {src} has the wrong checksum "
              f"({len(data)} bytes, sha1 {sha1(data)})", file=sys.stderr)
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(base64.encodebytes(data))
    print(f"fetched  {dest.relative_to(ROOT)}")
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--from-dir", metavar="DIR",
                    help="read the ROMs from DIR (archive.org file names) "
                         "instead of downloading them")
    ap.add_argument("--gtk", metavar="PATH_OR_URL",
                    default=os.environ.get("M19_GTK_URL") or None,
                    help="also install the Getting to Know disk (IMD) from "
                         "this file or URL (default: $M19_GTK_URL)")
    args = ap.parse_args(argv)

    ok = True
    for name, (dest, size, digest) in ROMS.items():
        if args.from_dir:
            src = str(Path(args.from_dir) / name)
        else:
            src = ARCHIVE + urllib.parse.quote(name)
        ok &= install(src, dest, size, digest)
    if args.gtk:
        ok &= install(args.gtk, *GTK)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
