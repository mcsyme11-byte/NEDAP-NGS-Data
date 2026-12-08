# NEDAP Ground Station (NGS) · station/goes/tests/test_goes.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of the NGS GOES HRIT decoder (so far: the BPSK demodulator and the frames).

Run from station/goes:  python3 -m unittest discover -s tests -v

Where the expected values come from (never from the code under test):
- the theory of BPSK in noise (bit error rate 0.5 erfc(sqrt(Es / N0)));
- our own transmitter, which knows the frames, offsets and noise it put in;
- the coding found in goestools and NOAA's pages (NRZ-M, G2 not inverted, the dual basis): station/RESEARCH.md.
Real recordings and goestools beside ours are for the station (test levels 3 and 4).
"""
import os
import sys
import unittest
from math import erfc, sqrt

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
for d in ('ccsds', 'meteor', 'common'):
    sys.path.insert(0, os.path.join(os.path.dirname(HERE), '..', d))

from ngs_ccsds import coding as C  # noqa: E402
from ngs_ccsds import frames as F  # noqa: E402
from ngs_goes import bpsk as B  # noqa: E402
from ngs_meteor import receive as R  # noqa: E402

FS = 2400000.0                       # a common SDR rate: about 2.6 samples a symbol


def frames_through(n, seed, fs=FS, **channel):
    rng = np.random.default_rng(seed)
    datas = [rng.integers(0, 256, 892, dtype=np.uint8).tobytes() for _ in range(n)]
    bits = np.unpackbits(np.frombuffer(b''.join(F.build(d, dual=True) for d in datas), dtype=np.uint8))
    x = B.modulate(C.encode(C.nrzm_encode(bits), invert_g2=False), fs, rng=rng, **channel)
    d = B.Demodulator(fs)
    rx = R.Receiver(symbol_rate=B.SYMBOL_RATE, nrzm=True, dual=True, invert_g2=False)
    got = []
    for i in range(0, x.size, 1 << 20):
        got += rx.process(d.process(x[i:i + (1 << 20)]))
    got += rx.process(d.flush()) + rx.flush()
    ok = [g.data for g in got if g.ok]
    return sum(dd in ok for dd in datas), d


class TestBpsk(unittest.TestCase):
    def test_bit_errors_match_theory(self):
        rng = np.random.default_rng(1)
        code = rng.integers(0, 2, 150000).astype(np.uint8)
        for es_n0 in (4.0, 7.0):
            x = B.modulate(code, FS, freq_hz=12000, phase=0.5, timing=0.3, clock_ppm=30, snr_db=es_n0, rng=rng)
            hard = (B.demodulate(x, FS).real < 0).astype(np.uint8)
            best = min(min(np.mean(hard[k:k + 80000] != code[:80000]), np.mean(hard[k:k + 80000] == code[:80000]))
                       for k in range(30))                                 # either half turn
            theory = 0.5 * erfc(sqrt(10 ** (es_n0 / 10)))
            self.assertLess(best, theory * 1.3, es_n0)
            self.assertGreater(best, theory * 0.7, es_n0)

    def test_hrit_frames(self):
        # Es/N0 1.5 dB is Eb/N0 4.5 dB: about NOAA's figure for a bit error rate of 1e-8 after decoding (4.6 dB)
        got, d = frames_through(60, 2, freq_hz=-15000, phase=1.0, timing=0.4, clock_ppm=-20, snr_db=1.5)
        self.assertEqual(got, 60)
        self.assertEqual(d.stats['joins_failed'], 0)

    def test_a_higher_rate_and_both_half_turns(self):
        for phase in (0.3, 0.3 + np.pi):
            got, _ = frames_through(60, 3, fs=3000000.0, freq_hz=30000, phase=phase, snr_db=4.0)   # about 1 s
            self.assertEqual(got, 60, phase)

    def test_parallel_demodulation(self):
        # chunks demodulated in another process and joined in order: the same frames as in one process
        rng = np.random.default_rng(5)
        datas = [rng.integers(0, 256, 892, dtype=np.uint8).tobytes() for _ in range(150)]
        bits = np.unpackbits(np.frombuffer(b''.join(F.build(d, dual=True) for d in datas), dtype=np.uint8))
        x = B.modulate(C.encode(C.nrzm_encode(bits), invert_g2=False), FS, freq_hz=8000, snr_db=3.0, rng=rng)
        with B.ParallelDemodulator(FS, workers=1) as d:
            rx = R.Receiver(symbol_rate=B.SYMBOL_RATE, nrzm=True, dual=True, invert_g2=False)
            got = []
            for i in range(0, x.size, 1 << 20):
                got += rx.process(d.process(x[i:i + (1 << 20)]))
            got += rx.process(d.flush()) + rx.flush()
        ok = [g.data for g in got if g.ok]
        self.assertEqual(sum(dd in ok for dd in datas), 150)                 # about 2.6 s: a join or two
        self.assertGreaterEqual(d.stats['chunks'], 2)
        self.assertEqual(d.stats['joins_failed'], 0)

    def test_noise_alone_gives_no_frames(self):
        rng = np.random.default_rng(4)
        x = (rng.normal(size=int(FS)) + 1j * rng.normal(size=int(FS))).astype(np.complex64)
        d = B.Demodulator(FS)
        rx = R.Receiver(symbol_rate=B.SYMBOL_RATE, nrzm=True, dual=True, invert_g2=False)
        got = rx.process(d.process(x)) + rx.process(d.flush()) + rx.flush()
        self.assertEqual([g for g in got if g.ok], [])


if __name__ == '__main__':
    unittest.main()
