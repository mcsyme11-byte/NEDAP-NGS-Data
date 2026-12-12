# NEDAP Ground Station (NGS) · station/skyq/ngs_skyq/reader.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""When a reading counts, and how an hour's readings become one value.

Each reading is taken at the sensor's most sensitive setting (600 ms, 9876x) and kept only:
  - at night: the Sun more than 18 degrees below the horizon (astronomical night), from the station's position in its
    private settings; without a position, only readings under NO_POSITION_MAX_LUX are kept;
  - not saturated: either channel at its maximum count means twilight, the Moon or bright cloud: skipped.
A kept reading under the limit (brightness.LIMIT_COUNTS) is "darker than" the limit, not a number.

The hour's value is the median of its kept readings, those under the limit counted at the limit (so they pull the
median the right way instead of being left out); a median at the limit makes the hour "darker than" the limit. Its time is the UTC date and hour only (as for every published time, docs/PRIVACY.md). Whether the Moon was
up is kept beside each reading on the station, and in the hour as a flag.
"""
import statistics
from dataclasses import dataclass, field

from . import brightness as B

NIGHT_SUN_ALT = -18.0
NO_POSITION_MAX_LUX = 1.0
MIN_READINGS = 3                 # an hour with fewer kept readings gives no value


@dataclass
class Reading:
    time: object                 # datetime, UTC
    ch0: int
    ch1: int
    gain: int
    time_ms: int
    sun_alt: object = None       # degrees, or None without a position
    moon_alt: object = None
    status: str = ''             # kept, darker, day, saturated, bright
    mag: object = None
    lux: float = 0.0


def judge(r, max_count):
    """Sets r.status, r.lux and r.mag (the rules above)."""
    r.lux = B.lux(r.ch0, r.ch1, r.gain, r.time_ms)
    if r.ch0 >= max_count or r.ch1 >= max_count:
        r.status = 'saturated'
    elif r.sun_alt is not None and r.sun_alt > NIGHT_SUN_ALT:
        r.status = 'day'
    elif r.sun_alt is None and r.lux > NO_POSITION_MAX_LUX:
        r.status = 'bright'
    elif B.net_counts(r.ch0, r.ch1) < B.LIMIT_COUNTS:
        r.status = 'darker'
    else:
        r.status = 'kept'
        r.mag = B.magnitude(r.lux)
    return r


@dataclass
class Hour:
    hour: str                    # 2026-12-20T03
    value: object = None         # mag/arcsec2 (rounded to 0.1), or None
    darker_than: object = None   # the limit, when the hour was darker than it
    readings: int = 0
    moon_up: bool = False
    skipped: dict = field(default_factory=dict)


def hours(readings, limit=None):
    """One Hour for each UTC hour that has readings, in time order."""
    limit = B.limit_magnitude() if limit is None else limit
    by = {}
    for r in readings:
        by.setdefault(r.time.strftime('%Y-%m-%dT%H'), []).append(r)
    out = []
    for h in sorted(by):
        rs = by[h]
        good = [r for r in rs if r.status in ('kept', 'darker')]
        skipped = {}
        for r in rs:
            if r.status not in ('kept', 'darker'):
                skipped[r.status] = skipped.get(r.status, 0) + 1
        hr = Hour(h, readings=len(good), skipped=skipped,
                  moon_up=any(r.moon_alt is not None and r.moon_alt > 0 for r in good))
        if len(good) >= MIN_READINGS:
            med = statistics.median([limit if r.status == 'darker' else min(r.mag, limit) for r in good])
            if med >= limit:
                hr.darker_than = round(limit, 1)
            else:
                hr.value = round(med, 1)
        out.append(hr)
    return out
