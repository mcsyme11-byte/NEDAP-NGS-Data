#!/usr/bin/env python3
# NEDAP Ground Station (NGS) · dev/check_data.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
#
# The check before every upload (docs/RETENTION.md, step 4) and on every push (.github/workflows/check.yml).
#
#   python3 dev/check_data.py <folder>     checks a copy of the data branch; exits 1 on any problem
#   python3 dev/check_data.py --self-test  checks the checker against made-up good and bad files
#
# It refuses (docs/PRIVACY.md, docs/FORMAT.md, docs/RETENTION.md):
#   - file types other than .json, .jpg, .jpeg, .png, .webp (so no SatDump products, which can hold the position)
#   - pictures carrying metadata: JPEG APP1 (EXIF, XMP) or APP13 segments; PNG tEXt, zTXt, iTXt or eXIf chunks;
#     WebP EXIF or XMP chunks
#   - JSON with a key that names a position (lat, lon, latitude, longitude, altitude, qth, locator, grid, position,
#     coordinates, geo) or a pass start, end or prediction (aos, los, tca, pass_start, pass_end, prediction)
#   - Meteor and ISS times finer than the hour or the day
#   - files over 5 MB, a folder over 300 MB
#   - an index.json without schema 1, or listing a file that is missing, or a picture file it does not list
# The data branch also carries .github/workflows/check.yml (GitHub runs a check only on a branch holding it); the
# .github folder at the top is not data and is skipped.
# Standard library only, so the station can run it without installing anything.

import json
import os
import re
import struct
import sys
import tempfile

ALLOWED = ('.json', '.jpg', '.jpeg', '.png', '.webp')
MAX_FILE = 5 * 1024 * 1024
MAX_TOTAL = 300 * 1024 * 1024
BAD_KEYS = re.compile(r'^(lat|lng|lon|long|latitude|longitude|alt|altitude|elevation_m|qth|locator|grid|gridsquare|'
                      r'maidenhead|position|coords?|coordinates|geo|geometry|location|address|'
                      r'aos|los|tca|pass_start|pass_end|start_time|end_time|predictions?|next_pass)$', re.I)
HOUR = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}$')
DAY = re.compile(r'^\d{4}-\d{2}-\d{2}$')
FULL = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$')
# The GOES products published (decided Dec 8, 2026, docs/RETENTION.md): the seven full-disk ABI bands that HRIT
# carries, and the false-colour picture once the station makes it. Mesoscale sectors are not published.
GOES_PRODUCT = re.compile(r'^full-disk-(ch(02|07|08|09|13|14|15)|fc)$')


def jpeg_problem(b):
    if not b.startswith(b'\xff\xd8'):
        return 'not a JPEG file'
    i = 2
    while i + 4 <= len(b):
        if b[i] != 0xFF:
            return 'damaged JPEG structure'
        marker = b[i + 1]
        if marker in (0xD9, 0xDA):          # end of image, or start of the picture data: no more headers
            return None
        if 0xD0 <= marker <= 0xD7 or marker == 0x01:
            i += 2
            continue
        length = struct.unpack('>H', b[i + 2:i + 4])[0]
        if marker in (0xE1, 0xED):          # APP1 (EXIF, XMP), APP13 (IPTC)
            return 'picture metadata (JPEG APP%d segment)' % (marker - 0xE0)
        i += 2 + length
    return 'damaged JPEG structure'


def png_problem(b):
    if not b.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'not a PNG file'
    i = 8
    while i + 8 <= len(b):
        length, kind = struct.unpack('>I4s', b[i:i + 8])
        if kind in (b'tEXt', b'zTXt', b'iTXt', b'eXIf'):
            return 'picture metadata (PNG %s chunk)' % kind.decode()
        if kind == b'IEND':
            return None
        i += 12 + length
    return 'damaged PNG structure'


def webp_problem(b):
    if not (b[:4] == b'RIFF' and b[8:12] == b'WEBP'):
        return 'not a WebP file'
    i = 12
    while i + 8 <= len(b):
        kind, length = struct.unpack('<4sI', b[i:i + 8])
        if kind in (b'EXIF', b'XMP '):
            return 'picture metadata (WebP %s chunk)' % kind.decode().strip()
        i += 8 + length + (length & 1)
    return None


def walk_json(obj, path, problems, name):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if BAD_KEYS.match(str(k)):
                problems.append(f'{name}: {path}{k}: a key that names a position or a pass time is never published')
            walk_json(v, f'{path}{k}.', problems, name)
    elif isinstance(obj, list):
        for n, v in enumerate(obj):
            walk_json(v, f'{path}{n}.', problems, name)


def check_index(root, problems, listed):
    p = os.path.join(root, 'index.json')
    if not os.path.isfile(p):
        problems.append('index.json is missing')
        return
    try:
        with open(p, encoding='utf-8') as fh:
            idx = json.load(fh)
    except ValueError as e:
        problems.append(f'index.json: not valid JSON ({e})')
        return
    if idx.get('schema') != 1:
        problems.append('index.json: "schema" must be 1')
    for key in ('updated',):
        v = idx.get(key)
        if v is not None and not FULL.match(str(v)):
            problems.append(f'index.json: "{key}" must be UTC like 2026-12-20T17:45:00Z')
    for pic in (idx.get('goes') or {}).get('pictures', []):
        if not FULL.match(str(pic.get('time', ''))):
            problems.append(f'index.json: GOES picture time {pic.get("time")!r} must be UTC like 2026-12-20T17:30:00Z')
        if not GOES_PRODUCT.match(str(pic.get('product', ''))):
            problems.append(f'index.json: GOES product {pic.get("product")!r} is not one published (docs/RETENTION.md)')
        listed.add(pic.get('file'))
    for ps in (idx.get('meteor') or {}).get('passes', []):
        if not HOUR.match(str(ps.get('hour', ''))):
            problems.append(f'index.json: Meteor pass {ps.get("hour")!r} must give the date and hour only (2026-12-20T16)')
        for pic in ps.get('pictures', []):
            listed.add(pic.get('file'))
    iss = idx.get('iss') or {}
    for w in iss.get('aprs_weeks', []):
        if not DAY.match(str(w.get('week_start', ''))):
            problems.append(f'index.json: ISS week {w.get("week_start")!r} must be a date only')
        if set(w) - {'week_start', 'packets'}:
            problems.append('index.json: ISS packet entries hold counts only (week_start, packets)')
    for s in iss.get('sstv', []):
        if not DAY.match(str(s.get('date', ''))):
            problems.append(f'index.json: SSTV date {s.get("date")!r} must be a date only')
        listed.add(s.get('file'))
    for f in listed:
        if f and not os.path.isfile(os.path.join(root, f)):
            problems.append(f'index.json lists {f}, which is missing')


def check(root):
    problems, listed, total, pictures = [], set(), 0, set()
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x not in ('.git', '.github')] if d == root else [x for x in dirs if x != '.git']
        for f in files:
            full = os.path.join(d, f)
            rel = os.path.relpath(full, root).replace(os.sep, '/')
            size = os.path.getsize(full)
            total += size
            ext = os.path.splitext(f)[1].lower()
            if ext not in ALLOWED:
                problems.append(f'{rel}: file type not allowed (only {", ".join(ALLOWED)})')
                continue
            if size > MAX_FILE:
                problems.append(f'{rel}: {size / 1048576:.1f} MB is over the 5 MB limit')
            with open(full, 'rb') as fh:
                b = fh.read()
            if ext == '.json':
                try:
                    walk_json(json.loads(b.decode('utf-8')), '', problems, rel)
                except (ValueError, UnicodeDecodeError) as e:
                    problems.append(f'{rel}: not valid JSON ({e})')
                continue
            pictures.add(rel)
            err = {'.png': png_problem, '.webp': webp_problem}.get(ext, jpeg_problem)(b)
            if err:
                problems.append(f'{rel}: {err}')
    if total > MAX_TOTAL:
        problems.append(f'the data is {total / 1048576:.0f} MB, over the 300 MB limit')
    check_index(root, problems, listed)
    for p in sorted(pictures - listed):
        problems.append(f'{p}: a picture that index.json does not list')
    return problems


def self_test():
    jpg_ok = b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xda\x00\x02\xff\xd9'
    jpg_exif = b'\xff\xd8\xff\xe1\x00\x08Exif\x00\x00\xff\xda\x00\x02\xff\xd9'
    good = {'schema': 1, 'station': 'NEDAP Ground Station (NGS)', 'updated': '2026-12-20T17:45:00Z',
            'goes': {'satellite': 'GOES-18', 'pictures': [{'time': '2026-12-20T17:30:00Z', 'product': 'full-disk-ch13',
                                                        'file': 'goes/a.jpg'}]},
            'meteor': {'passes': [{'hour': '2026-12-20T16', 'pictures': []}]},
            'iss': {'aprs_weeks': [{'week_start': '2026-12-14', 'packets': 3}], 'sstv': []}}
    cases = [
        ('good', good, {'goes/a.jpg': jpg_ok}, 0),
        ('exif', good, {'goes/a.jpg': jpg_exif}, 1),
        ('position key', dict(good, station={'name': 'x', 'lat': 1.0}), {'goes/a.jpg': jpg_ok}, 1),
        ('pass minute', dict(good, meteor={'passes': [{'hour': '2026-12-20T16:42', 'pictures': []}]}),
         {'goes/a.jpg': jpg_ok}, 1),
        ('satdump product', good, {'goes/a.jpg': jpg_ok, 'meteor/product.cbor': b'x'}, 1),
        ('unlisted picture', good, {'goes/a.jpg': jpg_ok, 'goes/b.jpg': jpg_ok}, 1),
        ('mesoscale product', dict(good, goes={'satellite': 'GOES-18', 'pictures': [
            {'time': '2026-12-20T17:30:00Z', 'product': 'meso-1-ch13', 'file': 'goes/a.jpg'}]}), {'goes/a.jpg': jpg_ok}, 1),
    ]
    failed = 0
    for name, idx, files, want in cases:
        with tempfile.TemporaryDirectory() as t:
            json.dump(idx, open(os.path.join(t, 'index.json'), 'w'))
            for rel, data in files.items():
                os.makedirs(os.path.dirname(os.path.join(t, rel)), exist_ok=True)
                open(os.path.join(t, rel), 'wb').write(data)
            got = 1 if check(t) else 0
            if got != want:
                failed += 1
                print(f'self-test "{name}": expected {"a refusal" if want else "a pass"}, got the opposite')
    print('Self-test: ' + ('passed.' if not failed else f'{failed} case(s) failed.'))
    return 1 if failed else 0


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('usage: python3 dev/check_data.py <folder> | --self-test')
    if sys.argv[1] == '--self-test':
        sys.exit(self_test())
    found = check(sys.argv[1])
    for p in found:
        print('  ' + p)
    print('Data check: ' + ('no problems.' if not found else f'{len(found)} problem(s); nothing may be uploaded.'))
    sys.exit(1 if found else 0)
