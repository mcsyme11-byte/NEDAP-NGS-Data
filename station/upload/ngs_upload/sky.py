# NEDAP Ground Station (NGS) · station/upload/ngs_upload/sky.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The sky camera's, the sky-brightness reader's and the meteor radar's files, read from the products folder.

Those three programs write their files, already in the published layout of docs/FORMAT.md ("The sky camera, the sky
brightness and the meteor radar"), to `products` (~/ngs/outbox; the sky camera's Pi copies its own there). They need
no description files (Data & Publishing's handoff of Dec 11, 2026): on each run the upload reads the folder afresh and

  - takes only the paths the format names; anything else in the folder is ignored;
  - rewrites each JSON file key by key from the format's list (a key not listed is dropped) and refuses one whose
    values the data check would refuse (a minute, a frequency);
  - re-encodes JPEGs and PNGs from their pixels (nothing of the original file is kept); copies MP4s as they are,
    after the data check's own MP4 test (any tag, time or encoder setting refuses it);
  - keeps the window of docs/RETENTION.md: the latest frame; tonight's timelapse until the newest night's whole
    timelapse is at least as new; the last 7 nights' keogram, star trails and meteor counts, and the newest night's
    timelapse; 30 days of sky brightness and radar counts; 7 days of echo pictures.

A file that fails is skipped with a message and the rest go on, so one bad file never stops an upload. Files older
than CLEAN_DAYS are removed from the products folder, so it does not grow for ever.
"""
import io
import json
import os
import re
import shutil
from datetime import timedelta

from PIL import Image

D = r'(\d{4}-\d{2}-\d{2})'
NAMES = [
    (re.compile(r'^sky/latest\.jpg$'), 'latest_jpg'),
    (re.compile(r'^sky/latest\.json$'), 'latest_json'),
    (re.compile(r'^sky/tonight\.mp4$'), 'tonight'),
    (re.compile(rf'^sky/nights/{D}/(keogram|startrails)\.jpg$'), 'night_pic'),
    (re.compile(rf'^sky/nights/{D}/timelapse\.mp4$'), 'night_video'),
    (re.compile(rf'^sky/nights/{D}/meteors\.json$'), 'night_meteors'),
    (re.compile(rf'^sky/brightness/{D}\.json$'), 'brightness'),
    (re.compile(rf'^radar/{D}\.json$'), 'radar_day'),
    (re.compile(rf'^radar/{D}-([1-5])\.png$'), 'echo_png'),
    (re.compile(rf'^radar/{D}-([1-5])\.json$'), 'echo_json'),
]
# the keys of docs/FORMAT.md, in its order: (top level, each hour)
KEYS = {
    'latest_json': (['time', 'exposure_s', 'gain', 'mode', 'moon', 'moon_illuminated'], None),
    'night_meteors': (['night', 'hours'], ['hour', 'meteors', 'minutes_watched']),
    'brightness': (['date', 'unit', 'estimate', 'limit', 'hours'], ['hour', 'readings', 'moon_up', 'value',
                                                                    'darker_than']),
    'radar_day': (['date', 'hours'], ['hour', 'meteors', 'long_echoes', 'minutes_listened']),
    'echo_json': (['image', 'hour', 'duration_s', 'peak_db', 'seconds_per_pixel', 'offset_hz', 'colour_db'], None),
}
NIGHTS = 7
DAYS = 30
ECHO_DAYS = 7
CLEAN_DAYS = 40
MAX_VIDEO = 50 * 1024 * 1024


def scan(folder):
    """{relative path: (kind, match)} of the format's files in the products folder."""
    out = {}
    for sub in ('sky', 'radar'):
        base = os.path.join(folder, sub)
        for root, dirs, names in os.walk(base):
            dirs[:] = [d for d in dirs if not d.startswith('.')]
            for n in names:
                if n.startswith('.'):
                    continue                                   # a file still being written (.tmp-, .part-)
                rel = os.path.relpath(os.path.join(root, n), folder).replace(os.sep, '/')
                for pat, kind in NAMES:
                    m = pat.match(rel)
                    if m:
                        out[rel] = (kind, m)
                        break
    return out


def _rewrite(kind, path):
    with open(path, encoding='utf-8') as f:
        d = json.load(f)
    if not isinstance(d, dict):
        raise ValueError('not a JSON object')
    top, inner = KEYS[kind]
    out = {k: d[k] for k in top if k in d and k != 'hours'}
    if 'hours' in top:
        hours = d.get('hours') or []
        if not isinstance(hours, list):
            raise ValueError('hours must be a list')
        out['hours'] = [{k: h[k] for k in inner if k in h} for h in hours if isinstance(h, dict)]
    return out


def _png(source, dest):
    with Image.open(source) as im:
        im.load()
        clean = Image.new(im.mode if im.mode in ('RGB', 'L') else 'RGB', im.size)
        clean.paste(im.convert(clean.mode))
    buf = io.BytesIO()
    clean.save(buf, 'PNG')                                     # no text, time or EXIF chunks are written
    _write(dest, buf.getvalue())
    return len(buf.getvalue())


def _write(dest, data):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
    os.replace(tmp, dest)


def collect(folder, site, now, cfg, check_mod, log=print):
    """Writes the window's files into `site`; returns the catalog's sky and radar entries:
    {'sky': {...}, 'radar': {...}, 'files': {rel: bytes}}."""
    from .pictures import prepare
    empty = {'sky': {'latest': None, 'tonight': None, 'nights': [], 'brightness': []}, 'radar': {'days': []},
             'files': {}}
    if not folder or not os.path.isdir(folder):
        return empty
    found = scan(folder)
    today = now.date()
    day_cut = (today - timedelta(days=DAYS - 1)).isoformat()
    echo_cut = (today - timedelta(days=ECHO_DAYS - 1)).isoformat()
    night_cut = (today - timedelta(days=NIGHTS + 1)).isoformat()
    nights = sorted({m.group(1) for rel, (k, m) in found.items() if k.startswith('night')
                     and m.group(1) >= night_cut}, reverse=True)[:NIGHTS]
    newest = nights[0] if nights else None
    files, result = {}, empty

    def take(rel, kind):
        src = os.path.join(folder, rel)
        dest = os.path.join(site, rel)
        try:
            if kind in KEYS:
                data = _rewrite(kind, src)
                problems = []
                check_mod.sky_radar_problems(rel, data, problems)
                check_mod.walk_json(data, '', problems, rel)
                if problems:
                    raise ValueError('; '.join(problems))
                raw = json.dumps(data, indent=1).encode()
                _write(dest, raw)
                files[rel] = len(raw)
            elif rel.endswith('.jpg'):
                _, _, n = prepare(src, dest, 8192, cfg.jpeg_quality, cfg.max_file_bytes)
                files[rel] = n
            elif rel.endswith('.png'):
                n = _png(src, dest)
                if n > cfg.max_file_bytes:
                    os.remove(dest)
                    raise ValueError('over the size limit')
                files[rel] = n
            else:                                              # an MP4: copied as it is, once it passes the check
                if os.path.getsize(src) > MAX_VIDEO:
                    raise ValueError('over the 50 MB limit')
                with open(src, 'rb') as f:
                    err = check_mod.mp4_problem(f.read())
                if err:
                    raise ValueError(err)
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copyfile(src, dest + '.tmp')
                os.replace(dest + '.tmp', dest)
                files[rel] = os.path.getsize(dest)
            return True
        except (OSError, ValueError, Image.UnidentifiedImageError) as e:
            log(f'Skipped {rel}: {e}')
            if os.path.exists(dest):
                os.remove(dest)
            return False

    sky = result['sky']
    # the latest frame: its picture and its description together, or neither
    if 'sky/latest.jpg' in found and 'sky/latest.json' in found:
        if take('sky/latest.json', 'latest_json'):
            with open(os.path.join(site, 'sky/latest.json'), encoding='utf-8') as f:
                t = json.load(f).get('time')
            if t and take('sky/latest.jpg', 'latest_jpg'):
                sky['latest'] = {'file': 'sky/latest.jpg', 'time': t}
            else:
                os.remove(os.path.join(site, 'sky/latest.json'))
                files.pop('sky/latest.json', None)
    # tonight's timelapse, until the newest night's whole timelapse is at least as new
    if 'sky/tonight.mp4' in found:
        whole = os.path.join(folder, f'sky/nights/{newest}/timelapse.mp4') if newest else None
        replaced = whole and os.path.exists(whole) and \
            os.path.getmtime(whole) >= os.path.getmtime(os.path.join(folder, 'sky/tonight.mp4'))
        if not replaced and take('sky/tonight.mp4', 'tonight'):
            sky['tonight'] = {'file': 'sky/tonight.mp4'}
    for night in nights:
        entry = {'night': night, 'keogram': None, 'startrails': None, 'timelapse': None, 'meteors': None}
        base = f'sky/nights/{night}/'
        for key, name, kind in (('keogram', 'keogram.jpg', 'night_pic'), ('startrails', 'startrails.jpg', 'night_pic'),
                                ('meteors', 'meteors.json', 'night_meteors'),
                                ('timelapse', 'timelapse.mp4', 'night_video')):
            if key == 'timelapse' and night != newest:
                continue
            if base + name in found and take(base + name, kind):
                entry[key] = base + name
        if any(entry[k] for k in ('keogram', 'startrails', 'meteors', 'timelapse')):
            sky['nights'].append(entry)
    for rel, (kind, m) in sorted(found.items(), key=lambda x: x[0], reverse=True):
        if kind == 'brightness' and m.group(1) >= day_cut and take(rel, kind):
            sky['brightness'].append({'date': m.group(1), 'file': rel})
    days = sorted({m.group(1) for rel, (k, m) in found.items() if k == 'radar_day' and m.group(1) >= day_cut},
                  reverse=True)
    for day in days:
        if not take(f'radar/{day}.json', 'radar_day'):
            continue
        entry = {'date': day, 'file': f'radar/{day}.json', 'echoes': []}
        if day >= echo_cut:
            for n in range(1, 6):
                png, js = f'radar/{day}-{n}.png', f'radar/{day}-{n}.json'
                if png in found and js in found and take(js, 'echo_json'):
                    if take(png, 'echo_png'):
                        entry['echoes'].append({'image': png, 'file': js})
                    else:
                        os.remove(os.path.join(site, js))
                        files.pop(js, None)
        result['radar']['days'].append(entry)
    result['files'] = files
    return result


def clean(folder, now, log=print):
    """Removes dated files older than CLEAN_DAYS from the products folder (they are never published again)."""
    if not folder or not os.path.isdir(folder):
        return 0
    cut = (now.date() - timedelta(days=CLEAN_DAYS)).isoformat()
    gone = 0
    for rel, (kind, m) in scan(folder).items():
        if kind in ('latest_jpg', 'latest_json', 'tonight'):
            continue
        if m.group(1) < cut:
            try:
                os.remove(os.path.join(folder, rel))
                gone += 1
            except OSError as e:
                log(f'Could not remove {rel} from the products folder: {e}')
    nights = os.path.join(folder, 'sky', 'nights')
    if os.path.isdir(nights):
        for n in os.listdir(nights):
            p = os.path.join(nights, n)
            if os.path.isdir(p) and not os.listdir(p):
                os.rmdir(p)
    return gone
