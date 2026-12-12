# NEDAP Ground Station (NGS) · station/radar/tests/test_radar.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of the echo logger on made-up radio samples: noise, meteor echoes (an FM carrier in the channel rising and
fading away), a long echo, wideband impulses and a change of gain. Run: python3 -m unittest discover -s tests
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'common'))

from ngs_common import iq  # noqa: E402
from ngs_radar import echoes as E  # noqa: E402
from ngs_radar import store  # noqa: E402

FS = 250000.0
CHANNEL = (20000.0, 120000.0)
REFS = [(-110000.0, -30000.0)]
T0 = datetime(2026, 12, 14, 2, 59, 50, tzinfo=timezone.utc)      # the Geminids, ten seconds before 03:00
NOISE = 0.02


def _json(path):
    with open(path) as f:
        return json.load(f)


def settings():
    return E.Settings(FS, CHANNEL, REFS)


class Scene:
    """A made-up recording: noise, plus events added on top. Events: (kind, start s, length s, strength)."""

    def __init__(self, seconds, events=(), seed=1, gain_step=None):
        self.n = int(seconds * FS)
        self.events = events
        self.rng = np.random.default_rng(seed)
        self.gain_step = gain_step            # (time s, factor)

    def samples(self, chunk=1 << 16):
        t_all = 0
        while t_all < self.n:
            m = min(chunk, self.n - t_all)
            t = (t_all + np.arange(m)) / FS
            x = (self.rng.normal(size=m) + 1j * self.rng.normal(size=m)) * NOISE / np.sqrt(2)
            for kind, start, length, strength in self.events:
                env = np.zeros(m)
                inside = (t >= start) & (t < start + length)
                if not inside.any():
                    continue
                if kind == 'meteor':                     # a sharp rise, then an exponential fade
                    env[inside] = np.exp(-(t[inside] - start) / (length / 4))
                elif kind == 'steady':                   # an aircraft or a lift: steady while it lasts
                    env[inside] = 1.0
                if kind in ('meteor', 'steady'):
                    # the station's FM signal: a carrier at +70 kHz swinging +-40 kHz with the "programme"
                    phase = 2 * np.pi * 70000 * t + 40000 / 300 * np.sin(2 * np.pi * 300 * t)
                    x += strength * NOISE * env * np.exp(1j * phase)
                elif kind == 'impulse':                  # a spark: very short and across the whole span
                    x[inside] += strength * NOISE * self.rng.normal(size=inside.sum())
            if self.gain_step:
                at, factor = self.gain_step
                x[t >= at] *= factor
            yield x.astype(np.complex64)
            t_all += m


def run(scene, chunk=1 << 16, **kw):
    lg = E.Logger(E.Settings(FS, CHANNEL, REFS, **kw), T0)
    out = []
    for x in scene.samples(chunk):
        out += lg.process(x)
    return out + lg.flush(), lg


class DetectorTest(unittest.TestCase):

    def test_noise_alone_gives_nothing(self):
        found, lg = run(Scene(20))
        self.assertEqual(found, [])
        self.assertAlmostEqual(lg.seconds, 20, places=3)

    def test_meteor_echoes_are_found_with_their_times(self):
        events = [('meteor', 5.0, 0.4, 6), ('meteor', 11.0, 2.0, 15), ('meteor', 19.0, 0.25, 5)]
        found, _ = run(Scene(20, events))
        self.assertEqual(len(found), 3, found)
        for e, (_, start, length, _) in zip(found, events):
            self.assertEqual(e.kind, 'meteor')
            self.assertLess(abs((e.start - T0).total_seconds() - start), 0.1)      # within two frames
            self.assertLess(e.duration_s, length + 0.3)
        self.assertGreater(found[1].peak_db, found[0].peak_db)        # the stronger echo has the higher peak
        self.assertEqual(found[0].hour, '2026-12-14T02')                # before 03:00
        self.assertEqual(found[1].hour, '2026-12-14T03')

    def test_a_too_short_blip_is_not_an_echo(self):
        found, _ = run(Scene(10, [('meteor', 5.0, 0.03, 30)]))         # under MIN_S even at full strength
        self.assertTrue(all(e.duration_s >= E.MIN_S for e in found))
        self.assertLessEqual(len(found), 1)

    def test_an_echo_between_the_end_and_start_levels_is_not_counted(self):
        found, _ = run(Scene(10, [('meteor', 5.0, 0.6, 1.2)]))         # a peak of about 5 dB: under the 6 dB start
        self.assertEqual(found, [])
        found, _ = run(Scene(10, [('meteor', 5.0, 0.6, 1.8)]))         # about 8 dB: counted
        self.assertEqual(len(found), 1)

    def test_the_shortest_echo_setting(self):
        found, _ = run(Scene(10, [('meteor', 4.0, 0.03, 30), ('meteor', 7.0, 0.6, 10)]), min_s=0.15)
        self.assertEqual(len(found), 1)                                 # the 0.03 s blip spans two frames at most
        self.assertLess(abs((found[0].start - T0).total_seconds() - 7.0), 0.1)

    def test_a_faint_echo_under_the_threshold_is_missed(self):
        found, _ = run(Scene(10, [('meteor', 5.0, 0.5, 0.8)]))         # about 1 dB above the noise
        self.assertEqual(found, [])

    def test_wideband_impulses_cancel(self):
        events = [('impulse', 3.0 + i, 0.02, 40) for i in range(6)]
        found, _ = run(Scene(10, events))
        self.assertEqual(found, [])

    def test_a_change_of_gain_is_not_an_echo(self):
        found, _ = run(Scene(10, gain_step=(5.0, 3.0)))
        self.assertEqual(found, [])

    def test_a_long_echo_is_counted_apart(self):
        found, _ = run(Scene(12, [('steady', 4.0, 5.0, 10), ('meteor', 10.5, 0.4, 8)]), long_s=3.0)
        self.assertEqual([e.kind for e in found], ['long', 'meteor'])
        self.assertIsNone(found[0].picture)

    def test_a_long_echo_does_not_lift_the_baseline(self):
        # a meteor at the end of a long echo's run would be missed if the long echo lifted the baseline
        found, _ = run(Scene(16, [('steady', 2.0, 6.0, 10), ('meteor', 13.0, 0.5, 6)]), long_s=3.0)
        self.assertIn('meteor', [e.kind for e in found])

    def test_a_signal_that_stays_becomes_the_baseline(self):
        # a new signal in the channel from 2 s to the end; a meteor on top of it at 14 s is still found
        found, _ = run(Scene(18, [('steady', 2.0, 20.0, 4), ('meteor', 14.0, 0.6, 20)]), long_s=3.0)
        self.assertEqual([e.kind for e in found], ['long', 'meteor'])

    def test_chunk_size_does_not_matter(self):
        events = [('meteor', 4.0, 0.5, 8), ('meteor', 7.0, 1.0, 10)]
        x = np.concatenate(list(Scene(10, events, seed=3).samples()))
        results = []
        for size in (1 << 16, 12345, 4096 * 3, 999):
            lg = E.Logger(settings(), T0)
            got = []
            for i in range(0, len(x), size):
                got += lg.process(x[i:i + size])
            results.append([(e.start, e.duration_s, e.peak_db) for e in got + lg.flush()])
        a = results[0]
        self.assertEqual(len(a), 2)
        for b in results[1:]:
            self.assertEqual(a, b)

    def test_an_echo_still_under_way_at_the_end_is_kept(self):
        found, _ = run(Scene(6, [('meteor', 5.5, 2.0, 15)]))
        self.assertEqual(len(found), 1)

    def test_the_picture_shows_the_echo(self):
        found, _ = run(Scene(10, [('meteor', 5.0, 1.0, 15)]))
        p = found[0].picture
        self.assertEqual(p.shape[1], E.PICTURE_BINS)
        self.assertGreater(len(p), int((E.PICTURE_BEFORE_S + 1.0) / (E.NFFT * E.AVERAGE / FS)))
        self.assertGreater(float(p.max()), 10)                   # bright where the echo is
        self.assertLess(float(np.median(p[:5])), 3)               # dark in the second before it

    def test_bad_bands_are_refused(self):
        for chan, refs in [((20000, 200000), REFS), (CHANNEL, []), (CHANNEL, [(0, 40000)]), ((5, 1), REFS)]:
            with self.assertRaises(ValueError):
                E.Logger(E.Settings(FS, chan, refs), T0)
        for kw in ({'start_db': 2, 'end_db': 3}, {'end_db': 0}, {'min_s': 0}, {'min_s': 5, 'long_s': 4}):
            with self.assertRaises(ValueError):
                E.Logger(E.Settings(FS, CHANNEL, REFS, **kw), T0)

    def test_a_meteor_of_a_few_seconds_is_still_a_meteor(self):
        found, _ = run(Scene(16, [('meteor', 4.0, 8.0, 40)]))          # a bright one; under the 10 s default
        self.assertEqual([e.kind for e in found], ['meteor'])


class StoreTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.state = os.path.join(self.tmp.name, 'state')
        self.out = os.path.join(self.tmp.name, 'out')

    def tearDown(self):
        self.tmp.cleanup()

    def _echo(self, sec, peak, kind='meteor', rows=8):
        return E.Echo(T0.replace(hour=3, minute=0, second=sec), 0.4, peak, kind,
                      np.full((rows, E.PICTURE_BINS), peak, np.float32) if kind == 'meteor' else None)

    def test_hours_listened_and_counts(self):
        store.add_listened(self.state, T0, 3600)                  # 02:59:50 to 03:59:50
        for i, peak in enumerate([8, 12, 9]):
            store.record(self._echo(i, peak), self.state, self.out, settings())
        store.record(self._echo(5, 7, 'long'), self.state, self.out, settings())
        day = _json(os.path.join(self.out, 'radar', '2026-12-14.json'))
        hours = {h['hour']: h for h in day['hours']}
        self.assertEqual(hours['2026-12-14T02']['minutes_listened'], round(10 / 60, 1))
        self.assertEqual(hours['2026-12-14T03'], {'hour': '2026-12-14T03', 'meteors': 3, 'long_echoes': 1,
                                                  'minutes_listened': 59.8})

    def test_listening_across_midnight_goes_to_both_days(self):
        late = datetime(2026, 12, 14, 23, 59, 0, tzinfo=timezone.utc)
        store.add_listened(self.state, late, 120)
        a = _json(os.path.join(self.state, 'listened-2026-12-14.json'))
        b = _json(os.path.join(self.state, 'listened-2026-12-15.json'))
        self.assertEqual(a, {'2026-12-14T23': 60.0})
        self.assertEqual(b, {'2026-12-15T00': 60.0})

    def test_only_the_strongest_pictures_are_kept(self):
        peaks = [8, 20, 9, 15, 11, 30, 7, 25, 6]
        for i, p in enumerate(peaks):
            store.record(self._echo(i, p), self.state, self.out, settings())
        folder = os.path.join(self.out, 'radar')
        kept = sorted(_json(os.path.join(folder, f'2026-12-14-{k}.json'))['peak_db']
                      for k in range(1, store.PICTURES + 1))
        self.assertEqual(kept, sorted(peaks)[-store.PICTURES:])
        self.assertFalse(os.path.exists(os.path.join(folder, f'2026-12-14-{store.PICTURES + 1}.png')))

    def test_nothing_published_names_the_frequency_or_the_minute(self):
        store.record(self._echo(17, 12), self.state, self.out, settings())
        for name in os.listdir(os.path.join(self.out, 'radar')):
            with open(os.path.join(self.out, 'radar', name), 'rb') as f:
                data = f.read()
            if name.endswith('.json'):
                text = data.decode()
                self.assertNotRegex(text, r'T\d\d:\d\d')               # the date and hour only
                self.assertNotIn('120000', text)                       # the channel's own offsets are not given
                self.assertNotRegex(text, r'\b(20000|70000)\b')               # nor the carrier's
                self.assertNotRegex(text.lower(), r'freq|mhz|station|\blat|\blon\b|longitude')
            else:
                self.assertTrue(data.startswith(b'\x89PNG'))
                for chunk in (b'tEXt', b'zTXt', b'iTXt', b'eXIf', b'tIME'):
                    self.assertNotIn(chunk, data)

    def test_picture_offsets_are_relative_to_the_channel(self):
        store.record(self._echo(1, 12), self.state, self.out, settings())
        meta = _json(os.path.join(self.out, 'radar', '2026-12-14-1.json'))
        lo, hi = meta['offset_hz']
        self.assertLess(abs(lo + 75000), 2000)        # about the channel widened by a quarter each side
        self.assertLessEqual(hi, FS / 2 - 70000 + 1)  # the top cut at the edge of the span (125 kHz)
        self.assertEqual(hi - lo, round(E.PICTURE_BINS * 8 * FS / E.NFFT))   # 256 columns of 8 bins of 61 Hz
        self.assertEqual(meta['hour'], '2026-12-14T03')

    def test_a_cut_line_is_skipped(self):
        store.record(self._echo(1, 12), self.state, self.out, settings())
        with open(os.path.join(self.state, 'echoes-2026-12-14.jsonl'), 'a') as f:
            f.write('{"start": "2026-12-14T03:0')
        store.record(self._echo(2, 9), self.state, self.out, settings())
        day = _json(os.path.join(self.out, 'radar', '2026-12-14.json'))
        self.assertEqual(day['hours'][0]['meteors'], 2)


class CommandTest(unittest.TestCase):

    def test_a_recording_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec = os.path.join(tmp, 'rec.cu8')
            with open(rec, 'wb') as f:
                for x in Scene(12, [('meteor', 6.0, 0.6, 6)]).samples():
                    f.write(iq.to_bytes(x * 5, 'cu8'))           # scaled to use the 8-bit range, as a radio would
            cfg = os.path.join(tmp, 'config.local.toml')
            with open(cfg, 'w') as f:
                f.write(f'[radar]\nrate = 250000\nchannel = [20000, 120000]\nreferences = [[-110000, -30000]]\n'
                        f'state = "{tmp}/state"\nout = "{tmp}/out"\n')
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
            r = subprocess.run([sys.executable, '-m', 'ngs_radar', rec, '--config', cfg,
                                '--start', '2026-12-14T02:59:50Z'], cwd=os.path.join(HERE, '..'), env=env,
                               capture_output=True, text=True, timeout=120)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn('1 meteor echoes', r.stdout)
            day = _json(os.path.join(tmp, 'out', 'radar', '2026-12-14.json'))
            self.assertEqual(sum(h['meteors'] for h in day['hours']), 1)
            self.assertAlmostEqual(sum(h['minutes_listened'] for h in day['hours']), 0.2, places=1)

    def test_a_silent_pipe_stops_with_status_4(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, 'c.toml')
            with open(cfg, 'w') as f:
                f.write(f'[radar]\nchannel = [20000, 120000]\nreferences = [[-110000, -30000]]\n'
                        f'state = "{tmp}/s"\nout = "{tmp}/o"\n')
            p = subprocess.Popen([sys.executable, '-m', 'ngs_radar', '-', '--config', cfg, '--silence-limit', '1'],
                                 cwd=os.path.join(HERE, '..'), stdin=subprocess.PIPE,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
            try:
                self.assertEqual(p.wait(timeout=30), 4)
            finally:
                p.stdin.close()
                if p.poll() is None:
                    p.kill()

    def test_slow_samples_keep_the_logger_going(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, 'c.toml')
            with open(cfg, 'w') as f:
                f.write(f'[radar]\nchannel = [20000, 120000]\nreferences = [[-110000, -30000]]\n'
                        f'state = "{tmp}/s"\nout = "{tmp}/o"\n')
            p = subprocess.Popen([sys.executable, '-m', 'ngs_radar', '-', '--config', cfg, '--silence-limit', '1'],
                                 cwd=os.path.join(HERE, '..'), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
            try:
                chunk = iq.to_bytes(next(Scene(1.1).samples(1 << 18)), 'cu8')       # one read's worth
                for _ in range(6):                                               # 2.4 s in all, past the 1 s limit
                    p.stdin.write(chunk)
                    p.stdin.flush()
                    time.sleep(0.4)
                p.stdin.close()
                self.assertEqual(p.wait(timeout=30), 0)
            finally:
                if p.poll() is None:
                    p.kill()

    def test_missing_settings_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, 'c.toml')
            with open(cfg, 'w') as f:
                f.write('[radar]\nrate = 250000\n')
            r = subprocess.run([sys.executable, '-m', 'ngs_radar', '-', '--config', cfg],
                               cwd=os.path.join(HERE, '..'), capture_output=True, text=True, input='',
                               env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'))
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('[radar]', r.stderr)


if __name__ == '__main__':
    unittest.main()
