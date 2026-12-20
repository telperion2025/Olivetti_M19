"""Disk and ROM artifact loading shared by the CLI and the window.

Artifacts may be raw binaries or base64-encoded `.b64` files (the repo's
convention); IMD disk images are decoded to raw sectors automatically.
"""

import base64
import binascii
from pathlib import Path

from . import imd

B64_ALPHABET = set(b"ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                   b"abcdefghijklmnopqrstuvwxyz0123456789+/=")


def read_artifact(path):
    """Read a raw or base64-encoded artifact. Returns (bytes, encoding)."""
    data = Path(path).read_bytes()
    stripped = b"".join(data.split())
    if stripped and len(stripped) % 4 == 0 and set(stripped) <= B64_ALPHABET:
        try:
            return base64.b64decode(stripped, validate=True), "base64"
        except binascii.Error:
            pass
    return data, "raw"


def load_floppy(path):
    """A disk image as raw sectors (IMD decoded, raw passed through)."""
    data, _ = read_artifact(path)
    if data[:4] == b"IMD ":
        return imd.parse(data).to_raw_image()
    return data


def blank_floppy(drive):
    """An unformatted in-memory image matching the drive geometry [S]."""
    size = (drive.cylinders * drive.heads * drive.sectors
            * drive.sector_size)
    return bytes([0xF6]) * size
