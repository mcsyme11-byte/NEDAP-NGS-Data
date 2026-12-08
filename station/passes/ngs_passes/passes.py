# NEDAP Ground Station (NGS) · station/passes/ngs_passes/passes.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Finding passes: when a satellite rises above a minimum elevation, its highest point, and when it sets.

Method: the elevation is sampled every `step` seconds; each crossing of the minimum elevation is then found to
within 0.1 s by bisection, and the highest point by golden-section search. A pass whose highest point is barely
above the minimum and lasts less than one step can be missed; with the default 20 s step that only drops passes too
short and low to use. A pass already under way at the start (or not finished at the end) of the window is kept and
marked, with the window's edge as its rise (or set).
"""
import math
from dataclasses import dataclass
from datetime import timedelta

from . import frames

TOLERANCE_S = 0.1
GOLDEN = (math.sqrt(5.0) - 1.0) / 2.0


@dataclass(frozen=True)
class Pass:
    norad_id: int
    name: str
    rise: object              # datetime (UTC)
    culmination: object       # datetime of the highest point
    set: object
    max_elevation: float      # degrees
    rise_azimuth: float       # degrees
    set_azimuth: float
    starts_in_window: bool = True    # False: already above the minimum when the window opened
    ends_in_window: bool = True      # False: still above the minimum when the window closed

    @property
    def duration_s(self):
        return (self.set - self.rise).total_seconds()


def _elev(sat, station, t):
    return frames.look_at(sat, station, t).elevation


def _crossing(sat, station, t0, t1, min_el):
    """The time between t0 and t1 where the elevation crosses min_el (it is on opposite sides at the two ends)."""
    above0 = _elev(sat, station, t0) >= min_el
    while (t1 - t0).total_seconds() > TOLERANCE_S:
        mid = t0 + (t1 - t0) / 2
        if (_elev(sat, station, mid) >= min_el) == above0:
            t0 = mid
        else:
            t1 = mid
    return t0 + (t1 - t0) / 2


def _highest(sat, station, t0, t1):
    """The time of the highest elevation between t0 and t1 (one maximum inside a pass), by golden-section search."""
    a, b = 0.0, (t1 - t0).total_seconds()
    f = lambda s: _elev(sat, station, t0 + timedelta(seconds=s))   # noqa: E731
    c, d = b - GOLDEN * (b - a), a + GOLDEN * (b - a)
    fc, fd = f(c), f(d)
    while b - a > TOLERANCE_S:
        if fc > fd:
            b, d, fd = d, c, fc
            c = b - GOLDEN * (b - a)
            fc = f(c)
        else:
            a, c, fc = c, d, fd
            d = a + GOLDEN * (b - a)
            fd = f(d)
    return t0 + timedelta(seconds=(a + b) / 2)


def find_passes(sat, station, start, end, min_elevation=0.0, step_s=20.0):
    """All passes of an sgp4.Satellite above min_elevation (degrees) between two UTC datetimes, in time order."""
    if end <= start:
        return []
    step = timedelta(seconds=step_s)
    times = []
    t = start
    while t < end:
        times.append(t)
        t += step
    times.append(end)
    above = [_elev(sat, station, t) >= min_elevation for t in times]

    out = []
    i = 0
    while i < len(times):
        if not above[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(times) and above[j + 1]:
            j += 1
        starts = i > 0
        ends = j < len(times) - 1
        rise = _crossing(sat, station, times[i - 1], times[i], min_elevation) if starts else times[i]
        set_ = _crossing(sat, station, times[j], times[j + 1], min_elevation) if ends else times[j]
        top = _highest(sat, station, rise, set_) if set_ > rise else rise
        el_top = _elev(sat, station, top)
        for edge in (rise, set_):                     # a cut-off pass can peak at the window's edge
            e = _elev(sat, station, edge)
            if e > el_top:
                el_top, top = e, edge
        out.append(Pass(
            norad_id=sat.elements.norad_id, name=sat.elements.name,
            rise=rise, culmination=top, set=set_, max_elevation=el_top,
            rise_azimuth=frames.look_at(sat, station, rise).azimuth,
            set_azimuth=frames.look_at(sat, station, set_).azimuth,
            starts_in_window=starts, ends_in_window=ends))
        i = j + 1
    return out
