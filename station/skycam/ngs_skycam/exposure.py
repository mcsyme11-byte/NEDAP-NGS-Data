# NEDAP Ground Station (NGS) · station/skycam/ngs_skycam/exposure.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Choosing each exposure from the last picture's own brightness, and day or night from the exposure it needs.

The brightness measured is the median level (0-255) of the sky inside the mask, so stars, the Moon or a lit window
below the mask do not pull it. The next exposure x gain is the last one x target / measured, limited to 4x up or
down per frame (a cloud passing is followed, a flash is not chased), with exposure tried first and gain added only
once the exposure is at its longest (gain adds noise).

Day or night (decided Dec 7, 2026: set from the image's own brightness, not a clock): night once the exposure needed
reaches NIGHT_AT_S, day again only once it falls under DAY_AT_S, so twilight does not flicker between the two. Night
aims darker (TARGET_NIGHT) to keep the sky black and the stars sharp.
"""
from dataclasses import dataclass

TARGET_DAY = 110.0
TARGET_NIGHT = 40.0
NIGHT_AT_S = 0.5
DAY_AT_S = 0.1
MAX_STEP = 4.0


@dataclass
class Limits:
    min_s: float = 0.0001          # 100 microseconds (to confirm: the HQ camera's shortest in bright sun)
    max_s: float = 15.0            # the longest night exposure: longer smears meteors and drops more of them
    min_gain: float = 1.0
    max_gain: float = 16.0         # the HQ camera's analogue gain reaches about 22 (to confirm at the bench)

    def check(self):
        if not (0 < self.min_s < DAY_AT_S < NIGHT_AT_S < self.max_s <= 600 and 1 <= self.min_gain <= self.max_gain):
            raise ValueError('exposure limits: need min_s < 0.1 < 0.5 < max_s <= 600 s and 1 <= min_gain <= max_gain')


class AutoExposure:
    def __init__(self, limits=None, exposure_s=0.01, gain=1.0, night=False):
        self.lim = limits or Limits()
        self.lim.check()
        self.exposure_s = min(max(exposure_s, self.lim.min_s), self.lim.max_s)
        self.gain = min(max(gain, self.lim.min_gain), self.lim.max_gain)
        self.night = night

    @property
    def target(self):
        return TARGET_NIGHT if self.night else TARGET_DAY

    def update(self, level, exposure_s=None, gain=None):
        """After a picture of median sky level `level` (0-255), taken at the given exposure and gain (the camera's
        own report; default the last asked for), sets the next exposure_s, gain and night."""
        e = exposure_s if exposure_s else self.exposure_s
        g = gain if gain else self.gain
        level = max(float(level), 0.5)                          # black: treat as half a level, so it can step up
        if level >= 254.5:                                      # white: the true level is unknown, step down fully
            factor = 1 / MAX_STEP
        else:
            factor = min(max(self.target / level, 1 / MAX_STEP), MAX_STEP)
        want = e * g * factor
        # the night decision is from the exposure the sky needs at gain 1, against the night target
        needed = want * (TARGET_NIGHT / self.target if not self.night else 1.0)
        if not self.night and needed >= NIGHT_AT_S:
            self.night = True
            want *= TARGET_NIGHT / TARGET_DAY
        elif self.night and needed < DAY_AT_S:
            self.night = False
            want *= TARGET_DAY / TARGET_NIGHT
        self.exposure_s = min(max(want / self.lim.min_gain, self.lim.min_s), self.lim.max_s)
        self.gain = min(max(want / self.exposure_s, self.lim.min_gain), self.lim.max_gain)
        return self.exposure_s, self.gain, self.night
