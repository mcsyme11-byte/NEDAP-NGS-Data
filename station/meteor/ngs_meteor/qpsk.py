# NEDAP Ground Station (NGS) · station/meteor/ngs_meteor/qpsk.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""QPSK and offset QPSK for Meteor-M LRPT: our own transmitter (for tests) and the demodulator, written for NGS.

The signal (Meteor-M N2-3 and N2-4, 72k mode): offset QPSK at 72,000 symbols a second, root-raised-cosine pulses with
roll-off 0.5; each pair of code bits is one symbol, the first (G1) on the rail that leads and the second (G2) on the
other, half a symbol later. Plain QPSK (both rails at once) was used by earlier Meteor satellites and is kept. (From
ccsds-meteor-lrpt-receiver's signal-spec.md, read from SatDump 1.2.2 and confirmed on a real N2-4 pass, Nov 21, 2026;
to confirm on the station's own recordings.)

The demodulator works on whole blocks, so Python stays fast:
1. Carrier frequency: raised to the 4th power, both QPSK and offset QPSK leave a tone at 4 x the frequency offset;
   the strongest bin of its spectrum, refined between bins, gives the offset (the Doppler shift), for each block of
   0.23 s, with the Doppler's own rate of change taken out first (carrier_track).
2. The matched filter (the same root-raised cosine).
3. Symbol clock, timing and carrier phase. The symbol rate itself is measured in each block (symbol_clock), since
   the satellite's Doppler moves it by up to about 25 parts per million and the receiver's clock adds its own error;
   the timing is then measured against that clock, so it changes little from block to block:
   - QPSK: the squared envelope's component at the symbol rate gives the timing (Oerder and Meyr, 1988); the 4th
     power of the symbols gives the phase up to a quarter turn (Viterbi and Viterbi, 1983).
   - Offset QPSK has an almost constant envelope, so the square of the signal is used instead: its components at +R
     and -R (R the symbol rate), Z+ and Z-, give the timing from the angle of Z+ conj(Z-), up to half a symbol, and
     4 x the phase from the angle of Z+ Z-, up to a quarter turn (measured exact on our transmitter, Dec 8, 2026).
   Both are measured per block (timing) or per run of 64 symbols averaged over 5 runs (phase), and joined smoothly.
Output: two complex samples a symbol, at the symbol instant and half a symbol later (for QPSK the symbol twice). Which
rail leads, the quarter turn, and which sample starts a symbol are left open; the receiver settles them by finding the
sync marker (receive.py).
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'common'))
from ngs_common import dsp  # noqa: E402

SYMBOL_RATE = 72000.0
ROLLOFF = 0.5
BLOCK = 16384                        # symbols per block for the frequency and timing estimates (0.23 s): at 4096 the
                                     # 4th-power peak was lost below about 4 dB; at 16384 it held to 0.2 Hz at 2 dB
TRACK_ALPHA, TRACK_BETA = 0.5, 0.1     # how far the tracker moves toward each measurement (frequency, rate)
ACQ_BLOCKS = 8                       # blocks searched together to acquire the carrier (about 1.8 s)
ACQ_MIN = 7.0                        # how far the 4th-power tone must stand out to be acquired (eight blocks: a
                                     # signal at 1.5 dB gave 10.0, noise alone at most 5.1; Dec 8, 2026)
TRACK_MIN = 4.0                      # ... and to count as present while tracked (one block)
LOST_BLOCKS = 8                      # weak blocks in a row before the carrier is lost (about 1.8 s)
TRACK_HZ = 30.0                      # each block's frequency is looked for this close to the one predicted from the
                                     # last block and its rate of change (Doppler moves at most about 8 Hz a block;
                                     # at 200 Hz a weak signal could jump to a noise peak, Dec 8, 2026)
PHASE_RUN = 64                       # symbols per carrier-phase estimate
PHASE_SMOOTH = 11                    # runs averaged for each estimate (704 symbols: at 5, offset QPSK slipped a quarter
                                     # turn about once a minute at 3 dB; at 11, none in 75 s, Dec 8, 2026)


def rrc_taps(sps, beta=ROLLOFF, span=8):
    """Root-raised-cosine filter for sps samples per symbol (any real number), span symbols each side, unit energy."""
    n = int(np.ceil(span * sps))
    t = np.arange(-n, n + 1) / sps                    # in symbols
    h = np.zeros(t.size)
    for i, x in enumerate(t):
        if abs(x) < 1e-9:
            h[i] = 1 - beta + 4 * beta / np.pi
        elif abs(abs(x) - 1 / (4 * beta)) < 1e-9:
            h[i] = beta / np.sqrt(2) * ((1 + 2 / np.pi) * np.sin(np.pi / (4 * beta))
                                       + (1 - 2 / np.pi) * np.cos(np.pi / (4 * beta)))
        else:
            h[i] = (np.sin(np.pi * x * (1 - beta)) + 4 * beta * x * np.cos(np.pi * x * (1 + beta))) / \
                   (np.pi * x * (1 - (4 * beta * x) ** 2))
    return h / np.sqrt(np.sum(h ** 2))


def _pulses(values, fs, rate, delay, n, h):
    """A train of root-raised-cosine pulses: value k at time (k + 8 + delay) / rate."""
    half = (h.size - 1) // 2
    x = np.zeros(n + h.size)
    t_k = (np.arange(values.size) + 8 + delay) * (fs / rate)
    base = np.floor(t_k).astype(np.int64)
    frac = t_k - base
    grid = np.arange(-half, half + 1)
    for k in range(values.size):
        x[base[k]:base[k] + h.size] += values[k] * np.interp(grid - frac[k], grid, h)
    return x[half:half + n]


def modulate(code_bits, fs, symbol_rate=SYMBOL_RATE, freq_hz=0.0, phase=0.0, timing=0.0, clock_ppm=0.0,
             snr_db=None, rng=None, offset=True):
    """Code bits -> complex samples at fs: offset QPSK (G1 on I, G2 on Q half a symbol later), or QPSK with
    offset=False; with a carrier offset, a phase, a timing offset (in symbols), a symbol clock error and noise (snr_db
    is Es/N0, the energy per symbol over the noise density)."""
    rng = rng or np.random.default_rng(0)
    b = np.asarray(code_bits, dtype=np.int8)[:len(code_bits) // 2 * 2].reshape(-1, 2)
    rate = symbol_rate * (1 + clock_ppm * 1e-6)
    sps = fs / rate
    n = int(np.ceil((b.shape[0] + 16) * sps))
    h = rrc_taps(sps)
    i_rail = _pulses((1.0 - 2 * b[:, 0]) / np.sqrt(2), fs, rate, timing, n, h)
    q_rail = _pulses((1.0 - 2 * b[:, 1]) / np.sqrt(2), fs, rate, timing + (0.5 if offset else 0.0), n, h)
    t = np.arange(n) / fs
    x = (i_rail + 1j * q_rail) * np.exp(1j * (2 * np.pi * freq_hz * t + phase))
    if snr_db is not None:
        es = np.mean(np.abs(x) ** 2) * sps            # energy per symbol
        n0 = es / 10 ** (snr_db / 10)
        x = x + np.sqrt(n0 / 2) * (rng.normal(size=n) + 1j * rng.normal(size=n))
    return x.astype(np.complex64)


def _tone(seg, fs4, ok, rates, tt, nfft, freqs, wide, power=4):
    """The sharpest 4th-power tone over the trial rates: (strength, frequency / 4, rate). Strength is the peak over
    the median of the spectrum across all offsets allowed (noise alone gives about 3 to 5)."""
    best = (-1.0, 0.0, 0.0)
    for r in rates:
        spec = np.abs(np.fft.fft(seg * np.exp(-1j * np.pi * power * r * tt ** 2), nfft))
        k = int(np.flatnonzero(ok)[np.argmax(spec[ok])])
        strength = spec[k] / max(float(np.median(spec[wide])), 1e-30)
        if strength > best[0]:
            a, b, c = spec[k - 1], spec[k], spec[(k + 1) % nfft]          # refine between bins (parabola)
            d = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) != 0 else 0.0
            best = (strength, (freqs[k] + d * fs4 / nfft) / power, r)
    return best


def _fourth(x, red, power=4):
    s4 = x ** power
    return s4[:s4.size // red * red].reshape(-1, red).mean(axis=1)


def carrier_track(x, fs, edges, max_offset_hz, hint=None, power=4):
    """The carrier frequency at the centre of each block (and its rate of change, and whether it was locked), from the
    4th power. A Doppler shift that changes during a block (up to about 31 Hz a second overhead) smears the 4th-power
    tone over 4 x that change, enough to sink it in noise in a weak signal; so the tone is first "de-chirped" at a
    trial rate, and the rate giving the sharpest tone is kept.

    Acquisition (at the start, or after the carrier is lost): ACQ_BLOCKS blocks at once (about 1.8 s, so a weak
    signal stands out), over every offset allowed and rates from -40 to +40 Hz/s; accepted only if the tone stands out
    at least ACQ_MIN, and tried again every other block until it is. Tracking: an alpha-beta tracker predicts each block from the smoothed frequency and rate,
    measures within TRACK_HZ of the prediction, and moves each only part of the way to the measurement (taking the rate
    straight from the last two measurements was unstable in a weak signal). A block whose tone stands out less than
    TRACK_MIN (2 dB gave 5.0, noise at most 3.5) is weak; after LOST_BLOCKS weak blocks in a row the carrier is lost
    and acquired again. A hint (the previous chunk's frequency and rate, when it was locked) starts tracking at once.
    power=2 does the same for BPSK, whose square leaves a tone at twice the offset."""
    P = power
    nb = edges.size - 1
    f_est, rate_est, locked = np.zeros(nb), np.zeros(nb), np.zeros(nb, dtype=bool)
    red = max(1, int(fs // ((2 * P + 2) * max_offset_hz)))       # x^P to a lower rate, still above 2P x the offset
    fs4 = fs / red
    lock = hint is not None
    if lock:
        f_s, r_s = hint
    else:
        f_s, r_s = 0.0, 0.0
    weak, wait = 0, 0
    for i in range(nb):
        if not lock and wait <= 0:
            m = min(nb, i + ACQ_BLOCKS)
            seg = _fourth(x[edges[i]:edges[m]], red, P)
            tt = (np.arange(seg.size) - seg.size / 2) / fs4
            nfft = 1 << int(np.ceil(np.log2(seg.size * 2)))
            freqs = np.fft.fftfreq(nfft, 1 / fs4)
            wide = np.abs(freqs) <= P * max_offset_hz
            strength, f0, r0 = _tone(seg, fs4, wide, np.arange(-40.0, 40.1, 2.5), tt, nfft, freqs, wide, P)
            if strength >= ACQ_MIN:
                # from the middle of those blocks back to the middle of this one
                f_s = f0 - r0 * ((edges[i] + edges[m]) / 2 - (edges[i] + edges[i + 1]) / 2) / fs
                r_s, lock, weak = r0, True, 0
                f_pred = f_s
            else:
                wait = 2
        if not lock:
            wait -= 1
            f_est[i], rate_est[i] = f_s, r_s
            continue
        seg = _fourth(x[edges[i]:edges[i + 1]], red, P)
        tt = (np.arange(seg.size) - seg.size / 2) / fs4
        nfft = 1 << int(np.ceil(np.log2(seg.size * 4)))
        freqs = np.fft.fftfreq(nfft, 1 / fs4)
        if i > 0 and locked[i - 1]:
            dt = (edges[i + 1] - edges[i - 1]) / 2 / fs
            f_pred = f_s + r_s * dt
        else:
            dt, f_pred = None, f_s
        wide = np.abs(freqs) <= P * max_offset_hz
        ok = wide & (np.abs(freqs - P * f_pred) <= P * TRACK_HZ)
        if not ok.any():
            lock = False
            continue
        rates = np.clip(r_s + np.array([-5.0, 0.0, 5.0]), -60, 60)
        strength, f_m, _ = _tone(seg, fs4, ok, rates, tt, nfft, freqs, wide, P)
        err = f_m - f_pred
        f_s = f_pred + TRACK_ALPHA * err
        if dt is not None:
            r_s = float(np.clip(r_s + TRACK_BETA * err / dt, -60, 60))
        f_est[i], rate_est[i], locked[i] = f_s, r_s, True
        weak = weak + 1 if strength < TRACK_MIN else 0
        if weak >= LOST_BLOCKS:
            lock, wait = False, 0
    return f_est, rate_est, locked


def _interp(y, p):
    """y at fractional positions p: a cubic through the four samples around each (Lagrange), which keeps its accuracy
    at under 3 samples a symbol, where a straight line between two would not."""
    p = np.clip(p, 1, y.size - 3)
    i = np.floor(p).astype(np.int64)
    t = p - i
    a, b, c, d = y[i - 1], y[i], y[i + 1], y[i + 2]
    return (b + t * ((c - a) / 2 + t * ((2 * a - 5 * b + 4 * c - d) / 2 + t * (3 * (b - c) + d - a) / 2)))


def _smooth_angle(z, factor):
    """The angle of runs of complex values, averaged over PHASE_SMOOTH runs, unwrapped, divided by factor."""
    if PHASE_SMOOTH > 1:
        z = np.convolve(z, np.ones(PHASE_SMOOTH), mode='same')
    return np.unwrap(np.angle(z)) / factor


def symbol_clock(sq, fs, R, edges, offset, max_ppm=400.0):
    """The symbol rate in each block: QPSK's (and BPSK's) squared envelope has a line at the rate; offset QPSK's
    square has two, at the rate either side of twice what is left of the carrier offset, so their spacing is twice the
    rate. Each line is found near +R (and -R): the block is shifted so that R sits at 0, averaged down to a low rate
    (only max_ppm around R is needed), and a small spectrum taken there, refined between bins; then the rates are
    smoothed over 5 blocks (the clock and its Doppler change slowly)."""
    nb = edges.size - 1
    rates = np.full(nb, R)
    span = R * max_ppm * 1e-6                              # how far from R the line may be (Hz)
    red = max(1, int(fs // (8 * span)))                    # averaged down to about 8 x that
    n_all = np.arange(sq.size)
    for i in range(nb):
        a, b = edges[i], edges[i + 1]

        def peak(centre):
            seg = sq[a:b] * np.exp(-2j * np.pi * centre * n_all[a:b] / fs)
            seg = seg[:seg.size // red * red].reshape(-1, red).mean(axis=1)
            nfft = 1 << int(np.ceil(np.log2(seg.size * 4)))
            spec = np.abs(np.fft.fft(seg, nfft))
            freqs = np.fft.fftfreq(nfft, red / fs)
            ok = np.flatnonzero(np.abs(freqs) <= span + 4 * fs / red / nfft)
            k = int(ok[np.argmax(spec[ok])])
            p, q, r = spec[k - 1], spec[k], spec[(k + 1) % nfft]
            d = 0.5 * (p - r) / (p - 2 * q + r) if (p - 2 * q + r) != 0 else 0.0
            return centre + freqs[k] + d * fs / red / nfft
        rates[i] = (peak(R) - peak(-R)) / 2 if offset else peak(R)
    if nb >= 3:
        k = min(5, nb if nb % 2 else nb - 1)
        padded = np.concatenate([np.full(k // 2, rates[0]), rates, np.full(k // 2, rates[-1])])
        rates = np.array([np.median(padded[i:i + k]) for i in range(nb)])
    return rates


def front_end(fs, symbol_rate=SYMBOL_RATE, shift_hz=0.0):
    """The streaming stage before the demodulator: a frequency shift (for a radio tuned off the signal), then a
    low-pass filter and a lower rate, about 4 samples a symbol. At a high rate the noise outside the signal would
    otherwise sink the 4th-power tone (1.024 MS/s needed about 2.5 dB more signal, 2.048 MS/s about 6 dB more: the
    independent review, Dec 8, 2026). Returns (process function, the rate after it)."""
    factor = max(1, int(fs // (3.5 * symbol_rate)))
    mixer = dsp.Mixer(-shift_hz, fs) if shift_hz else None
    fir = dsp.FirDecimator(dsp.lowpass_taps(0.75 * symbol_rate + 8000.0, fs, 16 * factor + 1), factor) \
        if factor > 1 else None

    def run(x):
        x = np.asarray(x, dtype=np.complex64)
        if not np.all(np.isfinite(x)):
            x = np.where(np.isfinite(x), x, 0).astype(np.complex64)     # a bad sample must not spoil the rest
        if mixer is not None:
            x = mixer.process(x)
        return fir.process(x) if fir is not None else x
    return run, fs / factor


def demodulate(x, fs, symbol_rate=SYMBOL_RATE, max_offset_hz=8000.0, offset=True, hint=None, state=None):
    """Complex samples -> two complex samples a symbol (see the opening comment). hint: (frequency, rate of change)
    expected at the first block's centre; state, a dict, receives the frequency estimates and their block centres.
    Samples at more than about 4.5 a symbol are first brought down by front_end."""
    if fs > 4.5 * symbol_rate:
        run, fs = front_end(fs, symbol_rate)
        x = run(x)
    x = np.asarray(x, dtype=np.complex128)
    if not np.all(np.isfinite(x)):
        x = np.where(np.isfinite(x), x, 0)
    R = symbol_rate
    sps = fs / R
    blen = int(BLOCK * sps)
    nb = max(1, x.size // blen)
    edges = np.linspace(0, x.size, nb + 1).astype(int)
    centres = (edges[:-1] + edges[1:]) / 2
    # 1. carrier frequency
    f_est, r_est, locked = carrier_track(x, fs, edges, max_offset_hz, hint)
    if state is not None:
        state.update(f_est=f_est, rate_est=r_est, centres=centres, locked=locked)
    f_t = np.interp(np.arange(x.size), centres, f_est)
    x = x * np.exp(-2j * np.pi * np.cumsum(f_t) / fs)
    # 2. matched filter
    y = np.convolve(x, rrc_taps(sps), mode='same')
    n_sym = int(x.size / sps) - 1
    if n_sym < 4 * PHASE_RUN:
        return np.zeros(0, dtype=np.complex128)
    # 3. the symbol clock: its rate per block, from where the symbol-rate line sits in the spectrum, smoothed and
    # summed into a clock phase theta (in symbols) for every sample; then the timing against theta, per block
    sq = y * y if offset else np.abs(y) ** 2
    rate_t = np.interp(np.arange(x.size), centres, symbol_clock(sq, fs, R, edges, offset))
    theta = np.cumsum(rate_t) / fs
    cyc = np.exp(-2j * np.pi * theta)
    unit = 0.5 if offset else 1.0                    # the timing is known up to this many symbols
    tau = np.zeros(nb)
    for i in range(nb):
        a, b = edges[i], edges[i + 1]
        if offset:
            zp, zm = np.sum(sq[a:b] * cyc[a:b]), np.sum(sq[a:b] * np.conj(cyc[a:b]))
            tau[i] = -np.angle(zp * np.conj(zm)) / (4 * np.pi)
        else:
            tau[i] = -np.angle(np.sum(sq[a:b] * cyc[a:b])) / (2 * np.pi)
    tau = np.unwrap(tau * 2 * np.pi / unit) * unit / (2 * np.pi)
    # sample where theta - tau reaches each half symbol (offset QPSK) or symbol (QPSK)
    step = 0.5 if offset else 1.0
    clock = theta - np.interp(np.arange(x.size), centres, tau)
    marks = np.arange(np.ceil(clock[0] / step), np.floor(clock[-1] / step)) * step
    p = np.interp(marks, clock, np.arange(x.size, dtype=np.float64))
    if offset:
        # carrier phase per run of 64 symbols, from Z+ Z- (4 x the phase), averaged and joined
        rl = int(PHASE_RUN * sps)
        nr = max(1, y.size // rl)
        zp = (sq[:nr * rl] * cyc[:nr * rl]).reshape(nr, rl).sum(axis=1)
        zm = (sq[:nr * rl] * np.conj(cyc[:nr * rl])).reshape(nr, rl).sum(axis=1)
        phase = np.interp(p, np.arange(nr) * rl + rl / 2, _smooth_angle(zp * zm, 4))
        z = _interp(y, p) * np.exp(-1j * phase)
    else:
        s = _interp(y, p)
        nr = max(1, s.size // PHASE_RUN)
        runs = s[:nr * PHASE_RUN].reshape(nr, PHASE_RUN)
        ph = _smooth_angle(-np.sum(runs ** 4, axis=1), 4)                # QPSK at 45 degrees: s^4 points to pi
        s = s * np.exp(-1j * np.interp(np.arange(s.size), np.arange(nr) * PHASE_RUN + PHASE_RUN / 2, ph))
        z = np.repeat(s, 2)
    power = float(np.mean(np.abs(z) ** 2)) if z.size else 0.0
    if not power > 0 or not np.isfinite(power):                      # silence (exact zeros): nothing to scale
        return np.zeros(z.size, dtype=np.complex128)
    return z / np.sqrt(power) * np.sqrt(2)                           # about +-1 on each axis


def serial(z, swap=False, rotation=0, start=0):
    """Soft code bits (positive = 0) from the demodulator's samples for one way of reading them: the I/Q roles swapped
    or not, a quarter turn or not, and the sample a symbol starts on. The leading rail is read at the first sample of
    each pair and the other half a symbol later, so the bits come out in the order they were sent."""
    w = np.asarray(z)
    if swap:
        w = 1j * np.conj(w)                           # exchanges the real and imaginary parts
    w = w * (1j ** rotation)
    u = np.where(np.arange(w.size) % 2 == 0, w.real, w.imag)
    return u[start:]


class Demodulator:
    """demodulate() for a whole pass, in chunks, so memory stays small: CHUNK_S seconds at a time, each overlapping
    the last by OVERLAP_S. Each chunk's samples are joined to those already given out by finding the last MATCH of them
    inside the chunk (which also gives the quarter turn between the chunks, and the sample they continue from); only
    the middle of each chunk is used, so every sample given out is at least OVERLAP_S / 2 from a chunk's edge."""

    CHUNK_S = 8.0
    OVERLAP_S = 1.0
    MATCH = 4000

    def __init__(self, fs, symbol_rate=SYMBOL_RATE, offset=True, shift_hz=0.0, demod=None, per_symbol=2):
        self.front, fs = front_end(fs, symbol_rate, shift_hz)
        self.fs, self.rate, self.offset = fs, symbol_rate, offset
        self.demod = demod or demodulate                # another demodulator (GOES's BPSK) may be given
        self.per_symbol = per_symbol                    # samples it gives out a symbol
        self.chunk = int(self.CHUNK_S * fs)
        self.overlap = int(self.OVERLAP_S * fs)
        self.buf = np.zeros(0, dtype=np.complex64)
        self.tail = None                               # the last MATCH samples given out
        self.hint = None                               # the frequency and its rate of change, from the last chunk
        self.stats = {'chunks': 0, 'joins_failed': 0}

    def process(self, samples):
        self.buf = np.concatenate([self.buf, self.front(samples)])
        out = []
        while self.buf.size >= self.chunk + self.overlap:
            out.append(self._chunk(self.buf[:self.chunk + self.overlap], last=False))
            self.buf = self.buf[self.chunk:]
        return np.concatenate(out) if out else np.zeros(0, dtype=np.complex128)

    def flush(self):
        out = self._chunk(self.buf, last=True) if self.buf.size > int(0.5 * self.fs) else np.zeros(0, np.complex128)
        self.buf = np.zeros(0, dtype=np.complex64)
        return out

    def _chunk(self, x, last):
        state = {}
        z = self.demod(x, self.fs, self.rate, offset=self.offset, hint=self.hint, state=state)
        self.stats['chunks'] += 1
        # the next chunk starts self.chunk samples on: what this one measured there is its hint
        if not last and state['f_est'].size and state['locked'][-1]:
            n = self.chunk + self.overlap                 # the next chunk's first block centre (same layout as here)
            at = self.chunk + n / max(1, n // int(BLOCK * self.fs / self.rate)) / 2
            self.hint = (float(np.interp(at, state['centres'], state['f_est'])),
                         float(np.interp(at, state['centres'], state['rate_est'])))
        elif not last:
            self.hint = None                           # not locked at the end: the next chunk acquires afresh
        return self._join(z, last)

    def _join(self, z, last):
        """Joins a chunk's samples to those already given out; returns the new ones."""
        half_overlap = int((self.overlap / 2) / self.fs * self.rate * self.per_symbol)      # in samples given out
        stop = z.size if last else z.size - half_overlap   # the next chunk starts again here
        if self.tail is None or not np.all(np.isfinite(self.tail)) or not np.any(self.tail):
            start = 0 if self.tail is None else half_overlap         # nothing to match (silence): join by time
        else:
            lo = max(0, half_overlap - 2 * self.MATCH)
            hi = min(z.size, half_overlap + 2 * self.MATCH)
            seg = z[lo:hi]
            # correlate the tail against every position (FFT), on |.| so a quarter turn does not matter
            n = 1 << int(np.ceil(np.log2(seg.size + self.tail.size)))
            c = np.fft.ifft(np.fft.fft(seg, n) * np.conj(np.fft.fft(self.tail, n)))[:max(1, seg.size - self.tail.size + 1)]
            j = int(np.argmax(np.abs(c)))
            if np.abs(c[j]) < 0.5 * np.sum(np.abs(self.tail) ** 2):    # no clear match: join by time alone
                self.stats['joins_failed'] += 1
                rot, start = 1.0, half_overlap
            else:
                rot = np.exp(-1j * np.round(np.angle(c[j]) / (np.pi / 2)) * np.pi / 2)
                start = lo + j + self.tail.size
            z = z * rot
        piece = z[start:stop]
        if piece.size and np.any(piece):
            self.tail = np.concatenate([self.tail if self.tail is not None else np.zeros(0), piece])[-self.MATCH:]
        return piece


def _demod_job(demod, x, fs, rate, offset):
    """One chunk, in a worker process (no hint: chunks running at once cannot hand estimates on)."""
    return demod(x, fs, rate, offset=offset, hint=None, state={})


class ParallelDemodulator(Demodulator):
    """The chunked demodulator with its chunks demodulated in worker processes, several at once, and joined in order
    here: for a broadcast that never stops (GOES), on a processor with several cores. Each chunk acquires its own
    carrier (no hint), which costs little on a steady, strong signal. close() (or leaving a with block) stops the
    workers."""

    def __init__(self, fs, symbol_rate=SYMBOL_RATE, offset=True, shift_hz=0.0, demod=None, per_symbol=2,
                 workers=None):
        super().__init__(fs, symbol_rate, offset, shift_hz, demod, per_symbol)
        import concurrent.futures
        self.workers = workers or max(1, (os.cpu_count() or 2) - 1)
        self.pool = concurrent.futures.ProcessPoolExecutor(self.workers)
        self.pending = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self.pool is not None:
            self.pool.shutdown(cancel_futures=True)
            self.pool = None

    def process(self, samples):
        self.buf = np.concatenate([self.buf, self.front(samples)])
        while self.buf.size >= self.chunk + self.overlap:
            x = self.buf[:self.chunk + self.overlap].copy()
            self.pending.append(self.pool.submit(_demod_job, self.demod, x, self.fs, self.rate, self.offset))
            self.buf = self.buf[self.chunk:]
        out = []
        # hand on, in order, the chunks that are done; wait only when too many are queued (bounded memory)
        while self.pending and (self.pending[0].done() or len(self.pending) > 2 * self.workers):
            out.append(self._joined(self.pending.pop(0).result(), last=False))
        return np.concatenate(out) if out else np.zeros(0, dtype=np.complex128)

    def flush(self):
        out = [self._joined(f.result(), last=False) for f in self.pending]
        self.pending = []
        if self.buf.size > int(0.5 * self.fs):
            out.append(self._joined(self.demod(self.buf, self.fs, self.rate, offset=self.offset, hint=None,
                                               state={}), last=True))
        self.buf = np.zeros(0, dtype=np.complex64)
        self.close()
        return np.concatenate(out) if out else np.zeros(0, dtype=np.complex128)

    def _joined(self, z, last):
        self.stats['chunks'] += 1
        return self._join(z, last)
