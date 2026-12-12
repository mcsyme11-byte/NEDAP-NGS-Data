# NEDAP Ground Station (NGS) · station/skycam/ngs_skycam/geometry.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Where the sky is in the camera's picture, and the 20 degree horizon mask.

The 1.55 mm fisheye on the HQ camera is taken as equidistant (to confirm at the bench build from star positions): the
distance from the zenith in the picture grows evenly with the angle from the zenith,
    r = r90 x (90 - altitude) / 90,
so the horizon is a circle of radius r90 around the zenith at (cx, cy). Looking up at the sky, east is on the left
when north is at the top. `north_deg` is the angle from the picture's top to north, clockwise, in the raw frame.

The web copy is turned so north is up, cut to the horizon circle and scaled to `size` pixels square. Everything below
the mask altitude (20 degrees: the house, trees, neighbours' windows) is black in every published picture.
"""
import math
from dataclasses import dataclass

import cv2
import numpy as np

MASK_ALT = 20.0


@dataclass
class Lens:
    cx: float
    cy: float
    r90: float
    north_deg: float = 0.0
    mask_alt: float = MASK_ALT

    def check(self, width, height):
        if not (0 < self.cx < width and 0 < self.cy < height and 10 < self.r90 < 2 * max(width, height)):
            raise ValueError('the lens settings (cx, cy, r90) do not fit the frame')
        if not MASK_ALT <= self.mask_alt < 90:
            raise ValueError(f'mask_alt must be {MASK_ALT:g} degrees or more (the horizon mask is never lowered)')

    def pixel(self, alt, az):
        """Raw-frame (x, y) of a direction (degrees; azimuth from north through east). Looking up, azimuth runs
        anticlockwise in the picture, so its angle clockwise from the top is north_deg - az."""
        r = self.r90 * (90 - alt) / 90
        t = math.radians(self.north_deg - az)
        return self.cx + r * math.sin(t), self.cy - r * math.cos(t)


def default_lens(width, height):
    """A starting guess before the bench: the frame's centre, the horizon just inside the shorter side."""
    return Lens(width / 2, height / 2, 0.48 * min(width, height))


class WebView:
    """Turns raw frames into the masked, north-up web copy (one warp, one mask, both made once)."""

    def __init__(self, lens, width, height, size=1080):
        lens.check(width, height)
        self.lens, self.size = lens, size
        s = size / (2 * lens.r90)
        # rotate about the zenith by north_deg (north to the top), scale, move the zenith to the middle
        m = cv2.getRotationMatrix2D((lens.cx, lens.cy), lens.north_deg, s)
        m[0, 2] += size / 2 - lens.cx
        m[1, 2] += size / 2 - lens.cy
        self.matrix = m
        yy, xx = np.mgrid[0:size, 0:size]
        r = np.hypot(xx + 0.5 - size / 2, yy + 0.5 - size / 2)
        alt = 90 - 90 * r / (size / 2)
        self.mask = (alt >= lens.mask_alt).astype(np.uint8) * 255
        self.mask3 = cv2.merge([self.mask] * 3)

    def __call__(self, frame):
        out = cv2.warpAffine(frame, self.matrix, (self.size, self.size), flags=cv2.INTER_AREA,
                             borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        return cv2.bitwise_and(out, self.mask3 if out.ndim == 3 else self.mask)

    def web_pixel(self, alt, az):
        """(x, y) in the web copy of a direction: north up, east left."""
        r = (self.size / 2) * (90 - alt) / 90
        a = math.radians(az)
        return self.size / 2 - r * math.sin(a), self.size / 2 - r * math.cos(a)

    def meridian(self):
        """The web copy's north-south line through the zenith, inside the mask: (x, y_top, y_bottom)."""
        r = (self.size / 2) * (90 - self.lens.mask_alt) / 90
        c = self.size // 2
        return c, int(round(self.size / 2 - r)), int(round(self.size / 2 + r))
