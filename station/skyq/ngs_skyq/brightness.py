# NEDAP Ground Station (NGS) · station/skyq/ngs_skyq/brightness.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""From the sensor's two channels to the sky's brightness in magnitudes per square arcsecond: an estimate, never a
calibrated reading (station/RESEARCH.md, "Sky-quality sensor", has the facts and their sources).

  lux     counts per lux = time (ms) x gain / 408;
          lux = max(CH0 - 1.64 CH1, 0.59 CH0 - 0.86 CH1) / counts per lux        (Adafruit's equation)
  sky     L = lux / pi (cd/m2: a sensor seeing the whole sky with a cosine response; to confirm on the station)
          m = -2.5 log10(L / 108,000)                                            (Unihedron's conversion)
  limit   a reading under LIMIT_COUNTS (twice the datasheet's dark count of 25) is "darker than" the brightness that
          many counts would mean: about 20.0 mag/arcsec2 at 600 ms and 9876x

Example: at 600 ms and 9876x, CH0 = 140 and CH1 = 20 give (140 - 32.8) / 14,524 = 0.00738 lux, L = 0.00235 cd/m2 and
m = 19.2.
"""
import math

DF = 408.0
COEF_B, COEF_C, COEF_D = 1.64, 0.59, 0.86
ZERO_POINT = 108000.0
DARK_COUNTS = 25
LIMIT_COUNTS = 2 * DARK_COUNTS


def counts_per_lux(gain, time_ms):
    return time_ms * gain / DF


def lux(ch0, ch1, gain, time_ms):
    cpl = counts_per_lux(gain, time_ms)
    return max(ch0 - COEF_B * ch1, COEF_C * ch0 - COEF_D * ch1, 0.0) / cpl


def magnitude(lux_value):
    """mag/arcsec2 from lux (None for no light at all)."""
    if lux_value <= 0:
        return None
    return -2.5 * math.log10((lux_value / math.pi) / ZERO_POINT)


def lux_for(mag):
    return math.pi * ZERO_POINT * 10 ** (-0.4 * mag)


def limit_magnitude(gain=9876, time_ms=600):
    """The darkest sky that can still be told apart from the sensor's own dark counts."""
    return magnitude(LIMIT_COUNTS / counts_per_lux(gain, time_ms))


def net_counts(ch0, ch1):
    """The counts the lux equation is made of (its larger term, in counts)."""
    return max(ch0 - COEF_B * ch1, COEF_C * ch0 - COEF_D * ch1, 0.0)
