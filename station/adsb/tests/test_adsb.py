# NEDAP Ground Station (NGS) · station/adsb/tests/test_adsb.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of the NGS ADS-B decoder.

Run from station/adsb:  python3 -m unittest discover -s tests -v

Where the expected values come from (never from the code under test):
- the worked examples in J. Sun, "The 1090 Megahertz Riddle" (2nd ed., 2021): messages and their decoded values;
- the standard itself: one wrong bit anywhere must be repaired to the original;
- when installed, pyModeS (run as a separate program, never copied: it is GPL);
- our own transmitter (sim.py), which knows exactly which messages it sent and when;
- dump1090's sample recording (testfiles/modes1.bin, BSD-3-Clause), when present in station/testdata/.
"""
import io
import math
import os
import random
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), '..', 'common'))

from ngs_adsb import compare, demod, modes, sim  # noqa: E402
from ngs_common import iq  # noqa: E402

try:
    import pyModeS
    from pyModeS._altcode import altcode_to_altitude
    from pyModeS.util import crc as pymodes_crc
    HAVE_PYMODES = True
except ImportError:
    HAVE_PYMODES = False

SAMPLE_FILE = os.path.join(HERE, '..', '..', 'testdata', 'modes1.bin')

# The 1090 Megahertz Riddle, worked examples
IDENT = '8D4840D6202CC371C32CE0576098'                 # KLM1023
POS_EVEN = '8D40621D58C382D690C8AC2863A7'              # with the odd one: 52.2572°, 3.91937°, 38,000 ft
POS_ODD = '8D40621D58C386435CC412692AD6'
VEL_GS = '8D485020994409940838175B284F'                # 159.20 kt, track 182.88°, -832 ft/min
VEL_AS = '8DA05F219B06B6AF189400CBC33F'                # TAS 375 kt, heading 243.98°, -2304 ft/min


def b(h):
    return bytes.fromhex(h)


class TestMessages(unittest.TestCase):
    def test_checksum_of_the_book_examples(self):
        for h in (IDENT, POS_EVEN, POS_ODD, VEL_GS, VEL_AS):
            self.assertEqual(modes.syndrome(b(h)), 0, h)
            self.assertEqual(modes.df(b(h)), 17)
        self.assertEqual(modes.icao(b(IDENT)), 0x4840D6)

    def test_fields_of_the_book_examples(self):
        self.assertEqual(modes.callsign(b(IDENT))[0], 'KLM1023')
        self.assertEqual(modes.typecode(b(IDENT)), 4)
        e, o = modes.airborne_position(b(POS_EVEN)), modes.airborne_position(b(POS_ODD))
        self.assertEqual((e[0], e[1], o[1]), (38000, 0, 1))
        lat, lon = modes.cpr_global(e[2:], o[2:], even_is_newer=True)
        self.assertAlmostEqual(lat, 52.2572, places=4)
        self.assertAlmostEqual(lon, 3.91937, places=5)
        v = modes.velocity(b(VEL_GS))
        self.assertAlmostEqual(v['ground_speed'], 159.20, places=2)
        self.assertAlmostEqual(v['track'], 182.88, places=2)
        self.assertEqual(v['vertical_rate'], -832)
        v = modes.velocity(b(VEL_AS))
        self.assertEqual((v['airspeed'], v['airspeed_type'], v['vertical_rate']), (375, 'TAS', -2304))
        self.assertAlmostEqual(v['heading'], 243.98, places=2)

    def test_local_position_with_a_reference(self):
        # one message and a reference within 180 NM: the aircraft is where the book puts it (52.2572, 3.91937;
        # the odd message is two seconds older, so it is a little away)
        for h, odd in ((POS_EVEN, 0), (POS_ODD, 1)):
            p = modes.airborne_position(b(h))
            lat, lon = modes.cpr_local(p[2:], odd, 52.0, 4.0)
            self.assertAlmostEqual(lat, 52.2572, delta=0.01)
            self.assertAlmostEqual(lon, 3.91937, delta=0.02)

    def test_one_wrong_bit_is_repaired_anywhere(self):
        for h in (IDENT, VEL_GS):
            for i in range(5, 112):
                m = bytearray(b(h))
                m[i // 8] ^= 0x80 >> (i % 8)
                fixed, bit = modes.repair_one_bit(bytes(m))
                self.assertEqual((fixed, bit), (b(h), i))
        two = bytearray(b(IDENT))
        two[5] ^= 0x11                                  # two wrong bits: not one-bit repairable
        self.assertEqual(modes.repair_one_bit(bytes(two)), (None, None))

    def test_invalid_callsign_characters_stay_visible(self):
        me = (4 << 51)
        for k, code in enumerate([5, 0, 23, 0, 12, 0, 24, 0]):            # E # W # L # X #
            me |= code << (42 - 6 * k)
        self.assertEqual(modes.callsign(sim.extended_squitter(1, me))[0], 'E#W#L#X#')

    def test_bulk_syndromes_match(self):
        rng = np.random.default_rng(0)
        msgs = rng.integers(0, 256, (200, 14), dtype=np.uint8)
        bulk = modes.syndromes_array(msgs)
        self.assertEqual(list(bulk), [modes.syndrome(bytes(m)) for m in msgs])

    @unittest.skipUnless(HAVE_PYMODES, 'pyModeS not installed')
    def test_every_altitude_code_against_pymodes(self):
        for code in range(4096):
            ac13 = ((code & 0xFC0) << 1) | (code & 0x03F)            # the 13-bit form, with M = 0
            self.assertEqual(modes.altitude_12(code), altcode_to_altitude(ac13), hex(code))

    @unittest.skipUnless(HAVE_PYMODES, 'pyModeS not installed')
    def test_checksum_against_pymodes(self):
        rng = np.random.default_rng(9)
        for n in (7, 14):
            for m in rng.integers(0, 256, (300, n), dtype=np.uint8):
                self.assertEqual(modes.syndrome(bytes(m)), pymodes_crc(bytes(m).hex()))

    @unittest.skipUnless(HAVE_PYMODES, 'pyModeS not installed')
    def test_local_position_on_zone_boundaries_against_pymodes(self):
        r = random.Random(11)
        for _ in range(2000):
            ref = (round(r.uniform(-80, 80) * 2) / 2, round(r.uniform(-179, 179) * 2) / 2)   # whole/half degrees
            lat, lon = ref[0] + r.uniform(-1.5, 1.5), ref[1] + r.uniform(-1.5, 1.5)
            odd = r.randrange(2)
            msg = sim.extended_squitter(0xABC123, sim.airborne_position(30000, lat, lon, odd))
            want = pyModeS.decode(msg.hex(), reference=ref)
            got = modes.cpr_local(modes.airborne_position(msg)[2:], odd, *ref)
            self.assertAlmostEqual(got[0], want['latitude'], places=6, msg=str(ref))
            dlon = (got[1] - want['longitude'] + 180.0) % 360.0 - 180.0   # we wrap to -180..180; pyModeS does not
            self.assertAlmostEqual(dlon, 0.0, places=6, msg=str(ref))

    @unittest.skipUnless(HAVE_PYMODES, 'pyModeS not installed')
    def test_global_pairs_against_pymodes(self):
        # random CPR values: whatever we return, or refuse, pyModeS must agree
        r = random.Random(12)
        for _ in range(3000):
            e = sim.extended_squitter(0x111111, (11 << 51) | (sim.encode_altitude_12(30000) << 36)
                                      | (r.randrange(1 << 17) << 17) | r.randrange(1 << 17))
            o = sim.extended_squitter(0x111111, (11 << 51) | (sim.encode_altitude_12(30000) << 36) | (1 << 34)
                                      | (r.randrange(1 << 17) << 17) | r.randrange(1 << 17))
            ref = pyModeS.decode([e.hex(), o.hex()], timestamps=[1.0, 0.0])[0]
            got = modes.cpr_global(modes.airborne_position(e)[2:], modes.airborne_position(o)[2:], True)
            if ref.get('latitude') is None:
                self.assertIsNone(got)
            elif got is None:
                # we also refuse a pair whose older half lies beyond a pole; pyModeS looks only at the newer half
                self.assertGreater(abs(ref['latitude']), 89.0)
            else:
                self.assertAlmostEqual(got[0], ref['latitude'], places=9)
                self.assertAlmostEqual(got[1], ref['longitude'], places=9)

    @unittest.skipUnless(HAVE_PYMODES, 'pyModeS not installed')
    def test_random_messages_against_pymodes(self):
        r = random.Random(1)
        for _ in range(100):
            lat, lon, alt = r.uniform(-85, 85), r.uniform(-180, 180), r.randrange(0, 45000, 25)
            e = sim.extended_squitter(0xABC123, sim.airborne_position(alt, lat, lon, 0))
            o = sim.extended_squitter(0xABC123, sim.airborne_position(alt, lat, lon, 1))
            ref = pyModeS.decode([e.hex(), o.hex()], timestamps=[1.0, 0.0])[0]
            ours = modes.cpr_global(modes.airborne_position(e)[2:], modes.airborne_position(o)[2:], True)
            self.assertAlmostEqual(ours[0], ref['latitude'], places=9)
            self.assertAlmostEqual(ours[1], ref['longitude'], places=9)
            self.assertAlmostEqual(ours[0], lat, delta=2e-4)
            v = sim.extended_squitter(0x123456, sim.airborne_velocity(r.uniform(1, 600), r.uniform(0, 360),
                                                                      64 * r.randrange(-90, 90)))
            ref = pyModeS.decode([v.hex()], timestamps=[0.0])[0]
            got = modes.velocity(v)
            self.assertAlmostEqual(got['track'], ref['track'], places=6)
            self.assertEqual(int(got['ground_speed']), int(ref['groundspeed']))
            self.assertEqual(got['vertical_rate'], ref['vertical_rate'])


def traffic(n, r, aircraft=20, gap=200e-6):
    """n messages from a few aircraft, one every `gap` seconds with a random extra delay (the truth)."""
    out, t = [], 50e-6
    for k in range(n):
        me = sim.airborne_position(r.randrange(0, 40000, 25), r.uniform(-80, 80), r.uniform(-180, 180), k % 2)
        out.append((t + r.uniform(0, 30e-6), sim.extended_squitter(0x100000 + k % aircraft, me), 0.5))
        t += gap
    return out, t + 200e-6


def decode(x, fs, chunk=None, **kw):
    d = demod.Demodulator(fs, **kw)
    frames = []
    step = chunk or x.size
    for a in range(0, x.size, step):
        frames += d.process(x[a:a + step])
    return frames + d.flush(), d


class TestDemodulator(unittest.TestCase):
    def test_clean_signal_every_message_at_the_right_time(self):
        msgs, dur = traffic(300, random.Random(2))
        x = sim.signal(msgs, 2.4e6, dur, noise=0.0, rng=np.random.default_rng(2))
        frames, _ = decode(x, 2.4e6)
        frames.sort(key=lambda f: f.sample)       # an aircraft's first message is released with its second
        self.assertEqual([f.msg for f in frames], [m for _, m, _ in msgs])
        for f, (t0, _, _) in zip(frames, msgs):
            self.assertLess(abs(f.sample - t0 * 2.4e6), 0.3)        # start found within 0.3 sample (0.13 µs)
            self.assertIsNone(f.repaired_bit)

    def test_noisy_signal(self):
        # 14 dB signal-to-noise (amplitude 0.5, noise 0.07 per component): nearly every message, none invented
        msgs, dur = traffic(300, random.Random(3))
        x = sim.signal(msgs, 2.4e6, dur, noise=0.07, rng=np.random.default_rng(3))
        frames, _ = decode(x, 2.4e6)
        sent = [m for _, m, _ in msgs]
        found = sum(1 for f in frames if f.msg in sent)
        self.assertGreaterEqual(found, 285)
        self.assertEqual(sum(1 for f in frames if f.msg not in sent), 0)

    def test_carrier_offset_does_not_matter(self):
        msgs, dur = traffic(50, random.Random(4))
        x = sim.signal(msgs, 2.4e6, dur, noise=0.03, rng=np.random.default_rng(4), freq_offset_hz=150e3)
        frames, _ = decode(x, 2.4e6)
        self.assertEqual(len(frames), 50)

    def test_noise_alone_gives_nothing(self):
        rng = np.random.default_rng(5)
        x = (rng.normal(0, 0.05, 2_400_000) + 1j * rng.normal(0, 0.05, 2_400_000)).astype(np.complex64)
        frames, d = decode(x, 2.4e6, chunk=262144)
        self.assertEqual(frames, [])
        self.assertGreater(d.stats['candidates'], 0)                 # candidates were tried and all refused

    def test_chunks_give_the_same_result(self):
        # including block sizes that put a message start on a block edge (found in review, Dec 7, 2026)
        # and with no noise, where exact ties between neighbouring starts happen (found in review, Dec 7, 2026)
        for seed, noise in ((3, 0.05), (6, 0.05), (11, 0.05), (102, 0.0), (104, 0.0)):
            msgs, dur = traffic(30, random.Random(seed))
            x = sim.signal(msgs, 2.4e6, dur, noise=noise, rng=np.random.default_rng(seed))
            whole, _ = decode(x, 2.4e6)
            for chunk in (1, 17, 97, 128, 269, 293, 960, 4096):
                if chunk == 1 and seed != 3:
                    continue                                           # slow; once is enough
                parts, _ = decode(x, 2.4e6, chunk=chunk)
                self.assertEqual([(f.sample, f.msg) for f in parts], [(f.sample, f.msg) for f in whole],
                                 f'seed {seed}, chunk {chunk}')

    def test_the_one_minute_rules(self):
        # the rules called directly, at chosen times (fs = 2.4 MHz: 2.4e6 samples a second)
        fs = 2.4e6
        a = sim.extended_squitter(0x555555, sim.identification('A1'))
        b2 = sim.extended_squitter(0x555555, sim.identification('A2'))
        rep = bytearray(sim.extended_squitter(0x555555, sim.identification('A3')))
        rep[7] ^= 0x10
        rep = bytes(rep)
        fixed = sim.extended_squitter(0x555555, sim.identification('A3'))

        def at(sec):
            return sec * fs
        d = demod.Demodulator(fs)
        self.assertEqual(d._judge(a, at(0.0), 0.5), [])                         # held
        self.assertEqual([f.msg for f in d._judge(b2, at(60.0), 0.5)], [a, b2])  # exactly a minute: confirmed
        self.assertIsNotNone(d._judge_repaired(fixed, at(119.0), 0.5, 59))      # 59 s after the last exact one
        self.assertIsNone(d._judge_repaired(fixed, at(121.0), 0.5, 59))         # repairs do not refresh it

        d = demod.Demodulator(fs)
        d._judge(a, at(0.0), 0.5)
        self.assertEqual(d._judge(b2, at(60.001), 0.5), [])                     # too late: held afresh
        self.assertEqual(d.stats['held_dropped'], 1)                            # the first one is dropped
        self.assertEqual(d.stats['confirmed'], 0)

        d = demod.Demodulator(fs)                                               # between two prunes
        d._judge(a, at(0.0), 0.5)
        d._judge(sim.extended_squitter(0x666666, sim.identification('X')), at(55.0), 0.5)   # a prune at 55 s
        self.assertEqual(d._judge(b2, at(62.0), 0.5), [])                       # 62 s after the first: held afresh

        d = demod.Demodulator(fs)
        d._judge(a, at(0.0), 0.5)
        d._judge(b2, at(1.0), 0.5)                                              # confirmed at 1 s
        d._judge(a, at(50.0), 0.5)                                              # an exact one refreshes it
        self.assertIsNotNone(d._judge_repaired(fixed, at(109.0), 0.5, 59))      # 59 s after 50 s
        x = sim.extended_squitter(0x666666, sim.identification('X'))
        for sec in (110.0, 180.0, 250.0):                                       # over a minute apart: never confirmed
            self.assertEqual(d._judge(x, at(sec), 0.5), [])
        self.assertNotIn(0x555555, d.confirmed)                                 # forgotten a minute after 50 s
        self.assertEqual(d.stats['held_dropped'], 2)                            # each older one dropped
        self.assertNotIn(0x666666, d.confirmed)
        d.flush()
        self.assertEqual(d.stats['held_dropped'], 3)                            # and the last, at the end

    def test_an_aircraft_is_confirmed_by_two_exact_messages(self):
        one = sim.extended_squitter(0x777777, sim.identification('NGS1'))
        x = sim.signal([(100e-6, one, 0.5)], 2.4e6, 400e-6, noise=0.0)
        frames, d = decode(x, 2.4e6)
        self.assertEqual(frames, [])                                  # one message alone: held, then dropped
        two = sim.extended_squitter(0x777777, sim.identification('NGS2'))
        x = sim.signal([(100e-6, one, 0.5), (300e-6, two, 0.5)], 2.4e6, 600e-6, noise=0.0)
        frames, d = decode(x, 2.4e6)
        self.assertEqual([f.msg for f in frames], [one, two])         # the held one is released, in order
        self.assertEqual(d.stats['confirmed'], 1)

    def test_weaker_messages_need_a_confirmed_aircraft(self):
        icao = 0x4840D6
        ok = [sim.all_call_reply(icao), sim.extended_squitter(icao, sim.identification('NGS1'))]
        bad = bytearray(sim.extended_squitter(icao, sim.identification('NGS2')))
        bad[6] ^= 0x04                                                # one wrong bit
        with_ic = bytearray(sim.all_call_reply(icao))
        with_ic[-1] ^= 0x05                                           # DF 11 replying to interrogator 5
        for weak in (bytes(bad), bytes(with_ic)):
            x = sim.signal([(100e-6, weak, 0.5)], 2.4e6, 400e-6, noise=0.0)
            self.assertEqual(decode(x, 2.4e6)[0], [])                 # unconfirmed: refused
            x = sim.signal([(100e-6, ok[0], 0.5), (300e-6, ok[1], 0.5), (500e-6, weak, 0.5)], 2.4e6, 800e-6,
                           noise=0.0)
            frames, d = decode(x, 2.4e6)
            self.assertEqual(len(frames), 3)
        self.assertEqual(modes.callsign(decode(sim.signal(
            [(100e-6, ok[0], 0.5), (300e-6, ok[1], 0.5), (500e-6, bytes(bad), 0.5)], 2.4e6, 800e-6, noise=0.0),
            2.4e6)[0][2].msg)[0], 'NGS2')                              # repaired to what was sent

    @unittest.skipUnless(HAVE_PYMODES, 'pyModeS not installed')
    def test_address_in_parity_replies_are_never_accepted(self):
        icao = 0x4840D6
        dl = sim.altitude_reply(icao)
        self.assertEqual(pyModeS.decode(dl.hex())['icao'], '4840D6')  # the message layer finds the hidden address
        self.assertEqual(modes.icao(dl), icao)                        # as pyModeS does
        ok = [sim.all_call_reply(icao), sim.all_call_reply(icao)]
        x = sim.signal([(100e-6, ok[0], 0.5), (300e-6, ok[1], 0.5), (500e-6, dl, 0.5)], 2.4e6, 800e-6, noise=0.0)
        self.assertEqual([f.df for f in decode(x, 2.4e6)[0]], [11, 11])   # but the decoder never accepts it

    def test_no_phantoms_from_noise_and_impulses(self):
        # 5 s of noise with random 0.5 µs impulses, and 300 aircraft already confirmed (the case the review found)
        rng = np.random.default_rng(13)
        fs = 2.4e6
        for _ in (1,):
            d = demod.Demodulator(fs)
            d.confirmed = {0x100000 + 7919 * i: 0.0 for i in range(300)}
            got = []
            for sec in range(5):
                x = (rng.normal(0, 0.05, int(fs)) + 1j * rng.normal(0, 0.05, int(fs))).astype(np.complex64)
                for at in rng.integers(0, x.size - 2, 20000):
                    x[at:at + 1] += 0.4
                for a in range(0, x.size, 262144):
                    got += d.process(x[a:a + 262144])
                for addr in d.confirmed:
                    d.confirmed[addr] = (d.base + 0.0) / fs                # keep them confirmed throughout
            self.assertEqual(got, [])

    def test_two_mhz(self):
        msgs, dur = traffic(100, random.Random(7))
        x = sim.signal(msgs, 2.0e6, dur, noise=0.03, rng=np.random.default_rng(7))
        frames, _ = decode(x, 2.0e6)
        # 2 MHz is weaker: when a message starts half a sample off, each bit straddles two samples evenly
        # (78 of 100 on Dec 7, 2026). The station runs at 2.4 MHz.
        self.assertGreaterEqual(len(frames), 75)
        sent = {m for _, m, _ in msgs}
        self.assertTrue(all(f.msg in sent for f in frames))

    @unittest.skipUnless(os.path.exists(SAMPLE_FILE), 'modes1.bin not in station/testdata (see its README)')
    def test_dump1090_sample_recording(self):
        d = demod.Demodulator(2.0e6)
        frames = []
        for chunk in iq.read_file(SAMPLE_FILE, 'cu8', 65536):
            frames += d.process(chunk)
        frames += d.flush()
        # a regression guard, not proof (265 on Dec 7, 2026): the proof is readsb on the station (test level 4)
        self.assertGreaterEqual(len(frames), 250)
        for f in frames:
            if f.df in (11, 17, 18):
                self.assertEqual(modes.syndrome(f.msg) & (0xFFFF80 if f.df == 11 else 0xFFFFFF), 0)
        if HAVE_PYMODES:                                               # every field as pyModeS reads it
            ref = pyModeS.decode([f.msg.hex() for f in frames], timestamps=[i * 1e-3 for i in range(len(frames))])
            for f, r in zip(frames, ref):
                self.assertEqual(f.df, r['df'])
                if f.df == 17 and 9 <= modes.typecode(f.msg) <= 18:
                    self.assertEqual(modes.airborne_position(f.msg)[0], r['altitude'])
                if f.df == 17 and modes.typecode(f.msg) == 19:
                    self.assertEqual(modes.velocity(f.msg)['vertical_rate'], r['vertical_rate'])


class TestCompare(unittest.TestCase):
    def test_counts(self):
        ours = compare.read_avr(io.StringIO('*8D4840D6202CC371C32CE0576098;\n*5D4840D6A1B2C3;\nnoise\n'))
        ref = compare.read_avr(io.StringIO('@0000001A2B3C8D4840D6202CC371C32CE0576098;\n'
                                           '*8D485020994409940838175B284F;\n'))
        r = compare.compare(ours, ref)
        self.assertEqual((r['ours'], r['reference'], r['both']), (2, 2, 1))
        self.assertEqual(r['only_ours_by_df'], {11: 1})
        self.assertEqual(r['only_reference_by_df'], {17: 1})
        self.assertAlmostEqual(r['share_of_reference_found'], 0.5)


if __name__ == '__main__':
    unittest.main()
