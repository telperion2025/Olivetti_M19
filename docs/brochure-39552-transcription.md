# Transcription: Olivetti M19 technical brochure, Cod. 39552 (Stampa 3-86)

Source: *Caratteristiche tecniche — PERSONAL COMPUTER M19*, Olivetti, March
1986, Cod. 39552, printing 3-86. Obtained from Esocop
(https://www.esocop.org/docs/Olivetti-M19-Brochure.pdf), a 4-page 200-dpi
scan. Transcribed page-by-page with a vision model; images-only sections are
marked. Confidence: the printed numbers below are [C] (primary source); the
vision transcription itself is [S] (spot-check against the PDF if a number is
load-bearing).

---

## Page 1

Cover: **olivetti — Caratteristiche tecniche — PERSONAL COMPUTER M19**.
Photo of the M19: system unit with monitor on top, keyboard on coiled cable.
(On-screen demo: a "Total Sales" graph.)

## Page 2 (prose + general characteristics)

> Chi pensi che il personal computer sia una "scatola nera" che serve solo a
> pochi specialisti ... non conosce ancora il personal computer Olivetti M19.
> Così facile da capire, da usare, da espandere e da configurare, da essere il
> punto di partenza ideale tanto per chi voglia cominciare a lavorare con un
> personal, quanto per un'intera classe di studenti. ...

> Unico nella sua classe, Olivetti M19 è il primo personal computer da tavolo
> che unisce le dimensioni ridotte alle alte prestazioni. Le sue caratteristiche
> principali sono: processore a 16 bit 8088, con frequenza di clock 4,77 MHz —
> che può, in opzione, essere aumentata a 8 MHz; memoria di base del sistema
> 256 KB, espandibile a 640 KB direttamente sulla motherboard.

**CARATTERISTICHE GENERALI** [C]
- CPU a 16 bit 8088 (4,77/8 MHz frequenza di clock)
- 256 KB RAM espandibile a 640 KB
- unità floppy disk slim size da 360 KB
- controller video grafico e alfanumerico
- interfaccia seriale TTY (RS 232 C/V 24)
- interfaccia parallela (Centronics)
- **due slot di espansione interna più box di espansione esterna con uno slot
  I/O** — this RESOLVES the Wikipedia ("two miniature slots") vs Esocop
  ("3 ISA slots") conflict: 2 internal + 1 external = 3 total [C]

**OPZIONI GENERALI** [C]
- kit doppia frequenza (the dual-speed kit)
- box di espansione con uno slot I/O per piastre full size industry standard
- espansione memoria
- unità interna hard disk da 10 MB
- piastre per collegamento in rete locale (LAN)
- interfaccia seriale aggiuntiva
- interfaccia mouse
- adattatore TV

## Page 3 (peripherals + video) [C]

**Dispositivi memoria**
- unità floppy disk slim size da 360 KB (**MFE 1920**): 5,25in, due lati/doppia
  densità; tempo medio di accesso (settling incluso) 93 ms; trasferimento
  250 Kbit/s; densità 48 tracce/pollice
  — RESOLVES the 1000bit "320 KB" discrepancy: the drive is 360 KB [C]
- unità hard disk slim size da 10 MB (**HDE 1910**): 1 piatto 3,5in, 2 teste;
  accesso medio 96 ms; trasferimento 5 Mbit/s; 600 tracce/pollice; traccia a
  traccia 18 ms; 306 tracce; **piastra controller: tipo SCSI**
  — confirms SCSI (Micro House's "IDE" label for CN5 was wrong [S-vs-C])

**TASTIERA**: industry standard, 86 tasti, layout famiglia PC Olivetti;
cavo a spirale staccabile 1,2 m; feedback tattile, basso profilo, tasti
scolpiti, inclinazione.

**VIDEO** — THE SECTION THAT MATTERS [C]:
- **Video monocromatico**: 12 in; 80x25, 40x25 caratteri; risoluzioni grafiche
  (pixel): **640x400**, 640x200, 320x200; regolazioni contrasto/luminosità;
  superficie antiriflesso; **fosforo verde P39**; **16 "shades of grey"**
- **Video a colori**: RGB monitor 14 in; 80x25, 40x25 caratteri; risoluzioni
  grafiche: 640x200, 320x200 (NO 640x400 in colour); 16 colori

Consequences for the emulator model:
1. **640x400 is a MONOCHROME-ONLY mode** [C] — matches the M5.1a design
   (mono-strap + 3DBh enable = hi-res path) and the J1/J2 display straps.
2. The brochure does NOT document the 3DBh register or the 640x400 memory
   layout (marketing level). M5.1c still needs Hardware-Informationen
   04/071/M19/2.87 for the exact bit/pixel encoding.
3. **"16 shades of grey" raises a real question [TBD]:** a mono 640x400 mode
   advertising 16 grey levels suggests multi-level pixels (4-bit grey?), which
   does not fit the 32 KB Plantronics-style window at B8000 without paging.
   The M5.1a model (1 bit/pixel, 2 planes) may be an under-model of the real
   mode. Flagged; needs the Hardware-Informationen or the ROM dump.

## Page 4 [C]

Software: MS-DOS (marchio Microsoft), Concurrent DOS (Digital Research),
**UCSD p-System**: PASCAL, FORTRAN, TURTLE GRAPHICS, RUN TIME.

Caratteristiche elettriche: 90-132 V, 50-60 Hz; 180-264 V, 50-60 Hz.

Dimensioni: unità base 322 x 82 x 382 mm; video 305 x 240 x 310 mm; tastiera
466 x 28 x 195 mm; box di espansione I/O 135 x 82 x 382 mm.

Condizioni ambientali: on 10-40°C / off 5-45°C; umidità on 10-95% / off 5-95%.
Produzione di calore: 477,7 BTU/ora. Rumorosità: 33 dBA massimo.

Ing. C. Olivetti & C., S.p.A. — Ivrea. **Cod. 39552 (Stampa 3-86)**.
"Con riserva di variazione delle caratteristiche tecniche."
