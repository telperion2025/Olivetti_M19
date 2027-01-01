# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Tk window front end — live screen + keyboard for the M19.

The emulator stays headless; this module only turns the current frame into a
PNG (via `frame.write_frame`) and feeds Tk key events into the existing
`Keyboard` organ as PC/XT set-1 scancodes. It is intentionally optional: the
text runner and `--frame` keep working without tkinter.

The window shows the active surface at 1x (640x400 mono) or 2x for the
320x200 text/CGA surfaces. `typed_scancodes` sends uppercase letters and
shifted symbols as `shift-make, key, shift-break` so the BIOS sees the same
sequence a real 86-key keyboard produces; `scancodes` remains the make-only
mapping for callers that want raw keys. Extended keys (arrows, Home/End/...)
send the E0 prefix then the code, matching the set-1 convention.
"""

import os
import sys
import tempfile
import time

from .frame import write_frame

# PC/XT set-1 scancodes. Letters/digits/punctuation map to their unshifted
# key; typed_scancodes wraps shifted symbols with shift make/break.
SCANCODES = {
    "1": 0x02, "2": 0x03, "3": 0x04, "4": 0x05, "5": 0x06,
    "6": 0x07, "7": 0x08, "8": 0x09, "9": 0x0A, "0": 0x0B,
    "q": 0x10, "w": 0x11, "e": 0x12, "r": 0x13, "t": 0x14,
    "y": 0x15, "u": 0x16, "i": 0x17, "o": 0x18, "p": 0x19,
    "a": 0x1E, "s": 0x1F, "d": 0x20, "f": 0x21, "g": 0x22,
    "h": 0x23, "j": 0x24, "k": 0x25, "l": 0x26, "z": 0x2C,
    "x": 0x2D, "c": 0x2E, "v": 0x2F, "b": 0x30, "n": 0x31, "m": 0x32,
    "-": 0x0C, "=": 0x0D, "[": 0x1A, "]": 0x1B, ";": 0x27,
    "'": 0x28, "`": 0x29, "\\": 0x2B, ",": 0x33, ".": 0x34, "/": 0x35,
    " ": 0x39,
    "Return": 0x1C, "KP_Enter": 0x1C, "BackSpace": 0x0E,
    "Tab": 0x0F, "Escape": 0x01,
    "F1": 0x3B, "F2": 0x3C, "F3": 0x3D, "F4": 0x3E, "F5": 0x3F,
    "F6": 0x40, "F7": 0x41, "F8": 0x42, "F9": 0x43, "F10": 0x44,
    "Up": (0xE0, 0x48), "Down": (0xE0, 0x50),
    "Left": (0xE0, 0x4B), "Right": (0xE0, 0x4D),
    "Home": (0xE0, 0x47), "End": (0xE0, 0x4F),
    "Prior": (0xE0, 0x49), "Next": (0xE0, 0x51),
    "Insert": (0xE0, 0x52), "Delete": (0xE0, 0x53),
}

# Shifted symbol -> unshifted key (typed_scancodes wraps it with shift).
SHIFTED = {
    "!": "1", "@": "2", "#": "3", "$": "4", "%": "5",
    "^": "6", "&": "7", "*": "8", "(": "9", ")": "0",
    "_": "-", "+": "=", "{": "[", "}": "]", ":": ";",
    '"': "'", "~": "`", "|": "\\", "<": ",", ">": ".", "?": "/",
}

# Tk control characters -> set-1 scancode.
CONTROL = {"\r": 0x1C, "\n": 0x1C, "\x08": 0x0E, "\x1b": 0x01, "\t": 0x0F}


def scancodes(keysym, char=""):
    """Map a Tk key event to a set-1 make-code sequence (possibly empty)."""
    key = SCANCODES.get(keysym)
    if key is None and char:
        if char in SCANCODES:
            key = SCANCODES[char]
        elif char.lower() in SCANCODES:
            key = SCANCODES[char.lower()]
        elif char in SHIFTED:
            key = SCANCODES[SHIFTED[char]]
    if key is None:
        return []
    if isinstance(key, tuple):
        return list(key)
    return [key]


def typed_scancodes(keysym, char=""):
    """Map a key event to make codes, including shift make/break.

    Tk's `char` already reflects Shift and Caps Lock, so uppercase letters and
    shifted symbols get `0x2A <key> 0xAA`; no persistent shift state is sent.
    """
    base = None
    shift = False
    if char in CONTROL:
        base = CONTROL[char]
    elif char:
        if char in SHIFTED:
            base = SCANCODES[SHIFTED[char]]
            shift = True
        elif char.isalpha():
            base = SCANCODES.get(char.lower())
            shift = char.isupper()
        elif char in SCANCODES:
            base = SCANCODES[char]
        elif char.lower() in SCANCODES:
            base = SCANCODES[char.lower()]
    if base is None:
        base = SCANCODES.get(keysym)
    if base is None:
        return []
    codes = list(base) if isinstance(base, tuple) else [base]
    return [0x2A] + codes + [0xAA] if shift else codes


def run_window(machine, args):
    """Open the Tk window and step the machine until it is closed."""
    try:
        import tkinter as tk
    except ImportError:
        print("m19: tkinter is not available; use --frame or the text runner",
              file=sys.stderr)
        return 2

    tmp = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    tmp.close()
    frame_path = tmp.name
    try:
        root = tk.Tk()
    except tk.TclError as e:
        print(f"m19: cannot open a window ({e}); use --frame or the text runner",
              file=sys.stderr)
        os.unlink(frame_path)
        return 2
    root.title("Olivetti M19 — 8088")
    root.configure(bg="black")
    label = tk.Label(root, bg="black", borderwidth=0)
    label.pack()
    images = [None]
    next_render = [0.0]
    deadline = time.monotonic() + args.seconds if args.seconds else None
    stopped = [False]

    def render():
        w, h = write_frame(machine, frame_path)
        img = tk.PhotoImage(file=frame_path)
        scale = args.scale or (2 if w == 320 else 1)
        if scale > 1:
            img = img.zoom(scale)
        images[0] = img
        label.configure(image=img)
        root.title(f"Olivetti M19 — {w}x{h}")

    def on_key(event):
        machine.kbd.enqueue(typed_scancodes(event.keysym, event.char))

    def step():
        if stopped[0]:
            return
        try:
            for _ in range(2000):
                machine.tick()
        except Exception as e:      # surface a fault instead of a Tk traceback
            print(f"m19: emulator fault at CS:IP={machine.cpu.sreg['CS']:04X}:"
                  f"{machine.cpu.ip:04X}: {e}", file=sys.stderr)
            stopped[0] = True
            root.destroy()
            return
        now = time.monotonic()
        if now >= next_render[0]:
            render()
            next_render[0] = now + 1.0 / max(1.0, args.fps)
        if deadline is not None and now >= deadline:
            stopped[0] = True
            return
        if args.steps and machine.cpu.steps >= args.steps:
            stopped[0] = True
            return
        root.after(0, step)

    def close():
        stopped[0] = True
        root.destroy()

    root.bind("<KeyPress>", on_key)
    root.protocol("WM_DELETE_WINDOW", close)
    root.after(0, step)
    render()
    root.update_idletasks()
    root.lift()
    try:
        root.focus_force()
    except Exception:
        pass
    try:
        root.mainloop()
    finally:
        try:
            os.unlink(frame_path)
        except OSError:
            pass
    if args.frame:
        write_frame(machine, args.frame)
    return 0
