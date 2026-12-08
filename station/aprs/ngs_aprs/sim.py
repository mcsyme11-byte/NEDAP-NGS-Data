# NEDAP Ground Station (NGS) · station/aprs/ngs_aprs/sim.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Our own APRS transmitter, for tests (test level 2 in station/RESEARCH.md): AX.25 frames as Bell 202 audio
(1200 bit/s; 1200 Hz "mark" and 2200 Hz "space"), with the faults real signals have: noise, the two tones at
different loudness ("twist", which radios' pre-emphasis and de-emphasis cause), tones off frequency, a bit clock
off speed. And the same audio as an FM radio signal, for testing the whole chain from radio samples.
"""
import math

import numpy as np

from . import ax25

BAUD = 1200.0
MARK = 1200.0
SPACE = 2200.0


def levels(frame, flags_before=16, flags_after=3, start_level=1):
    """The line levels (1 = mark, 0 = space) of one frame: flags, the frame and its FCS, bit-stuffed, NRZI."""
    bits = ax25.hdlc_bits(ax25.with_fcs(frame), flags_before, flags_after)
    return ax25.nrzi_encode(bits, start_level)


def afsk(lv, fs, twist_db=0.0, tone_error_hz=0.0, baud_error_ppm=0.0, phase=0.0):
    """Continuous-phase audio for a sequence of levels. twist_db > 0 makes the space tone louder than the mark."""
    baud = BAUD * (1 + baud_error_ppm * 1e-6)
    n = int(math.ceil(len(lv) * fs / baud))
    idx = np.minimum((np.arange(n) * baud / fs).astype(np.int64), len(lv) - 1)
    lvl = np.asarray(lv, dtype=np.int8)[idx]
    freq = np.where(lvl == 1, MARK, SPACE) + tone_error_hz
    ph = phase + 2 * np.pi * np.cumsum(freq) / fs
    space_gain = 10 ** (twist_db / 20.0)
    amp = np.where(lvl == 1, 1.0, space_gain) / max(1.0, space_gain)
    return (amp * np.sin(ph)).astype(np.float32)


def audio(frames, fs, duration_s, noise=0.0, rng=None, **kw):
    """Audio holding the given frames: a list of (start time in seconds, frame bytes without FCS)."""
    rng = rng or np.random.default_rng(0)
    out = np.zeros(int(round(duration_s * fs)), dtype=np.float32)
    for t0, frame in frames:
        a = afsk(levels(frame), fs, phase=rng.uniform(0, 2 * np.pi), **kw)
        s = int(round(t0 * fs))
        out[s:s + a.size] += a[:max(0, out.size - s)]
    if noise:
        out += rng.normal(0, noise, out.size).astype(np.float32)
    return out


def fm(audio_signal, fs_audio, fs_iq, deviation_hz=3000.0, noise=0.0, rng=None):
    """The audio as an FM radio signal at fs_iq (complex samples), as the station's radio would give it."""
    rng = rng or np.random.default_rng(0)
    n = int(round(audio_signal.size * fs_iq / fs_audio))
    a = np.interp(np.arange(n) * fs_audio / fs_iq, np.arange(audio_signal.size), audio_signal)
    peak = max(1e-9, float(np.max(np.abs(a))))
    ph = 2 * np.pi * deviation_hz * np.cumsum(a / peak) / fs_iq
    x = np.exp(1j * ph).astype(np.complex64)
    if noise:
        x += (rng.normal(0, noise, n) + 1j * rng.normal(0, noise, n)).astype(np.complex64)
    return x
