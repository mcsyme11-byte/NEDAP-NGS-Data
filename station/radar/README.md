<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# The meteor-radar echo logger (the project's own)

Counts meteor echoes on a distant FM station's channel, received around the clock by radio 6 (`NGS-R6`). The channel
is normally empty at the station; a meteor's ionised trail reflects the distant transmitter for a fraction of a
second to a few seconds. **The program is never demodulated, recorded or kept**: the logger computes power spectra
only. **The channel and the station are kept in the private settings and the private repository only**; nothing it
writes for the upload names a frequency. Written Dec 11, 2026, before the hardware (NGS General's handoff of that
day), and tested on made-up signals; the first real checks are at the bench build and on the first nights.

```
rtl_sdr -d NGS-R6 -f <tuned Hz> -s 250000 -g <gain> - | python3 -m ngs_radar - --config ../config.local.toml
python3 -m ngs_radar recording.cu8 --start 2026-12-20T03:00:00Z --config ../config.local.toml
python3 -m unittest discover -s tests          the tests (26)
sudo cp systemd/ngs-radar.service /etc/systemd/system/      then fill in TUNED and GAIN there (README of the service)
```

The radio is tuned off the channel (for example 70 kHz below its middle), so the receiver's own centre spike stays
out of it. If the pipe gives no samples for 300 s, the logger stops with exit status 4 so its service restarts the
radio.

## The rules

| Step | Rule |
|---|---|
| Spectra | 4096-point FFTs with a Hann window, 3 averaged into a frame: one frame every 49 ms at 250,000 samples a second (61 Hz per bin) |
| Signal to noise | the channel's mean bin power over the median bin power of the reference bands (empty parts of the span), in dB; a spark or a change of gain raises both, so it cancels |
| Baseline | the median of the last 60 s of quiet frames; rise = signal to noise - baseline |
| An echo | starts at a rise of 6 dB, ends below 3 dB, counts if it lasted 0.08 s or more |
| Long | at 10 s an echo is closed as "long" (an aircraft, tropospheric lift, a new signal) and counted apart, not as a meteor; until it fades it goes into the baseline, so a signal that stays becomes the new baseline |
| Pictures | the day's 5 strongest meteor echoes: from 1 s before to 1.5 s after, 256 columns across the channel widened by a quarter each side, 0 to 30 dB above the noise |

Aircraft are told apart by length alone: their drifting Doppler shift (tens of hertz) cannot be seen under the FM
station's own swing of up to 75 kHz. The 10 s and the 6 dB are starting values, to be set from the first nights' echoes
marked by hand, then checked against published radio meteor counts (RMOB) on shower nights (`station/RESEARCH.md`).

Example: a quiet channel at 0.4 dB above the reference bands, baseline 0.4 dB; an echo lifts it to 12.4 dB for 0.6 s:
a rise of 12.0 dB, one meteor, in its UTC hour.

## What it writes

- On the station only (`state`, `~/ngs/radar`): every echo with its full time, `echoes-<UTC date>.jsonl`; the
  seconds listened in each hour, `listened-<UTC date>.json`; which pictures are the day's strongest.
- For the upload (`out`, `~/ngs/outbox`), with the UTC date and hour only:
  - `radar/<UTC date>.json`: for each hour, `meteors`, `long_echoes` and `minutes_listened` (an hour heard in part
    shows it). The key is `long_echoes`, not `long`: the data check refuses a key named `long` (Dec 11, 2026).
  - `radar/<UTC date>-1.png` to `-5.png` and their `.json` (the hour, length, peak, seconds per pixel row, the
    frequency range relative to the channel's middle, the colour scale). The PNGs carry no text or metadata.
  On the mini PC, the upload publishes them from there (`station/upload/README.md`, "The products"; formats in `docs/FORMAT.md`).

## Settings

`[radar]` in the private settings: `rate` (250000), `format` (`cu8`), `channel` (`[lo, hi]` Hz relative to the tuned
frequency), `references` (`[[lo, hi], ...]`), `start_db` (6), `end_db` (3), `min_s` (0.08), `long_s` (10), `state`,
`out`. The tuned frequency is only in the record command.

## How it was checked

26 tests (`tests/test_radar.py`) on made-up recordings: noise, a station's FM signal rising sharply and fading away
(meteor echoes of 0.25 to 8 s), a steady signal (an aircraft), sparks across the whole span and a 3x step in gain.
They check: noise alone gives nothing; three echoes found at their times (within 0.15 s), with their lengths, the
stronger with the higher peak and each in its own hour across 03:00; a blip under 0.08 s and an echo 1 dB above the
noise, or one peaking at 5 dB (between the end and start levels), are not counted; the shortest-echo setting;
sparks and the gain step give nothing; a long echo is counted apart and does not lift the
baseline; a signal that stays becomes the baseline and a meteor on it is still found; the same echoes whatever the
chunk size; an echo under way at the end is kept; the pictures; bad settings refused; the hours and minutes listened
(across midnight too); only the 5 strongest pictures kept; nothing for the upload with a minute, the channel or a
position, and PNGs with no text chunks; a line cut short by a power cut; the command end to end on an 8-bit
recording; a silent pipe stopping with status 4, and slow samples keeping it going. It handles 60 s of signal in 0.3 s
here. 16 parts were broken on purpose; 15 are caught (5 after new tests). The one not caught, taking the noise from
the whole span instead of the reference bands, gives the same counts on these signals (the channel is under half of
the span, so the median barely moves); the reference bands are kept because a real span may hold other signals.
