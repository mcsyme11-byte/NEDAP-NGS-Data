# NEDAP Ground Station (NGS) · station/goes/tests/test_lrit.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of GOES HRIT's file layer: Rice decompression (known answers, our transmitter, and libaec run beside it when
installed), the packet CRC, the LRIT headers, and whole files through VCDUs and frames, with losses and damage."""
import ctypes
import ctypes.util
import datetime
import os
import sys
import unittest

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'ccsds'))

from ngs_ccsds import frames as F  # noqa: E402
from ngs_goes import lrit as L  # noqa: E402
from ngs_goes import rice  # noqa: E402
from ngs_goes import sim as S  # noqa: E402

# Known answers made with libaec 1.1.2 (szip interface, options 49 + raw, 8 bits, blocks of 16, one line)
KNOWN = {
    'walk': ([100, 101, 103, 102, 102, 104, 107, 109, 108, 108, 106, 105, 105, 107, 110, 112, 113, 113, 111, 110,
              108, 108, 109, 111, 114, 117, 118, 118, 116, 113, 111, 110, 110, 112, 115, 117, 118, 118, 119, 121],
             '4c89c89dc8921609b6911696701e61021321ff'),
    'zeros': ([0] * 40, '0002'),
    'pairs': ([7, 7, 8, 7, 7, 7, 8, 8, 7, 7, 7, 8, 7, 7, 7, 7, 8, 7, 7, 7, 7, 7, 8, 8, 7, 7, 7, 7, 7, 7, 8, 7, 7, 7, 7,
               8, 7, 7, 7, 7], '20f2e6e5e4be6fca305f80'),
    'noise': ([3, 250, 17, 128, 99, 0, 255, 64, 201, 33, 180, 77, 5, 240, 12, 160, 91, 222, 48, 135, 7, 199, 66, 250,
               1, 144, 88, 213, 31, 170, 59, 245, 14, 190, 102, 37, 228, 81, 150, 19],
              'e07f5dd00738bff7f93bd69651fe1e741e277b3e1fe31ef7ebfa41bf5782ab13d7f8df4cc0f2574576000000000000000000'),
    'edges': ([0, 255, 0, 255, 255, 0, 1, 254, 0, 0, 255, 255, 128, 0, 255, 1, 0, 254, 255, 0, 0, 255, 0, 255, 255,
               0, 1, 254, 0, 0, 255, 255, 128, 0, 255, 1, 0, 254, 255, 0],
              'e01fffffe01fe03fdfe01fe00fffffffdc07f80bfc03fffffc03fc07fbfc03fc03bfffffff00ff017f800000000000000000'),
}


def _libaec():
    for name in ('libsz.so.2', ctypes.util.find_library('sz')):
        if name:
            try:
                return ctypes.CDLL(name)
            except OSError:
                pass
    return None


AEC = _libaec()


class _SZ(ctypes.Structure):
    _fields_ = [('options_mask', ctypes.c_int), ('bits_per_pixel', ctypes.c_int),
                ('pixels_per_block', ctypes.c_int), ('pixels_per_scanline', ctypes.c_int)]


def aec_compress(raw, options, n, block, columns):
    p = _SZ(options, n, block, columns)
    out = ctypes.create_string_buffer(len(raw) * 2 + 1000)
    size = ctypes.c_size_t(len(out))
    rv = AEC.SZ_BufftoBuffCompress(out, ctypes.byref(size), raw, ctypes.c_size_t(len(raw)), ctypes.byref(p))
    assert rv == 0, rv
    return out.raw[:size.value]


def lines(rng, columns, n):
    top = (1 << n) - 1
    yield np.zeros(columns)
    yield np.full(columns, top)
    yield np.cumsum(rng.integers(-3, 4, columns))
    yield rng.integers(0, top + 1, columns)
    yield rng.choice([0, 1, top - 1, top], columns)
    yield (np.arange(columns) // 37) * 5
    yield np.where(rng.random(columns) < 0.9, 0, rng.integers(0, top + 1, columns))


class RiceTest(unittest.TestCase):
    def test_known_answers(self):
        for name, (x, coded) in KNOWN.items():
            with self.subTest(name):
                c = bytes.fromhex(coded)
                self.assertEqual(rice.decode_line(c, 8, len(x)).tolist(), x)
                self.assertEqual(rice.decode(c, 8, len(x)).tolist(), x)

    def test_c_version_builds(self):
        self.assertTrue(rice.available(), 'the C Rice decoder did not build (is a C compiler installed?)')

    def test_our_transmitter(self):
        rng = np.random.default_rng(1)
        for n in (8, 10, 16):
            for block in (8, 16, 32):
                for nn in (True, False):
                    for cols in (1, 15, 16, 100):
                        for x in lines(rng, cols, n):
                            x = (np.asarray(x, np.int64) % (1 << n))
                            c = S.rice_line(x, n, block, nn)
                            opts = (rice.NN if nn else 0) | rice.MSB | rice.RAW
                            self.assertEqual(rice.decode(c, n, cols, block, opts).tolist(), x.tolist())
                            if cols <= 16:
                                self.assertEqual(rice.decode_line(c, n, cols, block, opts).tolist(), x.tolist())

    @unittest.skipIf(AEC is None, 'libaec is not installed (the known answers above still run)')
    def test_against_libaec(self):
        rng = np.random.default_rng(9)
        checked = 0
        for n in (8, 10, 12, 16):
            for opts in (49 | 128, 17 | 128):                  # with and without the predictor
                for block in (8, 16, 32):
                    for cols in (16, 17, 100, 1000, 5424):
                        for x in lines(rng, cols, n):
                            x = (np.asarray(x, np.int64) % (1 << n)).astype(np.uint16 if n > 8 else np.uint8)
                            raw = x.astype('>u2').tobytes() if n > 8 else x.tobytes()
                            c = aec_compress(raw, opts, n, block, cols)
                            self.assertTrue(np.array_equal(rice.decode(c, n, cols, block, opts), x),
                                            (n, opts, block, cols))
                            if cols <= 100 and block == 16:
                                self.assertTrue(np.array_equal(rice.decode_line(c, n, cols, block, opts), x))
                            checked += 1
        self.assertEqual(checked, 4 * 2 * 3 * 5 * 7)

    def test_damage_is_refused_or_contained(self):
        """A cut line is refused; a damaged one is refused or decodes to some line, never a crash, and the C and
        Python versions agree."""
        x, coded = KNOWN['walk']
        c = bytes.fromhex(coded)
        for cut in (1, 3, 8):
            with self.assertRaises(rice.RiceError):
                rice.decode(c[:-cut], 8, len(x))
            with self.assertRaises(rice.RiceError):
                rice.decode_line(c[:-cut], 8, len(x))
        rng = np.random.default_rng(4)
        for _ in range(300):
            d = bytearray(c)
            d[rng.integers(len(d))] ^= 1 << int(rng.integers(8))
            try:
                a = rice.decode(bytes(d), 8, len(x)).tolist()
            except rice.RiceError:
                a = 'refused'
            try:
                b = rice.decode_line(bytes(d), 8, len(x)).tolist()
            except rice.RiceError:
                b = 'refused'
            self.assertEqual(a, b)

    def test_speed(self):
        """A whole 5424 x 5424 picture (one line per packet) in well under its 10 to 15 minutes."""
        import time
        rng = np.random.default_rng(2)
        c = S.rice_line(np.cumsum(rng.integers(-3, 4, 5424)) % 256, 8)
        t = time.time()
        for _ in range(500):
            rice.decode(c, 8, 5424)
        self.assertLess((time.time() - t) * 5424 / 500, 30)


def _image_file(rng, apid=400, seq=100, counter=7, shape=(50, 300)):
    img = (np.cumsum(rng.integers(-4, 5, shape), axis=1) % 256).astype(np.uint8)
    when = datetime.datetime(2026, 12, 8, 15, 30, 12, 345000, tzinfo=datetime.timezone.utc)
    extra = [S.noaa(16, 0, 13, 0), S.annotation('test-image.lrit'), S.time_stamp(when), S.segment(9, 1, 0, 0, 1,
                                                                                                    shape[1], shape[0])]
    packets, _ = S.rice_image(apid, seq, counter, img, extra=extra)
    return img, when, packets


def _run(vcdus):
    fs = L.FileStream()
    out = []
    for v in vcdus:
        out += fs.process(v)
    return out, fs


class FileTest(unittest.TestCase):
    def test_crc_known_answer(self):
        self.assertEqual(L.crc(b'123456789'), 0x29B1)

    def test_files_end_to_end(self):
        rng = np.random.default_rng(3)
        img, when, p1 = _image_file(rng)
        text = b'a line of text\n' * 700
        p2, _ = S.data_file(401, 0, 8, 2, [S.annotation('text.txt')], text)
        raw = rng.integers(0, 256, (20, 64)).astype(np.uint8)
        p3, _ = S.data_file(402, 16383, 9, 0, [S.image_structure(8, 64, 20, 0), S.annotation('raw.lrit')],
                            raw.tobytes(), piece=500)                         # its sequence count wraps
        files, fs = _run(S.vcdus(p1, vcid=13) + [S.fill(5)] + S.vcdus(p2 + p3, vcid=20))
        self.assertEqual([(f.vcid, f.apid, f.counter, f.name) for f in files],
                         [(13, 400, 7, 'test-image.lrit'), (20, 401, 8, 'text.txt'), (20, 402, 9, 'raw.lrit')])
        self.assertTrue(np.array_equal(files[0].image, img))
        self.assertEqual(files[1].data, text)
        self.assertIsNone(files[1].image)
        self.assertTrue(np.array_equal(files[2].image, raw))
        self.assertEqual(files[0].headers[5]['time'], when)
        self.assertEqual(files[0].headers[129], {'agency': 'NOAA', 'product': 16, 'subproduct': 0, 'parameter': 13,
                                                 'noaa_compression': 0})
        self.assertEqual(files[0].headers[128]['max_line'], 50)
        self.assertEqual([f.notes for f in files], [[], [], []])
        self.assertEqual(fs.stats['fill'], 1)
        self.assertEqual(fs.assembler.stats['files'], 3)

    def test_interleaved_files_on_one_channel(self):
        """Two files' packets taking turns on one virtual channel (different APIDs) come out whole."""
        rng = np.random.default_rng(5)
        img, _, a = _image_file(rng, apid=500, shape=(30, 100))
        b, _ = S.data_file(501, 0, 1, 2, [S.annotation('b.txt')], b'x' * 20000, piece=1000)
        mixed = [p for pair in zip(a, b) for p in pair] + a[len(b):] + b[len(a):]
        files, _ = _run(S.vcdus(mixed, vcid=7))
        self.assertEqual(sorted(f.apid for f in files), [500, 501])
        f = {f.apid: f for f in files}
        self.assertTrue(np.array_equal(f[500].image, img))
        self.assertEqual(f[501].data, b'x' * 20000)

    @unittest.skipIf(AEC is None, 'libaec is not installed')
    def test_compressed_image_from_libaec(self):
        rng = np.random.default_rng(6)
        img = (np.cumsum(rng.integers(-2, 3, (40, 5424)), axis=1) % 256).astype(np.uint8)
        packets, _ = S.rice_image(600, 0, 1, img, coder=lambda r: aec_compress(r.astype(np.uint8).tobytes(), 49 | 128,
                                                                               8, 16, len(r)))
        files, _ = _run(S.vcdus(packets, vcid=2))
        self.assertTrue(np.array_equal(files[0].image, img))
        self.assertLess(sum(len(p) for p in packets), img.size // 2)     # it really was compressed

    def test_lost_and_damaged_packets(self):
        rng = np.random.default_rng(7)
        img, _, packets = _image_file(rng)
        # a lost line packet: the image keeps going, that line is zeros
        files, fs = _run(S.vcdus(packets[:11] + packets[12:], vcid=13))
        self.assertEqual(files[0].lost_lines, 1)
        want = img.copy()
        want[10] = 0
        self.assertTrue(np.array_equal(files[0].image, want))
        self.assertEqual(fs.assembler.stats['lost_packets'], 1)
        # the same where the 14-bit count wraps: the lost packet is 16383, the next one 0
        _, _, wrap = _image_file(np.random.default_rng(7), seq=L.SEQ_MOD - 11)
        files, _ = _run(S.vcdus(wrap[:10] + wrap[11:], vcid=13))
        want = img.copy()
        want[9] = 0
        self.assertTrue(np.array_equal(files[0].image, want))
        # a damaged line packet (bad CRC): the same
        bad = bytearray(packets[20])
        bad[30] ^= 0x10
        files, fs = _run(S.vcdus(packets[:20] + [bytes(bad)] + packets[21:], vcid=13))
        want = img.copy()
        want[19] = 0
        self.assertTrue(np.array_equal(files[0].image, want))
        self.assertEqual((files[0].lost_lines, fs.assembler.stats['bad_crc']), (1, 1))
        # the last packets lost and a new file starts on the same APID: the image is given out with its last lines
        # black (and this new "file" is not LRIT, so it is refused)
        files, fs = _run(S.vcdus(packets[:-3] + [S.cp_pdu(400, 0, 3, b'x' * 20)], vcid=13))
        want = img.copy()
        want[-3:] = 0
        self.assertEqual(len(files), 1)
        self.assertTrue(np.array_equal(files[0].image, want))
        self.assertEqual(files[0].lost_lines, 3)
        self.assertEqual((fs.assembler.stats['unfinished'], fs.assembler.stats['bad_files']), (1, 1))
        # a lost packet in a file that is not an image: the file is dropped
        text, _ = S.data_file(401, 0, 8, 2, [S.annotation('t.txt')], b'y' * 9000, piece=1000)
        files, fs = _run(S.vcdus(text[:4] + text[5:], vcid=20))
        self.assertEqual(files, [])
        self.assertEqual(fs.assembler.stats['dropped'], 1)
        # the header packet lost: nothing of the image is kept
        files, fs = _run(S.vcdus(packets[1:], vcid=13))
        self.assertEqual(files, [])
        self.assertGreater(fs.assembler.stats['orphans'], 0)

    def test_review_cases(self):
        """The cases found by the independent review of Dec 8, 2026."""
        rng = np.random.default_rng(11)
        img, _, a = _image_file(rng, shape=(10, 64))
        img_b, _, b = _image_file(rng, seq=(100 + len(a)) % L.SEQ_MOD, counter=8, shape=(10, 64))
        # (1) the last line packet damaged, then the next file: the image comes out, its last line black
        bad = bytearray(a[-1])
        bad[20] ^= 1
        files, fs = _run(S.vcdus(a[:-1] + [bytes(bad)] + b, vcid=13))
        self.assertEqual([f.counter for f in files], [7, 8])
        want = img.copy()
        want[-1] = 0
        self.assertTrue(np.array_equal(files[0].image, want))
        self.assertTrue(np.array_equal(files[1].image, img_b))
        # (2) a packet given twice: ignored, nothing lost
        files, fs = _run(S.vcdus(a[:5] + [a[4]] + a[5:], vcid=13))
        self.assertTrue(np.array_equal(files[0].image, img))
        self.assertEqual((files[0].lost_lines, fs.assembler.stats['repeated']), (0, 1))
        # (4) a gap across two files (A's last and B's first lost): A out with one line lost, B's lines not in A
        files, fs = _run(S.vcdus(a[:-1] + b[1:], vcid=13))
        self.assertEqual(len(files), 1)
        self.assertEqual((files[0].counter, files[0].lost_lines, files[0].notes), (7, 1, []))
        # (3) an image larger than accepted: refused before anything is made
        big, _ = S.file_packets(300, 0, 1, S.lrit_header(0, [S.image_structure(8, 65535, 65535, 1), S.rice_header()],
                                                         0), [b'\0'], 0)
        files, fs = _run(S.vcdus(big, vcid=4))
        self.assertEqual((files, fs.assembler.stats['bad_files']), ([], 1))
        # (5) Rice samples wider than 16 bits: refused
        with self.assertRaises(ValueError):
            rice.decode(b'\0' * 8, 24, 8)
        with self.assertRaises(ValueError):
            rice.decode_line(b'\0' * 8, 24, 8)
        if rice.available():                                   # the C version's own check
            out = np.zeros(8, np.uint32)
            self.assertEqual(rice._load().rice_line(b'\0' * 8, 8, 24, 8, 16, 49, out.ctypes.data), -4)
        # an image sending more lines than its header says: the extra lines ignored, noted once
        rows = rng.integers(0, 256, (8, 32)).astype(np.uint8)
        head = S.lrit_header(0, [S.image_structure(8, 32, 5, 1), S.rice_header()], 5 * 32 * 8)
        extra, _ = S.file_packets(310, 0, 1, head, [S.rice_line(r, 8) for r in rows], 0)
        files, _ = _run(S.vcdus(extra, vcid=4))
        self.assertTrue(np.array_equal(files[0].image, rows[:5]))
        self.assertEqual(files[0].notes, ['more lines than the image has'])
        # (6) a frame of the wrong size: counted, not raised
        fs = L.FileStream()
        self.assertEqual(fs.process(b'\0' * 100), [])
        self.assertEqual(fs.stats['bad_size'], 1)
        # (7) headers shorter than their type needs, and a second primary header: refused
        for extra in (S.header(5, b'\x40\0\0'), S.header(0, bytes(5))):
            with self.assertRaises(L.LritError):
                L.parse_headers(S.lrit_header(2, [extra], 0))

    def test_bad_headers_are_refused(self):
        for head in (b'\x01\x00\x10' + bytes(13),                     # not a primary header
                     b'\x00\x00\x10\x02' + (8).to_bytes(4, 'big') + bytes(8),     # total header length too short
                     S.header(0, b'\x02' + (30).to_bytes(4, 'big') + bytes(8)) + b'\x04\x00\x20' + bytes(11)):
            packets, _ = S.file_packets(300, 0, 1, head, [b'data'], 0)
            files, fs = _run(S.vcdus(packets, vcid=4))
            self.assertEqual(files, [])
            self.assertEqual(fs.assembler.stats['bad_files'], 1)
        with self.assertRaises(L.LritError):
            L.parse_headers(S.header(0, b'\x00' + (16).to_bytes(4, 'big') + bytes(8))[:15])

    def test_through_frames(self):
        """Files through the full frame layer: Reed-Solomon (dual basis, depth 4) and the randomizer, with errors."""
        rng = np.random.default_rng(8)
        img, _, packets = _image_file(rng, shape=(40, 2000))
        frames = [F.build(v, dual=True) for v in S.vcdus(packets, vcid=13)]
        bits = np.unpackbits(np.frombuffer(b''.join(frames), np.uint8))
        flip = rng.choice(np.arange(32, len(bits)), 300, replace=False)        # errors Reed-Solomon corrects
        bits[flip] ^= 1
        d = F.Deframer(depth=4, dual=True)
        cadus = d.process(bits) + d.flush()
        files, _ = _run([c.data for c in cadus if c.ok])
        self.assertEqual(len(files), 1)
        self.assertTrue(np.array_equal(files[0].image, img))


if __name__ == '__main__':
    unittest.main()
