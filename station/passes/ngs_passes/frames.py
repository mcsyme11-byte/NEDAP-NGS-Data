# NEDAP Ground Station (NGS) · station/passes/ngs_passes/frames.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""From an SGP4 position (TEME) to the direction from the station: azimuth, elevation, range and range rate.

Steps: TEME is turned into Earth-fixed coordinates by the Greenwich mean sidereal time (the IAU-82 formula SGP4 is
defined with, Vallado 2006); the station's latitude, longitude and height (WGS-84) give its Earth-fixed position;
the difference is expressed as east, north and up. Polar motion and UT1-UTC (under 0.9 s) are ignored: at the
station they shift a pass by well under a second, far less than the orbit model's own error.

The station's position is read from station/config.local.toml on the station only and is never written anywhere
else (docs/PRIVACY.md).
"""
import math
from dataclasses import dataclass
from datetime import datetime, timezone

TWO_PI = 2.0 * math.pi
EARTH_RATE = 7.292115e-5            # rad/s, the Earth's rotation rate used with SGP4 (Vallado)
WGS84_A = 6378.137                  # km
WGS84_F = 1.0 / 298.257223563
UNIX_EPOCH_JD = 2440587.5


def julian_date(when):
    """Julian date (UTC) of an aware datetime."""
    if when.tzinfo is None:
        raise ValueError('times must carry a time zone (UTC)')
    return UNIX_EPOCH_JD + when.timestamp() / 86400.0


def gmst(jd_ut1):
    """Greenwich mean sidereal time in radians, IAU-82 (the formula SGP4's TEME frame is defined with)."""
    tut1 = (jd_ut1 - 2451545.0) / 36525.0
    seconds = (-6.2e-6 * tut1 ** 3 + 0.093104 * tut1 ** 2
               + (876600.0 * 3600.0 + 8640184.812866) * tut1 + 67310.54841)
    angle = math.fmod(math.radians(seconds / 240.0), TWO_PI)     # 240 s of time = 1 degree
    return angle + TWO_PI if angle < 0.0 else angle


def teme_to_ecef(r, v, when):
    """Earth-fixed position (km) and velocity (km/s, as seen from the rotating Earth)."""
    theta = gmst(julian_date(when))
    c, s = math.cos(theta), math.sin(theta)
    x = c * r[0] + s * r[1]
    y = -s * r[0] + c * r[1]
    z = r[2]
    vx = c * v[0] + s * v[1] + EARTH_RATE * y
    vy = -s * v[0] + c * v[1] - EARTH_RATE * x
    return (x, y, z), (vx, vy, v[2])


@dataclass(frozen=True)
class Station:
    """A position on the WGS-84 ellipsoid: degrees and metres above the ellipsoid."""
    lat_deg: float
    lon_deg: float
    height_m: float = 0.0

    def ecef(self):
        lat, lon = math.radians(self.lat_deg), math.radians(self.lon_deg)
        e2 = WGS84_F * (2.0 - WGS84_F)
        n = WGS84_A / math.sqrt(1.0 - e2 * math.sin(lat) ** 2)
        h = self.height_m / 1000.0
        return ((n + h) * math.cos(lat) * math.cos(lon),
                (n + h) * math.cos(lat) * math.sin(lon),
                (n * (1.0 - e2) + h) * math.sin(lat))


@dataclass(frozen=True)
class Look:
    azimuth: float        # degrees from north, clockwise
    elevation: float      # degrees above the horizon
    range_km: float
    range_rate: float     # km/s, positive when moving away


def look(station, r_ecef, v_ecef):
    """The direction to a satellite from the station, from Earth-fixed position and velocity."""
    sx, sy, sz = station.ecef()
    dx, dy, dz = r_ecef[0] - sx, r_ecef[1] - sy, r_ecef[2] - sz
    lat, lon = math.radians(station.lat_deg), math.radians(station.lon_deg)
    sl, cl, sp, cp = math.sin(lon), math.cos(lon), math.sin(lat), math.cos(lat)
    east = -sl * dx + cl * dy
    north = -sp * cl * dx - sp * sl * dy + cp * dz
    up = cp * cl * dx + cp * sl * dy + sp * dz
    rng = math.sqrt(dx * dx + dy * dy + dz * dz)
    az = math.degrees(math.atan2(east, north)) % 360.0
    el = math.degrees(math.asin(max(-1.0, min(1.0, up / rng))))
    rate = (dx * v_ecef[0] + dy * v_ecef[1] + dz * v_ecef[2]) / rng
    return Look(az, el, rng, rate)


def look_at(sat, station, when):
    """Azimuth, elevation, range and range rate of an sgp4.Satellite from the station at a UTC datetime."""
    r, v = sat.at(when)
    r_e, v_e = teme_to_ecef(r, v, when)
    return look(station, r_e, v_e)


def utc(*args):
    """Shorthand for an aware UTC datetime."""
    return datetime(*args, tzinfo=timezone.utc)
