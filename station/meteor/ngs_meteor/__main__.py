# NEDAP Ground Station (NGS) · station/meteor/ngs_meteor/__main__.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Command line, run from station/meteor, on a recording of one Meteor-M pass (radio samples at 137.1 or 137.9 MHz):

  python3 -m ngs_meteor pass.cu8 --rate 288000 --start 2026-12-24T18:30:00 --satellite "Meteor-M N2-4" --to ~/ngs/inbox

The samples are read as they come (cu8, as rtl_sdr writes them; --format cs16 or cf32 for others), at any rate of
180 kHz or more (above about 324 kHz they are filtered and brought down first), so a whole pass needs little memory.
--shift gives the signal's offset from the frequency the radio was tuned to. The pictures of the pass go to <inbox>/meteor/<start>/: one PNG per MSU-MR channel received
(msu-mr-1 ... msu-mr-6) and the natural-colour rgb-221 (channel 2 as red and green, channel 1 as blue) when both
channels are there; then pass.json (start, satellite, products), written last, the form the upload reads
(station/upload/README.md). --frames FILE also writes every corrected VCDU (892 bytes each), to compare with SatDump
(compare.py). --qpsk reads plain QPSK (earlier Meteor satellites) instead of offset QPSK with NRZ-M.

Exit status: 0 when pictures were written, 3 when nothing was decoded (the scheduler then counts the pass as failed).
"""
import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'common'))

from ngs_common import iq  # noqa: E402

from . import msumr, packets, qpsk, receive  # noqa: E402

PRODUCTS = {64: 'msu-mr-1', 65: 'msu-mr-2', 66: 'msu-mr-3', 67: 'msu-mr-4', 68: 'msu-mr-5', 69: 'msu-mr-6'}


def utc(text):
    """A time given on the command line, in UTC: a time with a zone is converted; one without is taken as UTC."""
    t = datetime.fromisoformat(text)
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


def _write_png(path, pixels):
    from PIL import Image
    folder = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix='.tmp-', suffix='.png')
    with os.fdopen(fd, 'wb') as f:
        Image.fromarray(pixels).save(f, 'PNG')
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def save(imager, folder, start, satellite):
    """The pictures, then pass.json (written last, through a temporary name). Returns the products written."""
    os.makedirs(folder, exist_ok=True)
    products = {}
    for apid, name in PRODUCTS.items():
        got = imager.image(apid)
        if got is not None:
            _write_png(os.path.join(folder, name + '.png'), got[0])
            products[name] = name + '.png'
    rgb = imager.composite(65, 65, 64)
    if rgb is not None:
        _write_png(os.path.join(folder, 'rgb-221.png'), rgb)
        products['rgb-221'] = 'rgb-221.png'
    if products:
        desc = {'start': start.strftime('%Y-%m-%dT%H:%M:%SZ'), 'satellite': satellite, 'products': products}
        fd, tmp = tempfile.mkstemp(dir=folder, prefix='.tmp-')
        with os.fdopen(fd, 'w') as f:
            json.dump(desc, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, os.path.join(folder, 'pass.json'))
    return products


def main(argv=None):
    ap = argparse.ArgumentParser(prog='ngs_meteor', description='The NGS Meteor-M LRPT decoder.')
    ap.add_argument('source', help='a recording of one pass (radio samples)')
    ap.add_argument('--rate', type=float, required=True, help='the sample rate (Hz)')
    ap.add_argument('--format', default='cu8', choices=sorted(iq.FORMATS), help='sample format (default cu8)')
    ap.add_argument('--start', required=True, help='when the recording started (UTC unless a zone is given)')
    ap.add_argument('--satellite', default='Meteor-M N2-4', help='the satellite, as published')
    ap.add_argument('--to', metavar='INBOX', help='the upload inbox; pictures go to INBOX/meteor/<start>/')
    ap.add_argument('--frames', metavar='FILE', help='also write every corrected VCDU (892 bytes each) to FILE')
    ap.add_argument('--shift', type=float, default=0.0, metavar='HZ',
                    help="the signal's offset from the frequency the radio was tuned to (e.g. 150000 when tuned to "
                         "137.75 MHz for a signal at 137.9)")
    ap.add_argument('--qpsk', action='store_true', help='plain QPSK (earlier satellites), not offset QPSK and NRZ-M')
    a = ap.parse_args(argv)
    if a.rate < 2.5 * qpsk.SYMBOL_RATE:
        raise SystemExit(f'--rate must be at least {2.5 * qpsk.SYMBOL_RATE:g} Hz for 72,000 symbols a second')

    start = utc(a.start)
    offset = not a.qpsk
    demod = qpsk.Demodulator(a.rate, offset=offset, shift_hz=a.shift)
    rx = receive.Receiver(nrzm=offset, dual=not offset, invert_g2=not offset)
    demux = packets.Demux()
    imager = msumr.Imager()
    frames = open(a.frames, 'wb') if a.frames else None
    counts = {'cadus': 0, 'good': 0}

    def take(cadus):
        for c in cadus:
            counts['cadus'] += 1
            if not c.ok:
                continue
            counts['good'] += 1
            if frames:
                frames.write(c.data)
            for p in demux.process(packets.parse_vcdu(c.data)):
                imager.add(p)

    try:
        with open(a.source, 'rb') as f:
            for chunk in iq.read_chunks(f, a.format, 1 << 20):
                take(rx.process(demod.process(chunk)))
        take(rx.process(demod.flush()) + rx.flush())
    finally:
        if frames:
            frames.close()

    folder = os.path.join(os.path.expanduser(a.to), 'meteor', start.strftime('%Y%m%dT%H%M%SZ')) if a.to else '.'
    products = save(imager, folder, start, a.satellite) if counts['good'] else {}
    print(f"{counts['good']} of {counts['cadus']} frames corrected; {demux.stats['packets']} packets; "
          f"{imager.stats['segments']} image segments; products: {', '.join(products) or 'none'}")
    return 0 if products else 3


if __name__ == '__main__':
    sys.exit(main())
