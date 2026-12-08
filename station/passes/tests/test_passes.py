# NEDAP Ground Station (NGS) · station/passes/tests/test_passes.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of NGS pass prediction.

Run from station/passes:  python3 -m unittest discover -s tests -v

Where the expected values come from (never from our own code):
- SGP4: the published verification results of Vallado et al. (AIAA 2006-6753, file tcppver.out), copied below;
  and, when installed, python-sgp4 (Debian package python3-sgp4), which runs the reference C++ code.
- Directions and passes: geometry worked by hand, the IAU-82 sidereal time at J2000.0 (18h 41m 50.54841s), and,
  when installed, Skyfield, a separate astronomy library.
The test position is the Royal Observatory, Greenwich: a public reference point, never the station's.
"""
import gzip
import http.client
import http.server
import io
import json
import math
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from ngs_passes import celestrak, elements, frames, passes, sgp4  # noqa: E402

GREENWICH = frames.Station(51.4769, -0.0005, 46.0)

# Meteor-M N2-4 as published by the SatNOGS DB (from Space-Track), epoch 2026-06-16
M24 = ('1 59051U 24039A   26167.62069696  .00000001  00000-0  19950-4 0  9993',
       '2 59051  98.7010 126.9258 0007253 162.5453 197.5976 14.22429458119188')

# Vallado et al. verification cases (SGP4-VER.TLE) and their published results (tcppver.out):
# tsince (min), x, y, z (km), vx, vy, vz (km/s), TEME
VERIFICATION = {
    '00005': (('1 00005U 58002B   00179.78495062  .00000023  00000-0  28098-4 0  4753',
               '2 00005  34.2682 348.7242 1859667 331.7664  19.3264 10.82419157413667'),
              [(0.0, 7022.46529266, -1400.08296755, 0.03995155, 1.893841015, 6.405893759, 4.534807250),
               (360.0, -7154.03120202, -3783.17682504, -3536.19412294, 4.741887409, -4.151817765, -2.093935425),
               (4320.0, -9060.47373569, 4658.70952502, 813.68673153, -2.232832783, -4.110453490, -3.157345433)]),
    '06251': (('1 06251U 62025E   06176.82412014  .00008885  00000-0  12808-3 0  3985',
               '2 06251  58.0579  54.0425 0030035 139.1568 221.1854 15.56387291  6774'),
              [(0.0, 3988.31022699, 5498.96657235, 0.90055879, -3.290032738, 2.357652820, 6.496623475),
               (120.0, -3935.69800083, 409.10980837, 5471.33577327, -3.374784183, -6.635211043, -1.942056221),
               (360.0, 4993.62642836, 2890.54969900, -3600.40145627, 0.347333429, 5.707031557, 5.070699638)]),
    '28057': (('1 28057U 03049A   06177.78615833  .00000060  00000-0  35940-4 0  1836',
               '2 28057  98.4283 247.6961 0000884  88.1964 271.9322 14.35478080140550'),
              [(0.0, -2715.28237486, -6619.26436889, -0.01341443, -1.008587273, 0.422782003, 7.385272942),
               (240.0, 1483.17364291, 5395.21248786, 4448.65907172, 2.560540387, 4.039025766, -5.736648561)]),
    '28872': (('1 28872U 05037B   05333.02012661  .25992681  00000-0  24476-3 0  1534',
               '2 28872  96.4736 157.9986 0303955 244.0492 110.6523 16.46015938 10708'),
              [(5.0, -5799.24256134, 2589.14811119, 2011.54515100, 2.325207364, -0.047125672, 7.296234071),
               (10.0, -4769.05061967, 2420.46580562, 4035.30855837, 4.464585796, -1.060923209, 6.070907874)]),
}

try:
    from sgp4.api import Satrec, WGS72
    HAVE_REF_SGP4 = True
except ImportError:
    HAVE_REF_SGP4 = False
try:
    from skyfield.api import EarthSatellite, load as sf_load, wgs84
    HAVE_SKYFIELD = True
except ImportError:
    HAVE_SKYFIELD = False


class TestElements(unittest.TestCase):
    def test_tle_fields(self):
        el = elements.parse_tle(*M24, name='METEOR-M2 4')
        self.assertEqual(el.norad_id, 59051)
        self.assertEqual(el.epoch.year, 2026)
        # day 167.62069696 of 2026 = June 16, 14:53:48.217 UTC
        self.assertEqual(el.epoch.replace(microsecond=0), datetime(2026, 6, 16, 14, 53, 48, tzinfo=timezone.utc))
        self.assertAlmostEqual(el.bstar, 0.19950e-4)
        self.assertAlmostEqual(el.eccentricity, 0.0007253)
        self.assertAlmostEqual(el.mean_motion, 14.22429458)
        self.assertEqual((el.inclination, el.raan, el.arg_perigee, el.mean_anomaly),
                         (98.7010, 126.9258, 162.5453, 197.5976))

    def test_tle_checksum(self):
        bad = M24[0][:-1] + '0'
        with self.assertRaises(ValueError):
            elements.parse_tle(bad, M24[1])

    def test_alpha5_numbers(self):
        self.assertEqual(elements._alpha5('A0000'), 100000)
        self.assertEqual(elements._alpha5('Z9999'), 339999)
        self.assertEqual(elements._alpha5('25544'), 25544)

    def test_omm_csv_and_json_agree_with_tle(self):
        el = elements.parse_tle(*M24)
        rec = {'OBJECT_NAME': 'METEOR-M2 4', 'NORAD_CAT_ID': '59051', 'EPOCH': '2026-06-16T14:53:48.217344',
               'MEAN_MOTION': '14.22429458', 'ECCENTRICITY': '.0007253', 'INCLINATION': '98.7010',
               'RA_OF_ASC_NODE': '126.9258', 'ARG_OF_PERICENTER': '162.5453', 'MEAN_ANOMALY': '197.5976',
               'BSTAR': '.1995E-4', 'MEAN_MOTION_DOT': '.00000001', 'MEAN_MOTION_DDOT': '0'}
        csv_text = ','.join(rec) + '\n' + ','.join(rec.values()) + '\n'
        for got in (elements.parse_omm_csv(csv_text)[0], elements.parse_omm_json(json.dumps([rec]))[0],
                    elements.parse_omm_csv('\ufeff' + csv_text)[0]):            # with a byte-order mark too
            self.assertEqual(got.name, 'METEOR-M2 4')
            # the published values, read directly from the text above
            self.assertEqual((got.inclination, got.raan, got.arg_perigee, got.mean_anomaly),
                             (98.7010, 126.9258, 162.5453, 197.5976))
            self.assertEqual(got.norad_id, el.norad_id)
            self.assertLess(abs((got.epoch - el.epoch).total_seconds()), 0.001)
            for f in ('mean_motion', 'eccentricity', 'inclination', 'raan', 'arg_perigee', 'mean_anomaly', 'bstar'):
                self.assertAlmostEqual(getattr(got, f), getattr(el, f), places=9, msg=f)


class TestSGP4(unittest.TestCase):
    def test_published_verification_results(self):
        for sat, (lines, rows) in VERIFICATION.items():
            s = sgp4.Satellite(elements.parse_tle(*lines, check=False))
            for row in rows:
                r, v = s.propagate(row[0])
                for k in range(3):
                    self.assertAlmostEqual(r[k], row[1 + k], delta=1e-6, msg=f'{sat} t={row[0]} r[{k}]')
                    self.assertAlmostEqual(v[k], row[4 + k], delta=1e-8, msg=f'{sat} t={row[0]} v[{k}]')

    def test_decay_is_reported(self):
        # The published results for 28872 stop after 50 minutes: the satellite has decayed (error 6)
        s = sgp4.Satellite(elements.parse_tle(*VERIFICATION['28872'][0], check=False))
        with self.assertRaises(sgp4.PropagationError) as cm:
            s.propagate(55.0)
        self.assertEqual(cm.exception.code, 6)

    def test_deep_space_refused(self):
        # GOES-like orbit, one revolution a day
        el = elements.Elements('GEO', 1, datetime(2026, 1, 1, tzinfo=timezone.utc), 1.0027, 0.0001, 0.05,
                               80.0, 270.0, 30.0, 0.0)
        with self.assertRaises(sgp4.DeepSpaceError):
            sgp4.Satellite(el)

    @unittest.skipUnless(HAVE_REF_SGP4, 'python-sgp4 not installed (Debian: python3-sgp4)')
    def test_against_reference_code(self):
        epoch = datetime(2026, 12, 1, tzinfo=timezone.utc)
        jd = frames.julian_date(epoch)
        cases = [  # near-Earth orbits of the kinds the station follows, and harder ones
            (15.50, 0.0005, 51.64, 0.00030),   # ISS-like
            (14.22, 0.0007, 98.70, 0.00002),   # Meteor-like (sun-synchronous)
            (15.90, 0.0020, 97.50, 0.00090),   # low CubeSat, high drag
            (16.20, 0.0001, 82.00, 0.00050),   # perigee under 220 km: the simplified drag branch
            (16.42, 0.0005, 82.00, 0.00050),   # perigee 154 km: just under the 156 km boundary
            (16.65, 0.0005, 82.00, 0.00050),   # perigee 94 km: just under the 98 km boundary
            (16.78, 0.0005, 82.00, 0.00050),   # perigee 60 km (a re-entering satellite)
            (13.00, 0.0300, 65.00, 0.00010),   # elliptical
            (11.00, 0.1800, 34.00, 0.00003),   # very elliptical (like case 00005)
        ]
        for mm, ecc, inc, bstar in cases:
            el = elements.Elements('T', 99999, epoch, mm, ecc, inc, 123.4, 45.6, 300.0, bstar)
            ours = sgp4.Satellite(el)
            ref = Satrec()
            ref.sgp4init(WGS72, 'i', 99999, jd - 2433281.5, bstar, 0.0, 0.0, ecc, math.radians(45.6),
                         math.radians(inc), math.radians(300.0), mm * 2 * math.pi / 1440.0, math.radians(123.4))
            for t in range(0, 1441, 60):
                e, rr, rv = ref.sgp4_tsince(float(t))
                if e:
                    with self.assertRaises(sgp4.PropagationError):
                        ours.propagate(float(t))
                    break
                r, v = ours.propagate(float(t))
                for k in range(3):
                    self.assertAlmostEqual(r[k], rr[k], delta=1e-6, msg=f'mm={mm} t={t}')
                    self.assertAlmostEqual(v[k], rv[k], delta=1e-8, msg=f'mm={mm} t={t}')


class TestFrames(unittest.TestCase):
    def test_sidereal_time_at_j2000(self):
        # IAU-82: GMST at 2000-01-01 12:00 UT1 is 18h 41m 50.54841s
        self.assertAlmostEqual(math.degrees(frames.gmst(2451545.0)) / 15.0 * 3600.0,
                               18 * 3600 + 41 * 60 + 50.54841, places=3)

    def test_station_position_on_the_ellipsoid(self):
        x, y, z = frames.Station(0.0, 0.0, 0.0).ecef()
        self.assertAlmostEqual(x, 6378.137, places=6)
        x, y, z = frames.Station(90.0, 0.0, 0.0).ecef()
        self.assertAlmostEqual(z, 6356.7523142, places=4)       # WGS-84 polar radius

    def test_look_geometry(self):
        st = frames.Station(0.0, 0.0, 0.0)
        overhead = frames.look(st, (6378.137 + 500.0, 0.0, 0.0), (0.0, 7.6, 0.0))
        self.assertAlmostEqual(overhead.elevation, 90.0, places=6)
        self.assertAlmostEqual(overhead.range_km, 500.0, places=6)
        self.assertAlmostEqual(overhead.range_rate, 0.0, places=9)
        north = frames.look(st, (6378.137, 0.0, 1000.0), (0.0, 0.0, 1.0))    # due north, on the horizon
        self.assertAlmostEqual(north.azimuth, 0.0, places=6)
        self.assertAlmostEqual(north.elevation, 0.0, places=6)
        self.assertAlmostEqual(north.range_rate, 1.0, places=9)              # moving straight away
        east = frames.look(st, (6378.137, 1000.0, 0.0), (0.0, 0.0, 0.0))
        self.assertAlmostEqual(east.azimuth, 90.0, places=6)

    @unittest.skipUnless(HAVE_SKYFIELD, 'Skyfield not installed')
    def test_directions_against_skyfield(self):
        ts = sf_load.timescale(builtin=True)
        ref = EarthSatellite(M24[0], M24[1], 'M2-4', ts)
        place = wgs84.latlon(GREENWICH.lat_deg, GREENWICH.lon_deg, GREENWICH.height_m)
        sat = sgp4.Satellite(elements.parse_tle(*M24))
        for k in range(0, 2880, 13):
            t = sat.epoch + timedelta(minutes=k)
            ours = frames.look_at(sat, GREENWICH, t)
            alt, az, dist = (ref - place).at(ts.from_datetime(t)).altaz()
            # Skyfield also applies UT1-UTC; that and rounding stay far below 0.01 degree and 0.1 km
            self.assertAlmostEqual(ours.elevation, alt.degrees, delta=0.01)
            self.assertAlmostEqual(ours.range_km, dist.km, delta=0.1)
            # range rate (for Doppler) against Skyfield's range, differenced over one second
            d0 = (ref - place).at(ts.from_datetime(t - timedelta(seconds=0.5))).altaz()[2].km
            d1 = (ref - place).at(ts.from_datetime(t + timedelta(seconds=0.5))).altaz()[2].km
            self.assertAlmostEqual(ours.range_rate, d1 - d0, delta=0.001)
            if ours.elevation > 0:
                daz = abs(ours.azimuth - az.degrees)
                self.assertLess(min(daz, 360 - daz), 0.01)


class TestPasses(unittest.TestCase):
    def setUp(self):
        self.sat = sgp4.Satellite(elements.parse_tle(*M24))

    def test_pass_shape(self):
        start = self.sat.epoch
        found = passes.find_passes(self.sat, GREENWICH, start, start + timedelta(days=1), min_elevation=10)
        self.assertGreater(len(found), 2)
        for p in found:
            self.assertLess(p.rise, p.culmination)
            self.assertLess(p.culmination, p.set)
            self.assertGreaterEqual(p.max_elevation, 10.0)
            self.assertLess(p.duration_s, 20 * 60)                               # a polar LEO pass is short
            for t in (p.rise, p.set):                                            # crossings are at the minimum
                self.assertAlmostEqual(frames.look_at(self.sat, GREENWICH, t).elevation, 10.0, delta=0.01)
            for dt in (-30, 30):                                                 # the highest point is a maximum
                e = frames.look_at(self.sat, GREENWICH, p.culmination + timedelta(seconds=dt)).elevation
                self.assertLess(e, p.max_elevation)

    def test_window_edges(self):
        start = self.sat.epoch
        p = passes.find_passes(self.sat, GREENWICH, start, start + timedelta(days=1), min_elevation=10)[0]
        mid = p.culmination
        cut = passes.find_passes(self.sat, GREENWICH, mid, mid + timedelta(hours=1), min_elevation=10)[0]
        self.assertFalse(cut.starts_in_window)
        self.assertTrue(cut.ends_in_window)
        self.assertEqual(cut.rise, mid)
        self.assertLess(abs((cut.set - p.set).total_seconds()), 0.5)
        if HAVE_SKYFIELD:                                                       # an independent set time too
            ts = sf_load.timescale(builtin=True)
            ref = EarthSatellite(M24[0], M24[1], 'M2-4', ts)
            place = wgs84.latlon(GREENWICH.lat_deg, GREENWICH.lon_deg, GREENWICH.height_m)
            t, ev = ref.find_events(place, ts.from_datetime(mid), ts.from_datetime(mid + timedelta(hours=1)), 10)
            sets = [x.utc_datetime() for x, e in zip(t, ev) if e == 2]
            self.assertLess(abs((sets[0] - cut.set).total_seconds()), 1.0)

    @unittest.skipUnless(HAVE_SKYFIELD, 'Skyfield not installed')
    def test_pass_times_against_skyfield(self):
        ts = sf_load.timescale(builtin=True)
        ref = EarthSatellite(M24[0], M24[1], 'M2-4', ts)
        place = wgs84.latlon(GREENWICH.lat_deg, GREENWICH.lon_deg, GREENWICH.height_m)
        start = self.sat.epoch
        end = start + timedelta(days=2)
        ours = passes.find_passes(self.sat, GREENWICH, start, end, min_elevation=10)
        t, ev = ref.find_events(place, ts.from_datetime(start), ts.from_datetime(end), altitude_degrees=10)
        events = list(zip([x.utc_datetime() for x in t], list(ev)))
        self.assertEqual(len(ours), sum(1 for _, e in events if e == 0))
        for p in ours:
            for kind, mine in ((0, p.rise), (1, p.culmination), (2, p.set)):
                gap = min(abs((when - mine).total_seconds()) for when, e in events if e == kind)
                self.assertLess(gap, 1.0, msg=f'{p.rise} event {kind}')


class FakeResponse(io.BytesIO):
    def __init__(self, body, status=200, url=None, gz=False):
        super().__init__(gzip.compress(body) if gz else body)
        self.status = status
        self._url = url
        self.headers = {'Content-Encoding': 'gzip'} if gz else {}

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeCelesTrak:
    """Stands in for CelesTrak: answers each request from a script and records them."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.requests = []

    def __call__(self, req, timeout=None):
        self.requests.append(req.full_url)
        kind = self.answers.pop(0)
        if kind == 'down':
            raise urllib.error.URLError('no network')
        if kind == 'cut':
            raise http.client.IncompleteRead(b'OBJECT_NAME,NOR')
        if kind == 'badgzip':
            r = FakeResponse(b'not gzip at all', url=req.full_url)
            r.headers = {'Content-Encoding': 'gzip'}
            return r
        if isinstance(kind, int):
            raise urllib.error.HTTPError(req.full_url, kind, 'error', {}, None)
        return FakeResponse(kind, url=req.full_url, gz=True)


def omm_csv(norad=59051):
    rec = {'OBJECT_NAME': 'TEST', 'NORAD_CAT_ID': str(norad), 'EPOCH': '2026-12-07T10:00:00.000000',
           'MEAN_MOTION': '14.2', 'ECCENTRICITY': '.0007', 'INCLINATION': '98.7', 'RA_OF_ASC_NODE': '126.9',
           'ARG_OF_PERICENTER': '162.5', 'MEAN_ANOMALY': '197.6', 'BSTAR': '.0002'}
    return (','.join(rec) + '\n' + ','.join(rec.values()) + '\n').encode()


class TestCelesTrak(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cache = celestrak.Cache(self.tmp.name)
        self.t0 = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)

    def tearDown(self):
        self.tmp.cleanup()

    def test_download_then_wait_two_hours(self):
        fake = FakeCelesTrak([omm_csv(), omm_csv()])
        celestrak.update([59051], self.cache, self.t0, fake)
        self.assertEqual(self.cache.load(59051).norad_id, 59051)
        self.assertIn('CATNR=59051&FORMAT=CSV', fake.requests[0])
        celestrak.update([59051], self.cache, self.t0 + timedelta(minutes=119), fake)
        self.assertEqual(len(fake.requests), 1)                                 # too soon: no request
        celestrak.update([59051], self.cache, self.t0 + timedelta(minutes=121), fake)
        self.assertEqual(len(fake.requests), 2)

    def test_server_error_pauses(self):
        fake = FakeCelesTrak([503, omm_csv()])
        notes = celestrak.update([59051, 25544], self.cache, self.t0, fake)
        self.assertEqual(len(fake.requests), 1)                                 # stopped at once
        self.assertIn('503', notes[0])
        celestrak.update([59051], self.cache, self.t0 + timedelta(minutes=29), fake)
        self.assertEqual(len(fake.requests), 1)                                 # still paused
        celestrak.update([59051], self.cache, self.t0 + timedelta(minutes=31), fake)
        self.assertEqual(len(fake.requests), 2)

    def test_other_errors_stop_until_a_person_checks(self):
        fake = FakeCelesTrak([403, omm_csv()])
        celestrak.update([59051], self.cache, self.t0, fake)
        notes = celestrak.update([59051], self.cache, self.t0 + timedelta(days=1), fake)
        self.assertEqual(len(fake.requests), 1)
        self.assertIn('stopped', notes[0])
        os.remove(self.cache.stop_path)                                          # a person has looked
        celestrak.update([59051], self.cache, self.t0 + timedelta(days=1), fake)
        self.assertEqual(len(fake.requests), 2)

    def test_failures_keep_the_last_elements(self):
        fake = FakeCelesTrak([omm_csv(), 'down', omm_csv(25544)])
        celestrak.update([59051], self.cache, self.t0, fake)
        celestrak.update([59051], self.cache, self.t0 + timedelta(hours=3), fake)          # network down
        self.assertIsNotNone(self.cache.load(59051))
        celestrak.update([59051], self.cache, self.t0 + timedelta(hours=6), fake)          # wrong satellite
        self.assertEqual(self.cache.load(59051).norad_id, 59051)


    def test_unusable_answers_still_wait_two_hours(self):
        # CelesTrak answers 200 with text, not data, for a satellite it no longer lists
        fake = FakeCelesTrak([b'No GP data found'] * 10)
        for minutes in range(0, 60, 10):
            celestrak.update([99999], self.cache, self.t0 + timedelta(minutes=minutes), fake)
        self.assertEqual(len(fake.requests), 1)

    def test_cut_off_answers_keep_the_state(self):
        for bad in ('cut', 'badgzip'):
            with self.subTest(bad):
                cache = celestrak.Cache(os.path.join(self.tmp.name, bad))
                fake = FakeCelesTrak([omm_csv(), bad])
                notes = celestrak.update([59051, 25544], cache, self.t0, fake)
                self.assertIn('cut off', notes[-1])
                self.assertIn('59051', cache.state()['downloaded'])            # the good one is remembered
                self.assertIn('25544', cache.state()['downloaded'])            # and the failed request counts
                self.assertFalse(os.path.exists(cache.stop_path))

    def test_redirects_are_not_followed(self):
        # A real local web server answers 301; the opener the station uses must stop, not follow it
        class Redirect(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(301)
                self.send_header('Location', 'http://127.0.0.1:1/elsewhere')
                self.end_headers()

            def log_message(self, *a):
                pass
        srv = http.server.HTTPServer(('127.0.0.1', 0), Redirect)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        old = celestrak.URL
        try:
            celestrak.URL = f'http://127.0.0.1:{srv.server_port}/gp.php?CATNR={{norad}}&FORMAT=CSV'
            notes = celestrak.update([59051], self.cache, self.t0)
        finally:
            celestrak.URL = old
            srv.shutdown()
            srv.server_close()
        self.assertIn('301', notes[0])
        self.assertTrue(os.path.exists(self.cache.stop_path))


if __name__ == '__main__':
    unittest.main()
