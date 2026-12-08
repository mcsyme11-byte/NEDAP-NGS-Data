# NEDAP Ground Station (NGS) · station/sstv/ngs_sstv/__main__.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Command line, run from station/sstv, on a recording of one pass during an ARISS SSTV event:

  python3 -m ngs_sstv --audio 48000 pass.wav --to ~/ngs/inbox --start 2026-12-24T18:30:00
  python3 -m ngs_sstv --iq 240000 pass.cu8 --to ~/ngs/inbox --start ...        radio samples (cu8, as rtl_sdr writes)

Each picture found is written to <inbox>/iss/sstv/ as a PNG with its description (.json: image, date, event)
written last, the form the upload reads (station/upload/README.md). The upload re-saves every picture from its
pixels alone, so nothing else in the file is published. Without --to, pictures go to the current folder.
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

from . import decode  # noqa: E402
from . import modes as M  # noqa: E402


def read_audio(path, rate):
    """16-bit audio as floats: a WAV file (its first channel, at its own rate), or raw mono at the given rate."""
    if path.lower().endswith('.wav'):
        with wave.open(path, 'rb') as w:
            if w.getsampwidth() != 2:
                raise SystemExit('WAV must be 16-bit')
            ch = w.getnchannels()
            data = np.frombuffer(w.readframes(w.getnframes()), '<i2')
            return data[::ch].astype(np.float32) / 32768.0, float(w.getframerate())
    with open(path, 'rb') as f:
        data = f.read()
    data = data[:len(data) - len(data) % 2]
    return np.frombuffer(data, '<i2').astype(np.float32) / 32768.0, float(rate)


def utc(text):
    """A time given on the command line, in UTC: a time with a zone is converted; one without is taken as UTC."""
    t = datetime.fromisoformat(text)
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


def save(picture, folder, when, event):
    """Write the picture, then its description (through a temporary name, so a description that exists always
    describes a complete picture)."""
    from PIL import Image
    os.makedirs(folder, exist_ok=True)
    stem = f'{when:%Y%m%dT%H%M%S}-{picture.mode.name}'
    png = os.path.join(folder, stem + '.png')
    fd, tmp = tempfile.mkstemp(dir=folder, prefix='.tmp-', suffix='.png')
    with os.fdopen(fd, 'wb') as f:                               # through a temporary name too, so a re-run never
        Image.fromarray(picture.rgb, 'RGB').save(f, 'PNG')       # leaves a description over a half-written picture
        f.flush()
        os.fsync(f.fileno())                                     # the picture is on the disk before its description
    os.replace(tmp, png)
    desc = {'image': stem + '.png', 'date': when.strftime('%Y-%m-%d'), 'event': event}
    fd, tmp = tempfile.mkstemp(dir=folder, prefix='.tmp-')
    with os.fdopen(fd, 'w') as f:
        json.dump(desc, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, os.path.join(folder, stem + '.json'))
    return png


def main(argv=None):
    ap = argparse.ArgumentParser(prog='ngs_sstv', description='The NGS SSTV decoder (PD120, Robot 36).')
    ap.add_argument('source', help='a recording of one pass')
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument('--iq', type=float, metavar='RATE', help='radio samples (cu8) at RATE Hz')
    src.add_argument('--audio', type=float, metavar='RATE',
                     help='audio: raw 16-bit mono at RATE Hz, or a WAV file (its own rate is used)')
    ap.add_argument('--to', metavar='INBOX', help='the upload inbox; pictures go to INBOX/iss/sstv/')
    ap.add_argument('--start', required=True,
                    help='when the recording started, e.g. 2026-12-24T18:30:00 (UTC unless a zone is given)')
    ap.add_argument('--event', default='ARISS SSTV', help='the event name for the description')
    a = ap.parse_args(argv)

    start = utc(a.start)
    if a.iq is not None:
        if a.iq < 32000:
            raise SystemExit('--iq: the rate must be at least 32000 Hz (the FM channel is 30 kHz wide)')
        rx = dsp.FmReceiver(a.iq)
        parts = []
        with open(a.source, 'rb') as f:                          # streamed: memory for the audio only
            for chunk in iq.read_chunks(f, 'cu8', 1 << 20):
                parts.append((rx.process(chunk) / 5000.0).astype(np.float32))
        audio = np.concatenate(parts) if parts else np.zeros(0, np.float32)
        rate = rx.audio_rate
    else:
        audio, rate = read_audio(a.source, a.audio)
    if rate < decode.MIN_RATE:
        raise SystemExit(f'audio at {rate:g} Hz cannot carry SSTV: at least {decode.MIN_RATE:g} Hz is needed')

    folder = os.path.join(os.path.expanduser(a.to), 'iss', 'sstv') if a.to else '.'
    pictures = decode.decode(audio, rate)
    for p in pictures:
        when = start + timedelta(seconds=p.start_s)
        path = save(p, folder, when, a.event)
        extra = ('; ' + '; '.join(p.notes)) if p.notes else ''
        print(f'{p.mode.name}: {p.lines_received} of {M.repeats(p.mode)} lines, {p.syncs_found} syncs found, clock {p.clock_ratio:.5f}{extra} -> {path}')
    if not pictures:
        print('no picture found')
    return 0 if pictures else 3          # 3: nothing decoded (the scheduler counts the pass as failed)


if __name__ == '__main__':
    sys.exit(main())
