<p align="center"><img src="brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Change log

## December 12, 2026 — NGS: the upload publishes the sky camera, the sky brightness and the radar

- `station/upload/`: reads the products folder (`products`, `~/ngs/outbox`) as Data & Publishing settled on Dec 11,
  2026: only the names of `docs/FORMAT.md`, JSON rewritten key by key, JPEGs and PNGs re-encoded, MP4s copied after the
  data check's own test, the windows of `docs/RETENTION.md`, the new `index.json` keys `sky` and `radar`; one bad file
  is skipped, never the whole upload; old files cleaned from the folder after 40 days. 14 new tests (28 in all), and
  16 parts broken on purpose, each caught. Checked end to end: the camera's made-up night, the radar's echoes and the
  brightness readings, published to a stand-in repository, pass `dev/check_data.py`.
- `station/radar/`: the hourly `long` count is now `long_echoes` (the check refuses `long`).
- `station/skycam/`, `station/skyq/`: their outboxes no longer grow (8 nights, 40 days); service files for the camera,
  the reader, the radar and the Pi's copy to the mini PC every 5 minutes.
- `station/skycam/`: a timelapse is kept under 45 MB (the check allows 50): compressed harder, then made smaller; a
  failed one is reported and the night's other products are still made. 31 tests.
- `CLAUDE.md`: the developer's rule of Dec 12, 2026: every chat says what work it could do, and asks for the go, on
  its "What I need from you" line.

## December 11, 2026 — NGS: the sky camera, the sky brightness and the meteor radar in the published data

- `docs/PRIVACY.md` and `CLAUDE.md`: the sky camera's pictures are published, a dated exception decided by the
  developer: the latitude can be worked out from them; nothing else about the place is published; the 20° mask, no
  metadata and times to the hour stay.
- `docs/FORMAT.md`: `sky/` (latest frame, tonight's timelapse, each night's keogram, star trails, timelapse and meteor
  counts, the hourly sky brightness) and `radar/` (hourly counts, the five strongest echoes), with their keys and their
  place in `index.json`. The radar's long echoes are published as `long_echoes` ("long" reads as a longitude).
- `docs/RETENTION.md`: their windows and a size estimate, to be measured after the first week.
- `dev/check_data.py`: `.mp4` under `sky/` (up to 50 MB), checked for tags, creation times and encoder versions or
  settings; JPEGs with the JFIF header only (no EXIF, XMP, ICC, IPTC or comments); PNG time chunks refused; under
  `sky/` and `radar/` only the format's files and keys, times to the hour, nothing naming a frequency. Fourteen new
  self-test cases; a real video made with the sky camera's ffmpeg settings passes, and one with a title, a place, a
  creation time or an encoder version is refused.
- `.github/workflows/check.yml`: OpenCV and ffmpeg installed for the sky camera's tests (the check had failed on every
  push since they were added).

## December 11, 2026 — NGS: radio 6's settings in build guide 1

- `docs/build/1-bench-build.md`, step 10: R6 (meteor radar) at 250,000 samples a second, tuned about 70 kHz below
  the channel's middle; a sixth gain rule for R6 (the empty channel's noise just above the radio's own); the closing
  line links guide 2.

## December 11, 2026 — NGS: the sky camera's pictures to be published

- Decided by the developer: the sky camera's pictures are published, although a starry all-sky picture shows the
  station's latitude; the mask, no metadata and date-and-hour times stay. Recorded in `station/skycam/README.md`,
  `station/DESIGN.md`, `station/README.md` and `station/config.example.toml`. Publishing is turned on in the station's
  settings once the camera's formats are in `docs/FORMAT.md`.

## December 11, 2026 — NGS: the sky camera's program (NGS General's handoff "programs to write while waiting")

- `station/skycam/`: the sky camera's program for its Pi: exposure from the image's own brightness with day and night
  apart, the lens and the 20° mask (never lowered), north-up web frames with no metadata, the latest frame, hourly and
  nightly timelapses, keograms, star trails, and meteors (one-frame streaks; satellites and aircraft rejected). 30
  tests on a made-up sky; 25 parts broken on purpose, each caught. Publishing is off: a starry all-sky picture shows the station's latitude, so the
  developer decides first.
- `station/radar/`: 26 tests (three more cases found by breaking the code on purpose).

## December 11, 2026 — NGS: the meteor-radar echo logger (NGS General's handoff "programs to write while waiting")

- `station/radar/`: the echo logger for radio 6: power spectra of the FM channel only (the program never demodulated
  or kept), signal to noise against empty reference bands, a running baseline, echoes from 6 dB for 0.08 s, "long"
  echoes (aircraft, lifts) counted apart at 10 s; hourly counts with minutes listened and pictures of the day's five
  strongest echoes, with the UTC date and hour only and no frequency. 23 tests on made-up signals. Its place in the
  published data waits for Data & Publishing.
- `station/config.example.toml`: the `[skyq]` and `[radar]` settings.

## December 11, 2026 — NGS: the sky-brightness reader (NGS General's handoff "programs to write while waiting")

- `station/skyq/`: the sky-brightness reader for the TSL2591 on the sky camera's Pi: its own I2C driver, the lux
  equation, the conversion to mag/arcsec² (an estimate), night and saturation rules, "darker than 20.0" past the
  sensor's limit, hourly values with the UTC date and hour only. 12 tests on a made-up sensor; 13 parts broken on
  purpose. Its place in the published data waits for Data & Publishing.
- `station/common/ngs_common/astro.py`: the Sun and the Moon (altitude, phase, night), within 0.1 degree of USNO's 2026
  phase times.

## December 11, 2026 — NGS: build guide 2, the ground assembly

- `docs/build/2-ground-assembly.md`: new. The two EggNOGS built by the maker's instructions (lengths from its
  formula), their PVC masts, the three amplifier boxes, the QFH and the dish, the trial fit on trestles with the
  weight recorded, a last test of each chain, and the three-layer seal; nine steps, each with a check. The public copy
  of the full guide kept privately, with every detail of the house left out. Items still to confirm are marked.
- `docs/build/README.md`: the guides renumbered (2 the ground assembly; 3 the cable run, the wall entry and the
  grounding; 4 installation day; 5 the additions).

## December 11, 2026 — NGS: the sky-quality sensor's limit

- `docs/SOURCES.md`: the TSL2591 reads down to about 20 mag/arcsec² (to confirm on the station); darker readings are
  written "darker than 20" and every value is labelled as an estimate.

## December 11, 2026 — NGS: the ISS front end and the sky-quality sensor (NGS General's handoff)

- `station/DESIGN.md`: the ISS chain's new front end (a 144–148 MHz bandpass filter and the Wideband LNA V2 in place
  of the SAWbird+ 2m); radio 3's own bias tee stays off and its RF gain is chosen again at the bench build; the ISS
  programs need no change.
- `station/RESEARCH.md`: the sky-quality sensor (TSL2591) checked before its program is written: its gains,
  integration times and lux equation, the conversion to magnitudes per square arcsecond, and its limit: readings
  down to about 20 mag/arcsec2, a darker sky written as "darker than 20".

## December 11, 2026 — NGS: sky brightness in the privacy rules

- `docs/PRIVACY.md`: the planned sky-quality sensor's readings, if published, carry the date and hour only and are
  labelled as an estimate (decided Dec 11, 2026).

## December 11, 2026 — NGS: the ISS amplifier changed in the bench build

- `docs/build/1-bench-build.md`, step 6: the ISS chain's SAWbird+ 2m (no longer sold) becomes the RTL-SDR Blog
  Wideband LNA V2 with a 144–148 MHz filter between the antenna and the amplifier (decided Dec 11, 2026).

## December 11, 2026 — NGS: radio serials with a letter in build guide 1

- `docs/build/1-bench-build.md`, step 5: the serials are `NGS-R1` to `NGS-R6` (were `00000001` to `00000006`), since
  the radio tools read a serial of digits only as a place in the device list; the command, the check and the rule
  updated, matching `station/config.example.toml` and `ngs-goes.service`.

## December 10, 2026 — NGS: ISED acknowledged the ADS-B question

- `docs/SOURCES.md`: ISED acknowledged the ADS-B question on Dec 10, 2026; the answer is awaited and nothing from
  ADS-B is published until it comes.

## December 10, 2026 — The Finance chat

- `CLAUDE.md`: the project's sixth chat, Finance (funding and grants for the station), added to the list of chats.

## December 9, 2026 — NGS: radio serials need a letter

- Found in librtlsdr (`verbose_device_search`, used by `rtl_sdr`, `rtl_fm` and `rtl_test` for `-d`): a serial of
  digits only is read first as a device number, so `-d 00000001` opens whichever radio is second in the list. The
  scheduler now refuses a radio named with digits only (with a test); the settings example and the GOES service use
  the serials proposed to Build & Install, `NGS-R1` to `NGS-R6`; `station/README.md`, "Settings", states the rule.
- The sample rates in build guide 1, step 10, checked against each program: all right.

## December 8, 2026 — NGS: build guide 1 updated for the radio settings

- `docs/build/1-bench-build.md`: labels and serials for six radios (R5 ADS-B and R6 meteor radar with the additions);
  which USB port each radio uses (R1 to R3 on the mini PC's USB-A ports; R4 on its USB-C port, and the powered hub
  there for R4 to R6 with the additions); programs open radios by serial; the radio named as the V4L throughout, with
  its EEPROM strings and user guide; new step 10, each radio's working gain and sample rate found by set rules and
  recorded for the station software's set-up, with a 10-minute test of all four radios together.

## December 8, 2026 — NGS: the false-colour picture is the main GOES picture

- `docs/RETENTION.md`: `full-disk-fc` (bands 2 and 13) is made by the station's decoder since Dec 8, 2026 and is the
  site's main GOES picture.

## December 8, 2026 — NGS: the GOES products published

- `docs/RETENTION.md`: the seven full-disk ABI bands GOES HRIT carries (02, 07, 08, 09, 13, 14, 15) and the
  false-colour picture once made are published, each with its own window; mesoscale pictures are not (decided
  Dec 8, 2026, with the space estimate).
- `docs/FORMAT.md`: the GOES product names fixed (`full-disk-chNN`, `full-disk-fc`); the example uses `full-disk-ch13`.
- `dev/check_data.py`: refuses a GOES product that is not published, with a self-test case.

## December 8, 2026 — NGS: the scheduler reviewed, and its services

- `station/passes/`: an independent review of the scheduler found ten defects; all are fixed, each with a test (24
  scheduler tests). The worst: a full disk or deleted folder could stop the runner and leave recordings holding the
  radio (now each recording's trouble is noted and the next goes ahead), and a recording command's child process
  outlived its stop (now its whole process group is stopped). Also: times always UTC; a process that will not die is
  left, never waited for; planning on the monotonic clock; strict placeholders; both parts of a pass split by two
  events kept; no recording made only of margins; no pass recorded twice when its predicted times move; a time limit
  on decodes; the service stops within a second or two. Failed passes are reported to the upload's inbox for the
  station's status. 18 parts broken on purpose again, each caught (after four new test cases).
- `station/passes/`: idle listening per radio (`[schedule.idle]`): radio 3's ISS packet listening runs while the radio
  is free, gives way 15 s before an SSTV recording on it and comes back afterwards; tested, each part broken on purpose.
- A second independent review (of the idle listening and the GOES watchdog) found six defects, all fixed with tests:
  an idle command that would not die let a recording start on its held radio (now the radio counts as held: the
  recording is reported failed and no second idle starts); a misspelt radio name or a recording placeholder in an idle
  command was accepted (now refused); slow stops shortened the idle lead (the clock is moved on); a silence limit
  under 5 s stopped the decoder while frames came (re-armed at a quarter of the limit; limits up to a day); a bad limit
  emptied the `--frames` file first (checked before it is opened); no summary during silence (now per chunk).
- `station/goes/`: for months of running: a summary line every 10 minutes for the service's log; a watchdog that stops
  the decoder (exit 4, so the service restarts the radio) when no frame is corrected for 15 minutes, as when the radio
  stalls with its pipe still open; no list of every picture kept in memory. Tested with a pipe that stalls.
- Service files for the bench build: `station/passes/systemd/ngs-schedule.service` (the runner) and
  `station/goes/systemd/ngs-goes.service` (our GOES decoder on its radio, writing to a comparison folder, not the
  inbox, until the developer approves the switch from SatDump).

## December 8, 2026 — NGS: the scheduler

- `station/meteor/`, `station/sstv/`: the decoders exit with 3 when they decode nothing (0 when they write pictures),
  so the scheduler can count the pass as failed; tested both ways.

- `station/passes/`: the schedule (`schedule.py`): chains (one kind of recording on one radio) and announced events,
  conflicts settled by rule (priority, then the higher pass, then the earlier; the loser shortened to its longest free
  stretch or dropped, the reason kept), written as a schedule file with no position in it. The runner (`runner.py`)
  starts and stops each recording's command and then its decoder, one folder per recording with what happened.
  `python3 -m ngs_passes schedule` and `run`. The commands are set at the bench build; `config.example.toml` shows
  the settings, commented out until then. 12 tests (real commands on a simulated clock, real orbital elements over
  Greenwich); 19 parts broken on purpose.

## December 8, 2026 — NGS: the GOES products published (Data & Publishing's handoff of Dec 8)

- `station/goes/`: by default the decoder writes the eight products published (`full-disk-fc` and the seven
  full-disk bands), and refuses any other name for the inbox, since the upload's check would refuse it
  (`--unpublished` allows them for another folder). A test keeps its list the same as `dev/check_data.py`'s.
- `station/upload/`: the window keeps, for days 2 to 7, the latest picture of each day **for each GOES product**
  (it kept one for all products together), as `docs/RETENTION.md` says; with a test that fails on the old rule.

## December 8, 2026 — NGS: GOES HRIT, from frames to pictures

- `station/goes/`: the rest of the GOES HRIT decoder after the demodulator. The file layer (packets from each virtual
  channel, their CRC, files joined by APID, the LRIT headers); Rice decompression (CCSDS 121.0-B-3) in Python and in C
  (a whole 5424 x 5424 picture in about 0.3 s); the ABI pictures joined from their segments and written to the
  upload's inbox as `full-disk-chNN` / `meso-1-chNN` / `meso-2-chNN` (only the products asked for: by default
  `full-disk-ch13`); a command line on a recording or a file of frames. Checked against libaec run beside it
  (840 lines of 8 to 16 bits, all equal), known answers, our own transmitter through the full frame layer, and
  losses of every kind; 28 tests; 40 parts broken on purpose. Reviewed separately (no memory fault in 2,000,000 random
  inputs under the sanitizers); its seven findings in the file layer, the worst that a damaged last line lost a whole
  image, are fixed with tests. The facts used, and what is still to confirm on the station's own stream, are in
  `station/RESEARCH.md`.
- `station/goes/`: the demodulator's per-sample work in single precision (about 16 % faster, the same decisions);
  the whole chain now about 0.8 s per second of signal on one core, before the station's extra cores are used.
  The command line reads the radio's samples from a pipe (`-`), for the continuous broadcast; tested end to end from
  radio samples to the picture in the inbox (29 tests).
- `station/goes/`: a false-colour picture (`full-disk-fc`, and the mesoscale sectors'), the project's own recipe:
  band 2 as red and green, band 13 as blue, from one scan. Written only when asked for with `--products`.
- `station/ccsds/`: the C Viterbi's inner loop branch-free, 2.7 times faster with the same bits (the comparison with
  the Python decoder now also covers exact ties, from hard and erased symbols; breaking the tie rule is caught).
- `station/meteor/`: the packet layer takes the insert zone as a setting (2 bytes for Meteor, none for GOES); Meteor
  unchanged.

## December 8, 2026 — NGS: GOES HRIT decoder started

- `station/goes/`: the BPSK demodulator for GOES HRIT, feeding the frame path written for Meteor (NRZ-M, G2 not
  inverted, the dual basis, as found in goestools and NOAA's pages); bit error rates as theory says, every frame at
  Es/N0 1.5 dB; 5 tests. About 1 x real time on one core; a parallel demodulator (chunks in worker processes, joined
  in order) is written and tested, to be measured on the station's four cores. Next: the file layer, Rice
  decompression and the full-disk pictures.
- `station/meteor/`: a cubic between samples (for GOES's 2.6 samples a symbol), the carrier tracker for either power,
  a faster symbol-clock measurement; `station/ccsds/`: Reed-Solomon syndromes all at once (faster). All tests as before.

## December 8, 2026 — NGS: the project's own Meteor-M LRPT decoder

- `station/meteor/`: the fourth of the project's own decoders, from a recording of a pass to its pictures in the
  upload's inbox: offset QPSK (Meteor-M N2-3 and N2-4 now) and plain QPSK, a demodulator that acquires the carrier when
  the signal appears, tracks its Doppler and the symbol clock, and works through a pass in chunks; the sync marker
  settling every ambiguity; Viterbi, NRZ-M, frames; packets (strict, so a lost frame never splices two); the MSU-MR
  pictures (JPEG-style blocks) and the rgb-221 composite. The signal follows a specification read from SatDump and
  confirmed on a real N2-4 pass (to confirm on the station's own). Checked against QPSK theory, published known
  answers and libjpeg, and on a real Meteor-M N2-4 recording (every frame equal to SatDump's); 24 tests; each part
  broken on purpose. Reviewed separately: high sample rates never acquired the carrier, and a chunk of silence spoiled
  everything after it; both fixed with tests.
- `station/testdata/`: a real 2.4 s Meteor-M N2-4 recording and SatDump's frames for it (MIT), fetched on demand.
- `station/ccsds/`: Reed-Solomon in the conventional basis and NRZ-M (both used by Meteor), with known-answer tests;
  the Viterbi decoder in C (built on first use, the same bits as the Python one, about 18 times faster; the Python one
  is used where no compiler is found).
- `station/ccsds/README.md`: Meteor's bit rate corrected (72,000 decoded bits a second, not 36,000).

## December 7, 2026 — NGS: CCSDS channel coding for the Meteor and GOES decoders

- `station/ccsds/`: the first part of the project's own Meteor LRPT decoder, shared later with GOES HRIT, written
  from CCSDS 131.0-B: the rate 1/2 convolutional code and a soft-decision Viterbi decoder, the pseudo-randomizer, the
  sync marker, Reed-Solomon (255,223) with the dual-basis conversion and interleaving, and the frame layer (lock,
  polarity, re-alignment after slips and gaps). Checked against the standard's worked examples and published values;
  18 tests; each part broken on purpose. Reviewed separately: decoded silence and a polarity flip were read as good
  frames, slips and gaps lost good frames, and a bad soft value spoiled the decoder; all fixed with tests.
- `station/RESEARCH.md`: what was found on Meteor's two transmission modes, its channels and its image blocks (to
  confirm against a real recording).

## December 7, 2026 — NGS: the project's own SSTV decoder

- `station/sstv/`: the third of the project's own decoders, for the ISS's ARISS pictures: PD 120 and Robot 36 from
  Barber's mode specifications (the Robot 36 width, 320, is to confirm), the VIS header with its parity, line timing
  fitted through every sync (a transmitter clock that runs fast or slow is measured and its slant removed), our own
  transmitter for tests, and the command line, which writes each picture and its description into the upload's
  inbox. 15 tests; each part broken on purpose to confirm a test fails. Reviewed separately: the sync refit could
  stop with an error, pictures with almost no syncs were kept, a picture starting in noise with its clock off was
  lost, `--start` defaulted to the time of decoding, and a long recording needed several GB of memory; all fixed with
  tests. Real ARISS recordings and an established decoder beside ours wait for the station.

## December 7, 2026 — NGS: the project's own APRS decoder

- `station/aprs/`: the second of the project's own decoders, for the ISS packet radio: the AX.25 frame layer (check
  sequence, bit stuffing, NRZI, a strict address check), a Bell 202 demodulator with five slicers and clock
  recovery, our own transmitter for tests, a comparison tool for Dire Wolf, and the command line, which keeps the
  day's count in the upload's inbox. Only that count is ever published. 22 tests, from the CRC catalogue, ISO 3309,
  the AX.25 2.2 rules and our transmitter; real recordings and Dire Wolf wait for the station. Reviewed separately:
  a quick real repeat was counted once, a `--start` time with a zone gave the wrong day, a damaged count file
  stopped the decoder or was overwritten, and an endless frame could fill memory; all fixed with tests.
- `station/common/`: an FM demodulator and a narrowband FM receiver (with room for the ISS's Doppler shift), with
  tests.

## December 7, 2026 — NGS: station tests on Python 3.13; Meteor credit and SatNOGS link decided

- `.github/workflows/check.yml`: on `main`, Python 3.13 (Debian 13, as on the station) in place of 3.11; installs
  NumPy, Pillow and the reference programs python-sgp4, Skyfield and pyModeS, fetches the public test recordings
  (allowed to fail; their tests are then skipped) and runs `station/run_tests.py`, the tests of every station program
  (handoff from Station Software, Dec 7, 2026).
- `docs/SOURCES.md`: Meteor pictures are published with the credit "Roshydromet / Roscosmos" (decided Dec 7, 2026).
- `docs/PRIVACY.md`: the NGS page links the station's SatNOGS page once its position there is checked as rounded
  (decided Dec 7, 2026).

## December 7, 2026 — NGS: the project's own ADS-B decoder

- `station/adsb/`: the first of the project's own decoders: the Mode S message layer (checksum, repair, callsign,
  altitude, CPR position, velocity), a demodulator for any sample rate from 2 MHz, our own transmitter for tests,
  a comparison tool for readsb, and the command line. 24 tests, from the book's worked examples, pyModeS (run, never
  copied), our transmitter and dump1090's sample recording. Reviewed separately: noise could invent aircraft and
  block edges could lose messages (a second review: exact ties too), so an aircraft must now be confirmed by two exact messages before anything
  weaker is believed, replies that hide the address in their parity are never accepted, and every block size gives
  the same result; CPR positions past the poles and on zone boundaries fixed. Nothing it decodes is published
  (ISED's answer first).
- `station/testdata/fetch.py` downloads the test recordings and checks their checksums; `.gitignore` keeps every
  recording out of the repository.

## December 7, 2026 — NGS: shared tools and pass prediction

- `station/common/`: the shared tools for the station's own decoders (reading radio samples from a file or pipe;
  frequency shift, low-pass filter and decimation, the same in chunks as whole). 11 tests.
- `station/passes/`: pass prediction written for NGS: OMM and TLE elements, the project's own SGP4 (near-Earth, from
  Vallado et al. 2006), directions from the station, passes, and CelesTrak downloads following its usage policy.
  22 tests: all 158 near-Earth verification results matched to 0.005 mm; directions and pass times matched against
  Skyfield. Reviewed separately for correctness; the five download and edge-case faults it found are fixed, each with
  a test.
- `station/run_tests.py` runs every station program's tests; `station/testdata/README.md` catalogues test recordings
  (none committed). `station/README.md` lists the programs and how they are written; `station/RESEARCH.md`: the plan
  approved on Dec 7, 2026. `station/config.example.toml`: the `[passes]` settings (the position stays in the local
  file only). The upload no longer keeps the local file's `[station]` table in its settings.

## December 7, 2026 — NGS: research for the station's own programs

- `station/RESEARCH.md`: how the software is built with an AI assistant, the four test levels for every own
  decoder, the language, tools and licences, what each program does and how it is tested, and the proposed plan
  (awaiting the developer's approval). Linked from `station/README.md`.

## December 7, 2026 — NGS: Meteor terms read at the source

- `docs/SOURCES.md`: Roshydromet's open-data page and SRC Planeta's site read directly. The open-data terms (credit
  the source) cover only Roshydromet's administrative data sets; SRC Planeta's site states no terms for its data or
  pictures. The Meteor credit stays "to confirm" until SRC Planeta answers or the developer decides.

## December 7, 2026 — NGS: Meteor terms researched

- `docs/SOURCES.md`: the Roshydromet/Roscosmos terms for Meteor pictures researched and recorded ("Meteor terms:
  research of Dec 7, 2026"). LRPT is a broadcast; Roshydromet's open-data terms require the source to be credited
  but do not name LRPT; no operator statement on publishing pictures received directly was found, so the terms and
  the credit line stay "to confirm".

## December 7, 2026 — NGS: Repo/Files Maintenance chat

- `CLAUDE.md`: a fifth NGS chat, Repo/Files Maintenance.

## December 7, 2026 — NGS: its own Claude Project

- `CLAUDE.md`: the station's four chats in its own Claude Project, and how handoffs keep them and the NEDAP chats
  in step.

## December 7, 2026 — NGS: the mini PC

- `station/DESIGN.md`: the station computer is a mini PC running Debian 13, with the SatNOGS client in its official
  Docker image; the plan for the project's own decoders. Build guide 1: steps 1 and 2 rewritten (Debian from a USB
  stick, SSH from the developer's computer, start after a power cut); the Raspberry Pi steps removed.

## December 7, 2026 — NGS: the SSD decided

- `station/DESIGN.md` and build guide 1: the station runs from the Raspberry Pi SSD Kit (decided Dec 7, 2026); the
  boot check says what to do if it still starts from the microSD card. `docs/SOURCES.md`: the ISED question sent.

## December 7, 2026 — NGS: sources confirmed

- `docs/SOURCES.md`: GOES-19's position and frequency confirmed; NOAA's terms (public domain, credit "NOAA") and
  ARISS's (sharing invited; each event's notice read first) recorded. Roshydromet/Roscosmos terms still to confirm.

## December 7, 2026 — NGS: build guide 1

- `docs/build/`: the list of build guides, and guide 1, the bench build (the computer, the radio driver, one serial
  per radio, the amplifiers' power, SatDump, the upload and its deploy key, and each chain tested on a stand), with a
  check at the end of every step.
- `station/DESIGN.md`: the radio driver as the RTL-SDR Blog V4 guide now gives it (the Osmocom repository).

## December 7, 2026 — NGS: Meteor frequencies and storage

- `docs/SOURCES.md`: Meteor-M N2-4 on 137.900 MHz in late 2026 (137.100 MHz alternate); N2-3 on 137.900 MHz.
- `station/DESIGN.md`: the SSD recommended (Raspberry Pi SSD Kit, 256 GB), for the developer to decide; the Meteor
  frequency kept as one setting.

## December 7, 2026 — NGS: ADS-B question to ISED

- `docs/SOURCES.md`: ISED's general guidance recorded; no ADS-B-specific guidance found; the question drafted to
  ISED's Spectrum Management Operations Branch; nothing from ADS-B is published before the answer.

## December 7, 2026 — NGS: the upload written

- `station/upload/`: the upload program (collect, prepare without metadata, prune to the window, index.json, check,
  one-commit publish to `data`, retry when offline), its settings example (`station/config.example.toml`), the
  systemd service and timer, and 13 tests with made-up products and a local repository; tested on Python 3.11 with
  Pillow 9.4 (as on the station) and on Python 3.13.
- `.github/workflows/check.yml`: the upload's tests run on every push to `main`, on Python 3.11 with Pillow 9.4.
- `dev/check_data.py`: files are closed after reading (no change to what it checks; self-test passes).

## December 7, 2026 — NGS: the additions designed

- `station/DESIGN.md`: ADS-B (statistics only), the meteor-radar echo logger and the sky camera's own program, with
  the way its live picture is pushed within GitHub's limits.
- `docs/SOURCES.md`: ADS-B and the meteor radar under the Radiocommunication Act (ISED's position on ADS-B to confirm).
- `station/DESIGN.md`: the antennas are on a mast (not the roof); the network is powerline with a small switch; six
  radios on a powered hub.

## December 6, 2026 — Station software researched

- `station/DESIGN.md`: the research and design of the station software, before the hardware arrives: how a signal
  becomes a picture, which tool for which signal, the four chains (SatDump for GOES and Meteor, `rtl_fm` with an SSTV
  decoder and Dire Wolf for the ISS, the SatNOGS client), the shared set-up, the upload and the order of work, with
  what is still to test.
- `docs/SOURCES.md`: the ISS frequencies checked; SSTV differs by event and is checked for each event.

## December 4, 2026 — Four antennas

- Decided Dec 4, 2026: four antennas, each with its own radio: the dish (GOES), a 137 MHz QFH (Meteor), a 145.9 MHz
  antenna (the ISS) and a 436.5 MHz antenna (SatNOGS). Bought parts are used wherever one exists.

## December 4, 2026 — The NGS patch

- Decided Dec 4, 2026: the NGS patch is the station's logo. The patch, the mark and the small mark (SVG and PNG) and
  the script that draws them are in `brand/`, the master copy from now on, with their rules in `brand/README.md`. The
  patch heads every document in place of the NEDAP patch.

## December 4, 2026 — The repository set up

- The repository's rules and format: `README.md`, `CLAUDE.md`, `LICENSE.md`, and in `docs/` the data format
  (schema 1), the privacy rules, the upload and retention rules and the sources with their checked facts.
- `dev/check_data.py`: the check before every upload (allowed file types, no picture metadata, no coordinates or pass
  times, size limits, the shape of `index.json`), with a self-test; run by GitHub on every push
  (`.github/workflows/check.yml`).
- The `data` branch, with an empty `index.json` in the published shape and a copy of the check workflow, so GitHub
  checks every push to it (the checker itself is always taken from `main`).
