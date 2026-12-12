# NEDAP Ground Station (NGS) · station/skyq/tests/test_skyq.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of the sky-brightness reader: the driver against a made-up sensor on a made-up bus, the conversion (both
ways, and the worked example), the night, saturation and "darker than" rules, the hourly values (date and hour only),
and the files written."""
import ctypes
import json
import math
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))

from ngs_skyq import __main__ as M  # noqa: E402
from ngs_skyq import brightness as B  # noqa: E402
from ngs_skyq import reader as R  # noqa: E402
from ngs_skyq import tsl2591 as T  # noqa: E402

GREENWICH = (51.4769, -0.0005)          # the test position, never the station's
T0 = datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc)


class FakeSensor:
    """A TSL2591 on a bus: its registers, and counts for a sky of a given brightness."""

    def __init__(self, mag=19.0, ir_share=0.15, ident=T.ID):
        self.regs = {T.DEVICE_ID: ident, T.ENABLE: 0, T.CONTROL: 0}
        self.mag, self.ir_share, self.writes = mag, ir_share, []

    def counts(self):
        gain = {v: k for k, v in T.GAINS.items()}[self.regs[T.CONTROL] & 0x30]
        ms = ((self.regs[T.CONTROL] & 0x07) + 1) * 100
        net = B.lux_for(self.mag) * B.counts_per_lux(gain, ms)      # the lux equation's first term, in counts
        ch1 = net * self.ir_share / (1 - B.COEF_B * self.ir_share)
        ch0 = net + B.COEF_B * ch1
        top = T.max_count(ms)
        return min(int(round(ch0)), top), min(int(round(ch1)), top)

    def write(self, addr, data):
        assert addr == T.ADDRESS and data[0] & 0xE0 == T.COMMAND
        self.writes.append(bytes(data))
        if len(data) == 2:
            self.regs[data[0] & 0x1F] = data[1]

    def write_read(self, addr, data, n):
        assert addr == T.ADDRESS and data[0] & 0xE0 == T.COMMAND
        reg = data[0] & 0x1F
        if reg in (T.CHAN0, T.CHAN1):
            assert self.regs[T.ENABLE] == 0x03, 'read before the sensor was turned on'
            c = self.counts()[0 if reg == T.CHAN0 else 1]
            return bytes([c & 0xFF, c >> 8])[:n]
        return bytes([self.regs.get(reg, 0)])[:n]


class DriverTest(unittest.TestCase):
    def test_setup_and_read(self):
        bus = FakeSensor(mag=19.0)
        s = T.TSL2591(bus)
        s.setup(9876, 600)
        self.assertEqual(bus.writes, [bytes([0xA0, 0x03]), bytes([0xA1, 0x35])])    # on; 9876x and 600 ms
        ch0, ch1 = s.read(sleep=lambda t: None)
        self.assertAlmostEqual(B.magnitude(B.lux(ch0, ch1, 9876, 600)), 19.0, delta=0.02)
        s.off()
        self.assertEqual(bus.writes[-1], bytes([0xA0, 0x00]))

    def test_wrong_device_and_bad_settings(self):
        with self.assertRaises(T.SensorError):
            T.TSL2591(FakeSensor(ident=0x00))
        with self.assertRaises(ValueError):
            T.TSL2591(FakeSensor()).setup(100, 600)
        with self.assertRaises(ValueError):
            T.TSL2591(FakeSensor()).setup(9876, 700)

    def test_i2c_message_layout(self):
        """The kernel's struct i2c_msg: u16 addr, u16 flags, u16 len, pointer (16 bytes on a 64-bit Pi)."""
        self.assertEqual(ctypes.sizeof(T._Msg), 8 + ctypes.sizeof(ctypes.c_void_p))
        self.assertEqual(T._Msg.len.offset, 4)


class ConversionTest(unittest.TestCase):
    def test_worked_example(self):
        lx = B.lux(140, 20, 9876, 600)
        self.assertAlmostEqual(lx, (140 - 32.8) / (600 * 9876 / 408), places=9)
        self.assertAlmostEqual(B.magnitude(lx), 19.2, delta=0.05)

    def test_infrared_heavy_light_uses_the_second_term(self):
        """CH1/CH0 above about 0.53 (lamplight): (0.59 x 1000 - 0.86 x 600) x 408 / 100 = 301.92 lux, not the
        first term's 65.28."""
        self.assertAlmostEqual(B.lux(1000, 600, 1, 100), (0.59 * 1000 - 0.86 * 600) * 408 / 100, places=9)
        self.assertAlmostEqual(B.lux(1000, 600, 1, 100), 301.92, places=2)

    def test_both_ways(self):
        for m in (16.0, 18.5, 20.0, 21.8):
            self.assertAlmostEqual(B.magnitude(B.lux_for(m)), m, places=9)
        self.assertAlmostEqual(B.lux_for(21.83) / math.pi, 2e-4, delta=0.1e-4)   # "a truly dark sky" (Crumey 2014)

    def test_the_limit(self):
        self.assertAlmostEqual(B.limit_magnitude(9876, 600), 20.0, delta=0.05)
        self.assertLess(B.limit_magnitude(428, 600), 17.0)                       # lower gain sees less far
        self.assertIsNone(B.magnitude(0.0))


def reading(t, mag=19.0, sun=-30.0, moon=-10.0, ir=0.15):
    bus = FakeSensor(mag=mag, ir_share=ir)
    s = T.TSL2591(bus)
    s.setup(9876, 600)
    ch0, ch1 = s.read(sleep=lambda x: None)
    return R.judge(R.Reading(t, ch0, ch1, 9876, 600, sun, moon), T.max_count(600))


class RulesTest(unittest.TestCase):
    def test_statuses(self):
        self.assertEqual(reading(T0).status, 'kept')
        self.assertEqual(reading(T0, sun=-10).status, 'day')                    # nautical twilight is not night
        self.assertEqual(reading(T0, mag=12.0).status, 'saturated')             # the Moon, twilight, bright cloud
        self.assertEqual(reading(T0, mag=21.5).status, 'darker')
        r = R.judge(R.Reading(T0, 2000, 300, 9876, 600, None, None), T.max_count(600))
        self.assertEqual(r.status, 'kept')                                      # no position: dim light kept
        r = R.judge(R.Reading(T0, 40000, 65535, 9876, 600, -30, None), 65535)
        self.assertEqual(r.status, 'saturated')                                 # the infrared channel alone full
        r = R.judge(R.Reading(T0, 60000, 9000, 9876, 600, None, None), 65535)
        self.assertEqual(r.status, 'bright')                                    # no position: bright light skipped

    def test_hours(self):
        rs = [reading(T0 + timedelta(minutes=m), mag=19.0 + (m % 3) * 0.1) for m in range(0, 60, 5)]
        rs += [reading(T0 + timedelta(hours=1, minutes=m), mag=21.5) for m in range(0, 60, 10)]
        rs += [reading(T0 + timedelta(hours=2, minutes=m), mag=19.5, moon=20) for m in range(0, 60, 10)]
        rs += [reading(T0 + timedelta(hours=3, minutes=m), mag=12) for m in range(0, 60, 10)]
        rs += [reading(T0 + timedelta(hours=4, minutes=m)) for m in (0, 1)]       # too few
        hs = R.hours(rs)
        self.assertEqual([h.hour for h in hs], ['2026-12-20T00', '2026-12-20T01', '2026-12-20T02', '2026-12-20T03',
                                                '2026-12-20T04'])
        self.assertEqual((hs[0].value, hs[0].darker_than, hs[0].moon_up), (19.1, None, False))
        self.assertEqual((hs[1].value, hs[1].darker_than), (None, 20.0))
        self.assertEqual((hs[2].value, hs[2].moon_up), (19.5, True))
        self.assertEqual((hs[3].value, hs[3].skipped), (None, {'saturated': 6}))
        self.assertEqual((hs[4].value, hs[4].readings), (None, 2))

    def test_darker_readings_pull_the_median(self):
        """Three readings at 19.0 and four darker than the limit: the hour is darker, not 19.0."""
        rs = [reading(T0 + timedelta(minutes=m), mag=19.0) for m in range(3)]
        rs += [reading(T0 + timedelta(minutes=10 + m), mag=21.0) for m in range(4)]
        self.assertEqual(R.hours(rs)[0].darker_than, 20.0)
        rs += [reading(T0 + timedelta(minutes=20 + m), mag=19.0) for m in range(2)]
        self.assertEqual(R.hours(rs)[0].value, 19.0)                             # five of nine now at 19.0


class FileTest(unittest.TestCase):
    def test_files_and_no_full_times(self):
        with tempfile.TemporaryDirectory() as d:
            state, out = os.path.join(d, 'state'), os.path.join(d, 'out')
            for m in range(0, 60, 5):
                M.record(reading(T0 + timedelta(hours=2, minutes=m, seconds=17), mag=19.3), state, out)
            with open(os.path.join(state, 'readings-2026-12-20.jsonl'), 'a') as f:
                f.write('{"time": "2026-12-20T02:59:5')                      # a line cut short by a power cut
            M.record(reading(T0 + timedelta(hours=3, seconds=4), mag=19.3), state, out)
            path = os.path.join(out, 'sky', 'brightness', '2026-12-20.json')
            with open(path) as f:
                text = f.read()
            day = json.loads(text)
            self.assertEqual(day, {'date': '2026-12-20', 'unit': 'mag/arcsec2', 'estimate': True, 'limit': 20.0,
                                   'hours': [{'hour': '2026-12-20T02', 'readings': 12, 'moon_up': False,
                                              'value': 19.3}]})
            import re
            self.assertIsNone(re.search(r'T\d\d:\d\d', text))                   # the date and hour only
            for word in ('lat', 'lon', 'sun_alt', 'moon_alt', 'ch0'):
                self.assertNotIn(word, text)                                    # no position, no raw readings


class PositionTest(unittest.TestCase):
    def test_sun_and_moon_from_the_position(self):
        noon = datetime(2026, 6, 21, 12, 0, tzinfo=timezone.utc)
        class S:
            def read(self):
                return 2000, 300
        r = M.take(S(), noon, GREENWICH)
        self.assertEqual(r.status, 'day')
        r = M.take(S(), datetime(2026, 12, 21, 0, 0, tzinfo=timezone.utc), GREENWICH)
        self.assertEqual(r.status, 'kept')
        self.assertLess(r.sun_alt, -18)



class PruneTest(unittest.TestCase):

    def test_old_day_files_leave_the_outbox(self):
        from ngs_skyq import __main__ as Q
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, 'sky', 'brightness')
            os.makedirs(folder)
            for name in ('2026-10-01.json', '2026-11-05.json', '2026-12-13.json', 'notes.txt'):
                open(os.path.join(folder, name), 'w').close()
            Q.prune(tmp, datetime(2026, 12, 14, 3, tzinfo=timezone.utc))
            self.assertEqual(sorted(os.listdir(folder)), ['2026-11-05.json', '2026-12-13.json', 'notes.txt'])

if __name__ == '__main__':
    unittest.main()
