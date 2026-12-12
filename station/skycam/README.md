<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# The sky camera's program (the project's own)

Runs on the sky camera's Raspberry Pi 5 with the HQ camera and its 1.55 mm fisheye (`station/DESIGN.md`, "The sky
camera and its program", decided Dec 7, 2026: written for NGS). Written Dec 11, 2026, before the hardware (NGS
General's handoff of that day), and tested on a made-up sky; the camera itself is checked at the bench build.

```
python3 -m ngs_skycam run   --config ../config.local.toml      for ever: a picture, then whatever is due
python3 -m ngs_skycam once  --config ../config.local.toml      one picture, written as the latest
python3 -m ngs_skycam night 2026-12-13 --config ...            rebuild one night's products from its frames
python3 -m unittest discover -s tests                          the tests (31; about 50 s)
```

Needs the Pi's own Debian packages only: `python3-picamera2`, `python3-opencv`, `python3-numpy`, `ffmpeg`, `rsync`.
Services: `systemd/ngs-skycam.service` (the program) and `systemd/ngs-skycam-sync.service` and `.timer` (the copy to
the mini PC; its address in `/etc/ngs/sync.env` on the Pi, set at the bench).

## Privacy: the pictures are published (decided Dec 11, 2026 by the developer)

A clear night's picture of the whole sky shows where it was taken: the star at the middle of the picture is overhead,
and its position among the stars is the station's latitude (within a fraction of a degree from one frame; star trails
circle the pole, whose height is the latitude). With the time, the stars also give the longitude (to about 7 degrees
with the hour only, closer with the minute). The Sun's path across the day's pictures gives the latitude too. The 20°
mask hides the house and the neighbours, not this.

**Decided Dec 11, 2026 by the developer: the pictures are published**, accepting that the latitude can be worked out
from them (the station's SatNOGS page already gives its position to about 11 km, `docs/PRIVACY.md`). Everything else
stays: the 20° mask, no metadata, and times with the UTC date and hour only, which keeps the longitude rough.
The camera's files are in `docs/FORMAT.md` and `dev/check_data.py` (Data & Publishing, Dec 11, 2026): publishing is
turned on in the station's private settings (`publish = true`) at the camera's installation. The program's own
default stays off, so a missing setting publishes nothing; while off, the same files are written on the Pi only, under
`state/unpublished/`.

## The rules

| Step | Rule |
|---|---|
| Exposure | from the last picture's median sky level inside the mask: next = last x target / level, at most 4x up or down a frame; exposure first, gain only once the exposure is at its longest (15 s) |
| Day or night | from the exposure the sky needs (the image's own brightness, not a clock): night once it needs 0.5 s or more, day again only under 0.1 s; day aims at level 110, night at 40 |
| Pictures | day: one every 60 s; night: one after another |
| The lens | equidistant (to confirm at the bench): r = r90 x (90 - altitude) / 90 from the zenith; looking up, east is left of north |
| Every frame | turned north up, cut to the horizon circle, 1080 px square; everything under 20° black (the mask can be raised, never lowered: the program refuses a lower one); JPEG with no metadata (checked on every write) |
| Latest | `latest.jpg` and `latest.json` every 10 minutes: the UTC date and hour (`time_precision = "minute"` only if the developer chooses), exposure, gain, day or night, the Moon's phase and lit fraction |
| Timelapses | each hour of the night, the last hour as `tonight.mp4`; each morning the whole night; H.264, 25 frames a second, no metadata or encoder settings; kept under 45 MB (the data check allows 50) by compressing harder, then shrinking to 720 or 540 px; a failure is reported and the night's other products are still made |
| Keogram | one column per night frame: the north-south line through the zenith, 3 px wide, 540 px tall, north at the top |
| Star trails | each pixel's brightest value over the night's frames darker than level 60 |
| Meteors | see below; published as counts per UTC hour with the minutes watched |
| Night's name | the local date of its evening (local time minus 12 hours): a picture at 03:00 on Dec 14 belongs to the night of Dec 13 |
| On the Pi | the night frames for 3 nights, meteor frames for 30 |

**Meteors.** Each night frame minus the last (brightening only); pixels above the change's own noise (median + 6 x
the median absolute deviation, at least 12 levels) after removing single pixels; groups of 12 pixels or more at least
18 px long and 4 times longer than wide are streaks; pieces on one line with ends within 30 px are one streak (a
bright star breaks a streak). A frame whose sky brightened overall by 6 levels or more (cloud, the Moon), changed over
more than 2% or holds more than 60 groups finds nothing. A meteor is in one frame only; a satellite or an aircraft
continues on the same line (within 12° and 15 px) in the frame before or after, so a streak counts only with no such
continuation, decided one frame late.

Example: a streak 98 px long and 4 px wide, from (100, 120) to (190, 160), in frame 6 only: one meteor. The same
streak moved 50 px along its line in frames 4 to 7: a satellite, none.

## What it writes

- On the Pi only (`state`, `~/ngs/skycam`): `frames/<night>/<UTC time>.jpg` and `frames.jsonl` (level, exposure);
  `meteors-<night>.jsonl` (frame, position in the picture, angle, length) and `meteor-frames/<night>/`.
- For the upload, only with `publish = true` (`out`, `~/ngs/outbox`), with the UTC date and hour only: `sky/latest.jpg`,
  `sky/latest.json`, `sky/tonight.mp4`, `sky/nights/<night>/keogram.jpg`, `startrails.jpg`, `timelapse.mp4`,
  `meteors.json`; the last 8 nights are kept there. `systemd/ngs-skycam-sync.*` copies them to the mini PC every 5
  minutes, and the upload publishes them from there (`station/upload/README.md`, "The products"; formats in `docs/FORMAT.md`).

## Settings

`[skycam]`: `width` (2028), `height` (1520), `web_size` (1080), `max_exposure_s` (15), `max_gain` (16),
`colour_gains` ([2.0, 1.6], to set at the bench), `day_interval_s` (60), `latest_every_s` (600), `keep_nights` (3),
`publish` (false; set true on the station, decided Dec 11, 2026), `time_precision` ("hour"), `state`, `out`; `[skycam.lens]`: `cx`, `cy`, `r90` (pixels; default the
frame's centre and 48% of its height), `north_deg` (clockwise from the top), `mask_alt` (20, never lower). The lens
values are measured at the bench from a picture of the sky.

## To confirm at the bench build

The lens's projection and its centre and radius; north's angle; the HQ camera's settling time for a new exposure
(`SETTLE` frames), its longest exposure and gain, the colour gains; the meteor thresholds on real frames (aircraft
lights, satellites, hot pixels, snow on the dome).

## How it was checked

31 tests (`tests/test_skycam.py`) on a made-up sky (stars turning about the pole once a sidereal day, noise, drawn
streaks): the lens directions (zenith, north up, east left, equidistant, a turned camera); a dot found again in the
north-up web copy within 2.5 px at three camera angles; nothing under 20° at any azimuth; a lowered mask refused;
the exposure settling on its targets, night and day with the gap between them, gain only past the longest exposure,
white and black stepping 4x; JPEGs with only the image (EXIF and comments refused); meteors: nothing from stars and
noise, a one-frame meteor found where it was drawn, a satellite over four frames rejected, a dot and a wide patch rejected, a whole-sky
change finding nothing, two meteors in following frames on different lines both found, parallel ones too; the keogram (size, north at
the top) and star trails (bright frames left out); the timelapse (H.264, every frame, no time, place, title or encoder
settings; one too big compressed to fit, or refused with nothing left behind); a whole made-up evening, night and morning (the night's products, one meteor in its hour, about 2.5 hours
watched, nothing in the files with a minute or a position, every JPEG clean); nothing in the outbox while publishing
is off; rebuilding a night and pruning old frames; the night's names; the command with the made-up sky; a lowered mask
refused by the command. 25 parts were broken on purpose; each is caught (two after new tests).
