# NEDAP Ground Station (NGS) · station/goes/ngs_goes/bpsk.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""BPSK for GOES HRIT: our own transmitter (for tests) and the demodulator, written for NGS.

The signal (NOAA OSPO, HRIT/EMWIN broadcast; goestools for the coding, read Dec 8, 2026): BPSK at 927,000 symbols a
second on 1694.1 MHz, root-raised-cosine pulses (roll-off 0.3 per NOAA; goestools filters with 0.5), one code bit a
symbol (0 -> +1). Above it, the same frame path as Meteor's (station/meteor): NRZ-M, the convolutional code with G2 not
inverted, CCSDS frames, Reed-Solomon in the dual basis.

The demodulator is Meteor's (station/meteor/ngs_meteor/qpsk.py) with BPSK's powers: the carrier from the square of the
signal (a tone at twice the offset), the symbol clock from the envelope's line at the symbol rate, the timing from its
phase, and the carrier phase from the square of the symbols, which leaves a half-turn ambiguity that NRZ-M decoding
removes. It gives out one sample a symbol, z = s (1 + 1j) with s the soft symbol, so the frame path reads the soft bits
one after another (qpsk.serial with no turn, no swap).
"""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'meteor'))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'common'))

from ngs_meteor import qpsk as Q  # noqa: E402

SYMBOL_RATE = 927000.0
ROLLOFF = 0.3


def modulate(code_bits, fs, symbol_rate=SYMBOL_RATE, freq_hz=0.0, phase=0.0, timing=0.0, clock_ppm=0.0,
             snr_db=None, rng=None, rolloff=ROLLOFF):
    """Code bits -> complex samples at fs, one bit a symbol (0 -> +1), with a carrier offset, a phase, a timing
    offset (symbols), a clock error and noise (snr_db is Es/N0)."""
    rng = rng or np.random.default_rng(0)
    b = np.asarray(code_bits, dtype=np.int8)
    rate = symbol_rate * (1 + clock_ppm * 1e-6)
    sps = fs / rate
    n = int(np.ceil((b.size + 16) * sps))
    h = Q.rrc_taps(sps, rolloff)
    x = Q._pulses(1.0 - 2.0 * b, fs, rate, timing, n, h).astype(np.complex128)
    t = np.arange(n) / fs
    x = x * np.exp(1j * (2 * np.pi * freq_hz * t + phase))
    if snr_db is not None:
        es = np.mean(np.abs(x) ** 2) * sps
        n0 = es / 10 ** (snr_db / 10)
        x = x + np.sqrt(n0 / 2) * (rng.normal(size=n) + 1j * rng.normal(size=n))
    return x.astype(np.complex64)


def _turn(cycles):
    """exp(2j pi cycles) in single precision, the whole turns taken off first in double (so long runs keep their
    accuracy)."""
    a = (2 * np.pi * (cycles - np.floor(cycles))).astype(np.float32)
    out = np.empty(a.size, np.complex64)
    out.real = np.cos(a)
    out.imag = np.sin(a)
    return out


def demodulate(x, fs, symbol_rate=SYMBOL_RATE, max_offset_hz=40000.0, offset=False, hint=None, state=None,
               rolloff=ROLLOFF):
    """Complex samples -> one complex sample a symbol, s (1 + 1j), up to a half turn (see the opening comment).
    max_offset_hz: GOES is geostationary, so the offset is the receiver's own (an LNB or SDR off by up to tens of kHz
    at 1.7 GHz)."""
    if fs > 4.5 * symbol_rate:
        run, fs = Q.front_end(fs, symbol_rate)
        x = run(x)
    x = np.asarray(x, dtype=np.complex64)       # the per-sample work in single precision (phases and clock in double)
    if not np.all(np.isfinite(x)):
        x = np.where(np.isfinite(x), x, 0)
    R = symbol_rate
    sps = fs / R
    blen = int(Q.BLOCK * sps)
    nb = max(1, x.size // blen)
    edges = np.linspace(0, x.size, nb + 1).astype(int)
    centres = (edges[:-1] + edges[1:]) / 2
    # 1. carrier frequency from the square
    f_est, r_est, locked = Q.carrier_track(x, fs, edges, max_offset_hz, hint, power=2)
    if state is not None:
        state.update(f_est=f_est, rate_est=r_est, centres=centres, locked=locked)
    idx = np.arange(x.size)
    f_t = np.interp(idx, centres, f_est)
    x = x * _turn(-np.cumsum(f_t) / fs)
    # 2. matched filter
    y = np.convolve(x, Q.rrc_taps(sps, rolloff).astype(np.float32), mode='same')
    n_sym = int(x.size / sps) - 1
    if n_sym < 4 * Q.PHASE_RUN:
        return np.zeros(0, dtype=np.complex128)
    # 3. symbol clock and timing from the envelope, as for QPSK
    e = y.real * y.real + y.imag * y.imag
    rate_t = np.interp(idx, centres, Q.symbol_clock(e, fs, R, edges, False))
    theta = np.cumsum(rate_t) / fs
    tau = -np.angle(np.add.reduceat(e * _turn(-theta), edges[:-1])) / (2 * np.pi)
    tau = np.unwrap(tau * 2 * np.pi) / (2 * np.pi)
    clock = theta - np.interp(idx, centres, tau)
    marks = np.arange(np.ceil(clock[0]), np.floor(clock[-1]))
    s = Q._interp(y, np.interp(marks, clock, idx.astype(np.float64))).astype(np.complex128)
    # 4. carrier phase from the square of the symbols, averaged and joined (a half turn is left open)
    nr = max(1, s.size // Q.PHASE_RUN)
    runs = s[:nr * Q.PHASE_RUN].reshape(nr, Q.PHASE_RUN)
    ph = Q._smooth_angle(np.sum(runs ** 2, axis=1), 2)
    s = s * np.exp(-1j * np.interp(np.arange(s.size), np.arange(nr) * Q.PHASE_RUN + Q.PHASE_RUN / 2, ph))
    soft = s.real
    power = float(np.mean(soft ** 2)) if soft.size else 0.0
    if not power > 0 or not np.isfinite(power):
        return np.zeros(soft.size, dtype=np.complex128)
    soft = soft / np.sqrt(power)
    return soft * (1 + 1j)


class Demodulator(Q.Demodulator):
    """The chunked demodulator, with BPSK's demodulate and one sample a symbol. Chunks of 2 s (1.85 million symbols,
    plenty for every estimate) keep memory small at the rates GOES needs (2.4 MS/s and up)."""

    CHUNK_S = 2.0
    OVERLAP_S = 0.25

    def __init__(self, fs, symbol_rate=SYMBOL_RATE, shift_hz=0.0):
        super().__init__(fs, symbol_rate, offset=False, shift_hz=shift_hz, demod=demodulate, per_symbol=1)


class ParallelDemodulator(Q.ParallelDemodulator):
    """Demodulator, with its chunks in worker processes (the station's cores): for decoding in real time."""

    CHUNK_S = Demodulator.CHUNK_S
    OVERLAP_S = Demodulator.OVERLAP_S

    def __init__(self, fs, symbol_rate=SYMBOL_RATE, shift_hz=0.0, workers=None):
        super().__init__(fs, symbol_rate, offset=False, shift_hz=shift_hz, demod=demodulate, per_symbol=1,
                         workers=workers)
