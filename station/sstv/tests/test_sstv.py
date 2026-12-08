# NEDAP Ground Station (NGS) · station/sstv/tests/test_sstv.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of the NGS SSTV decoder.

Run from station/sstv:  python3 -m unittest discover -s tests -v

Where the expected values come from (never from the code under test):
- J.L. Barber, "Proposal for SSTV Mode Specifications" (2000): the VIS tones and bits, the mode timings (PD 120 about
  126.1 s, Robot 36 about 36 s), black at 1500 Hz and white at 2300 Hz, and ITU-R BT.601 (white is Y 235, black 16);
- our own transmitter (sim.py), which knows the picture it sent and the clock error it put in.
Real recordings of ARISS events, and an established decoder beside ours, are for the station (test levels 3 and 4).
"""
import json
import os
import sys
import tempfile
import unittest
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), '..', 'common'))

from ngs_sstv import __main__ as cli  # noqa: E402
from ngs_sstv import decode as D  # noqa: E402
from ngs_sstv import modes as M  # noqa: E402
from ngs_sstv import sim  # noqa: E402
from ngs_common import dsp  # noqa: E402

FS = 48000


def psnr(a, b):
    mse = np.mean((np.asarray(a, float) - np.asarray(b, float)) ** 2)
    return 10 * np.log10(255.0 ** 2 / max(mse, 1e-12))


def luma(rgb):
    return M.from_rgb(rgb[..., 0], rgb[..., 1], rgb[..., 2])[0]


class TestModes(unittest.TestCase):
    def test_timings_from_the_specification(self):
        self.assertAlmostEqual(M.PD120.period_ms, 20.0 + 2.08 + 4 * 121.6)
        self.assertAlmostEqual(M.repeats(M.PD120) * M.PD120.period_ms / 1000, 126.1, delta=0.05)   # "about 126.1 s"
        self.assertAlmostEqual(M.repeats(M.ROBOT36) * M.ROBOT36.period_ms / 1000, 36.0, delta=0.05)  # "about 36 s"
        self.assertEqual((M.PD120.vis, M.ROBOT36.vis), (95, 8))
        self.assertEqual((M.PD120.width, M.PD120.height), (640, 496))

    def test_vis_header_tones(self):
        seq = sim.vis_header(95)                             # 95 = 1011111: bits 1,1,1,1,1,0,1 least first
        hz = [f for f, _ in seq]
        self.assertEqual(hz[:4], [1900.0, 1200.0, 1900.0, 1200.0])
        self.assertEqual(hz[4:11], [1100.0] * 5 + [1300.0, 1100.0])
        self.assertEqual(hz[11], 1300.0)                     # six 1s: an even count, so the parity bit is 1300 Hz
        self.assertEqual(hz[12], 1200.0)
        self.assertEqual([ms for _, ms in seq], [300.0, 10.0, 300.0] + [30.0] * 10)
        self.assertEqual(sim.vis_header(8)[11][0], 1100.0)  # 8 = 0001000: one 1, so the parity bit is 1100 Hz

    def test_colour_conversion(self):
        y, ry, by = M.from_rgb(255, 255, 255)
        self.assertAlmostEqual(float(y), 235.0, delta=0.1)   # ITU-R BT.601: white is Y 235
        self.assertAlmostEqual(float(ry), 128.0, delta=0.1)
        y, ry, by = M.from_rgb(0, 0, 0)
        self.assertAlmostEqual(float(y), 16.0, delta=0.01)
        rng = np.random.default_rng(0)
        y, ry, by = M.from_rgb(255, 0, 0)                     # BT.601: pure red is Y 81.5, Cr 240, Cb 90.2
        self.assertAlmostEqual(float(y), 81.48, delta=0.1)
        self.assertAlmostEqual(float(ry), 240.0, delta=0.1)
        self.assertAlmostEqual(float(by), 90.2, delta=0.1)
        rgb = rng.integers(0, 256, (1000, 3))
        back = M.to_rgb(*M.from_rgb(rgb[:, 0], rgb[:, 1], rgb[:, 2]))
        np.testing.assert_allclose(np.stack(back, 1), rgb, atol=1)


class TestDecoder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pictures = {m.name: sim.test_picture(m, 1) for m in (M.ROBOT36, M.PD120)}
        cls.clean = {}
        for m in (M.ROBOT36, M.PD120):
            got = D.decode(sim.transmission(cls.pictures[m.name], m, FS), FS)
            cls.clean[m.name] = got

    def test_clean_pictures(self):
        for m in (M.ROBOT36, M.PD120):
            got = self.clean[m.name]
            self.assertEqual(len(got), 1)
            p = got[0]
            self.assertIs(p.mode, m)
            self.assertEqual(p.syncs_found, M.repeats(m))
            self.assertEqual(p.lines_received, M.repeats(m))
            self.assertAlmostEqual(p.clock_ratio, 1.0, delta=1e-4)
            sent = self.pictures[m.name]
            self.assertGreater(psnr(luma(p.rgb), luma(sent)), 35.0)            # brightness: 37-38 dB (Dec 7, 2026)
            h = m.height
            bars, sb = p.rgb[5:h // 2 - 5, 10:-10], sent[5:h // 2 - 5, 10:-10]
            self.assertGreater(psnr(bars, sb), 25.0)                           # colour bars: 28-33 dB
            ramp, sr = p.rgb[h // 2 + 3:3 * h // 4 - 3], sent[h // 2 + 3:3 * h // 4 - 3]
            self.assertGreater(psnr(ramp, sr), 30.0)                           # grey ramp: 33-39 dB

    def test_noise(self):
        for m in (M.ROBOT36, M.PD120):
            a = sim.transmission(self.pictures[m.name], m, FS, noise=0.2, rng=np.random.default_rng(2))
            p = D.decode(a, FS)[0]
            self.assertEqual(p.lines_received, M.repeats(m))
            self.assertGreaterEqual(p.syncs_found, M.repeats(m) - 5)
            self.assertGreater(psnr(p.rgb, self.clean[m.name][0].rgb), 14.0)   # 16.7 dB at 0.2 (Dec 7, 2026)

    def test_transmitter_clock_error(self):
        for ppm in (2000, -5000):
            a = sim.transmission(self.pictures['Robot36'], M.ROBOT36, FS, clock_error_ppm=ppm,
                                 rng=np.random.default_rng(3))
            p = D.decode(a, FS)[0]
            self.assertAlmostEqual(p.clock_ratio, 1 + ppm * 1e-6, delta=1e-4)  # the error put in is measured
            self.assertGreater(psnr(p.rgb, self.clean['Robot36'][0].rgb), 30.0)   # and the slant removed

    def test_clock_error_in_both_modes(self):
        for m in (M.PD120, M.ROBOT36):
            for ppm in (5000, -9000):
                p = D.decode(sim.transmission(self.pictures[m.name], m, FS, clock_error_ppm=ppm), FS)[0]
                self.assertAlmostEqual(p.clock_ratio, 1 + ppm * 1e-6, delta=1e-4)
                self.assertGreater(psnr(p.rgb, self.clean[m.name][0].rgb), 30.0)
        # beyond the 1 % allowed for: no picture, and no crash (an earlier version stopped here with an error)
        self.assertEqual(D.decode(sim.transmission(self.pictures['PD120'], M.PD120, FS, clock_error_ppm=12000), FS), [])

    def test_a_noisy_start(self):
        # the first 70 lines lost in noise, with the transmitter's clock 0.1 % fast: the rest is still placed right
        rng = np.random.default_rng(8)
        m = M.ROBOT36
        a = sim.transmission(self.pictures['Robot36'], m, FS, clock_error_ppm=1000, rng=rng)
        s0 = int(FS * (0.5 + 0.91))
        s1 = s0 + int(FS * 70 * m.period_ms / 1000)
        a[s0:s1] = rng.normal(0, 0.5, s1 - s0)
        p = D.decode(a, FS)[0]
        self.assertAlmostEqual(p.clock_ratio, 1.001, delta=1e-4)
        self.assertGreater(psnr(p.rgb[75:], self.clean['Robot36'][0].rgb[75:]), 30.0)
        # 0.5 % slow over 100 lines of noise is more drift than a line can be placed by: refused, not published
        a = sim.transmission(self.pictures['Robot36'], m, FS, clock_error_ppm=-5000, rng=rng)
        s1 = s0 + int(FS * 100 * m.period_ms / 1000)
        a[s0:s1] = rng.normal(0, 0.5, s1 - s0)
        self.assertEqual(D.decode(a, FS), [])

    def test_too_few_syncs_and_noise_give_nothing(self):
        rng = np.random.default_rng(9)
        # a header, then three lines with one sync 7 ms late, then silence (this crashed an earlier version)
        pic = sim.picture(self.pictures['Robot36'], M.ROBOT36)
        per = len(pic) // 240
        tones = sim._tones(sim.vis_header(8) + pic[:per] + [(1500.0, 7.0)] + pic[per:3 * per], FS)
        a = np.concatenate([np.zeros(FS // 2, np.float32), tones, np.zeros(2 * FS, np.float32)])
        self.assertEqual(D.decode(a, FS), [])
        tr = D._Track(*D.frequency_track(a, FS))                # the sync search itself refuses it, without an error
        t0, mode = D.find_vis(tr)[0]
        self.assertIsNone(D.find_syncs(tr, mode, t0 + 0.3))
        # only the last 40 of 240 lines arrive: fewer than a fifth of the lines, so not trusted as a picture
        m = M.ROBOT36
        a = sim.transmission(self.pictures['Robot36'], m, FS, rng=rng)
        s0 = int(FS * (0.5 + 0.91))
        s1 = s0 + int(FS * 200 * m.period_ms / 1000)
        a[s0:s1] = rng.normal(0, 0.5, s1 - s0)
        self.assertEqual(D.decode(a, FS), [])
        for code in (95, 8):                                  # a header, then noise
            a = np.concatenate([sim._tones(sim.vis_header(code), FS), rng.normal(0, 0.5, FS * 40).astype(np.float32)])
            self.assertEqual(D.decode(a, FS), [])
        self.assertEqual(D.decode(rng.normal(0, 0.5, FS * 120).astype(np.float32), FS), [])
        bad = sim.transmission(self.pictures['Robot36'], M.ROBOT36, FS)
        bad[FS * 10] = np.nan                                  # a value that is not a number is taken as 0
        p = D.decode(bad, FS)[0]
        self.assertGreaterEqual(p.syncs_found, 238)
        self.assertGreater(psnr(p.rgb, self.clean['Robot36'][0].rgb), 30.0)

    def test_other_sample_rates(self):
        for fs in (44100, 22050, 11025):
            a = sim.transmission(self.pictures['Robot36'], M.ROBOT36, fs)
            p = D.decode(a, fs)[0]
            self.assertEqual(p.syncs_found, 240)
            self.assertGreater(psnr(luma(p.rgb), luma(self.pictures['Robot36'])), 33.0)
        with self.assertRaises(ValueError):
            D.decode(np.zeros(4000, np.float32), 4000)

    def test_a_damaged_header_is_refused(self):
        seq = sim.vis_header(95)
        seq[11] = (1100.0, 30.0)                              # wrong parity
        a = sim._tones(seq + sim.picture(self.pictures['PD120'], M.PD120)[:40], FS)
        self.assertEqual(D.decode(np.concatenate([np.zeros(FS // 2, np.float32), a]), FS), [])
        seq = sim.vis_header(60)                              # Scottie 1: a mode not decoded here
        a = sim._tones(seq + [(1500.0, 2000.0)], FS)
        self.assertEqual(D.decode(np.concatenate([np.zeros(FS // 2, np.float32), a]), FS), [])

    def test_cut_off_recording_and_two_pictures(self):
        a = sim.transmission(self.pictures['Robot36'], M.ROBOT36, FS)
        half = D.decode(a[: a.size // 2], FS)[0]
        self.assertTrue(110 <= half.lines_received <= 122)    # about half of the 36 s
        self.assertTrue(any('ends after' in n for n in half.notes))
        exact = sim.transmission(self.pictures['Robot36'], M.ROBOT36, FS, tail_s=0.0)
        whole = D.decode(exact, FS)[0]                                  # ends right after the last line: all of it,
        self.assertEqual((whole.lines_received, whole.syncs_found), (240, 240))   # the last sync measured too
        self.assertEqual(D.decode(exact[:-FS // 1000], FS)[0].lines_received, 239)   # 1 ms short: not the last
        both = D.decode(np.concatenate([a, a]), FS)
        self.assertEqual(len(both), 2)
        self.assertAlmostEqual(both[1].start_s - both[0].start_s, a.size / FS, delta=0.002)

    def test_signal_fades_part_way(self):
        # the ISS sets during the picture: the signal stops after 60 of 240 lines, the recording goes on with noise
        m = M.ROBOT36
        a = sim.transmission(self.pictures['Robot36'], m, FS, tail_s=0.0)
        cut = int(FS * (0.5 + 0.91 + 60 * m.period_ms / 1000))   # lead, VIS header, 60 lines
        rng = np.random.default_rng(6)
        a = np.concatenate([a[:cut], np.zeros(a.size - cut, np.float32)]) + rng.normal(0, 0.3, a.size).astype(np.float32)
        p = D.decode(a, FS)[0]
        self.assertTrue(55 <= p.syncs_found <= 61, p.syncs_found)      # syncs are counted only where there are some
        self.assertAlmostEqual(p.clock_ratio, 1.0, delta=1e-4)          # and the noise does not bend the fit
        self.assertGreater(psnr(p.rgb[:50], self.clean['Robot36'][0].rgb[:50]), 12.0)
        self.assertEqual(p.lines_received, 240)                         # the recording holds the whole picture time
        self.assertFalse(any('separator' in n for n in p.notes))         # noise is not read as separators

    def test_from_radio_samples_with_doppler(self):
        sys.path.insert(0, os.path.join(os.path.dirname(HERE), '..', 'aprs'))
        from ngs_aprs import sim as fm_sim                   # the FM transmitter written for the APRS tests
        a = sim.transmission(self.pictures['Robot36'], M.ROBOT36, FS, noise=0.05, rng=np.random.default_rng(4))
        x = fm_sim.fm(a, FS, 240000, noise=0.1, rng=np.random.default_rng(5))
        x = x * np.exp(2j * np.pi * 3000 * np.arange(x.size) / 240000).astype(np.complex64)
        rx = dsp.FmReceiver(240000)
        p = D.decode(rx.process(x) / 5000.0, rx.audio_rate)[0]
        self.assertEqual(p.syncs_found, 240)
        self.assertGreater(psnr(p.rgb, self.clean['Robot36'][0].rgb), 20.0)

    def test_command_line_writes_the_inbox(self):
        a = sim.transmission(self.pictures['Robot36'], M.ROBOT36, FS)
        with tempfile.TemporaryDirectory() as tmp:
            wav = os.path.join(tmp, 'pass.wav')
            with wave.open(wav, 'wb') as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(FS)
                w.writeframes((np.clip(a / 2, -1, 1) * 32767).astype('<i2').tobytes())
            stdout, sys.stdout = sys.stdout, open(os.devnull, 'w')
            try:
                code = cli.main([wav, '--audio', '48000', '--to', tmp, '--start', '2026-12-24T16:59:59-07:00'])  # 23:59:59 UTC
                quiet = os.path.join(tmp, 'quiet.wav')                   # a pass with nothing in it
                with wave.open(quiet, 'wb') as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(FS)
                    w.writeframes(bytes(2 * FS * 3))
                nothing = cli.main([quiet, '--audio', '48000', '--to', os.path.join(tmp, 'q'), '--start',
                                    '2026-12-24T18:00:00Z'])
            finally:
                sys.stdout.close()
                sys.stdout = stdout
            self.assertEqual((code, nothing), (0, 3))                     # 3: nothing decoded, a failed pass
            folder = os.path.join(tmp, 'iss', 'sstv')
            descs = [f for f in os.listdir(folder) if f.endswith('.json')]
            self.assertEqual(len(descs), 1)
            with open(os.path.join(folder, descs[0])) as f:
                d = json.load(f)
            self.assertEqual(set(d), {'image', 'date', 'event'})              # the fields the upload reads
            self.assertEqual(d['date'], '2026-12-25')                          # the picture starts after midnight
            self.assertTrue(os.path.exists(os.path.join(folder, d['image'])))
            stdout, sys.stdout = sys.stdout, open(os.devnull, 'w')
            try:                                              # decoded again: replaced whole, nothing temporary left
                cli.main([wav, '--audio', '48000', '--to', tmp, '--start', '2026-12-24T16:59:59-07:00'])
                stderr, sys.stderr = sys.stderr, open(os.devnull, 'w')
                try:
                    with self.assertRaises(SystemExit):       # the start time is required
                        cli.main([wav, '--audio', '48000', '--to', tmp])
                finally:
                    sys.stderr.close()
                    sys.stderr = stderr
            finally:
                sys.stdout.close()
                sys.stdout = stdout
            self.assertEqual(sorted(os.listdir(folder)), sorted([d['image'], descs[0]]))
            from PIL import Image
            with Image.open(os.path.join(folder, d['image'])) as im:
                self.assertEqual(im.size, (320, 240))


if __name__ == '__main__':
    unittest.main()
