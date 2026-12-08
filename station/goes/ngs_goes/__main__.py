# NEDAP Ground Station (NGS) · station/goes/ngs_goes/__main__.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Command line, run from station/goes, on a recording of the HRIT broadcast (radio samples at 1694.1 MHz), or on a
file of corrected VCDUs (892 bytes each, as --frames writes them):

  python3 -m ngs_goes hrit.cs16 --rate 2400000 --format cs16 --to ~/ngs/inbox
  python3 -m ngs_goes --vcdus frames.bin --to ~/ngs/inbox
  rtl_sdr -f 1694100000 -s 2400000 - | python3 -m ngs_goes - --rate 2400000 --format cu8 --to ~/ngs/inbox

A source of "-" reads the samples from the standard input for as long as they come (the broadcast never stops), each
picture written as soon as all its segments are in. A summary line is printed every 10 minutes. If no frame is
corrected for --silence-limit seconds (default 900 for "-", off for a file), the decoder stops with exit status 4, so
the service starts the radio again (a stalled radio, or a pipe that went quiet, would otherwise wait for ever).

The pictures named by --products (default: the eight published, full-disk-fc and full-disk-ch02, -ch07, -ch08,
-ch09, -ch13, -ch14, -ch15; see products.py) go to <inbox>/goes/ as a PNG and its description (.json, written last), the form the upload reads
(station/upload/README.md); every picture written there is published, and the upload refuses any other GOES product,
so other names (meso-1-chNN, meso-2-chNN, meso-1-fc, meso-2-fc) are refused unless --unpublished is given, for a
folder that is not the inbox. --frames FILE
also writes every corrected VCDU, to compare with goestools or SatDump. --workers N demodulates in N worker processes
(for real time on the station's four cores). Running continuously from the radio is a later step (station/RESEARCH.md).
"""
import argparse
import os
import signal
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'common'))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'meteor'))

from ngs_common import iq  # noqa: E402
from ngs_meteor import receive  # noqa: E402

from . import bpsk, lrit, products  # noqa: E402

VCDU = 892
REPORT_S = 600.0


class _Silence(Exception):
    pass


def _silence(signum, frame):
    raise _Silence


def main(argv=None):
    ap = argparse.ArgumentParser(prog='ngs_goes', description='The NGS GOES HRIT decoder.')
    ap.add_argument('source', nargs='?', help='a recording of the broadcast (radio samples), or - for the standard '
                                              'input')
    ap.add_argument('--vcdus', metavar='FILE', help='read corrected VCDUs (892 bytes each) instead of a recording')
    ap.add_argument('--rate', type=float, help='the sample rate (Hz), for a recording')
    ap.add_argument('--format', default='cs16', choices=sorted(iq.FORMATS), help='sample format (default cs16)')
    ap.add_argument('--shift', type=float, default=0.0, metavar='HZ',
                    help="the signal's offset from the frequency the radio was tuned to")
    ap.add_argument('--workers', type=int, default=0, help='demodulate in this many worker processes (0: none)')
    ap.add_argument('--to', metavar='INBOX', help='the upload inbox; pictures go to INBOX/goes/')
    ap.add_argument('--products', default=','.join(products.DEFAULT_WANTED),
                    help='the pictures to write, separated by commas (default %(default)s)')
    ap.add_argument('--frames', metavar='FILE', help='also write every corrected VCDU (892 bytes each) to FILE')
    ap.add_argument('--unpublished', action='store_true',
                    help='allow products that are not published (only for a folder that is not the upload inbox)')
    ap.add_argument('--silence-limit', type=int, metavar='SECONDS',
                    help='stop with exit status 4 when no frame is corrected for this long (default 900 for -, '
                         'else off; 0 turns it off)')
    a = ap.parse_args(argv)
    if (a.source is None) == (a.vcdus is None):
        raise SystemExit('give either a recording or --vcdus FILE')
    if a.source is not None and (a.rate is None or a.rate < 2 * bpsk.SYMBOL_RATE):
        raise SystemExit(f'--rate must be given, at least {2 * bpsk.SYMBOL_RATE:g} Hz for 927,000 symbols a second')
    wanted = {w.strip() for w in a.products.split(',') if w.strip()}
    other = sorted(w for w in wanted if not products.PUBLISHED.match(w))
    if other and not a.unpublished:
        raise SystemExit(f"not published, so the upload would refuse them: {', '.join(other)} "
                         '(add --unpublished only when --to is not the upload inbox)')

    limit = a.silence_limit if a.silence_limit is not None else (900 if a.source == '-' else 0)
    if not 0 <= limit <= 86400:
        raise SystemExit('--silence-limit must be 0 (off) to 86400 seconds')
    rearm = min(5.0, limit / 4)                       # re-armed well inside the limit while frames come

    stream = lrit.FileStream()
    mosaic = products.Mosaic()
    composer = products.Composer()
    frames = open(a.frames, 'wb') if a.frames else None
    counts = {'cadus': 0, 'good': 0, 'files': 0, 'written': 0, 'last': [], 'reported': time.monotonic(),
              'armed': 0.0}

    def summary():
        s = stream.assembler.stats
        return (f"{counts['good']} of {counts['cadus']} frames used; {s['packets']} packets ({s['bad_crc']} bad CRC, "
                f"{s['lost_packets']} lost); {counts['files']} files; {mosaic.stats['pictures']} pictures; "
                f"{counts['written']} written" + (f" (last: {', '.join(counts['last'])})" if counts['last'] else ''))

    def arm():
        if limit:
            signal.alarm(limit)
            counts['armed'] = time.monotonic()

    def take_vcdu(v):
        counts['good'] += 1
        if limit and time.monotonic() - counts['armed'] > rearm:  # a frame came: the radio is alive
            arm()
        report()
        if frames:
            frames.write(v)
        for f in stream.process(v):
            counts['files'] += 1
            for pic in mosaic.add(f):
                for p in [pic] + composer.add(pic):
                    if p.name in wanted and a.to:
                        counts['last'] = (counts['last'] + [os.path.basename(products.save(p, a.to))])[-3:]
                        counts['written'] += 1

    def report():
        if time.monotonic() - counts['reported'] >= REPORT_S:
            counts['reported'] = time.monotonic()
            print(summary(), flush=True)

    def take(cadus):
        report()                                           # also while no frame comes
        for c in cadus:
            counts['cadus'] += 1
            if c.ok:
                take_vcdu(c.data)

    if limit:
        signal.signal(signal.SIGALRM, _silence)
        arm()
    status = 0
    try:
        if a.vcdus:
            with open(a.vcdus, 'rb') as f:
                while True:
                    v = f.read(VCDU)
                    if len(v) < VCDU:
                        break
                    counts['cadus'] += 1
                    take_vcdu(v)
        else:
            rx = receive.Receiver(symbol_rate=bpsk.SYMBOL_RATE, nrzm=True, dual=True, invert_g2=False)
            demod = (bpsk.ParallelDemodulator(a.rate, shift_hz=a.shift, workers=a.workers) if a.workers
                     else bpsk.Demodulator(a.rate, shift_hz=a.shift))
            try:
                f = sys.stdin.buffer if a.source == '-' else open(a.source, 'rb')
                try:
                    for chunk in iq.read_chunks(f, a.format, 1 << 20):
                        take(rx.process(demod.process(chunk)))
                finally:
                    if f is not sys.stdin.buffer:
                        f.close()
                take(rx.process(demod.flush()) + rx.flush())
            finally:
                if a.workers:
                    demod.close()
    except _Silence:
        print(f'no frame corrected for {limit} s: stopping, so the radio is started again', file=sys.stderr, flush=True)
        status = 4
    finally:
        if limit:
            signal.alarm(0)
        if frames:
            frames.close()

    print(summary(), flush=True)
    return status


if __name__ == '__main__':
    sys.exit(main())
