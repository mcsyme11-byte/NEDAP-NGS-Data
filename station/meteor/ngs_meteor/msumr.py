# NEDAP Ground Station (NGS) · station/meteor/ngs_meteor/msumr.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""MSU-MR images from Meteor-M LRPT packets, written for NGS from ITU-T T.81 (JPEG) and the segment format in
ccsds-meteor-lrpt-receiver's signal-spec.md (read from SatDump; to confirm on the station's own recordings).

Each packet of APID 64 to 69 (MSU-MR channels 1 to 6) is one segment: a strip 112 pixels wide and 8 high, 14 blocks of
8 x 8, compressed like a baseline JPEG scan:
  data bytes 0-7  time: day (2), milliseconds of the day (4), microseconds (2)
  byte 8          MCUN, the number of the segment's first block in its scan (0, 14, 28 ... 182)
  byte 9          quantization table, 0; byte 10 Huffman tables, 0
  bytes 11-12     FF F0, then byte 13 the quality factor QF
  bytes 14-       the entropy-coded blocks, bits most significant first, no byte stuffing
Each block: the DC difference (T.81 Table K.3, added to a running DC that starts at 0 in each segment), then AC
coefficients as (run, size) symbols (Table K.5) until end-of-block, in zigzag order (Figure A.6); each coefficient times
Table K.1 scaled by QF (F = 5000 / QF if 20 < QF < 50, else 200 - 2 QF; q = int(F / 100 x K1 + 0.5), at least 1); the
inverse DCT (A.3.3); plus 128, clipped to 0-255. A scan of 8 rows is 1568 pixels wide: 14 segments of each channel.

Rows: within a scan the channels' segments go out together, 43 packets a scan (14 for each of three channels and
one of telemetry), with one sequence count shared by all; each channel's 14 segments have consecutive counts. So a
segment's scan is (count - MCUN / 14 - the channel's first such value) / 43. Each channel's image starts at its own
first scan; channels are lined up for colour later, by the segments' own times.

The inverse DCT here is exact (floating point); SatDump's is a fixed-point one, so pixels may differ from SatDump's
by 1 or 2 levels. Coefficient 63 is decoded as T.81 says (SatDump never sets it).
"""
from dataclasses import dataclass, field

import numpy as np

WIDTH = 1568
SCAN_PACKETS = 43
MAX_SCANS = 3000                      # about 70 minutes: more than any pass, so a bad count cannot make a huge image

# ITU-T T.81 Table K.1 (luminance quantization), in natural order; Tables K.3 and K.5 (luminance DC and AC codes):
# the number of codes of each length 1-16, then the symbols
K1 = np.array([16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56,
               14, 17, 22, 29, 51, 87, 80, 62, 18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92,
               49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99], dtype=np.float32)
DC_BITS = [0, 1, 5, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0]
DC_VALS = list(range(12))
AC_BITS = [0, 2, 1, 3, 3, 2, 4, 3, 5, 5, 4, 4, 0, 0, 1, 125]
AC_VALS = [
    0x01, 0x02, 0x03, 0x00, 0x04, 0x11, 0x05, 0x12, 0x21, 0x31, 0x41, 0x06, 0x13, 0x51, 0x61, 0x07, 0x22, 0x71,
    0x14, 0x32, 0x81, 0x91, 0xa1, 0x08, 0x23, 0x42, 0xb1, 0xc1, 0x15, 0x52, 0xd1, 0xf0, 0x24, 0x33, 0x62, 0x72,
    0x82, 0x09, 0x0a, 0x16, 0x17, 0x18, 0x19, 0x1a, 0x25, 0x26, 0x27, 0x28, 0x29, 0x2a, 0x34, 0x35, 0x36, 0x37,
    0x38, 0x39, 0x3a, 0x43, 0x44, 0x45, 0x46, 0x47, 0x48, 0x49, 0x4a, 0x53, 0x54, 0x55, 0x56, 0x57, 0x58, 0x59,
    0x5a, 0x63, 0x64, 0x65, 0x66, 0x67, 0x68, 0x69, 0x6a, 0x73, 0x74, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7a, 0x83,
    0x84, 0x85, 0x86, 0x87, 0x88, 0x89, 0x8a, 0x92, 0x93, 0x94, 0x95, 0x96, 0x97, 0x98, 0x99, 0x9a, 0xa2, 0xa3,
    0xa4, 0xa5, 0xa6, 0xa7, 0xa8, 0xa9, 0xaa, 0xb2, 0xb3, 0xb4, 0xb5, 0xb6, 0xb7, 0xb8, 0xb9, 0xba, 0xc2, 0xc3,
    0xc4, 0xc5, 0xc6, 0xc7, 0xc8, 0xc9, 0xca, 0xd2, 0xd3, 0xd4, 0xd5, 0xd6, 0xd7, 0xd8, 0xd9, 0xda, 0xe1, 0xe2,
    0xe3, 0xe4, 0xe5, 0xe6, 0xe7, 0xe8, 0xe9, 0xea, 0xf1, 0xf2, 0xf3, 0xf4, 0xf5, 0xf6, 0xf7, 0xf8, 0xf9, 0xfa]


def zigzag():
    """Natural position of each zigzag index (T.81 Figure A.6): walk the anti-diagonals, alternating direction."""
    order = []
    for s in range(15):
        cells = [(r, s - r) for r in range(8) if 0 <= s - r < 8]
        order += cells if s % 2 else cells[::-1]
    return np.array([r * 8 + c for r, c in order])


ZIGZAG = zigzag()


def huffman_table(bits, vals):
    """{(length, code): symbol} from the counts of codes of each length (T.81 Annex C)."""
    table, code, k = {}, 0, 0
    for length, n in enumerate(bits, start=1):
        for _ in range(n):
            table[(length, code)] = vals[k]
            code += 1
            k += 1
        code <<= 1
    return table


DC_TABLE = huffman_table(DC_BITS, DC_VALS)
AC_TABLE = huffman_table(AC_BITS, AC_VALS)


def quant_table(qf):
    """Table K.1 scaled by the quality factor, as Meteor does it (32-bit floats)."""
    qf = np.float32(qf)
    f = np.float32(5000.0) / qf if 20 < qf < 50 else np.float32(200.0) - np.float32(2.0) * qf
    q = (f / np.float32(100.0) * K1 + np.float32(0.5)).astype(np.int64)
    return np.maximum(q, 1)


def _idct_matrix():
    k = np.arange(8)
    c = np.where(k == 0, np.sqrt(0.5), 1.0)
    # basis[x, u] = C(u) / 2 cos((2x + 1) u pi / 16)  (T.81 A.3.3)
    return c[None, :] / 2 * np.cos((2 * k[:, None] + 1) * k[None, :] * np.pi / 16)


IDCT = _idct_matrix()


class _Bits:
    def __init__(self, data):
        self.bits = np.unpackbits(np.frombuffer(bytes(data), dtype=np.uint8))
        self.pos = 0

    def read(self, n):
        if self.pos + n > self.bits.size:
            raise EOFError
        v = 0
        for b in self.bits[self.pos:self.pos + n]:
            v = (v << 1) | int(b)
        self.pos += n
        return v

    def symbol(self, table):
        code = 0
        for length in range(1, 17):
            if self.pos >= self.bits.size:
                raise EOFError
            code = (code << 1) | int(self.bits[self.pos])
            self.pos += 1
            if (length, code) in table:
                return table[(length, code)]
        raise ValueError('no such code')


def _extend(v, size):
    """T.81 F.2.2.1: a value whose top bit is 0 is negative."""
    return v - (1 << size) + 1 if size and v < (1 << (size - 1)) else v


def decode_blocks(data, qf, count=14):
    """The 8 x 8 pixel blocks of one segment's entropy-coded data. Decoding stops at the first block that cannot be
    read (the blocks before it are kept); returns (blocks, number decoded)."""
    q = quant_table(qf)
    r = _Bits(data)
    out = np.zeros((count, 8, 8), dtype=np.uint8)
    dc = 0
    for b in range(count):
        coef = np.zeros(64)
        try:
            size = r.symbol(DC_TABLE)
            dc += _extend(r.read(size), size)
            coef[0] = dc
            k = 1
            while k < 64:
                rs_ = r.symbol(AC_TABLE)
                run, size = rs_ >> 4, rs_ & 15
                if size == 0:
                    if run == 15:                     # sixteen zeros
                        k += 16
                        continue
                    break                             # end of block
                k += run
                if k > 63:
                    raise ValueError('past the end of the block')
                coef[k] = _extend(r.read(size), size)
                k += 1
        except (EOFError, ValueError):
            return out, b
        natural = np.zeros(64)
        natural[ZIGZAG] = coef * q[ZIGZAG]
        pix = IDCT @ natural.reshape(8, 8) @ IDCT.T + 128.0
        out[b] = np.clip(np.round(pix), 0, 255).astype(np.uint8)
    return out, count


def _ms_diff(a, b):
    """The difference between two times of day in milliseconds, across midnight."""
    d = abs(a - b) % 86400000
    return min(d, 86400000 - d)


@dataclass
class Segment:
    apid: int
    seq: int
    mcun: int
    qf: int
    day: int
    ms: int
    blocks: np.ndarray                # 14 x 8 x 8
    decoded: int                      # how many of the 14 blocks were read


def parse_segment(packet):
    """A Segment from an image packet, or None if it is not a valid one."""
    d = packet.data
    if len(d) <= 14 or d[9] != 0 or d[10] != 0 or d[11:13] != b'\xff\xf0' or d[8] % 14 or d[8] > 182:
        return None
    blocks, n = decode_blocks(d[14:], d[13])
    if n == 0:
        return None
    return Segment(packet.apid, packet.seq, d[8], d[13], int.from_bytes(d[0:2], 'big'),
                   int.from_bytes(d[2:6], 'big'), blocks, n)


@dataclass
class Channel:
    apid: int
    base: int = None                  # the channel's first scan start (unwrapped count - MCUN / 14)
    scans: dict = field(default_factory=dict)       # scan -> 8 x 1568 pixels
    received: dict = field(default_factory=dict)    # scan -> 196 flags (block received)
    times: dict = field(default_factory=dict)       # scan -> milliseconds of the day of its first segment


class Imager:
    """Packets in (any APID; only 64-69 are used), one image per channel out."""

    def __init__(self):
        self.channels = {}
        self.last_seq = None
        self.wraps = 0
        self.stats = {'segments': 0, 'invalid': 0, 'misplaced': 0}

    def add(self, packet):
        # one 14-bit count for all APIDs: unwrap it
        if self.last_seq is not None and packet.seq < self.last_seq and self.last_seq - packet.seq > 8192:
            self.wraps += 1
        self.last_seq = packet.seq
        if not 64 <= packet.apid <= 69:
            return
        seg = parse_segment(packet)
        if seg is None:
            self.stats['invalid'] += 1
            return
        count = packet.seq + (self.wraps << 14)
        start = count - seg.mcun // 14
        ch = self.channels.setdefault(seg.apid, Channel(seg.apid))
        if ch.base is None:
            ch.base = start
        scan, rem = divmod(start - ch.base, SCAN_PACKETS)
        if rem or not 0 <= scan < MAX_SCANS:
            self.stats['misplaced'] += 1
            return
        self.stats['segments'] += 1
        rows = ch.scans.setdefault(scan, np.zeros((8, WIDTH), dtype=np.uint8))
        got = ch.received.setdefault(scan, np.zeros(WIDTH // 8, dtype=bool))
        ch.times.setdefault(scan, seg.ms)
        for b in range(seg.decoded):
            x = (seg.mcun + b) * 8
            rows[:, x:x + 8] = seg.blocks[b]
            got[seg.mcun + b] = True

    def composite(self, red, green, blue):
        """An RGB picture from three channels (APIDs), lined up by their segments' times: each scan of the first
        channel is matched with the scan of each other channel whose time is nearest, within half a scan. None if the
        first channel has no image or no scan of another matches."""
        ref = self.channels.get(red)
        if not ref or not ref.scans:
            return None
        period = self._scan_period(ref)
        if period is None:
            return None
        rows = sorted(ref.scans)
        planes = []
        for apid in (red, green, blue):
            ch = self.channels.get(apid)
            if not ch or not ch.scans:
                return None
            times = {s: t for s, t in ch.times.items()}
            plane = np.zeros((8 * len(rows), WIDTH), dtype=np.uint8)
            matched = 0
            for i, s in enumerate(rows):
                t = ref.times[s]
                best = min(times, key=lambda k: _ms_diff(times[k], t))
                if _ms_diff(times[best], t) <= period / 2:
                    plane[8 * i:8 * i + 8] = ch.scans[best]
                    matched += 1
            if matched == 0:
                return None
            planes.append(plane)
        return np.stack(planes, axis=-1)

    @staticmethod
    def _scan_period(ch):
        """The time between scans (ms): the median over consecutive scans received."""
        s = sorted(ch.times)
        d = [_ms_diff(ch.times[b], ch.times[a]) / (b - a) for a, b in zip(s, s[1:])]
        return float(np.median(d)) if d else None

    def image(self, apid):
        """(pixels, received) for a channel, rows from its first scan to its last; None if it has none."""
        ch = self.channels.get(apid)
        if not ch or not ch.scans:
            return None
        n = max(ch.scans) + 1
        img = np.zeros((8 * n, WIDTH), dtype=np.uint8)
        got = np.zeros((n, WIDTH // 8), dtype=bool)
        for s, rows in ch.scans.items():
            img[8 * s:8 * s + 8] = rows
            got[s] = ch.received[s]
        return img, got
