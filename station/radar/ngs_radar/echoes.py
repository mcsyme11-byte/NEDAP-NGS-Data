# NEDAP Ground Station (NGS) · station/radar/ngs_radar/echoes.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Meteor echoes from a distant FM station's channel (station/DESIGN.md, "Meteor radar").

A meteor's ionised trail reflects the station's signal for a moment: the channel, normally empty at the receiver,
rises above the noise for a fraction of a second to a few seconds. The program is never demodulated, recorded or
kept: only power spectra of the band are computed, and only counts and power pictures leave the logger.

The steps:
  1. Spectra: FFTs of NFFT samples (Hann window), AVERAGE of them averaged into one frame (at 250 kS/s with 4096 and
     3: a frame every 49 ms).
  2. The channel's power (the bins between channel offsets lo and hi, relative to the tuned frequency) against the
     noise (the median bin power of the reference bands, empty parts of the span): snr = channel / noise, in dB per
     bin. A noise burst or a change of gain raises both, so it cancels out.
  3. The baseline: the median snr of the last BASELINE_S seconds of quiet frames (frames inside an echo are left
     out, so a long echo does not lift it); the rise = snr - baseline.
  4. An echo starts when the rise reaches START_DB and ends when it falls below END_DB; it counts if it lasted at
     least MIN_S. When it reaches LONG_S, it is closed as "long" (an aircraft, tropospheric lift or a new local
     signal), counted apart and not as a meteor. (Aircraft are told apart by length alone: their drifting Doppler
     shift, tens of hertz, cannot be seen under the station's own FM swing of up to 75 kHz. LONG_S is set from the
     first nights' hand-marked echoes; most meteor echoes last under a second, a bright one a few seconds.) Then, from then until the rise falls below END_DB the frames go into the
     baseline, so a signal that stays for good becomes the new baseline instead of blocking the logger.
Each echo: its start (from the sample count, so the clock never drifts), duration, peak rise; and the frames around
the strongest echoes are kept as power pictures (spectrograms) with axes relative to the channel only.
"""
import math
from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np

NFFT = 4096
AVERAGE = 3
START_DB = 6.0
END_DB = 3.0
MIN_S = 0.08
LONG_S = 10.0
BASELINE_S = 60.0
PICTURE_BEFORE_S, PICTURE_AFTER_S = 1.0, 1.5
PICTURE_BINS = 256


@dataclass
class Echo:
    start: object                 # datetime (UTC)
    duration_s: float
    peak_db: float                # the peak rise above the baseline
    kind: str                     # meteor or long
    picture: object = None        # (frames x bins) power in dB, relative to the noise, or None

    @property
    def hour(self):
        return self.start.strftime('%Y-%m-%dT%H')


@dataclass
class Settings:
    fs: float
    channel: tuple                # (lo, hi) Hz relative to the tuned frequency
    references: list              # [(lo, hi), ...] Hz: empty parts of the span
    picture_span: tuple = None    # (lo, hi) Hz for the pictures (default: the channel widened by half)
    start_db: float = START_DB
    end_db: float = END_DB
    min_s: float = MIN_S
    long_s: float = LONG_S

    def check(self):
        if not 0 < self.end_db <= self.start_db <= 40:
            raise ValueError('the thresholds need 0 < end_db <= start_db <= 40')
        if not 0 < self.min_s < self.long_s <= 600:
            raise ValueError('the lengths need 0 < min_s < long_s <= 600 seconds')
        lo, hi = self.channel
        half = self.fs / 2
        bands = [self.channel] + list(self.references)
        if not self.references:
            raise ValueError('at least one reference band is needed')
        for a, b in bands:
            if not -half < a < b < half:
                raise ValueError(f'band ({a:g}, {b:g}) Hz is outside the span of +-{half:g} Hz')
        for a, b in self.references:
            if a < hi and b > lo:
                raise ValueError('a reference band overlaps the channel')


def _freqs(fs):
    return np.fft.fftshift(np.fft.fftfreq(NFFT, 1 / fs))


def picture_columns(settings):
    """(the bins used for the pictures as a mask, bins per column): the span, cut to a whole number of columns."""
    lo, hi = settings.channel
    span = settings.picture_span or (lo - (hi - lo) / 4, hi + (hi - lo) / 4)
    f = _freqs(settings.fs)
    mask = (f >= span[0]) & (f <= span[1])
    k = max(1, int(mask.sum()) // PICTURE_BINS)
    if mask.sum() > PICTURE_BINS:
        idx = np.flatnonzero(mask)[:k * PICTURE_BINS]
        mask = np.zeros(NFFT, bool)
        mask[idx] = True
    return mask, k


def picture_offsets(settings):
    """The pictures' frequency range, Hz relative to the middle of the channel (the only frequencies published)."""
    mask, _ = picture_columns(settings)
    f = _freqs(settings.fs)[mask]
    centre = sum(settings.channel) / 2
    step = settings.fs / NFFT
    return round(f[0] - step / 2 - centre), round(f[-1] + step / 2 - centre)


class Logger:
    """Samples in (any chunk size), echoes out."""

    def __init__(self, settings, start_time):
        settings.check()
        self.s = settings
        self.t0 = start_time
        self.fs = settings.fs
        self.window = np.hanning(NFFT).astype(np.float32)
        freqs = _freqs(self.fs)
        self.chan = (freqs >= settings.channel[0]) & (freqs <= settings.channel[1])
        self.refs = np.zeros(NFFT, bool)
        for a, b in settings.references:
            self.refs |= (freqs >= a) & (freqs <= b)
        self.pic, self.pic_k = picture_columns(settings)
        self.frame_s = NFFT * AVERAGE / self.fs
        self.buf = np.zeros(0, np.complex64)
        self.acc, self.nacc = np.zeros(NFFT, np.float64), 0
        self.frames = 0                                   # frames made so far
        self.quiet = []                                   # recent quiet snr values (the baseline)
        self.keep = int(round(BASELINE_S / self.frame_s))
        self.recent = []                                  # (frame index, picture row) for the pictures
        self.recent_n = int(math.ceil((PICTURE_BEFORE_S + settings.long_s + PICTURE_AFTER_S) / self.frame_s))
        self.cur = None                                   # the echo under way: [first frame, peak, last frame]
        self.lifted = False                               # after a long echo, until the rise falls again
        self.after = []                                   # finished echoes waiting for their picture's tail
        self.out = []
        self.samples = 0

    @property
    def seconds(self):
        """Signal processed, in seconds (for the time listened)."""
        return self.samples / self.fs

    def _time(self, frame):
        return self.t0 + timedelta(seconds=frame * self.frame_s)

    def _row(self, p, noise):
        row = 10 * np.log10(np.maximum(p[self.pic], 1e-30) / noise)
        if self.pic_k > 1:                                # down to PICTURE_BINS columns, by averaging
            row = row.reshape(-1, self.pic_k).mean(axis=1)
        return row.astype(np.float32)

    def _frame(self, p):
        idx = self.frames
        self.frames += 1
        noise = float(np.median(p[self.refs]))
        if not noise > 0:
            return
        snr = 10 * math.log10(max(float(np.mean(p[self.chan])), 1e-30) / noise)
        base = float(np.median(self.quiet)) if self.quiet else snr
        rise = snr - base
        self.recent.append((idx, self._row(p, noise)))
        if len(self.recent) > self.recent_n:
            del self.recent[0]
        if self.lifted:
            self.lifted = rise >= self.s.end_db
            self.quiet.append(snr)
            if len(self.quiet) > self.keep:
                del self.quiet[0]
        elif self.cur is None:
            if rise >= self.s.start_db and len(self.quiet) >= min(self.keep, 20):
                self.cur = [idx, rise, idx]
            else:
                self.quiet.append(snr)
                if len(self.quiet) > self.keep:
                    del self.quiet[0]
        else:
            if rise >= self.s.end_db:
                self.cur[1] = max(self.cur[1], rise)
                self.cur[2] = idx
                if (idx - self.cur[0] + 1) * self.frame_s >= self.s.long_s:
                    self._end()
                    self.lifted = True
            else:
                self._end()
        self._pictures(idx)

    def _end(self):
        first, peak, last = self.cur
        self.cur = None
        dur = (last - first + 1) * self.frame_s
        if dur < self.s.min_s:
            return
        e = Echo(self._time(first), round(dur, 3), round(peak, 1), 'long' if dur >= self.s.long_s else 'meteor')
        self.after.append((e, first, last))

    def _pictures(self, idx, final=False):
        tail = int(round(PICTURE_AFTER_S / self.frame_s))
        head = int(round(PICTURE_BEFORE_S / self.frame_s))
        still = []
        for e, first, last in self.after:
            if idx >= last + tail or final:
                if e.kind == 'meteor':
                    rows = [r for i, r in self.recent if first - head <= i <= last + tail]
                    e.picture = np.array(rows) if rows else None
                self.out.append(e)
            else:
                still.append((e, first, last))
        self.after = still

    def process(self, x):
        """Takes samples; returns the echoes finished so far (each once)."""
        x = np.asarray(x, np.complex64)
        self.samples += len(x)
        buf = np.concatenate([self.buf, x]) if len(self.buf) else x
        n = len(buf) // NFFT
        if n:
            blocks = buf[:n * NFFT].reshape(n, NFFT) * self.window
            spec = np.abs(np.fft.fftshift(np.fft.fft(blocks, axis=1), axes=1)) ** 2
            for row in spec:
                self.acc += row
                self.nacc += 1
                if self.nacc == AVERAGE:
                    self._frame(self.acc / AVERAGE)
                    self.acc[:] = 0
                    self.nacc = 0
        self.buf = buf[n * NFFT:].copy()
        out, self.out = self.out, []
        return out

    def flush(self):
        if self.cur is not None:
            self._end()
        self._pictures(self.frames, final=True)
        out, self.out = self.out, []
        return out


@dataclass
class Hour:
    hour: str
    meteors: int = 0
    long: int = 0
    listened_s: float = 0.0
    strongest: list = field(default_factory=list)


def hourly(echoes, listened):
    """Hours from echoes and {hour: seconds listened}; an hour heard for less than half of it is marked partial."""
    out = {h: Hour(h, listened_s=s) for h, s in listened.items()}
    for e in echoes:
        h = out.setdefault(e.hour, Hour(e.hour))
        if e.kind == 'meteor':
            h.meteors += 1
        else:
            h.long += 1
    return [out[h] for h in sorted(out)]
