<p align="center"><img src="../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Station software

The software that runs on the station computer (a mini PC running Debian 13, decided Dec 7, 2026). Its research and
design are in [`DESIGN.md`](DESIGN.md) (Dec 6, 2026); the research for the project's own programs, how they are
tested and the plan (approved by the developer on Dec 7, 2026, open to change as the station takes shape) are in
[`RESEARCH.md`](RESEARCH.md).

**Test everything:** `python3 station/run_tests.py` from the repository (or name one program: `... passes`).

## Written

| Folder | What it is | Written |
|---|---|---|
| [`upload/`](upload/README.md) | Publishes the station's products to the `data` branch | Dec 7, 2026 |
| [`common/`](common/README.md) | Shared tools: reading radio samples, basic signal processing, an FM receiver | Dec 7, 2026 |
| [`passes/`](passes/README.md) | Pass prediction: orbital elements from CelesTrak, the project's own SGP4, passes over the station; the schedule and its runner (Dec 8, 2026) | Dec 7, 2026 |
| [`adsb/`](adsb/README.md) | The project's own ADS-B decoder, tested on our own simulated signal and a public recording (nothing published) | Dec 7, 2026 |
| [`aprs/`](aprs/README.md) | The project's own APRS decoder for the ISS packet radio (only daily counts are published) | Dec 7, 2026 |
| [`ccsds/`](ccsds/README.md) | CCSDS channel coding shared by the Meteor and GOES decoders: Viterbi, sync, derandomizing, Reed-Solomon | Dec 7, 2026 |
| [`goes/`](goes/README.md) | The project's own GOES HRIT decoder: demodulator, frames, files, Rice decompression, pictures into the inbox; real time and the station's own stream still to check | Dec 8, 2026 |
| [`meteor/`](meteor/README.md) | The project's own Meteor-M LRPT decoder, from radio samples to the pass's pictures (offset QPSK and QPSK) | Dec 8, 2026 |
| [`radar/`](radar/README.md) | The meteor-radar echo logger: meteor echoes counted from a distant FM station's channel (power spectra only; the channel kept private) | Dec 11, 2026 |
| [`skycam/`](skycam/README.md) | The sky camera's program: exposure, the 20° mask, the latest frame, timelapses, keograms, star trails, meteors; publishing off until the developer decides | Dec 11, 2026 |
| [`skyq/`](skyq/README.md) | The sky-brightness reader for the TSL2591 on the sky camera's Pi (an estimate in mag/arcsec²) | Dec 11, 2026 |
| [`sstv/`](sstv/README.md) | The project's own SSTV decoder for the ISS's ARISS pictures (PD 120 and Robot 36) | Dec 7, 2026 |
| [`testdata/`](testdata/README.md) | The catalogue of test recordings and their downloader (the recordings are never committed) | Dec 7, 2026 |

## Still to write, in order

1. At the bench build: each radio's record and decode commands for the scheduler (the scheduler, its idle listening
   and its service file are written, Dec 8, 2026), the GOES radio's serial and gain in `goes/systemd/ngs-goes.service`,
   and installing the services.
2. ADS-B: the hourly statistics once ISED answers; the side-by-side run with readsb at the bench build.
   After the first week of uploads: the measured size of the `data` branch, reported to Data & Publishing (its
   handoff of Dec 8, 2026, item 3), to replace the estimate in `docs/RETENTION.md`.
3. The receiving set-up for each radio (GOES full time; Meteor; the ISS; SatNOGS) with the proven decoders, at the
   bench build; each of the project's decoders then runs beside its proven one until the developer approves the
   switch. Failed passes already reach the station's status (`failed_passes_24h`). Then, through NGS General and
   Data & Publishing, the Data Updates handoff for an "NGS" entry in NEDAP's `dev/data_jobs.json`.
4. The meteor radar, the sky camera and the sky-brightness reader are written (Dec 11, 2026); at the bench build and on
   the first nights: the lens measured, the camera's and the radar's thresholds set from real frames and echoes. The upload
   publishes their files from the products folder (Dec 12, 2026; `upload/README.md`, "The products"); the camera's
   pictures are published (decided Dec 11, 2026 by the developer, `skycam/README.md`, "Privacy"). (Every program of the decided order is written: ADS-B,
   APRS, SSTV, pass prediction and scheduling, Meteor LRPT and GOES HRIT.)

## How the station's own programs are written (Dec 7, 2026; `RESEARCH.md`)

- Python with NumPy; C only for the few loops too slow in Python, called through `ctypes`. Nothing is installed
  with pip on the station: only Debian packages.
- One folder per program, each with its own `tests/` and a README that names its test command.
- Expected values in tests come from the standard, a separate program, or an output the developer approved, never
  from the code under test. Each decoder passes four levels: the standard's known answers, our own simulated signal,
  public recordings beside the proven decoder, and side by side on the station before it takes over.
- Our code is MIT: GPL programs (readsb, Dire Wolf, SatDump, pyModeS) are only run beside ours to compare, never
  copied.
- Test positions are a public reference point (the Royal Observatory, Greenwich), never the station's.

## Settings

The settings are described in [`config.example.toml`](config.example.toml). Settings that differ per station,
including the station's position (which pass prediction and the receiving software need), stay in
`station/config.local.*` on the station only. That pattern is in `.gitignore` and is never committed.

**Radios are opened by serial, and every serial contains a letter** (found Dec 9, 2026, in librtlsdr's
`verbose_device_search`, which `rtl_sdr`, `rtl_fm` and `rtl_test` use for `-d`): the text after `-d` is read first as
a device number, so a serial of digits only, such as `00000001`, opens whichever radio has that place in the list, which
can change between boots. The serials proposed to Build & Install for build guide 1, step 5 (Dec 9, 2026) are `NGS-R1` to
`NGS-R6`; the scheduler refuses a radio named with digits only.
