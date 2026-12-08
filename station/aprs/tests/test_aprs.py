# NEDAP Ground Station (NGS) · station/aprs/tests/test_aprs.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of the NGS APRS decoder.

Run from station/aprs:  python3 -m unittest discover -s tests -v

Where the expected values come from (never from the code under test):
- the CRC catalogue: CRC-16/X.25 of the nine bytes "123456789" is 0x906E; and ISO 3309: the check register run over
  a frame and its FCS always ends at 0xF0B8;
- the AX.25 2.2 standard: address characters are ASCII shifted left one bit (worked out from the ASCII table
  below), a 0 is stuffed after five 1s, seven 1s abort a frame;
- our own transmitter (sim.py), which knows exactly which frames it sent.
Dire Wolf on the station (a Debian 13 package) is the reference for real recordings (test levels 3 and 4).
"""
import io
import json
import os
import random
import sys
import tempfile
import unittest
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), '..', 'common'))

from ngs_aprs import __main__ as cli  # noqa: E402
from ngs_aprs import afsk, ax25, compare, sim  # noqa: E402
from ngs_common import dsp, iq  # noqa: E402


class TestFrames(unittest.TestCase):
    def test_check_sequence_published_values(self):
        self.assertEqual(ax25.fcs(b'123456789'), 0x906E)
        for data in (b'', b'\x00', b'APRS test frame'):
            framed = ax25.with_fcs(data)
            c = 0xFFFF                                         # the register, without the final XOR
            for b in framed:
                for _ in range(8):
                    c = (c >> 1) ^ 0x8408 if (c ^ b) & 1 else c >> 1
                    b >>= 1
            self.assertEqual(c, 0xF0B8)
            self.assertTrue(ax25.fcs_ok(framed))
            self.assertFalse(ax25.fcs_ok(framed[:-1] + bytes([framed[-1] ^ 1])))

    def test_address_bytes(self):
        # 'A'=0x41, 'P'=0x50, 'R'=0x52, 'S'=0x53, ' '=0x20, each shifted left one bit
        self.assertEqual(ax25.encode_address('APRS'), bytes([0x82, 0xA0, 0xA4, 0xA6, 0x40, 0x40, 0x60]))
        # SSID 6 in bits 1-4, the last-address bit 0, the "repeated" bit 7
        self.assertEqual(ax25.encode_address('NA1SS', 6, last=True, repeated=True)[6], 0x80 | 0x60 | (6 << 1) | 1)
        with self.assertRaises(ValueError):
            ax25.encode_address('TOOLONG7')
        # AX.25 2.2, section 6.1.2: a command frame sets C (bit 7) on the destination and clears it on the source
        f = ax25.build('NGS1', 'APRS', b'')
        self.assertEqual((f[6], f[13]), (0x80 | 0x60, 0x60 | 1))

    def test_bit_stuffing_and_nrzi(self):
        bits = ax25.hdlc_bits(b'\xFF', flags_before=0, flags_after=0)
        self.assertEqual(bits, [1, 1, 1, 1, 1, 0, 1, 1, 1])       # a 0 after five 1s
        flag = ax25.hdlc_bits(b'', flags_before=1, flags_after=0)
        self.assertEqual(flag, [0, 1, 1, 1, 1, 1, 1, 0])          # 0x7E, least significant bit first
        self.assertEqual(ax25.hdlc_bits(b'\x82', 0, 0), [0, 1, 0, 0, 0, 0, 0, 1])   # 'A' << 1: the order shows
        self.assertEqual(ax25.nrzi_encode([0, 0, 1, 1, 0], level=1), [0, 1, 1, 1, 0])   # a 0 changes the tone

    def test_deframer_round_trip_and_abort(self):
        r = random.Random(1)
        for _ in range(200):
            info = bytes(r.randrange(256) for _ in range(r.randrange(0, 200)))
            frame = ax25.build('NGS1-7', 'APRS', info, path=('ARISS', 'WIDE2-1*')[:r.randrange(3)])
            bits = ax25.hdlc_bits(ax25.with_fcs(frame), flags_before=r.randrange(1, 4))
            junk = [r.randrange(2) for _ in range(r.randrange(50))]
            d = ax25.Deframer()
            got = [f for f in (d.push(b) for b in junk + bits + junk) if f is not None]
            self.assertEqual(got, [frame])
        bits = ax25.hdlc_bits(ax25.with_fcs(frame))
        mid = len(bits) // 2
        aborted = bits[:mid] + [1] * 7 + bits[mid:]
        d = ax25.Deframer()
        self.assertEqual([f for f in (d.push(b) for b in aborted) if f is not None], [])
        d = ax25.Deframer()
        for b in ax25.hdlc_bits(b'', flags_before=1, flags_after=0) + [1, 0, 1, 1, 0]:
            d.push(b)
        self.assertTrue(d.in_frame)
        for _ in range(7):                                        # seven 1s: the frame is abandoned
            d.push(1)
        self.assertFalse(d.in_frame)

    def test_lengths_and_endless_frames(self):
        longest = ax25.build('NGS1', 'APRS', b'x' * 256, path=tuple(f'WIDE{k}' for k in range(8)))
        self.assertEqual(len(longest), 328)                       # 10 x 7 + 2 + 256, without the FCS
        d = ax25.Deframer()
        got = [f for f in (d.push(b) for b in ax25.hdlc_bits(ax25.with_fcs(longest))) if f is not None]
        self.assertEqual(got, [longest])
        with self.assertRaises(ValueError):
            ax25.parse(longest + b'x')                            # one byte more than AX.25 allows
        d = ax25.Deframer()
        for b in ax25.hdlc_bits(b'', flags_before=1, flags_after=0) + [0] * 100000:
            d.push(b)
        self.assertLessEqual(len(d.bits), 8 * ax25.MAX_FRAME + 7)  # memory stays bounded
        self.assertEqual(d.stats['too_long'], 1)

    def test_text_form_is_one_line(self):
        f = ax25.parse(ax25.build('NGS1', 'APRS', b'>a\nNGS2>APRS:fake\x1b[2J\x7f\xe9'))
        self.assertEqual(f.tnc2(), 'NGS1>APRS:>a<0x0a>NGS2>APRS:fake<0x1b>[2J<0x7f><0xe9>')

    def test_parse_is_strict(self):
        good = ax25.build('NGS1-7', 'APRS', b'>hello', path=('RS0ISS*',))
        f = ax25.parse(good)
        self.assertEqual((f.source, f.destination, f.path, f.info), ('NGS1-7', 'APRS', ('RS0ISS*',), b'>hello'))
        self.assertEqual(f.tnc2(), 'NGS1-7>APRS,RS0ISS*:>hello')
        bad_control = bytearray(good)
        bad_control[21] = 0x13                                    # not a UI frame
        lower = bytearray(good)
        lower[0] = ord('a') << 1                                  # a lower-case letter in a callsign
        never_ends = bytearray(good)
        never_ends[20] &= 0xFE                                    # the last address not marked last
        for b in (bad_control, lower, never_ends, good[:10]):
            with self.assertRaises(ValueError):
                ax25.parse(bytes(b))


def traffic(n, r):
    out, t = [], 0.1
    for k in range(n):
        info = (':ISS test ' + ''.join(r.choice('ABCDEFGHIJ0123456789') for _ in range(r.randrange(10, 60)))).encode()
        f = ax25.build(f'NGS{k % 10}-{k % 16}', 'APRS', info, path=('ARISS',) if k % 2 else ())
        out.append((t, f))
        t += len(sim.levels(f)) / 1200.0 + 0.15
    return out, t + 0.3


def decode(audio, fs, chunk=None):
    d = afsk.Demodulator(fs)
    step = chunk or audio.size
    got = []
    for i in range(0, audio.size, step):
        got += d.process(audio[i:i + step])
    return got, d


class TestDemodulator(unittest.TestCase):
    def check(self, n=30, noise=0.0, seed=1, fs=48000, want=None, **kw):
        fr, dur = traffic(n, random.Random(seed))
        a = sim.audio(fr, fs, dur, noise=noise, rng=np.random.default_rng(seed), **kw)
        got, _ = decode(a, fs)
        sent = [f for _, f in fr]
        found = [g.raw for g in got]
        self.assertTrue(all(g in sent for g in found))             # never a frame that was not sent
        self.assertGreaterEqual(len(set(found)), n if want is None else want)
        return got, fr

    def test_clean_every_frame_at_its_time(self):
        got, fr = self.check()
        for g, (t0, f) in zip(got, fr):
            end = t0 + (len(sim.levels(f)) - 16) / 1200.0          # the first of the three closing flags
            self.assertLess(abs(g.time_s - end), 3 / 1200.0)       # reported as it ends

    def test_noise(self):
        self.check(noise=0.5)                                      # 3 dB over the whole 24 kHz band: all
        self.check(noise=0.7, want=25)                             # 0 dB: nearly all (30 of 30 on Dec 7, 2026)

    def test_twist_tone_error_and_clock_error(self):
        for kw in ({'twist_db': 6.0}, {'twist_db': -6.0}, {'tone_error_hz': 100.0}, {'tone_error_hz': -100.0},
                   {'baud_error_ppm': 25000}, {'baud_error_ppm': -25000}):
            self.check(noise=0.3, **kw)

    def test_strong_twist_needs_the_slicers(self):
        # 12 dB between the tones: one even-handed slicer got 4 of 30 here, the five slicers 27 (Dec 7, 2026)
        self.check(noise=0.3, twist_db=12.0, want=24)
        self.check(noise=0.3, twist_db=-12.0, want=20)

    def test_other_sample_rates(self):
        for fs in (22050, 24000, 44100):
            self.check(n=10, noise=0.3, fs=fs)

    def test_blocks_give_the_same_result(self):
        fr, dur = traffic(10, random.Random(4))
        a = sim.audio(fr, 48000, dur, noise=0.4, rng=np.random.default_rng(4))
        whole, _ = decode(a, 48000)
        for chunk in (1, 7, 1000, 4801, 48000):
            if chunk == 1:
                part = a[:48000 * 2]                               # slow: two seconds is enough
                w1, _ = decode(part, 48000)
                p1, _ = decode(part, 48000, chunk=1)
                self.assertEqual([(g.time_s, g.raw) for g in p1], [(g.time_s, g.raw) for g in w1])
                continue
            parts, _ = decode(a, 48000, chunk=chunk)
            self.assertEqual([(g.time_s, g.raw) for g in parts], [(g.time_s, g.raw) for g in whole], chunk)

    def test_empty_blocks(self):
        fr, dur = traffic(3, random.Random(9))
        a = sim.audio(fr, 48000, dur, rng=np.random.default_rng(9))
        d = afsk.Demodulator(48000)
        got = d.process(np.zeros(0, np.float32))
        for i in range(0, a.size, 48000):
            got += d.process(a[i:i + 48000]) + d.process(a[:0])
        self.assertEqual(len(got), 3)
        rx = dsp.FmReceiver(240000)
        self.assertEqual(rx.process(np.zeros(0, np.complex64)).size, 0)

    def test_a_quick_repeat_counts_twice(self):
        f = ax25.build('NGS1-7', 'APRS', b'>repeat')
        length = len(sim.levels(f)) / 1200.0
        for gap in (0.0, 0.3, 1.5):                              # the second starts this long after the first ends
            a = sim.audio([(0.1, f), (0.1 + length + gap, f)], 48000, 0.4 + 2 * length + gap,
                          rng=np.random.default_rng(10))
            got, _ = decode(a, 48000)
            self.assertEqual(len(got), 2, gap)

    def test_noise_alone_gives_nothing(self):
        rng = np.random.default_rng(5)
        got, d = decode(rng.normal(0, 0.5, 48000 * 120).astype(np.float32), 48000)
        self.assertEqual(got, [])

    def test_whole_chain_from_radio_samples(self):
        # FM at 240 kHz, 3.5 kHz of Doppler, noise, 8-bit samples as rtl_sdr writes them
        fr, dur = traffic(10, random.Random(6))
        a = sim.audio(fr, 48000, dur, noise=0.2, rng=np.random.default_rng(6))
        x = sim.fm(a, 48000, 240000, noise=0.2, rng=np.random.default_rng(7))
        x = x * np.exp(2j * np.pi * 3500 * np.arange(x.size) / 240000).astype(np.complex64)
        samples = iq.from_bytes(iq.to_bytes(0.7 * x, 'cu8'), 'cu8')
        rx = dsp.FmReceiver(240000)
        got, _ = decode(rx.process(samples), rx.audio_rate)
        self.assertEqual(sorted(g.raw for g in got), sorted(f for _, f in fr))


class TestCommandLine(unittest.TestCase):
    def test_count_file_and_comparison(self):
        fr, dur = traffic(5, random.Random(8))
        a = sim.audio(fr, 48000, dur, noise=0.2, rng=np.random.default_rng(8))
        with tempfile.TemporaryDirectory() as tmp:
            raw = os.path.join(tmp, 'rec.raw')
            with open(raw, 'wb') as f:
                f.write((np.clip(a / 2, -1, 1) * 32767).astype('<i2').tobytes())
            out = io.StringIO()
            stdout, sys.stdout = sys.stdout, out
            try:
                for _ in range(2):                                 # run twice: the day's count adds up
                    cli.main([raw, '--audio', '48000', '--count-to', tmp, '--start', '2026-12-24T23:59:58'])
            finally:
                sys.stdout = stdout
            files = sorted(os.listdir(os.path.join(tmp, 'iss', 'aprs')))
            counts = {}
            for name in files:
                with open(os.path.join(tmp, 'iss', 'aprs', name)) as f:
                    c = json.load(f)
                counts[c['date']] = c['packets']
            self.assertEqual(sum(counts.values()), 10)            # 5 frames, twice
            self.assertEqual(set(counts), {'2026-12-24', '2026-12-25'})   # frames after midnight go to the next day
            ours = compare.read(io.StringIO(out.getvalue()))
        def by_hand(k, f):                                         # the inputs of traffic(), not our tnc2()
            name = f'NGS{k % 10}' + (f'-{k % 16}' if k % 16 else '')
            info = f[14 + (7 if k % 2 else 0) + 2:].decode('ascii')   # after the addresses, control and PID
            return f'[0] {name}>APRS' + (',ARISS' if k % 2 else '') + ':' + info
        sent = '\n'.join(by_hand(k, f) for k, (_, f) in enumerate(fr))
        r = compare.compare(ours, compare.read(io.StringIO(sent + '\n' + sent + '\nDire Wolf version 1.7\n')))
        self.assertEqual((r['ours'], r['reference'], r['both']), (10, 10, 10))

    def run_cli(self, args):
        stdout, sys.stdout = sys.stdout, io.StringIO()
        stderr, sys.stderr = sys.stderr, io.StringIO()
        try:
            cli.main(args)
            return sys.stdout.getvalue(), sys.stderr.getvalue()
        finally:
            sys.stdout, sys.stderr = stdout, stderr

    def test_each_frame_goes_to_its_own_day(self):
        fr, dur = traffic(6, random.Random(11))
        a = sim.audio(fr, 48000, dur, rng=np.random.default_rng(11))
        # 16:59:57 at UTC-7 is 23:59:57 UTC; a frame is counted when it ends
        ends = [t0 + len(sim.levels(f)) / 1200.0 for t0, f in fr]
        self.assertTrue(all(abs(e - 3.0) > 0.05 for e in ends))  # none too near midnight to judge
        want = {'2026-12-24': sum(e < 3.0 for e in ends), '2026-12-25': sum(e > 3.0 for e in ends)}
        self.assertTrue(all(want.values()))
        with tempfile.TemporaryDirectory() as tmp:
            raw = os.path.join(tmp, 'rec.raw')
            with open(raw, 'wb') as f:
                f.write((np.clip(a / 2, -1, 1) * 32767).astype('<i2').tobytes())
            self.run_cli([raw, '--audio', '48000', '--count-to', tmp, '--start', '2026-12-24T16:59:57-07:00'])
            got = {}
            for name in os.listdir(os.path.join(tmp, 'iss', 'aprs')):
                with open(os.path.join(tmp, 'iss', 'aprs', name)) as f:
                    c = json.load(f)
                got[c['date']] = c['packets']
            self.assertEqual(got, want)

    def test_a_damaged_count_file_is_kept_aside(self):
        fr, dur = traffic(2, random.Random(12))
        a = sim.audio(fr, 48000, dur, rng=np.random.default_rng(12))
        for damage in ('[]', '{"date": "2026-12-24", "packets": null}', '', '{"date": "2026-12-24", "pac',
                       '{"date": "2026-12-23", "packets": 5}', '{"date": "2026-12-24", "packets": true}'):
            with tempfile.TemporaryDirectory() as tmp:
                folder = os.path.join(tmp, 'iss', 'aprs')
                os.makedirs(folder)
                with open(os.path.join(folder, '2026-12-24.json'), 'w') as f:
                    f.write(damage)
                raw = os.path.join(tmp, 'rec.raw')
                with open(raw, 'wb') as f:
                    f.write((np.clip(a / 2, -1, 1) * 32767).astype('<i2').tobytes())
                _, err = self.run_cli([raw, '--audio', '48000', '--count-to', tmp, '--start', '2026-12-24T12:00:00'])
                self.assertIn('damaged', err)
                with open(os.path.join(folder, '2026-12-24.json')) as f:
                    self.assertEqual(json.load(f), {'date': '2026-12-24', 'packets': 2})
                kept = [n for n in os.listdir(folder) if n.startswith('.damaged-')]
                self.assertEqual(len(kept), 1, damage)
                with open(os.path.join(folder, kept[0])) as f:
                    self.assertEqual(f.read(), damage)

    def test_a_wav_given_as_raw_audio_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'rec.raw')
            with wave.open(path, 'wb') as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(48000)
                w.writeframes(b'\0\0' * 4800)
            with self.assertRaises(SystemExit):
                self.run_cli([path, '--audio', '48000'])

    def test_comparison_ignores_how_stars_and_bytes_are_printed(self):
        ours = ax25.parse(ax25.build('NGS1-7', 'APRS', b'hi\r', path=('ARISS*', 'WIDE2-1*'))).tnc2()
        written_by_hand = ['[0.3] NGS1-7>APRS,ARISS,WIDE2-1*:hi<0x0d>',   # only the last repeater marked
                           '[0] NGS1-7>APRS,ARISS*,WIDE2-1*:hi\r',       # the byte as it is
                           'NGS1-7>APRS,ARISS,WIDE2-1:hi']                # a different frame
        r = compare.compare(compare.read([ours]), compare.read(written_by_hand))
        self.assertEqual((r['both'], r['only_reference'], r['only_ours']), (1, 2, 0))
        r = compare.compare(compare.read([ours, ours]), compare.read(written_by_hand))
        self.assertEqual((r['both'], r['only_reference'], r['only_ours']), (2, 1, 0))


if __name__ == '__main__':
    unittest.main()
