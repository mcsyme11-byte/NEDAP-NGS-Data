# NEDAP Ground Station (NGS) · station/goes/ngs_goes/sim.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Our own GOES HRIT transmitter above the frames, for tests: LRIT files with their headers, the packets that carry
them (transport header, CRC), Rice-coded scan lines, and VCDUs. The layouts are in lrit.py and rice.py.

The Rice lines here use only the "no compression" option (every block: the all-ones ID, then the values in n bits),
which is valid CCSDS 121.0 that any decoder must read; the tests use libaec, when installed, for compressed lines.
"""
import datetime
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'meteor'))

from ngs_meteor import sim as MS  # noqa: E402

from . import lrit as L  # noqa: E402
from . import rice  # noqa: E402

MAX_DATA = 8190                     # bytes in a packet's data field, the CRC included


def header(t, body):
    body = bytes(body)
    return bytes([t]) + (len(body) + 3).to_bytes(2, 'big') + body


def image_structure(bits, columns, lines, compression):
    return header(1, bytes([bits]) + columns.to_bytes(2, 'big') + lines.to_bytes(2, 'big') + bytes([compression]))


def annotation(text):
    return header(4, text.encode('ascii'))


def time_stamp(when):
    d = when - L.EPOCH
    ms = (d - datetime.timedelta(days=d.days)) // datetime.timedelta(milliseconds=1)
    return header(5, b'\x40' + d.days.to_bytes(2, 'big') + int(ms).to_bytes(4, 'big'))


def segment(image_id, number, start_column, start_line, max_segment, max_column, max_line):
    return header(128, b''.join(v.to_bytes(2, 'big') for v in
                                (image_id, number, start_column, start_line, max_segment, max_column, max_line)))


def noaa(product, subproduct, parameter, compression):
    return header(129, b'NOAA' + product.to_bytes(2, 'big') + subproduct.to_bytes(2, 'big') +
                  parameter.to_bytes(2, 'big') + bytes([compression]))


def rice_header(flags=49, pixels_per_block=16, lines_per_packet=1):
    return header(131, flags.to_bytes(2, 'big') + bytes([pixels_per_block, lines_per_packet]))


def lrit_header(file_type, secondary, data_bits):
    """The primary header followed by the secondary headers (bytes)."""
    secondary = b''.join(secondary)
    total = 16 + len(secondary)
    return header(0, bytes([file_type]) + total.to_bytes(4, 'big') + data_bits.to_bytes(8, 'big')) + secondary


def rice_line(samples, n, block=16, nn=True):
    """One scan line, Rice-coded with the no-compression option in every block (with the predictor when nn)."""
    x = np.asarray(samples, np.int64)
    xmax = (1 << n) - 1
    if nn:
        prev = np.concatenate([[x[0]], x[:-1]])
        delta = x - prev
        theta = np.minimum(prev, xmax - prev)
        m = np.where((delta >= 0) & (delta <= theta), 2 * delta,
                     np.where((delta < 0) & (-delta <= theta), 2 * -delta - 1, theta + np.abs(delta)))
        m[0] = x[0]                                  # the reference sample
    else:
        m = x.copy()
    pad = (-len(m)) % block
    m = np.concatenate([m, np.zeros(pad, np.int64)])
    idl = rice.id_length(n)
    bits = []
    for b in range(len(m) // block):
        bits.append(format((1 << idl) - 1, f'0{idl}b'))
        bits += [format(int(v), f'0{n}b') for v in m[b * block:(b + 1) * block]]
    s = ''.join(bits)
    s += '0' * ((-len(s)) % 8)
    return int(s, 2).to_bytes(len(s) // 8, 'big')


def cp_pdu(apid, seq, flags, data):
    """A CP_PDU: 6-byte header, the data, the CRC."""
    body = bytes(data) + L.crc(data).to_bytes(2, 'big')
    if not 1 <= len(body) <= MAX_DATA:
        raise ValueError('a packet carries 1 to 8190 bytes, the CRC included')
    h = bytes([apid >> 8, apid & 0xFF, (flags << 6) | (seq >> 8), seq & 0xFF]) + (len(body) - 1).to_bytes(2, 'big')
    return h + body


def file_packets(apid, seq, counter, head, body_pieces, length_bits):
    """The packets carrying one file: the first holds the transport header and `head`; each body piece follows in a
    packet of its own (a Rice line, or a slice of the data). Returns (packets, next sequence count)."""
    pieces = [counter.to_bytes(2, 'big') + length_bits.to_bytes(8, 'big') + bytes(head)] + list(body_pieces)
    out = []
    for i, p in enumerate(pieces):
        flags = 3 if len(pieces) == 1 else 1 if i == 0 else 2 if i == len(pieces) - 1 else 0
        out.append(cp_pdu(apid, seq, flags, p))
        seq = (seq + 1) % L.SEQ_MOD
    return out, seq


def data_file(apid, seq, counter, file_type, secondary, data, piece=4000):
    """A file whose data is carried as is (text, an uncompressed image)."""
    data = bytes(data)
    head = lrit_header(file_type, secondary, len(data) * 8)
    first = head + data[:piece]
    rest = [data[i:i + piece] for i in range(piece, len(data), piece)]
    return file_packets(apid, seq, counter, first, rest, len(head) * 8 + len(data) * 8)


def rice_image(apid, seq, counter, image, n=8, block=16, flags=49, extra=(), coder=None):
    """A Rice-compressed image file: headers in the first packet, then one coded line per packet. `coder(line)`
    codes a line (default: rice_line)."""
    image = np.asarray(image)
    lines, cols = image.shape
    coder = coder or (lambda line: rice_line(line, n, block, bool(flags & rice.NN)))
    data_bits = lines * cols * (8 if n <= 8 else 16)
    head = lrit_header(0, [image_structure(n, cols, lines, 1), *extra, rice_header(flags, block, 1)], data_bits)
    return file_packets(apid, seq, counter, head, [coder(r) for r in image], len(head) * 8 + data_bits)


def idle(seq=0, size=100):
    return bytes([0x07, 0xFF, 0xC0 | (seq >> 8), seq & 0xFF]) + (size - 1).to_bytes(2, 'big') + b'\x55' * size


def vcdus(packet_list, vcid, counter=0):
    """VCDUs (892 bytes, no insert zone) carrying the packets, ending with an idle packet so the last is complete."""
    return MS.vcdus(list(packet_list) + [idle()], vcid=vcid, counter=counter, insert_zone=L.INSERT_ZONE)


def fill(counter=0):
    return MS.vcdu(L.FILL_VCID, counter, MS.P.NO_HEADER, b'\x55' * 884, insert_zone=L.INSERT_ZONE)


def ancillary(pairs):
    return header(6, ';'.join(f'{k}={v}' for k, v in pairs).encode('ascii'))


def cmip_segments(image, band, time, satellite=19, sector='F', segments=3, image_id=1, apid=900, seq=0, counter=0,
                  order=None):
    """The packets of one ABI CMIP picture split into `segments` strips, each its own Rice-compressed file with the
    headers NOAA sends (as lrit.py and products.py read them). `order`: the segments' sending order (default 1..n).
    Returns (packets, next sequence count)."""
    image = np.asarray(image)
    lines, cols = image.shape
    edges = np.linspace(0, lines, segments + 1).astype(int)
    name = (f"OR_ABI-L2-CMIP{sector}-M6C{band:02d}_G{satellite}_s{time.strftime('%Y%j%H%M%S')}0_"
            f"e{time.strftime('%Y%j%H%M%S')}0_c{time.strftime('%Y%j%H%M%S')}0.lrit")
    region = 'Full Disk' if sector == 'F' else 'Mesoscale'
    stamp = time.strftime('%Y-%m-%dT%H:%M:%S') + f'.{time.microsecond // 100000}Z'
    out = []
    for k in (order or range(1, segments + 1)):
        part = image[edges[k - 1]:edges[k]]
        extra = [noaa(satellite, 0, band, 0), annotation(name), time_stamp(time),
                 ancillary([('Time of frame start', stamp), ('Satellite', f'G{satellite}'), ('Instrument', 'ABI'),
                            ('Channel', band), ('Imaging Mode', 'ABI Mode 6'), ('Region', region),
                            ('Resolution', '2km at nadir'), ('Segmented', 'yes')]),
                 segment(image_id, k, 0, int(edges[k - 1]), segments, cols, lines)]
        p, seq = rice_image(apid, seq, counter, part, extra=extra)
        counter = (counter + 1) % (1 << 16)
        out += p
    return out, seq
