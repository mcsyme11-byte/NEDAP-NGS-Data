# NEDAP Ground Station (NGS) · station/aprs/ngs_aprs/compare.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Compares our frames with Dire Wolf's on the same recording (test levels 3 and 4 in station/RESEARCH.md).

  python3 -m ngs_aprs --audio 48000 rec.wav > ours.txt
  atest rec.wav > direwolf.txt
  python3 -m ngs_aprs.compare ours.txt direwolf.txt

Frames are read from lines in the text form SOURCE>DEST,PATH:information; Dire Wolf's leading "[0] " or
"[0.3] " is ignored, and so are its other lines. Frames are compared as multisets (the order and the times may
differ between programs). The output is counts only.

Two habits of Dire Wolf's printing are to confirm at the bench build, so neither is relied on: which repeated
digipeaters it marks with '*' (all, or only the last), and how it prints bytes that are not plain text. Before
comparing, every '*' is removed from the path, and every byte outside 0x20-0x7E is written as <0xNN> (as ours are).
"""
import collections
import re
import sys

FRAME = re.compile(r'^(?:\[[^\]]*\]\s*)?([A-Z0-9]{1,6}(?:-\d{1,2})?>[A-Z0-9]{1,6}(?:-\d{1,2})?(?:,[^:]*)?:.*)$')


def normalise(text):
    head, _, info = text.partition(':')
    info = ''.join(c if 0x20 <= ord(c) <= 0x7E else f'<0x{ord(c):02x}>' for c in info)
    return head.replace('*', '') + ':' + info


def read(lines):
    """Lines as text, each character one byte (read files as latin-1)."""
    out = collections.Counter()
    for line in lines:
        m = FRAME.match(line.removesuffix('\n'))         # only the line end: a frame may itself end in \r
        if m:
            out[normalise(m.group(1))] += 1
    return out


def compare(ours, ref):
    both = ours & ref
    n_ref = sum(ref.values())
    return {'ours': sum(ours.values()), 'reference': n_ref, 'both': sum(both.values()),
            'only_ours': sum((ours - ref).values()), 'only_reference': sum((ref - ours).values()),
            'share_of_reference_found': sum(both.values()) / n_ref if n_ref else None}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print('usage: python3 -m ngs_aprs.compare ours.txt reference.txt', file=sys.stderr)
        return 2
    with open(argv[0], encoding='latin-1', newline='') as a, open(argv[1], encoding='latin-1', newline='') as b:
        r = compare(read(a), read(b))
    for k, v in r.items():
        print(f'{k}: {v:.1%}' if k.startswith('share') and v is not None else f'{k}: {v}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
