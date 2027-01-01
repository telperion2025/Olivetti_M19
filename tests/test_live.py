# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Keyboard mapping tests for the Tk window front end (no GUI needed)."""
import unittest

from m19 import M19
from m19.live import scancodes, typed_scancodes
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


if __name__ == "__main__":
    unittest.main()
