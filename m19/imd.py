# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""ImageDisk (.IMD) floppy image parser — M19 M5.1b.

Format reference: Dave Dunfield's ImageDisk 1.18 spec, verified empirically
against the real "M19 Getting to Know" dump (disks/M19GTK.IMD, olivrea.de
download id 10739, identical content to archive.org item m-19-gtk):

  ASCII comment header, terminated by 0x1A.
  Then one TRACK RECORD per formatted track (unformatted tracks are simply
  absent), each:
    1 byte  MODE       0=500 kbps FM, 1=300 kbps FM, 2=250 kbps FM,
                       3=500 kbps MFM, 4=300 kbps MFM, 5=250 kbps MFM
    1 byte  CYLINDER
    1 byte  HEAD       bit 7 set => a per-sector head map follows the
                       sector-numbering map (same length)
    1 byte  NSECTORS
    1 byte  SECSZCODE  sector size = 128 << code
    N bytes sector-numbering map (physical order of the sectors on the track)
    [N bytes per-sector head map if head bit 7 set]
    then per sector, in the map's physical order, a DATA RECORD:
      type 0: sector unavailable (no data follows)
      type 1: normal data (NSECTORS*secsize bytes follow)
      type 2: compressed — all bytes one value (the value follows)
      type 3: normal data, "deleted data" address mark
      type 4: compressed + deleted data mark

Confidence: [C] — the parser consumes the real dump byte-exactly (355,731
bytes, 80 tracks) and the decoded image carries a valid MS-DOS 2.x BPB
(OEM "Olivetti", media FDh, 512/2/1/2/112/720/2) and a readable FAT12
root directory.

NOTE the field order is MODE, CYL, HEAD, NSEC, SECSZ — the sector COUNT
comes before the sector SIZE code. Getting this backwards silently
misaligns the sector map (learned the hard way on this very file).
"""

MODE_NAMES = {
    0: "500 kbps FM", 1: "300 kbps FM", 2: "250 kbps FM",
    3: "500 kbps MFM", 4: "300 kbps MFM", 5: "250 kbps MFM",
}


class IMDError(Exception):
    pass


class IMDTrack:
    def __init__(self, mode, cylinder, head, sector_map, sectors,
                 secsize, head_map=None):
        self.mode = mode
        self.cylinder = cylinder
        self.head = head
        self.sector_map = sector_map      # physical order -> sector number
        self.sectors = sectors            # sector number -> bytes (or None)
        self.secsize = secsize            # 128 << code, kept explicit
        self.head_map = head_map           # sector number -> physical head

    @property
    def sector_size(self):
        return self.secsize

    @property
    def missing(self):
        return sorted(n for n, d in self.sectors.items() if data_missing(d))


def data_missing(data):
    return data is None


class IMDImage:
    def __init__(self, comment, tracks):
        self.comment = comment
        self.tracks = tracks             # list[IMDTrack]

    @property
    def cylinders(self):
        return sorted({t.cylinder for t in self.tracks})

    @property
    def heads(self):
        return sorted({t.head for t in self.tracks})

    def track(self, cyl, head):
        for t in self.tracks:
            if t.cylinder == cyl and t.head == head:
                return t
        return None

    def read_sector(self, cyl, head, sector):
        """Return the sector payload, or None if unavailable/unformatted."""
        t = self.track(cyl, head)
        if t is None or sector not in t.sectors:
            return None
        return t.sectors[sector]

    def geometry(self):
        """(ncyl, nhead, nsec, secsize) if uniform, else raises."""
        nsec = {len(t.sector_map) for t in self.tracks}
        ssz = {t.sector_size for t in self.tracks}
        if len(nsec) != 1 or len(ssz) != 1:
            raise IMDError("non-uniform geometry")
        return (len(self.cylinders), len(self.heads), nsec.pop(), ssz.pop())

    def to_raw_image(self, fill=b"\xf6"):
        """Decode to a flat PC-order image (cyl, head, sector 1..n).

        A 40-cyl/2-head/9x512 MFM dump yields the standard 360 KB raw image
        the M19 floppy controller path (M5.1b) will consume. Unformatted or
        unavailable sectors are padded with F6h (the standard MFM filler).
        """
        ncyl, nhead, nsec, ssz = self.geometry()
        out = bytearray()
        for cyl in range(max(self.cylinders) + 1):
            for head in range(max(self.heads) + 1):
                t = self.track(cyl, head)
                for s in range(1, nsec + 1):
                    data = t.sectors.get(s) if t else None
                    out += (data if data is not None
                            else fill * ssz)
        return bytes(out)


def parse(data):
    """Parse an .IMD file given as bytes. Returns IMDImage."""
    if not data.startswith(b"IMD "):
        raise IMDError("not an ImageDisk file (missing 'IMD ' signature)")
    term = data.find(b"\x1a")
    if term < 0:
        raise IMDError("missing 0x1A header terminator")
    comment = data[:term].decode("latin-1")
    i = term + 1
    tracks = []
    while i < len(data):
        try:
            mode, cyl, head, nsec, sszcode = data[i:i + 5]
        except ValueError:
            raise IMDError(f"truncated track header at byte {i}")
        if mode > 5:
            raise IMDError(f"bad mode byte {mode} at {i} (misaligned track?)")
        if sszcode > 6:
            raise IMDError(f"bad sector-size code {sszcode} at {i}")
        i += 5
        smap = list(data[i:i + nsec])
        if len(smap) != nsec:
            raise IMDError(f"truncated sector map at byte {i}")
        i += nsec
        hmap = None
        if head & 0x80:
            hmap = list(data[i:i + nsec])
            i += nsec
        ssz = 128 << sszcode
        sectors = {}
        for s in smap:
            if i >= len(data):
                raise IMDError(f"truncated sector data record at byte {i}")
            stype = data[i]
            i += 1
            if stype == 0:
                sectors[s] = None
            elif stype in (1, 3):
                if i + ssz > len(data):
                    raise IMDError(f"truncated sector data at byte {i}")
                sectors[s] = bytes(data[i:i + ssz])
                i += ssz
            elif stype in (2, 4):
                sectors[s] = bytes([data[i]]) * ssz
                i += 1
            else:
                raise IMDError(f"unknown sector data type {stype} at byte {i-1}")
        tracks.append(IMDTrack(mode, cyl, head & 0x7F, smap, sectors,
                                ssz, hmap))
    if i != len(data):
        raise IMDError("trailing bytes after last track")
    return IMDImage(comment, tracks)


def parse_file(path):
    with open(path, "rb") as f:
        return parse(f.read())
