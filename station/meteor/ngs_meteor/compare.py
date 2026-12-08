# NEDAP Ground Station (NGS) · station/meteor/ngs_meteor/compare.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Compares our corrected frames with SatDump's on the same recording (test level 4, at the station):

  python3 -m ngs_meteor.compare ours.vcdu satdump.cadu

ours.vcdu is what `python3 -m ngs_meteor ... --frames ours.vcdu` writes (892-byte VCDUs, corrected); satdump.cadu is
SatDump's 1024-byte CADUs, of which only the 892 data bytes (offsets 4 to 895) are compared: SatDump leaves its parity
bytes and markers as received (ccsds-meteor-lrpt-receiver's signal-spec.md). Frames are matched by their VCDU counter
and virtual channel, so frames only one program read are counted, not compared. The output is counts only.
"""
import sys


def read(path, size, offset):
    out = {}
    with open(path, 'rb') as f:
        while True:
            b = f.read(size)
            if len(b) < size:
                break
            v = b[offset:offset + 892]
            out[(v[1] & 0x3F, int.from_bytes(v[2:5], 'big'))] = v    # (virtual channel, counter)
    return out


def compare(ours, theirs):
    both = set(ours) & set(theirs)
    same = sum(ours[k] == theirs[k] for k in both)
    return {'ours': len(ours), 'satdump': len(theirs), 'both': len(both), 'equal': same,
            'only_ours': len(set(ours) - both), 'only_satdump': len(set(theirs) - both)}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        raise SystemExit('usage: python3 -m ngs_meteor.compare ours.vcdu satdump.cadu')
    r = compare(read(argv[0], 892, 0), read(argv[1], 1024, 4))
    print(' '.join(f'{k}={v}' for k, v in r.items()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
