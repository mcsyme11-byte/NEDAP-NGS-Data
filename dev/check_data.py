#!/usr/bin/env python3
# NEDAP Ground Station (NGS) · dev/check_data.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
#
# The check before every upload (docs/RETENTION.md, step 4) and on every push (.github/workflows/check.yml).
#
#   python3 dev/check_data.py <folder>     checks a copy of the data branch; exits 1 on any problem
#   python3 dev/check_data.py --self-test  checks the checker against made-up good and bad files
#
# It refuses (docs/PRIVACY.md, docs/FORMAT.md, docs/RETENTION.md):
#   - file types other than .json, .jpg, .jpeg, .png, .webp and, under sky/ only, .mp4 (so no SatDump products, which
#     can hold the position)
#   - pictures carrying metadata: in a JPEG any segment but the JFIF header (APP0) and the picture itself (EXIF, XMP,
#     ICC, IPTC, comments); PNG tEXt, zTXt, iTXt, eXIf or tIME chunks; WebP EXIF or XMP chunks
#   - videos carrying metadata (since Dec 11, 2026): an MP4 with a udta or meta box (title, place, tool), a creation or
#     change time in its headers, or the encoder's settings written into the picture data
#   - files under sky/ and radar/ other than those named in docs/FORMAT.md; in their JSON, keys other than the
#     format's, a time finer than the hour, or a key or value naming a frequency
#   - JSON with a key that names a position (lat, lon, latitude, longitude, altitude, qth, locator, grid, position,
#     coordinates, geo) or a pass start, end or prediction (aos, los, tca, pass_start, pass_end, prediction)
#   - Meteor and ISS times finer than the hour or the day
#   - files over 5 MB (a timelapse over 50 MB), a folder over 300 MB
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

ALLOWED = ('.json', '.jpg', '.jpeg', '.png', '.webp', '.mp4')
MAX_FILE = 5 * 1024 * 1024
MAX_VIDEO = 50 * 1024 * 1024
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

# The sky camera, the sky-brightness sensor and the meteor radar (decided Dec 11, 2026; docs/FORMAT.md): the only
# names allowed under sky/ and radar/, and for each JSON file the only keys it may hold (at the top, then in each hour).
D = r'\d{4}-\d{2}-\d{2}'
SKY_RADAR = [
    (re.compile(rf'^sky/latest\.jpg$'), None),
    (re.compile(rf'^sky/latest\.json$'), ({'time', 'exposure_s', 'gain', 'mode', 'moon', 'moon_illuminated'}, None)),
    (re.compile(rf'^sky/tonight\.mp4$'), None),
    (re.compile(rf'^sky/nights/{D}/(keogram|startrails)\.jpg$'), None),
    (re.compile(rf'^sky/nights/{D}/timelapse\.mp4$'), None),
    (re.compile(rf'^sky/nights/{D}/meteors\.json$'), ({'night', 'hours'}, {'hour', 'meteors', 'minutes_watched'})),
    (re.compile(rf'^sky/brightness/{D}\.json$'), ({'date', 'unit', 'estimate', 'limit', 'hours'},
                                                    {'hour', 'readings', 'moon_up', 'value', 'darker_than'})),
    # "long" alone reads as a longitude (BAD_KEYS), so the radar's long echoes are published as long_echoes
    (re.compile(rf'^radar/{D}\.json$'), ({'date', 'hours'}, {'hour', 'meteors', 'long_echoes', 'minutes_listened'})),
    (re.compile(rf'^radar/{D}-[1-5]\.png$'), None),
    (re.compile(rf'^radar/{D}-[1-5]\.json$'), ({'image', 'hour', 'duration_s', 'peak_db', 'seconds_per_pixel',
                                                 'offset_hz', 'colour_db'}, None)),
]
# in those files: no key naming a frequency or a channel (the radar's offset_hz, relative to the channel's middle, is
# the one exception), and no value holding a time with minutes or a frequency
FREQ_KEY = re.compile(r'(freq|frequency|mhz|khz|channel|tuned|station)', re.I)
MINUTE = re.compile(r'\d{2}:\d{2}')
FREQ_VALUE = re.compile(r'\d\s*(hz|khz|mhz|ghz)\b', re.I)
TIME_KEYS = {'time', 'hour'}
DAY_KEYS = {'date', 'night'}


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
        # only the JFIF header (APP0) may come with the picture: APP1 (EXIF, XMP), APP2 (ICC), APP13 (IPTC) and the
        # rest, and comments (COM), are refused (stricter since Dec 11, 2026, for the sky camera's pictures)
        if 0xE1 <= marker <= 0xEF:
            return 'picture metadata (JPEG APP%d segment)' % (marker - 0xE0)
        if marker == 0xFE:
            return 'picture metadata (JPEG comment)'
        i += 2 + length
    return 'damaged JPEG structure'


def png_problem(b):
    if not b.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'not a PNG file'
    i = 8
    while i + 8 <= len(b):
        length, kind = struct.unpack('>I4s', b[i:i + 8])
        if kind in (b'tEXt', b'zTXt', b'iTXt', b'eXIf', b'tIME'):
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


MP4_CONTAINERS = {b'moov', b'trak', b'mdia', b'minf', b'stbl', b'edts', b'dinf', b'mvex', b'moof', b'traf'}
MP4_TIMES = {b'mvhd', b'tkhd', b'mdhd'}


def empty_udta(b, start, end):
    """True when a udta box holds only an empty tag list: meta (hdlr, ilst with no items)."""
    i = start
    while i + 8 <= end:
        size, kind = struct.unpack('>I4s', b[i:i + 8])
        if size < 8 or i + size > end or kind != b'meta':
            return False
        j = i + 12                                     # meta is a full box: version and flags first
        while j + 8 <= i + size:
            sz, k = struct.unpack('>I4s', b[j:j + 8])
            if sz < 8 or j + sz > i + size or k not in (b'hdlr', b'ilst') or (k == b'ilst' and sz != 8):
                return False
            j += sz
        i += size
    return i == end


def mp4_problem(b, start=0, end=None, depth=0):
    """An MP4 with no metadata: no udta or meta box, zero creation and change times, no encoder settings."""
    end = len(b) if end is None else end
    if depth == 0:
        if b[4:8] != b'ftyp':
            return 'not an MP4 file'
        # x264's settings (an SEI unit) and an encoder version (Lavf61.7.100); the generic label "Lavc libx264" that
        # ffmpeg leaves in the stream description names no version, setting, time or place, and is allowed
        if b'x264 - core' in b or re.search(rb'Lav[fc]\d', b):
            return 'video metadata (the encoder\'s version or settings)'
    i = start
    while i + 8 <= end:
        size, kind = struct.unpack('>I4s', b[i:i + 8])
        head = 8
        if size == 1:
            if i + 16 > end:
                return 'damaged MP4 structure'
            size = struct.unpack('>Q', b[i + 8:i + 16])[0]
            head = 16
        elif size == 0:
            size = end - i
        if size < head or i + size > end:
            return 'damaged MP4 structure'
        if kind == b'udta':
            # ffmpeg writes an empty tag list even with every tag removed (udta > meta > hdlr + ilst with no items);
            # anything in it, a title, a time, a place or a tool, is refused
            if not empty_udta(b, i + head, i + size):
                return 'video metadata (MP4 udta box with tags)'
            i += size
            continue
        if kind in (b'meta', b'uuid', b'\xa9xyz'):
            return 'video metadata (MP4 %s box)' % kind.decode('latin-1')
        if kind in MP4_TIMES:
            body = b[i + head:i + size]
            n = 8 if body[:1] == b'\x01' else 4
            if body[4:4 + 2 * n].strip(b'\x00'):
                return 'video metadata (a creation or change time in the MP4 %s box)' % kind.decode()
        if kind in MP4_CONTAINERS:
            err = mp4_problem(b, i + head, i + size, depth + 1)
            if err:
                return err
        i += size
    return None if i == end else 'damaged MP4 structure'


def sky_radar_problems(rel, data, problems):
    """Files under sky/ and radar/: only the names and keys of docs/FORMAT.md, times to the hour, no frequency."""
    rule = next((r for pat, r in SKY_RADAR if pat.match(rel)), False)
    if rule is False:
        problems.append(f'{rel}: not a file the format allows under sky/ or radar/ (docs/FORMAT.md)')
        return
    if rule is None or data is None:
        return
    top, inner = rule

    def keys(obj, allowed, where):
        if not isinstance(obj, dict):
            problems.append(f'{rel}: {where} must be an object')
            return
        for k, v in obj.items():
            if allowed is not None and k not in allowed:
                problems.append(f'{rel}: {where}{k}: a key the format does not list is never published')
            if k != 'offset_hz' and FREQ_KEY.search(str(k)):
                problems.append(f'{rel}: {where}{k}: a key that names a frequency or a station is never published')
            if k in TIME_KEYS and not HOUR.match(str(v)):
                problems.append(f'{rel}: {where}{k} {v!r} must give the UTC date and hour only (2026-12-20T03)')
            if k in DAY_KEYS and not DAY.match(str(v)):
                problems.append(f'{rel}: {where}{k} {v!r} must be a date only')
            if isinstance(v, str) and (MINUTE.search(v) or FREQ_VALUE.search(v)):
                problems.append(f'{rel}: {where}{k}: a time with minutes or a frequency is never published')

    keys(data, top, '')
    if isinstance(data, dict):
        for n, h in enumerate(data.get('hours') or []):
            keys(h, inner, f'hours.{n}.')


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
    sky = idx.get('sky') or {}
    latest = sky.get('latest') or {}
    if latest:
        if not HOUR.match(str(latest.get('time', ''))):
            problems.append('index.json: the sky camera\'s latest time must give the UTC date and hour only')
        listed.add(latest.get('file'))
    if sky.get('tonight'):
        listed.add((sky.get('tonight') or {}).get('file'))
    for n in sky.get('nights', []):
        if not DAY.match(str(n.get('night', ''))):
            problems.append(f'index.json: sky night {n.get("night")!r} must be a date only')
        for k in ('keogram', 'startrails', 'timelapse', 'meteors'):
            listed.add(n.get(k))
    for d in sky.get('brightness', []):
        if not DAY.match(str(d.get('date', ''))):
            problems.append(f'index.json: sky brightness date {d.get("date")!r} must be a date only')
        listed.add(d.get('file'))
    for d in (idx.get('radar') or {}).get('days', []):
        if not DAY.match(str(d.get('date', ''))):
            problems.append(f'index.json: radar date {d.get("date")!r} must be a date only')
        listed.add(d.get('file'))
        for e in d.get('echoes', []):
            listed.add(e.get('image')); listed.add(e.get('file'))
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
            if ext not in ALLOWED or (ext == '.mp4' and not rel.startswith('sky/')):
                problems.append(f'{rel}: file type not allowed (only {", ".join(ALLOWED[:-1])}, and .mp4 under sky/)')
                continue
            limit = MAX_VIDEO if ext == '.mp4' else MAX_FILE
            if size > limit:
                problems.append(f'{rel}: {size / 1048576:.1f} MB is over the {limit // 1048576} MB limit')
            with open(full, 'rb') as fh:
                b = fh.read()
            guarded = rel.startswith(('sky/', 'radar/'))
            if ext == '.json':
                try:
                    data = json.loads(b.decode('utf-8'))
                    walk_json(data, '', problems, rel)
                    if guarded:
                        sky_radar_problems(rel, data, problems)
                except (ValueError, UnicodeDecodeError) as e:
                    problems.append(f'{rel}: not valid JSON ({e})')
                continue
            if guarded:
                sky_radar_problems(rel, None, problems)
            pictures.add(rel)
            err = {'.png': png_problem, '.webp': webp_problem, '.mp4': mp4_problem}.get(ext, jpeg_problem)(b)
            if err:
                problems.append(f'{rel}: {err}')
    if total > MAX_TOTAL:
        problems.append(f'the data is {total / 1048576:.0f} MB, over the 300 MB limit')
    check_index(root, problems, listed)
    for p in sorted(pictures - listed):
        problems.append(f'{p}: a picture or video that index.json does not list')
    return problems


def self_test():
    jpg_ok = b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xda\x00\x02\xff\xd9'
    jpg_exif = b'\xff\xd8\xff\xe1\x00\x08Exif\x00\x00\xff\xda\x00\x02\xff\xd9'
    good = {'schema': 1, 'station': 'NEDAP Ground Station (NGS)', 'updated': '2026-12-20T17:45:00Z',
            'goes': {'satellite': 'GOES-18', 'pictures': [{'time': '2026-12-20T17:30:00Z', 'product': 'full-disk-ch13',
                                                        'file': 'goes/a.jpg'}]},
            'meteor': {'passes': [{'hour': '2026-12-20T16', 'pictures': []}]},
            'iss': {'aprs_weeks': [{'week_start': '2026-12-14', 'packets': 3}], 'sstv': []}}
    jpg_com = b'\xff\xd8\xff\xfe\x00\x07hello\xff\xda\x00\x02\xff\xd9'

    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + b'\x00\x00\x00\x00'
    png_ok = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', b'\x00' * 13) + chunk(b'IEND', b'')
    png_time = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', b'\x00' * 13) + chunk(b'tIME', b'\x07\xea\x0c\x14\x03\x29\x00') + chunk(b'IEND', b'')

    def box(kind, body):
        return struct.pack('>I', 8 + len(body)) + kind + body

    def mp4(created=0, udta=b''):
        mvhd = box(b'mvhd', b'\x00\x00\x00\x00' + struct.pack('>II', created, created) + b'\x00' * 88)
        return box(b'ftyp', b'isom\x00\x00\x02\x00isom') + box(b'moov', mvhd + udta) + box(b'mdat', b'\x00' * 16)
    empty_tags = box(b'udta', box(b'meta', b'\x00\x00\x00\x00' + box(b'hdlr', b'\x00' * 25) + box(b'ilst', b'')))
    title_tags = box(b'udta', box(b'meta', b'\x00\x00\x00\x00' + box(b'hdlr', b'\x00' * 25)
                                  + box(b'ilst', box(b'\xa9nam', box(b'data', b'\x00' * 8 + b'Somewhere')))))
    sky = dict(good, sky={'latest': {'file': 'sky/latest.jpg', 'time': '2026-12-20T03'},
                          'tonight': {'file': 'sky/tonight.mp4'},
                          'nights': [{'night': '2026-12-19', 'keogram': 'sky/nights/2026-12-19/keogram.jpg',
                                      'startrails': 'sky/nights/2026-12-19/startrails.jpg',
                                      'timelapse': 'sky/nights/2026-12-19/timelapse.mp4',
                                      'meteors': 'sky/nights/2026-12-19/meteors.json'}],
                          'brightness': [{'date': '2026-12-20', 'file': 'sky/brightness/2026-12-20.json'}]},
               radar={'days': [{'date': '2026-12-20', 'file': 'radar/2026-12-20.json',
                                'echoes': [{'image': 'radar/2026-12-20-1.png', 'file': 'radar/2026-12-20-1.json'}]}]})
    jdump = lambda o: json.dumps(o).encode()
    sky_files = {'goes/a.jpg': jpg_ok, 'sky/latest.jpg': jpg_ok, 'sky/tonight.mp4': mp4(udta=empty_tags),
                 'sky/latest.json': jdump({'time': '2026-12-20T03', 'exposure_s': 15, 'gain': 8, 'mode': 'night',
                                           'moon': 'waxing gibbous', 'moon_illuminated': 0.8}),
                 'sky/nights/2026-12-19/keogram.jpg': jpg_ok, 'sky/nights/2026-12-19/startrails.jpg': jpg_ok,
                 'sky/nights/2026-12-19/timelapse.mp4': mp4(),
                 'sky/nights/2026-12-19/meteors.json': jdump({'night': '2026-12-19', 'hours': [
                     {'hour': '2026-12-20T03', 'meteors': 2, 'minutes_watched': 60}]}),
                 'sky/brightness/2026-12-20.json': jdump({'date': '2026-12-20', 'unit': 'mag/arcsec2', 'estimate': True,
                                                          'limit': 20.0, 'hours': [{'hour': '2026-12-20T03', 'readings': 58,
                                                                                    'moon_up': False, 'darker_than': 20.0}]}),
                 'radar/2026-12-20.json': jdump({'date': '2026-12-20', 'hours': [
                     {'hour': '2026-12-20T03', 'meteors': 14, 'long_echoes': 1, 'minutes_listened': 60}]}),
                 'radar/2026-12-20-1.png': png_ok,
                 'radar/2026-12-20-1.json': jdump({'image': '2026-12-20-1.png', 'hour': '2026-12-20T03', 'duration_s': 0.6,
                                                   'peak_db': 18.2, 'seconds_per_pixel': 0.049, 'offset_hz': [-125000, 125000],
                                                   'colour_db': [0, 30]})}

    def with_file(rel, data):
        return dict(sky_files, **{rel: data})
    cases = [
        ('good', good, {'goes/a.jpg': jpg_ok}, 0),
        ('sky camera, brightness and radar', sky, sky_files, 0),
        ('sky time with minutes', sky, with_file('sky/latest.json', jdump({'time': '2026-12-20T03:41'})), 1),
        ('brightness hour with minutes', sky, with_file('sky/brightness/2026-12-20.json', jdump(
            {'date': '2026-12-20', 'hours': [{'hour': '2026-12-20T03:41', 'value': 19.2}]})), 1),
        ('radar frequency', sky, with_file('radar/2026-12-20.json', jdump({'date': '2026-12-20', 'frequency_hz': 88100000})), 1),
        ('radar "long" (reads as a longitude)', sky, with_file('radar/2026-12-20.json', jdump(
            {'date': '2026-12-20', 'hours': [{'hour': '2026-12-20T03', 'meteors': 1, 'long': 1}]})), 1),
        ('radar key not in the format', sky, with_file('radar/2026-12-20.json', jdump({'date': '2026-12-20', 'transmitter': 'x'})), 1),
        ('radar value naming a frequency', sky, with_file('radar/2026-12-20-1.json', jdump({'image': '88.1 MHz'})), 1),
        ('PNG time chunk', sky, with_file('radar/2026-12-20-1.png', png_time), 1),
        ('JPEG comment', sky, with_file('sky/latest.jpg', jpg_com), 1),
        ('video title', sky, with_file('sky/tonight.mp4', mp4(udta=title_tags)), 1),
        ('video creation time', sky, with_file('sky/tonight.mp4', mp4(created=3881000000)), 1),
        ('a file the format does not name', sky, with_file('sky/frame-0341.jpg', jpg_ok), 1),
        ('a video outside sky/', good, {'goes/a.jpg': jpg_ok, 'goes/a.mp4': mp4()}, 1),
        ('unlisted sky picture', sky, with_file('sky/nights/2026-12-18/keogram.jpg', jpg_ok), 1),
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
