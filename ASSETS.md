# Third-party M19 materials in this repository

The emulator's own code and documentation are MIT-licensed (see
[`LICENSE`](LICENSE)). This repository also keeps copies of original
Olivetti M19 firmware and software, and two M19 reference documents, so the
machine's software can be studied and preserved alongside the emulator.
**These materials are not ours, are not covered by the MIT licence, and
remain the property of their copyright holders.**

## Rights holders: removal on request

We don't need to host these copies. The emulator and its tests work
without them (tests that need them skip, and `tools/fetch_roms.py` downloads
the ROMs from the Internet Archive). If you hold the rights to any item below
and want it removed, please
[open an issue](../../issues/new?title=Removal%20request) or contact the
maintainer through their GitHub profile ([@telperion2025](https://github.com/telperion2025)).
We'll remove it promptly, no questions asked.

## What is included

| Path | What it is | Rights holder | Source |
|---|---|---|---|
| `roms/bios-27128.bin.b64`, `docs/Olivetti M19 BIOS EPROM damp/olivetti m19.BIN` | M19 BIOS, "Resident Diagnostics Rev 3.62", 16 KB | Olivetti | Internet Archive item `olivetti-m19-bios` |
| `roms/pcf3-2764.bin.b64`, `docs/Olivetti M19 BIOS EPROM damp/MBM2764-30 8514 107 AB PCF3.BIN` | PCF3 character generator, 8 KB | Olivetti | same item |
| `disks/M19GTK.IMD.b64`, `docs/getting to know the m19/` | "Getting to Know the M19" training diskette (MS-DOS 2.11 + tutorial) | Olivetti, Microsoft | olivrea.de (id 10739), archive.org `m19-gtk` |
| `disks/m19cust-*.b64`, `docs/Customer Test/` | M19 Customer Test diskette | Olivetti, Microsoft | olivrea.de (id 10735) |
| `docs/Drivers/` | Olivetti international keyboard driver disk | Olivetti, Microsoft | private collection |
| `docs/Dos disk 1/`, `docs/dos disk 2/` | Olivetti OEM MS-DOS 3.20 (Rev 3.27), GW-BASIC 3.16, OLIMENU, two GW-BASIC programs of unknown authorship | Olivetti, Microsoft, unknown | private collection |
| `disks/M19DOS320.b64` | Bootable image built from the DOS 3.20 files by `tools/mkdos320.py` | as above | built here |
| `docs/Olivetti-M19-Brochure.pdf` | Olivetti M19 technical brochure, Cod. 39552, March 1986 | Olivetti | esocop.org |
| `docs/33044.pdf` | Total Hardware '99 / Micro House M19 motherboard card | Micro House | theretroweb.com |

The archive.org item's metadata files (torrent, XML, SQLite) are
deliberately not kept here.

## Not included

The Intel iAPX handbooks, the Olivetti M21/M24 Theory of Operation, and the
Faraday/Proton datasheets are cited in [`resources.md`](resources.md) with
their sources but are not committed (`docs/*.pdf` is git-ignored).

The optional Paku Paku demo disk, `disks/M19PAKU.img`, is not committed
either (`disks/*.img` is git-ignored). Build it locally with
`tools/mkpaku.py` from the public-domain Paku Paku 1.6 files and the DOS
3.20 image.

## Fetching the ROMs instead

```bash
python3 tools/fetch_roms.py                 # downloads from archive.org, verifies SHA-1
python3 tools/fetch_roms.py --from-dir DIR  # or use copies you already have
python3 tools/fetch_roms.py --gtk PATH_OR_URL  # also install the GTK disk
```

Existing files with the right checksum are left alone, so this does nothing
in a full checkout.

## Third-party open-source code

- [`third_party/glabios/`](third_party/glabios/): GLaBIOS 0.4.2 ROMs, GPLv3,
  kept as a reference PC/XT BIOS. Not Olivetti firmware.
