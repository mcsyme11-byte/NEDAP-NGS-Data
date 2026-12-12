# NEDAP Ground Station (NGS) · station/skycam/ngs_skycam/meteors.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Finding meteors in the night's frames: a new straight streak seen in one frame only.

For each night frame (the north-up web copy, grey):
  1. The change: this frame minus the last, brightening only. Pixels more than THRESHOLD levels above the change's own
     noise (median + 6 x the median absolute deviation, at least 12 levels) are kept; single pixels (a star
     twinkling, a hot pixel) are removed with a 2x2 opening.
  2. Streaks: each connected group of at least MIN_AREA pixels, with its length and width from its spread along and
     across its main axis; a streak is at least MIN_LENGTH long and LONG_RATIO times longer than it is wide.
  3. Whole-frame changes (cloud, the Moon rising, a car's lights below, a flash) are skipped: a frame whose sky
     brightened by MAX_SHIFT levels or more overall (the change's median), where more than MAX_CHANGED of the sky
     changed, or with more than MAX_GROUPS groups, finds nothing. Pieces of one streak (a bright star it crosses
     breaks it) are joined: streaks on one line with ends within JOIN_PX are one.
  4. A meteor lasts well under a second, so it is in one frame only. A satellite or an aircraft crosses the sky over
     many frames, so its streak continues, on the same line, in the frame before or after. A streak is a meteor only if
     no streak on its line (within ALIGN_DEG of its direction and ALIGN_PX of its line) is in the frame before or the
     frame after; it is therefore decided one frame late, and dropped if the frame after changed as a whole.
"""
import math
from dataclasses import dataclass

import cv2
import numpy as np

MIN_THRESHOLD = 12
MIN_AREA = 12
MIN_LENGTH = 18
LONG_RATIO = 4.0
MAX_SHIFT = 6.0
MAX_CHANGED = 0.02
JOIN_PX = 30.0
MAX_GROUPS = 60
ALIGN_DEG = 12.0
ALIGN_PX = 15.0


@dataclass
class Streak:
    x: float              # centre
    y: float
    angle: float          # direction, degrees, 0 to 180
    length: float
    width: float
    peak: int

    def on_line_of(self, other):
        d = abs(self.angle - other.angle) % 180
        if min(d, 180 - d) > ALIGN_DEG:
            return False
        a = math.radians(other.angle)
        # the distance of this streak's centre from the other's line
        dist = abs(-(self.x - other.x) * math.sin(a) + (self.y - other.y) * math.cos(a))
        return dist <= ALIGN_PX


def streaks(prev, cur, mask):
    """The streaks new in `cur` (grey uint8) since `prev`; None if the whole frame changed."""
    diff = cv2.subtract(cur, prev)
    diff = cv2.bitwise_and(diff, mask)
    sky = diff[mask > 0]
    med = float(np.median(sky))
    if med >= MAX_SHIFT:
        return None
    mad = float(np.median(np.abs(sky.astype(np.float32) - med)))
    thr = max(med + 6 * 1.4826 * mad, MIN_THRESHOLD)
    _, hot = cv2.threshold(diff, thr, 255, cv2.THRESH_BINARY)
    hot = cv2.morphologyEx(hot, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    if cv2.countNonZero(hot) > MAX_CHANGED * cv2.countNonZero(mask):
        return None
    n, labels, stats, _ = cv2.connectedComponentsWithStats(hot, connectivity=8)
    if n - 1 > MAX_GROUPS:
        return None
    out = []
    for i in range(1, n):
        if stats[i, cv2.CC_STAT_AREA] < MIN_AREA:
            continue
        ys, xs = np.nonzero(labels == i)
        x0, y0 = xs.mean(), ys.mean()
        cov = np.cov(np.vstack([xs - x0, ys - y0]))
        vals, vecs = np.linalg.eigh(cov)
        length = 4 * math.sqrt(max(vals[1], 0)) + 1
        width = 4 * math.sqrt(max(vals[0], 0)) + 1
        if length < MIN_LENGTH or length < LONG_RATIO * width:
            continue
        angle = math.degrees(math.atan2(vecs[1, 1], vecs[0, 1])) % 180
        out.append((Streak(float(x0), float(y0), angle, length, width, int(diff[ys, xs].max())), xs, ys))
    return _join(out)


def _ends(s):
    a = math.radians(s.angle)
    dx, dy = math.cos(a) * s.length / 2, math.sin(a) * s.length / 2
    return (s.x - dx, s.y - dy), (s.x + dx, s.y + dy)


def _join(found):
    """Joins pieces of one streak: on one line, with ends within JOIN_PX."""
    groups = [[f] for f in found]
    merged = True
    while merged:
        merged = False
        for i in range(len(groups)):
            for j in range(i + 1, len(groups)):
                a, b = _combine(groups[i]), _combine(groups[j])
                gap = min(math.dist(p, q) for p in _ends(a) for q in _ends(b))
                if (a.on_line_of(b) or b.on_line_of(a)) and gap <= JOIN_PX:
                    groups[i] += groups.pop(j)
                    merged = True
                    break
            if merged:
                break
    return [_combine(g) for g in groups]


def _combine(group):
    if len(group) == 1:
        return group[0][0]
    xs = np.concatenate([g[1] for g in group])
    ys = np.concatenate([g[2] for g in group])
    x0, y0 = xs.mean(), ys.mean()
    vals, vecs = np.linalg.eigh(np.cov(np.vstack([xs - x0, ys - y0])))
    return Streak(float(x0), float(y0), math.degrees(math.atan2(vecs[1, 1], vecs[0, 1])) % 180,
                  4 * math.sqrt(max(vals[1], 0)) + 1, 4 * math.sqrt(max(vals[0], 0)) + 1, max(g[0].peak for g in group))


class Finder:
    """Frames in, meteors out (one frame late). Each meteor: (the frame's key, the streak)."""

    def __init__(self, mask):
        self.mask = mask
        self.prev = None          # the last frame (grey)
        self.before = []          # the streaks of the frame before the waiting one
        self.waiting = None       # (key, streaks) of the last frame, until the next frame is seen

    def add(self, key, grey):
        found = []
        new = streaks(self.prev, grey, self.mask) if self.prev is not None else []
        if self.waiting is not None:
            wkey, wstreaks = self.waiting
            after = new or []
            if wstreaks and new is not None:              # after a whole-frame change it cannot be decided: dropped
                for s in wstreaks:
                    if not any(s.on_line_of(o) or o.on_line_of(s) for o in self.before + after):
                        found.append((wkey, s))
            self.before = wstreaks or []
        self.waiting = (key, new)
        self.prev = grey
        return found

    def gap(self):
        """The frames stopped (day, a restart): the waiting frame is dropped rather than decided without its next."""
        self.prev, self.before, self.waiting = None, [], None
