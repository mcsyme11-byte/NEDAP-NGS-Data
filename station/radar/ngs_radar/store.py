# NEDAP Ground Station (NGS) · station/radar/ngs_radar/store.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""What the echo logger keeps and what it gives the upload.

On the station only: every echo with its full time, <state>/echoes-<UTC date>.jsonl, the seconds listened in each
hour, <state>/listened-<UTC date>.json, and which pictures are the day's strongest, <state>/strongest-<UTC date>.json.

For the upload (its place in the published data waits for Data & Publishing, docs/FORMAT.md):
  <out>/radar/<UTC date>.json    the hours: meteors, long_echoes, minutes_listened, the UTC date and hour only
  <out>/radar/<UTC date>-N.png   pictures of the day's PICTURES strongest meteor echoes (power over time and
                                 frequency, relative to the channel: no frequency, no program), and their .json
                                 (the hour, the duration, the peak, the axes)
"""
import io
import json
import os
import tempfile
from datetime import datetime, timedelta, timezone

import numpy as np
from PIL import Image

from . import echoes as E

PICTURES = 5
RANGE_DB = (0.0, 30.0)                 # the colour scale of the pictures: noise to 30 dB above it


def _atomic(path, data, binary=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix='.tmp-')
    try:
        with os.fdopen(fd, 'wb' if binary else 'w') as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _colours():
    """A dark-to-bright scale (black, blue, cyan, yellow, white), 256 entries."""
    stops = [(0, (0, 0, 0)), (0.3, (20, 40, 140)), (0.6, (0, 190, 220)), (0.85, (250, 220, 40)), (1, (255, 255, 255))]
    lut = np.zeros((256, 3), np.uint8)
    for i in range(256):
        x = i / 255
        for (a, ca), (b, cb) in zip(stops, stops[1:]):
            if a <= x <= b:
                f = (x - a) / (b - a)
                lut[i] = [round(ca[k] + f * (cb[k] - ca[k])) for k in range(3)]
                break
    return lut


LUT = _colours()


def picture_png(rows):
    """PNG bytes: time downwards, frequency across, each frame 2 px tall; no text, no metadata."""
    a = np.clip((np.asarray(rows) - RANGE_DB[0]) / (RANGE_DB[1] - RANGE_DB[0]), 0, 1)
    img = LUT[(a * 255).astype(np.uint8)]
    img = np.repeat(img, 2, axis=0)
    out = io.BytesIO()
    Image.fromarray(img, 'RGB').save(out, 'PNG')
    return out.getvalue()


def _load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def record(echo, state, out, settings):
    """Keeps an echo on the station; rewrites its day's hours and, if it is among the strongest, its picture."""
    date = echo.start.strftime('%Y-%m-%d')
    os.makedirs(state, exist_ok=True)
    line = {'start': echo.start.strftime('%Y-%m-%dT%H:%M:%S.%fZ'), 'duration_s': echo.duration_s,
            'peak_db': echo.peak_db, 'kind': echo.kind}
    path = os.path.join(state, f'echoes-{date}.jsonl')
    with open(path, 'ab+') as f:
        f.seek(0, os.SEEK_END)
        cut = False
        if f.tell():
            f.seek(-1, os.SEEK_END)
            cut = f.read(1) != b'\n'                      # a line cut short by a power cut: start a new one
        f.write((('\n' if cut else '') + json.dumps(line) + '\n').encode())
    if echo.kind == 'meteor' and echo.picture is not None and len(echo.picture):
        _keep_picture(echo, date, state, out, settings)
    write_day(date, state, out)


def _keep_picture(echo, date, state, out, settings):
    folder = os.path.join(out, 'radar')
    best = _load_json(os.path.join(state, f'strongest-{date}.json'), [])
    if len(best) >= PICTURES and echo.peak_db <= min(b['peak_db'] for b in best):
        return
    slot = len(best) + 1 if len(best) < PICTURES else min(best, key=lambda b: b['peak_db'])['slot']
    best = [b for b in best if b['slot'] != slot] + [{'slot': slot, 'peak_db': echo.peak_db}]
    _atomic(os.path.join(folder, f'{date}-{slot}.png'), picture_png(echo.picture), binary=True)
    _atomic(os.path.join(folder, f'{date}-{slot}.json'), json.dumps({
        'image': f'{date}-{slot}.png', 'hour': echo.hour, 'duration_s': echo.duration_s, 'peak_db': echo.peak_db,
        'seconds_per_pixel': round(E.NFFT * E.AVERAGE / settings.fs / 2, 4),
        'offset_hz': list(E.picture_offsets(settings)), 'colour_db': list(RANGE_DB)}))
    _atomic(os.path.join(state, f'strongest-{date}.json'), json.dumps(best))


def add_listened(state, start, seconds):
    """Adds `seconds` of listening from `start` to the hours they fall in."""
    t, left = start, seconds
    while left > 1e-9:
        date, hour = t.strftime('%Y-%m-%d'), t.strftime('%Y-%m-%dT%H')
        nxt = t.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        part = min(left, (nxt - t).total_seconds())
        path = os.path.join(state, f'listened-{date}.json')
        d = _load_json(path, {})
        d[hour] = round(d.get(hour, 0.0) + part, 3)
        os.makedirs(state, exist_ok=True)
        _atomic(path, json.dumps(d))
        t, left = t + timedelta(seconds=part), left - part


def write_day(date, state, out):
    echoes = []
    path = os.path.join(state, f'echoes-{date}.jsonl')
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                try:
                    d = json.loads(line)
                    t = datetime.strptime(d['start'], '%Y-%m-%dT%H:%M:%S.%fZ').replace(tzinfo=timezone.utc)
                    echoes.append(E.Echo(t, d['duration_s'], d['peak_db'], d['kind']))
                except (ValueError, KeyError, TypeError):
                    continue                              # a line cut short by a power cut
    listened = _load_json(os.path.join(state, f'listened-{date}.json'), {})
    # long_echoes, not long: the data check refuses a key named long (it reads as a longitude; docs/FORMAT.md)
    hours = [{'hour': h.hour, 'meteors': h.meteors, 'long_echoes': h.long,
              'minutes_listened': round(h.listened_s / 60, 1)}
             for h in E.hourly(echoes, listened)]
    _atomic(os.path.join(out, 'radar', f'{date}.json'), json.dumps({'date': date, 'hours': hours}, indent=1))
