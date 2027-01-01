# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""iAPX timing ledger tests — table values, EA adders, CPU recording."""
import unittest

from m19 import M19
from m19.timing import Ledger, ea_cycles, estimate


class TestTiming(unittest.TestCase):
    def test_base_costs(self):
        self.assertEqual(estimate(0x90), 3)      # NOP
        self.assertEqual(estimate(0xB8), 4)      # MOV AX,imm
        self.assertEqual(estimate(0x40), 2)      # INC AX
        self.assertEqual(estimate(0x50), 11)     # PUSH AX
        self.assertEqual(estimate(0x58), 8)      # POP AX
        self.assertEqual(estimate(0xEB), 15)     # JMP short
        self.assertEqual(estimate(0xE2), 17)     # LOOP taken
        self.assertEqual(estimate(0xE2, taken=False), 5)
        self.assertEqual(estimate(0xE4), 10)     # IN AL,imm
        self.assertEqual(estimate(0x74), 16)     # JZ taken
        self.assertEqual(estimate(0x74, taken=False), 4)

    def test_ea_adders(self):
        self.assertEqual(ea_cycles(0, 0), 7)     # [BX+SI]
        self.assertEqual(ea_cycles(0, 1), 8)     # [BX+DI]
        self.assertEqual(ea_cycles(0, 6), 6)     # direct
        self.assertEqual(ea_cycles(1, 0), 11)    # [BX+SI]+disp8
        self.assertEqual(ea_cycles(2, 0), 11)    # [BX+SI]+disp16
        self.assertEqual(ea_cycles(3, 0), 0)     # register form

    def test_ea_is_added(self):
        self.assertEqual(estimate(0x8B, ea=7), 16)   # MOV AX,[BX+SI]
        self.assertEqual(estimate(0x80, ea=5), 22)   # ADD byte [..],imm

    def test_cpu_ledger_records(self):
        m = M19()
        m.cpu.enable_ledger(Ledger())
        m.load(0x0100, 0, bytes([0x90, 0x90, 0xF4]))
        m.run(10)
        led = m.cpu.ledger
        self.assertEqual(led.count[0x90], 2)
        self.assertEqual(led.count[0xF4], 1)
        self.assertEqual(led.steps, 3)
        self.assertEqual(led.total_cycles, 3 + 3 + 2)


if __name__ == "__main__":
    unittest.main()
