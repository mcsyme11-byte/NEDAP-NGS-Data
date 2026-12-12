# NEDAP Ground Station (NGS) · station/skycam/ngs_skycam/__main__.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The sky camera's program, on the camera's Raspberry Pi (station/skycam/README.md):

  python3 -m ngs_skycam run   --config ../config.local.toml     for ever: a picture, then whatever is due
  python3 -m ngs_skycam once  --config ...                      one picture, written as the latest
  python3 -m ngs_skycam night 2026-12-13 --config ...           rebuild one night's products from its saved frames
  --fake                                                        a made-up sky instead of the camera (for tests)
"""
import argparse
import os
import sys
import time
import tomllib

from .app import Settings, SkyCam, lens_from
from .camera import CameraError, FakeSky, HQCamera
from .exposure import Limits


def build(raw, fake=False):
    c = raw.get('skycam', {})
    w, h = int(c.get('width', 2028)), int(c.get('height', 1520))
    lens = lens_from(c, w, h)
    s = Settings(state=os.path.expanduser(c.get('state', '~/ngs/skycam')),
                 out=os.path.expanduser(c.get('out', '~/ngs/outbox')), publish=bool(c.get('publish', False)),
                 time_precision=c.get('time_precision', 'hour'), web_size=int(c.get('web_size', 1080)),
                 latest_every_s=float(c.get('latest_every_s', 600)),
                 day_interval_s=float(c.get('day_interval_s', 60)), keep_nights=int(c.get('keep_nights', 3)))
    lim = Limits(max_s=float(c.get('max_exposure_s', 15)), max_gain=float(c.get('max_gain', 16)))
    cam = FakeSky(lens, w, h) if fake else HQCamera(w, h, tuple(c.get('colour_gains', (2.0, 1.6))))
    return SkyCam(cam, lens, s, lim)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='ngs_skycam', description='The NGS sky camera.')
    ap.add_argument('command', choices=('run', 'once', 'night'))
    ap.add_argument('night', nargs='?', help='for "night": the night, by the local date of its evening')
    ap.add_argument('--config', required=True)
    ap.add_argument('--fake', action='store_true')
    ap.add_argument('--frames', type=int, help='for "run": stop after this many pictures (tests)')
    a = ap.parse_args(argv)
    with open(a.config, 'rb') as f:
        raw = tomllib.load(f)
    try:
        cam = build(raw, a.fake)
    except (ValueError, TypeError, CameraError) as e:
        raise SystemExit(f'the sky camera: {e}')
    try:
        if a.command == 'night':
            if not a.night:
                raise SystemExit('which night? for example: night 2026-12-13')
            folder = cam.finish_night(a.night)
            print(folder or f'no saved frames for the night of {a.night}')
            return 0
        if a.command == 'once':
            cam.last_latest = None
            print(cam.step())
            return 0
        n = 0
        while a.frames is None or n < a.frames:
            t = time.monotonic()
            try:
                done = cam.step()
            except OSError as e:                        # a full card or a camera hiccup: wait and go on
                print(f'a picture failed: {e}', file=sys.stderr, flush=True)
                time.sleep(30)
                continue
            n += 1
            if not done['night'] and not a.fake:
                time.sleep(max(0.0, cam.s.day_interval_s - (time.monotonic() - t)))
    except KeyboardInterrupt:
        pass
    finally:
        cam.cam.close()
    return 0


if __name__ == '__main__':
    sys.exit(main())
