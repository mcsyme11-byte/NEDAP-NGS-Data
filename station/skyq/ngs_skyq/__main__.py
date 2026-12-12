# NEDAP Ground Station (NGS) · station/skyq/ngs_skyq/__main__.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The sky-brightness reader, on the sky camera's Raspberry Pi (station/skyq/README.md):

  python3 -m ngs_skyq once --config ../config.local.toml      one reading, printed
  python3 -m ngs_skyq run  --config ../config.local.toml      a reading every interval_s, for ever

Settings: [station] (lat, lon: the station's position, only in its private settings, used for the Sun and the Moon)
and [skyq]: bus (1), interval_s (60), state (the full readings, kept on the Pi only: ~/ngs/skyq) and out (the folder
the hourly values go to for the upload: ~/ngs/outbox). The hourly file, <out>/sky/brightness/<UTC date>.json, holds
the values with the UTC date and hour only, marked as estimates.
"""
import argparse
import json
import os
import sys
import tempfile
import time
import tomllib
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'common'))

from ngs_common import astro  # noqa: E402

from . import brightness as B  # noqa: E402
from . import reader as R  # noqa: E402
from . import tsl2591 as T  # noqa: E402

GAIN, TIME_MS = 9876, 600


def _atomic(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix='.tmp-')
    try:
        with os.fdopen(fd, 'w') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def take(sensor, now, position):
    ch0, ch1 = sensor.read()
    sun = moon = None
    if position:
        sun = astro.sun_altitude(now, *position)
        moon = astro.moon_altitude(now, *position)
    return R.judge(R.Reading(now, ch0, ch1, GAIN, TIME_MS, sun, moon), T.max_count(TIME_MS))


def _line(r):
    d = asdict(r)
    d['time'] = r.time.strftime('%Y-%m-%dT%H:%M:%SZ')
    return json.dumps(d)


def load_day(state, date):
    path = os.path.join(state, f'readings-{date}.jsonl')
    out = []
    if not os.path.exists(path):
        return out
    with open(path) as f:
        for line in f:
            try:
                d = json.loads(line)
                d['time'] = datetime.strptime(d['time'], '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
                out.append(R.Reading(**d))
            except (ValueError, TypeError, KeyError):
                continue                                   # a line cut short by a power cut
    return out


def day_file(date, readings):
    limit = B.limit_magnitude(GAIN, TIME_MS)
    hours = []
    for h in R.hours(readings, limit):
        if h.value is None and h.darker_than is None:
            continue
        e = {'hour': h.hour, 'readings': h.readings, 'moon_up': h.moon_up}
        e.update({'value': h.value} if h.value is not None else {'darker_than': h.darker_than})
        hours.append(e)
    return {'date': date, 'unit': 'mag/arcsec2', 'estimate': True, 'limit': round(limit, 1), 'hours': hours}


def record(r, state, out):
    """Keeps the reading on the Pi and rewrites that day's hourly file for the upload."""
    date = r.time.strftime('%Y-%m-%d')
    os.makedirs(state, exist_ok=True)
    with open(os.path.join(state, f'readings-{date}.jsonl'), 'a') as f:
        f.write(_line(r) + '\n')
    _atomic(os.path.join(out, 'sky', 'brightness', f'{date}.json'),
            json.dumps(day_file(date, load_day(state, date)), indent=1))
    prune(out, r.time)


KEEP_DAYS = 40


def prune(out, now):
    """Removes day files older than KEEP_DAYS from the outbox (the upload publishes 30 days)."""
    folder = os.path.join(out, 'sky', 'brightness')
    cut = (now - timedelta(days=KEEP_DAYS)).strftime('%Y-%m-%d')
    for name in os.listdir(folder):
        if name.endswith('.json') and len(name) == 15 and name[:10] < cut:
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass


def main(argv=None):
    ap = argparse.ArgumentParser(prog='ngs_skyq', description='The NGS sky-brightness reader (TSL2591).')
    ap.add_argument('command', choices=['once', 'run'])
    ap.add_argument('--config', required=True)
    a = ap.parse_args(argv)
    with open(a.config, 'rb') as f:
        raw = tomllib.load(f)
    st = raw.get('station') or {}
    position = (float(st['lat']), float(st['lon'])) if 'lat' in st and 'lon' in st else None
    cfg = raw.get('skyq', {})
    state = os.path.expanduser(cfg.get('state', '~/ngs/skyq'))
    out = os.path.expanduser(cfg.get('out', '~/ngs/outbox'))
    interval = float(cfg.get('interval_s', 60))
    bus = T.LinuxI2C(int(cfg.get('bus', 1)))
    try:
        sensor = T.TSL2591(bus)
        sensor.setup(GAIN, TIME_MS)
        sensor.read()                                      # the first integration after a change is discarded
        while True:
            now = datetime.now(timezone.utc).replace(microsecond=0)
            try:
                r = take(sensor, now, position)
            except OSError as e:                           # a loose wire: noted, tried again next time
                print(f'{now:%Y-%m-%dT%H:%M:%SZ} reading failed: {e}', file=sys.stderr, flush=True)
                if a.command == 'once':
                    return 1
                time.sleep(interval)
                continue
            if a.command == 'once':
                print(_line(r))
                return 0
            record(r, state, out)
            time.sleep(max(1.0, interval - TIME_MS / 1000 * 1.2))
    except T.SensorError as e:
        print(e, file=sys.stderr)
        return 2
    finally:
        try:
            sensor.off()
        except Exception:
            pass
        bus.close()


if __name__ == '__main__':
    sys.exit(main())
