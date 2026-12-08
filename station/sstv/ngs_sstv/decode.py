# NEDAP Ground Station (NGS) · station/sstv/ngs_sstv/decode.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Decoding SSTV pictures from a recording of the radio's audio, written for NGS.

Method:
1. Frequency track: slow offsets (the Doppler shift, after an FM receiver) are removed; the audio is shifted so
   1900 Hz sits at 0, low-pass filtered (keeping 1100 to 2300 Hz and the
   picture's detail, removing the tone's mirror image), thinned to about 24,000 samples a second and FM-demodulated:
   the result is the tone's frequency, sample by sample.
2. VIS header: where a 1900 Hz leader gives way to a 1200 Hz start bit, the seven 30 ms bits that follow are read
   (1100 Hz = 1, 1300 Hz = 0); the even parity and the 1200 Hz stop bit must check. The code names the mode.
3. Line timing: the end of each sync pulse (1200 Hz changing to the 1500 Hz porch) is found near where it is
   expected, and a straight line is fitted through all of them. Its slope is the transmitter's real line period,
   so a transmitter whose clock runs fast or slow (which slants a picture) is corrected; lines whose sync was lost
   in noise are placed by the fit.
4. Pixels: each pixel's value is the mean frequency over its own slice of the scan, (f - 1500) / 3.1372549; colour
   from Y, R-Y and B-Y by Barber's conversion (modes.to_rgb).
"""
import os
import sys
from dataclasses import dataclass, field

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'common'))
from ngs_common import dsp  # noqa: E402

from . import modes as M  # noqa: E402

WORK_RATE = 24000.0
CENTRE_HZ = 1900.0
TOL_HZ = 120.0                   # a tone counts as a given frequency within this
SYNC_SEARCH_MS = 8.0             # how far from the predicted place a sync end is looked for, once locked
MAX_CLOCK = 0.01                 # the transmitter clock error allowed for (1 %; sound cards are within about 0.01 %)
SYNC_SPREAD_HZ = 800.0           # before the lock, a sync's frequency must be steadier than this
MIN_SHARE = 0.2                  # a picture needs syncs on at least this share of the lines received
MIN_RATE = 6000.0                # the lowest audio rate accepted
CHUNK = 1 << 20                  # audio samples per chunk of the frequency track


@dataclass
class Picture:
    mode: M.Mode
    rgb: np.ndarray              # height x width x 3, uint8
    start_s: float               # where the VIS start bit begins, seconds into the recording
    lines_received: int          # repeats (PD: line pairs) inside the recording
    syncs_found: int             # repeats whose sync was found (the rest were placed by the fit)
    clock_ratio: float           # the transmitter's line period over the specified one (1.0 = exact)
    notes: list = field(default_factory=list)


def frequency_track(audio, fs):
    """The tone frequency (Hz) at about WORK_RATE samples a second, and that rate. Worked through in chunks, so a long
    recording needs little memory beyond the track itself; values that are not numbers are taken as 0."""
    if fs < MIN_RATE:
        raise ValueError(f'audio at {fs:g} Hz cannot carry SSTV (2300 Hz tones): at least {MIN_RATE:g} Hz is needed')
    dec = max(1, int(round(fs / WORK_RATE)))
    rate = fs / dec
    taps = dsp.lowpass_taps(2000.0, fs, 2 * int(fs / 1000) + 1)
    a = np.asarray(audio, dtype=np.float32)
    if not np.all(np.isfinite(a)):
        a = np.where(np.isfinite(a), a, np.float32(0.0))
    # remove slow offsets first (an FM receiver turns a satellite's Doppler shift into one): subtract a 20 ms
    # moving average, which passes the 1100-2300 Hz tones almost untouched
    n = max(1, int(round(0.020 * fs)))
    mixer, fir, fm = dsp.Mixer(-CENTRE_HZ, fs), dsp.FirDecimator(taps, dec), dsp.FmDemod(rate)
    parts = []
    for s0 in range(0, a.size, CHUNK):
        s1 = min(a.size, s0 + CHUNK)
        lo, hi = max(0, s0 - n), min(a.size, s1 + n)
        c = np.concatenate([[0.0], np.cumsum(a[lo:hi], dtype=np.float64)])
        start = np.arange(s0, s1) - n // 2                       # each sample's 20 ms window, in the recording
        i0, i1 = np.clip(start, 0, a.size), np.clip(start + n, 0, a.size)
        d = a[s0:s1] - (c[i1 - lo] - c[i0 - lo]) / np.maximum(i1 - i0, 1)
        parts.append(fm.process(fir.process(mixer.process(d.astype(np.complex64)))))
    f = (np.concatenate(parts) if parts else np.zeros(0, np.float32)).astype(np.float64) + CENTRE_HZ
    # undo the filter's delay so times in the track are times in the recording
    shift = min(int(round((taps.size - 1) / 2 / dec)), f.size)
    f = np.concatenate([f[shift:], np.full(shift, CENTRE_HZ)])
    return f, rate


class _Track:
    def __init__(self, f, rate):
        self.f, self.rate = f, rate
        self.cum = np.concatenate([[0.0], np.cumsum(f)])
        self.cum2 = np.concatenate([[0.0], np.cumsum((f - CENTRE_HZ) ** 2)])

    def _avg(self, cum, values, t0_s, t1_s):
        n = self.f.size

        def c(t):
            p = np.clip(np.asarray(t, dtype=np.float64) * self.rate, 0, n)
            i = np.minimum(np.floor(p).astype(np.int64), n - 1)
            return cum[i] + (p - i) * values[i]
        t0, t1 = np.asarray(t0_s, np.float64), np.asarray(t1_s, np.float64)
        return (c(t1) - c(t0)) / np.maximum((t1 - t0) * self.rate, 1e-9)

    def mean(self, t0_s, t1_s):
        """Mean frequency between two times (seconds); arrays allowed; fractional edges."""
        return self._avg(self.cum, self.f, t0_s, t1_s)

    def spread(self, t0_s, t1_s):
        """Standard deviation of the frequency between two times: small for a steady tone, large for noise."""
        m = self.mean(t0_s, t1_s) - CENTRE_HZ
        m2 = self._avg(self.cum2, (self.f - CENTRE_HZ) ** 2, t0_s, t1_s)
        return np.sqrt(np.maximum(m2 - m * m, 0.0))


def find_vis(tr):
    """All VIS headers that check: a list of (start-bit time in seconds, mode). Everything is judged on mean
    frequencies over whole windows, which noise disturbs far less than single samples."""
    rate = tr.rate
    n = tr.f.size
    cand = []
    for i0 in range(0, n, 1 << 18):                          # in blocks, to keep memory small
        t = np.arange(i0, min(n, i0 + (1 << 18))) / rate
        leader = tr.mean(t - 0.150, t)                       # the last 150 ms of the second leader
        start = tr.mean(t + 0.003, t + 0.027)                # most of the start bit
        cand.append(i0 + np.flatnonzero((np.abs(leader - M.LEADER_HZ) < 60) & (np.abs(start - M.SYNC_HZ) < 60)))
    cand = np.concatenate(cand) if cand else np.zeros(0, np.int64)
    found = []
    last = -1.0
    for i in cand:
        if i / rate < last + 1.0:
            continue
        # place the start bit: where the 1 ms mean first falls below half way from 1900 to 1200 Hz
        ts = (i + np.arange(-int(0.010 * rate), int(0.010 * rate))) / rate
        sm = tr.mean(ts - 0.0005, ts + 0.0005)
        below = np.flatnonzero(sm < (M.LEADER_HZ + M.SYNC_HZ) / 2)
        if below.size == 0:
            continue
        t0 = ts[below[0]]
        centres = t0 + (np.arange(1, 10) + 0.5) * M.BIT_MS / 1000.0
        f_bits = tr.mean(centres - 0.010, centres + 0.010)
        if any(abs(abs(f - M.SYNC_HZ) - 100.0) > 60.0 for f in f_bits[:8]):
            continue                                          # each bit must be near 1100 or 1300 Hz
        bits = [1 if f < M.SYNC_HZ else 0 for f in f_bits[:8]]
        stop = tr.mean(t0 + 9 * 0.030 + 0.005, t0 + 10 * 0.030 - 0.005)
        if sum(bits) % 2 != 0 or abs(stop - M.SYNC_HZ) > 60:  # even parity; the stop bit at 1200 Hz
            continue
        code = sum(bit << k for k, bit in enumerate(bits[:7]))
        if code in M.MODES:
            found.append((float(t0), M.MODES[code]))
            last = t0
    return found


def _sync_end_score(tr, t, mode, porch_ms, steady=False):
    """The rise in frequency across t (1 ms after minus 1 ms before): about 300 Hz exactly at the end of a sync,
    counted only where the sync before is near 1200 Hz and the porch after near 1500 Hz. A short window on each
    side keeps the peak on the edge itself (a longer one would reach into the picture and pull it late)."""
    sync = tr.mean(t - mode.sync_ms / 1000.0, t)
    porch = tr.mean(t, t + porch_ms / 1000.0)
    ok = (np.abs(sync - M.SYNC_HZ) < 100) & (np.abs(porch - M.BLACK_HZ) < 150)
    if steady:
        # before the lock, also a steady tone: the frequency's spread inside a real sync was at most 980 Hz (median
        # 450) at the heaviest noise that still decodes, and never under 1102 Hz in noise alone (Dec 7, 2026)
        ok &= tr.spread(t - mode.sync_ms / 1000.0 + 0.0005, t - 0.0005) < SYNC_SPREAD_HZ
    step = tr.mean(t, t + 0.001) - tr.mean(t - 0.001, t)
    return np.where(ok, step, -np.inf)


def find_syncs(tr, mode, picture_start_s):
    """Fitted sync-end times for every repeat: (a, b, number found, repeats received), sync end k at a + b k; or None
    when the picture cannot be placed with confidence.

    Until three syncs are found the transmitter's clock is not known, so the window searched grows with the time since
    the last sync found (by MAX_CLOCK of it): a picture that starts in noise, or a clock that runs fast or slow, is
    still caught. Once locked, each sync is looked for within SYNC_SEARCH_MS of the line fitted through the last 40.
    At the end a straight line is fitted through all of them, outliers dropped and refitted."""
    period = mode.period_ms / 1000.0
    porch_ms = mode.segments[0][1]
    nrep = M.repeats(mode)
    step = 1.0 / tr.rate
    found_k, found_t = [], []
    a, b = picture_start_s + mode.sync_ms / 1000.0, period          # nominal: sync end of repeat k = a + b k
    ref_t = picture_start_s                                          # the last time known for sure
    end_of_audio = tr.f.size / tr.rate
    for k in range(nrep):
        pred = a + b * k
        if len(found_k) >= 3:
            half = SYNC_SEARCH_MS / 1000.0
        else:
            half = min(SYNC_SEARCH_MS / 1000.0 + MAX_CLOCK * (pred - ref_t), 0.45 * period)
        if pred + half + (porch_ms + 1.0) / 1000.0 > end_of_audio:   # the search would run off the end
            break
        ts = pred + np.arange(-half, half + step / 2, step)
        s = _sync_end_score(tr, ts, mode, porch_ms, steady=len(found_k) < 3)
        j = int(np.argmax(s))
        if s[j] <= 150.0:                                   # no clear step from the sync up to the porch
            continue
        found_k.append(k)
        found_t.append(ts[j])
        ref_t = ts[j]
        if len(found_k) >= 3:                              # follow a clock that runs fast or slow
            kk, tt = np.array(found_k[-40:], float), np.array(found_t[-40:])
            b, a = np.polyfit(kk, tt, 1)
        elif len(found_k) == 2:
            b2 = (found_t[1] - found_t[0]) / (found_k[1] - found_k[0])
            if abs(b2 / period - 1) <= MAX_CLOCK:
                b = b2
            a = found_t[-1] - b * found_k[-1]
        else:
            a = found_t[0] - b * found_k[0]
    if len(found_k) < 3:
        return None
    kk, tt = np.array(found_k, float), np.array(found_t)
    for _ in range(4):                                      # fit, drop outliers, fit again
        b, a = np.polyfit(kk, tt, 1)
        keep = np.abs(tt - (a + b * kk)) < 0.002
        if keep.all():
            break
        if keep.sum() < 3:
            return None
        kk, tt = kk[keep], tt[keep]
    b, a = np.polyfit(kk, tt, 1)
    if abs(b / period - 1) > MAX_CLOCK:
        return None
    # repeat k runs from its sync start, a + b k - sync, for one period (both scaled by the clock ratio)
    sync_s = mode.sync_ms / 1000.0 * (b / period)
    received = 0
    while received < nrep and a + b * (received + 1) - sync_s <= end_of_audio + 0.0002:   # within 5 samples
        received += 1
    if kk.size < max(3, MIN_SHARE * received):            # too few lines placed by their own sync to trust
        return None
    return a, b, int(kk.size), received


def decode(audio, fs):
    """Every picture in a recording."""
    f, rate = frequency_track(audio, fs)
    tr = _Track(f, rate)
    out = []
    for t0, mode in find_vis(tr):
        pic_start = t0 + 10 * M.BIT_MS / 1000.0              # start bit, 7 bits, parity, stop bit
        try:
            fit = find_syncs(tr, mode, pic_start)
        except (ValueError, np.linalg.LinAlgError):         # never let one bad picture lose the others
            fit = None
        if fit is None:
            continue
        a, b, nfound, received = fit
        picture = _pixels(tr, mode, t0, a, b, nfound, received)
        if picture is not None:
            out.append(picture)
    return out


def _scan(tr, start_s, length_s, width):
    """Pixel values 0..255 of scans starting at start_s (array, seconds), each length_s long."""
    edges = start_s[:, None] + np.arange(width + 1)[None, :] * (length_s / width)
    f = tr.mean(edges[:, :-1], edges[:, 1:])
    return np.clip((f - M.BLACK_HZ) / M.HZ_PER_STEP, 0, 255)


def _pixels(tr, mode, t0, a, b, nfound, received):
    ratio = b / (mode.period_ms / 1000.0)
    off = M.offsets(mode)
    k = np.arange(received)
    sync_start = a + b * k - mode.sync_ms / 1000.0 * ratio
    w, h = mode.width, mode.height

    def seg(kind):
        t, ms = off[kind]
        return sync_start + t / 1000.0 * ratio, ms / 1000.0 * ratio

    y = np.zeros((h, w))
    ry = np.full((h, w), 128.0)
    by = np.full((h, w), 128.0)
    notes = []
    if mode is M.PD120:
        for kind, rows in (('Y0', 0), ('Y1', 1)):
            s, L = seg(kind)
            y[rows:2 * received:2] = _scan(tr, s, L, w)
        s, L = seg('RY')
        cr = _scan(tr, s, L, w)
        s, L = seg('BY')
        cb = _scan(tr, s, L, w)
        ry[0:2 * received:2], ry[1:2 * received:2] = cr, cr
        by[0:2 * received:2], by[1:2 * received:2] = cb, cb
    else:                                                   # Robot 36
        s, L = seg('Y')
        y[:received] = _scan(tr, s, L, w)
        s, L = seg('C')
        c = _scan(tr, s, L, w)
        s, L = seg('sep')
        sep = tr.mean(s, s + L)
        # 1500 Hz separator: R-Y (even lines); 2300 Hz: B-Y (odd lines). A clear separator decides; one lost in
        # noise leaves the line to the alternation. Clear means near one of the tones and steady: the frequency's
        # spread inside it was at most 495 Hz for a real separator, even where the header barely decodes, and at
        # least 997 Hz on lines of noise alone (measured Dec 7, 2026).
        expected = (k % 2 == 0)
        spread = tr.spread(s + 0.0005, s + L - 0.0005)
        near = (np.abs(sep - M.BLACK_HZ) < 200) | (np.abs(sep - M.WHITE_HZ) < 200)
        clear = near & (spread < 700.0)
        is_ry = np.where(clear, sep < (M.BLACK_HZ + M.WHITE_HZ) / 2, expected)
        if clear.sum() >= 10 and np.mean(is_ry[clear] != expected[clear]) > 0.5:
            return None                                     # most lines placed one out: the picture is not trusted
        if np.any(is_ry != expected):
            notes.append(f'{int(np.sum(is_ry != expected))} lines with the unexpected separator')
        for line in range(received):
            pair = slice(line - line % 2, line - line % 2 + 2)
            (ry if is_ry[line] else by)[pair] = c[line]
    r, g, bl = M.to_rgb(y, ry, by)
    rgb = np.stack([r, g, bl], axis=2)
    if received < M.repeats(mode):
        notes.append(f'the recording ends after {received} of {M.repeats(mode)} lines')
    return Picture(mode, rgb, float(t0), int(received), int(nfound), float(ratio), notes)
