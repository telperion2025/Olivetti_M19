"""Tk window front end — live screen, keyboard, menus and disks for the M19.

The emulator stays headless; this module turns the current frame into a Tk
image (via `frame.render_frame`) and feeds Tk key events into the existing
`Keyboard` organ as PC/XT set-1 scancodes. It is intentionally optional: the
text runner and `--frame` keep working without tkinter.

The window adds the things a person expects from an emulator window:

- a menu bar to insert, eject and save floppy disks, take screenshots, paste
  text, pause, reset, send Ctrl+Alt+Del / Ctrl+Break, and change the zoom;
- a status bar with the run state, speed, video mode and each drive's disk
  (with a dot while its motor runs and `*` when it has unsaved changes);
- aspect-correct scaling: every surface is shown at the 640x400 shape of the
  M19 monitor, so 640x200 modes are doubled vertically and 320x200 modes in
  both directions, then zoomed to fit the screen;
- a prompt before closing, ejecting or replacing a disk with unsaved changes.

Host-only keys never reach the M19: F11 (full screen) and F12 (pause), which
the 86-key M19 keyboard does not have. Every other key goes to the emulator,
including F10 and Alt+letter, so the menus are mouse-driven.

`typed_scancodes` sends uppercase letters and shifted symbols as
`shift-make, key, shift-break` (and Ctrl/Alt combinations the same way with
their own make/break codes) so the BIOS sees the sequence a real keyboard
produces; `scancodes` remains the make-only mapping for callers that want raw
keys. Extended keys (arrows, Home/End/...) send the E0 prefix then the code,
matching the set-1 convention.
"""

import sys
import time
from pathlib import Path

from .display import screen_description
from .frame import png_bytes, ppm_bytes, render_frame
from .media import blank_floppy, load_floppy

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


# Modifier make/break codes [C set 1].
SHIFT = (0x2A, 0xAA)
CTRL = (0x1D, 0x9D)
ALT = (0x38, 0xB8)

# Fixed key sequences for the Machine menu.
CTRL_ALT_DEL = [0x1D, 0x38, 0x53, 0xD3, 0xB8, 0x9D]
CTRL_BREAK = [0x1D, 0x46, 0xC6, 0x9D]       # Ctrl + Scroll Lock on the XT


def typed_scancodes(keysym, char="", ctrl=False, alt=False):
    """Map a key event to make codes, including modifier make/break.

    Tk's `char` already reflects Shift and Caps Lock, so uppercase letters and
    shifted symbols get `0x2A <key> 0xAA`; no persistent shift state is sent.
    With `ctrl`/`alt` the key is looked up by keysym (Tk turns Ctrl+C into
    the control character 0x03) and wrapped in Ctrl/Alt make/break.
    """
    if ctrl or alt:
        name = keysym.lower() if len(keysym) == 1 else keysym
        base = SCANCODES.get(name)
        if base is None and char and char.lower() in SCANCODES:
            base = SCANCODES[char.lower()]
        if base is None:
            return []
        codes = list(base) if isinstance(base, tuple) else [base]
        if alt:
            codes = [ALT[0]] + codes + [ALT[1]]
        if ctrl:
            codes = [CTRL[0]] + codes + [CTRL[1]]
        return codes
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
    return [SHIFT[0]] + codes + [SHIFT[1]] if shift else codes


def text_scancodes(text):
    """Scancodes that type `text` (for Paste). Unknown characters are skipped.

    Returns one list per typed character so the caller can feed them at the
    pace the guest reads its keyboard buffer.
    """
    out = []
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    for ch in text:
        if ch == "\n":
            out.append([0x1C])
            continue
        if ch == "\t":
            out.append([0x0F])
            continue
        codes = typed_scancodes(ch, ch)
        if codes:
            out.append(codes)
    return out


def display_factors(width, height, zoom):
    """Integer (x, y) zoom that shows a surface at the 640x400 shape × zoom.

    The M19 monitor is 640x400; 640x200 modes are line-doubled and 320x200
    modes pixel-doubled, so every mode keeps the monitor's aspect ratio.
    """
    fx = max(1, 640 // max(1, width))
    fy = max(1, 400 // max(1, height))
    return fx * zoom, fy * zoom


def fit_zoom(screen_w, screen_h, limit=3):
    """The largest whole zoom (1..limit) whose 640x400 window fits the screen.

    Leaves room for the menu bar, status bar and window decorations.
    """
    zoom = 1
    for z in range(2, limit + 1):
        if 640 * z <= screen_w * 0.92 and 400 * z + 120 <= screen_h * 0.92:
            zoom = z
    return zoom


# BIOS keyboard buffer pointers in the BDA [C PC/XT BIOS]: head 0x41A, tail
# 0x41C, a 16-word ring at 0x41E-0x43D. Paste waits while it holds keys.
BDA_KBD_HEAD = 0x41A
BDA_KBD_TAIL = 0x41C


def bios_keys_waiting(machine):
    mem = machine.mem
    head = mem.pread8(BDA_KBD_HEAD) | mem.pread8(BDA_KBD_HEAD + 1) << 8
    tail = mem.pread8(BDA_KBD_TAIL) | mem.pread8(BDA_KBD_TAIL + 1) << 8
    return ((tail - head) % 32) // 2


def screen_signature(machine):
    """Everything a frame depends on: video RAM at B8000 plus the registers.

    The window skips the (pure Python, comparatively slow) frame render while
    this is unchanged, which leaves more time for emulation.
    """
    v = machine.video
    regs = bytes([v.mode, v.color, v.ctrl_3db, v.bank_3dd, v.mode2_3de]
                 + [r & 0xFF for r in v.crtc])
    return regs + bytes(machine.mem.m[0xB8000:0xC0000])


class DriveSlot:
    """What the window knows about one drive: the disk's name and origin.

    `baseline` is the image as inserted (or last saved); the disk has unsaved
    changes when the drive's image differs from it. `save_path` is where the
    disk is written automatically on close (from --save-disk/--save-disk-b).
    """

    def __init__(self, unit, name=None, path=None, save_path=None):
        self.unit = unit
        self.name = name
        self.path = path
        self.save_path = save_path
        self.baseline = None

    @property
    def letter(self):
        return "AB"[self.unit]

    def mark_clean(self, drive):
        self.baseline = bytes(drive.image) if drive.image is not None else None

    def is_dirty(self, drive):
        if drive.image is None or self.save_path:
            return False
        return self.baseline is None or drive.image != self.baseline

    def default_save_name(self):
        """A raw image name next to the source (.b64/.IMD are not rewritten)."""
        if self.path:
            p = Path(self.path)
            stem = p.name
            for suffix in (".b64", ".IMD", ".imd", ".img", ".IMG"):
                if stem.endswith(suffix):
                    stem = stem[:-len(suffix)]
            if p.suffix.lower() == ".img" and p.exists():
                return str(p)
            return str(p.with_name(stem + ".img"))
        return f"drive-{self.letter.lower()}.img"


DISK_TYPES = [("Floppy images", "*.img *.ima *.imd *.IMD *.b64 *.dsk"),
              ("All files", "*")]

KEY_HELP = """\
Typing
  Your keyboard is the M19 keyboard. Letters, digits, punctuation,
  Enter, Space, Backspace, Tab, Esc, arrows, Home/End, PgUp/PgDn,
  Insert/Delete and F1-F10 are sent to the emulator.
  Shift, Ctrl and Alt combinations work (for example Ctrl+C).

Host keys (not sent to the M19)
  F11      Full screen on/off
  F12      Pause / resume

Menus
  Because F10 and Alt+letter belong to the M19, use the mouse for the
  menu bar. Edit > Paste types the clipboard into the emulator, which
  is handy for GW-BASIC listings.

  Machine > Ctrl+Break interrupts a running BASIC program or batch file.
  Machine > Ctrl+Alt+Del is a warm boot; Machine > Reset is a cold boot
  that keeps the disks in the drives.
"""

ABOUT = """\
Olivetti M19 emulator

An 8088 PC emulator for the 1986 Olivetti M19, written in pure Python.
It runs the real M19 BIOS, MS-DOS 2.11/3.20 and GW-BASIC.

Speed: a real M19 runs about 0.5 million instructions a second; this
emulator's speed is shown in the status bar.
"""


class M19Window:
    """The Tk window: screen, menus, status bar, and the run loop."""

    SLICE = 0.03            # seconds of emulation between Tk event checks

    def __init__(self, tk, machine, args, new_machine=None):
        self.tk = tk
        from tkinter import filedialog, messagebox
        self.filedialog = filedialog
        self.messagebox = messagebox
        self.m = machine
        self.args = args
        self.new_machine = new_machine
        self.paused = False
        self.stopped = False
        self.fault = None
        self.fullscreen = False
        self.paste_queue = []
        self._after_id = None
        self.image = None
        self.signature = None
        self.frame_size = (0, 0)
        self.deadline = (time.monotonic() + args.seconds
                         if getattr(args, "seconds", None) else None)
        self.rate_mark = (time.monotonic(), machine.cpu.steps)
        self.rate = 0.0
        self.next_render = 0.0
        self.next_status = 0.0

        no_disk = getattr(args, "no_disk", False)
        disk_a = getattr(args, "disk", None)
        disk_b = getattr(args, "disk_b", None)
        self.slots = [
            DriveSlot(0, None if no_disk or not disk_a else Path(disk_a).name,
                      None if no_disk else disk_a,
                      getattr(args, "save_disk", None)),
            DriveSlot(1, None, disk_b, getattr(args, "save_disk_b", None)),
        ]
        if disk_b:
            self.slots[1].name = (Path(disk_b).name if Path(disk_b).exists()
                                  else f"{Path(disk_b).name} (new, blank)")
            if not Path(disk_b).exists():
                self.slots[1].path = None
        for slot in self.slots:
            slot.mark_clean(self.drive(slot.unit))

        self.root = root = tk.Tk()
        root.title("Olivetti M19")
        root.configure(bg="black")
        root.minsize(320, 240)
        self.zoom = tk.IntVar(value=args.scale or fit_zoom(
            root.winfo_screenwidth(), root.winfo_screenheight()))
        self.show_status = tk.BooleanVar(value=True)
        self.pause_var = tk.BooleanVar(value=False)
        self._build_menu()
        self.screen = tk.Label(root, bg="black", borderwidth=0,
                               highlightthickness=0)
        self.screen.pack(side="top", expand=True, fill="both")
        self._build_status()

        for seq in ("<KeyPress>",):
            root.bind(seq, self.on_key)
        root.bind("<F11>", lambda e: (self.toggle_fullscreen(), "break")[1])
        root.bind("<F12>", lambda e: (self.toggle_pause(), "break")[1])
        root.bind("<Escape>", self.on_escape)
        root.protocol("WM_DELETE_WINDOW", self.quit)

    # ---- construction ----
    def _build_menu(self):
        tk = self.tk
        root = self.root
        bar = tk.Menu(root)

        file_menu = tk.Menu(bar, tearoff=0)
        for slot in (0, 1):
            letter = "AB"[slot]
            file_menu.add_command(label=f"Insert Disk in {letter}:…",
                                  command=lambda u=slot: self.insert_disk(u))
        file_menu.add_command(label="Insert Blank Disk in B:",
                              command=lambda: self.insert_blank(1))
        file_menu.add_separator()
        for slot in (0, 1):
            letter = "AB"[slot]
            file_menu.add_command(label=f"Save Disk {letter}: As…",
                                  command=lambda u=slot: self.save_disk_as(u))
        file_menu.add_separator()
        for slot in (0, 1):
            letter = "AB"[slot]
            file_menu.add_command(label=f"Eject Disk {letter}:",
                                  command=lambda u=slot: self.eject(u))
        file_menu.add_separator()
        file_menu.add_command(label="Save Screenshot…",
                              command=self.save_screenshot)
        file_menu.add_separator()
        file_menu.add_command(label="Quit", command=self.quit)
        bar.add_cascade(label="File", menu=file_menu)

        edit_menu = tk.Menu(bar, tearoff=0)
        edit_menu.add_command(label="Paste Text", command=self.paste)
        edit_menu.add_command(label="Copy Screen Text",
                              command=self.copy_screen)
        bar.add_cascade(label="Edit", menu=edit_menu)

        mach = tk.Menu(bar, tearoff=0)
        mach.add_checkbutton(label="Pause", accelerator="F12",
                             variable=self.pause_var,
                             command=lambda: self.set_paused(
                                 self.pause_var.get()))
        mach.add_command(label="Reset (Cold Boot)", command=self.reset)
        mach.add_separator()
        mach.add_command(label="Send Ctrl+Alt+Del",
                         command=lambda: self.send(CTRL_ALT_DEL))
        mach.add_command(label="Send Ctrl+Break",
                         command=lambda: self.send(CTRL_BREAK))
        bar.add_cascade(label="Machine", menu=mach)

        view = tk.Menu(bar, tearoff=0)
        for z in (1, 2, 3, 4):
            view.add_radiobutton(label=f"Zoom {z}× ({640 * z}×{400 * z})",
                                 variable=self.zoom, value=z,
                                 command=self.on_zoom)
        view.add_separator()
        view.add_command(label="Full Screen", accelerator="F11",
                         command=self.toggle_fullscreen)
        view.add_checkbutton(label="Status Bar", variable=self.show_status,
                             command=self.on_status_toggle)
        bar.add_cascade(label="View", menu=view)

        help_menu = tk.Menu(bar, tearoff=0)
        help_menu.add_command(label="Keyboard and Controls",
                              command=lambda: self.messagebox.showinfo(
                                  "Keyboard and controls", KEY_HELP,
                                  parent=self.root))
        help_menu.add_command(label="About", command=lambda:
                              self.messagebox.showinfo(
                                  "About", ABOUT, parent=self.root))
        bar.add_cascade(label="Help", menu=help_menu)
        self.root.configure(menu=bar)
        self.menubar = bar

    def _build_status(self):
        tk = self.tk
        self.status = tk.Frame(self.root, bg="#202020")
        self.status.pack(side="bottom", fill="x")
        style = dict(bg="#202020", fg="#d0d0d0", padx=8, pady=3,
                     font=("TkDefaultFont", 10))
        self.st_state = tk.Label(self.status, anchor="w", width=10, **style)
        self.st_state.pack(side="left")
        self.st_speed = tk.Label(self.status, anchor="w", width=16, **style)
        self.st_speed.pack(side="left")
        self.st_mode = tk.Label(self.status, anchor="w", width=14, **style)
        self.st_mode.pack(side="left")
        self.st_drives = [tk.Label(self.status, anchor="w", **style)
                          for _ in range(2)]
        for lbl in self.st_drives:
            lbl.pack(side="left")
        self.st_hint = tk.Label(self.status, anchor="e",
                                text="F12 pause · F11 full screen",
                                **dict(style, fg="#808080"))
        self.st_hint.pack(side="right")

    # ---- helpers ----
    def drive(self, unit):
        return self.m.fdc.drives[unit]

    def send(self, codes):
        if not self.stopped:
            self.m.kbd.enqueue(list(codes))
        self.root.focus_force()

    def alt_mask(self):
        system = self.root.tk.call("tk", "windowingsystem")
        return {"aqua": 0x10, "win32": 0x20000}.get(system, 0x08)

    # ---- keyboard ----
    def on_key(self, event):
        if event.keysym in ("F11", "F12"):
            return "break"
        ctrl = bool(event.state & 0x04)
        alt = bool(event.state & self.alt_mask())
        if event.keysym == "Pause":
            if ctrl:
                self.send(CTRL_BREAK)
            else:
                self.toggle_pause()
            return "break"
        if not self.paused and not self.stopped:
            codes = typed_scancodes(event.keysym, event.char, ctrl, alt)
            if codes:
                self.m.kbd.enqueue(codes)
        return "break"          # keep F10/Alt from opening the host menu

    def on_escape(self, event):
        if self.fullscreen:
            self.toggle_fullscreen()
            return "break"
        return self.on_key(event)

    def paste(self):
        try:
            text = self.root.clipboard_get()
        except self.tk.TclError:
            return
        self.paste_queue.extend(text_scancodes(text))
        self.root.focus_force()

    def _feed_paste(self):
        """Type one pasted character when the guest has caught up."""
        if (self.paste_queue and not self.m.kbd.key_queue
                and bios_keys_waiting(self.m) == 0):
            self.m.kbd.enqueue(self.paste_queue.pop(0))

    def copy_screen(self):
        from .display import text_screen
        if self.m.video.resolution()[2] != "text":
            self.messagebox.showinfo(
                "Copy screen text", "The M19 is showing graphics, not text.",
                parent=self.root)
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text_screen(self.m))

    # ---- disks ----
    def confirm_discard(self, unit):
        """Offer to save a changed disk. False means the user cancelled."""
        slot = self.slots[unit]
        if not slot.is_dirty(self.drive(unit)):
            return True
        answer = self.messagebox.askyesnocancel(
            "Unsaved disk changes",
            f"The disk in drive {slot.letter}: "
            f"({slot.name or 'blank disk'}) has changes that are not saved.\n\n"
            "Save them to an image file first?", parent=self.root)
        if answer is None:
            return False
        if answer:
            return self.save_disk_as(unit)
        return True

    def insert_disk(self, unit, path=None):
        if path is None:
            path = self.filedialog.askopenfilename(
                parent=self.root, title=f"Insert disk in drive {'AB'[unit]}:",
                filetypes=DISK_TYPES)
        if not path or not self.confirm_discard(unit):
            return False
        try:
            image = load_floppy(path)
            self.drive(unit).insert(image)
        except Exception as e:      # bad file: say so, keep running
            self.messagebox.showerror(
                "Cannot insert disk", f"{Path(path).name}: {e}",
                parent=self.root)
            return False
        slot = self.slots[unit]
        slot.name, slot.path, slot.save_path = Path(path).name, path, None
        slot.mark_clean(self.drive(unit))
        self.update_status(force=True)
        return True

    def insert_blank(self, unit):
        if not self.confirm_discard(unit):
            return
        drive = self.drive(unit)
        drive.insert(blank_floppy(drive))
        slot = self.slots[unit]
        slot.name, slot.path, slot.save_path = "blank disk", None, None
        slot.baseline = bytes(drive.image)
        self.update_status(force=True)
        self.messagebox.showinfo(
            "Blank disk inserted",
            f"Drive {slot.letter}: now holds an unformatted 360 KB disk.\n\n"
            f"At the DOS prompt, type  FORMAT {slot.letter}:  to format it, "
            "then use File > Save Disk As… to keep it.", parent=self.root)

    def eject(self, unit):
        if self.drive(unit).image is None or not self.confirm_discard(unit):
            return
        slot = self.slots[unit]
        if slot.save_path:
            self.write_disk(unit, slot.save_path)
        self.drive(unit).image = None
        slot.name = slot.path = slot.save_path = None
        slot.baseline = None
        self.update_status(force=True)

    def write_disk(self, unit, path):
        drive = self.drive(unit)
        if drive.image is None:
            return False
        try:
            Path(path).write_bytes(bytes(drive.image))
        except OSError as e:
            self.messagebox.showerror("Cannot save disk", str(e),
                                      parent=self.root)
            return False
        print(f"[m19] drive {'AB'[unit]} image written to {path}",
              file=sys.stderr)
        return True

    def save_disk_as(self, unit):
        slot = self.slots[unit]
        if self.drive(unit).image is None:
            self.messagebox.showinfo("No disk",
                                     f"Drive {slot.letter}: is empty.",
                                     parent=self.root)
            return False
        initial = Path(slot.default_save_name())
        path = self.filedialog.asksaveasfilename(
            parent=self.root, title=f"Save disk {slot.letter}: as",
            initialdir=str(initial.parent.resolve()),
            initialfile=initial.name, defaultextension=".img",
            filetypes=[("Raw floppy image", "*.img"), ("All files", "*")])
        if not path or not self.write_disk(unit, path):
            return False
        slot.name, slot.path = Path(path).name, path
        slot.mark_clean(self.drive(unit))
        self.update_status(force=True)
        return True

    # ---- machine ----
    def set_paused(self, paused):
        if self.stopped:
            return
        self.paused = paused
        self.pause_var.set(paused)
        self.rate_mark = (time.monotonic(), self.m.cpu.steps)
        self.update_status(force=True)
        if not paused:
            self._schedule()

    def toggle_pause(self):
        self.set_paused(not self.paused)

    def reset(self):
        """Cold boot: a fresh machine with the same disks in the drives."""
        if self.new_machine is None:
            self.m.reset()
        else:
            try:
                fresh = self.new_machine()
            except Exception as e:
                self.messagebox.showerror("Reset failed", str(e),
                                          parent=self.root)
                return
            for unit in (0, 1):
                old, new = self.drive(unit), fresh.fdc.drives[unit]
                new.image = old.image           # same object: keeps changes
                new.write_protect = old.write_protect
            self.m = fresh
        self.paste_queue.clear()
        was_stopped = self.stopped
        self.stopped = False
        self.fault = None
        self.rate_mark = (time.monotonic(), self.m.cpu.steps)
        self.render()
        self.update_status(force=True)
        if was_stopped or not self.paused:
            self.paused = False
            self.pause_var.set(False)
            self._schedule()

    # ---- view ----
    def on_zoom(self):
        if self.fullscreen:
            self.toggle_fullscreen()
        self.render()
        self.root.geometry("")          # shrink/grow to the new image

    def on_status_toggle(self):
        if self.show_status.get():
            self.status.pack(side="bottom", fill="x")
        else:
            self.status.pack_forget()

    def toggle_fullscreen(self):
        self.fullscreen = not self.fullscreen
        self.root.attributes("-fullscreen", self.fullscreen)
        self.render()

    def current_zoom(self, w, h):
        if not self.fullscreen:
            return self.zoom.get()
        fx, fy = display_factors(w, h, 1)
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        return max(1, min(sw // (w * fx), sh // (h * fy)))

    # ---- screen ----
    def render(self, force=True):
        sig = screen_signature(self.m)
        if not force and sig == self.signature:
            return
        self.signature = sig
        frame = render_frame(self.m)
        w, h, _ = frame
        img = self.tk.PhotoImage(data=ppm_bytes(frame), format="PPM")
        fx, fy = display_factors(w, h, self.current_zoom(w, h))
        if fx > 1 or fy > 1:
            img = img.zoom(fx, fy)
        self.image = img
        self.screen.configure(image=img)
        self.frame_size = (w, h)

    def save_screenshot(self):
        path = self.filedialog.asksaveasfilename(
            parent=self.root, title="Save screenshot",
            initialfile="m19-screen.png", defaultextension=".png",
            filetypes=[("PNG image", "*.png"), ("PPM image", "*.ppm")])
        if not path:
            return
        frame = render_frame(self.m)
        data = ppm_bytes(frame) if path.lower().endswith(".ppm") \
            else png_bytes(frame)
        try:
            Path(path).write_bytes(data)
        except OSError as e:
            self.messagebox.showerror("Cannot save screenshot", str(e),
                                      parent=self.root)

    def update_status(self, force=False):
        now = time.monotonic()
        if not force and now < self.next_status:
            return
        self.next_status = now + 0.5
        t0, s0 = self.rate_mark
        steps = self.m.cpu.steps
        if now - t0 >= 1.0:
            self.rate = (steps - s0) / (now - t0) / 1e6
            self.rate_mark = (now, steps)
        if self.fault:
            state, colour = "Stopped", "#ff7070"
        elif self.stopped:
            state, colour = "Finished", "#d0d0d0"
        elif self.paused:
            state, colour = "Paused", "#ffd060"
        else:
            state, colour = "Running", "#70e070"
        self.st_state.configure(text=state, fg=colour)
        self.st_speed.configure(
            text="" if self.paused or self.stopped
            else f"{self.rate:.2f} M instr/s")
        self.st_mode.configure(text=screen_description(self.m))
        dor = self.m.fdc.dor
        for unit, lbl in enumerate(self.st_drives):
            slot = self.slots[unit]
            drive = self.drive(unit)
            motor = "● " if dor & (0x10 << unit) else "  "
            if drive.image is None:
                text = f"{slot.letter}: empty"
            else:
                text = f"{slot.letter}: {slot.name or 'disk'}"
                if slot.is_dirty(drive):
                    text += " *"
            lbl.configure(text=motor + text)
        title = "Olivetti M19"
        if self.paused:
            title += " — Paused"
        elif self.fault:
            title += " — Stopped"
        self.root.title(title)

    # ---- run loop ----
    def step(self):
        if self.stopped or self.paused:
            return
        m = self.m
        end = time.monotonic() + self.SLICE
        try:
            while True:
                for _ in range(2000):
                    m.tick()
                if self.paste_queue:
                    self._feed_paste()
                if time.monotonic() >= end:
                    break
        except Exception as e:      # surface a fault instead of a Tk traceback
            cs, ip = m.cpu.sreg["CS"], m.cpu.ip
            self.fault = f"emulator fault at CS:IP={cs:04X}:{ip:04X}: {e}"
            print(f"m19: {self.fault}", file=sys.stderr)
            self.stopped = True
            self.render()
            self.update_status(force=True)
            self.messagebox.showerror(
                "Emulator stopped",
                f"The emulator hit an error and stopped:\n\n{self.fault}\n\n"
                "Your disks are still in the drives; you can save them from "
                "the File menu, or use Machine > Reset to start again.",
                parent=self.root)
            return
        now = time.monotonic()
        if now >= self.next_render:
            self.render(force=False)
            self.next_render = now + 1.0 / max(1.0, self.args.fps)
        self.update_status()
        if self.deadline is not None and now >= self.deadline:
            self.stopped = True
            self.update_status(force=True)
            return
        if self.args.steps and m.cpu.steps >= self.args.steps:
            self.stopped = True
            self.update_status(force=True)
            return
        self._schedule(1)

    def _schedule(self, delay=0):
        """Keep exactly one pending run-loop callback."""
        if self._after_id is not None:
            self.root.after_cancel(self._after_id)
        self._after_id = self.root.after(delay, self._run_step)

    def _run_step(self):
        self._after_id = None
        self.step()

    def quit(self):
        for unit in (0, 1):
            if not self.confirm_discard(unit):
                return
        self.stopped = True
        for slot in self.slots:
            if slot.save_path:
                self.write_disk(slot.unit, slot.save_path)
        self.root.destroy()

    def run(self):
        self.render()
        self.update_status(force=True)
        self.root.update_idletasks()
        self.root.lift()
        try:
            self.root.focus_force()
        except Exception:
            pass
        self._schedule()
        self.root.mainloop()


def run_window(machine, args, new_machine=None):
    """Open the window and run the machine until it is closed.

    `new_machine()` returns a fresh machine with the ROMs installed, used by
    Machine > Reset; without it Reset only resets the CPU.
    """
    try:
        import tkinter as tk
    except ImportError:
        print("m19: tkinter is not available; use --frame or the text runner",
              file=sys.stderr)
        return 2
    try:
        win = M19Window(tk, machine, args, new_machine)
    except tk.TclError as e:
        print(f"m19: cannot open a window ({e}); use --frame or the text runner",
              file=sys.stderr)
        return 2
    win.run()
    if getattr(args, "frame", None):
        from .frame import write_frame
        write_frame(win.m, args.frame)
    return 0
