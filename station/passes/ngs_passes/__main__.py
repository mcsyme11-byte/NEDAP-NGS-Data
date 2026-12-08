# NEDAP Ground Station (NGS) · station/passes/ngs_passes/__main__.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Command line, run from station/passes:

  python3 -m ngs_passes fetch --config ../config.local.toml          download the elements that are due
  python3 -m ngs_passes list  --config ../config.local.toml [--hours 24] [--min-elevation 15]

The station's position is read from the [station] table of the settings file kept on the station only; it is
never printed. Times are UTC.
"""
import argparse
import sys
import tomllib
from datetime import datetime, timedelta, timezone

from . import celestrak, frames, passes, sgp4


def load_settings(path):
    with open(path, 'rb') as f:
        raw = tomllib.load(f)
    p = raw.get('passes', {})
    return {
        'cache': p.get('cache', '~/ngs/passes'),
        'satellites': [int(n) for n in p.get('satellites', [])],
        'min_elevation': float(p.get('min_elevation', 10.0)),
        'station': raw.get('station'),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(prog='ngs_passes', description='NGS pass prediction.')
    ap.add_argument('command', choices=['fetch', 'list'])
    ap.add_argument('--config', required=True, help='the station settings, e.g. ../config.local.toml')
    ap.add_argument('--hours', type=float, default=24.0)
    ap.add_argument('--min-elevation', type=float)
    a = ap.parse_args(argv)
    s = load_settings(a.config)
    cache = celestrak.Cache(s['cache'])

    if a.command == 'fetch':
        for note in celestrak.update(s['satellites'], cache):
            print(note)
        return 0

    st = s['station']
    if not st:
        print('the settings have no [station] table (lat, lon, height_m)', file=sys.stderr)
        return 2
    station = frames.Station(float(st['lat']), float(st['lon']), float(st.get('height_m', 0.0)))
    now = datetime.now(timezone.utc).replace(microsecond=0)
    end = now + timedelta(hours=a.hours)
    min_el = s['min_elevation'] if a.min_elevation is None else a.min_elevation
    found = []
    for norad in s['satellites']:
        el = cache.load(norad)
        if el is None:
            print(f'{norad}: no elements yet; run fetch first', file=sys.stderr)
            continue
        age = (now - el.epoch).total_seconds() / 86400
        if age > 7:
            print(f'{norad}: elements are {age:.0f} days old; predictions may be minutes off', file=sys.stderr)
        try:
            found += passes.find_passes(sgp4.Satellite(el), station, now, end, min_el)
        except (sgp4.DeepSpaceError, sgp4.PropagationError) as e:
            print(f'{norad}: {e}', file=sys.stderr)
    for p in sorted(found, key=lambda p: p.rise):
        mark = ('' if p.starts_in_window else ' (under way)') + ('' if p.ends_in_window else ' (continues)')
        print(f'{p.rise:%Y-%m-%d %H:%M:%S}  {p.set:%H:%M:%S}  max {p.max_elevation:4.1f}°  '
              f'{p.rise_azimuth:5.1f}° → {p.set_azimuth:5.1f}°  {p.name or p.norad_id}{mark}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
