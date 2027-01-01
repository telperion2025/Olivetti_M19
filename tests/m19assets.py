# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Locations of the copyrighted artifacts the tests can use when present.

The Olivetti ROMs and the Getting to Know disk are not distributed with the
repository (see ASSETS.md). Tests that need them skip when they are missing.
Fetch the ROMs with `python3 tools/fetch_roms.py`.
"""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BIOS_B64 = ROOT / "roms" / "bios-27128.bin.b64"
CHARGEN_B64 = ROOT / "roms" / "pcf3-2764.bin.b64"
GTK_B64 = ROOT / "disks" / "M19GTK.IMD.b64"

HAVE_ROMS = BIOS_B64.exists() and CHARGEN_B64.exists()
HAVE_GTK = GTK_B64.exists()

requires_roms = unittest.skipUnless(
    HAVE_ROMS, "Olivetti ROMs not present (run tools/fetch_roms.py)")
requires_gtk = unittest.skipUnless(
    HAVE_GTK, "M19GTK disk image not present (see ASSETS.md)")
requires_roms_and_gtk = unittest.skipUnless(
    HAVE_ROMS and HAVE_GTK,
    "Olivetti ROMs and M19GTK disk image not present (see ASSETS.md)")
