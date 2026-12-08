# NEDAP Ground Station (NGS) · station/goes/ngs_goes/lrit.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""GOES HRIT's file layer: from corrected frames (CADUs) to whole files, with their LRIT headers read and their images
decompressed. Facts from NOAA's "LRIT Mission Specific Data" and CGMS's LRIT/HRIT specification, with goestools'
header definitions (BSD-2) read for the field sizes; see station/RESEARCH.md. The items marked there "to confirm" are
checked on the station's first real stream.

Layers, outermost first:

  VCDU (892 bytes)   6-byte header (version, spacecraft, virtual channel, counter), no insert zone, the M_PDU header
                     (first-header pointer, 11 bits; 2047 = none), 884 bytes of packets. Virtual channel 63 is fill.
                     Packets are taken out of each channel by ngs_meteor.packets.Demux, the same strict demux as Meteor.
  CP_PDU (packet)    6-byte header (APID, sequence flags, 14-bit count, length - 1), then the data, ending in a 2-byte
                     CRC (x^16 + x^12 + x^5 + 1, started at all ones, over the data before it; the length counts the
                     CRC). Sequence flags: 1 first, 0 middle, 2 last, 3 a whole file. APID 2047 is an idle packet.
  TP_PDU (file)      the first packet's data starts with a 10-byte transport header: a 16-bit file counter and the
                     file's length in bits (64 bits). The rest of the packets' data, joined, is the LRIT file -
                     except in a Rice-compressed image, where each packet after the headers is one scan line,
                     compressed on its own (rice.py).
  LRIT file          the headers (each: type, 2-byte length including these 3 bytes, fields), then the data.

Headers read here (big-endian): 0 primary (file type, total header length, data length in bits), 1 image structure
(bits per pixel, columns, lines, compression), 2 navigation, 3 data function, 4 annotation (the file name),
5 time stamp (CCSDS day-segmented: days since 1958-01-01, milliseconds of the day), 6 ancillary text, 7 key,
128 segment identification, 129 NOAA (product, sub-product, parameter, NOAA compression), 130 header structure,
131 Rice parameters, 132 DCS file name. Other types are kept as bytes.
"""
import binascii
import datetime
import os
import sys
from dataclasses import dataclass, field

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'meteor'))

from ngs_meteor import packets as P  # noqa: E402

from . import rice  # noqa: E402

INSERT_ZONE = 0
FILL_VCID = 63
IDLE_APID = 2047
TRANSPORT = 10                 # bytes of transport header in a file's first packet
MAX_PIXELS = 1 << 26           # the largest image accepted (a full disk is 5424 x 5424, about 2^24.8)
MAX_BITS = 16                  # bits per pixel accepted for Rice images (HRIT uses 8)
MIN_LENGTH = {0: 16, 1: 9, 2: 51, 5: 10, 128: 17, 129: 14, 131: 7}    # each header type's length, at least
SEQ_MOD = 1 << 14
EPOCH = datetime.datetime(1958, 1, 1, tzinfo=datetime.timezone.utc)


def crc(data):
    """The CP_PDU CRC (CRC-16/CCITT-FALSE: 0x1021, started at 0xFFFF; '123456789' -> 0x29B1)."""
    return binascii.crc_hqx(bytes(data), 0xFFFF)


class LritError(ValueError):
    pass


def _text(b):
    return bytes(b).split(b'\0')[0].decode('ascii', 'replace').rstrip()


def _u(b):
    return int.from_bytes(bytes(b), 'big')


def parse_headers(buf):
    """(headers, total header length) from the start of an LRIT file. headers: {type: dict or bytes}."""
    if len(buf) < 16 or buf[0] != 0 or _u(buf[1:3]) != 16:
        raise LritError('a file starts with a 16-byte primary header')
    total = _u(buf[4:8])
    if total < 16 or total > len(buf):
        raise LritError('the total header length is wrong')
    out = {}
    pos = 0
    while pos < total:
        if pos + 3 > total:
            raise LritError('a header runs past the total header length')
        t, n = buf[pos], _u(buf[pos + 1:pos + 3])
        if n < max(3, MIN_LENGTH.get(t, 3)) or pos + n > total or (t == 0) != (pos == 0):
            raise LritError(f'header type {t} has a bad length ({n}) or place')
        h = bytes(buf[pos + 3:pos + n])
        out[t] = _field(t, h)
        pos += n
    return out, total


def _field(t, h):
    try:
        if t == 0:
            return {'file_type': h[0], 'total_header_length': _u(h[1:5]), 'data_length_bits': _u(h[5:13])}
        if t == 1:
            return {'bits_per_pixel': h[0], 'columns': _u(h[1:3]), 'lines': _u(h[3:5]), 'compression': h[5]}
        if t == 2:
            s = [int.from_bytes(h[32 + 4 * i:36 + 4 * i], 'big', signed=True) for i in range(4)]
            return {'projection': _text(h[:32]), 'column_scaling': s[0], 'line_scaling': s[1],
                    'column_offset': s[2], 'line_offset': s[3]}
        if t in (4, 6, 130, 132):
            return {'text': _text(h)}
        if t == 5:
            days, ms = _u(h[1:3]), _u(h[3:7])
            return {'time': EPOCH + datetime.timedelta(days=days, milliseconds=ms)}
        if t == 128:
            f = [_u(h[2 * i:2 * i + 2]) for i in range(7)]
            return dict(zip(('image_id', 'segment', 'start_column', 'start_line', 'max_segment', 'max_column',
                             'max_line'), f))
        if t == 129:
            return {'agency': _text(h[:4]), 'product': _u(h[4:6]), 'subproduct': _u(h[6:8]),
                    'parameter': _u(h[8:10]), 'noaa_compression': h[10]}
        if t == 131:
            return {'flags': _u(h[0:2]), 'pixels_per_block': h[2], 'lines_per_packet': h[3]}
    except IndexError:
        raise LritError(f'header type {t} is too short') from None
    return h


@dataclass
class LritFile:
    vcid: int
    apid: int
    counter: int                   # from the transport header
    headers: dict
    data: bytes                    # the file's data after its headers (an image's, decompressed)
    image: object = None           # numpy lines x columns, for image files
    lost_lines: int = 0            # image lines missing or damaged, filled with zeros
    notes: list = field(default_factory=list)

    @property
    def name(self):
        return self.headers.get(4, {}).get('text', '')

    @property
    def file_type(self):
        return self.headers[0]['file_type']


class _File:
    def __init__(self, vcid, apid, first, seq):
        if len(first) < TRANSPORT:
            raise LritError('a first packet shorter than the transport header')
        self.vcid, self.apid, self.seq = vcid, apid, seq
        self.counter = _u(first[0:2])
        self.length_bits = _u(first[2:10])
        self.head = bytearray()
        self.headers = None
        self.total = None
        self.data = bytearray()
        self.lines = None              # for Rice images: the decoded lines
        self.rice = None
        self.lost = 0
        self.notes = []
        self.add(first[TRANSPORT:])

    def add(self, payload):
        if self.headers is None:
            self.head += payload
            if len(self.head) < 16:
                return
            if self.total is None:
                self.total = _u(self.head[4:8])
                if self.head[0] != 0 or _u(self.head[1:3]) != 16 or self.total < 16:
                    raise LritError('not an LRIT primary header')
            if len(self.head) < self.total:
                return
            self.headers, _ = parse_headers(self.head)
            rest = bytes(self.head[self.total:])
            self.head = self.head[:self.total]
            self._setup()
            if rest or self.rice is None:
                self._body(rest)
            return
        self._body(payload)

    def _setup(self):
        h = self.headers
        img = h.get(1)
        if h[0]['file_type'] != 0 or not isinstance(img, dict) or img['compression'] != 1:
            return
        rp = h.get(131)
        if not isinstance(rp, dict):
            raise LritError('a Rice-compressed image without its Rice header (131)')
        if rp['lines_per_packet'] not in (0, 1):
            raise LritError(f"{rp['lines_per_packet']} lines per packet is not supported (to confirm)")
        if not 1 <= img['bits_per_pixel'] <= MAX_BITS or rp['pixels_per_block'] not in (8, 16, 32, 64):
            raise LritError('Rice parameters outside those supported')
        if not 0 < img['lines'] * img['columns'] <= MAX_PIXELS:
            raise LritError('an image larger than accepted')
        self.rice = (img['bits_per_pixel'], img['columns'], rp['pixels_per_block'], rp['flags'] | rice.RAW)
        self.lines = []

    def _body(self, payload):
        if self.rice is None:
            self.data += payload
            return
        n, cols, ppb, opts = self.rice
        if len(self.lines) >= self.headers[1]['lines']:
            if 'more lines than the image has' not in self.notes:
                self.notes.append('more lines than the image has')
            return
        try:
            self.lines.append(rice.decode(payload, n, cols, ppb, opts))
        except (rice.RiceError, ValueError):
            self.lines.append(None)
            self.lost += 1

    def partial(self):
        """Whether the file can be given out unfinished: a Rice image past its headers (missing lines black)."""
        return self.rice is not None and self.headers is not None

    def skip(self, packets):
        """`packets` packets were lost. True if the file can go on: a Rice image past its headers with at least that
        many lines left (the lost lines are kept as black and counted). Otherwise the gap cannot be this file's alone."""
        if not self.partial() or packets >= self.headers[1]['lines'] - len(self.lines) + 1:
            return False
        self.lines += [None] * packets
        self.lost += packets
        return True

    def finish(self):
        if self.headers is None:
            raise LritError('a file that ended inside its headers')
        img = self.headers.get(1) if self.headers[0]['file_type'] == 0 else None
        image = None
        data = bytes(self.data)
        if isinstance(img, dict):
            n, cols, lines = img['bits_per_pixel'], img['columns'], img['lines']
            dtype = np.uint8 if n <= 8 else np.dtype('>u2')
            if self.rice is not None:
                got = self.lines[:lines]
                self.lost += lines - len(got)
                image = np.zeros((lines, cols), np.uint8 if n <= 8 else np.uint16)
                for i, g in enumerate(got):
                    if g is not None:
                        image[i] = g
                data = image.astype(dtype).tobytes()
            elif n in (8, 16) and len(data) == lines * cols * (n // 8):
                image = np.frombuffer(data, dtype).reshape(lines, cols)
                if n == 16:
                    image = image.astype(np.uint16)
            elif img['compression'] == 0:
                self.notes.append(f'an uncompressed image of {n} bits per pixel that is not read here')
        want = self.headers[0]['data_length_bits']
        if want != len(data) * 8:
            self.notes.append(f'data length {len(data) * 8} bits, the header says {want}')
        return LritFile(self.vcid, self.apid, self.counter, self.headers, data, image, self.lost, self.notes)


class Assembler:
    """Packets of each virtual channel in, whole LRIT files out."""

    def __init__(self):
        self.open = {}                 # (vcid, apid) -> _File
        self.last = {}                 # (vcid, apid) -> last sequence count
        self.stats = {'packets': 0, 'idle': 0, 'bad_crc': 0, 'orphans': 0, 'dropped': 0, 'files': 0,
                      'lost_packets': 0, 'bad_files': 0, 'unfinished': 0, 'repeated': 0}

    def process(self, vcid, packet):
        """The files this packet completes (a list)."""
        s = self.stats
        if packet.apid == IDLE_APID:
            s['idle'] += 1
            return []
        s['packets'] += 1
        key = (vcid, packet.apid)
        d = packet.data
        if len(d) < 3 or crc(d[:-2]) != _u(d[-2:]):
            s['bad_crc'] += 1
            return []                  # counted as lost when the next good packet shows the gap
        payload = d[:-2]
        f = self.open.get(key)
        out = []
        if key in self.last:
            if packet.seq == self.last[key]:
                s['repeated'] += 1     # the same packet again (a frame given twice): ignored
                return []
            lost = (packet.seq - self.last[key] - 1) % SEQ_MOD
            if lost:
                s['lost_packets'] += lost
                if f is not None and not f.skip(lost):
                    self._close(key, out)
                    f = None
        self.last[key] = packet.seq
        try:
            if packet.seq_flags in (1, 3):
                if f is not None:
                    self._close(key, out)
                f = self.open[key] = _File(vcid, packet.apid, payload, packet.seq)
            elif f is None:
                s['orphans'] += 1
                return out
            else:
                f.add(payload)
            if packet.seq_flags in (2, 3):
                del self.open[key]
                out.append(f.finish())
                s['files'] += 1
        except LritError:
            s['bad_files'] += 1
            self.open.pop(key, None)
        return out

    def _close(self, key, out):
        """A file that will not get its last packet: a Rice image past its headers is given out with its missing
        lines black; anything else is dropped."""
        f = self.open.pop(key, None)
        if f is None:
            return
        if f.partial():
            try:
                out.append(f.finish())
                self.stats['files'] += 1
                self.stats['unfinished'] += 1
                return
            except LritError:
                pass
        self.stats['dropped'] += 1


class FileStream:
    """Corrected CADU data (892-byte VCDUs) in, LRIT files out: the demux of every virtual channel but fill, and the
    assembler."""

    def __init__(self):
        self.demux = {}
        self.assembler = Assembler()
        self.stats = {'vcdus': 0, 'fill': 0, 'bad_version': 0, 'bad_size': 0}

    def process(self, vcdu_bytes):
        if len(vcdu_bytes) != 892:
            self.stats['bad_size'] += 1
            return []
        v = P.parse_vcdu(vcdu_bytes, INSERT_ZONE)
        self.stats['vcdus'] += 1
        if v.vcid == FILL_VCID:
            self.stats['fill'] += 1
            return []
        if v.version != 1:
            self.stats['bad_version'] += 1
            return []
        dm = self.demux.get(v.vcid)
        if dm is None:
            dm = self.demux[v.vcid] = P.Demux(v.vcid)
        out = []
        for p in dm.process(v):
            out += self.assembler.process(v.vcid, p)
        return out
