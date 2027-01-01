# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Headless M19 runner: boot the real BIOS and dump the text screen.

From m-19/:

    python3 -m m19                    # full boot: POST + DOS prompt
    python3 -m m19 --watch            # live view while the boot runs
    python3 -m m19 --no-disk          # ROM POST only
    python3 -m m19 --steps 2000000    # quick partial POST
    python3 -m m19 --steps 12000000   # run AUTOEXEC (P0LOGO; graphics not drawn)
    python3 -m m19 --steps 12000000 --frame logo.png   # save the 640x400 frame
    python3 -m m19 --window           # live Tk window + keyboard
    python3 -m m19 --window --no-autoexec # clean A> prompt (Enter for date/time)
    python3 -m m19 --disk disks/M19DOS320.b64 --disk-b work.img \
        --save-disk-b work.img --window     # FORMAT B: and keep the result
    python3 -m m19 --bios other.bin --chargen pcf3.bin --disk other.imd

Artifacts may be raw binaries or base64-encoded `.b64` files (the repo's
convention); IMD disk images are decoded to raw sectors automatically.
Defaults resolve to the in-repo ROMs and the "Getting to know the M19"
diskette, so a bare `python3 -m m19` demonstrates the boot with no setup.

Screen output is CP437 text on stdout; the run summary goes to stderr.
Exit codes: 0 ok, 2 bad input/configuration, 3 emulator fault.
"""

import argparse
import base64
import binascii
import sys
import time
from pathlib import Path

from . import M19, imd
from .cpu8088 import UnimplementedOpcode
from .display import screen_description, text_screen
from .fat import hide_root_entry
from .frame import write_frame
from .live import run_window
from .rom import RomError

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_BIOS = ROOT / "roms" / "bios-27128.bin.b64"
DEFAULT_CHARGEN = ROOT / "roms" / "pcf3-2764.bin.b64"
DEFAULT_DISK = ROOT / "disks" / "M19GTK.IMD.b64"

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


def install_second_drive(m, path):
    """Insert `path` in drive B, or create a blank image when it is absent.

    A missing file is convenient for the FORMAT workflow: boot DOS, run
    `FORMAT B:`, then save the result with --save-disk-b.
    """
    drive = m.fdc.drives[1]
    if Path(path).exists():
        drive.insert(load_floppy(path))
    else:
        drive.insert(blank_floppy(drive))
        print(f"m19: drive B starts blank in memory ({path})",
              file=sys.stderr)


def save_disk(m, unit, path):
    """Write a drive's current raw image (base64/IMD are not re-encoded)."""
    drive = m.fdc.drives[unit]
    if drive.image is None:
        return
    Path(path).write_bytes(bytes(drive.image))
    print(f"[m19] drive {chr(ord('A') + unit)} image written to {path}",
          file=sys.stderr)


def save_disks(m, args):
    if args.save_disk:
        save_disk(m, 0, args.save_disk)
    if args.save_disk_b:
        save_disk(m, 1, args.save_disk_b)


def build_machine(args):
    m = M19()
    for path in (args.bios, args.chargen):
        if not Path(path).exists():
            raise FileNotFoundError(
                f"ROM image not found: {path} (the Olivetti ROMs are not "
                "distributed with this repo; run python3 tools/fetch_roms.py "
                "or see ASSETS.md)")
    bios, _ = read_artifact(args.bios)
    chargen, _ = read_artifact(args.chargen)
    m.install_roms(bios, chargen)
    if not args.no_disk:
        if not Path(args.disk).exists():
            raise FileNotFoundError(f"disk image not found: {args.disk}")
        img = load_floppy(args.disk)
        if args.no_autoexec:
            img = bytearray(img)
            if not hide_root_entry(img, "AUTOEXEC.BAT"):
                print("m19: warning: AUTOEXEC.BAT not found in the image",
                      file=sys.stderr)
            img = bytes(img)
        m.install_floppy(img)
    if args.disk_b:
        install_second_drive(m, args.disk_b)
    m.reset()
    return m


def run(m, args):
    """Run to the step/time cap. Returns (screen, seconds, stop reason)."""
    c = m.cpu
    start = time.monotonic()
    deadline = start + args.seconds if args.seconds else None
    idle = 0
    last_frame = None
    next_frame = start
    next_progress = 1_000_000
    clear = "\x1b[H\x1b[2J" if args.watch and sys.stdout.isatty() else ""
    reason = "step limit"

    while c.steps < args.steps:
        if deadline is not None and time.monotonic() >= deadline:
            reason = "time limit"
            break
        if m.tick():
            idle = 0
        else:
            idle += 1
            if idle > args.halt_idle:
                reason = "halt"
                break
        if args.watch:
            now = time.monotonic()
            if now >= next_frame:
                if m.video.resolution()[2] == "text":
                    frame = text_screen(m)
                    if frame != last_frame:
                        sys.stdout.write(clear + frame + "\n")
                        sys.stdout.flush()
                        last_frame = frame
                next_frame = now + args.interval
        elif c.steps >= next_progress:
            print(f"[m19] {c.steps:,} steps, CS:IP="
                  f"{c.sreg['CS']:04X}:{c.ip:04X}", file=sys.stderr,
                  flush=True)
            next_progress += 1_000_000

    return last_frame, time.monotonic() - start, reason


def parse_args(argv):
    p = argparse.ArgumentParser(
        prog="python3 -m m19",
        description="Boot the Olivetti M19 BIOS headlessly and print the "
                    "text screen.",
        epilog="The defaults are the in-repo artifacts: roms/bios-27128.bin.b64, "
               "roms/pcf3-2764.bin.b64 and disks/M19GTK.IMD.b64.",
        formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--bios", default=str(DEFAULT_BIOS),
                   help="16 KB 27128 BIOS dump (raw or .b64)")
    p.add_argument("--chargen", default=str(DEFAULT_CHARGEN),
                   help="8 KB 2764 character generator dump (raw or .b64)")
    p.add_argument("--disk", default=str(DEFAULT_DISK),
                   help="floppy image for drive A (IMD or raw, raw or .b64)")
    p.add_argument("--disk-b", metavar="PATH", default=None,
                   help="also put a disk in drive B; a missing PATH starts as "
                        "a blank unformatted 360 KB image (for FORMAT B:)")
    p.add_argument("--save-disk", metavar="PATH", default=None,
                   help="write drive A's current raw image on exit")
    p.add_argument("--save-disk-b", metavar="PATH", default=None,
                   help="write drive B's current raw image on exit")
    p.add_argument("--no-disk", action="store_true",
                   help="leave drive A empty (ROM POST only)")
    p.add_argument("--no-autoexec", action="store_true",
                   help="diagnostic: mark AUTOEXEC.BAT deleted in the in-memory "
                        "image (boot to a clean A> prompt)")
    p.add_argument("--steps", type=int, default=None,
                   help="stop after this many CPU instructions (default: "
                        "8000000 headless, ~10s on CPython to the DOS prompt; "
                        "unlimited with --window. Use 2000000 for a quick "
                        "partial POST, 12000000 to run AUTOEXEC/P0LOGO)")
    p.add_argument("--window", action="store_true",
                   help="open the Tk window (live framebuffer + keyboard); "
                        "requires tkinter")
    p.add_argument("--scale", type=int, default=0,
                   help="window zoom factor (default: 1 for 640x400, 2 for "
                        "320x200 surfaces)")
    p.add_argument("--fps", type=float, default=15.0,
                   help="window refresh rate (default: %(default)s)")
    p.add_argument("--seconds", type=float, default=None,
                   help="also stop after this many wall-clock seconds")
    p.add_argument("--halt-idle", type=int, default=200_000,
                   help="stop after this many idle slots in HLT (default: %(default)s)")
    p.add_argument("--frame", metavar="PATH", default=None,
                   help="also write the final frame as .png or .ppm (text modes "
                        "render through the chargen; 640x400 mono and CGA "
                        "graphics render as pixels)")
    p.add_argument("--watch", action="store_true",
                   help="print the screen as it changes (POST progress)")
    p.add_argument("--interval", type=float, default=0.5,
                   help="seconds between --watch frames (default: %(default)s)")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    m = None
    try:
        m = build_machine(args)
        if args.steps is None:
            args.steps = 0 if args.window else 8_000_000
        if args.window:
            rc = run_window(m, args)
            save_disks(m, args)
            return rc
        last_frame, elapsed, reason = run(m, args)
        save_disks(m, args)

        if args.frame:
            w, h = write_frame(m, args.frame)
            print(f"[m19] {w}x{h} frame written to {args.frame}",
                  file=sys.stderr)

        is_text = m.video.resolution()[2] == "text"
        if is_text:
            screen = text_screen(m)
            if not args.watch:
                if screen:
                    print(screen)
            elif screen != last_frame and screen:
                sys.stdout.write(screen + "\n")
                sys.stdout.flush()

        desc = screen_description(m)
        c = m.cpu
        rate = c.steps / elapsed / 1e6 if elapsed else 0.0
        print(f"[m19] {c.steps:,} steps in {elapsed:.1f}s ({rate:.2f} M instr/s), "
              f"CS:IP={c.sreg['CS']:04X}:{c.ip:04X}, screen {desc}, "
              f"stopped on {reason}", file=sys.stderr)
        if not is_text:
            print(f"[m19] {desc} graphics is active — this text front end does "
                  f"not render it.", file=sys.stderr)
        return 0
    except UnimplementedOpcode as e:
        c = m.cpu
        print(f"m19: emulator fault at CS:IP={c.sreg['CS']:04X}:{c.ip:04X}: {e}",
              file=sys.stderr)
        return 3
    except (OSError, ValueError, RomError, imd.IMDError) as e:
        print(f"m19: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
