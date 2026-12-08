# NEDAP Ground Station (NGS) · station/adsb/ngs_adsb/__main__.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Command line, run from station/adsb:

  rtl_sdr -d <serial> -f 1090e6 -s 2.4e6 - | python3 -m ngs_adsb --rate 2.4e6 -        live, from the radio
  python3 -m ngs_adsb --rate 2.4e6 --format cu8 recording.bin                          a recording

Each message is written as an AVR line ('*8D4840D6...;'), the text format readsb and dump1090 also write, so the two
can be compared with ngs_adsb.compare. Nothing here is published (docs/SOURCES.md: not before ISED answers).
"""
import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', '..', 'common'))

from ngs_common import iq  # noqa: E402

from . import demod  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(prog='ngs_adsb', description='The NGS Mode S / ADS-B decoder.')
    ap.add_argument('source', help="a recording, or '-' for the radio's output on standard input")
    ap.add_argument('--rate', type=float, default=2.4e6, help='sample rate in Hz (default 2.4e6)')
    ap.add_argument('--format', default='cu8', choices=sorted(iq.FORMATS), help='sample format (default cu8)')
    ap.add_argument('--no-repair', action='store_true', help='accept only messages that check as received')
    ap.add_argument('--stats', action='store_true', help='print counts at the end (to standard error)')
    a = ap.parse_args(argv)

    d = demod.Demodulator(a.rate, repair=not a.no_repair)
    stream = sys.stdin.buffer if a.source == '-' else open(a.source, 'rb')
    out = sys.stdout
    try:
        for chunk in iq.read_chunks(stream, a.format, 262144):
            for f in d.process(chunk):
                out.write(f.avr() + '\n')
            out.flush()
        for f in d.flush():
            out.write(f.avr() + '\n')
    except (BrokenPipeError, KeyboardInterrupt):
        pass
    finally:
        if stream is not sys.stdin.buffer:
            stream.close()
    if a.stats:
        print(d.stats, file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
