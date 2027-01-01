# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""iAPX 86/88 instruction-cost ledger (diagnostic).

The M19 machine's PIT uses the coarse per-step cycle estimate in
`cpu8088.step` (`2 + instruction length + port-I/O cost`), tuned against the
ROM's RT-Clock POST window. This module is the **reference ledger**: it maps
the base instruction set to the Intel iAPX 86/88 timing tables so a run can
report instruction/cycle mixes without changing the PIT model.

Confidence: [S] — the base costs and effective-address adders are the
published 8086/8088 values for the common families; rep-string iterations,
latched 8088 bus penalties and a few rare forms are approximated. Enable the
ledger explicitly (it is off by default):

    from m19.timing import Ledger
    machine.cpu.enable_ledger(Ledger())
    ... run ...
    print(machine.cpu.ledger.top())

`tools/timing.py` wraps this for a boot run.
"""

# 8086 base clocks; 8088 memory forms are +4 per 16-bit access (not folded
# into this diagnostic table).
BASE = {
    0x90: 3,                              # NOP
    0xC3: 16, 0xC2: 20,                   # RET / RET imm
    0xE8: 19, 0xE9: 15, 0xEB: 15,         # CALL/JMP near
    0xE0: 17, 0xE1: 17, 0xE2: 17,         # LOOPNZ/LOOPZ/LOOP (taken)
    0xF4: 2,                              # HLT
    0xFA: 2, 0xFB: 2, 0xFC: 2, 0xFD: 2,   # CLI/STI/CLD/STD
    0xCC: 51, 0xCD: 51,                   # INT3/INT imm
    0xE4: 10, 0xE5: 10, 0xEC: 10, 0xED: 10,  # IN
    0xE6: 10, 0xE7: 10, 0xEE: 10, 0xEF: 10,  # OUT
}

# Effective-address clocks for mod=00 (8086). mod=01/10 add 4.
EA = {0: 7, 1: 8, 2: 8, 3: 7, 4: 5, 5: 5, 6: 6, 7: 5}


def ea_cycles(mod, rm):
    if mod == 3:
        return 0
    base = EA[rm]
    return base + (4 if mod else 0)


def estimate(op, ea=0, taken=True):
    """Approximate iAPX 86/88 clocks for one instruction. [S]"""
    if op in BASE:
        if op in (0xE0, 0xE1, 0xE2) and not taken:
            return 5
        return BASE[op]
    if 0x00 <= op < 0x40:
        form = (op >> 1) & 3
        w = op & 1
        if form == 0 or form == 1:        # ALU r/m,reg / reg,r/m
            return 9 + ea + (4 if w else 0)
        if form == 2:                     # ALU acc,imm
            return 4
        if 0x06 <= op <= 0x0E:            # PUSH/POP sreg
            return 11 if not (op & 1) else 8
        return 3
    if 0x40 <= op <= 0x4F:
        return 2
    if 0x50 <= op <= 0x57:
        return 11
    if 0x58 <= op <= 0x5F:
        return 8
    if 0x70 <= op <= 0x7F:
        return 16 if taken else 4
    if 0x80 <= op <= 0x83:                # ALU r/m,imm
        return 17 + ea
    if op in (0x84, 0x85):
        return 3 + ea if op == 0x84 else 9 + ea
    if op in (0x86, 0x87):
        return 4 + ea
    if 0x88 <= op <= 0x8B:
        return 9 + ea
    if op == 0x8D:
        return 2
    if 0x91 <= op <= 0x97:
        return 3
    if 0xA0 <= op <= 0xA3:
        return 10
    if 0xB0 <= op <= 0xBF:
        return 4
    if op in (0xC6, 0xC7):
        return 10 + ea
    if op in (0xD0, 0xD1, 0xD2, 0xD3):
        return 2 + ea
    if op in (0xC0, 0xC1):
        return 5 + ea
    if op in (0xF6, 0xF7):
        return 16 + ea
    if op in (0xFE, 0xFF):
        return 3 + ea
    if 0xB4 <= op <= 0xBF:
        return 4
    return 4                              # conservative fallback [S]


class Ledger:
    """Count instructions and estimated clocks per opcode. [S]"""

    def __init__(self):
        self.count = [0] * 256
        self.cycles = [0] * 256
        self.steps = 0
        self.total_cycles = 0

    def record(self, op, cycles):
        self.count[op] += 1
        self.cycles[op] += cycles
        self.steps += 1
        self.total_cycles += cycles

    def top(self, n=12):
        order = sorted(range(256), key=lambda o: self.count[o], reverse=True)
        return [(o, self.count[o], self.cycles[o]) for o in order[:n]
                if self.count[o]]
