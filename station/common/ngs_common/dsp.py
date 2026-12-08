# NEDAP Ground Station (NGS) · station/common/ngs_common/dsp.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Basic signal processing shared by the decoders, written so a signal can be processed in chunks.

Every stateful tool here gives exactly the same result whether a recording is processed in one piece or in many
chunks; the tests check that.
"""
import math

import numpy as np


class Mixer:
    """Shifts a signal in frequency by f_hz (a negative value moves a signal at +f down to zero), keeping the phase
    continuous from one chunk to the next."""

    def __init__(self, f_hz, fs):
        self.step = 2.0 * math.pi * f_hz / fs
        self.n = 0          # samples processed so far

    def process(self, x):
        x = np.asarray(x, dtype=np.complex64)
        k = np.arange(self.n, self.n + x.size, dtype=np.float64)
        self.n += x.size
        # The phase is computed from the sample count, not accumulated, so it never drifts.
        return (x * np.exp(1j * np.fmod(self.step * k, 2.0 * math.pi))).astype(np.complex64)


def lowpass_taps(cutoff_hz, fs, ntaps):
    """A low-pass FIR filter by the windowed-sinc method (Hamming window), gain 1 at zero frequency.

    cutoff_hz is the half-amplitude point; ntaps should be odd so the filter has a whole-sample delay of
    (ntaps - 1) / 2.
    """
    if ntaps < 3 or ntaps % 2 == 0:
        raise ValueError('ntaps must be odd and at least 3')
    if not 0 < cutoff_hz < fs / 2:
        raise ValueError('cutoff must be between 0 and half the sample rate')
    m = np.arange(ntaps) - (ntaps - 1) / 2
    fc = cutoff_hz / fs
    h = 2 * fc * np.sinc(2 * fc * m) * np.hamming(ntaps)
    return (h / h.sum()).astype(np.float32)


class FirDecimator:
    """Filters with the given taps and keeps every `factor`-th output sample, across chunks.

    Output sample j is the filter's output at input sample j * factor, counting from the first sample ever given
    (the filter starts from silence, like numpy.convolve's 'full' mode).
    """

    def __init__(self, taps, factor=1):
        self.taps = np.asarray(taps, dtype=np.float32)
        self.factor = int(factor)
        if self.factor < 1:
            raise ValueError('factor must be at least 1')
        self.history = np.zeros(self.taps.size - 1, dtype=np.complex64)
        self.phase = 0      # index, in the next chunk, of the next input sample whose output is kept

    def process(self, x):
        x = np.asarray(x, dtype=np.complex64)
        if x.size == 0:
            return np.zeros(0, dtype=np.complex64)
        buf = np.concatenate([self.history, x])
        full = np.convolve(buf, self.taps, mode='valid')     # one output per input sample of this chunk
        out = full[self.phase::self.factor]
        kept = len(range(self.phase, x.size, self.factor))
        self.phase = self.phase + kept * self.factor - x.size
        self.history = buf[buf.size - (self.taps.size - 1):]
        return out.astype(np.complex64)


def power_db(x):
    """Mean power of a signal in decibels relative to a full-scale (amplitude 1) signal."""
    x = np.asarray(x)
    p = float(np.mean(np.abs(x) ** 2)) if x.size else 0.0
    return 10.0 * math.log10(p) if p > 0 else -math.inf


class FmDemod:
    """Frequency demodulator: the phase change from one sample to the next, in hertz, kept continuous across
    chunks. Feed complex samples; get the instantaneous frequency (Hz) of each."""

    def __init__(self, fs):
        self.scale = fs / (2.0 * math.pi)
        self.last = np.complex64(1.0)

    def process(self, x):
        x = np.asarray(x, dtype=np.complex64)
        if x.size == 0:
            return np.zeros(0, dtype=np.float32)
        prev = np.concatenate([[self.last], x[:-1]])
        self.last = x[-1]
        return (np.angle(x * np.conj(prev)) * self.scale).astype(np.float32)


class FmReceiver:
    """A narrowband FM receiver from radio samples: keeps only the channel (low-pass, which also allows for the
    Doppler shift of a passing satellite), thins the samples to about audio_rate, and demodulates. Returns audio in
    hertz of deviation at self.audio_rate samples a second; keeps its state between blocks."""

    def __init__(self, fs, channel_hz=15000.0, audio_rate=48000.0):
        self.factor = max(1, int(round(fs / audio_rate)))
        self.audio_rate = fs / self.factor
        if channel_hz >= self.audio_rate / 2:
            raise ValueError('the channel must be narrower than half the audio rate')
        ntaps = 8 * self.factor + 1
        self.channel = FirDecimator(lowpass_taps(channel_hz, fs, ntaps), self.factor)
        self.demod = FmDemod(self.audio_rate)

    def process(self, iq):
        return self.demod.process(self.channel.process(iq))
