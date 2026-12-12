<p align="center"><img src="../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Station software: research and design

Researched Dec 6, 2026, before any hardware arrived. Everything marked **to test** is checked on the station itself
before it is relied on; versions and commands are checked again against each project's current documentation at
install time, because SatDump in particular changes often.

## How a signal becomes a picture

Every chain runs the same seven steps. Knowing which step is failing is most of the troubleshooting.

| Step | What happens | Where |
|---|---|---|
| 1. Antenna | Catches the satellite's radio wave | The mast |
| 2. Amplifier (LNA) | Boosts the weak signal before the long cable loses it | Next to the antenna |
| 3. Coax | Carries it to the house | Wall and furnace room |
| 4. Radio (SDR) | Turns the radio wave into numbers (I/Q samples) for the computer | RTL-SDR Blog V4L |
| 5. Demodulator | Recovers the symbols (the 0s and 1s, or the audio tones) from the samples | Software |
| 6. Decoder | Turns the symbols into frames, corrects errors and rebuilds the files or pictures | Software |
| 7. Upload | Prepares the products, checks them and publishes them to the `data` branch | `station/` (to write) |

### Which tool for which signal

| Signal | What it is | Demodulation | Tool chosen |
|---|---|---|---|
| GOES HRIT/EMWIN, 1694.1 MHz | A continuous digital broadcast from a geostationary satellite: full-disc images, other products and weather text | Digital (BPSK), no Doppler (the satellite doesn't move in the sky) | SatDump, `goes_hrit` pipeline, running all the time |
| Meteor-M LRPT, about 137 MHz | A digital picture stream sent during each pass of a polar satellite | Digital (QPSK family, 72 or 80 kbps per the SatNOGS DB), small Doppler handled by the demodulator | SatDump autotrack (its scheduler) |
| ISS SSTV, events only | Pictures sent as audio tones over FM | Analogue: FM, then the SSTV tones | Recording with `rtl_fm`, then a file decoder (**to test**, below) |
| ISS packet radio (APRS), 145.825 MHz | Short text packets | AFSK 1200 baud | Dire Wolf; only the count of packets heard is published |
| SatNOGS, about 435 to 438 MHz | Telemetry of small satellites, scheduled by the SatNOGS network | Per satellite | The SatNOGS client (Docker) |

Rule of thumb: **geostationary = always on, no scheduling; polar = scheduled by pass predictions (TLEs); events = a
schedule kept by hand from the announcements.**

## The four chains

### 1. GOES (dish, radio 1, external bias tee)

- **Software:** SatDump in headless (CLI) mode, started at boot by a systemd service that restarts it if it stops.
  A widely used guide runs it headless on a Raspberry Pi 5 with 8 GB (usradioguy.com, "Receiving GOES HRIT with
  SatDump"); the station's mini PC (decided Dec 7, 2026) is faster still.
- **Command (from that guide; to check against the installed version):**
  `satdump live goes_hrit <output folder> --source rtlsdr --samplerate 2.4e6 --frequency 1694.1e6 --gain 40 --fill_missing`.
  The guide notes a sample rate of 1.536e6 sometimes gives a better signal-to-noise ratio. SatDump 2.0 (in alpha in
  2026) moves this to `satdump legacy live`; the installed version decides.
- **Bias tee:** off in software; the dish's LNA is fed by the external bias tee (`ground-station/README.md`).
- **Health:** the signal-to-noise ratio and the error counts SatDump reports go into the station's status; Nooelec's
  guide asks for about 6 dB of SNR or more.
- **CPU:** HRIT is the heaviest job. goestools' guide notes HRIT demodulation took 96 % of one core of a Raspberry Pi
  2; the station's Intel N150 is many times faster, with four cores, and leaves room for the project's own decoder.

### 2. Meteor (QFH, radio 2, radio's own bias tee)

- **Software:** SatDump autotrack: its scheduler predicts the passes from TLEs, starts the radio, runs the LRPT
  pipeline live and makes the pictures afterwards (`docs.satdump.org/autotrack.html`).
- **Configuration (keys from SatDump's documentation):** `parameters` (source `rtlsdr`, `samplerate`,
  `initial_frequency`, `gain`); `qth` (`lat`, `lon`, `alt`: the station's position, so this file is
  `station/config.local.*` and never committed); `tracking.autotrack_cfg` (`autotrack_min_elevation`,
  `stop_sdr_when_idle`, `multi_mode`); `tracked_objects` (each with its `norad` number and `downlinks`: `frequency`,
  `live`, `record`, `pipeline_name`); `finish_processing`; `output_folder`.
- **Satellites:** Meteor-M N2-3 (NORAD 57166) and N2-4 (NORAD 59051). Their current LRPT frequencies and whether each
  is transmitting are checked before use (`docs/SOURCES.md`); the SatNOGS DB showed no decoded N2-4 frames for the 30
  days before Aug 2, 2026.
- **Selecting this radio:** each radio gets its own serial number (`rtl_eeprom -s`, set once), so each program opens
  the right one; **to test** how the installed SatDump selects an RTL-SDR by serial.
- **Minimum elevation:** about 15 to 20 degrees at first, tuned from the first passes.

### 3. The ISS (2 m eggbeater, radio 3, external bias tee)

- **Front end (changed Dec 11, 2026):** a GPIO Labs 144–148 MHz bandpass filter, then the RTL-SDR Blog Wideband LNA V2
  (about 20 dB at 145 MHz, not stated by its maker: **to confirm**), in place of the SAWbird+ 2m (40 dB). The amplifier
  is powered by the external bias tee (BT-3); radio 3's own bias tee stays off. Its RF gain is chosen again at the
  bench build for the lower amplifier gain; nothing else in the ISS programs changes.

- **When:** only during announced ARISS SSTV events, kept by hand in `station/config.local.*` (start, end, frequency,
  mode). Outside events, radio 3 listens to the packet frequency.
- **Frequencies differ between events, so each event is checked when it is announced:** AMSAT-UK describes the
  Russian-segment events as PD120 on 145.800 MHz FM, about two minutes on and two off; ARISS's own page lists packet on
  145.825 MHz and an SSTV downlink of 437.550 MHz in Robot36; SkyRoof's guide lists events on 145.800 MHz (mode V) and
  437.800 MHz (mode U). A 145.8 MHz event uses this chain; a UHF event uses the SatNOGS chain (an ISS observation
  scheduled on it, which pauses SatNOGS for the pass).
- **Recording:** `rtl_fm` in narrowband FM at the event frequency, written to a WAV file for each pass above the
  minimum elevation, with the pass predicted from the ISS's TLE.
- **Decoding (to test, against a known recording):** the decoder must handle PD120 and Robot36. Candidates: the Rust
  port of slowrx with its command-line tool (`slowrx_cli`, WAV to PNG); Open-SSTV's `open-sstv-decode`; the Python
  `pd120_decoder` (PD120 only); QSSTV, the usual Linux decoder, which needs a desktop. `colaclanth/sstv` is ruled out:
  it has no PD modes.
- **Packet (APRS):** Dire Wolf decodes AFSK 1200 packets from `rtl_fm`'s audio; the station publishes only how many
  packets it heard per day, never their contents (`docs/PRIVACY.md`).

### 4. SatNOGS (70 cm eggbeater, radio 4, radio's own bias tee)

- **Software:** the SatNOGS client, the official Docker image (`librespace/satnogs-client`) with `rigctld`. It pulls
  observation jobs from the SatNOGS network, runs them and uploads the results there (SatNOGS Client documentation).
- **OS:** the native install (SatNOGS Client Ansible) lagged behind Debian 13 "trixie" in a community guide of Dec
  2025; the official Docker image is published for `linux/amd64` (Docker Hub, checked Dec 7, 2026), so on the mini PC
  the client runs in Docker and the host's Debian version does not matter to it.
- **Registration:** the station is registered on network.satnogs.org with its position rounded (`docs/PRIVACY.md`);
  the API key is kept in `station/config.local.*` only.
- **RTL-SDR Blog V4:** SatNOGS users run the V4 with the RTL-SDR Blog driver, and SoapySDR lists a `biastee` setting
  for it in the client's settings (**to test**: the bias tee turned on by the client for this radio).

## Shared set-up

| Part | Choice |
|---|---|
| Computer | A mini PC with an Intel N150 processor (four cores), 16 GB of memory and a 500 GB SSD (decided Dec 7, 2026, in place of the Raspberry Pi 5), on the furnace-room shelf; set to start again by itself after a power cut ("restore on AC power loss" in its firmware settings) |
| OS | Debian 13 "trixie", 64-bit (amd64), with no desktop, installed from a USB stick over the Windows it ships with; headless after setup, reached over SSH from the developer's computer |
| Radio driver | Built from source after purging the stock `librtlsdr`, with the DVB-T drivers blacklisted; the RTL-SDR Blog V4 guide now (Dec 7, 2026) builds the Osmocom `rtl-sdr` repository, which supports the V4 (`docs/build/1-bench-build.md`, step 4); `rtl_test -t` must report the V4 with no "PLL not locked" (RTL-SDR Blog V4L guide) |
| Bias tees | The radios' own 4.5 V bias tees (up to 180 mA) only for the Meteor and SatNOGS chains, turned on per radio (`rtl_biast -d <n> -b 1` or the program's own setting); off for the GOES and ISS chains, which use external bias tees |
| Meteor frequency | 137.900 MHz for both satellites in late 2026, 137.100 MHz the alternate (`docs/SOURCES.md`); the operators switch with little notice, so the setting is one line in `station/config.local.*`, checked against the community status logs when passes stop decoding |
| One radio per program | A unique serial on each radio, and each program bound to its serial |
| Time | `chrony`, so pass times and TLE predictions are right |
| Services | One systemd service per chain, each restarted on failure; a watchdog in the status |
| Network | Ethernet to a small switch and a powerline adapter, through the house wiring to the router (decided Dec 6, 2026); the sky camera joins the same switch |
| Storage | The mini PC's own 500 GB SSD (decided Dec 7, 2026). GOES writes full-disk pictures of several megabytes many times an hour, all day; an SSD is built for constant writing, where a microSD card is not. The build guides rebuild the system on a fresh install; the station's settings file (`station/config.local.*`, which holds its position and keys) is copied to a USB stick kept at home, never to a repository |

USB: four radios at 2.4 million samples per second, 2 bytes each, are about 19 MB/s in all, far within the mini PC's
USB 3 ports (one radio per port; each port supplies 900 mA, and a radio with its amplifier draws under 400 mA). With
the ADS-B and meteor-radar radios (Dec 7, 2026), six radios are about 29 MB/s, still well within it, and they run
from a powered USB hub, since the computer has fewer than six ports.

Software written for the project (decided Dec 7, 2026): each chain starts on its proven decoder, so the station
publishes from the first day, and is then replaced by the project's own decoder, run beside the proven one until
their outputs match: ADS-B, ISS packet radio (APRS), ISS SSTV, pass prediction and scheduling, Meteor LRPT and, last,
GOES HRIT. Kept as they are: the radio driver and the SatNOGS client, which the SatNOGS network requires.

## The upload (written Dec 7, 2026: [`upload/`](upload/README.md))

A Python program run by a systemd timer every few minutes:

1. Collects new products from each chain's output folder.
2. Prepares them as `docs/FORMAT.md` says: resizes, re-saves every picture without metadata, rounds Meteor and ISS
   times to the hour, and writes `index.json`.
3. Prunes old files as `docs/RETENTION.md` says.
4. Runs `dev/check_data.py` on the result; stops if it fails.
5. Publishes the `data` branch as one new commit (force-pushed, `docs/RETENTION.md`), with a deploy key that exists
   only on the station.
6. Queues and retries when the internet is down.

The station's status (`index.json`) reports, for each chain, whether it is running, the last product and, for GOES,
the signal-to-noise ratio. The Data Updates chat adds an "NGS" entry to NEDAP's `dev/data_jobs.json`, so the daily
Data health check notices a station that has stopped.

## The additions (planned Dec 7, 2026)

Three additions follow the first four chains (handoff of Dec 7, 2026 in NEDAP's `docs/handoffs/`; decisions in
NEDAP's `ground-station/README.md`). Each is designed here before it is built.

**ADS-B (aircraft).** Its own RTL-SDR Blog V4L, with a filtered 1090 MHz LNA at the antenna powered by the radio's
bias tee. readsb decodes; tar1090 gives a map on the home network only, never public. A small program reads readsb's
output and writes hourly aggregates (aircraft heard per hour and day, busiest hours, the highest and farthest
aircraft) to `index.json`: no callsigns, registrations, tracks, positions, coverage map or range ring until the legal
check (`docs/SOURCES.md`) allows more.

**Meteor radar.** Its own V4L on a distant FM station's channel, found by listening at night; the channel and the
station are kept in the private repository only. A Python echo logger watches a narrow band around the carrier,
records each echo's time, strength and length, rejects aircraft reflections (long, with a drifting Doppler shift) and
saves a spectrogram of the strongest echoes. It never records or keeps the program. Published: meteors per hour,
shower nights against normal nights, a few spectrograms.

**The sky camera and its program (decided Dec 7, 2026: written for NGS, in place of Allsky or indi-allsky).** A
Raspberry Pi 5 (4 GB) with the HQ camera and a 1.55 mm fisheye lens under a heated dome at the top of the mast,
powered and networked over one PoE cable. The program, built in stages:

1. Capture: short exposures by day, long by night, with the switch at twilight set from the image's own brightness.
2. Every frame: the 20° horizon mask, no overlay of place or position, metadata removed, a web-sized copy.
3. The latest frame and `latest.json` (time, exposure, day or night, moon phase) pushed every 10–15 minutes; the page
   shows "Last updated N minutes ago" and "Camera offline" past about 30 minutes.
4. Tonight's timelapse (the last hour, hourly); each morning, last night's keogram, star trails and full timelapse.
   Decided Dec 11, 2026 by the developer: the pictures are published, although a starry all-sky picture shows the
   station's latitude (`skycam/README.md`, "Privacy"); times keep the date and hour only.
5. Meteor detection last (frame differences and straight-line detection, with satellites and aircraft rejected), and
   then "seen vs heard": the camera's meteors beside the radar's echoes, night by night.

**Pushing a live picture to GitHub.** GitHub Pages has a soft limit of 10 builds an hour; the page therefore reads the
camera's files from this repository's `data` branch (raw links, cached for about 5 minutes), so nothing on the NEDAP
site is rebuilt for it. The camera commits normally on each push and the `data` branch is squashed to one commit once
a night, rather than force-pushed every few minutes; the latest frame and the last few nights are kept, older files
pruned, as in `docs/RETENTION.md`. A different free host is looked at only if these limits prove too tight.

## Order of work

1. On a desk, before the antennas: the OS, the driver, the serials, and each program started against a radio with no
   antenna (they must start, open the right radio and stop cleanly).
2. The upload, tested with sample products against `dev/check_data.py`.
3. With the antennas on a stand: GOES first (always on, easiest to judge), then Meteor, then SatNOGS, then the ISS at
   the next event.
4. On the mast: the same services, with only the minimum elevations and gains adjusted.

## Sources (checked Dec 6, 2026)

- SatDump: GitHub `satdump/satdump` and `docs.satdump.org` (CLI live mode, the autotrack configuration, SatDump 2.0
  alpha).
- usradioguy.com, "Receiving GOES HRIT with SatDump" (headless command, Pi 5 8 GB, systemd service).
- Docker Hub, `librespace/satnogs-client` (images for linux/amd64, arm64 and arm/v7), checked Dec 7, 2026.
- goestools documentation, "A minimal LRIT/HRIT receiver" (HRIT CPU load on a Raspberry Pi 2).
- Nooelec, "Receiving Weather Satellite Images Using SatDump" (about 6 dB SNR or more).
- RTL-SDR Blog, V4 and V4L user guides (driver, 4.5 V bias tee, 180 mA, `rtl_biast`).
- SatNOGS: client documentation, Docker Hub `librespace/satnogs-client`, Libre Space community install guide.
- SatNOGS DB, satellites 57166 and 59051; WMO OSCAR, Meteor-M N2-3 and N2-4.
- AMSAT-UK, "ISS Slow Scan TV"; ARISS, "Contact the ISS"; SkyRoof user's guide, "Receive SSTV".
- slowrx (Rust port, docs.rs), Open-SSTV, `raufaser/pd120_decoder`, `colaclanth/sstv` (GitHub).
- GitHub Docs, "GitHub Pages limits" (soft limit of 10 builds an hour, 100 GB a month), checked Dec 7, 2026.
- Justice Laws, Radiocommunication Act, s. 2, 9(2), 9(3), checked Dec 7, 2026.
