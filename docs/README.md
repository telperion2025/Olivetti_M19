# M19 Documentation

This folder is the documentation set for the Olivetti M19 emulator. Start with
the manual that matches your job:

| Document | Read it for |
|---|---|
| [`../README.md`](../README.md) | Short project overview, quick start, status |
| [`user-manual.md`](user-manual.md) | Running the emulator: CLI, window, disks, DOS, GW-BASIC, tools, troubleshooting |
| [`reference-manual.md`](reference-manual.md) | Architecture, port/memory maps, device models, APIs, formats, tests, provenance |
| [`development-guide.md`](development-guide.md) | Changing the emulator: device wiring, trace method, artifacts, testing, release checklist |
| [`project-history.md`](project-history.md) | How the emulator was built, milestone by milestone, and the bugs that shaped it |
| [`design-spec.md`](design-spec.md) | The original documented-reconstruction scope and decisions |
| [`../resources.md`](../resources.md) | Source ledger: hardware facts, ROM/disk provenance, URLs, confidence marks |
| [`step-plan-m51.md`](step-plan-m51.md) | The M5.1 step plan and phase breakdown |
| `step-*.md` (this folder) | Detailed decode/trace notes for each boot milestone |
| [`brochure-39552-transcription.md`](brochure-39552-transcription.md) | Olivetti March 1986 technical brochure transcription |
| [`app086-acorn-m19-transcription.md`](app086-acorn-m19-transcription.md) | Acorn M19 APP086 manual transcription |
| [`dos320/README.md`](dos320/README.md) | The rebuilt DOS 3.20 + GW-BASIC image |

## Reading paths

**New user**

1. `../README.md` — what it is and how to start.
2. `user-manual.md` §3–§8 — boot, window, disks, GW-BASIC, screenshots.
3. `user-manual.md` §11 — troubleshooting.

**Maintainer or auditor**

1. `reference-manual.md` §1–§5 — system, CPU, memory, machine/port bus.
2. `reference-manual.md` §6–§13 — video, organs, FDC, ROM, media.
3. `reference-manual.md` §16–§18 — tests, provenance, limitations.
4. `development-guide.md` — device/trace/testing/release workflow.
5. `project-history.md` — why the models look the way they do.
6. The relevant `step-*.md` note for a specific hardware behaviour.

**Historian**

1. `../resources.md` — sources and confidence.
2. `brochure-39552-transcription.md` and
   `app086-acorn-m19-transcription.md` — period specifications.
3. `project-history.md` — what was confirmed by executing the ROM.

## Confidence marks

The project uses three marks in code comments, manuals, and step notes:

- **[C]** — confirmed by at least two agreeing sources, byte-level evidence, or
  executing the real ROM/DOS code.
- **[S]** — single source, a documented inference, or a deliberate
  simplification.
- **[TBD]** — unknown, deferred, or awaiting a source. The code raises or the
  manual says so rather than guessing.

## Keeping the documentation current

When a hardware model or CLI surface changes:

1. Update the relevant section of `reference-manual.md` (and the user-facing
   command/workflow in `user-manual.md` if it changed).
2. Add the corresponding regression test and update the test inventory in
   `reference-manual.md` §16 if the count or coverage changes.
3. If the change is historically interesting, add a short entry to
   `project-history.md` and a `step-*.md` note when a decode was involved.
4. Keep `../resources.md` as the source ledger; do not put new provenance only
   in a manual.

The manuals describe the 1.0 emulator. The five `TestRoms` skips are expected
when only the committed `.b64` ROMs are present; see the user manual §2.3.
