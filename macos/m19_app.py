"""Entry point for the M19.app bundle built by macos/build_app.sh.

Double-clicking the app opens the live window on the default boot disk with
a 2x zoom. Any command-line arguments are passed straight to `python3 -m m19`,
so `M19.app/Contents/MacOS/M19 --disk other.img --window` works from a
terminal too.

A Finder-launched app has no visible stderr, so if the emulator exits with an
error its message is shown in a dialog instead of being lost.
"""

import io
import sys

from m19.__main__ import main

DEFAULT_ARGS = ["--window", "--scale", "2"]


class _Tee(io.TextIOBase):
    def __init__(self, stream):
        self.stream = stream
        self.buf = io.StringIO()

    def write(self, s):
        self.buf.write(s)
        if self.stream is not None:
            try:
                self.stream.write(s)
            except (OSError, ValueError):
                pass
        return len(s)

    def flush(self):
        if self.stream is not None:
            try:
                self.stream.flush()
            except (OSError, ValueError):
                pass


def _show_error(text):
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Olivetti M19", text)
        root.destroy()
    except Exception:
        pass


def run(argv):
    # Older macOS passes a -psn_X_Y process serial number on Finder launch.
    args = [a for a in argv if not a.startswith("-psn_")]
    if not args:
        args = list(DEFAULT_ARGS)
    tee = _Tee(sys.stderr)
    sys.stderr = tee
    try:
        rc = main(args)
    finally:
        sys.stderr = tee.stream
    if rc and "--window" in args:
        lines = [l for l in tee.buf.getvalue().splitlines()
                 if l.startswith("m19:")]
        _show_error("\n".join(lines) or f"The emulator stopped (exit code {rc}).")
    return rc


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
