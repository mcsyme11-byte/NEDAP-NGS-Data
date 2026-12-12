# NEDAP Ground Station (NGS) · station/skycam/tests/test_skycam.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of the sky camera's program on made-up frames: the lens and the mask, exposure, metadata, meteors, the night's
products and a whole made-up night. Run: python3 -m unittest discover -s tests
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))

from ngs_skycam import app as A  # noqa: E402
from ngs_skycam import frames as F  # noqa: E402
from ngs_skycam import meteors as M  # noqa: E402
from ngs_skycam import night as N  # noqa: E402
from ngs_skycam.camera import FakeSky, _turn  # noqa: E402
from ngs_skycam.exposure import AutoExposure, Limits, TARGET_DAY, TARGET_NIGHT  # noqa: E402
from ngs_skycam.geometry import Lens, WebView  # noqa: E402

W, H = 640, 480
FFMPEG = shutil.which('ffmpeg') and shutil.which('ffprobe')
TZ_TEST = timezone(timedelta(hours=1))         # a made-up local time zone for the night's name (UTC+1)


def _json(path):
    with open(path) as f:
        return json.load(f)


def _bytes(path):
    with open(path, 'rb') as f:
        return f.read()


def lens(north=0.0):
    return Lens(320.0, 240.0, 230.0, north)


class GeometryTest(unittest.TestCase):

    def test_directions_in_the_raw_frame(self):
        L = lens()
        self.assertEqual(L.pixel(90, 0), (320.0, 240.0))                       # the zenith
        x, y = L.pixel(0, 0)
        self.assertAlmostEqual(x, 320.0, places=6)
        self.assertAlmostEqual(y, 10.0, places=6)                              # north at the top
        x, y = L.pixel(0, 90)
        self.assertAlmostEqual(x, 90.0, places=6)                              # east on the left, looking up
        x, y = L.pixel(45, 0)
        self.assertAlmostEqual(y, 240 - 115, places=6)                         # equidistant: half way out at 45
        x, y = lens(90).pixel(0, 0)
        self.assertAlmostEqual(x, 550.0, places=6)                             # north turned 90 clockwise: right

    def test_the_web_copy_turns_north_up(self):
        for north in (0.0, 37.0, 200.0):
            L = lens(north)
            v = WebView(L, W, H, 480)
            for alt, az in ((45, 90), (60, 200), (30, 0)):
                raw = np.zeros((H, W, 3), np.uint8)
                x, y = L.pixel(alt, az)
                cv2.circle(raw, (int(round(x)), int(round(y))), 3, (255, 255, 255), -1)
                web = v(raw)
                ys, xs = np.nonzero(web[:, :, 0] > 100)
                ex, ey = v.web_pixel(alt, az)
                self.assertLess(abs(xs.mean() - ex), 2.5, (north, alt, az))
                self.assertLess(abs(ys.mean() - ey), 2.5, (north, alt, az))

    def test_the_mask_hides_everything_below_20_degrees(self):
        v = WebView(lens(25.0), W, H, 480)
        web = v(np.full((H, W, 3), 200, np.uint8))
        for alt in (0, 10, 19):
            for az in range(0, 360, 15):
                x, y = v.web_pixel(alt, az)
                self.assertEqual(int(web[min(int(y), 479), min(int(x), 479)].max()), 0, (alt, az))
        for alt in (21, 45, 89):
            x, y = v.web_pixel(alt, 123)
            self.assertGreater(int(web[int(y), int(x)].min()), 150)
        self.assertEqual(int(web[0, 0].max()), 0)

    def test_the_mask_is_never_lowered(self):
        with self.assertRaises(ValueError):
            WebView(Lens(320, 240, 230, 0, mask_alt=10), W, H)
        with self.assertRaises(ValueError):
            WebView(Lens(900, 240, 230), W, H)

    def test_the_made_up_sky_turns_about_its_pole(self):
        self.assertEqual(tuple(round(v, 6) for v in _turn(51.5, 0, 51.5, 77)), (51.5, 0.0))
        alt, az = _turn(30, 180, 51.5, 5)
        self.assertGreater(az, 180)                                            # southern stars move west


class ExposureTest(unittest.TestCase):

    @staticmethod
    def level(sky, e, g):
        return min(255.0, sky * e * g)

    def settle(self, ae, sky, n=25):
        for _ in range(n):
            ae.update(self.level(sky, ae.exposure_s, ae.gain))
        return ae

    def test_day_settles_on_its_target(self):
        ae = self.settle(AutoExposure(exposure_s=0.01), 2e5)
        self.assertFalse(ae.night)
        self.assertAlmostEqual(self.level(2e5, ae.exposure_s, ae.gain), TARGET_DAY, delta=1)
        self.assertEqual(ae.gain, 1.0)

    def test_night_comes_and_goes_with_hysteresis(self):
        ae = self.settle(AutoExposure(), 3.0)                                  # 40 levels need 13 s
        self.assertTrue(ae.night)
        self.assertAlmostEqual(self.level(3.0, ae.exposure_s, ae.gain), TARGET_NIGHT, delta=1)
        # twilight that needs 0.3 s at the night target: between the two switches, so it stays as it is
        self.assertTrue(self.settle(ae, TARGET_NIGHT / 0.3).night)
        day = self.settle(AutoExposure(), TARGET_NIGHT / 0.3 * TARGET_DAY / TARGET_NIGHT * 1.0)
        self.assertFalse(day.night)
        self.assertFalse(self.settle(AutoExposure(), 2e5).night)
        self.assertFalse(self.settle(ae, 2e5).night)                           # sunrise: day again

    def test_gain_only_once_the_exposure_is_longest(self):
        ae = self.settle(AutoExposure(Limits(max_s=10, max_gain=8)), 0.5)      # 40 levels need 80 s
        self.assertEqual(ae.exposure_s, 10)
        self.assertAlmostEqual(ae.gain, 8.0)
        ae = self.settle(AutoExposure(Limits(max_s=10, max_gain=8)), 1.0)
        self.assertEqual(ae.exposure_s, 10)
        self.assertAlmostEqual(ae.gain, 4.0, places=3)

    def test_white_steps_down_and_flashes_are_not_chased(self):
        ae = AutoExposure(exposure_s=1.0)
        e, _, _ = ae.update(255)
        self.assertAlmostEqual(e, 0.25)
        ae = AutoExposure(exposure_s=1.0, night=True)
        e, _, _ = ae.update(0)
        self.assertAlmostEqual(e, 4.0)                                         # at most 4x a frame

    def test_bad_limits_refused(self):
        for lim in (Limits(max_s=0.2), Limits(min_gain=0.5), Limits(min_gain=4, max_gain=2)):
            with self.assertRaises(ValueError):
                AutoExposure(lim)


class MetadataTest(unittest.TestCase):

    def test_our_jpegs_hold_the_picture_only(self):
        data = F.jpeg(np.full((50, 60, 3), 90, np.uint8))
        F.strip_check(data)
        for marker in (b'Exif', b'http://ns.adobe.com', b'\xff\xfe', b'\xff\xe1'):
            self.assertNotIn(marker, data)

    def test_metadata_is_refused(self):
        from PIL import Image
        img = Image.new('RGB', (40, 30), (10, 20, 30))
        exif = Image.Exif()
        exif[0x010F] = 'Raspberry Pi'
        for kw in ({'exif': exif.tobytes()}, {'comment': b'somewhere'}):
            b = io.BytesIO()
            img.save(b, 'JPEG', **kw)
            with self.assertRaises(ValueError):
                F.strip_check(b.getvalue())


def night_frames(n, seed=3, size=360, streaks=()):
    """n web frames of a made-up night: stars turning, noise; streaks = [(frame, p0, p1, level)]."""
    L = Lens(size / 2, size / 2, size / 2)
    sky = FakeSky(L, size, size, sky=lambda t: 2.0, stars=120, seed=seed)
    sky.streaks = list(streaks)
    v = WebView(L, size, size, size)
    out = []
    for i in range(n):
        sky.clock = (lambda i=i: i * 15.0)
        f, _, _ = sky.capture(15.0, 1.0)
        out.append(v(f)[:, :, 1])
    return out, v


class MeteorTest(unittest.TestCase):

    def run_finder(self, frames, v):
        fd = M.Finder(v.mask)
        found = []
        for i, g in enumerate(frames):
            found += fd.add(i, g)
        return found

    def test_stars_and_noise_give_nothing(self):
        frames, v = night_frames(30)
        self.assertEqual(self.run_finder(frames, v), [])

    def test_a_meteor_in_one_frame_is_found(self):
        frames, v = night_frames(12, streaks=[(6, (100, 120), (190, 160), 120)])
        found = self.run_finder(frames, v)
        self.assertEqual([k for k, _ in found], [6])
        s = found[0][1]
        self.assertAlmostEqual(s.x, 145, delta=3)
        self.assertGreater(s.length, 80)
        self.assertAlmostEqual(s.angle, np.degrees(np.arctan2(40, 90)), delta=3)

    def test_a_satellite_across_several_frames_is_not(self):
        st = [(4 + k, (60 + 50 * k, 100 + 20 * k), (100 + 50 * k, 116 + 20 * k), 90) for k in range(4)]
        frames, v = night_frames(12, streaks=st)
        self.assertEqual(self.run_finder(frames, v), [])

    def test_a_dot_is_not_a_streak(self):
        frames, v = night_frames(10, streaks=[(5, (150, 150), (153, 151), 200)])
        self.assertEqual(self.run_finder(frames, v), [])

    def test_a_wide_patch_is_not_a_streak(self):
        frames, v = night_frames(10)
        frames[5] = frames[5].copy()
        cv2.rectangle(frames[5], (120, 150), (150, 162), 255, -1)            # 31 x 13 px: long enough, too wide
        self.assertEqual(self.run_finder(frames, v), [])

    def test_parallel_meteors_on_different_lines_both_count(self):
        # two meteors from one radiant fly nearly parallel; a satellite stays on one line
        frames, v = night_frames(12, streaks=[(5, (80, 100), (170, 140), 120), (6, (80, 180), (170, 220), 120)])
        self.assertEqual(sorted(k for k, _ in self.run_finder(frames, v)), [5, 6])

    def test_a_whole_frame_change_finds_nothing(self):
        frames, v = night_frames(10, streaks=[(5, (100, 120), (190, 160), 120)])
        frames[5] = cv2.add(frames[5], 60)                                    # the Moon out from a cloud
        self.assertIsNone(M.streaks(frames[4], frames[5], v.mask))
        self.assertEqual(self.run_finder(frames, v), [])

    def test_two_meteors_on_different_lines_in_following_frames(self):
        frames, v = night_frames(12, streaks=[(5, (80, 100), (170, 130), 120), (6, (200, 250), (230, 170), 120)])
        self.assertEqual(sorted(k for k, _ in self.run_finder(frames, v)), [5, 6])


class NightTest(unittest.TestCase):

    def test_keogram_and_star_trails(self):
        frames, v = night_frames(20)
        keo, trails = N.Keogram(v), N.StarTrails(v.mask)
        for g in frames:
            img = cv2.merge([g, g, g])
            keo.add(img)
            trails.add(img, 30)
        self.assertFalse(trails.add(np.full_like(img, 250), 250))             # a bright frame is left out
        k = keo.image()
        self.assertEqual(k.shape, (N.KEOGRAM_HEIGHT, 20, 3))
        self.assertEqual(trails.used, 20)
        self.assertGreater(int(np.count_nonzero(trails.img[:, :, 0] > 60)), int(np.count_nonzero(img[:, :, 0] > 60)))

    def test_the_keogram_has_north_at_the_top(self):
        v = WebView(lens(), W, H, 480)
        img = np.zeros((480, 480, 3), np.uint8)
        x, y = v.web_pixel(30, 0)
        cv2.circle(img, (int(x), int(y)), 4, (255, 255, 255), -1)              # something bright low in the north
        keo = N.Keogram(v)
        keo.add(img)
        col = keo.image()[:, 0, 0]
        self.assertLess(int(np.argmax(col)), N.KEOGRAM_HEIGHT // 4)

    @unittest.skipUnless(FFMPEG, 'ffmpeg is not installed')
    def test_the_timelapse_has_no_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for i in range(10):
                p = os.path.join(tmp, f'{i:03d}.jpg')
                F.write_atomic(p, F.jpeg(np.full((120, 160, 3), i * 20, np.uint8)))
                paths.append(p)
            out = os.path.join(tmp, 'tl.mp4')
            self.assertTrue(N.timelapse(paths, out))
            info = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-count_frames',
                                              '-of', 'json', out], capture_output=True, text=True, check=True).stdout)
            st = info['streams'][0]
            self.assertEqual(st['codec_name'], 'h264')
            self.assertEqual(int(st['nb_read_frames']), 10)
            tags = {**info['format'].get('tags', {}), **st.get('tags', {})}
            self.assertFalse({k.lower() for k in tags} & {'creation_time', 'location', 'comment', 'title', 'date',
                                                          'artist', 'description'}, tags)
            self.assertNotRegex(tags.get('encoder', ''), r'\d+\.\d+')            # no version number
            self.assertNotIn('location', json.dumps(tags).lower())
            data = _bytes(out)
            self.assertNotIn(b'Lavf', data)
            self.assertNotIn(b'x264 - core', data)
            self.assertNotIn(b'\xa9xyz', data)                                   # the QuickTime place atom
            self.assertFalse(N.timelapse([], out))

    @unittest.skipUnless(FFMPEG, 'ffmpeg is not installed')
    def test_a_timelapse_too_big_is_made_smaller_or_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            rng = np.random.default_rng(1)
            paths = []
            for i in range(20):
                p = os.path.join(tmp, f'{i:03d}.jpg')
                F.write_atomic(p, F.jpeg(rng.integers(0, 255, (1080, 1080, 3), dtype=np.uint8)))
                paths.append(p)
            out = os.path.join(tmp, 'tl.mp4')
            N.timelapse(paths, out, max_bytes=10 ** 9)
            full = os.path.getsize(out)
            self.assertTrue(N.timelapse(paths, out, max_bytes=full - 1))          # compressed harder to fit
            self.assertLessEqual(os.path.getsize(out), full - 1)
            os.unlink(out)
            with self.assertRaises(RuntimeError):
                N.timelapse(paths, out, max_bytes=1000)
            self.assertFalse(os.path.exists(out))
            self.assertEqual([n for n in os.listdir(tmp) if n.startswith('.part')], [])


def sky_day_night(t0):
    """Bright until 01:00 UTC, dark from 01:30 to 03:30, bright again from 04:00, ramps between."""
    def sky(t):
        h = t / 3600.0
        bright, dark = 2e5, 3.0
        if h < 1 or h >= 4:
            return bright
        if 1.5 <= h < 3.5:
            return dark
        f = (h - 1) / 0.5 if h < 1.5 else (4 - h) / 0.5
        return float(np.exp(np.log(bright) + (np.log(dark) - np.log(bright)) * f))
    return sky


class WholeNightTest(unittest.TestCase):

    def run_night(self, publish, meteor_at=None, seconds=4.2 * 3600, tz=TZ_TEST):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        t0 = datetime(2026, 12, 14, 0, 0, tzinfo=timezone.utc)
        L = Lens(180, 180, 175)
        now = [0.0]
        sky = FakeSky(L, 360, 360, sky=sky_day_night(t0), stars=100, clock=lambda: now[0])
        s = A.Settings(state=os.path.join(tmp, 'state'), out=os.path.join(tmp, 'out'), publish=publish,
                       web_size=360, latest_every_s=600, day_interval_s=300)
        cam = A.SkyCam(sky, L, s, Limits(max_s=15), tz=tz)
        orig = sky.capture
        log = []

        def capture(e, g):
            if meteor_at and abs(now[0] - meteor_at) < 8:
                sky.streaks = [(sky.frames, (90, 110), (170, 150), 150)]
            return orig(e, g)
        sky.capture = capture
        while now[0] < seconds:
            done = cam.step(t0 + timedelta(seconds=now[0]))
            log.append(done)
            now[0] += done['exposure_s'] + 0.2 if done['night'] else s.day_interval_s
        return tmp, cam, log

    def test_a_whole_night_published(self):
        tmp, cam, log = self.run_night(True, meteor_at=2.5 * 3600)
        out = os.path.join(tmp, 'out', 'sky')
        self.assertTrue(any(d['night'] for d in log) and not log[-1]['night'] and not log[0]['night'])
        latest = _json(os.path.join(out, 'latest.json'))
        self.assertEqual(latest['mode'], 'day')
        self.assertRegex(latest['time'], r'^2026-12-14T0\d$')                   # the date and hour only
        self.assertIn(latest['moon'], ('new moon', 'waxing crescent', 'waning crescent', 'first quarter',
                                       'waxing gibbous', 'full moon', 'waning gibbous', 'last quarter'))
        folder = os.path.join(out, 'nights', '2026-12-13')                      # the night of the evening of Dec 13 (UTC+1)
        for name in ('keogram.jpg', 'startrails.jpg', 'meteors.json') + (('timelapse.mp4',) if FFMPEG else ()):
            self.assertTrue(os.path.exists(os.path.join(folder, name)), name)
        if FFMPEG:
            self.assertTrue(os.path.exists(os.path.join(out, 'tonight.mp4')))
        met = _json(os.path.join(folder, 'meteors.json'))
        self.assertEqual(sum(h['meteors'] for h in met['hours']), 1)
        self.assertEqual([h['meteors'] for h in met['hours'] if h['hour'] == '2026-12-14T02'], [1])
        watched = sum(h['minutes_watched'] for h in met['hours'])
        self.assertGreater(watched, 100)                                       # about 2.5 h of night frames
        self.assertLess(watched, 200)
        for root, _, files in os.walk(out):
            for f in files:
                p = os.path.join(root, f)
                if f.endswith('.json'):
                    with open(p) as fh:
                        text = fh.read()
                    self.assertNotRegex(text, r'T\d\d:\d\d')
                    self.assertNotRegex(text.lower(), r'\blat|\blon\b|longitude|latitude|position')
                elif f.endswith('.jpg'):
                    F.strip_check(_bytes(p))
        self.assertFalse(os.path.exists(os.path.join(tmp, 'state', 'unpublished')))
        self.assertTrue(os.listdir(os.path.join(tmp, 'state', 'meteor-frames', '2026-12-13')))

    def test_nothing_reaches_the_outbox_while_publishing_is_off(self):
        tmp, cam, log = self.run_night(False, seconds=2.0 * 3600)
        self.assertFalse(os.path.exists(os.path.join(tmp, 'out')))
        self.assertTrue(os.path.exists(os.path.join(tmp, 'state', 'unpublished', 'sky', 'latest.jpg')))

    def test_a_night_can_be_rebuilt_and_old_frames_are_pruned(self):
        tmp, cam, log = self.run_night(True)
        folder = os.path.join(tmp, 'out', 'sky', 'nights', '2026-12-13')
        os.unlink(os.path.join(folder, 'keogram.jpg'))
        self.assertEqual(cam.finish_night('2026-12-13'), folder)
        self.assertTrue(os.path.exists(os.path.join(folder, 'keogram.jpg')))
        frames = os.path.join(tmp, 'state', 'frames')
        for d in ('2026-12-01', '2026-12-02', '2026-12-03', '2026-12-04'):
            os.makedirs(os.path.join(frames, d))
        cam.prune()
        self.assertEqual(sorted(os.listdir(frames)), ['2026-12-03', '2026-12-04', '2026-12-13'])
        pub = os.path.join(tmp, 'out', 'sky', 'nights')
        for n in range(1, 11):
            os.makedirs(os.path.join(pub, f'2026-11-{n:02d}'))
        cam.prune()
        kept = sorted(os.listdir(pub))
        self.assertEqual(len(kept), A.PUBLISHED_NIGHTS)
        self.assertEqual(kept[-1], '2026-12-13')

    def test_minute_precision_when_chosen(self):
        s = A.Settings(state='x', out='y', time_precision='minute')
        s.check()
        self.assertEqual(A.stamp(datetime(2026, 12, 14, 3, 7, 9, tzinfo=timezone.utc), 'minute'), '2026-12-14T03:07Z')
        with self.assertRaises(ValueError):
            A.Settings(state='x', out='y', time_precision='second').check()

    def test_night_names(self):
        t = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)                  # 11:00 at UTC+1, still the night before
        self.assertEqual(A.night_of(t, TZ_TEST), '2026-12-13')
        self.assertEqual(A.night_of(datetime(2026, 12, 15, 1, 0, tzinfo=timezone.utc), TZ_TEST), '2026-12-14')
        self.assertEqual(A._hour('20261214T031522Z.jpg'), '2026-12-14T03')
        with self.assertRaises(ValueError):
            A._hour('latest.jpg')


class CommandTest(unittest.TestCase):

    def test_once_with_the_made_up_sky(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, 'c.toml')
            with open(cfg, 'w') as f:
                f.write(f'[skycam]\nwidth = 640\nheight = 480\nweb_size = 360\nstate = "{tmp}/s"\nout = "{tmp}/o"\n')
            r = subprocess.run([sys.executable, '-m', 'ngs_skycam', 'once', '--fake', '--config', cfg],
                               cwd=os.path.join(HERE, '..'), capture_output=True, text=True, timeout=60,
                               env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertTrue(os.path.exists(os.path.join(tmp, 's', 'unpublished', 'sky', 'latest.jpg')))
            self.assertFalse(os.path.exists(os.path.join(tmp, 'o')))
            meta = _json(os.path.join(tmp, 's', 'unpublished', 'sky', 'latest.json'))
            self.assertTrue(re.match(r'^\d{4}-\d\d-\d\dT\d\d$', meta['time']))

    def test_a_lowered_mask_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, 'c.toml')
            with open(cfg, 'w') as f:
                f.write('[skycam]\nwidth = 640\nheight = 480\n[skycam.lens]\nmask_alt = 5\n')
            r = subprocess.run([sys.executable, '-m', 'ngs_skycam', 'once', '--fake', '--config', cfg],
                               cwd=os.path.join(HERE, '..'), capture_output=True, text=True, timeout=60,
                               env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('mask_alt', r.stderr)


if __name__ == '__main__':
    unittest.main()
