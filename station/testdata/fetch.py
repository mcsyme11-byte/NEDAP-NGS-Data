#!/usr/bin/env python3
# NEDAP Ground Station (NGS) · station/testdata/fetch.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Downloads the public test recordings listed in README.md into this folder and checks each one's SHA-256; a file
whose checksum differs is deleted and reported. The recordings are never committed (.gitignore).

  python3 station/testdata/fetch.py            all
  python3 station/testdata/fetch.py modes1.bin one
"""
import hashlib
import os
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))

# name: (address, SHA-256, licence)
FILES = {
    'modes1.bin': ('https://raw.githubusercontent.com/antirez/dump1090/master/testfiles/modes1.bin',
                   '3a33e16025da8669149c780075950b4e908ca036ea21f9583c113f60d5fb3094', 'BSD-3-Clause'),
    # a real Meteor-M N2-4 pass (Nov 21, 2026), 2.4 s at 1.024 MS/s, tuned 150 kHz below the signal; and SatDump's
    # frames for it. From ccsds-meteor-lrpt-receiver (Rodean Azari), pinned to one commit
    'meteor-n2-4-2.4s.cu8': ('https://raw.githubusercontent.com/RodeanAzari/ccsds-meteor-lrpt-receiver/7893738e4e6072228c50c06fd72260db5eb42329/data/samples/2026-11-21T195100Z_meteor-m2-4_2.4s.cu8',
                             '9773c9abe9f5fb9f28852d783cd7b8d32879a01cb953b1ca654bc3c8dd3314b1', 'MIT'),
    'meteor-n2-4-satdump.cadu': ('https://raw.githubusercontent.com/RodeanAzari/ccsds-meteor-lrpt-receiver/7893738e4e6072228c50c06fd72260db5eb42329/data/samples/2026-11-21T195100Z_satdump.cadu',
                                 '76a09ecd78ae5ba387caaf77d9f7a7e37a1b8d8a94cea848d62881e444b87a15', 'MIT'),
}


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def fetch(name):
    url, want, _ = FILES[name]
    path = os.path.join(HERE, name)
    if os.path.exists(path) and sha256(path) == want:
        return f'{name}: already here, checksum good'
    tmp = path + '.part'
    with urllib.request.urlopen(url, timeout=60) as r, open(tmp, 'wb') as f:
        f.write(r.read())
    got = sha256(tmp)
    if got != want:
        os.remove(tmp)
        return f'{name}: CHECKSUM DIFFERS ({got}); not kept'
    os.replace(tmp, path)
    return f'{name}: downloaded, checksum good'


def main(argv):
    names = argv or list(FILES)
    bad = False
    for n in names:
        try:
            msg = fetch(n)
        except Exception as e:                      # noqa: BLE001  (report any failure plainly and go on)
            msg = f'{n}: could not download ({e})'
        print(msg)
        bad |= 'good' not in msg
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
