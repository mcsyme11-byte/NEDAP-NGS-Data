# NEDAP Ground Station (NGS) · station/passes/ngs_passes/__main__.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Command line, run from station/passes:

  python3 -m ngs_passes fetch --config ../config.local.toml          download the elements that are due
  python3 -m ngs_passes list  --config ../config.local.toml [--hours 24] [--min-elevation 15]
  python3 -m ngs_passes schedule --config ../config.local.toml [--hours 24]    plan, write and show the schedule
  python3 -m ngs_passes run --config ../config.local.toml                      keep to it, day and night

The schedule's chains and events are the [[schedule.chain]] and [[schedule.event]] tables of the settings
(config.example.toml shows them); schedule.py has the rules, runner.py how recordings are run.

The station's position is read from the [station] table of the settings file kept on the station only; it is
never printed. Times are UTC.
"""
import argparse
import signal
import sys
import time
import tomllib
from datetime import datetime, timedelta, timezone

from . import celestrak, frames, passes, runner, schedule, sgp4

PLAN_EVERY = timedelta(hours=1)
LOOK_BACK = timedelta(minutes=30)       # passes already under way are planned too (after a restart)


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


def make_plan(raw, cache, station, now, hours, warn=lambda m: print(m, file=sys.stderr)):
    """The schedule for the next `hours`, from the cached elements."""
    chains, events = schedule.chains_from_settings(raw)
    lowest = {}
    for c in chains:
        for n in c.frequencies:
            lowest[n] = min(lowest.get(n, 90.0), c.min_elevation)
    found = {}
    for norad, min_el in lowest.items():
        el = cache.load(norad)
        if el is None:
            warn(f'{norad}: no elements yet; run fetch first')
            continue
        age = (now - el.epoch).total_seconds() / 86400
        if age > 7:
            warn(f'{norad}: elements are {age:.0f} days old; predictions may be minutes off')
        try:
            found[norad] = passes.find_passes(sgp4.Satellite(el), station, now - LOOK_BACK, now + timedelta(hours=hours),
                                              min_el)
        except (sgp4.DeepSpaceError, sgp4.PropagationError) as e:
            warn(f'{norad}: {e}')
    return chains, schedule.plan(chains, schedule.candidates(chains, events, found))


def _station(s):
    st = s['station']
    if not st:
        return None
    return frames.Station(float(st['lat']), float(st['lon']), float(st.get('height_m', 0.0)))


def run(raw, s, cache, station, hours):
    """Keeps to the schedule until stopped (SIGTERM or Ctrl-C), planning again every hour. Nothing in one step stops
    the loop: errors are printed and the next step goes ahead; on stopping, every recording under way is stopped."""
    sched = raw.get('schedule', {})
    path = sched.get('file', '~/ngs/schedule.json')
    chains, _ = schedule.chains_from_settings(raw)
    inbox = raw.get('inbox') if sched.get('report_failed', True) else None
    r = runner.Runner(chains, sched.get('recordings', '~/ngs/recordings'),
                      log=lambda m: print(m, flush=True), inbox=inbox, idle=schedule.idle_from_settings(raw, chains))
    stopping = []
    signal.signal(signal.SIGTERM, lambda *a: stopping.append(1))
    next_plan = None                                   # on the monotonic clock: a clock step cannot delay a plan
    try:
        while not stopping:
            now = datetime.now(timezone.utc)
            if next_plan is None or time.monotonic() >= next_plan:
                next_plan = time.monotonic() + PLAN_EVERY.total_seconds()
                if sched.get('fetch', True):
                    try:
                        for note in celestrak.update(s['satellites'], cache):
                            print(note, flush=True)
                    except Exception as e:                  # the network is no reason to stop recording
                        print(f'fetch: {e}', file=sys.stderr, flush=True)
                try:
                    chains, p = make_plan(raw, cache, station, now, hours)
                    r.load(p.recordings)                   # taken first: a full disk cannot stop the plan
                    schedule.write(path, p, now)
                except Exception as e:
                    print(f'plan: {e!r}', file=sys.stderr, flush=True)
            try:
                due = r.tick(now)
            except Exception as e:                          # tick guards each recording; this is the last net
                print(f'tick: {e!r}', file=sys.stderr, flush=True)
                due = None
            wait = 30.0 if due is None else (due - datetime.now(timezone.utc)).total_seconds()
            wait = min(wait, next_plan - time.monotonic(), 30.0)
            t_end = time.monotonic() + max(0.2, wait)
            while not stopping and time.monotonic() < t_end:    # wakes within a second of a stop
                time.sleep(min(1.0, max(0.0, t_end - time.monotonic())))
    except KeyboardInterrupt:
        pass
    finally:
        r.stop_all(datetime.now(timezone.utc))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='ngs_passes', description='NGS pass prediction.')
    ap.add_argument('command', choices=['fetch', 'list', 'schedule', 'run'])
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

    station = _station(s)
    if station is None:
        print('the settings have no [station] table (lat, lon, height_m)', file=sys.stderr)
        return 2
    now = datetime.now(timezone.utc).replace(microsecond=0)
    if a.command in ('schedule', 'run'):
        with open(a.config, 'rb') as f:
            raw = tomllib.load(f)
        try:
            schedule.idle_from_settings(raw, schedule.chains_from_settings(raw)[0])
        except (KeyError, ValueError) as e:
            print(f'the [schedule] settings: {e}', file=sys.stderr)
            return 2
        if a.command == 'run':
            return run(raw, s, cache, station, a.hours)
        _, p = make_plan(raw, cache, station, now, a.hours)
        schedule.write(raw.get('schedule', {}).get('file', '~/ngs/schedule.json'), p, now)
        for r in p.recordings:
            print(f'{r.start:%Y-%m-%d %H:%M:%S}  {r.end:%H:%M:%S}  {r.radio:8} {r.chain:10} max {r.max_elevation:4.1f}°  '
                  f'{r.satellite}' + (f'  ({r.note})' if r.note else ''))
        for r, why in p.dropped:
            print(f'not recorded: {r.start:%Y-%m-%d %H:%M}  {r.satellite} ({r.chain}): {why}')
        return 0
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
