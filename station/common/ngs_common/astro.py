# NEDAP Ground Station (NGS) · station/common/ngs_common/astro.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The Sun and the Moon, to the accuracy the station needs: whether it is night (the Sun's altitude), whether the Moon
is up, and how much of it is lit. Used by the sky camera and the sky-brightness reader.

Methods (low precision, from the Astronomical Almanac's formulas as given by Meeus, "Astronomical Algorithms",
chapters 12, 13, 25 and 47; about 0.01 degree for the Sun and 0.3 degree for the Moon, ample for "is it night" and
"is the Moon up"; checked in the tests against USNO's phase times for 2026):

  Sun:  mean longitude L0 = 280.460 + 36000.771 T, mean anomaly g = 357.528 + 35999.050 T,
        ecliptic longitude = L0 + 1.915 sin g + 0.020 sin 2g, obliquity 23.439 - 0.013 T  (T: centuries from J2000)
  Moon: ecliptic longitude and latitude from the Almanac's six and four leading terms
  Both are turned into right ascension and declination, then altitude from the Greenwich mean sidereal time and the
  observer's position, which the caller passes in (the station's own is only in its private settings).

The Moon's altitude is topocentric to within its parallax (up to about 1 degree), corrected here as alt - 0.95 cos alt.
"""
import math
from datetime import datetime, timezone

J2000 = datetime(2000, 1, 1, 12, tzinfo=timezone.utc)
D2R = math.pi / 180.0


def _centuries(t):
    return ((t - J2000).total_seconds() / 86400.0) / 36525.0


def _sin(d):
    return math.sin(d * D2R)


def _cos(d):
    return math.cos(d * D2R)


def _obliquity(T):
    return 23.439 - 0.013 * T


def _equatorial(lon, lat, eps):
    """(right ascension, declination) in degrees from ecliptic longitude and latitude."""
    ra = math.atan2(_sin(lon) * _cos(eps) - math.tan(lat * D2R) * _sin(eps), _cos(lon)) / D2R
    dec = math.asin(_sin(lat) * _cos(eps) + _cos(lat) * _sin(eps) * _sin(lon)) / D2R
    return ra % 360.0, dec


def sun_ecliptic(t):
    T = _centuries(t)
    L0 = 280.460 + 36000.771 * T
    g = 357.528 + 35999.050 * T
    return (L0 + 1.915 * _sin(g) + 0.020 * _sin(2 * g)) % 360.0, 0.0


def moon_ecliptic(t):
    T = _centuries(t)
    lon = (218.32 + 481267.881 * T
           + 6.29 * _sin(134.9 + 477198.85 * T) - 1.27 * _sin(259.2 - 413335.38 * T)
           + 0.66 * _sin(235.7 + 890534.23 * T) + 0.21 * _sin(269.9 + 954397.70 * T)
           - 0.19 * _sin(357.5 + 35999.05 * T) - 0.11 * _sin(186.6 + 966404.05 * T))
    lat = (5.13 * _sin(93.3 + 483202.03 * T) + 0.28 * _sin(228.2 + 960400.87 * T)
           - 0.28 * _sin(318.3 + 6003.18 * T) - 0.17 * _sin(217.6 - 407332.20 * T))
    return lon % 360.0, lat


def sun_radec(t):
    T = _centuries(t)
    return _equatorial(*sun_ecliptic(t), _obliquity(T))


def moon_radec(t):
    T = _centuries(t)
    return _equatorial(*moon_ecliptic(t), _obliquity(T))


def gmst(t):
    """Greenwich mean sidereal time, degrees (Meeus 12.4)."""
    d = (t - J2000).total_seconds() / 86400.0
    T = d / 36525.0
    return (280.46061837 + 360.98564736629 * d + 0.000387933 * T * T) % 360.0


def altitude(ra, dec, t, lat, lon):
    """Altitude in degrees of (ra, dec) for an observer at (lat, lon) degrees, east positive."""
    ha = gmst(t) + lon - ra
    return math.asin(_sin(lat) * _sin(dec) + _cos(lat) * _cos(dec) * _cos(ha)) / D2R


def sun_altitude(t, lat, lon):
    return altitude(*sun_radec(t), t, lat, lon)


def moon_altitude(t, lat, lon):
    a = altitude(*moon_radec(t), t, lat, lon)
    return a - 0.95 * _cos(a)


def moon_elongation(t):
    """The Moon's ecliptic longitude minus the Sun's, 0 to 360 degrees: 0 new, 90 first quarter, 180 full, 270 last."""
    return (moon_ecliptic(t)[0] - sun_ecliptic(t)[0]) % 360.0


def moon_illumination(t):
    """The lit fraction of the Moon's disc, 0 to 1 (from the elongation; within about a percent)."""
    return (1 - _cos(moon_elongation(t))) / 2


def moon_phase_name(t):
    e = moon_elongation(t)
    names = ['new', 'waxing crescent', 'first quarter', 'waxing gibbous', 'full', 'waning gibbous', 'last quarter',
             'waning crescent']
    return names[int(((e + 22.5) % 360) // 45)]


def night_kind(sun_alt):
    """'day', 'civil twilight', 'nautical twilight', 'astronomical twilight' or 'night', from the Sun's altitude."""
    if sun_alt > -0.833:
        return 'day'
    if sun_alt > -6:
        return 'civil twilight'
    if sun_alt > -12:
        return 'nautical twilight'
    if sun_alt > -18:
        return 'astronomical twilight'
    return 'night'
