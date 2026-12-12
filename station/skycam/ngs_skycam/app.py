# NEDAP Ground Station (NGS) · station/skycam/ngs_skycam/app.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The sky camera's program: each picture, the latest frame, the hourly timelapse and each morning's night products.

On the Pi only (`state`): the night's web frames, frames/<night>/<UTC time>.jpg (kept for `keep_nights` nights, for
the timelapse and the morning's products); the meteors found, meteors-<night>.jsonl, with their frames.

For the upload, only while `publish` is on (`out`/sky/; off until the developer decides, see "Privacy" in the
README; while off, the same files go to `state`/unpublished/sky/ to be looked at on the Pi):
  latest.jpg, latest.json           every `latest_every_s` (600 s): the time to `time_precision` ("hour"), the
                                    exposure, day or night, the Moon's phase
  tonight.mp4                       the last hour's timelapse, each hour of the night
  nights/<night>/keogram.jpg, startrails.jpg, timelapse.mp4, meteors.json    each morning
A night is named by the local date of its evening. Only the last PUBLISHED_NIGHTS (8) nights are kept in nights/
(the upload publishes 7).
"""
import json
import os
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import cv2

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'common'))

from ngs_common import astro  # noqa: E402

from . import frames as F  # noqa: E402
from . import meteors as M  # noqa: E402
from . import night as N  # noqa: E402
from .exposure import AutoExposure, Limits  # noqa: E402
from .geometry import Lens, WebView  # noqa: E402


PUBLISHED_NIGHTS = 8


@dataclass
class Settings:
    state: str
    out: str
    publish: bool = False
    time_precision: str = 'hour'
    web_size: int = 1080
    latest_every_s: float = 600.0
    day_interval_s: float = 60.0
    keep_nights: int = 3

    def check(self):
        if self.time_precision not in ('hour', 'minute'):
            raise ValueError('time_precision is "hour" or "minute"')
        if not (240 <= self.web_size <= 2160 and 60 <= self.latest_every_s <= 3600 and 5 <= self.day_interval_s
                and 1 <= self.keep_nights <= 30):
            raise ValueError('web_size 240-2160, latest_every_s 60-3600, day_interval_s 5 or more, keep_nights 1-30')


def night_of(t, tz=None):
    """The night a time belongs to: the local date of its evening (local time minus 12 hours; the Pi's own time
    zone unless one is given)."""
    return (t.astimezone(tz) - timedelta(hours=12)).strftime('%Y-%m-%d')


def stamp(t, precision):
    return t.strftime('%Y-%m-%dT%H' if precision == 'hour' else '%Y-%m-%dT%H:%MZ')


class SkyCam:
    def __init__(self, camera, lens, settings, limits=None, width=None, height=None, tz=None):
        settings.check()
        self.tz = tz
        self.cam, self.s = camera, settings
        w, h = (width, height) if width else camera.size
        self.view = WebView(lens, w, h, settings.web_size)
        self.ae = AutoExposure(limits or Limits())
        self.finder = M.Finder(self.view.mask)
        self.last_latest = None
        self.last_hour = None
        self.cur_night = None
        self.was_night = False

    # ---------- where things go ----------
    @property
    def pub(self):
        return os.path.join(self.s.out if self.s.publish else os.path.join(self.s.state, 'unpublished'), 'sky')

    def frames_dir(self, night):
        return os.path.join(self.s.state, 'frames', night)

    # ---------- one picture ----------
    def step(self, now=None):
        """Takes one picture and does whatever is due. Returns a short record of what it did."""
        frame, e, g = self.cam.capture(self.ae.exposure_s, self.ae.gain)
        now = now or datetime.now(timezone.utc)
        web = self.view(frame)
        level = F.sky_level(web, self.view.mask)
        night_before = self.ae.night
        self.ae.update(level, e, g)
        is_night = night_before                     # the picture was taken in the mode set before it
        done = {'level': round(level, 1), 'exposure_s': e, 'gain': g, 'night': is_night, 'meteors': 0}
        key = night_of(now, self.tz)
        if self.cur_night is not None and (key != self.cur_night or (self.was_night and not is_night)):
            self.finish_night(self.cur_night)
            self.finder.gap()
        if is_night:
            self.cur_night = key
            data = F.jpeg(web)
            name = now.strftime('%Y%m%dT%H%M%SZ') + '.jpg'
            F.write_atomic(os.path.join(self.frames_dir(key), name), data)
            with open(os.path.join(self.frames_dir(key), 'frames.jsonl'), 'a') as f:
                f.write(json.dumps({'file': name, 'level': round(level, 1), 'exposure_s': e}) + '\n')
            grey = web[:, :, 1] if web.ndim == 3 else web
            for fkey, streak in self.finder.add(name, grey):
                done['meteors'] += 1
                self._meteor(key, fkey, streak)
            hour = now.strftime('%Y-%m-%dT%H')
            if self.last_hour is not None and hour != self.last_hour:
                self.hour_timelapse(key, self.last_hour)
            self.last_hour = hour
        else:
            self.last_hour = None
        self.was_night = is_night
        if self.last_latest is None or (now - self.last_latest).total_seconds() >= self.s.latest_every_s:
            self.latest(web, now, e, g, is_night)
            self.last_latest = now
        return done

    def _meteor(self, night, frame_name, streak):
        path = os.path.join(self.s.state, f'meteors-{night}.jsonl')
        os.makedirs(self.s.state, exist_ok=True)
        with open(path, 'a') as f:
            f.write(json.dumps({'frame': frame_name, 'x': round(streak.x), 'y': round(streak.y),
                                'angle': round(streak.angle, 1), 'length': round(streak.length, 1)}) + '\n')
        keep = os.path.join(self.s.state, 'meteor-frames', night)
        os.makedirs(keep, exist_ok=True)
        src = os.path.join(self.frames_dir(night), frame_name)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(keep, frame_name))

    # ---------- the latest ----------
    def latest(self, web, now, e, g, is_night):
        F.write_atomic(os.path.join(self.pub, 'latest.jpg'), F.jpeg(web))
        F.write_atomic(os.path.join(self.pub, 'latest.json'), json.dumps({
            'time': stamp(now, self.s.time_precision), 'exposure_s': round(e, 4), 'gain': round(g, 2),
            'mode': 'night' if is_night else 'day', 'moon': astro.moon_phase_name(now),
            'moon_illuminated': round(astro.moon_illumination(now), 2)}, indent=1))

    # ---------- the timelapses and the morning ----------
    def _frames(self, night, hour=None):
        d = self.frames_dir(night)
        if not os.path.isdir(d):
            return []
        names = sorted(n for n in os.listdir(d) if n.endswith('.jpg') and not n.startswith('.'))
        if hour:
            h = hour.replace('-', '')                       # 2026-12-14T03 -> 20261214T03
            names = [n for n in names if n.startswith(h)]
        return [os.path.join(d, n) for n in names]

    def hour_timelapse(self, night, hour):
        frames = self._frames(night, hour)
        if len(frames) >= 2:
            _video(frames, os.path.join(self.pub, 'tonight.mp4'))

    def finish_night(self, night):
        """Builds the night's products from its saved frames (also run by `night <date>` to rebuild one)."""
        paths = self._frames(night)
        if not paths:
            return None
        levels = {}
        lst = os.path.join(self.frames_dir(night), 'frames.jsonl')
        if os.path.exists(lst):
            with open(lst) as f:
                for line in f:
                    try:
                        d = json.loads(line)
                        levels[d['file']] = d
                    except (ValueError, KeyError, TypeError):
                        continue
        keo, trails = N.Keogram(self.view), N.StarTrails(self.view.mask)
        hours = {}
        for p in paths:
            img = cv2.imread(p, cv2.IMREAD_COLOR)
            if img is None:
                continue
            name = os.path.basename(p)
            info = levels.get(name, {})
            keo.add(img)
            trails.add(img, info.get('level', F.sky_level(img, self.view.mask)))
            h = _hour(name)
            hours.setdefault(h, {'hour': h, 'meteors': 0, 'minutes_watched': 0.0})
            hours[h]['minutes_watched'] += info.get('exposure_s', 0) / 60
        mpath = os.path.join(self.s.state, f'meteors-{night}.jsonl')
        if os.path.exists(mpath):
            with open(mpath) as f:
                for line in f:
                    try:
                        h = _hour(json.loads(line)['frame'])
                    except (ValueError, KeyError, TypeError):
                        continue
                    hours.setdefault(h, {'hour': h, 'meteors': 0, 'minutes_watched': 0.0})['meteors'] += 1
        folder = os.path.join(self.pub, 'nights', night)
        if keo.image() is not None:
            F.write_atomic(os.path.join(folder, 'keogram.jpg'), F.jpeg(keo.image()))
        if trails.img is not None:
            F.write_atomic(os.path.join(folder, 'startrails.jpg'), F.jpeg(trails.img))
        _video(paths, os.path.join(folder, 'timelapse.mp4'))
        for h in hours.values():
            h['minutes_watched'] = round(h['minutes_watched'], 1)
        F.write_atomic(os.path.join(folder, 'meteors.json'), json.dumps(
            {'night': night, 'hours': [hours[h] for h in sorted(hours)]}, indent=1))
        self.prune()
        return folder

    def prune(self):
        # the published nights in the outbox: the upload publishes 7 and copies older ones no more (docs/RETENTION.md)
        nights = os.path.join(self.pub, 'nights')
        if os.path.isdir(nights):
            for old in sorted(os.listdir(nights))[:-PUBLISHED_NIGHTS]:
                shutil.rmtree(os.path.join(nights, old), ignore_errors=True)
        for sub in ('frames', 'meteor-frames'):
            base = os.path.join(self.s.state, sub)
            if not os.path.isdir(base):
                continue
            nights = sorted(os.listdir(base))
            keep = self.s.keep_nights if sub == 'frames' else 30
            for old in nights[:-keep]:
                shutil.rmtree(os.path.join(base, old), ignore_errors=True)


def _video(frames, path):
    """A timelapse; a failure (no ffmpeg, too big) is reported and the rest of the night's products still made."""
    try:
        return N.timelapse(frames, path)
    except RuntimeError as e:
        print(f'timelapse {os.path.basename(path)}: {e}', file=sys.stderr, flush=True)
        return False


def _hour(frame_name):
    """'20261214T031522Z.jpg' -> '2026-12-14T03'."""
    s = frame_name[:11]
    if len(s) != 11 or s[8] != 'T' or not (s[:8] + s[9:]).isdigit():
        raise ValueError(frame_name)
    return f'{s[:4]}-{s[4:6]}-{s[6:8]}T{s[9:11]}'


def lens_from(raw, width, height):
    c = raw.get('lens', {})
    from .geometry import default_lens
    d = default_lens(width, height)
    return Lens(float(c.get('cx', d.cx)), float(c.get('cy', d.cy)), float(c.get('r90', d.r90)),
                float(c.get('north_deg', 0.0)), float(c.get('mask_alt', 20.0)))
