"""Keyboard mapping tests for the Tk window front end (no GUI needed)."""
import unittest

from m19 import M19
from m19.live import (CTRL_BREAK, DriveSlot, bios_keys_waiting,
                      display_factors, fit_zoom, scancodes, screen_signature,
                      text_scancodes, typed_scancodes)
from m19.organs import Keyboard


class TestScancodes(unittest.TestCase):
    def test_letters_digits_and_case(self):
        self.assertEqual(scancodes("a", "a"), [0x1E])
        self.assertEqual(scancodes("A", "A"), [0x1E])   # lowercase scancode
        self.assertEqual(scancodes("1", "1"), [0x02])

    def test_control_keys(self):
        self.assertEqual(scancodes("Return", "\r"), [0x1C])
        self.assertEqual(scancodes("space", " "), [0x39])
        self.assertEqual(scancodes("BackSpace", "\x08"), [0x0E])
        self.assertEqual(scancodes("Escape", "\x1b"), [0x01])
        self.assertEqual(scancodes("F1", ""), [0x3B])

    def test_extended_keys_send_e0_prefix(self):
        self.assertEqual(scancodes("Up", ""), [0xE0, 0x48])
        self.assertEqual(scancodes("Left", ""), [0xE0, 0x4B])
        self.assertEqual(scancodes("Delete", ""), [0xE0, 0x53])

    def test_shifted_symbol_maps_to_unshifted_key(self):
        self.assertEqual(scancodes("colon", ":"), [0x27])   # ';'
        self.assertEqual(scancodes("plus", "+"), [0x0D])    # '='

    def test_unmapped_keys_are_ignored(self):
        self.assertEqual(scancodes("Shift_L", ""), [])
        self.assertEqual(scancodes("Control_L", ""), [])

    def test_press_feeds_the_keyboard_fifo(self):
        m = M19()
        for code in scancodes("a", "a"):
            m.kbd.press(code)
        self.assertEqual(m.kbd.fifo, [0x1E])

    def test_typed_scancodes_wrap_shift(self):
        self.assertEqual(typed_scancodes("A", "A"), [0x2A, 0x1E, 0xAA])
        self.assertEqual(typed_scancodes("a", "a"), [0x1E])
        self.assertEqual(typed_scancodes("quotedbl", '"'),
                         [0x2A, 0x28, 0xAA])
        self.assertEqual(typed_scancodes("colon", ":"), [0x2A, 0x27, 0xAA])
        self.assertEqual(typed_scancodes("question", "?"),
                         [0x2A, 0x35, 0xAA])
        self.assertEqual(typed_scancodes("Return", "\r"), [0x1C])
        self.assertEqual(typed_scancodes("BackSpace", "\x08"), [0x0E])
        self.assertEqual(typed_scancodes("Up", ""), [0xE0, 0x48])

    def test_key_queue_paces_bytes(self):
        k = Keyboard()
        k.enqueue([0x1E, 0x1F], spacing=2)
        k.pump()
        self.assertEqual(k.fifo, [0x1E])
        k.pump()                       # one tick short
        self.assertEqual(k.fifo, [0x1E])
        k.pump()
        self.assertEqual(k.fifo, [0x1E, 0x1F])

    def test_scancode_latch_holds_while_irq1_in_service(self):
        """GW-BASIC -> DOS -> BIOS all read the same make code on 0x60."""
        m = M19()
        m.kbd.press(0x1E)
        m.pic.isr |= 0x02              # IRQ1 in service
        self.assertEqual(m.kbd.port_read(0x60), 0x1E)
        self.assertEqual(m.kbd.port_read(0x60), 0x1E)
        m.kbd.port_write(0x61, m.kbd.p61 | 0x80)   # ack pulse
        m.kbd.port_write(0x61, m.kbd.p61 & 0x7F)
        self.assertEqual(m.kbd.port_read(0x60), 0xFF)


class TestWindowHelpers(unittest.TestCase):
    """The window's non-GUI logic (Tk itself is not needed)."""

    def test_ctrl_and_alt_wrap_the_key(self):
        # Tk reports Ctrl+C as char 0x03; the keysym gives the key.
        self.assertEqual(typed_scancodes("c", "\x03", ctrl=True),
                         [0x1D, 0x2E, 0x9D])
        self.assertEqual(typed_scancodes("x", "x", alt=True),
                         [0x38, 0x2D, 0xB8])
        self.assertEqual(typed_scancodes("Delete", "", ctrl=True, alt=True),
                         [0x1D, 0x38, 0xE0, 0x53, 0xB8, 0x9D])
        self.assertEqual(typed_scancodes("Control_L", "", ctrl=True), [])
        self.assertEqual(CTRL_BREAK, [0x1D, 0x46, 0xC6, 0x9D])

    def test_paste_text_becomes_keystrokes(self):
        self.assertEqual(text_scancodes('A=1\r\n'),
                         [[0x2A, 0x1E, 0xAA], [0x0D], [0x02], [0x1C]])
        self.assertEqual(text_scancodes("\u00e9"), [])    # no M19 key

    def test_display_keeps_the_640x400_shape(self):
        self.assertEqual(display_factors(640, 400, 1), (1, 1))
        self.assertEqual(display_factors(640, 200, 1), (1, 2))   # 80-col text
        self.assertEqual(display_factors(320, 200, 2), (4, 4))   # 40-col text
        self.assertEqual(display_factors(640, 200, 2), (2, 4))

    def test_fit_zoom(self):
        self.assertEqual(fit_zoom(1366, 768), 1)
        self.assertEqual(fit_zoom(1920, 1080), 2)
        self.assertEqual(fit_zoom(3840, 2160), 3)

    def test_bios_buffer_count(self):
        m = M19()
        for addr, v in ((0x41A, 0x1E), (0x41B, 0), (0x41C, 0x22),
                        (0x41D, 0)):
            m.mem.pwrite8(addr, v)
        self.assertEqual(bios_keys_waiting(m), 2)

    def test_screen_signature_tracks_video_memory(self):
        m = M19()
        before = screen_signature(m)
        m.mem.pwrite8(0xB8000, 0x41)
        self.assertNotEqual(screen_signature(m), before)

    def test_drive_slot_dirty_tracking(self):
        m = M19()
        drive = m.fdc.drives[1]
        drive.insert(bytes(drive.cylinders * drive.heads * drive.sectors
                           * drive.sector_size))
        slot = DriveSlot(1, "work.img", "work.img")
        slot.mark_clean(drive)
        self.assertFalse(slot.is_dirty(drive))
        drive.write_sector(0, 0, 1, bytes([1]) * 512)
        self.assertTrue(slot.is_dirty(drive))
        slot.save_path = "work.img"          # saved automatically on close
        self.assertFalse(slot.is_dirty(drive))

    def test_default_save_name(self):
        self.assertEqual(DriveSlot(0, path="disks/M19DOS320.b64")
                         .default_save_name(), "disks/M19DOS320.img")
        self.assertEqual(DriveSlot(0, path="x/GTK.IMD.b64")
                         .default_save_name(), "x/GTK.img")
        self.assertEqual(DriveSlot(1).default_save_name(), "drive-b.img")


if __name__ == "__main__":
    unittest.main()
