# NEDAP Ground Station (NGS) · station/aprs/ngs_aprs/__main__.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Command line, run from station/aprs:

  rtl_sdr -d <serial> -f 145.825e6 -s 240000 - | python3 -m ngs_aprs --iq 240000 - --count-to ~/ngs/inbox
  python3 -m ngs_aprs --audio 48000 recording.wav           audio (WAV, or raw 16-bit mono with --audio RATE)

Each frame is printed in the usual text form (SOURCE>DEST,PATH:information) for the station's own log and for
comparison with Dire Wolf (ngs_aprs.compare); --quiet prints nothing. With --count-to, the day's count of frames is
kept in <inbox>/iss/aprs/<date>.json, the form the upload reads (station/upload/README.md). Only that count is ever
published (docs/PRIVACY.md): packets can carry people's positions, so they stay on the station.
"""
import argparse
import json
import os
import sys
import tempfile
import wave
from datetime import datetime, timedelta, timezone

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'common'))

from ngs_common import dsp, iq  # noqa: E402

from . import afsk  # noqa: E402


def _write_count(inbox, day, count):
    folder = os.path.join(os.path.expanduser(inbox), 'iss', 'aprs')
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix='.tmp-')
    with os.fdopen(fd, 'w') as f:
        json.dump({'date': day, 'packets': count}, f)
        f.flush()
        os.fsync(f.fileno())                                     # on the disk before the rename (a power cut)
    os.replace(tmp, os.path.join(folder, f'{day}.json'))       # written last, whole (the inbox rule)


def _read_count(inbox, day):
    """The day's count so far. A damaged file is never overwritten in silence: it is renamed to a name starting
    with a dot (which the upload ignores), kept for a look, and the count starts again from 0, with a warning."""
    path = os.path.join(os.path.expanduser(inbox), 'iss', 'aprs', f'{day}.json')
    try:
        with open(path) as f:
            d = json.load(f)
        n = d.get('packets') if isinstance(d, dict) else None
        if isinstance(n, int) and not isinstance(n, bool) and n >= 0 and d.get('date') == day:
            return n
    except FileNotFoundError:
        return 0
    except (OSError, ValueError):
        pass
    kept = os.path.join(os.path.dirname(path), f'.damaged-{day}-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json')
    os.replace(path, kept)
    print(f'warning: {path} was damaged; kept as {kept}; counting again from 0', file=sys.stderr)
    return 0


def utc(text):
    """A time given on the command line, in UTC: a time with a zone is converted; one without is taken as UTC."""
    t = datetime.fromisoformat(text)
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


def audio_blocks(source, rate):
    """Audio as float blocks: a WAV file (16-bit mono), or raw 16-bit little-endian mono at the given rate."""
    if source != '-' and source.lower().endswith('.wav'):
        with wave.open(source, 'rb') as w:
            if w.getsampwidth() != 2 or w.getnchannels() != 1:
                raise SystemExit('WAV must be 16-bit mono')
            rate = w.getframerate()
            yield rate
            while True:
                b = w.readframes(48000)
                if not b:
                    return
                yield np.frombuffer(b, '<i2').astype(np.float32) / 32768.0
    yield rate
    stream = sys.stdin.buffer if source == '-' else open(source, 'rb')
    carry = b''
    first = True
    while True:
        b = stream.read(96000)
        if not b:
            return
        if first and b.startswith(b'RIFF'):
            raise SystemExit('this is a WAV file: give its file name (ending in .wav), not raw audio')
        first = False
        b = carry + b
        whole = len(b) - len(b) % 2
        carry = b[whole:]
        yield np.frombuffer(b[:whole], '<i2').astype(np.float32) / 32768.0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='ngs_aprs', description='The NGS APRS (AX.25 / Bell 202) decoder.')
    ap.add_argument('source', help="a recording, or '-' for standard input")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument('--iq', type=float, metavar='RATE', help='radio samples (cu8, as rtl_sdr writes) at RATE Hz')
    src.add_argument('--audio', type=float, metavar='RATE', help='audio: WAV, or raw 16-bit mono at RATE Hz')
    ap.add_argument('--quiet', action='store_true', help='print no frames')
    ap.add_argument('--count-to', metavar='INBOX', help="keep the day's count in INBOX/iss/aprs/<date>.json")
    ap.add_argument('--start', help='UTC start time of a recording, e.g. 2026-12-24T18:30:00 (default: now)')
    a = ap.parse_args(argv)

    start = utc(a.start) if a.start else datetime.now(timezone.utc)
    if a.iq:
        rx = dsp.FmReceiver(a.iq)
        demod = afsk.Demodulator(rx.audio_rate)
        stream = sys.stdin.buffer if a.source == '-' else open(a.source, 'rb')
        blocks = (rx.process(chunk) for chunk in iq.read_chunks(stream, 'cu8', 262144))
    else:
        gen = audio_blocks(a.source, a.audio)
        demod = afsk.Demodulator(next(gen))
        blocks = gen

    counts = {}
    try:
        for block in blocks:
            for d in demod.process(block):
                day = (start + timedelta(seconds=d.time_s)).strftime('%Y-%m-%d')
                if day not in counts:
                    counts[day] = _read_count(a.count_to, day) if a.count_to else 0
                counts[day] += 1
                if a.count_to:
                    _write_count(a.count_to, day, counts[day])
                if not a.quiet:
                    print(d.frame.tnc2(), flush=True)
    except (BrokenPipeError, KeyboardInterrupt):
        pass
    print(f'{demod.stats["frames"]} frames', file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
