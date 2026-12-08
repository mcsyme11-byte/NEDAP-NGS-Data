# NEDAP Ground Station (NGS) · station/meteor/tests/test_meteor.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of the NGS Meteor-M LRPT receiver (demodulator and frames).

Run from station/meteor:  python3 -m unittest discover -s tests -v

Where the expected values come from (never from the code under test):
- the theory of QPSK in noise (bit error rate 0.5 erfc(sqrt(Es / 2 N0)) per rail) and of the root-raised-cosine
  pulse (a filter matched to itself has no intersymbol interference);
- our own transmitter, which knows the frames, the Doppler, the clock error and the noise it put in;
- the signal described in ccsds-meteor-lrpt-receiver's signal-spec.md (read from SatDump 1.2.2, confirmed on a real
  Meteor-M N2-4 pass): offset QPSK, NRZ-M, G1 then G2 uninverted, Reed-Solomon in the conventional basis.
Real recordings and SatDump beside ours are for the station (test levels 3 and 4).
"""
import io
import os
import random
import struct
import sys
import unittest
from math import erfc, sqrt

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), '..', 'ccsds'))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), '..', 'common'))

from ngs_ccsds import coding as C  # noqa: E402
from ngs_ccsds import frames as F  # noqa: E402
from ngs_meteor import msumr as M  # noqa: E402
from ngs_meteor import packets as P  # noqa: E402
from ngs_meteor import qpsk as Q  # noqa: E402
from ngs_meteor import sim as S  # noqa: E402
from ngs_meteor import receive as R  # noqa: E402

FS = 288000.0


def transmission(n_frames, seed, offset=True, nrzm=True, dual=False, **channel):
    """CADUs as a Meteor (or plain CCSDS) transmitter sends them: the frames, and the radio samples."""
    rng = np.random.default_rng(seed)
    datas = [rng.integers(0, 256, 892, dtype=np.uint8).tobytes() for _ in range(n_frames)]
    bits = np.unpackbits(np.frombuffer(b''.join(F.build(d, dual=dual) for d in datas), dtype=np.uint8))
    if nrzm:
        bits = C.nrzm_encode(bits)
    code = C.encode(bits, invert_g2=not nrzm)
    drift = channel.pop('drift', 0.0)
    x = Q.modulate(code, FS, rng=rng, offset=offset, **channel)
    if drift:                                         # the Doppler shift changing at drift Hz a second
        t = np.arange(x.size) / FS
        x = (x * np.exp(1j * np.pi * drift * t ** 2)).astype(np.complex64)
    return datas, x


def receive(x, offset=True, nrzm=True, dual=False, chunked=False, block=20000, fs=FS, shift=0.0):
    rx = R.Receiver(nrzm=nrzm, dual=dual, invert_g2=not nrzm)
    got = []
    if chunked:
        d = Q.Demodulator(fs, offset=offset, shift_hz=shift)
        d.chunk, d.overlap = int(2.0 * d.fs), int(0.5 * d.fs)      # shorter chunks, so a short test has joins
        for i in range(0, x.size, 1 << 17):
            got += rx.process(d.process(x[i:i + (1 << 17)]))
        got += rx.process(d.flush())
    else:
        z = Q.demodulate(x, FS, offset=offset)
        for i in range(0, z.size, block):
            got += rx.process(z[i:i + block])
    return got + rx.flush(), rx


def good(got, datas):
    ok = [g.data for g in got if g.ok]
    return sum(d in ok for d in datas)


class TestDemodulator(unittest.TestCase):
    def test_rrc_has_no_intersymbol_interference(self):
        h = Q.rrc_taps(4, 0.5)
        self.assertAlmostEqual(float(np.sum(h ** 2)), 1.0, places=9)
        rc = np.convolve(h, h)
        c = (rc.size - 1) // 2
        at_symbols = rc[c + 4 * np.arange(-6, 7)]
        self.assertAlmostEqual(float(at_symbols[6]), 1.0, places=3)
        self.assertLess(float(np.max(np.abs(np.delete(at_symbols, 6)))), 2e-3)

    def test_bit_errors_match_theory(self):
        for offset in (False, True):
            for es_n0 in (6.0, 9.0):
                rng = np.random.default_rng(1)
                code = rng.integers(0, 2, 2 * 60000).astype(np.uint8)
                x = Q.modulate(code, FS, freq_hz=-1800, phase=0.4, timing=0.3, clock_ppm=30, snr_db=es_n0,
                               rng=rng, offset=offset)
                z = Q.demodulate(x, FS, offset=offset)
                best = 1.0
                for way in R.WAYS + [(s, r + 2, st) for s, r, st in R.WAYS]:   # the reading that matches
                    h = (Q.serial(z[4000:24000], *way) < 0).astype(np.uint8)
                    for lag in range(3970, 4060):
                        best = min(best, float(np.mean(h != code[lag:lag + h.size])))
                theory = 0.5 * erfc(sqrt(10 ** (es_n0 / 10) / 2))               # per rail, with Es/2 each
                self.assertLess(best, theory * 1.3, (offset, es_n0))
                self.assertGreater(best, theory * 0.7, (offset, es_n0))

    def test_frequency_and_clock_tracking(self):
        rng = np.random.default_rng(2)
        code = rng.integers(0, 2, 2 * 72000 * 12).astype(np.uint8)
        x = Q.modulate(code, FS, freq_hz=-2100, snr_db=2.5, clock_ppm=-40, rng=rng).astype(np.complex128)
        t = np.arange(x.size) / FS
        x = x * np.exp(1j * np.pi * 30.0 * t ** 2)                         # Doppler moving 30 Hz a second
        blen = int(Q.BLOCK * FS / Q.SYMBOL_RATE)
        edges = np.linspace(0, x.size, x.size // blen + 1).astype(int)
        centres = (edges[:-1] + edges[1:]) / 2
        f, _, locked = Q.carrier_track(x, FS, edges, 8000.0)
        self.assertTrue(locked.all())
        err = f - (-2100 + 30.0 * centres / FS)
        self.assertLess(float(np.sqrt(np.mean(err ** 2))), 2.0)
        self.assertLess(float(np.max(np.abs(err))), 10.0)
        # a pass's Doppler curve (an S, here squeezed): the rate of change grows from about 5 to 30 Hz a second
        x = Q.modulate(code, FS, snr_db=4.0, rng=rng).astype(np.complex128)
        t = np.arange(x.size) / FS
        edges = np.linspace(0, x.size, x.size // blen + 1).astype(int)
        centres = (edges[:-1] + edges[1:]) / 2
        doppler = 240.0 * np.tanh((t - 12.0) / 8.0)
        x = x * np.exp(2j * np.pi * np.cumsum(doppler) / FS)
        f, _, locked = Q.carrier_track(x, FS, edges, 8000.0)
        self.assertTrue(locked.all())
        err = f - 240.0 * np.tanh((centres / FS - 12.0) / 8.0)
        self.assertLess(float(np.sqrt(np.mean(err ** 2))), 2.0)
        self.assertLess(float(np.max(np.abs(err))), 8.0)
        clean = Q.modulate(code[:2 * 72000 * 3], FS, clock_ppm=50, rng=rng)
        y = np.convolve(clean, Q.rrc_taps(FS / Q.SYMBOL_RATE), mode='same')
        e = np.linspace(0, clean.size, 4).astype(int)
        rates = Q.symbol_clock(y * y, FS, Q.SYMBOL_RATE, e, True)
        np.testing.assert_allclose(rates / Q.SYMBOL_RATE - 1, 50e-6, atol=3e-6)


class TestReceiver(unittest.TestCase):
    def test_meteor_frames_in_noise_with_doppler(self):
        datas, x = transmission(45, 3, freq_hz=-2100, phase=0.7, timing=0.3, clock_ppm=25, snr_db=3.0, drift=25.0)
        got, rx = receive(x)
        self.assertEqual(good(got, datas), 45)
        self.assertEqual(rx.stats['way_changes'], 1)

    def test_every_start_phase_and_timing(self):
        for phase in (0.0, 1.6, 3.1, 4.7):
            for timing in (0.0, 0.5):
                datas, x = transmission(8, 4, freq_hz=900, phase=phase, timing=timing, snr_db=6.0)
                got, _ = receive(x)
                self.assertEqual(good(got, datas), 8, (phase, timing))

    def test_rails_swapped(self):
        # I and Q exchanged in the receiver. For offset QPSK that is the same as the other rail leading, which the
        # search covers anyway; for QPSK it needs the swap
        datas, x = transmission(8, 5, freq_hz=900, phase=0.3, snr_db=6.0)
        got, _ = receive(1j * np.conj(x))
        self.assertEqual(good(got, datas), 8)
        datas, x = transmission(8, 5, offset=False, nrzm=False, dual=True, freq_hz=900, phase=0.3, snr_db=6.0)
        got, _ = receive(1j * np.conj(x), offset=False, nrzm=False, dual=True)
        self.assertEqual(good(got, datas), 8)

    def test_join_turns_and_shifts(self):
        # the joining itself: chunks whose samples come out a quarter turn round, and one sample along
        rng = np.random.default_rng(9)
        stream = (rng.normal(size=400000) + 1j * rng.normal(size=400000))
        d = Q.Demodulator(FS)
        d.chunk, d.overlap = 100000, 20000                                   # in samples of the radio
        step = 2 * Q.SYMBOL_RATE / FS                                        # demodulator samples per radio sample
        calls = []

        def fake(x, fs, rate, offset=True, hint=None, state=None):
            k = len(calls)
            calls.append(k)
            start = int(k * d.chunk * step) + (1 if k % 2 else 0)            # every other chunk one sample along
            state.update(f_est=np.zeros(1), rate_est=np.zeros(1), centres=np.zeros(1), locked=np.ones(1, bool))
            return stream[start:start + int(x.size * step)] * (1j ** k)      # and a quarter turn more each time
        d.demod = fake
        x = np.zeros(int(3.5 * d.chunk), np.complex64)
        out = np.concatenate([d.process(x), d.flush()])
        self.assertGreater(len(calls), 2)
        self.assertEqual(d.stats['joins_failed'], 0)
        lag = int(np.argmax(np.abs(np.correlate(stream[:5000], out[:1000]))))
        self.assertTrue(np.allclose(out, stream[lag:lag + out.size]))        # one stream, no seam, no turn

    def test_chunks_join_without_a_seam(self):
        datas, x = transmission(80, 6, freq_hz=-2500, phase=0.2, timing=0.1, clock_ppm=-40, snr_db=3.0, drift=-30.0)
        got, rx = receive(x, chunked=True)
        self.assertEqual(good(got, datas), 80)                              # about 9 s: four joins
        self.assertEqual(rx.stats['way_changes'], 1)

    def test_signal_after_noise_and_a_fade(self):
        # a pass starts in noise (acquisition must wait for the signal), and fades out and back (the carrier is lost
        # and found again)
        rng = np.random.default_rng(10)
        datas, x = transmission(60, 10, freq_hz=-1800, phase=0.5, timing=0.2, clock_ppm=15, snr_db=5.0, drift=20.0)
        noise = lambda n: (0.7 * (rng.normal(size=n) + 1j * rng.normal(size=n))).astype(np.complex64)  # noqa: E731
        fade = slice(int(3.0 * FS), int(5.5 * FS))
        x = x.copy()
        x[fade] = noise(fade.stop - fade.start)
        got, _ = receive(np.concatenate([noise(int(2.0 * FS)), x]))
        # frames wholly outside the fade (about 3 s / 0.114 s = 26 before it, and those after it) all come back
        sent_before, sent_after = datas[:24], datas[50:]
        self.assertEqual(good(got, sent_before), len(sent_before))
        self.assertEqual(good(got, sent_after), len(sent_after))

    def test_the_marker_as_published(self):
        published = np.unpackbits(np.frombuffer(bytes.fromhex('03B10B02F33D2076'), dtype=np.uint8))
        self.assertTrue(np.array_equal(R.encoded_marker(True, False), published[12:]))   # its last 52 code bits

    def test_a_high_sample_rate_tuned_off_the_signal(self):
        # 1.024 MS/s (common for rtl_sdr), the signal 150 kHz from where the radio was tuned, the noise across it all
        fs = 1024000.0
        rng = np.random.default_rng(12)
        datas = [rng.integers(0, 256, 892, dtype=np.uint8).tobytes() for _ in range(40)]
        bits = np.unpackbits(np.frombuffer(b''.join(F.build(d, dual=False) for d in datas), dtype=np.uint8))
        x = Q.modulate(C.encode(C.nrzm_encode(bits), invert_g2=False), fs, freq_hz=150000 - 1700, snr_db=4.0,
                       clock_ppm=20, rng=rng)
        x[int(1.0 * fs)] = np.nan                                            # must not stay in the filter
        got, _ = receive(x, chunked=True, fs=fs, shift=150000.0)
        self.assertEqual(good(got, datas), 40)

    def test_silence_and_bad_samples(self):
        datas, x = transmission(80, 13, freq_hz=-1500, phase=0.4, snr_db=6.0)
        x = x.copy()
        # 3.1 s of exact zeros (a dropout), so one whole chunk (2 to 4.5 s) is silence
        x[int(1.9 * FS):int(5.0 * FS)] = 0
        x[int(7.0 * FS)] = np.nan + 1j * np.inf                              # and one sample that is not a number
        got, _ = receive(x, chunked=True)
        self.assertEqual(good(got, datas[:15]), 15)                         # before the dropout
        # and from about 1.5 s after it (the carrier is acquired again in about 1.1 s): nothing poisoned
        self.assertEqual(good(got, datas[57:]), len(datas) - 57)

    def test_chunked_start_in_noise_and_a_phase_jump(self):
        datas, x = transmission(70, 14, freq_hz=2200, phase=0.1, snr_db=5.0, drift=-20.0)
        rng = np.random.default_rng(14)
        noise = (0.7 * (rng.normal(size=int(3 * FS)) + 1j * rng.normal(size=int(3 * FS)))).astype(np.complex64)
        x = x.copy()
        x[int(4.0 * FS):] *= np.complex64(1j)                                # the carrier jumps a quarter turn
        got, rx = receive(np.concatenate([noise, x]), chunked=True)
        self.assertGreaterEqual(good(got, datas), 70 - 4)                   # at most the frames around the jump
        self.assertGreaterEqual(rx.stats['way_changes'], 2)

    def test_chunked_plain_qpsk(self):
        datas, x = transmission(40, 15, offset=False, nrzm=False, dual=True, freq_hz=-900, phase=2.0, snr_db=4.0)
        got, _ = receive(x, offset=False, nrzm=False, dual=True, chunked=True)
        self.assertEqual(good(got, datas), 40)

    def test_plain_ccsds_qpsk(self):
        datas, x = transmission(30, 7, offset=False, nrzm=False, dual=True, freq_hz=1500, phase=1.0, clock_ppm=60,
                                snr_db=3.0)
        got, _ = receive(x, offset=False, nrzm=False, dual=True)
        self.assertEqual(good(got, datas), 30)

    def test_noise_alone_gives_no_frames(self):
        rng = np.random.default_rng(8)
        x = (rng.normal(size=int(FS * 5)) + 1j * rng.normal(size=int(FS * 5))).astype(np.complex64)
        got, _ = receive(x)
        self.assertEqual([g for g in got if g.ok], [])


def jpeg_strip(pixels, quality):
    """A 112 x 8 greyscale strip through libjpeg (Pillow): its quantization table, the scan's bits with JPEG's byte
    stuffing removed (as Meteor sends them), and libjpeg's own decode. An oracle independent of msumr.py."""
    from PIL import Image
    b = io.BytesIO()
    Image.fromarray(pixels, 'L').save(b, 'JPEG', quality=quality, optimize=False)
    data = b.getvalue()
    q = np.array(Image.open(io.BytesIO(data)).quantization[0])
    i = 2
    while True:
        marker, length = data[i + 1], struct.unpack('>H', data[i + 2:i + 4])[0]
        if marker == 0xDA:
            scan = data[i + 2 + length:]
            break
        i += 2 + length
    scan = scan[:scan.rfind(b'\xff\xd9')].replace(b'\xff\x00', b'\xff')
    return q, scan, np.array(Image.open(io.BytesIO(data)))


class TestPackets(unittest.TestCase):
    def setUp(self):
        r = random.Random(1)
        self.sent = [(r.choice([64, 65, 66, 70]), i % 16384,
                      bytes(r.randrange(256) for _ in range(r.choice([1, 5, 100, 881, 882, 883, 2000, 3000]))))
                     for i in range(300)]
        self.vcdus = [P.parse_vcdu(v) for v in S.vcdus([S.space_packet(*p) for p in self.sent], counter=16777200)]

    def test_round_trip(self):
        got = P.packets(self.vcdus)                  # packets spanning VCDUs, headers split, the counter wrapping
        self.assertEqual([(g.apid, g.seq, g.data) for g in got], self.sent)
        v = self.vcdus[0]
        self.assertEqual((v.version, v.vcid, v.counter), (1, 5, 16777200))

    def test_a_lost_vcdu_never_splices_packets(self):
        for lost in (3, 40, 41, 200):
            d = P.Demux()
            out = []
            for i, v in enumerate(self.vcdus):
                if i != lost:
                    out += d.process(v)
            sent = set(self.sent)
            self.assertTrue(all((g.apid, g.seq, g.data) in sent for g in out), lost)
            self.assertGreaterEqual(len(out), len(self.sent) - 3)    # only those the lost bytes touched
            self.assertEqual(d.stats['gaps'], 1)

    def test_other_channels_and_bad_pointers(self):
        other = [P.parse_vcdu(v) for v in S.vcdus([S.space_packet(64, 1, b'x' * 50)], vcid=6)]
        self.assertEqual(P.packets(other), [])
        # frames in order, but a packet that says it is longer than it is: dropped, and the next one is still read
        liar = bytearray(S.space_packet(64, 7, b'a' * 1000))
        liar[4:6] = (1499).to_bytes(2, 'big')                       # claims 1500 data bytes
        good_one = S.space_packet(65, 8, b'b' * 30)
        zone1 = bytes(liar[:882])
        zone2 = bytes(liar[882:]) + good_one
        zone2 += b'\x55' * (882 - len(zone2))
        vs = [P.parse_vcdu(S.vcdu(5, 0, 0, zone1)), P.parse_vcdu(S.vcdu(5, 1, len(liar) - 882, zone2))]
        d = P.Demux()
        got = d.process(vs[0]) + d.process(vs[1])
        self.assertEqual([(g.apid, g.data) for g in got], [(65, b'b' * 30)])
        self.assertEqual(d.stats['dropped'], 1)
        bad = P.parse_vcdu(S.vcdu(5, 0, 900, b'\0' * P.ZONE))
        d = P.Demux()
        self.assertEqual(d.process(bad), [])
        self.assertEqual(d.stats['bad_pointer'], 1)


class TestImages(unittest.TestCase):
    def test_tables_against_libjpeg(self):
        blank = np.zeros((8, 112), np.uint8)
        for qf in list(range(49, 101)) + [25, 40]:            # where libjpeg's integer arithmetic agrees exactly
            np.testing.assert_array_equal(jpeg_strip(blank, qf)[0], M.quant_table(qf), err_msg=str(qf))
        self.assertEqual(list(M.ZIGZAG[:10]), [0, 1, 8, 16, 9, 2, 3, 10, 17, 24])   # T.81 Figure A.6
        self.assertEqual(list(M.ZIGZAG[-3:]), [55, 62, 63])

    def test_segments_against_libjpeg(self):
        rng = np.random.default_rng(1)
        y, x = np.mgrid[0:8, 0:112]
        for qf in (55, 77, 90, 100):
            img = (128 + 60 * np.sin(x / 7.0) + 40 * np.cos(y / 3.0) + rng.normal(0, 15, (8, 112)))
            img = img.clip(0, 255).astype(np.uint8)
            _, scan, ref = jpeg_strip(img, qf)
            blocks, n = M.decode_blocks(scan, qf)
            self.assertEqual(n, 14)
            ours = np.concatenate(list(blocks), axis=1).astype(int)
            self.assertLessEqual(int(np.abs(ours - ref.astype(int)).max()), 1)     # rounding in the inverse DCT
            blocks, n = M.decode_blocks(scan[:len(scan) // 2], qf)                 # cut short: the blocks before
            self.assertTrue(0 < n < 14)
            np.testing.assert_array_equal(np.concatenate(list(blocks[:n]), axis=1), ours[:, :8 * n])

    def test_images_from_vcdus(self):
        # three channels and telemetry, 43 packets a scan with one count, starting just before the count wraps
        rng = np.random.default_rng(2)
        scans, qf = 4, 80
        y, x = np.mgrid[0:8 * scans, 0:M.WIDTH]
        pictures = {a: (128 + 80 * np.sin(x / (40.0 + 9 * a)) * np.cos(y / 9.0) + rng.normal(0, 6, x.shape))
                    .clip(0, 255).astype(np.uint8) for a in (64, 65, 66)}
        expect = {a: np.zeros_like(p) for a, p in pictures.items()}
        raw, seq = [], 16384 - 60
        for sc in range(scans):
            for a in (64, 65, 66):
                for k in range(14):
                    strip = pictures[a][8 * sc:8 * sc + 8, 112 * k:112 * k + 112]
                    _, scan, ref = jpeg_strip(strip, qf)
                    expect[a][8 * sc:8 * sc + 8, 112 * k:112 * k + 112] = ref
                    head = (1).to_bytes(2, 'big') + (36000000 + 1333 * sc).to_bytes(4, 'big') + b'\0\0'
                    raw.append(S.space_packet(a, seq % 16384, head + bytes([14 * k, 0, 0, 0xFF, 0xF0, qf]) + scan))
                    seq += 1
            raw.append(S.space_packet(70, seq % 16384, b'\0' * 56))
            seq += 1
        vcdus = [P.parse_vcdu(v) for v in S.vcdus(raw)]
        imager = M.Imager()
        for p in P.packets(vcdus):
            imager.add(p)
        self.assertEqual(imager.stats, {'segments': 3 * 14 * scans, 'invalid': 0, 'misplaced': 0})
        for a in (64, 65, 66):
            img, got = imager.image(a)
            self.assertTrue(got.all())
            self.assertLessEqual(int(np.abs(img.astype(int) - expect[a].astype(int)).max()), 1)
        self.assertIsNone(imager.image(67))
        rgb = imager.composite(65, 65, 64)                     # lined up by time: rows match each channel's
        self.assertEqual(rgb.shape, (8 * scans, M.WIDTH, 3))
        np.testing.assert_array_equal(rgb[..., 2], imager.image(64)[0])
        np.testing.assert_array_equal(rgb[..., 0], imager.image(65)[0])
        # a VCDU lost: only the segments it touched are missing, and nothing lands in the wrong place
        imager = M.Imager()
        for p in P.packets(vcdus[:20] + vcdus[21:]):
            imager.add(p)
        self.assertEqual(imager.stats['misplaced'], 0)
        for a in (64, 65, 66):
            img, got = imager.image(a)
            ok = np.repeat(np.repeat(got, 8, axis=0), 8, axis=1)
            self.assertLessEqual(int(np.abs(img.astype(int) - expect[a].astype(int))[ok].max()), 1)
        missing = sum(int((~imager.image(a)[1]).sum()) for a in (64, 65, 66)) // 14     # in segments
        self.assertTrue(1 <= missing <= 2 + 882 // 150, missing)   # those the lost 882 bytes held, and the one split


TESTDATA = os.path.join(os.path.dirname(HERE), '..', 'testdata')


class TestRealRecording(unittest.TestCase):
    """Test level 3: a real Meteor-M N2-4 pass (station/testdata/README.md; fetch.py downloads it)."""

    def test_against_satdump(self):
        rec = os.path.join(TESTDATA, 'meteor-n2-4-2.4s.cu8')
        ref = os.path.join(TESTDATA, 'meteor-n2-4-satdump.cadu')
        if not (os.path.exists(rec) and os.path.exists(ref)):
            self.skipTest('the recording is not here: python3 station/testdata/fetch.py')
        from ngs_common import iq
        from ngs_meteor import compare
        d = Q.Demodulator(1024000.0, shift_hz=150000.0)
        rx = R.Receiver()
        got = []
        with open(rec, 'rb') as f:
            for chunk in iq.read_chunks(f, 'cu8', 1 << 18):
                got += rx.process(d.process(chunk))
        got += rx.process(d.flush()) + rx.flush()
        ours = {(c.data[1] & 0x3F, int.from_bytes(c.data[2:5], 'big')): c.data for c in got if c.ok}
        r = compare.compare(ours, compare.read(ref, 1024, 4))
        self.assertEqual((r['ours'], r['satdump'], r['equal']), (20, 20, 20))   # every data byte of every frame
        imager, demux = M.Imager(), P.Demux()
        for c in got:
            if c.ok:
                for p in demux.process(P.parse_vcdu(c.data)):
                    imager.add(p)
        self.assertEqual(imager.stats, {'segments': 84, 'invalid': 0, 'misplaced': 0})


class TestCommandLine(unittest.TestCase):
    def test_a_whole_pass_to_the_inbox(self):
        import json
        import tempfile
        from ngs_common import iq
        from ngs_meteor import __main__ as cli
        rng = np.random.default_rng(11)
        raw, seq = [], 500
        y, x = np.mgrid[0:16, 0:M.WIDTH]
        pic = (128 + 60 * np.sin(x / 30.0) * np.cos(y / 5.0)).clip(0, 255).astype(np.uint8)
        for sc in range(2):
            for a in (64, 65, 66):
                for k in range(14):
                    _, scan, _ = jpeg_strip(pic[8 * sc:8 * sc + 8, 112 * k:112 * k + 112], 85)
                    head = (1).to_bytes(2, 'big') + (5000 + 1333 * sc).to_bytes(4, 'big') + b'\0\0'
                    raw.append(S.space_packet(a, seq, head + bytes([14 * k, 0, 0, 0xFF, 0xF0, 85]) + scan))
                    seq += 1
            raw.append(S.space_packet(70, seq, b'\0' * 56))
            seq += 1
        vcdus = [S.vcdu(63, i, 2047, b'\0' * 882) for i in range(5)] + S.vcdus(raw) + \
            [S.vcdu(63, 9 + i, 2047, b'\0' * 882) for i in range(5)]
        bits = np.unpackbits(np.frombuffer(b''.join(F.build(v, dual=False) for v in vcdus), dtype=np.uint8))
        sig = Q.modulate(C.encode(C.nrzm_encode(bits), invert_g2=False), FS, freq_hz=1200, snr_db=6.0, rng=rng)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'pass.cu8')
            with open(path, 'wb') as f:
                f.write(iq.to_bytes(0.3 * sig, 'cu8'))
            stdout, sys.stdout = sys.stdout, open(os.devnull, 'w')
            try:
                code = cli.main([path, '--rate', '288000', '--start', '2026-12-24T11:59:59-07:00', '--to', tmp,
                                 '--frames', os.path.join(tmp, 'f.vcdu')])
                noise = os.path.join(tmp, 'noise.cu8')                  # a pass with nothing in it
                with open(noise, 'wb') as f:
                    f.write(iq.to_bytes(0.1 * (rng.normal(size=288000) + 1j * rng.normal(size=288000)), 'cu8'))
                nothing = cli.main([noise, '--rate', '288000', '--start', '2026-12-24T13:00:00Z', '--to', tmp])
            finally:
                sys.stdout.close()
                sys.stdout = stdout
            self.assertEqual((code, nothing), (0, 3))                  # 3: nothing decoded, a failed pass
            self.assertFalse(os.path.exists(os.path.join(tmp, 'meteor', '20261224T130000Z')))
            folder = os.path.join(tmp, 'meteor', '20261224T185959Z')
            with open(os.path.join(folder, 'pass.json')) as f:
                desc = json.load(f)
            self.assertEqual(desc['start'], '2026-12-24T18:59:59Z')
            self.assertEqual(set(desc['products']), {'msu-mr-1', 'msu-mr-2', 'msu-mr-3', 'rgb-221'})
            self.assertFalse([n for n in os.listdir(folder) if n.startswith('.tmp-')])
            self.assertEqual(os.path.getsize(os.path.join(tmp, 'f.vcdu')) % 892, 0)


if __name__ == '__main__':
    unittest.main()
