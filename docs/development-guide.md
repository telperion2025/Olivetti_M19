# M19 Emulator — Development Guide

This guide is for changing the emulator: adding a device, fixing a boot
regression, extending the CLI, or preparing a release. It records the working
method that produced the 1.0 machine, so future changes keep the same evidence
standard.

Read the [reference manual](reference-manual.md) first for the architecture and
the [project history](project-history.md) for why the models look the way they
do. Practical usage is in the [user manual](user-manual.md).

---

## 1. Environment and test loop

```bash
cd m-19
python3 -m unittest discover -s tests          # full suite
python3 -m unittest tests.test_fdc -v          # one subsystem
python3 -m unittest tests.test_boot.TestDos320GWBASIC -v
python3 tools/bench.py                         # throughput
```

The full suite is the commit gate: **252 tests, 5 skipped** on the reference
checkout. The five `TestRoms` tests need decoded raw `.bin` ROMs; the committed
`.b64` artifacts are enough for everything else.

When iterating on a boot bug, run the smallest probe that reproduces it, not
the whole 8M-step boot. The test helpers in `tests/test_boot.py` show how:

- `_decode(path)` decodes a `.b64` artifact;
- `_run_to(m, marker, limit)` ticks until text appears (with safe BIOS-loop
  fast-forwards that do not change emulator state);
- `_enter(m)`, `_type_text(m, text)`, `_type_queue(m, text)` inject keys.

`_type_queue` uses the paced keyboard queue; use it for anything involving
shift or multi-byte sequences. `press` is for a single raw scancode.

### 1.1 Useful one-off probes

```python
from m19 import M19
from m19.display import text_screen

m = M19()
m.install_roms(bios_bytes, chargen_bytes)
m.install_floppy(raw_360k_bytes)
m.reset()
for _ in range(8_000_000):
    m.tick()
print(text_screen(m))
```

Port tracing without editing the emulator:

```python
orig = m.fdc._run
def traced(code, params):
    print(f"FDC {code:02X} {params}")
    return orig(code, params)
m.fdc._run = traced
```

Keyboard/port-0x60 tracing:

```python
orig = m.kbd.port_read
def traced(port):
    v = orig(port)
    if port == 0x60:
        print("IN 0x60 ->", hex(v), "ISR", hex(m.pic.isr))
    return v
m.kbd.port_read = traced
```

These monkeypatches are for investigation only; do not leave them in tests.

---

## 2. Architecture rules

1. **Execute the real ROM.** Do not replace BIOS behaviour with a Python stub
   unless the device itself is the boundary (for example the PPI/UART
   registers). The BIOS INT 09/10/13/16 paths do real work and should stay
   real.
2. **Model the bus, not the application.** The emulator supplies registers,
   timing, and IRQs. DOS and GW-BASIC behaviour emerges from the real code.
3. **Fail loudly on unknowns.** Raise `UnimplementedOpcode`, `PITError`, or
   `FloppyError` for unsupported modes. A plausible-but-wrong value is worse
   than a clear fault.
4. **Keep the hot path cheap.** The CPU fetch, PIC check, and PIT tick are the
   performance-critical paths. Optional diagnostics must be zero-cost when
   disabled (see `CPU.enable_ledger`).
5. **Document the confidence.** Use `[C]`, `[S]`, `[TBD]` in code comments,
   tests, and docs. Cite the ROM address, datasheet behaviour, or source.
6. **Tests are the commit gate.** A code change without a regression test is
   incomplete; a historical claim without a source is not `[C]`.

---

## 3. Adding or changing a device

### 3.1 Wiring

1. Implement the device in `m19/` with a small, explicit register model.
2. Construct it in `M19.__init__` and connect callbacks (PIT→DMA refresh,
   UART→keyboard, DMA→FDC) only where the real machine wires them.
3. Add its port range to `M19.port_in`/`port_out`. Keep the ranges disjoint.
4. If it generates interrupts, call `pic.raise_irq(n)` at the point the real
   device asserts the line; do not invent a timer in the CPU.
5. If it is serviced periodically, hook it into `tick()` without disturbing the
   PIT/PIC ordering. Document the new order in the reference manual §5.3.
6. If it uses DMA, add a transfer path in `dma.pump()` and make sure terminal
   count, masked channels, and result-phase callbacks are handled.

### 3.2 Tests

Add tests at the device boundary first, then an integration test if the boot
path changes. Every test should state its source or the reason for the expected
value. For a boot regression, add a test that fails on the old behaviour and
passes on the fix; keep the probe bounded (markers, step caps, fast-forwards).

Test files by subsystem:

| Subsystem | File |
|---|---|
| CPU/flags/traps | `tests/test_cpu.py`, `tests/test_edge.py`, `tests/test_regress_m51b2.py` |
| Memory/machine | `tests/test_video.py` (`TestMachine`), `tests/test_cpu.py` |
| Video/frame | `tests/test_video.py`, `tests/test_frame.py` |
| FDC/DMA | `tests/test_fdc.py` |
| Keyboard/UART | `tests/test_live.py`, `tests/test_regress_m51b2.py` |
| ROM/BIOS boot | `tests/test_rom.py`, `tests/test_boot.py` |
| Media/FAT | `tests/test_imd.py`, `tests/test_disk.py`, `tests/test_dosdisk.py` |
| CLI | `tests/test_cli.py` |
| Timing | `tests/test_timing.py` |

### 3.3 Documentation

Update, in order:

1. `docs/reference-manual.md` — the register map, model, API, and limitations.
2. `docs/user-manual.md` — only if the user-facing workflow changed.
3. `docs/project-history.md` — if the change is a milestone or a notable bug.
4. `resources.md` — if new provenance or a new source was used.
5. The test inventory/count in the reference manual §16.

If a decode was involved, write a `step-*.md` note with the ROM addresses,
observed values, hypotheses rejected, and the discriminating experiment. The
existing notes are the model for this.

---

## 4. Trace methodology

The project's recurring method:

1. **Reproduce the failure** with the smallest boot/probe and record the stop
   point (`CS:IP`, screen, HLT/idle pattern).
2. **Observe the bus**: log port reads/writes, interrupts, and the relevant
   memory writes. For the FDC, log `_run(code, params)` and result bytes; for
   the keyboard, log `port_read(0x60)` and `pic.isr`.
3. **Disassemble the ROM path** from the executing address. The BIOS is
   mirrored at `F0000–FFFFF`; `F000:xxxx` is physical `F0000 + xxxx`, and the
   ROM offset is `xxxx & 0x3FFF` in the first window. Capstone or a small
   disassembler is enough.
4. **Form a hardware hypothesis** (missing register, wrong IRQ, wrong flag),
   then design a test that distinguishes it from the alternatives.
5. **Fix the smallest layer** that explains the evidence. Do not patch the
   guest program or add a special case for one boot step.
6. **Add the regression test** and run the full suite.
7. **Record the decode** in `docs/step-*.md`; update the manuals if the model
   changed.

Useful ROM landmarks are in the reference manual §12.3. The project history
shows several hypotheses that were wrong (B021 relocation, keyboard matrix,
serial-first keyboard routing); the notes record them so they are not repeated.

### 4.1 Common traps

- **A boot symptom may be a CPU bug.** The `Divide overflow` was an 8-bit
  `DEC` clobbering CF, not a DOS or disk bug.
- **A device may be read by several handlers in one IRQ.** The port-0x60
  scancode must latch across the GW-BASIC → DOS → BIOS chain. A FIFO that pops
  on every read looks correct in isolation and breaks interactive GW-BASIC.
- **A test can be a false positive.** `GWBASIC HELLO` auto-runs `HELLO.BAS`, so
  it did not prove interactive input. Test the actual workflow.
- **IRQ polarity and source matter.** Serial `0x2A` handshake bytes must not
  raise IRQ1; a spurious IRQ1 turned into phantom null keys and a DOS Ctrl-C.
- **A masked DMA channel can hang an FDC command.** If a test hangs in
  execution phase, check the channel mask and terminal count.

---

## 5. Artifact and provenance rules

- **Never commit raw binary artifacts through a text/file API that may expand
  or truncate bytes.** Commit base64 `.b64` files and verify by directory
  listing (blob SHA + size), not by fetching content.
- Keep provenance in `resources.md` and `disks/README.md`; include source URL,
  retrieval date, checksum (where available), and any MD5 match against an
  independent upload.
- IMD inputs are decoded to raw for emulation. `--save-disk*` and
  `tools/disk.py --out` write raw unless the output ends in `.b64`; IMD is not
  re-encoded.
- Do not overwrite a `.b64` source with a raw saved image. Use a separate
  output path.
- Rebuild `disks/M19DOS320.b64` only with `tools/mkdos320.py`; the builder is
  deterministic and `tests/test_dosdisk.py` checks the committed image against
  a fresh build.

---

## 6. CLI and API changes

- Add a flag in `m19/__main__.py` with a clear default and help string.
- Wire it in `build_machine`/`run`; keep headless and window paths consistent.
- Add a subprocess test in `tests/test_cli.py` for user-visible behaviour.
- If it changes media handling, decide explicitly whether saving is raw,
  base64, or IMD; document it in the user manual.
- Keep `main()` exit codes: 0 success, 2 configuration/input error, 3 emulator
  fault. Window faults currently close with 0; if that changes, update both the
  implementation and the manual.

---

## 7. Performance work

Measure before changing:

```bash
python3 tools/bench.py
python3 tools/timing.py --steps 2000000
```

- `bench.py` reports a tight `JMP` loop and a BIOS+disk boot rate.
- `timing.py` reports the diagnostic iAPX mix; it does not drive the PIT.
- Keep the default interpreter path free of optional checks; attach diagnostics
  by wrapping `_exec` as `enable_ledger` does.
- The PIT's 4-cycles-per-tick relationship and the BIOS rate tests are the
  timing oracle. Do not "improve" the cycle model without re-running the POST
  rate tests and the boot suite.
- PyPy is the cheapest interpreter-level speedup; a dispatch-table core is the
  structural change.

---

## 8. Release checklist

Before declaring a milestone or cutting a release:

1. `python3 -m unittest discover -s tests` — all green (expected 5 `TestRoms`
   skips).
2. `python3 tools/bench.py` — record the host and rate.
3. Boot both images:
   - `python3 -m m19 --no-autoexec --steps 8000000` → `A>`;
   - `python3 -m m19 --disk disks/M19DOS320.b64 --window` → Enter, Enter,
     `GWBASIC`, `RUN "HELLO"`.
4. Exercise the writable floppy path:
   - `--disk-b work.img --save-disk-b work.img --window`;
   - `FORMAT B:` then `COPY HELLO.BAS B:`;
   - confirm `tools/disk.py list work.img` shows the file.
5. Check `--frame` output for text and 640×400 modes.
6. Update:
   - `README.md` status/test count;
   - `ROADMAP.md` milestone entry;
   - `machines-catalog.md` status;
   - `docs/reference-manual.md` test inventory/limitations;
   - `docs/project-history.md` if the milestone is historically notable.
7. Commit with a message that states the user-visible change and the test
   count. Do not push binary artifacts without the base64/size verification.

---

## 9. Where things live

```
m-19/
  m19/                 emulator package (see reference manual §2)
  tools/               user/developer tools
  tests/               unittest suite
  roms/                BIOS + chargen (.b64) and provenance
  disks/               disk images (.b64) and provenance
  docs/
    README.md          documentation index
    user-manual.md     running the emulator
    reference-manual.md architecture and API
    project-history.md milestone/bug narrative
    development-guide.md  this file
    design-spec.md     original scope/decisions
    step-*.md          decode/trace notes
    dos320/            rebuilt DOS 3.20 image provenance
  resources.md         source ledger (root of m-19/)
```

The root `ROADMAP.md` and `machines-catalog.md` track the wider Olivetti
project; the M19's own truth is in this folder.
