<p align="center"><img src="../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Station software: research for the project's own programs

Researched Dec 7, 2026, before any of the project's own decoders were written. It adds to [`DESIGN.md`](DESIGN.md)
(the chains and the proven decoders) and covers three questions: how to build the software well with an AI
assistant, what each of our own programs must do and how each is tested, and which tools and licences apply. Facts
that could change are dated; anything marked **to confirm** is checked again before it is relied on.

## 1. How the software is built (working with an AI assistant)

What the sources agree on, and the rule each one gives this project:

| Finding | Source | Rule for NGS |
|---|---|---|
| An assistant stops when work *looks* done; it needs a check it can run that says pass or fail, and its report should show the command and its output | Claude Code documentation, "Best practices" (checked Dec 7, 2026) | Every program has one test command, written in its README; every report quotes the command and its result |
| A reviewer that never saw the conversation is not swayed by the reasoning that produced the code; told to "find problems" it always finds some, so it is told to skip style | Same | High-stakes parts (error correction, orbit maths, anything that decides what is published) get a separate review against the spec, correctness only |
| Long work spread over many sessions fails when an agent tries too much at once, declares the project done early, or marks a feature finished after unit tests alone | Anthropic, "Effective harnesses for long-running agents" | One layer of one decoder per step; progress kept in files (the handoffs and `station/README.md`); "done" means it passed against a real or simulated signal, not only unit tests |
| Writing tests first suits agents, but a red test shows only that the agent saw a failure; agents have written tests that recompute their expected values with the code under test, so they can never fail | Simon Willison, "Red/green TDD"; Martin Fowler's site, "TDD inside the agent loop" | Expected values never come from our own code: they come from the specification, an independent program, or an output the developer approved |
| Test-first, spec-first discipline is reported to give much better results from coding agents | Agile Manifesto 25th-anniversary workshop report (The Register, Feb 20, 2026) | Each decoder starts as a short written specification (inputs, outputs, the clauses of the standard it follows), approved before code |

### The four test levels (every one of our decoders)

1. **The specification.** Known answers taken from the standard or the book: a published Mode S message and its
   CRC, the SGP4 verification cases, an AX.25 frame and its check sequence.
2. **Our own transmitter.** A small simulator, written from the same standard, makes the signal from known data,
   adds noise and a frequency error (fixed random seed, so every run is the same), and the decoder must give the data
   back. It also measures how much noise each decoder tolerates.
3. **Public recordings beside the proven decoder.** The same recording goes through the proven decoder (readsb,
   Dire Wolf, SatDump, goestools) and ours; a comparison script reports what each found.
4. **On the station, side by side.** Both decoders run on the same samples. Ours takes over only when the comparison
   meets its agreed mark over an agreed time, and the developer approves the switch.

Recordings are listed in `station/testdata/README.md` (source, licence, checksum, date) and downloaded by a script;
they are never committed (`*.iq`, `*.raw` and `*.wav` are already in `.gitignore`). Test settings that need a position
use a public reference point far from the station (the Royal Observatory, Greenwich), never the station's.

## 2. Language, tools and licences

| Choice | Why (checked Dec 7, 2026) |
|---|---|
| **Python 3.13**, as shipped with Debian 13 | Debian 13 "trixie" ships Python 3.13 (Debian release notes) |
| **NumPy** from Debian (`python3-numpy` 2.2.4 in trixie) | Signal work is done on whole arrays, at C speed; nothing installed with pip on the station |
| **C only for the few hot loops** (the Viterbi decoder shared by Meteor and GOES, possibly the Reed-Solomon decoder), compiled with gcc and called through `ctypes` (part of Python's standard library) | No build system or extra package; easy to test the same function in C and in plain Python against each other. Numba is not used: its trixie package is **to confirm**, and it would add a large dependency |
| **`unittest`** (standard library) | The upload already uses it, and GitHub's checks already run it |
| Samples from the radio through **`rtl_sdr`'s output** (a pipe or a file), not by linking the radio library into our code | Keeps our MIT-licensed code separate from the GPL radio driver; the same pipe can feed the proven decoder and ours at once |

**Licences.** Our code is MIT (`LICENSE.md`). So we write from the standards, books and papers, and use the GPL
programs only as separate programs to compare against, never copying their code: pyModeS (GPL-3.0), readsb
(GPL-3.0), Dire Wolf (GPL-2.0), SatDump (GPL-3.0). Programs under permissive licences may be studied and are credited
if an idea is taken from them: python-sgp4 (MIT, Debian `python3-sgp4` 2.22 in trixie), meteor_demod (MIT), goestools
(BSD-2-Clause), the original dump1090 (BSD-3-Clause). The book "The 1090 Megahertz Riddle" (2nd edition) is
CC BY-NC-SA 4.0: we learn from it and cite it, and copy nothing from it into the code.

## 3. Each program: what it does and how it is tested

### Pass prediction and scheduling (first; needs no radio)

- **Orbits from CelesTrak in the OMM format** (CSV or JSON). CelesTrak's usage policy (checked Dec 7, 2026): data
  changes once every 2 hours, so download once per change at most; CSV is about a third the size of JSON; requests for
  the old TLE format now return 404; machines must stop at once on any answer other than 200 (and wait at least 15
  minutes after a 500 or 503). Our fetcher keeps a cache and obeys this exactly. Satellites above catalogue number
  99,999 cannot be written as TLEs, which is another reason for OMM.
- **Our own SGP4**, written from "Revisiting Spacetrack Report #3" (Vallado et al., AIAA 2006-6753), then the
  coordinate steps to direction (azimuth and elevation) from the station. Tested against the published verification
  cases and against python-sgp4, which agrees with the reference code to within 0.1 mm.
- **Passes and the schedule:** rise, highest point and set above each chain's minimum elevation; conflicts settled
  by rule (for example, two Meteor passes at once); the result written as a schedule file the chains read.

### ADS-B (first decoder; nothing is published until ISED answers)

- 1090 MHz, pulse-position modulation at 1 Mbit/s, an 8 µs preamble, 56- or 112-bit messages with a 24-bit CRC
  (polynomial 0xFFF409). Steps: find preambles, decide bits, check the CRC (and repair a single wrong bit), read DF17
  messages, then the hourly statistics `DESIGN.md` allows (no callsigns, tracks or positions).
- Tests: the book's example messages; our own transmitter; the original dump1090's sample file
  (`testfiles/modes1.bin`, BSD-3-Clause, 2 MHz 8-bit samples) and our own recordings, compared with readsb, which can
  read a file or a pipe (`--ifile`, Debian 13 package).

### ISS packet radio (APRS)

- Bell 202 tones (1200 and 2200 Hz) at 1200 bit/s, HDLC framing with bit stuffing, AX.25 with its 16-bit check
  sequence. Only the daily count is published.
- Tests: our own transmitter; WA8LMF's TNC Test CD, the usual benchmark (Dire Wolf decodes about 1,000 frames from
  track 2), compared with Dire Wolf's `atest`. The CD is downloaded for tests, not committed (its terms are **to
  confirm**).

### ISS SSTV

- PD120 and Robot36 from J.L. Barber's "Proposal for SSTV Mode Specifications" (Dayton, 2000), written for anyone to
  use; the PD modes were published as "Public Domain" modes by their authors.
- Tests: our own encoder and decoder round trip; recordings of past ARISS events (kept for tests only, never
  published), compared with the proven decoder chosen in `DESIGN.md`.

### Meteor LRPT

- QPSK or offset QPSK at 72 or 80 thousand symbols a second (SatNOGS DB lists both for Meteor-M N2-4; the current
  modes are **to confirm** before each test), convolutional code (Viterbi), CCSDS frames, Reed-Solomon (255,223),
  then the image blocks (a JPEG variant). Standards: CCSDS 131.0-B (TM synchronization and channel coding), free from
  CCSDS.
- Tests: our own transmitter at every layer; our own pass recordings once the station runs, compared with SatDump
  (and meteor_demod, MIT, as a second reference). Public baseband recordings are scarce; SatNOGS's audio files cannot
  be decoded for these satellites.
- Found Dec 7, 2026 (all **to confirm** against a real recording, since the operator's format document could not be
  found online): two transmission modes are in use, 72k QPSK without interleaving, and 80k offset QPSK with an
  extra (convolutional) interleaver before Viterbi decoding; N2-2 also used differential coding (artlav's
  meteor_decoder README; an MIT FPGA class project report on LRPT, 2023, for N2-3 at 80k; SatNOGS DB lists 72k and 80k for N2-4,
  which has switched between them, usradioguy.com). The pictures are the MSU-MR channels by APID: 64 (0.5-0.7 um),
  65 (0.7-1.1 um), 66 or 68 (10.5-11.5 um); the APIDs in use have changed over time. The image blocks are 8 x 8
  JPEG-style (DCT, quantization with a quality factor in each packet, Huffman), described in J.-M. Friedt's FOSDEM
  2019 paper.
- Written Dec 7, 2026: `station/ccsds/`, the CCSDS layer shared with GOES (Viterbi, sync, derandomizing,
  Reed-Solomon).
- Found Dec 8, 2026, superseding the notes above where they differ: N2-3 and N2-4 now send 72k **offset** QPSK with
  **NRZ-M**, Reed-Solomon in the **conventional** basis, roll-off 0.5 (ccsds-meteor-lrpt-receiver's signal-spec.md, MIT,
  read from SatDump 1.2.2 and confirmed on a real N2-4 pass of Nov 21, 2026; agreeing with the URSI GA 2026 paper on
  Meteor reception and other 2026 receivers). Written the same day: `station/meteor/`, the whole decoder from samples to
  pictures (demodulator, frames, packets, images, command line). Not handled: the 80k interleaved mode (not in use).

### GOES HRIT (last; the hardest)

- 927 thousand symbols a second BPSK, rate-1/2 convolutional code (constraint length 7) with Reed-Solomon (255,223)
  interleaved by 4, root-raised-cosine filter with alpha 0.3 (NOAA OSPO and the National Weather Service), CCSDS
  frames, then LRIT/HRIT files (CGMS 03) and Rice-compressed images. It shares the Viterbi and Reed-Solomon code with
  Meteor.
- Tests: NOAA's sample `.lrit` files (for the file layer, published by NOAA); NOAA's software receiver comes with a
  noiseless test file (**to confirm** that it can be downloaded); our own recordings compared with SatDump and
  goestools.
- Found Dec 8, 2026 (goestools' source, BSD-2, read for facts only; NOAA OSPO's HRIT/EMWIN broadcast page): HRIT is
  BPSK at 927,000 symbols a second on 1694.1 MHz; the frame bits are **NRZ-M** coded before the convolutional code
  (as on Meteor); the code's G2 symbol is **not inverted** (goestools: polynomials 0x4F, 0x6D, as on Meteor);
  Reed-Solomon in the CCSDS **dual** basis (goestools' table matches ours). So the Meteor receiver's frame path
  (`station/meteor/ngs_meteor/receive.py` with `nrzm=True, dual=True, invert_g2=False`) fits GOES once a BPSK
  demodulator feeds it. goestools filters with roll-off 0.5 where NOAA gives 0.3 (to confirm which works better on our
  recordings).
- Plan for GOES (Dec 8, 2026): (1) a BPSK demodulator (carrier from the 2nd power, clock from the envelope, phase from
  the 2nd power; its half-turn ambiguity is removed by NRZ-M), into the existing frame path; (2) speed: GOES runs
  without a break at about 464,000 decoded bits a second, so the Reed-Solomon decoder moves to C as the Viterbi
  decoder did, and the whole chain is measured against real time on the station's processor; (3) the file layer (LRIT
  and HRIT headers, CGMS 03; NOAA's own header types); (4) Rice decompression (CCSDS 121.0), in C; (5) the full-disk
  pictures from their segments, and the products the site publishes.
- Done Dec 8, 2026: step (1), and the parallel demodulator for step (2) (`station/goes/`).
- Found Dec 8, 2026 for steps (3) and (4) (NOAA, "LRIT Mission Specific Data", the copy goestools links; goestools'
  header definitions, BSD-2, for facts only; all **to confirm** on a real stream):
  - GOES VCDUs have **no insert zone**: 6-byte header, the M_PDU header (first-header pointer, 11 bits; 2047 = no
    header), then 884 bytes of packets (Meteor: a 2-byte insert zone and 882). Fill VCDUs are virtual channel 63.
  - Each packet's data ends with a 2-byte CRC: x^16 + x^12 + x^5 + 1, started at all ones for each packet, over the
    data only. Sequence flags: 1 first, 0 middle, 2 last, 3 a whole file in one packet. NOAA's note says the
    packet length counts the CRC in one place and not in another: goestools reads it as counting the CRC (the CRC
    covers length - 2 bytes), and so does ours; to check on a real stream. The CRC is the catalogue's
    CRC-16/CCITT-FALSE ("123456789" gives 0x29B1). APID 2047 is an idle packet.
  - A file's first packet starts with a 10-byte transport header: a 16-bit counter, then the file's length in bits
    (64 bits, before decompression).
  - Rice compression (image files only, when the image structure header's compression field is 1) is applied to
    each packet's data on its own, before the packets are joined; its parameters are in header type 131: flags
    (default 49), pixels per block (default 16), scan lines per packet (default 1). 49 is read here as the SZIP
    options "nearest-neighbour preprocessing, most significant byte first, the k = 13 option": confirmed by the
    option names in libaec's szlib.h (NN 32, MSB 16, ALLOW_K13 1). goestools adds the "raw" option (128: no block
    header) and gives the decoder one line's columns as the scan-line width, so each packet is one reference sample
    interval.
  - Header types: 0 primary (16 bytes: type, length, file type, total header length, data length in bits),
    1 image structure (9: bits per pixel, columns, lines, compression), 2 navigation, 3 data function,
    4 annotation, 5 time stamp, 6 ancillary text, 7 key, 128 segment identification (image id, segment number,
    start column and line, maximum segment, column and line), 129 NOAA LRIT header (product id, sub-id, parameter,
    NOAA compression), 130 header structure record, 131 Rice, 132 DCS file name.
  - Test oracle for Rice: libaec 1.1.2 (BSD-2, Debian's libaec-dev), run beside ours in the tests; five lines it
    coded are kept as known answers. The coding rules were checked in CCSDS 121.0-B-3 itself (Dec 8, 2026): for
    samples of 5 to 8 bits the zero-block ID is 0000, second extension 0001, the plain FS code 001, k = 1 010 and so
    on, no compression 111; the zero-block run table with ROS at 00001; a block with the reference sample carries
    J - 1 coded samples.
- Done Dec 8, 2026: steps (3) and (4), the file layer and Rice decompression (`station/goes/`). Still to confirm on
  a real stream: the packet length, more than one line per packet (header 131's third field; ours refuses it), and
  the transport header's length field for compressed images (not used by ours). Next: step (5).

### Later: the meteor radar and the sky camera

- **Radar:** a spectrogram of a narrow band around the distant carrier; an echo is a short rise above the noise.
  Tested against hand-marked echoes, then counts compared with published radio meteor counts (RMOB) on shower nights.
- **Sky camera:** designed when its parts are in hand (`DESIGN.md`, "The additions").
- **Sky-quality sensor (decided Dec 11, 2026: an Adafruit TSL2591 on the sky camera's Raspberry Pi, over I2C; written
  with the sky camera's program, after the first order).** Facts checked Dec 11, 2026:
  - The TSL2591 (ams datasheet, Apr 2013): gain 1x, 25x, 428x or 9876x; integration 100 to 600 ms in 100 ms steps; at
    most 36,863 counts at 100 ms and 65,535 at 200 ms and more; a dark count of up to 25. Adafruit's library turns the
    two channels (full spectrum CH0, infrared CH1) into lux with counts per lux = time (ms) x gain / 408 and
    lux = max(CH0 - 1.64 CH1, 0.59 CH0 - 0.86 CH1) / counts per lux, and notes that the value is not calibrated.
  - Sky brightness: L (cd/m2) = 108,000 x 10^(-0.4 m), so m = -2.5 log10(L / 108,000), with m in magnitudes per square
    arcsecond (Unihedron's conversion). The constant depends on the sky's colour (between about 111,000 and 143,000
    for real skyglow; Bara and others, 2020), one reason every value is shown as an estimate.
  - The sensor measures illuminance (lux), not the sky's luminance: for a sensor that sees the whole sky with a
    cosine response, L = E / pi. Its real field of view, and any window or hood in the housing, change this:
    **to confirm** on the station (against a phone app or a borrowed meter on a few clear nights).
  - **Its limit:** at 600 ms and 9876x there are 14,524 counts per lux. A sky of 20.0 mag/arcsec2 gives about 49
    counts, twice the dark count; a truly dark sky (21.8) gives about 9, inside the dark noise. So readings are kept
    down to about 20 mag/arcsec2, and a darker sky is written as "darker than 20" rather than as a number (to confirm
    with the sensor's own dark count, measured with it covered).
  - The plan: at night, read at 600 ms and 9876x; a reading at the maximum count is saturation (twilight, the Moon,
    bright cloud) and is skipped; the value and its time (date and hour only, as for every published time) are written
    for Data & Publishing, and decide which of the camera's night images are kept.

## 4. The plan (approved by the developer on Dec 7, 2026; open to change)

1. **Foundations:** the program layout (`station/common/` for reading samples and shared signal tools,
   `station/fec/` for the shared C code, one folder per program, `station/testdata/`, a comparison script), the test
   command in each README, and these rules in writing.
2. **Pass prediction and scheduling**, with all four test levels that apply (it has no radio level).
3. **Our own ADS-B decoder**, tested through levels 1 to 3 before any hardware arrives.
4. Then, in the order already decided: APRS, SSTV, Meteor LRPT, GOES HRIT; the radar and the camera last.

One step per session, each finished with its tests passing and its evidence in the report.

## Sources (checked Dec 7, 2026)

- Claude Code documentation, "Best practices for Claude Code", code.claude.com/docs/en/best-practices.
- Anthropic Engineering, "Effective harnesses for long-running agents", anthropic.com/engineering.
- Simon Willison, "Red/green TDD", simonwillison.net/guides/agentic-engineering-patterns.
- "TDD inside the agent loop – theater or actual value?", martinfowler.com/articles/exploring-gen-ai.
- The Register, "From Agile to AI: Anniversary workshop says test-driven development ideal for AI coding", Feb 20, 2026.
- Debian 13 release notes and package pages (Python 3.13, `python3-numpy` 2.2.4, `python3-sgp4` 2.22, `readsb`).
- CelesTrak, "Usage policy" and "A New Way to Obtain GP Data", celestrak.org.
- python-sgp4 (Brandon Rhodes), PyPI and GitHub; Vallado et al., AIAA 2006-6753.
- J. Sun, "The 1090 Megahertz Riddle", 2nd ed., TU Delft OPEN Publishing, doi:10.34641/mg.11 (CC BY-NC-SA 4.0);
  pyModeS (PyPI, GPL-3.0); readsb (GitHub wiedehopf/readsb; Debian manual page); dump1090 (GitHub antirez/dump1090,
  BSD-3-Clause).
- Dire Wolf (GitHub wb2osz/direwolf, GPL-2.0); J. Langner, "A Better APRS Packet Demodulator, Part 1" and "WA8LMF TNC
  Test CD Results".
- J.L. Barber, "Proposal for SSTV Mode Specifications", Dayton SSTV forum, May 20, 2000; classicsstv.com, "The
  development of the PD modes".
- CCSDS 131.0-B (TM Synchronization and Channel Coding), public.ccsds.org; J.-M. Friedt, "Decoding Meteor-M2: QPSK,
  Viterbi, Reed Solomon and JPEG", FOSDEM 2019; meteor_demod (GitHub dbdexter-dev, MIT); SatNOGS DB, satellites
  57166 and 59051.
- NOAA OSPO, "HRIT/EMWIN"; National Weather Service, "EMWIN reception"; NOAA, "Sample Imagery HRIT/EMWIN"; CGMS 03,
  "LRIT/HRIT Global Specification"; goestools (GitHub pietern/goestools, BSD-2-Clause).
- C. Powell, "Automated Spectrogram Analysis for Meteor Head Echoes", WGN 47:2 (2019).
