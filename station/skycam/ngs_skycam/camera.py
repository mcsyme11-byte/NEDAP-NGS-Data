# NEDAP Ground Station (NGS) · station/skycam/ngs_skycam/camera.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The cameras the program can take pictures with: the HQ camera through Picamera2, or a made-up sky for tests.

Both give (frame, exposure_s, gain): an 8-bit BGR array (OpenCV's order), and the exposure and gain the camera
reports it really used.

The HQ camera (Picamera2, the Raspberry Pi's own library, a Debian package on the Pi): automatic exposure and white
balance off, the exposure and gain set by our own control, and the frame length stretched to fit long exposures.
A new exposure takes effect a few frames later, so pictures are taken until the camera's report matches what was
asked for (at most SETTLE frames). To confirm at the bench build: the colour gains, the settling, the longest exposure.
"""
import math

import numpy as np

SETTLE = 6


class CameraError(Exception):
    pass


class HQCamera:
    def __init__(self, width=2028, height=1520, colour_gains=(2.0, 1.6)):
        try:
            from picamera2 import Picamera2
        except ImportError as e:
            raise CameraError('Picamera2 is not installed (sudo apt install python3-picamera2)') from e
        self.cam = Picamera2()
        cfg = self.cam.create_still_configuration(main={'size': (width, height), 'format': 'RGB888'}, buffer_count=2)
        self.cam.configure(cfg)
        self.cam.set_controls({'AeEnable': False, 'AwbEnable': False, 'ColourGains': tuple(colour_gains)})
        self.cam.start()
        self.size = (width, height)
        self.asked = None

    def capture(self, exposure_s, gain):
        us = int(round(exposure_s * 1e6))
        if self.asked != (us, gain):
            self.cam.set_controls({'ExposureTime': us, 'AnalogueGain': float(gain),
                                   'FrameDurationLimits': (us + 20000, us + 20000)})
            self.asked = (us, gain)
        for _ in range(SETTLE):
            req = self.cam.capture_request()
            try:
                frame = req.make_array('main')          # RGB888 is laid out B, G, R: OpenCV's order
                md = req.get_metadata()
            finally:
                req.release()
            got_us, got_gain = md.get('ExposureTime', us), md.get('AnalogueGain', gain)
            if abs(got_us - us) <= max(0.05 * us, 100) and abs(got_gain - gain) <= 0.05 * gain + 0.01:
                break
        return frame, got_us / 1e6, float(got_gain)

    def close(self):
        self.cam.stop()
        self.cam.close()


class FakeSky:
    """A made-up camera looking up at a made-up sky, for tests.

    `sky(t)` gives the sky's brightness (levels per second at gain 1). Stars are fixed points turning about a pole
    once a sidereal day; a meteor or a satellite can be drawn into a frame. Noise: read noise plus shot noise.
    """

    def __init__(self, lens, width=640, height=480, sky=None, stars=80, seed=7, clock=None):
        self.lens, self.w, self.h = lens, width, height
        self.sky = sky or (lambda t: 2.0)
        self.rng = np.random.default_rng(seed)
        self.stars = [(self.rng.uniform(25, 90), self.rng.uniform(0, 360), self.rng.uniform(30, 400))
                      for _ in range(stars)]
        self.clock = clock                       # a function giving the current time (seconds), for the sky
        self.streaks = []                        # (frame number, (x0, y0), (x1, y1), level)
        self.frames = 0
        self.pole_alt = 51.5                     # the made-up sky's pole (the Greenwich test position's latitude)
        self.size = (width, height)

    def capture(self, exposure_s, gain):
        t = self.clock() if self.clock else self.frames * 60.0
        sig = self.sky(t) * exposure_s * gain
        img = np.full((self.h, self.w), sig, np.float32)
        turn = 360.0 * t / 86164.1
        for alt, az, flux in self.stars:
            a, z = _turn(alt, az, self.pole_alt, turn)
            if a < 0:
                continue
            x, y = self.lens.pixel(a, z)
            xi, yi = int(round(x)), int(round(y))
            if 1 <= xi < self.w - 1 and 1 <= yi < self.h - 1:
                v = flux * exposure_s * gain
                img[yi, xi] += v
                img[yi - 1:yi + 2, xi - 1:xi + 2] += v * 0.25
        for n, p0, p1, level in self.streaks:
            if n == self.frames:
                _line(img, p0, p1, level)
        img += self.rng.normal(0, 1.5, img.shape) + self.rng.normal(0, 1, img.shape) * np.sqrt(np.maximum(img, 0)) * 0.1
        self.frames += 1
        g = np.clip(img, 0, 255).astype(np.uint8)
        return np.dstack([g, g, g]), exposure_s, gain

    def close(self):
        pass


def _line(img, p0, p1, level):
    n = int(max(abs(p1[0] - p0[0]), abs(p1[1] - p0[1]))) + 1
    for i in range(n):
        x = int(round(p0[0] + (p1[0] - p0[0]) * i / max(n - 1, 1)))
        y = int(round(p0[1] + (p1[1] - p0[1]) * i / max(n - 1, 1)))
        if 0 <= y < img.shape[0] and 0 <= x < img.shape[1]:
            img[max(y - 1, 0):y + 2, max(x - 1, 0):x + 2] += level


def _turn(alt, az, pole_alt, deg):
    """A star's (alt, az) after the sky turns `deg` about the north celestial pole at altitude pole_alt (degrees):
    Rodrigues' rotation about the pole's direction, in (north, east, up) coordinates; the sky turns westward."""
    a, z, p, d = map(math.radians, (alt, az, pole_alt, deg))
    v = np.array([math.cos(a) * math.cos(z), math.cos(a) * math.sin(z), math.sin(a)])
    k = np.array([math.cos(p), 0.0, math.sin(p)])
    v = v * math.cos(d) + np.cross(k, v) * math.sin(d) + k * np.dot(k, v) * (1 - math.cos(d))
    return math.degrees(math.asin(max(-1.0, min(1.0, v[2])))), math.degrees(math.atan2(v[1], v[0])) % 360
