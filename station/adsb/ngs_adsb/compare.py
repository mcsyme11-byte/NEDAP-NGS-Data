# NEDAP Ground Station (NGS) · station/adsb/ngs_adsb/compare.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Compares our decoder's messages with a reference decoder's (readsb on the station), on the same samples
(test levels 3 and 4 in station/RESEARCH.md).

  python3 -m ngs_adsb.compare ours.avr readsb.avr

Both files hold AVR lines ('*8D...;', optionally with '@<timestamp>' before the hex, as some decoders write); blank
and other lines are ignored. Messages are compared as multisets of their bytes, since the two decoders time-stamp
differently. The report says how many each found, how many both found, and which formats each missed.
"""
import collections
import re
import sys

def read_avr(lines):
    out = collections.Counter()
    for line in lines:
        line = line.strip()
        m = re.match(r'^\*([0-9A-Fa-f]{14}|[0-9A-Fa-f]{28});$', line) or re.match(
            r'^@[0-9A-Fa-f]{12}([0-9A-Fa-f]{14}|[0-9A-Fa-f]{28});$', line)
        if m:
            out[m.group(1).upper()] += 1
    return out


def df_of(hexmsg):
    d = int(hexmsg[:2], 16) >> 3
    return 24 if d >= 24 else d


def compare(ours, ref):
    both = ours & ref
    only_ours = ours - ref
    only_ref = ref - ours

    def by_df(c):
        out = collections.Counter()
        for h, n in c.items():
            out[df_of(h)] += n
        return dict(sorted(out.items()))
    return {
        'ours': sum(ours.values()), 'reference': sum(ref.values()), 'both': sum(both.values()),
        'only_ours': sum(only_ours.values()), 'only_reference': sum(only_ref.values()),
        'only_ours_by_df': by_df(only_ours), 'only_reference_by_df': by_df(only_ref),
        'share_of_reference_found': (sum(both.values()) / sum(ref.values())) if ref else None,
    }


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[3].strip(), file=sys.stderr)
        return 2
    with open(argv[0]) as a, open(argv[1]) as b:
        r = compare(read_avr(a), read_avr(b))
    for k, v in r.items():
        print(f'{k}: {v:.1%}' if k.startswith('share') and v is not None else f'{k}: {v}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
