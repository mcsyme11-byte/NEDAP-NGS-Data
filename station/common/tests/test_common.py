# NEDAP Ground Station (NGS) · station/common/tests/test_common.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of the shared sample reader and signal tools.

Run from station/common:  python3 -m unittest discover -s tests -v

Expected values come from the definitions (a known tone, a known byte pattern) or from numpy itself used as an
independent reference, never from the code under test.
"""
import io
import math
import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from ngs_common import dsp, iq  # noqa: E402


class SlowPipe(io.RawIOBase):
    """A stream that returns at most `step` bytes per read, as a pipe can."""

    def __init__(self, data, step):
        self.data, self.pos, self.step = data, 0, step

    def readable(self):
        return True

    def read(self, n=-1):
        n = self.step if n < 0 else min(n, self.step)
        out = self.data[self.pos:self.pos + n]
        self.pos += len(out)
        return out


class TestIQ(unittest.TestCase):
    def test_cu8_scaling(self):
        # rtl_sdr writes 255 for the top, 0 for the bottom, 127.5 is zero (between 127 and 128)
        x = iq.from_bytes(bytes([255, 0, 0, 255]), 'cu8')
        np.testing.assert_allclose(x, [1 - 1j, -1 + 1j], atol=1e-6)

    def test_cs16_and_cf32(self):
        data = np.array([16384, -32768], dtype='<i2').tobytes()
        np.testing.assert_allclose(iq.from_bytes(data, 'cs16'), [0.5 - 1j])
        data = np.array([0.25, -0.75], dtype='<f4').tobytes()
        np.testing.assert_allclose(iq.from_bytes(data, 'cf32'), [0.25 - 0.75j])

    def test_round_trip(self):
        rng = np.random.default_rng(1)
        x = (rng.uniform(-0.9, 0.9, 1000) + 1j * rng.uniform(-0.9, 0.9, 1000)).astype(np.complex64)
        for fmt, tol in (('cu8', 1 / 127.5), ('cs16', 1 / 32768), ('cf32', 1e-7)):
            np.testing.assert_allclose(iq.from_bytes(iq.to_bytes(x, fmt), fmt), x, atol=tol, err_msg=fmt)

    def test_partial_reads_never_split_a_sample(self):
        rng = np.random.default_rng(2)
        data = rng.integers(0, 256, 4 * 3001, dtype=np.uint8).tobytes()      # 3001 cs16 samples
        whole = iq.from_bytes(data, 'cs16')
        for step in (1, 3, 7, 4096):
            got = np.concatenate(list(iq.read_chunks(SlowPipe(data, step), 'cs16', chunk_samples=500)))
            np.testing.assert_array_equal(got, whole, err_msg=f'step {step}')

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            iq.from_bytes(b'\x00\x01\x02', 'cu8')
        with self.assertRaises(ValueError):
            iq.bytes_per_sample('u4')


class TestDSP(unittest.TestCase):
    fs = 48000.0

    def test_mixer_moves_a_tone_to_zero(self):
        n = np.arange(4800)
        tone = np.exp(2j * np.pi * 1000.0 * n / self.fs)
        out = dsp.Mixer(-1000.0, self.fs).process(tone)
        np.testing.assert_allclose(out, np.ones(n.size), atol=1e-5)

    def test_mixer_is_the_same_in_chunks(self):
        rng = np.random.default_rng(3)
        x = (rng.normal(size=5000) + 1j * rng.normal(size=5000)).astype(np.complex64)
        whole = dsp.Mixer(1234.5, self.fs).process(x)
        m = dsp.Mixer(1234.5, self.fs)
        parts = np.concatenate([m.process(x[a:a + 777]) for a in range(0, x.size, 777)])
        np.testing.assert_allclose(parts, whole, atol=1e-5)

    def test_lowpass_response(self):
        h = dsp.lowpass_taps(3000.0, self.fs, 101)
        self.assertAlmostEqual(float(h.sum()), 1.0, places=5)                          # gain 1 at zero frequency
        np.testing.assert_allclose(h, h[::-1], atol=1e-7)                              # symmetric: linear phase

        def gain_db(f):
            w = np.exp(-2j * np.pi * f / self.fs * np.arange(h.size))
            return 20 * math.log10(abs(np.sum(h * w)))
        self.assertAlmostEqual(gain_db(3000.0), -6.02, delta=0.3)                    # half amplitude at the cutoff
        self.assertGreater(gain_db(1000.0), -0.1)                                     # flat well inside
        self.assertLess(gain_db(6000.0), -40.0)                                       # Hamming window: over 40 dB down

    def test_decimator_matches_numpy_and_chunking(self):
        rng = np.random.default_rng(4)
        x = (rng.normal(size=10007) + 1j * rng.normal(size=10007)).astype(np.complex64)
        h = dsp.lowpass_taps(4000.0, self.fs, 63)
        for factor in (1, 3, 5):
            ref = np.convolve(x, h)[:x.size][::factor]                               # numpy as the reference
            whole = dsp.FirDecimator(h, factor).process(x)
            np.testing.assert_allclose(whole, ref, atol=1e-5, err_msg=f'whole, factor {factor}')
            d = dsp.FirDecimator(h, factor)
            parts = np.concatenate([d.process(x[a:a + 999]) for a in range(0, x.size, 999)])
            np.testing.assert_allclose(parts, ref, atol=1e-5, err_msg=f'chunks, factor {factor}')

    def test_decimator_empty_chunk(self):
        h = dsp.lowpass_taps(4000.0, self.fs, 63)
        d = dsp.FirDecimator(h, 2)
        self.assertEqual(d.process(np.zeros(0)).size, 0)
        x = np.ones(100, dtype=np.complex64)
        np.testing.assert_allclose(d.process(x), np.convolve(x, h)[:100][::2], atol=1e-5)   # state untouched

    def test_fm_demod_reads_the_frequency(self):
        fs = 240000.0
        t = np.arange(24000) / fs
        f_inst = 500.0 + 3000.0 * np.sin(2 * np.pi * 1200.0 * t)           # a 1200 Hz tone, 3 kHz deviation, offset
        x = np.exp(1j * 2 * np.pi * np.cumsum(f_inst) / fs).astype(np.complex64)
        whole = dsp.FmDemod(fs).process(x)
        np.testing.assert_allclose(whole[1:], f_inst[1:], atol=1.0)            # to within 1 Hz
        d = dsp.FmDemod(fs)
        parts = np.concatenate([d.process(x[a:a + 777]) for a in range(0, x.size, 777)])   # odd-sized blocks
        np.testing.assert_allclose(parts, whole, atol=1e-3)
        self.assertEqual(d.process(np.zeros(0)).size, 0)

    def test_fm_receiver_with_doppler_and_noise(self):
        fs = 240000.0
        t = np.arange(48000) / fs
        f_inst = 3500.0 + 3000.0 * np.sin(2 * np.pi * 1000.0 * t)             # 3.5 kHz Doppler, a 1 kHz tone
        rng = np.random.default_rng(8)
        x = np.exp(1j * 2 * np.pi * np.cumsum(f_inst) / fs).astype(np.complex64)
        x += (rng.normal(0, 0.1, x.size) + 1j * rng.normal(0, 0.1, x.size)).astype(np.complex64)
        rx = dsp.FmReceiver(fs)
        self.assertEqual(rx.audio_rate, 48000.0)
        a = rx.process(x)[100:]                                                  # skip the filter's start-up
        self.assertAlmostEqual(float(np.mean(a)), 3500.0, delta=50.0)         # the Doppler shift, as a level
        spec = np.abs(np.fft.rfft(a - a.mean()))
        peak_hz = np.argmax(spec) * rx.audio_rate / a.size
        self.assertAlmostEqual(peak_hz, 1000.0, delta=10.0)                    # and the tone comes through

    def test_power_db(self):
        self.assertAlmostEqual(dsp.power_db(np.ones(10)), 0.0)
        self.assertAlmostEqual(dsp.power_db(0.1 * np.ones(10)), -20.0)
        self.assertEqual(dsp.power_db(np.zeros(4)), -math.inf)


class AstroTest(unittest.TestCase):
    """The Sun and the Moon against published values (USNO's 2026 phase times; the solstice and equinox)."""

    def test_moon_phases_against_usno_2026(self):
        from datetime import datetime, timezone
        from ngs_common import astro as A
        u = lambda *a: datetime(*a, tzinfo=timezone.utc)
        usno = [(u(2026, 1, 3, 10, 3), 180, 'full'), (u(2026, 1, 10, 15, 48), 270, 'last quarter'),
                (u(2026, 1, 18, 19, 52), 0, 'new'), (u(2026, 1, 26, 4, 47), 90, 'first quarter'),
                (u(2026, 2, 1, 22, 9), 180, 'full'), (u(2026, 2, 9, 12, 43), 270, 'last quarter'),
                (u(2026, 2, 17, 12, 1), 0, 'new'), (u(2026, 2, 24, 12, 27), 90, 'first quarter'),
                (u(2026, 3, 3, 11, 38), 180, 'full'), (u(2026, 3, 11, 9, 38), 270, 'last quarter')]
        for t, want, name in usno:
            off = (A.moon_elongation(t) - want + 180) % 360 - 180
            self.assertLess(abs(off), 0.5, t)                      # 0.5 degree: about an hour of the Moon's motion
            self.assertEqual(A.moon_phase_name(t), name)
        self.assertAlmostEqual(A.moon_illumination(u(2026, 1, 3, 10, 3)), 1.0, places=2)
        self.assertAlmostEqual(A.moon_illumination(u(2026, 1, 18, 19, 52)), 0.0, places=2)

    def test_sun(self):
        from datetime import datetime, timezone
        from ngs_common import astro as A
        u = lambda *a: datetime(*a, tzinfo=timezone.utc)
        greenwich = (51.4769, -0.0005)                             # the test position (never the station's)
        noon = max(A.sun_altitude(u(2026, 6, 21, 11, m), *greenwich) for m in range(60))
        self.assertAlmostEqual(noon, 90 - 51.4769 + 23.436, delta=0.1)
        self.assertAlmostEqual(A.sun_radec(u(2026, 3, 20, 14, 46))[1], 0.0, delta=0.05)   # the March equinox
        midnight = A.sun_altitude(u(2026, 12, 21, 0, 0), *greenwich)
        self.assertAlmostEqual(midnight, -(90 - 51.4769 + 23.436), delta=0.5)
        self.assertEqual(A.night_kind(midnight), 'night')
        self.assertEqual([A.night_kind(a) for a in (10, -3, -9, -15, -20)],
                         ['day', 'civil twilight', 'nautical twilight', 'astronomical twilight', 'night'])


if __name__ == '__main__':
    unittest.main()
