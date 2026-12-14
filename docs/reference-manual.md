# Olivetti M19 Emulator — Reference Manual

This is the technical reference for the M19 emulator: the machine model, the
device models, the memory and I/O maps, the public Python API, the media
formats, the CLI implementation, the test suite, and the provenance of every
artifact. It is written for maintainers and for anyone extending or auditing
the emulator. For practical usage see the [user manual](user-manual.md); for
the build narrative see the [project history](project-history.md).

All statements carry the project's confidence marks unless they are direct
code facts:

- **[C]** confirmed by two agreeing sources, byte-level evidence, or executing
  the real ROM;
- **[S]** single source, inference, or a documented simplification;
- **[TBD]** unknown, deferred, or awaiting a source.

Everything in this emulator is reconstructed from primary material or from
documented PC/XT doctrine. Where the evidence ran out, the code raises or the
manual says so; it does not silently invent hardware.

---

## 1. System overview

```
                         +---------------------------+
                         |        Intel 8088         |
                         |  (NEC V20 optional, not   |
                         |   modelled beyond 8088)   |
                         +------------+--------------+
                                      |
                    +-----------------+-----------------+
                    |                                   |
             +------+------+                     +------+------+
             |  1 MB RAM   |                     |  16 KB BIOS |
             | 00000-FFFFF |                     | F0000-FFFFF |
             +------+------+                     +------+------+
                    |
   +----------------+----------------+----------------+----------------+
   |                |                |                |                |
+--+---+        +---+----+       +---+----+      +----+-----+     +----+----+
| 8259 |        | 8253-5 |       | 8255   |      | 6845/CGA |     | µPD765  |
| PIC  |        |  PIT   |       | PPI +  |      | Plantr.  |     |  FDC    |
|      |        |        |       | 8250   |      | 640x400  |     |         |
+--+---+        +---+----+       +---+----+      +----+-----+     +----+----+
   |                |                |                |                |
 IRQ0 timer      IRQ0/ch1 refresh  IRQ1 keyboard   3D0-3DF          IRQ6/DRQ2
                 ch2 speaker        serial 0x2A                     8237 ch2
```

The machine is PC/XT-class. The emulator implements the organs the real BIOS
and DOS actually exercise: CPU, memory, CGA/Plantronics/640×400 video, PIC,
PIT, PPI keyboard + UART handshake, DMA, and the floppy controller. Ports and
devices not needed by the boot/DOS path are stubs or absent, and are listed in
§18.

### 1.1 Boot flow

1. `M19.reset()` sets `CS=FFFF`, `IP=0000`, clears the general registers,
   sets `FLAGS=0x0002` (IF clear), and announces the keyboard self-test byte
   `0x2A` on the serial line.
2. The CPU fetches at physical `FFFF0`, where the BIOS reset vector
   `EA 5B E0 00 F0` jumps to `F000:E05B`.
3. The real BIOS POST runs: CPU/ROM, DMA timer, DMA control, interrupts,
   keyboard handshake, video, RAM, PIT/RT clock, floppy presence, boot-strap.
4. BIOS `INT 19h` reads the boot sector from drive A through `INT 13h AH=02`
   and the FDC/DMA path to `0000:7C00`, then jumps there.
5. The boot sector parses the BPB, loads `IO.SYS`/`MSDOS.SYS` (or
   `IBMBIO.COM`/`IBMDOS.COM` on the rebuilt DOS 3.20 image), and starts DOS.
6. DOS runs `AUTOEXEC.BAT` unless it is hidden; the prompt is `A>`.
7. `GWBASIC` loads and runs the period GW-BASIC 3.16; floppy writes and
   FORMAT go through the writable FDC/DMA path.

The exact POST milestones and the bugs they exposed are in
[`project-history.md`](project-history.md) and the `step-*.md` notes.

---

## 2. Package and module map

```
m19/
  __init__.py      exports M19 and imd
  __main__.py      headless CLI + frame/watch/window entry point
  cpu8088.py       8088 interpreter
  memory.py        1 MB physical memory + segment:offset helpers
  machine.py       M19 machine: organs, port bus, tick/run
  video.py         CGA + Plantronics + 640x400 video model
  display.py       headless text readout (BDA geometry, CP437)
  frame.py         text/graphics frame rendering to PPM/PNG
  live.py          Tk window + host-keyboard scancode mapping
  organs.py        PIC8259, PIT8253, Keyboard/PPI, UART8250
  dma.py           8237 DMA controller + FDC channel-2 pump
  fdc.py           µPD765/8272A FDC + FloppyDrive media
  rom.py           BIOS mapping + chargen
  timing.py        diagnostic iAPX 86/88 ledger
  imd.py           ImageDisk parser
  disk.py          FAT12 image editor
  fat.py           8.3 name helpers + AUTOEXEC hiding
  dosdisk.py       bootable DOS image builder
tools/
  disk.py          FAT12 CLI (list/extract/add/remove)
  snapshot.py      boot a GTK program and write a frame
  timing.py        run with the iAPX ledger and report
  bench.py         tight-loop and boot throughput
  mkdos320.py      rebuild disks/M19DOS320.b64
tests/
  test_*.py        unit, integration, and regression suite
```

`m19/__init__.py` exports `M19` and the `imd` module. There is no global
singleton; every test or CLI invocation constructs its own `M19`.

---

## 3. CPU (`cpu8088.py`)

### 3.1 Registers and flags

- 16-bit registers: `AX, CX, DX, BX, SP, BP, SI, DI`.
- 8-bit views: `AL, CL, DL, BL, AH, CH, DH, BH`.
- Segment registers: `ES, CS, SS, DS`.
- `IP`, `FLAGS` (CF=0, PF=2, AF=4, ZF=6, SF=7, TF=8, IF=9, DF=10, OF=11;
  bit 1 always reads 1).
- `steps`, `cycles`, `last_cycles`, `halted`, `intr_pending`.
- Optional diagnostic `ledger` (see §15).

`get8`/`set8` address the low/high halves of the 16-bit registers;
`getf`/`setf` access individual flags.

### 3.2 Fetch and addressing

- `fetch8()` reads at `((CS << 4) + IP) & 0xFFFFF`, increments `IP`.
- `fetch16()` is two byte fetches (little-endian).
- `modrm(default_seg)` decodes the 8086 ModR/M byte and returns
  `(mod, reg, rm, off, segname)`. Segment defaults:
  - `BP+SI`, `BP+DI`, `BP` → SS;
  - direct address (`mod=00, rm=110`) → the instruction's default segment
    (normally DS);
  - everything else → DS unless a segment override is active.
  - Segment overrides `26/2E/36/3E` apply to the next instruction.
- `mod=01` adds an 8-bit signed displacement; `mod=10` adds a 16-bit
  displacement. Physical addresses wrap at 20 bits in `Memory`.

This direct-address segment rule was a real boot bug: using SS for
`mod=00/rm=110` made the BIOS teletype read the wrong column count and scroll
the screen on every character. It is now covered by `TestModrmDefaultSeg`.

### 3.3 Instruction coverage

The core implements the documented 8088 base set:

- 8-bit and 16-bit ALU: ADD/OR/ADC/SBB/AND/SUB/XOR/CMP, including the
  `reg,r/m`, `r/m,reg`, accumulator-immediate, and group-1 immediate forms.
- MOV (all segment/register/memory/ immediate forms), XCHG, LEA, LDS/LES,
  PUSH/POP (registers, segments, memory), PUSHF/POPF.
- Jcc (all 16 conditions), JMP (short/near/far), CALL/RET (near/far,
  immediate and indirect), LOOP/LOOPE/LOOPNE, JCXZ.
- String operations MOVS/CMPS/STOS/LODS/SCAS with REP/REPNE and DF.
- MUL/IMUL, DIV/IDIV (including divide-by-zero → vector 0), NEG/NOT, INC/DEC,
  shifts/rotates (SHL/SHR/SAR/ROL/ROR/RCL/RCR) by 1 or CL.
- INT/INTO/IRET, CLI/STI, CLD/STD, CLC/STC/CMC, LAHF/SAHF, XLAT, HLT, WAIT,
  LOCK prefix, segment prefixes.
- IN/OUT (immediate and DX forms), including the 8088 bus-cost model. Word
  transfers read/write port then port+1 and combine AL/AH; invalid 8088
  register-field forms (`8F`, `C6/C7`, `FF /3,/5 mod=3`) raise.

NEC V20 extensions and 80186+ forms **raise `UnimplementedOpcode`** rather
than being approximated: `0x0F` (POP CS / V20 family), shift-by-immediate
group, x87 ESC, and the remaining V20/186 opcodes. The M19's dumped BIOS and
the 1.0 software path use only the 8088 set.

### 3.4 Interrupts and traps

- `interrupt(vector)` pushes FLAGS, CS, IP; clears IF and TF; loads CS:IP from
  the IVT at `0000:vector*4`.
- Hardware interrupts are delivered by the machine: the PIC's pending IRQ is
  acknowledged and appended to `cpu.intr_pending` as `icw2 + irq`. At the next
  instruction boundary with IF set, `step()` takes it.
- The 8086 single-step trap is modelled: TF is sampled before instruction
  execution, so `POPF`/`STI` have the documented one-instruction delay. The
  BIOS "Interrupts" POST test enters through this trap (`DIV0 → POPF TF|OF →
  INT1 → INT2 → INT3 → INTO → vector 4`).
- Divide-by-zero pushes vector 0, as on the real CPU.

### 3.5 Cycle model

`step()` adds an approximate per-instruction cost:

```
last_cycles = 2 + instruction_length + portio
portio = 12 for IN/OUT (E4-E7, EC-EF) and string I/O (6C-6F), else 0
```

An interrupt step costs 61 cycles. This is **not** a cycle-accurate 8088 bus
model; it is tuned so the BIOS PIT/RT-clock rate tests pass. See §15.

---

## 4. Memory (`memory.py`)

- Size: `0x100000` (1 MB).
- Physical access: `pread8/pread16/pwrite8/pwrite16`; 20-bit wrap.
- Segment:offset: `phys(seg, off) = ((seg << 4) + off) & 0xFFFFF`.
- 16-bit reads/writes are two 8-bit accesses, representing the 8088's 8-bit
  external bus.
- `load_bytes(seg, off, data)` installs conformance/test programs.
- `set_ivt(vector, off, seg)` writes an IVT entry.
- `in_port`/`out_port` hooks are installed by `M19` so CPU I/O reaches the
  machine bus.

### 4.1 Memory map

| Range | Use |
|---|---|
| `00000–003FF` | Interrupt vector table (256 vectors) |
| `00400–004FF` | BIOS data area (BDA) |
| `00500–...` | DOS / application memory |
| `07C00–07DFF` | Boot sector load address |
| `A0000–BFFFF` | Video window (CGA uses `B8000`; 32 KB Plantronics) |
| `F0000–FFFFF` | 16 KB BIOS mirrored four times |

BDA fields used by the emulator:

| Address | Meaning |
|---|---|
| `0x417` | Keyboard shift flags (BIOS INT 09) |
| `0x418` | Keyboard toggle flags (Ctrl/Alt/Caps/Num/Scroll) |
| `0x41A` / `0x41C` | BIOS keyboard buffer head/tail |
| `0x41E...` | BIOS keyboard buffer entries (ASCII, scancode) |
| `0x449` | Video mode |
| `0x44A` | Text columns |
| `0x44C` | Video page size |
| `0x44E` | Active page offset |
| `0x450` | Cursor position (page 0) |
| `0x480` / `0x482` | Keyboard buffer start/end pointers (M19 BIOS) |

The BIOS keyboard buffer and shift state are real: the emulator's INT 09 path
is the ROM's, not a Python stub. The emulator only supplies the hardware
scancode latch and the PPI/UART registers.

---

## 5. Machine and port bus (`machine.py`)

### 5.1 Construction and wiring

`M19.__init__` creates:

```
Memory -> CPU -> Video
PIC8259 -> PIT8253 -> Keyboard(UART8250, PIC) -> UART8250
DMA8237 -> FloppyController(PIC, DMA)
```

Wiring details:

- `uart.tx_cb = kbd.on_serial_tx` (host THR write → keyboard replies `0x2A`).
- `uart.line_init_cb = kbd.on_line_init` (LCR DLAB write → keyboard
  re-announces `0x2A`).
- `pit.refresh_pulse = dma.refresh_pulse` (PIT ch1 reload → DRQ0 refresh).
- `dma.fdc = fdc` and `fdc.dma = dma` (channel-2 pump).
- `mem.in_port = port_in`, `mem.out_port = port_out`.

### 5.2 Public methods

| Method | Purpose |
|---|---|
| `install_roms(bios, chargen_rom)` | Validate/map the 16 KB BIOS and attach the chargen |
| `install_floppy(raw_image, drive=0)` | Insert a 360 KB raw image into a drive |
| `reset()` | 8088 reset state + keyboard self-test |
| `load(seg, off, code, **regs)` | Install a conformance program and set registers |
| `tick()` | Advance one instruction or one halted idle slot; service organs |
| `run(max_steps=100000)` | Run until sustained HALT or the step cap; returns `"halt"` or `"max-steps"` |

`install_floppy` accepts only a full 368,640-byte raw image; IMD decoding is the
caller's job (the CLI does it).

### 5.3 Tick order

Each `tick()`:

1. Accumulates CPU cycles and advances the PIT by one tick per 4 CPU cycles
   (the 4.77 MHz / 1.193 MHz relationship).
2. If the FDC is executing, calls `dma.pump()` to move the current sector
   stream.
3. Computes pending PIC interrupts (`irr & ~isr & ~imr`), and if IF is set,
   acknowledges the highest-priority one and queues its vector.
4. If the CPU is halted, advances the idle slot and pumps the keyboard queue;
   returns `False`.
5. Otherwise executes one CPU step, pumps the keyboard queue, returns `True`.

The PIC check and acknowledgement are inlined in the hot path. `run()` stops
after 4096 consecutive idle slots (a sustained HLT), while the CLI uses its
own `--halt-idle` bound.

### 5.4 Port bus

Reads/writes outside the decoded ranges return `0xFF` / are dropped. All
further devices are stubs. See Appendix A for the complete map.

| Range | Device |
|---|---|
| `000–00F` | 8237 DMA registers |
| `081–083` | DMA page registers |
| `020–021` | 8259 PIC |
| `040–043` | 8253 PIT |
| `060–063` | 8255 PPI / keyboard |
| `3D0–3DF` | CGA / Plantronics / M19 video |
| `3F0–3F7` | µPD765 FDC |
| `3F8–3FF` | 8250 UART (keyboard serial) |

---

## 6. Video (`video.py`, `display.py`, `frame.py`)

### 6.1 Registers

| Port | Access | Meaning |
|---|---|---|
| `3D0`/`3D4` | R/W | 6845 index (masked to 5 bits) |
| `3D1`/`3D5` | R/W | 6845 data (registers 0–17) |
| `3D8` | R/W | CGA mode register (masked `0x3F`) |
| `3D9` | R/W | CGA colour register (masked `0x3F`) |
| `3DA` | R | Status: bit0 h-retrace, bit3 v-retrace |
| `3DB` | R/W | M19 control register; **bit1 = 640×400 select** [C BIOS decode] |
| `3DD` | R/W | Plantronics ColorPlus control: bit4 = 320×200×16, bit5 = 640×200×4, bit6 = swap planes for the CPU [S] |
| `3DE` | R/W | M19 mode-select 2; readable, reset-cleared [C] |
| `3DF` | W | M19 extension latch; reads `0xFF` [C] |

`3DA` is side-effecting: each read alternates between `0x01` and `0x08` so
wait-for-retrace loops see edges. There is no CRT timing model.

The 6845 register file stores 18 bytes. Only the cursor address (regs `0Eh`
high / `0Fh` low) is consumed by `cursor_address()`; cursor shape, start
address, and scanline effects are not rendered.

### 6.2 Mode selection (`resolution()`)

| Condition | Result |
|---|---|
| `3D8h bit4` and `3DBh bit1` set | `640×400 mono` |
| graphics + `3DDh bit4` | `320×200` 16-colour ColorPlus (`c16`) |
| graphics + `3DDh bit5` (bit4 clear) | `640×200` 4-colour ColorPlus (`c4hi`) |
| graphics + `3D8h bit4`, no ColorPlus bit | `640×200` 2-colour (`c2`) |
| graphics, `3D8h bit4` clear, no ColorPlus bit | `320×200` 4-colour (`c4`) |
| text | 40 or 80 columns × 25 rows |

`is_text()` is `not (mode & 2) and not hires400_active()`; `is_graphics()` is
`bool(mode & 2)`. The BIOS writes `3D8h = 0x1E` for both mode 6 (640×200) and
mode `0x40` (640×400); the discriminator is `3DBh bit1` (`0xA0` vs `0xA2`).

### 6.3 Memory layouts

- **Text**: `B8000`, `(char, attr)` pairs, `cols*2` bytes per row.
- **640×200**: even lines at `+0000`, odd lines at `+2000`, 80 bytes/line,
  MSB-first.
- **320×200**: even/odd line interleave; 2 bits/pixel, MSB pair first, into
  the CGA 4-colour palette (`palette4()`: background 3D9h bits 0–3,
  green/red/brown or cyan/magenta/white by 3D9h bit5, cyan/red/white with
  3D8h bit2, bright with 3D9h bit4).
- **Plantronics ColorPlus** [S: bits and plane addresses from John Elliott's
  notes; pixel packing from 86Box `vid_cga_colorplus.c`, matched by
  MAME `isa/cga.cpp`'s disabled (`#if 0`) Plantronics code; swap from 86Box]: two 16 KB planes, plane 0 at `B8000` and
  plane 1 at `BC000`, each with the CGA even/odd interleave.
  - `320×200×16` (`3DDh bit4`): each pixel is a 2-bit pair in both planes.
    Plane 0's pair is red (high bit) and green (low bit); plane 1's is blue
    (high) and intensity (low), giving an IRGB index into the 16 colours.
  - `640×200×4` (`3DDh bit5`): 1 bit per pixel per plane, MSB first;
    plane 0 is bit 0 and plane 1 bit 1 of an index into the CGA 4-colour
    palette. (Elliott's prose names the planes the other way round; both
    emulators' code is followed here.)
  - `3DDh bit6` swaps the planes as the CPU sees them while a ColorPlus mode
    and 3D8h graphics are on. The model exchanges the two 16 KB halves of
    memory when the swap turns on or off, so CPU accesses need no hook.
- **640×400 mono** [C for the M24/M21 family; M24/M21 Theory of Operation
  p.156]: four 8 KB row-segments at `B8000`, `BA000`, `BC000`, `BE000`.
  Line `n` is in segment `n % 4`; within the segment, row `n // 4`; 80 bytes
  per line; 1 bit/pixel, MSB-first:
  ```
  offset = 0x2000 * (y & 3) + (y >> 2) * 80 + (x >> 3)
  byte   = mem[B8000 + offset]
  pixel  = (byte >> (7 - (x & 7))) & 1
  ```
  Background is black; the foreground is `3D9h` bits 0–3 (`fg_640()`). The
  mode number is `0x40`; the BIOS maps it to the mode-6 parameter tables but
  sets `3DBh bit1`.

### 6.4 Text readout (`display.py`)

`geometry(machine)` prefers the BDA (`0x449` mode, `0x44A` columns): the real
M19 BIOS picks the boot text mode from the FE2010 switch register (port 0x62,
read at F000:E0AB) — with the DIP 80-column bit set (0x62 = 0x02) it keeps
mode 3 / 80×25 (3D8=0x29). If the BDA is not yet initialized, it falls back to
`video.resolution()`, then 80×25.

`text_rows()` reads the character plane, maps control codes to spaces, and
decodes bytes ≥ 0x80 as CP437. Attributes are ignored. `text_screen()`
right-trims each row and drops trailing blank rows.

### 6.5 Frame rendering (`frame.py`)

`render_frame(machine)` returns `(w, h, rows)` where `rows[y][x]` is an RGB
triple:

- text → 8×8 glyphs from the chargen, white on black;
- mono / c2 → white/black pixels (`fg_640()` is exposed but the frame writer
  currently renders mono as white);
- c4/c16 → the standard 16-colour CGA palette (c4 uses palette 1).

`write_frame(machine, path)` writes PPM (`P6`) or PNG (8-bit RGB, filter 0,
zlib level 9) based on the suffix. Text attributes, palette selection, cursor
overlay, blink, and intensity are not rendered.

---

## 7. PIC 8259 (`organs.py`)

The M19 carries an AMD P8259A [C]. The model is intentionally small:

- `imr`, `irr`, `isr`, `icw2 = 0x08` (PC doctrine vector base).
- `raise_irq(n)` sets the IRR bit.
- `highest()` returns the lowest-numbered pending, unmasked, non-in-service
  IRQ, or `None`; implemented as a bit mask for the hot path.
- `ack()` clears the IRR bit, sets the ISR bit, and returns `icw2 + n`.
- `eoi()` clears the highest in-service bit (non-specific EOI).
- Port `0x20` reads `irr & ~imr`; writing bit 4 starts an ICW1 sequence,
  writing bit 5 performs EOI. Port `0x21` is ICW2 (vector base), then optional
  ICW3/ICW4, or OCW1 (IMR) in command mode.

ICW1/ICW2/ICW3/ICW4 sequencing, the vector base assignment, and the
cascade/ICW4 presence bits are modelled. No edge/level configuration, priority
rotation, poll mode, or special-mask mode is modelled. The PC/XT
fixed-priority doctrine is sufficient for the BIOS and DOS.

---

## 8. PIT 8253-5 (`organs.py`)

### 8.1 Programming

Control word: `SC` (bits 7-6), `RW` (bits 5-4), `MODE` (bits 3-1), BCD (bit 0).
Supported access modes are LSB-only, MSB-only, and LSB-then-MSB; `RW=00` is
the counter-latch command. Count 0 means 65536.

Supported modes:

- **0** — interrupt on terminal count; IRQ0 when channel 0 reaches zero.
- **2** — rate generator; reload on wrap; channel 1 also pulses the DMA
  refresh hook on each reload.
- **3** — square wave; the model decrements by `2*ticks` and toggles OUT.
- **4** — software strobe; OUT goes true at zero.
- **6/7** — aliased to modes 2/3, as on the 8253 silicon.

Modes 1 and 5 (hardware-triggered) raise `PITError` [TBD]. BCD counting is not
implemented; the BIOS never programs it. Gate pins are assumed high.

### 8.2 M19 wiring [C]

Decoding the BIOS "DMA Timer" test showed that M19 refresh is **PIT channel 1
→ DRQ0 → DMA channel 0 auto-init**, not the IBM XT's channel-0 refresh:

- channel 0 stays the system timer → IRQ0;
- channel 1 is the refresh period (count 18 after POST);
- channel 2 is the speaker gate (the speaker itself is a stub).

The machine feeds one PIT tick per 4 CPU cycles (4.77 MHz / 1.193 MHz). This is
a rate approximation, not cycle-accurate.

---

## 9. DMA 8237 (`dma.py`)

### 9.1 Register model

Channels 0–3; byte transfers. `addr`, `base_addr`, `count`, `base_count`,
`page`, `mask`, `mode`, byte flip-flop `ff`, command/status, and the temporary
register are modelled.

| Port | Register |
|---|---|
| `00–07` | base/current address and count, channels 0–3, lo/hi via flip-flop |
| `08` | write command / read status (TC bits 0–3) |
| `09` | request (unused) |
| `0A` | single-channel mask (bits 1-0 channel, bit 2 set/clear) |
| `0B` | mode (bits 7-6 mode, 5 decrement, 4 auto-init, 3-2 transfer type, 1-0 channel) |
| `0C` | reset byte flip-flop |
| `0D` | master clear (resets masks/status/temp) |
| `0E` | clear all masks |
| `0F` | write all masks |
| `081`/`082`/`083` | page registers for channels 2/3/1 |

Page registers are masked to 4 bits (1 MB space). The 8237's 64 KB address
wrap within a page is modelled.

### 9.2 Transfer types

Mode bits 3-2:

| Value | Type | Pump behaviour |
|---|---|---|
| `00` | verify | consume the FDC read stream through `read_byte`; no memory write |
| `01` | write (I/O→memory) | `fdc.exec_byte()` → `write_byte` |
| `10` | read (memory→I/O) | `read_byte` → `fdc.write_byte` |
| `11` | invalid | not used |

Terminal count is raised when the count wraps past zero; the channel's status
bit latches. Auto-init reloads address/count; single-shot channels reload count
only (and the refresh path masks the channel on TC).

### 9.3 Channel-2 FDC pump

`pump()` runs only when channel 2 is unmasked and the FDC is executing. It
loops until the FDC stream ends or TC latches, then calls
`finish_read(tc)`/`finish_write(tc)` so the FDC enters its result phase and
raises IRQ6. The DRQ/DACK handshake is collapsed into this loop; there is no
per-byte bus timing.

Channel 0 refresh is a dummy transfer that steps address/count; memory is not
changed.

---

## 10. Keyboard subsystem (`organs.py`, `live.py`)

The M19 keyboard is not a plain XT 8255 matrix. The BIOS uses both a PPI
port-0x60 scancode path and a serial handshake on COM1. Both are modelled.

### 10.1 PPI port 0x60/0x61

- `press(scancode)` appends the byte to `fifo`, delivers it to the serial UART
  (`_deliver`), and raises IRQ1.
- `port_read(0x60)`:
  - while IRQ1 is in service (`pic.isr & 0x02`), a latch holds the current
    make code so all chained handlers see the same byte;
  - outside service, a read drains the next queued byte;
  - an empty queue reads `0xFF` (idle lines), which BIOS INT 09 ignores.
- `port_write(0x61)`:
  - a reset pulse (bits 6+7 driven, then both released) clears the latch,
    queues `0xAA` then `0x00` (keyboard self-test), and raises IRQ1;
  - a bare acknowledge pulse (bit 7 falling edge) releases the latch.

The latch is the fix for the GW-BASIC INT 09 chain:

```
GW-BASIC INT 09 (0E3D:5F95) -> INT 0xEF -> DOS wrapper (0070:02A5)
    -> BIOS INT 09 (F000:E987)
```

All three read port 0x60. A FIFO that popped on the first read gave the BIOS
`0xFF`; the BDA buffer stayed empty and GW-BASIC never saw the key. The latch
keeps the make code stable until the handler acknowledges it.

### 10.2 UART 8250

Base `0x3F8`; registers RBR/THR (`+0`), IER (`+1`), IIR (`+2`), LCR (`+3`),
MCR (`+4`), LSR (`+5`), MSR (`+6`), SCR (`+7`). DLAB exposes the divisor latch
at `+0`/`+1`.

- `rx_byte(b)` appends a receive byte.
- `_lsr()` reports THRE|TEMT (`0x60`) and DR (`0x01`) when RX is non-empty.
- Reading RBR pops the next byte (or returns the last byte when empty).
- Writing THR calls `tx_cb` (the keyboard replies `0x2A`).
- Writing LCR with DLAB set calls `line_init_cb` (the keyboard re-announces
  `0x2A`).
- MSR is tied to the keyboard-present state (`0xF0`).
- IIR reports "no interrupt pending"; the UART does not generate IRQ3/IRQ4 in
  this model.

The serial path exists for the POST handshake, not for general serial I/O.

### 10.3 Key pacing and host mapping

`Keyboard.enqueue(codes, spacing=...)` queues scancodes. `pump()` delivers one
byte every `key_spacing` ticks (default `3000`) while the machine runs. This
prevents multi-byte shift sequences from collapsing into one IRQ.

`live.py` maps Tk keysyms/chars to PC/XT set-1 make codes:

- digits `1–0` = `0x02–0x0B`;
- `Q–P` = `0x10–0x19`, `A–L` = `0x1E–0x26`, `Z–M` = `0x2C–0x32`;
- punctuation, space, Enter, Backspace, Tab, Escape;
- F1–F10 = `0x3B–0x44`;
- arrows/Home/End/PgUp/PgDn/Insert/Delete = E0-prefixed codes.

`typed_scancodes()` adds `0x2A ... 0xAA` around uppercase letters and shifted
symbols. It does not model key release, auto-repeat, Caps Lock, standalone
modifiers, F11/F12, PrintScreen, Pause/Break, or keypad keys except
`KP_Enter`. The numeric keypad and Ctrl-C/Ctrl-Break are therefore not
available from the window.

### 10.4 BIOS translation

The real BIOS INT 09 at `F000:E987/E990` reads port 0x60 and translates through
its word table at `CS:0xCC61`: four words per scancode (normal/shift/ctrl/alt),
low byte ASCII (with `0xCD` no-translation and `0xC4–0xC7` modifier markers),
high byte extended scancode. It writes `(ASCII, scancode)` into the BDA buffer
at `0x40:0x1A–0x3A` and updates `0x417`/`0x418`. INT 16h at `F000:E82E` reads
that buffer for AH=0/1/2/FF/FE. The emulator does not reimplement this table;
the real ROM does the work.

---

## 11. Floppy subsystem (`fdc.py`)

### 11.1 Drives and media

`FloppyDrive` defaults to 40 cylinders × 2 heads × 9 sectors × 512 bytes
(360 KB), the MFE 1920 geometry from the brochure [C].

- `insert(raw_image)` validates the exact byte length and stores a mutable
  `bytearray`.
- `read_sector(cyl, head, sector)` returns 512 bytes or `None`.
- `write_sector(...)` returns `False` for no disk, write-protect, out-of-range,
  or wrong length.
- `format_track(cyl, head, sectors, sector_size, fill)` fills sectors 1..SC
  with the fill byte at the requested size.
- `write_protect` is a model flag (not exposed by the CLI).

The controller has four drive objects; the CLI installs A and optionally B.

### 11.2 Controller registers

| Port | Register |
|---|---|
| `3F2` | DOR: bits 7-4 motor enables, bit 3 DMA/IRQ gate, bit 2 reset (0 = held), bits 1-0 drive select |
| `3F4` | Main Status Register (read) |
| `3F5` | Data register: command bytes in, result bytes out |
| `3F0/3F1/3F6/3F7` | open bus [S] |

DOR reset behaviour: holding the chip in reset aborts phases, clears the
command/result/execution state, zeroes the present-cylinder registers, and
discards pending interrupts. Releasing reset queues exactly **one** interrupt
(the BIOS expects a single SENSE INTERRUPT per release; a four-drive storm
leaves stale entries and breaks the seek check).

### 11.3 Commands

Command codes are the low 5 bits of the first byte; bits 7-5 carry MT/MF/SK.
The implemented set:

| Code | Command | Params | Results |
|---|---|---:|---:|
| `0x02` (`READ_TRACK`) | not implemented; raises | — | — |
| `0x03` | SPECIFY | 2 | 0 |
| `0x04` | SENSE DRIVE STATUS | 1 | 1 |
| `0x05` | WRITE DATA | 8 | 7 |
| `0x06` | READ DATA | 8 | 7 |
| `0x07` | RECALIBRATE | 1 | 0 |
| `0x08` | SENSE INTERRUPT STATUS | 0 | 2 |
| `0x09` | WRITE DELETED DATA | 8 | 7 |
| `0x0A` | READ ID | 1 | 7 |
| `0x0C` | READ DELETED DATA | 8 | 7 |
| `0x0D` | FORMAT TRACK | 5 | 7 |
| `0x11/0x19/0x1D` | SCAN EQUAL/LOW/HIGH | — | raises [TBD] |

`READ_TRACK` and the SCAN family raise `FloppyError`; they are not on the boot
or DOS copy path. Unknown command codes enter result phase with a single
`ST0=0x80` (invalid command).

### 11.4 READ DATA

Parameters: `[unit|head, C, H, R, N, EOT, GPL, DTL]`. The controller reads
sectors `R..EOT` on head `H` at cylinder `C`, concatenates them, and enters
execution phase. DMA channel 2 drains the stream to memory until TC; then
`finish_read()` builds ST0/ST1/ST2 and raises IRQ6. A missing sector or size
mismatch sets ST1 `ND` (0x10) and terminates abnormally (ST0 bit 6).

### 11.5 WRITE DATA / WRITE DELETED

Parameters are the same. If the drive is absent, ST0 `0x48|unit` and IRQ6. If
write-protected, ST0 = `0x40 | head<<2 | unit`, ST1 = `0x02` (not writable).
Otherwise the controller enters execution phase; DMA memory→I/O calls
`write_byte()` for each byte. `finish_write(tc)` writes the collected bytes to
sectors `R..EOT`:

- it stops at the DMA-supplied sectors (a normal TC before EOT is not an
  error);
- a partial final sector sets `ND` (0x10);
- a failed `write_sector` sets `0x02`;
- the result includes the last written sector and raises IRQ6.

WRITE DELETED shares the plain-sector path; raw images have no stored
data-address-mark bit [S]. DELETED READ is likewise plain.

### 11.6 FORMAT TRACK

Parameters: `[unit|head, N, SC, GPL, D]`. It formats sectors 1..SC at size
`128 << N` with fill byte `D`, using the controller's current cylinder for the
selected unit. The result reports `C, H, SC, N`. A missing disk gives ST0
`0x48|unit`; a failure sets ST1 `0x02`.

### 11.7 Seek, recalibrate, sense

- RECALIBRATE sets the present cylinder to 0 and queues ST0 `0x20|unit`.
- SEEK sets the present cylinder and queues ST0 `0x20|unit` with the target.
- Both complete instantly; there is no per-cylinder step delay. The
  completion interrupt is queued on the command write so the BIOS polling order
  still works.
- SENSE INTERRUPT STATUS pops the queued `(ST0, PCN)` pair, or returns
  `0x80,0` when none is pending.
- SENSE DRIVE STATUS returns `0x20` (the two-sided bit; the ready/track-0
  bits are not set in this simplification).
- READ ID returns `C, H, R=1, N=2` and `0x48` when no disk is present.

### 11.8 Simplifications

- No motor spin-up; a drive with its DOR motor bit set is at speed.
- The FDC READY pin is tied active (PC/XT wiring); a missing sector or empty
  drive is the only read failure mode (both report ND).
- One reset interrupt, not the datasheet's per-drive storm.
- DMA mode only; SPECIFY ND raises for READ/WRITE DATA.
- No copy protection, weak sectors, or data-address-mark storage.
- No data-rate register (3F6/3F7 open bus).

---

## 12. ROM and BIOS (`rom.py`)

### 12.1 BIOS

- 16 KB image, validated by the reset vector at offset `0x3FF0`:
  `EA 5B E0 00 F0`.
- Mirrored through `F0000–FFFFF` in four 16 KB windows.
- The reset vector jumps to `F000:E05B`; the ROM identifies as "Resident
  Diagnostics Rev 3.62" (the Wikipedia "3.71" remains [TBD]).
- The emulator executes the real POST, INT 09/16 keyboard path, INT 10 video
  path, INT 13 floppy path, and INT 19 boot.

### 12.2 Character generator

- 8 KB, 512 glyph slots at 16-byte stride.
- The first 8 bytes of each slot are the 8×8 glyph; the high bytes are zero.
- Glyph 0x01 at offset 0x10 is the IBM smiling face, used as the validation
  signature.
- `Chargen.glyph(code)` returns 8 bytes; `frame._render_text` consumes them.

### 12.3 POST groups observed

The BIOS POST order [C]: CPU (i8088) → ROM Module → DMA Timer → DMA Control →
Interrupts → keyboard → Video Board → Parity → RT Clock → Fixed Disk →
Floppy (A:) → Boot-Strap.

Key ROM addresses used during development (16 KB offsets; physical =
`F0000 + offset`):

| Address | Purpose |
|---|---|
| `F000:E05B` | reset entry |
| `F000:E1A9` | DMA timer / PIT rate test |
| `F000:E2A3` | keyboard self-test read |
| `F000:E2C6–E333` | keyboard reset/self-test sequence |
| `F000:E554` | print routine (LODSB + INT 10h AH=0E) |
| `F000:E82E` | INT 16h |
| `F000:E987/E990` | INT 09h keyboard translation |
| `F000:E8CC` | INT 14h AH=2 serial RX poll |
| `F000:ECFB` | FDC reset SENSE |
| `F000:EE03/EE17` | FDC result read loop |
| `F000:EF8D` | FDC completion flag wait |
| `CS:0xCC61` | INT 09 word translation table |

The full decode trail is in `docs/step-*.md`.

---

## 13. Media formats (`imd.py`, `disk.py`, `fat.py`, `dosdisk.py`)

### 13.1 ImageDisk (`.IMD`)

`parse(data)` validates the `IMD ` signature, the `0x1A` header terminator,
and per-track records:

```
MODE, CYL, HEAD, NSECTORS, SECSZCODE
sector-numbering map (NSECTORS bytes)
[per-sector head map if HEAD bit 7 set]
per sector: type byte + data
  type 0: unavailable
  type 1: normal, 128<<SECSZCODE bytes
  type 2: compressed (one fill byte)
  type 3: normal, deleted-data mark
  type 4: compressed + deleted-data mark
```

`IMDImage.geometry()` requires uniform sector count/size.
`to_raw_image(fill=b"\xF6")` emits PC order `(cyl, head, sector 1..n)` and pads
missing sectors with `0xF6`. The real GTK dump has 80 tracks, 40×2×9×512,
mode 4 (300 kbps MFM), and a valid DOS 2.x BPB.

### 13.2 Raw and base64

- Raw images are 368,640 bytes for a 360 KB disk.
- `.b64` files are base64 text; the CLI auto-detects base64 if the file is
  all base64 characters and length is a multiple of 4.
- Floppy writes always mutate the raw in-memory image.
- `--save-disk`/`--save-disk-b` write raw bytes; they do **not** re-encode
  IMD or base64.

### 13.3 FAT12 editor (`disk.py`)

`Disk(image)` parses the BPB (`parse_bpb`) and exposes:

| Method | Purpose |
|---|---|
| `entries()` | root directory entries (`name`, `raw`, `attr`, `first`, `size`, `offset`) |
| `find(name)` | case/8.3-normalized lookup |
| `read(name)` | file bytes following the cluster chain |
| `add(name, data, attr=0x20)` | first-fit allocation, FAT mirrored into all copies |
| `remove(name)` | frees the chain and marks the entry `0xE5` |
| `add_file(path, name=None)` | read a host file and add it |
| `extract(name, path)` | write a file to the host |
| `free_clusters()` | count of free clusters |

New entries get the fixed timestamp 1986-12-22 12:00:00. There is no
subdirectory support, no long filenames, and no cluster fragmentation policy
beyond first-fit. The two DOS system files keep their contiguous layout
because they are allocated before any edit.

### 13.4 DOS 3.20 builder (`dosdisk.py`)

`build_image(boot, files, timestamp=...)` builds a FAT12 image from a 512-byte
boot record and a list of `(8.3 name, bytes, attr)` files. It:

- parses the BPB from the boot sector;
- patches the GTK boot record's two 11-byte name literals
  (`IO      SYS`, `MSDOS   SYS`) to the first two supplied names;
- lays files out contiguously from cluster 2;
- writes the FAT (all copies) and root directory entries;
- returns a `bytearray`.

`build_dos320(root)` supplies the period file list:

```
IBMBIO.COM   attr 0x27
IBMDOS.COM   attr 0x27
COMMAND.COM  attr 0x20
GWBASIC.EXE  attr 0x20
HELLO.BAS    attr 0x20   (CRLF-normalized)
FORMAT.COM   attr 0x20
SYS.COM      attr 0x20
PEROS.BAS    attr 0x20
HIPHOP.BAS   attr 0x20   (source "HIP HOP.BAS")
```

The image is a 360 KB FAT12 disk with the DOS 3.20 boot sector and the
Olivetti OEM system files. `write_b64` writes the repository's base64 form.

---

## 14. CLI and API

### 14.1 CLI implementation

`m19/__main__.py`:

- `read_artifact(path)` returns `(bytes, "base64"|"raw")`, auto-detecting
  base64.
- `load_floppy(path)` decodes IMD or passes raw bytes.
- `blank_floppy(drive)` returns an unformatted 360 KB `0xF6` image.
- `install_second_drive(m, path)` inserts B, or a blank image if the path does
  not exist.
- `save_disk(m, unit, path)` / `save_disks(m, args)` write raw images.
- `build_machine(args)` constructs the machine, installs ROMs/media, resets.
- `run(m, args)` executes to the step/time cap, optionally watches/renders.
- `main(argv)` parses, runs, saves disks, prints the summary.

Flags are listed in the [user manual](user-manual.md#4-command-line-reference).
Defaults:

- BIOS `roms/bios-27128.bin.b64`, chargen `roms/pcf3-2764.bin.b64`;
- drive A `disks/M19GTK.IMD.b64`;
- headless step cap 8,000,000; window unlimited;
- halt-idle 200,000; fps 15; watch interval 0.5 s.

Exit codes: `0` success, `2` configuration/input error, `3` emulator fault.

### 14.2 Python API

```python
from m19 import M19, imd

m = M19()
m.install_roms(bios_bytes, chargen_bytes)      # 16 KB / 8 KB
m.install_floppy(raw_360k_bytes)               # drive A
m.fdc.drives[1].insert(raw_360k_bytes)         # drive B
m.reset()
for _ in range(8_000_000):
    m.tick()
print(m.cpu.sreg["CS"], m.cpu.ip, m.cpu.steps)
```

Useful inspection surfaces:

- `m.video.resolution()` → `(w, h, kind)`;
- `m.video.pixel_640x400(x, y)` / `pixel_640x200` / `pixel_320x200`;
- `m.video.vram()` / `plane(i)`;
- `m.display` text helpers (`text_screen`, `text_rows`);
- `m.frame.write_frame(m, path)`;
- `m.fdc.drives[n].image`, `.write_protect`;
- `m.dma.addr/count/page/mode/mask/status`;
- `m.kbd.fifo`, `.latch`, `.press`, `.enqueue`;
- `m.uart.rx`, `.lcr`, `.ier`;
- `m.cpu.ledger` after `enable_ledger(Ledger())`.

`M19.load(seg, off, code, **regs)` installs a test program and sets registers;
this is used by the CPU conformance tests.

### 14.3 Import surface

`m19/__init__.py` exposes `M19` and `imd`. Other modules are imported
explicitly (`from m19.disk import Disk`, etc.). There is no side-effectful
import.

---

## 15. Timing and performance model

### 15.1 Machine timing

- PIT input is 14.318/12 = 1.193 MHz; CPU is 14.318/3 = 4.77 MHz, so exactly
  four CPU cycles per PIT clock.
- `cpu.last_cycles` is the coarse per-instruction estimate
  `2 + length + portio`; an interrupt adds 61.
- The machine accumulates cycles and advances the PIT by `cycles >> 2`.
- HLT idle slots cost 2 cycles and keep the PIT running so an IRQ can wake the
  CPU.

This model is tuned to the BIOS POST rate windows. It is not a 4.77 MHz bus
model and must not be used for real-millisecond claims.

### 15.2 Diagnostic ledger

`m19/timing.py` maps the base instruction set to iAPX 86/88 clock estimates:

- `BASE` for common opcodes (NOP, RET, CALL/JMP, LOOP, HLT, flag ops, INT,
  IN/OUT);
- `EA` adders for ModR/M effective addresses (`mod=00` values, plus 4 for
  displacement forms);
- `estimate(op, ea, taken)` for the ALU/MOV/shift/MUL/DIV groups;
- `Ledger.record(op, cycles)`, `.top(n)`.

`CPU.enable_ledger(ledger)` wraps `_exec` once, so the normal interpreter path
has no per-step ledger check. The ledger is **diagnostic only** and does not
feed the PIT.

### 15.3 Performance

Reference host: CPython 3.15.2, arm64 macOS.

- tight `JMP` loop: ~0.83 M instructions/s;
- BIOS + disk boot: ~0.78 M instructions/s;
- full 8M-step boot: ~10 s (down from ~23 s).

Optimizations: cached CS per step, inlined fetch, O(1) PIC priority, local PIT
channel lists, reload computation only on wrap, and skipping `dma.pump()` unless
the FDC is executing. PyPy is the cheapest next speedup; a dispatch-table core
is the structural step.

---

## 16. Test suite

Run:

```bash
cd m-19
python3 -m unittest discover -s tests -v
```

Current result: **252 tests, 5 skipped** on the reference host.

| File | Tests | Coverage |
|---|---:|---|
| `test_boot.py` | 10 | boot sector, 07C0 handoff/BPB, multi-sector kernel load, DOS prompt/AUTOEXEC, keyboard buffer, DOS 3.20 + GW-BASIC, FORMAT/COPY |
| `test_cli.py` | 13 | BDA text geometry, CP437, screen description, help, config errors, drive B/save, partial POST, frame output, `--no-autoexec` |
| `test_cpu.py` | 40 | ALU/flags, ModR/M segment defaults, strings, MUL/DIV, shifts, interrupts, port-I/O cycle model, RCR/REP/word-I/O edge cases |
| `test_disk.py` | 4 | FAT12 list/read/add/remove/extract, CLI list |
| `test_dosdisk.py` | 3 | BPB/root/boot-name patch, file read-back, committed image matches builder |
| `test_edge.py` | 57 | CPU edge cases: shifts, strings, LOOP, group 4/5, ports, PIC, PIT/BCD, MUL/DIV, flags, INT |
| `test_f3g.py` | 3 | the 8-bit DEC CF regression harness |
| `test_fat.py` | 3 | 8.3 names, AUTOEXEC hiding |
| `test_fdc.py` | 27 | drive geometry, DOR/reset/MSR, SPECIFY/SENSE/SEEK, READ ID, DMA, write/format, read/missing sector, verify mode |
| `test_frame.py` | 5 | 640×400/640×200/text rendering, PPM/PNG, suffix handling |
| `test_imd.py` | 15 | real dump header/geometry/interleave/BPB/root, synthetic sector types, error paths |
| `test_live.py` | 9 | scancode mapping, shift wrapping, queue pacing, scancode latch |
| `test_regress_m51b2.py` | 31 | SUB direction, DMA temp register, trap flag, UART, keyboard IRQ1/self-test, POST keyboard/render |
| `test_rom.py` | 5 | BIOS/chargen identification, mapping/reset, chargen glyph API |
| `test_timing.py` | 4 | base costs, EA adders, ledger recording |
| `test_video.py` | 23 | video ports (3D8/3DB/3DE/3DF), resolutions, 640×400 row segments, 640×200 layout, status/cursor, HLT/port reach |

The five skips are the `TestRoms` tests: they require decoded raw
`roms/bios-27128.bin` and `roms/pcf3-2764.bin` files, which are not committed
(the committed forms are `.b64`). The main boot/DOS/GW-BASIC/FDC/video tests
run from the local artifacts. Every test that needs the ROMs or the GTK disk
skips when they are absent (`tests/m19assets.py`); CI fetches the ROMs first.

---

## 17. Provenance and sources

### 17.1 Artifacts

These are third-party copyrighted material kept for preservation; see `../ASSETS.md`.

| Artifact | Source | Notes |
|---|---|---|
| `roms/bios-27128.bin.b64` | archive.org `olivetti-m19-bios`; MD5-matched to Andrew's dump | 16 KB MBM27128, Resident Diagnostics 3.62, reset vector verified |
| `roms/pcf3-2764.bin.b64` | same archive.org item; MD5-matched | 8 KB MBM2764 chargen, smiling-face glyph at 0x10 |
| `disks/M19GTK.IMD.b64` | olivrea.de id 10739 = archive.org `m-19-gtk` | 360 KB ImageDisk 1.18, 80 tracks, DOS 2.x + GTK tutorial |
| `disks/m19cust-*.b64` | olivrea.de id 10735 | Customer Test file set |
| `disks/M19DOS320.b64` | built by `tools/mkdos320.py` | Olivetti OEM DOS 3.20 + GW-BASIC 3.16 + tools/programs |

### 17.2 Documents

- Olivetti, *Caratteristiche tecniche — Personal Computer M19*, Cod. 39552,
  March 1986 — transcribed in `brochure-39552-transcription.md`.
- Acorn, *Personal Computer M19*, APP086, July 1986 — transcribed in
  `app086-acorn-m19-transcription.md`.
- Olivetti, *M21/M24 Theory of Operation*, November 1984, p.156 — the
  640×400 four-row-segment layout and foreground colour; extracted in
  `m21-m24-theory-of-operation-notes.md`.
- Faraday FE2010/FE2010A/PT8010AF datasheets and the Reboot-the-Past GLA-BIOS
  ROMs — port `0x60–0x63` semantics and reference BIOS comparison; notes in
  `fe2010-datasheet-notes.md` and `glabios-rom-notes.md`.
- John Elliott, *CGA Notes* — Olivetti M24 mode-40h layout.
- 86Box `m_xt_olivetti.c` / `vid_cga_olivetti.c` and issue #4739 — 3DBh,
  640×400, 47 Hz mono vs 60 Hz colour.
- BIOS decode notes for the video register map and mode-set path:
  `step-g1-notes.md`, `step-g2-notes.md`, `step-g3-notes.md`; CPU/device
  review fixes in `step-review2-notes.md`.
- 1000bit.it M19 EPROM inventory; Micro House/TULARC motherboard data;
  minuszerodegrees.net Olivetti manuals.
- Period press: *Australian Personal Computer*, June 1986; *Your Computer*,
  September 1986.

Exact URLs, checksums, and the upload/provenance corrections are in
`../resources.md` and `disks/README.md`.

### 17.3 Software

- MS-DOS 2.11 / 3.1, Concurrent DOS, UCSD p-System are documented M19
  operating systems [C].
- The DOS 3.20 image uses the uploaded Olivetti OEM Rev 3.27 system files and
  GW-BASIC Rev 3.16 (the period revision).
- `HELLO.BAS` is generated for the test image; `PEROS.BAS` and `HIPHOP.BAS`
  are period tokenized programs of unknown authorship from the uploaded set.

---

## 18. Known limitations and future work

### 18.1 Deliberate 1.0 boundaries

- **CPU**: 8088 base set only. NEC V20 extensions and 80186+ forms raise
  `UnimplementedOpcode`. No prefetch/BIU or cycle-accurate bus timing.
- **Memory**: 1 MB; no wait states, parity error, or EMS/expanded memory.
- **Video**: CGA text/graphics, Plantronics, 640×400 mono. No composite
  output, no 16-grey model, no full 6845 CRTC timing, no palette/intensity/
  blink rendering, no cursor overlay. 3DBh bit1 is the 640×400 select; the
  other 3DBh bits are documented but not interpreted. 3DEh/3DFh are modelled
  as latches.
- **Floppy**: 360 KB drives, raw/IMD images, DMA reads/writes, FORMAT TRACK.
  No 720 KB/1.2 MB formats, no copy protection, no data-address-mark storage,
  no motor/seek timing.
- **Keyboard**: PPI scancode + serial POST handshake. No key release,
  auto-repeat, Caps Lock, standalone modifiers, keypad (except `KP_Enter`),
  F11/F12, or Ctrl-Break from the window.
- **Serial/parallel**: only the keyboard UART handshake; no general RS-232 or
  Centronics device model.
- **Storage**: no SCSI/hard disk, no expansion box, no networking
  (10 NET/Econet).
- **Sound**: speaker gate is a stub.
- **Timing**: coarse PIT model; the iAPX ledger is diagnostic.
- **Media**: no flux-level or weak-sector modelling.

### 18.1.1 Implementation-level caveats

These are narrower than the scope boundaries above; they matter to anyone
extending the models:

- **DMA** register reads do not advance the shared byte flip-flop; the status
  register's TC bits are not cleared by reading port `0x08` (use
  `clear_tc(ch)`/master clear); mode bit 5 (decrement) is ignored; non-auto-init
  transfers reload count from base but leave the address wrapped. A masked
  channel 2 leaves an executing FDC command with no IRQ/timeout.
- **DMA verify** still performs a memory read (`read_byte`) and advances
  address/count, discarding the byte; it does not write memory.
- **FDC** `finish_read(tc=False)` still reports normal termination; the MSR RQM
  bit is always set outside reset; DOR bits 3 and 1-0 (DMA gate, drive select)
  and the motor bits are not interpreted; a `0x3F5` write during execution can
  start a new command and abandon the stream.
- **PIT** loads a new count immediately on write; mode-2's low pulse is not
  observable; BCD and hardware-gated modes are absent.
- **UART** IER is stored but no interrupt is generated; IIR is fixed `0x01`;
  the divisor latch has no timing effect; RX is unbounded.
- **CLI base64 detection** is a text/length heuristic. A raw image that happens
  to consist only of base64 characters and has a length divisible by 4 could be
  misdetected. `.b64` extensions are not required. `tools/disk.py` uses the
  extension instead, so the two differ.
- **Window faults** are caught in the Tk step callback and close the window
  with return code 0; the headless runner returns 3 for the same
  `UnimplementedOpcode`.
- **ROM writes** are not protected: the BIOS is copied into the same writable
  bytearray as RAM (tests use this deliberately to patch code).
- **Reset** clears the GPRs, CS/IP, flags, halt state, steps, and pending
  interrupts, but not DS/ES/SS, `cycles`, `last_cycles`, RAM, or device state.

### 18.2 Natural next steps

- V20 opcode extensions and an optional V20 machine profile.
- SCSI/hard-disk controller and expansion-box model.
- Cycle-accurate 8088/PIT/DMA timing and a real 4.77 MHz clock domain.
- Composite/16-grey video once the Hardware-Informationen or ROM evidence is
  available.
- More complete keyboard: key release, auto-repeat, Caps Lock, keypad,
  Ctrl-Break, and a persistent modifier state.
- 720 KB / 1.2 MB floppy formats and IMD re-encoding.
- Save-state/load-state and a debugger (instruction trace, breakpoints, port
  watchpoints).

---

## Appendix A — I/O port map

| Port(s) | Device | Notes |
|---|---|---|
| `000–00F` | 8237 DMA | address/count/mode/mask/status/temp |
| `081–083` | DMA page registers | channels 2/3/1, 4-bit page |
| `020–021` | 8259 PIC | command/status, IMR |
| `040–043` | 8253 PIT | ch0/1/2 data, control |
| `060–063` | 8255 PPI | 0x60 scancode, 0x61 control/self-test |
| `3D0–3D5` | 6845 CRTC | index/data (aliases 3D0/3D1) |
| `3D8` | CGA mode | |
| `3D9` | CGA colour | |
| `3DA` | CGA status | alternating retrace bits |
| `3DB` | M19 video control | bit1 640×400 [C]; other bits documented, not rendered |
| `3DD` | Plantronics ColorPlus | bit4 320×200×16, bit5 640×200×4, bit6 plane swap [S] |
| `3DE` | M19 mode select 2 | readable latch, reset-cleared [C] |
| `3DF` | M19 extension latch | write-only; reads `0xFF` [C] |
| `3F0–3F7` | µPD765 FDC | 3F2 DOR, 3F4 MSR, 3F5 data |
| `3F8–3FF` | 8250 UART | keyboard serial handshake |

All other reads return `0xFF`; all other writes are dropped [S].

## Appendix B — BIOS data-area fields used

| Address | Meaning |
|---|---|
| `0x417` | shift flags (right/left shift, Ctrl, Alt, Scroll, Num, Caps) |
| `0x418` | toggle flags |
| `0x41A` / `0x41C` | keyboard buffer head/tail |
| `0x41E...` | keyboard buffer entries |
| `0x449` | video mode |
| `0x44A` | text columns |
| `0x44C` | page size |
| `0x44E` | active page offset |
| `0x450` | cursor position |
| `0x480` / `0x482` | keyboard buffer start/end |

## Appendix C — FDC command quick table

| Code | Command | Params | Results |
|---|---|---:|---:|
| `03` | SPECIFY | 2 | 0 |
| `04` | SENSE DRIVE STATUS | 1 | 1 |
| `05` | WRITE DATA | 8 | 7 |
| `06` | READ DATA | 8 | 7 |
| `07` | RECALIBRATE | 1 | 0 |
| `08` | SENSE INTERRUPT | 0 | 2 |
| `09` | WRITE DELETED | 8 | 7 |
| `0A` | READ ID | 1 | 7 |
| `0C` | READ DELETED | 8 | 7 |
| `0D` | FORMAT TRACK | 5 | 7 |

DMA channel 2; IRQ6. `READ_TRACK`/SCAN raise [TBD].

## Appendix D — Glossary

- **BDA** — BIOS Data Area at `00400–004FF`.
- **BPB** — BIOS Parameter Block in a FAT boot sector.
- **CGA** — Color Graphics Adapter; 6845-based video.
- **DOR** — Digital Output Register, FDC port `3F2`.
- **DRQ/DACK** — DMA request/acknowledge handshake.
- **IMD** — Dave Dunfield's ImageDisk floppy-image format.
- **IRR/ISR/IMR** — PIC request/in-service/mask registers.
- **MSR** — FDC Main Status Register, port `3F4`.
- **PCN** — FDC present-cylinder number.
- **PPI** — 8255 Programmable Peripheral Interface.
- **TC** — DMA terminal count.
- **VRAM** — video RAM at `B8000`.

## Appendix E — Public API summary

Signatures are the stable surfaces used by the CLI, tools, and tests; private
helpers may change.

### Core

```python
M19()
M19.install_roms(bios: bytes, chargen_rom: bytes) -> None
M19.install_floppy(raw_image: bytes, drive: int = 0) -> None
M19.reset() -> None
M19.load(seg: int, off: int, code: bytes, **regs) -> None
M19.tick() -> bool
M19.run(max_steps: int = 100000) -> str

CPU(mem)
CPU.enable_ledger(ledger) -> Ledger
CPU.step() -> None
CPU.interrupt(vector: int) -> None
CPU.push(v) / CPU.pop() -> int
CPU.modrm(default_seg: str) -> tuple
CPU.get8(name) / CPU.set8(name, v)
CPU.getf(bit) / CPU.setf(bit, on)
CPU.fetch8() / CPU.fetch16() / CPU.fetch8s()

Memory()
Memory.pread8(addr) / pread16(addr)
Memory.pwrite8(addr, v) / pwrite16(addr, v)
Memory.phys(seg, off) -> int
Memory.read8(seg, off) / write8(seg, off, v)
Memory.read16(seg, off) / write16(seg, off, v)
Memory.load_bytes(seg, off, data)
Memory.set_ivt(vector, off, seg)
```

### Video and display

```python
Video(mem)
Video.port_read(port) / port_write(port, v)
Video.cursor_address() -> int
Video.is_text() / is_graphics() / hires_640x200() / hires400_active()
Video.fg_640() -> int
Video.resolution() -> (w, h, kind)
Video.vram() -> bytes
Video.plane(i) -> bytes
Video.pixel_640x400(x, y) -> int
Video.pixel_640x200(x, y) -> int
Video.pixel_320x200(x, y) -> int
Video.pixel_640x200x4(x, y) -> int
Video.colorplus_mode() -> "c16" | "c4hi" | None
Video.palette4() -> [bg, c1, c2, c3]   # indices into the 16 CGA colours

geometry(machine) -> (cols, rows)
text_rows(machine) -> list[str]
text_screen(machine) -> str
screen_description(machine) -> str

render_frame(machine) -> (w, h, rows)
write_frame(machine, path) -> (w, h)
ppm_bytes(frame) -> bytes
png_bytes(frame) -> bytes
```

### Organs

```python
PIC8259()
PIC8259.raise_irq(n) / highest() / ack() / eoi()
PIC8259.port_read(port) / port_write(port, v)

PIT8253(pic)
PIT8253.port_write(port, v) / port_read(port)
PIT8253.tick(ticks)

Keyboard(uart=None, pic=None)
Keyboard.enqueue(codes, spacing=None)
Keyboard.pump()
Keyboard.press(scancode)
Keyboard.self_test_done()
Keyboard.on_serial_tx(v) / on_line_init()
Keyboard.port_read(port) / port_write(port, v)

UART8250()
UART8250.rx_byte(b)
UART8250.port_read(port) / port_write(port, v)

DMA8237(mem)
DMA8237.port_read(port) / port_write(port, v)
DMA8237.write_byte(ch, b) -> bool
DMA8237.read_byte(ch) -> (b, tc)
DMA8237.tc_latched(ch) / clear_tc(ch)
DMA8237.refresh_pulse()
DMA8237.pump()
```

### Floppy

```python
FloppyDrive(cylinders=40, heads=2, sectors=9, sector_size=512)
FloppyDrive.insert(raw_image)
FloppyDrive.has_disk -> bool
FloppyDrive.read_sector(cyl, head, sector) -> bytes | None
FloppyDrive.write_sector(cyl, head, sector, data) -> bool
FloppyDrive.format_track(cyl, head, sectors, sector_size, fill) -> bool

FloppyController(pic, dma=None, drives=4)
FloppyController.port_read(port) / port_write(port, v)
FloppyController.exec_byte() -> int | None
FloppyController.executing -> bool
FloppyController.finish_read(tc) / finish_write(tc)
FloppyController.write_byte(b)
```

### Media and tools

```python
imd.parse(data) -> IMDImage
imd.parse_file(path) -> IMDImage
IMDImage.geometry() -> (ncyl, nhead, nsec, secsize)
IMDImage.to_raw_image(fill=b"\xF6") -> bytes
IMDImage.read_sector(cyl, head, sector) -> bytes | None

Disk(image)
Disk.entries() / find(name) / read(name)
Disk.add(name, data, attr=0x20) / remove(name)
Disk.add_file(path, name=None, attr=0x20) / extract(name, path)
Disk.free_clusters() / chain(first) / fat_get(c) / fat_set(c, value)

dosdisk.parse_bpb(boot) -> tuple
dosdisk.build_image(boot, files, timestamp=...) -> bytearray
dosdisk.write_b64(image, path)
dosdisk.build_dos320(root) -> bytearray

fat.root_dir(raw) / name83(name)
fat.find_root_entry(image, name) / hide_root_entry(image, name)

timing.ea_cycles(mod, rm) -> int
timing.estimate(op, ea=0, taken=True) -> int
timing.Ledger().record(op, cycles)
timing.Ledger.top(n=12) -> list[tuple]
```

### CLI helpers

```python
__main__.read_artifact(path) -> (bytes, "base64"|"raw")
__main__.load_floppy(path) -> bytes
__main__.blank_floppy(drive) -> bytes
__main__.install_second_drive(m, path)
__main__.save_disk(m, unit, path)
__main__.save_disks(m, args)
__main__.build_machine(args) -> M19
__main__.run(m, args) -> (last_frame, elapsed, reason)
__main__.parse_args(argv) -> argparse.Namespace
__main__.main(argv=None) -> int
```

---

*This reference manual describes the 1.0 emulator. When the hardware model
changes, update the relevant section and the corresponding test; the manuals
are part of the repository's source of truth.*
