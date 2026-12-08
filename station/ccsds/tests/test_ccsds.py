# NEDAP Ground Station (NGS) · station/ccsds/tests/test_ccsds.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of the CCSDS channel coding shared by the Meteor and GOES decoders.

Run from station/ccsds:  python3 -m unittest discover -s tests -v

Where the expected values come from (never from the code under test):
- CCSDS 131.0-B (TM Synchronization and Channel Coding): the connection vectors G1 = 1111001 and G2 = 1011011
  (section 3.3), the field polynomial and the generator's roots (4.3), Annex F's two dual-basis examples, the
  attached sync marker 1ACFFC1D (8.3), and the first 40 bits of the pseudo-random sequence (9.4);
- this file's own field arithmetic (multiplication done bit by bit), to check that every codeword has the 32 roots;
- the theory of the uncoded channel (erfc), against which the code must gain.
"""
import os
import random
import sys
import unittest
from math import erfc, sqrt

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from ngs_ccsds import coding as C  # noqa: E402
from ngs_ccsds import frames as F  # noqa: E402
from ngs_ccsds import rs  # noqa: E402


def gf_mul(a, b):
    """Multiplication in GF(256) on x^8 + x^7 + x^2 + x + 1, bit by bit (independent of rs.py's tables)."""
    p = 0
    while b:
        if b & 1:
            p ^= a
        b >>= 1
        a <<= 1
        if a & 0x100:
            a ^= 0x187
    return p


def gf_pow(a, n):
    r = 1
    for _ in range(n % 255):
        r = gf_mul(r, a)
    return r


ALPHA = 2                                             # x, a root of the field polynomial


class TestReedSolomon(unittest.TestCase):
    def test_dual_basis_annex_f_examples(self):
        self.assertEqual(rs.TO_CONV[0b10111001], 0b00101010)       # Example 1: alpha^213 in Table F-1
        self.assertEqual(rs.TO_DUAL[0b01011001], 0b11101000)       # Example 2: alpha^152
        self.assertEqual(gf_pow(ALPHA, 213), 0b00101010)
        self.assertEqual(gf_pow(ALPHA, 152), 0b01011001)
        self.assertTrue(all(rs.TO_CONV[rs.TO_DUAL[x]] == x for x in range(256)))

    def test_codewords_have_the_32_roots(self):
        r = random.Random(1)
        roots = [gf_pow(ALPHA, 11 * j) for j in range(112, 144)]   # section 4.3.4, E = 16
        for _ in range(3):
            cw = rs.encode_conventional(bytes(r.randrange(256) for _ in range(223)))
            for root in roots:
                y = 0
                for c in cw:                                        # first byte = highest power
                    y = gf_mul(y, root) ^ c
                self.assertEqual(y, 0)
        self.assertEqual(rs.GENERATOR, rs.GENERATOR[::-1])          # roots in inverse pairs: a palindrome

    def test_conventional_basis(self):
        r = random.Random(13)
        data = bytes(r.randrange(256) for _ in range(223 * 4))
        block = rs.encode(data, 4, dual=False)
        for k in range(4):                                          # each codeword is a codeword as it stands
            self.assertEqual(rs.syndromes(block[k::4]), [0] * 32)
        b = bytearray(block)
        for p in r.sample(range(len(b)), 40):
            b[p] ^= 0x5A
        got, counts = rs.decode(bytes(b), 4, dual=False)
        self.assertEqual(got, data)
        self.assertEqual(sum(counts), 40)
        self.assertNotEqual(rs.decode(block, 4, dual=True)[1], [0] * 4)   # read in the other basis, it is not one

    def test_corrects_up_to_16_and_refuses_more(self):
        r = random.Random(2)
        for depth in (1, 4, 5):
            data = bytes(r.randrange(256) for _ in range(223 * depth))
            block = rs.encode(data, depth)
            self.assertEqual(rs.decode(block, depth), (data, [0] * depth))
            self.assertEqual(block[:depth * 223:depth][:5], bytes(data[k] for k in range(0, 5 * depth, depth)))
            for n in (1, 8, 16):
                b = bytearray(block)
                for k in range(depth):
                    for p in r.sample(range(255), n):
                        b[p * depth + k] ^= r.randrange(1, 256)
                self.assertEqual(rs.decode(bytes(b), depth), (data, [n] * depth))
        data = bytes(r.randrange(256) for _ in range(223 * 8))
        block = rs.encode(data, 8)
        for n in range(17):                                         # every count, at the edges and in the checks
            b = bytearray(block)
            spots = ([0, 254, 1, 253, 222, 223] + r.sample(range(2, 222), 16))[:n]
            for k in range(8):
                for p in spots:
                    b[p * 8 + k] ^= 0xFF if p % 2 else r.randrange(1, 256)
            self.assertEqual(rs.decode(bytes(b), 8), (data, [n] * 8))
        refused = 0
        for _ in range(30):
            b = bytearray(rs.encode(bytes(223)))
            for p in r.sample(range(255), r.randrange(17, 80)):
                b[p] ^= r.randrange(1, 256)
            data, counts = rs.decode(bytes(b))
            refused += counts == [-1]
            self.assertNotEqual(counts, [0])
        self.assertEqual(refused, 30)                              # never a wrong "correction"


class TestCoding(unittest.TestCase):
    def test_randomizer_first_bits(self):
        want = '1111 1111 0100 1000 0000 1110 1100 0000 1001 1010'.replace(' ', '')   # section 9.4
        self.assertEqual(''.join(map(str, C.randomizer_bits(40))), want)
        b = C.randomizer_bits(510)
        self.assertTrue(np.array_equal(b[:255], b[255:]))          # period 255
        data = bytes(range(256)) * 4
        self.assertEqual(C.derandomize(C.derandomize(data)), data)

    def test_convolutional_impulse_and_inversion(self):
        out = C.encode([1, 0, 0, 0, 0, 0, 0], invert_g2=False)
        self.assertEqual(''.join(map(str, out[0::2])), '1111001')  # G1, section 3.3.1
        self.assertEqual(''.join(map(str, out[1::2])), '1011011')  # G2
        inv = C.encode([0, 0, 0], invert_g2=True)
        self.assertEqual(list(inv), [0, 1, 0, 1, 0, 1])              # the G2 symbol inverted
        self.assertEqual(C.ASM, bytes.fromhex('1ACFFC1D'))

    def test_encoded_marker_known_answers(self):
        asm = np.unpackbits(np.frombuffer(C.ASM, dtype=np.uint8))
        hx = lambda b: np.packbits(b).tobytes().hex().upper()  # noqa: E731
        # J.-M. Friedt, "Decoding digital weather satellite images: the LRPT protocol from Meteor-M2": both polarities
        self.assertEqual(hx(C.encode(asm, invert_g2=False)), '035D49C24FF2686B')
        self.assertEqual(hx(1 - C.encode(asm, invert_g2=False)), 'FCA2B63DB00D9794')
        # ccsds-meteor-lrpt-receiver, docs/signal-spec.md: the marker after NRZ-M, the last bit before it 0 or 1
        self.assertEqual(hx(C.encode(C.nrzm_encode(asm, 0), invert_g2=False)), '03B10B02F33D2076')
        self.assertEqual(hx(C.encode(C.nrzm_encode(asm, 1), invert_g2=False)), 'DAFEF4FD0CC2DF89')

    def test_nrzm(self):
        self.assertEqual(list(C.nrzm_encode([1, 0, 1, 1, 0, 0, 1])), [1, 1, 0, 1, 1, 1, 0])   # a 1 is a change
        rng = np.random.default_rng(12)
        bits = rng.integers(0, 2, 1000).astype(np.uint8)
        coded = C.nrzm_encode(bits)
        d = C.NrzmDecoder()
        out = np.concatenate([d.process(coded[i:i + 77]) for i in range(0, coded.size, 77)])
        self.assertTrue(np.array_equal(out, bits))
        d = C.NrzmDecoder()
        self.assertTrue(np.array_equal(d.process(1 - coded)[1:], bits[1:]))   # every bit inverted: the same after the first

    def test_viterbi_clean_and_in_blocks(self):
        rng = np.random.default_rng(3)
        bits = rng.integers(0, 2, 5000).astype(np.uint8)
        for invert in (True, False):
            soft = 1.0 - 2.0 * C.encode(bits, invert)
            self.assertTrue(np.array_equal(C.decode(soft, invert), bits))
            v = C.Viterbi(invert)
            parts = [v.process(soft[i:i + 333]) for i in range(0, soft.size, 333)] + [v.flush()]
            self.assertTrue(np.array_equal(np.concatenate(parts), bits))

    def test_c_decoder_gives_the_same_bits(self):
        from ngs_ccsds import cviterbi
        if not cviterbi.available():
            self.skipTest('no C compiler here')
        rng = np.random.default_rng(14)
        for ebn0_db in (1.0, 3.0, 6.0, None):
            bits = rng.integers(0, 2, 30000).astype(np.uint8)
            if ebn0_db is None:            # hard decisions, some wrong, some erased: exact ties, so the tie rule counts
                soft = 1.0 - 2.0 * C.encode(bits)
                soft[rng.random(60000) < 0.04] *= -1
                soft[rng.random(60000) < 0.1] = 0.0
            else:
                soft = (1.0 - 2.0 * C.encode(bits)) + rng.normal(0, sqrt(1 / 10 ** (ebn0_db / 10)), 60000)
            soft[[100, 5001, 30000]] = [np.nan, np.inf, -1e300]
            outs = []
            for v in (C.PyViterbi(), C.Viterbi()):
                parts, i = [], 0
                for size in [1, 2, 3, 333, 0, 4097, 7] * 2000:            # blocks of every awkward size
                    if i >= soft.size:
                        break
                    parts.append(v.process(soft[i:i + size]))
                    i += size
                outs.append(np.concatenate(parts + [v.flush()]))
            self.assertEqual(outs[0].size, 30000)
            self.assertTrue(np.array_equal(outs[0], outs[1]), ebn0_db)
        self.assertIsInstance(C.Viterbi(), C._Cleaned)

    def test_python_decoder_when_c_cannot_be_built(self):
        from ngs_ccsds import cviterbi
        saved = cviterbi._lib, cviterbi._tried
        cviterbi._lib, cviterbi._tried = None, True
        try:
            self.assertIsInstance(C.Viterbi(), C.PyViterbi)
        finally:
            cviterbi._lib, cviterbi._tried = saved

    def test_viterbi_survives_bad_values(self):
        rng = np.random.default_rng(9)
        bits = rng.integers(0, 2, 3000).astype(np.uint8)
        soft = 1.0 - 2.0 * C.encode(bits)
        soft[1000], soft[1001], soft[3000], soft[4000] = np.nan, np.inf, -np.inf, 1e308
        wrong = np.flatnonzero(C.decode(soft) != bits)
        near = [500, 1500, 2000]                                     # the bits whose symbols were bad
        self.assertTrue(all(min(abs(w - n) for n in near) < 60 for w in wrong), wrong)   # only near them
        self.assertTrue(np.array_equal(C.decode(soft)[2100:], bits[2100:]))           # and fine after

    def test_viterbi_gains_in_noise(self):
        rng = np.random.default_rng(4)
        for ebn0_db, at_most in ((3.0, 1e-3), (4.0, 1e-4)):
            bits = rng.integers(0, 2, 60000).astype(np.uint8)
            code = C.encode(bits)
            sigma = sqrt(1 / (2 * 0.5 * 10 ** (ebn0_db / 10)))      # rate 1/2: Es/N0 = Eb/N0 - 3 dB
            soft = (1.0 - 2.0 * code) + rng.normal(0, sigma, code.size)
            v = C.Viterbi()                                         # streamed in small blocks, as from the radio
            got = np.concatenate([v.process(soft[i:i + 250]) for i in range(0, soft.size, 250)] + [v.flush()])
            ber = float(np.mean(got != bits))
            uncoded = 0.5 * erfc(sqrt(10 ** (ebn0_db / 10)))        # 2.3e-2 at 3 dB, 1.2e-2 at 4 dB
            self.assertLess(ber, at_most)
            self.assertLess(ber, uncoded / 20)


class TestFrames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(5)
        cls.datas = [rng.integers(0, 256, 223 * 4, dtype=np.uint8).tobytes() for _ in range(8)]
        stream = b''.join(F.build(d) for d in cls.datas)
        cls.bits = np.unpackbits(np.frombuffer(stream, dtype=np.uint8))
        cls.junk = rng.integers(0, 2, 3000).astype(np.uint8)

    def run_deframer(self, bits, chunk=2777):
        d = F.Deframer()
        got = []
        for i in range(0, bits.size, chunk):
            got += d.process(bits[i:i + chunk])
        return got + d.flush(), d

    def test_both_polarities_and_the_last_frame(self):
        for inverted in (0, 1):
            got, _ = self.run_deframer(np.concatenate([self.junk, self.bits ^ inverted]))
            self.assertEqual([g.data for g in got], self.datas)    # the last too, though no marker follows it
            self.assertTrue(all(g.ok and g.inverted == bool(inverted) for g in got))
            self.assertEqual(got[1].bit_pos - got[0].bit_pos, 8 * 1024)

    def test_marker_hit_by_noise_and_lost_signal(self):
        b = np.concatenate([self.junk, self.bits.copy()])
        second = self.junk.size + 8 * 1024
        b[second:second + 12] ^= 1                                  # 12 wrong bits in the second marker
        got, _ = self.run_deframer(b)
        self.assertEqual([g.data for g in got], self.datas)        # the first confirmed by the third marker
        b = np.concatenate([self.junk, self.bits.copy()])
        third = self.junk.size + 2 * 8 * 1024
        b[third:third + 12] ^= 1                                    # once locked, a marker hit by noise
        got, _ = self.run_deframer(b)
        self.assertEqual([g.data for g in got], self.datas)        # read anyway: the receiver expected it there
        noise = np.random.default_rng(6).integers(0, 2, 8 * 1024 * 8).astype(np.uint8)
        got, d = self.run_deframer(np.concatenate([self.bits[:8 * 1024 * 3], noise]))
        self.assertEqual([g.data for g in got[:3]], self.datas[:3])
        self.assertEqual(d.stats['lock_lost'], 1)
        self.assertTrue(all(not g.ok for g in got[3:]))            # what was read in the noise is marked bad
        self.assertLessEqual(len(got), 3 + F.MISSES_ALLOWED + 1)

    def test_a_noisy_marker_keeps_the_lock(self):
        b = np.concatenate([self.junk, self.bits.copy()])
        for k in range(1, len(self.datas)):                         # every marker after the first: 5 wrong bits
            at = self.junk.size + k * 8 * 1024
            b[at:at + 10:2] ^= 1
        got, d = self.run_deframer(b)
        self.assertEqual([g.data for g in got], self.datas)
        self.assertEqual(d.stats['lock_lost'], 0)

    def test_silence_and_a_polarity_flip_are_not_frames(self):
        L = 8 * 1024
        # silence after 6 frames, while locked: decoded silence is a constant, which Reed-Solomon would accept
        for fill in (0, 1):
            b = np.concatenate([self.bits[:6 * L], np.full(8 * L, fill, np.uint8)])
            got, _ = self.run_deframer(b)
            self.assertEqual([g.data for g in got if g.ok], self.datas[:6])
        # every bit inverted from the 4th frame on: an inverted codeblock also corrects; the polarity must follow
        b = self.bits.copy()
        b[3 * L:] ^= 1
        got, d = self.run_deframer(b)
        self.assertEqual([g.data for g in got], self.datas)
        self.assertEqual([g.inverted for g in got], [False] * 3 + [True] * 5)
        self.assertEqual(d.stats['polarity_flips'], 1)

    def test_slips_and_gaps_lose_only_the_damaged_frame(self):
        L = 8 * 1024
        rng = np.random.default_rng(10)
        datas = [rng.integers(0, 256, 892, dtype=np.uint8).tobytes() for _ in range(16)]
        many = np.unpackbits(np.frombuffer(b''.join(F.build(x) for x in datas), dtype=np.uint8))
        cases = {'one bit lost': np.delete(many, 5 * L + 500),
                 'one bit added': np.insert(many, 5 * L + 500, 1),
                 '777 bits lost': np.delete(many, np.arange(5 * L + 500, 5 * L + 1277)),
                 'a gap of noise between frames': np.insert(many, 5 * L, rng.integers(0, 2, 12345).astype(np.uint8))}
        for name, b in cases.items():
            got, _ = self.run_deframer(b)
            good = [g.data for g in got if g.ok]
            lost = [k for k in range(16) if datas[k] not in good]
            self.assertTrue(set(lost) <= {5}, (name, lost))          # at most the frame the damage fell in
            self.assertEqual(len(good), 16 - len(lost))

    def test_repeated_data_that_holds_a_marker(self):
        # identical frames (fill frames repeat) carrying the marker 100 bytes in: a lock there must not last
        L = 8 * 1024
        rng = np.random.default_rng(11)
        data = bytearray(rng.integers(0, 256, 892, dtype=np.uint8).tobytes())
        frame = bytearray(F.build(bytes(data)))
        frame[104:108] = C.ASM                                       # a marker pattern inside the codeblock
        bad = np.unpackbits(np.frombuffer(bytes(frame), dtype=np.uint8))
        b = np.concatenate([bad[100 * 8:]] + [bad] * 11 + [self.bits])
        got, d = self.run_deframer(b)
        self.assertEqual([g.data for g in got if g.ok][-8:], self.datas)
        self.assertTrue(d.stats['lock_lost'] >= 1)

    def test_one_frame_alone_and_reuse_after_flush(self):
        L = 8 * 1024
        got, _ = self.run_deframer(np.concatenate([self.junk, self.bits[:L]]))
        self.assertEqual([g.data for g in got], self.datas[:1])
        d = F.Deframer()
        d.process(self.junk[:100])
        d.flush()
        got = d.process(np.concatenate([self.junk, self.bits])) + d.flush()
        self.assertEqual(got[0].bit_pos, 100 + self.junk.size)       # positions count every bit given

    def test_errors_are_corrected_or_reported(self):
        b = self.bits.copy()
        start = 8 * 1024 + 32                                      # the second CADU's codeblock
        for byte in range(0, 4 * 17, 4):                           # 17 bytes of its first codeword
            b[start + 8 * byte] ^= 1
        for byte in range(1, 4 * 10, 4):                           # 10 of its second
            b[start + 8 * byte] ^= 1
        got, _ = self.run_deframer(b)
        self.assertEqual(got[1].corrected, [-1, 10, 0, 0])
        self.assertFalse(got[1].ok)
        self.assertTrue(all(g.ok for k, g in enumerate(got) if k != 1))

    def test_through_the_code_in_noise(self):
        rng = np.random.default_rng(7)
        code = C.encode(self.bits)
        sigma = sqrt(1 / (2 * 0.5 * 10 ** (2.5 / 10)))              # Eb/N0 2.5 dB
        soft = (1.0 - 2.0 * code) + rng.normal(0, sigma, code.size)
        v, d, got = C.Viterbi(), F.Deframer(), []
        for i in range(0, soft.size, 9999):
            got += d.process(v.process(soft[i:i + 9999]))
        got += d.process(v.flush()) + d.flush()
        self.assertEqual([g.data for g in got], self.datas)

    def test_noise_alone_gives_no_frames(self):
        noise = np.random.default_rng(8).integers(0, 2, 2_000_000).astype(np.uint8)
        got, d = self.run_deframer(noise, chunk=100000)
        self.assertEqual(got, [])


if __name__ == '__main__':
    unittest.main()
