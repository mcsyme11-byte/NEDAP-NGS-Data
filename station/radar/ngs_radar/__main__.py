# NEDAP Ground Station (NGS) · station/radar/ngs_radar/__main__.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The meteor-radar echo logger, around the clock on radio 6 (station/radar/README.md):

  rtl_sdr -d NGS-R6 -f <tuned Hz> -s 250000 -g <gain> - | python3 -m ngs_radar - --config ../config.local.toml
  python3 -m ngs_radar recording.cu8 --start 2026-12-20T03:00:00Z --config ...    (a recording, for tests)

Settings, [radar] in the station's private settings (the channel is never written anywhere else):
  rate        250000 (radio 6's sample rate)
  format      cu8
  channel     [lo, hi], the station's channel in Hz relative to the tuned frequency (tuning off the channel keeps the
              radio's own centre spike out of it), for example [20000, 120000]
  references  [[lo, hi], ...], empty parts of the span, for example [[-110000, -30000]]
  start_db, end_db, min_s, long_s   the detector (6, 3, 0.08, 10; station/radar/README.md)
  state       ~/ngs/radar (the full echo log, on the station only)
  out         ~/ngs/outbox (the hourly counts and pictures, for the upload)
The tuned frequency itself is only in the record command. If the samples stop for --silence-limit seconds (default
300 when reading a pipe), the logger stops with exit status 4 so its service starts the radio again.
"""
import argparse
import os
import signal
import sys
import tomllib
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'common'))

from ngs_common import iq  # noqa: E402

from . import echoes as E  # noqa: E402
from . import store  # noqa: E402

LISTENED_EVERY_S = 60.0


class _Silence(Exception):
    pass


def _silence(signum, frame):
    raise _Silence


def settings_from(raw):
    r = raw.get('radar', {})
    s = E.Settings(fs=float(r.get('rate', 250000)), channel=tuple(float(v) for v in r['channel']),
                   references=[tuple(float(v) for v in b) for b in r['references']],
                   start_db=float(r.get('start_db', E.START_DB)), end_db=float(r.get('end_db', E.END_DB)),
                   min_s=float(r.get('min_s', E.MIN_S)), long_s=float(r.get('long_s', E.LONG_S)))
    if len(s.channel) != 2 or any(len(b) != 2 for b in s.references):
        raise ValueError('each band is [lo, hi]')
    s.check()
    return s, r


def main(argv=None):
    ap = argparse.ArgumentParser(prog='ngs_radar', description='The NGS meteor-radar echo logger.')
    ap.add_argument('source', help='radio samples: a file, or - for the standard input')
    ap.add_argument('--config', required=True)
    ap.add_argument('--start', help='the recording\'s start (UTC, e.g. 2026-12-20T03:00:00Z); default: now')
    ap.add_argument('--silence-limit', type=int, metavar='SECONDS')
    a = ap.parse_args(argv)
    with open(a.config, 'rb') as f:
        raw = tomllib.load(f)
    try:
        s, r = settings_from(raw)
    except (KeyError, ValueError, TypeError) as e:
        raise SystemExit(f'the [radar] settings: {e}')
    if s.fs < 225001 or s.fs > 3200000:
        raise SystemExit('rate: rtl_sdr takes 225,001 to 300,000 or 900,001 to 3,200,000 samples a second')
    state = os.path.expanduser(r.get('state', '~/ngs/radar'))
    out = os.path.expanduser(r.get('out', '~/ngs/outbox'))
    fmt = r.get('format', 'cu8')
    if a.start:
        start = datetime.fromisoformat(a.start.replace('Z', '+00:00')).astimezone(timezone.utc)
    else:
        start = datetime.now(timezone.utc)
    limit = a.silence_limit if a.silence_limit is not None else (300 if a.source == '-' else 0)
    if not 0 <= limit <= 86400:
        raise SystemExit('--silence-limit must be 0 (off) to 86400 seconds')
    logger = E.Logger(s, start)
    counted = {'meteor': 0, 'long': 0}
    noted = 0.0                                            # seconds of listening already written

    def keep(echoes):
        for e in echoes:
            counted[e.kind] += 1
            try:
                store.record(e, state, out, s)
            except OSError as err:                         # a full disk: the echo is lost, the logger goes on
                print(f'cannot keep an echo: {err}', file=sys.stderr, flush=True)

    def note(force=False):
        nonlocal noted
        if force or logger.seconds - noted >= LISTENED_EVERY_S:
            try:
                store.add_listened(state, start + timedelta(seconds=noted), logger.seconds - noted)
                store.write_day((start + timedelta(seconds=logger.seconds)).strftime('%Y-%m-%d'), state, out)
                noted = logger.seconds
            except OSError as err:
                print(f'cannot note the time listened: {err}', file=sys.stderr, flush=True)

    if limit:
        signal.signal(signal.SIGALRM, _silence)
        signal.alarm(limit)
    status = 0
    stream = sys.stdin.buffer if a.source == '-' else open(a.source, 'rb')
    try:
        for chunk in iq.read_chunks(stream, fmt, 1 << 18):
            if limit:
                signal.alarm(limit)                        # samples came: the radio is alive
            keep(logger.process(chunk))
            note()
        keep(logger.flush())
    except _Silence:
        print(f'no samples for {limit} s: stopping, so the radio is started again', file=sys.stderr, flush=True)
        status = 4
    except KeyboardInterrupt:
        pass
    finally:
        if limit:
            signal.alarm(0)
        if stream is not sys.stdin.buffer:
            stream.close()
        note(force=True)
    print(f"{logger.seconds:.0f} s listened; {counted['meteor']} meteor echoes, {counted['long']} long", flush=True)
    return status


if __name__ == '__main__':
    sys.exit(main())
