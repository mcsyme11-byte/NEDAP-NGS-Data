<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# The sky-brightness reader (the project's own)

Reads the Adafruit TSL2591 light sensor under the sky camera's dome, on the camera's Raspberry Pi over I2C, and turns
the readings into the sky's brightness in magnitudes per square arcsecond. **Every value is an estimate**, never a
calibrated reading (decided Dec 11, 2026). Written Dec 11, 2026, before the hardware (NGS General's handoff of that
day); checked on the real sensor at the bench build. The facts and their sources are in `station/RESEARCH.md`,
"Sky-quality sensor".

```
python3 -m ngs_skyq once --config ../config.local.toml      one reading, printed
python3 -m ngs_skyq run  --config ../config.local.toml      a reading every interval_s (60), for ever
```

## The rules

| Step | Rule |
|---|---|
| Reading | 600 ms at 9876x gain, the sensor's most sensitive setting |
| Lux | counts per lux = 600 x 9876 / 408 = 14,524; lux = max(CH0 - 1.64 CH1, 0.59 CH0 - 0.86 CH1) / counts per lux |
| Sky brightness | m = -2.5 log10((lux / pi) / 108,000) |
| Kept | only at night (the Sun 18 degrees below the horizon, from the station's position in its private settings; without one, only light under 1 lux) and not saturated (either channel at its top count: twilight, the Moon or bright cloud) |
| The limit | under 50 counts (twice the dark count) a reading is "darker than 20.0", not a number |
| The hour | the median of its kept readings, those under the limit counted at it; at least 3 readings; a median at the limit makes the hour "darker than 20.0"; whether the Moon was up is kept as a flag |

Example: CH0 = 140 and CH1 = 20 give (140 - 32.8) / 14,524 = 0.00738 lux and 19.2 mag/arcsec².

## What it writes

- On the Pi only: every reading with its full time, `~/ngs/skyq/readings-<UTC date>.jsonl`.
- For the upload: `<out>/sky/brightness/<UTC date>.json`, the hourly values with the UTC date and hour only
  (`2026-12-20T03`), `"estimate": true` and the limit, and no position. The Pi copies it to the mini PC with the
  camera's files (`station/skycam/systemd/ngs-skycam-sync.*`), and the upload publishes them from there (`station/upload/README.md`, "The products"; formats in `docs/FORMAT.md`). Day files older than 40 days
  are removed from the Pi's outbox.

## Settings

`[station]` `lat`, `lon` (private settings only) and `[skyq]`: `bus` (1), `interval_s` (60), `state`
(`~/ngs/skyq`), `out` (`~/ngs/outbox`).

## How it was checked

12 tests (`tests/test_skyq.py`), on a made-up sensor behind a made-up I2C bus: the register writes (`0xA0 0x03` to turn
it on, `0xA1 0x35` for 9876x and 600 ms), the ID check, a reading back to its sky brightness within 0.02; the worked
example; lamplight using the equation's second term (301.92 lux from CH0 1000, CH1 600 at 1x and 100 ms); the
conversion both ways and Crumey's "truly dark sky" (21.83 mag/arcsec² = 2 x 10^-4 cd/m²); the limit (20.0); each rule
(night, twilight, saturation of either channel, darker, no position); the hours (median, darker, the Moon, too few);
the files (date and hour only, no position, a line cut short by a power cut). 13 parts were broken on purpose; each
is caught (two after new test cases).
