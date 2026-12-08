# NEDAP Ground Station (NGS) · station/aprs/ngs_aprs/afsk.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The Bell 202 AFSK demodulator (1200 bit/s, 1200 and 2200 Hz), written for NGS.

Method:
1. Each tone is measured continuously: the audio is shifted so that tone sits at 0 Hz, low-pass filtered (which
   keeps only that tone) and thinned to about 9,600 samples a second; its amplitude is how loud the tone is.
2. Several "slicers" decide, at each sample, which tone is louder, each with the space tone weighted differently
   (0.5 to 2). Radios make one tone louder than the other ("twist"); one slicer is always close to right. Every
   slicer that finds a frame counts it once.
3. A clock-recovery loop per slicer: a phase that runs at 1200 cycles a second, nudged toward each tone change,
   samples the tone in the middle of each bit.
4. NRZI: a bit is 1 when the tone did not change since the last bit, 0 when it did. The bits go to the AX.25
   deframer, which keeps only frames whose check sequence is right and whose address field is valid.

Everything keeps its state between blocks of audio, so a frame across a block boundary is not lost.
"""
import os
import sys
from dataclasses import dataclass

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'common'))
from ngs_common import dsp  # noqa: E402

from . import ax25  # noqa: E402

BAUD = 1200.0
MARK, SPACE = 1200.0, 2200.0
GAINS = (0.5, 0.71, 1.0, 1.41, 2.0)          # weight of the space tone, one slicer each
WORK_RATE = 9600.0                           # about 8 samples a bit
PLL_GAIN = 0.3                               # how far each tone change pulls the clock toward it
# The slicers' copies of one frame end within 0.1 ms of each other (measured Dec 7, 2026); the shortest frame lasts
# 0.12 s, so two real transmissions of the same frame can never end within 50 ms of each other.
REPEAT_S = 0.05                              # the same frame ending within this time counts once


@dataclass(frozen=True)
class Decoded:
    time_s: float                            # when its closing flag ended, seconds from the start of the audio
    raw: bytes                               # the frame without its FCS
    frame: ax25.Frame


class _Slicer:
    def __init__(self, gain, spb):
        self.gain = gain
        self.step = 1.0 / spb
        self.phase = 0.0
        self.prev_sign = False
        self.prev_level = 0
        self.deframer = ax25.Deframer()


class Demodulator:
    def __init__(self, fs):
        if fs < 2 * SPACE + 1000:
            raise ValueError('the audio sample rate must be at least about 5.4 kHz')
        self.fs = float(fs)
        self.dec = max(1, int(round(self.fs / WORK_RATE)))
        self.fw = self.fs / self.dec                                  # the working rate
        taps = dsp.lowpass_taps(600.0, self.fs, 2 * int(self.fs / BAUD) + 1)   # passes one tone, not the other
        self.mix = {t: dsp.Mixer(-t, self.fs) for t in (MARK, SPACE)}
        self.filt = {t: dsp.FirDecimator(taps, self.dec) for t in (MARK, SPACE)}
        self.slicers = [_Slicer(g, self.fw / BAUD) for g in GAINS]
        self.n = 0                                                    # working-rate samples so far
        self.recent = {}                                              # raw frame -> time last reported
        self.stats = {'frames': 0, 'duplicates': 0, 'invalid_address': 0}

    def process(self, audio):
        x = np.asarray(audio, dtype=np.float32).astype(np.complex64)
        m = np.abs(self.filt[MARK].process(self.mix[MARK].process(x)))
        s = np.abs(self.filt[SPACE].process(self.mix[SPACE].process(x)))
        out = []
        for sl in self.slicers:
            out += self._run(sl, (m > sl.gain * s).tolist())
        self.n += m.size
        out.sort(key=lambda d: d.time_s)
        return self._dedupe(out)

    def _run(self, sl, mark):
        found = []
        phase, step, prev_sign, prev_level = sl.phase, sl.step, sl.prev_sign, sl.prev_level
        push = sl.deframer.push
        for i, sign in enumerate(mark):
            if sign != prev_sign:                       # a tone change: it should fall half way between samplings
                phase -= PLL_GAIN * (phase - 0.5)
                prev_sign = sign
            phase += step
            if phase >= 1.0:                            # the middle of a bit
                phase -= 1.0
                level = 1 if sign else 0
                raw = push(1 if level == prev_level else 0)
                prev_level = level
                if raw is not None:
                    found.append(((self.n + i) / self.fw, raw))
        sl.phase, sl.prev_sign, sl.prev_level = phase, prev_sign, prev_level
        out = []
        for t, raw in found:
            try:
                out.append(Decoded(t, raw, ax25.parse(raw)))
            except ValueError:
                self.stats['invalid_address'] += 1
        return out

    def _dedupe(self, decoded):
        out = []
        for d in decoded:
            last = self.recent.get(d.raw)
            if last is not None and d.time_s - last <= REPEAT_S:
                self.stats['duplicates'] += 1
                continue
            self.recent[d.raw] = d.time_s
            out.append(d)
            self.stats['frames'] += 1
        if len(self.recent) > 1000:
            now = self.n / self.fw
            self.recent = {r: t for r, t in self.recent.items() if now - t <= REPEAT_S}
        return out
