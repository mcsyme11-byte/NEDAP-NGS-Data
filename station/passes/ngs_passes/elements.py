# NEDAP Ground Station (NGS) · station/passes/ngs_passes/elements.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Orbital elements: read from CelesTrak's OMM files (CSV or JSON, the format CelesTrak serves now) or from a
two-line element set (TLE, still used by SatNOGS and by the SGP4 verification cases).

The field names are those of the CCSDS Orbit Mean-Elements Message (OMM), as CelesTrak uses them.
"""
import csv
import io
import json
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

MINUTES_PER_DAY = 1440.0


@dataclass(frozen=True)
class Elements:
    """Mean elements for SGP4. Angles in degrees, mean motion in revolutions a day, as published."""
    name: str
    norad_id: int
    epoch: datetime                  # UTC
    mean_motion: float               # rev/day (the published "Kozai" mean motion)
    eccentricity: float
    inclination: float               # deg
    raan: float                      # right ascension of the ascending node, deg
    arg_perigee: float               # deg
    mean_anomaly: float              # deg
    bstar: float                     # drag term, 1/earth radii
    mean_motion_dot: float = 0.0     # rev/day^2 / 2 (published; not used by SGP4)
    mean_motion_ddot: float = 0.0    # rev/day^3 / 6 (published; not used by SGP4)

    @property
    def period_minutes(self):
        return MINUTES_PER_DAY / self.mean_motion

    @property
    def no_kozai(self):
        """Mean motion in radians a minute, as SGP4 takes it."""
        return self.mean_motion * 2.0 * math.pi / MINUTES_PER_DAY


def _epoch(text):
    """OMM epoch, e.g. '2026-11-26T22:47:05.123456' (UTC, with or without a trailing Z)."""
    text = text.strip().rstrip('Z')
    if '.' in text:
        main, frac = text.split('.')
        frac = (frac + '000000')[:6]
        text = f'{main}.{frac}'
        fmt = '%Y-%m-%dT%H:%M:%S.%f'
    else:
        fmt = '%Y-%m-%dT%H:%M:%S'
    return datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)


def _from_omm(rec):
    return Elements(
        name=str(rec.get('OBJECT_NAME', '')).strip(),
        norad_id=int(rec['NORAD_CAT_ID']),
        epoch=_epoch(str(rec['EPOCH'])),
        mean_motion=float(rec['MEAN_MOTION']),
        eccentricity=float(rec['ECCENTRICITY']),
        inclination=float(rec['INCLINATION']),
        raan=float(rec['RA_OF_ASC_NODE']),
        arg_perigee=float(rec['ARG_OF_PERICENTER']),
        mean_anomaly=float(rec['MEAN_ANOMALY']),
        bstar=float(rec['BSTAR']),
        mean_motion_dot=float(rec.get('MEAN_MOTION_DOT') or 0.0),
        mean_motion_ddot=float(rec.get('MEAN_MOTION_DDOT') or 0.0),
    )


def parse_omm_csv(text):
    """All element sets in a CelesTrak OMM CSV file (header line, then one satellite per line)."""
    text = text.lstrip('\ufeff')                       # a byte-order mark would hide the first column's name
    return [_from_omm(row) for row in csv.DictReader(io.StringIO(text)) if row.get('NORAD_CAT_ID')]


def parse_omm_json(text):
    """All element sets in a CelesTrak OMM JSON file (a list of objects)."""
    data = json.loads(text)
    if isinstance(data, dict):
        data = [data]
    return [_from_omm(rec) for rec in data]


def _tle_float(field):
    """A TLE number with an assumed decimal point and exponent, e.g. ' 28098-4' means 0.28098e-4."""
    field = field.strip()
    if not field:
        return 0.0
    sign = -1.0 if field[0] == '-' else 1.0
    field = field.lstrip('+-')
    mantissa, exp = field[:-2], field[-2:]
    return sign * float('0.' + mantissa) * 10.0 ** int(exp)


def _tle_checksum_ok(line):
    total = sum(int(c) if c.isdigit() else (1 if c == '-' else 0) for c in line[:68])
    return line[68:69].isdigit() and total % 10 == int(line[68])


def _alpha5(field):
    """Catalogue number, including the 'Alpha-5' form (A0000 = 100000) for numbers above 99,999."""
    field = field.strip()
    if field and field[0].isalpha():
        letters = 'ABCDEFGHJKLMNPQRSTUVWXYZ'          # I and O are not used
        return (letters.index(field[0].upper()) + 10) * 10000 + int(field[1:])
    return int(field)


def parse_tle(line1, line2, name='', check=True):
    """One two-line element set. Raises ValueError if a line is malformed or (check=True) its checksum is wrong."""
    line1, line2 = line1.rstrip(), line2.rstrip()
    if len(line1) < 68 or len(line2) < 68 or line1[0] != '1' or line2[0] != '2':
        raise ValueError('not a two-line element set')
    if check and not (_tle_checksum_ok(line1) and _tle_checksum_ok(line2)):
        raise ValueError('TLE checksum does not match')
    yy = int(line1[18:20])
    year = 2000 + yy if yy < 57 else 1900 + yy
    day = float(line1[20:32])
    epoch = datetime(year, 1, 1, tzinfo=timezone.utc) + timedelta(days=day - 1.0)
    return Elements(
        name=name.strip(),
        norad_id=_alpha5(line1[2:7]),
        epoch=epoch,
        mean_motion=float(line2[52:63]),
        eccentricity=float('0.' + line2[26:33].strip()),
        inclination=float(line2[8:16]),
        raan=float(line2[17:25]),
        arg_perigee=float(line2[34:42]),
        mean_anomaly=float(line2[43:51]),
        bstar=_tle_float(line1[53:61]),
        mean_motion_dot=float(line1[33:43]),
        mean_motion_ddot=_tle_float(line1[44:52]),
    )
