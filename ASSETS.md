# Firmware, disks and reference documents

The emulator's own code and documentation are MIT-licensed (see
[`LICENSE`](LICENSE)). The original Olivetti firmware, the Olivetti and
Microsoft software disks, and the scanned manuals and datasheets the project
was built from are copyrighted by their owners and **are not distributed in
this repository**. You need your own copies to boot the emulator.

The paths below are git-ignored, so local copies stay out of commits.

## ROMs (required to run)

| Path | What it is | Source |
|---|---|---|
| `roms/bios-27128.bin.b64` | Olivetti M19 BIOS, "Resident Diagnostics Rev 3.62", 16 KB | Internet Archive item `olivetti-m19-bios`, file `olivetti m19.BIN` |
| `roms/pcf3-2764.bin.b64` | PCF3 character generator, 8 KB | same item, file `MBM2764-30 8514 107 AB PCF3.BIN` |

Fetch and verify both with:

```bash
python3 tools/fetch_roms.py                 # downloads from archive.org
python3 tools/fetch_roms.py --from-dir DIR  # or use copies you already have
```

The script checks each file's SHA-1 and writes it base64-encoded where the
emulator expects it. Raw `.bin` files work too with `--bios`/`--chargen`.

## Disk images

| Path | What it is | Source |
|---|---|---|
| `disks/M19GTK.IMD.b64` | "Getting to Know the M19" training diskette (default boot disk) | olivrea.de software page (download id 10739) or archive.org item `m19-gtk` |
| `disks/M19DOS320.b64` | Rebuilt Olivetti OEM MS-DOS 3.20 + GW-BASIC 3.16 image | Built locally with `tools/mkdos320.py` from your own DOS 3.20 disk files in `docs/Dos disk 1/` |
| `disks/M19PAKU.img` | Paku Paku demo disk (optional) | Built locally with `tools/mkpaku.py` from the public-domain Paku Paku 1.6 files and your DOS image |

Install the GTK disk from a downloaded `.IMD` file or a URL with:

```bash
python3 tools/fetch_roms.py --gtk path/to/M19GTK.IMD
```

## Tests and CI

Tests that need the ROMs or disks skip when the files are missing. CI runs
`tools/fetch_roms.py` before the suite, so the ROM tests run there. If the
repository variable `M19_GTK_URL` is set to a download URL for the GTK
`.IMD`, CI installs it too and runs the disk and DOS boot tests. The
DOS 3.20 tests run only on machines that have the local DOS 3.20 files.

## Reference documents

The datasheets, manuals and brochure used during development are cited in
[`resources.md`](resources.md) with their sources. Keep local copies in
`docs/` if you like (`docs/*.pdf` is ignored).

## Third-party code that is included

- [`third_party/glabios/`](third_party/glabios/): GLaBIOS 0.4.2 ROMs, GPLv3,
  kept as a reference PC/XT BIOS. Not Olivetti firmware.
