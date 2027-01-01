# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""M19 machine: CPU + memory + organs + port bus, for M5.1a.

The port bus follows PC/XT doctrine [C]: PIT 0x40-0x43, PIC 0x20-0x21, PPI
keyboard 0x60-0x63, CGA video 0x3D0-0x3DF — plus the M19 video extension
registers 0x3DB (control) and 0x3DD (Colorplus plane) [S].
"""

from .cpu8088 import CPU
from .memory import Memory
from .video import Video
from .organs import PIC8259, PIT8253, Keyboard, UART8250
from .rom import install_bios, Chargen
from .dma import DMA8237
from .fdc import FloppyController


class M19:
    def __init__(self):
        self.mem = Memory()
        self.cpu = CPU(self.mem)
        self.video = Video(self.mem)
        self.pic = PIC8259()
        self.pit = PIT8253(self.pic)
        self.uart = UART8250()   # keyboard UART at COM1 0x3F8 [C BIOS decode]
        self.kbd = Keyboard(self.uart, self.pic)  # keyboard raises IRQ1 [C]
        self.uart.tx_cb = self.kbd.on_serial_tx
        self.uart.line_init_cb = self.kbd.on_line_init
        self.chargen = None  # set by install_roms()
        # M5.1b1: DMA (8237) + floppy controller (µPD765) on IRQ6/DRQ2 [C]
        self.dma = DMA8237(self.mem)
        self.fdc = FloppyController(self.pic, dma=self.dma)
        self.dma.fdc = self.fdc
        self.pit.refresh_pulse = self.dma.refresh_pulse   # ch1 -> DRQ0 [C M19]
        self._pit_cycles = 0            # PIT clock accumulator (CPU cycles)
        self.mem.in_port = self.port_in
        self.mem.out_port = self.port_out

    # ---- ROM installation + 8088 reset state ----
    def install_roms(self, bios, chargen_rom):
        """M5.1b0: map the BIOS, attach the chargen. [C]/[S] see rom.py."""
        install_bios(self.mem, bios)
        self.chargen = Chargen(chargen_rom)

    def install_floppy(self, raw_image, drive=0):
        """M5.1b1: insert a 360 KB raw image (imd.to_raw_image() output)
        into drive A. [C] geometry from the brochure; the drive accepts
        the standard 40x2x9x512 format."""
        self.fdc.drives[drive].insert(raw_image)

    def reset(self):
        """8088 reset state: CS=FFFF, IP=0000 -> fetch at FFFF0h. [C]"""
        c = self.cpu
        c.sreg["CS"] = 0xFFFF
        c.ip = 0x0000
        for n in ("AX", "BX", "CX", "DX", "SP", "BP", "SI", "DI"):
            c.r[n] = 0
        c.f = 0x0002  # IF clear: interrupts masked until the BIOS STIs
        c.halted = False
        c.steps = 0
        c.intr_pending = []
        # serial keyboard self-test result: announces 0x2A on COM1
        self.kbd.self_test_done()

    # ---- port bus ----
    def port_in(self, port, w):
        port &= 0xFFFF
        if 0x00 <= port <= 0x0F:
            return self.dma.port_read(port)
        if port in (0x81, 0x82, 0x83):
            return self.dma.page[{0x81: 2, 0x82: 3, 0x83: 1}[port]]
        if 0x40 <= port <= 0x43:
            return self.pit.port_read(port)
        if 0x20 <= port <= 0x21:
            return self.pic.port_read(port)
        if 0x60 <= port <= 0x63:
            return self.kbd.port_read(port)
        if 0x3D0 <= port <= 0x3DF:
            return self.video.port_read(port)
        if 0x3F0 <= port <= 0x3F7:
            return self.fdc.port_read(port)
        if 0x3F8 <= port <= 0x3FF:
            return self.uart.port_read(port)
        return 0xFF  # open bus [S]

    def port_out(self, port, v):
        port &= 0xFFFF
        if 0x00 <= port <= 0x0F:
            self.dma.port_write(port, v & 0xFF)
        elif port in (0x81, 0x82, 0x83):
            self.dma.port_write(port, v & 0xFF)
        elif 0x40 <= port <= 0x43:
            self.pit.port_write(port, v & 0xFF)
        elif 0x20 <= port <= 0x21:
            self.pic.port_write(port, v & 0xFF)
        elif 0x60 <= port <= 0x63:
            self.kbd.port_write(port, v & 0xFF)
        elif 0x3D0 <= port <= 0x3DF:
            self.video.port_write(port, v & 0xFF)
        elif 0x3F0 <= port <= 0x3F7:
            self.fdc.port_write(port, v & 0xFF)
        elif 0x3F8 <= port <= 0x3FF:
            self.uart.port_write(port, v)
        # other ports: silently dropped ([S]-stub, honest flag in design-spec)

    # ---- execution ----
    def load(self, seg, off, code, **regs):
        """Install a conformance program and set initial registers."""
        self.mem.load_bytes(seg, off, code)
        self.cpu.sreg["CS"] = seg
        self.cpu.ip = off
        for k, v in regs.items():
            if k in self.cpu.r:
                self.cpu.r[k] = v & 0xFFFF
            elif k in self.cpu.sreg:
                self.cpu.sreg[k] = v & 0xFFFF

    def tick(self):
        """Advance the machine by one CPU step or one halted idle slot.

        Services the organs between steps: PIT ticks from the accumulated
        CPU cycles, the FDC DMA stream, and PIC delivery into the CPU.
        Returns True when the CPU executed an instruction, False when it
        was halted (each such call stands for ~2 CPU cycles [S], so the
        PIT keeps advancing and an IRQ can wake the CPU).

        Callers decide how long a halt may last; `run()` stops after a
        bounded idle, the CLI uses a longer bound.
        """
        cpu = self.cpu
        # [C] PIT input = 14.318/12 = 1.193 MHz; CPU = 14.318/3 =
        # 4.77 MHz -> exactly 4 CPU cycles per PIT clock. The CPU
        # supplies an approximate per-instruction cycle count [S].
        pc = self._pit_cycles + cpu.last_cycles
        if pc >= 4:
            n = pc >> 2
            self._pit_cycles = pc - (n << 2)
            self.pit.tick(n)
        else:
            self._pit_cycles = pc
        if self.fdc.executing:
            self.dma.pump()   # FDC execution streams to memory [S collapsed]
        pic = self.pic
        # Inlined PIC.highest()/ack(): the hot path, called every step.
        pending = pic.irr & ~pic.isr & ~pic.imr & 0xFF
        if pending and (cpu.f & 0x200):          # IF
            if cpu.halted:
                cpu.halted = False               # HLT wakes on INTR [C 8086]
            irq = (pending & -pending).bit_length() - 1
            pic.irr &= ~(1 << irq)
            pic.isr |= 1 << irq
            cpu.intr_pending.append(pic.icw2 + irq)
        if cpu.halted:
            # A real machine keeps running in HLT until an interrupt
            # (or forever); the caller supplies the idle bound.
            cpu.last_cycles = 2
            if self.kbd.key_queue:
                self.kbd.pump()
            return False
        cpu.step()
        if self.kbd.key_queue:
            self.kbd.pump()
        return True

    def run(self, max_steps=100000):
        """Run until a sustained HLT or max_steps. Returns reason."""
        idle = 0
        while self.cpu.steps < max_steps:
            if self.tick():
                idle = 0
                continue
            idle += 1
            if idle > 4096:
                return "halt"
        return "max-steps"
