# NEDAP Ground Station (NGS) · station/upload/ngs_upload/inbox.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Reading the inbox: the finished products the receiving chains leave for the upload.

The contract (README, "The inbox"): every product is described by a small JSON file, written last and atomically
(write to a temporary name, then rename), so a JSON file that exists always describes a complete product. The upload
reads only these JSON files and the pictures they name; nothing else in the inbox is ever read or published.
"""
import json
import os
import re
from datetime import datetime, timezone

SLUG = re.compile(r'[^a-z0-9]+')


class BadItem(Exception):
    """A description that does not follow the contract; the item is skipped and reported."""


def slug(text, fallback='x'):
    s = SLUG.sub('-', str(text).lower()).strip('-')
    return s[:40] or fallback


def parse_time(value, what):
    """A UTC time such as 2026-12-20T17:30:00Z; any other form is refused."""
    if not isinstance(value, str) or not value.endswith('Z'):
        raise BadItem(f'{what} must be a UTC time ending in Z, like 2026-12-20T17:30:00Z')
    try:
        t = datetime.fromisoformat(value[:-1]).replace(tzinfo=timezone.utc)
    except ValueError:
        raise BadItem(f'{what} {value!r} is not a valid time')
    return t


def parse_date(value, what):
    try:
        return datetime.strptime(str(value), '%Y-%m-%d').date()
    except ValueError:
        raise BadItem(f'{what} {value!r} must be a date like 2026-12-20')


def satellite_slug(name):
    """'Meteor-M N2-4' -> 'm2-4' (docs/FORMAT.md); any other name -> its slug."""
    m = re.match(r'^\s*meteor-m\s*n?\s*(\d+(?:-\d+)?)\s*$', str(name), re.I)
    return 'm' + m.group(1) if m else slug(name)


def _read(path):
    try:
        with open(path, encoding='utf-8') as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        raise BadItem(f'unreadable description ({e})')
    if not isinstance(d, dict):
        raise BadItem('the description must be a JSON object')
    return d


def _picture(folder, name, what):
    if not isinstance(name, str) or not name or os.path.basename(name) != name:
        raise BadItem(f'{what}: the picture must be named by a plain file name in the same folder')
    p = os.path.join(folder, name)
    if not os.path.isfile(p):
        raise BadItem(f'{what}: the picture {name} is missing')
    return p


def stamp(path):
    st = os.stat(path)
    return f'{st.st_size}:{st.st_mtime_ns}'


def scan(inbox):
    """Every description in the inbox, as (key, kind, path). Keys are paths relative to the inbox."""
    out = []
    spots = [('goes', 'goes'), ('iss/sstv', 'sstv'), ('iss/aprs', 'aprs'), ('failed', 'failed')]
    for sub, kind in spots:
        d = os.path.join(inbox, sub)
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.endswith('.json') and not f.startswith('.'):
                    out.append((f'{sub}/{f}', kind, os.path.join(d, f)))
    md = os.path.join(inbox, 'meteor')
    if os.path.isdir(md):
        for p in sorted(os.listdir(md)):
            f = os.path.join(md, p, 'pass.json')
            if os.path.isfile(f):
                out.append((f'meteor/{p}/pass.json', 'meteor', f))
    return out


def read_goes(path):
    d = _read(path)
    folder = os.path.dirname(path)
    t = parse_time(d.get('time'), 'time')
    return {'time': t, 'product': slug(d.get('product', 'full-disk'), 'full-disk'),
            'satellite': str(d.get('satellite') or ''), 'source': _picture(folder, d.get('image'), 'image')}


def read_meteor(path):
    d = _read(path)
    folder = os.path.dirname(path)
    t = parse_time(d.get('start'), 'start')
    sat = d.get('satellite')
    if not isinstance(sat, str) or not sat.strip():
        raise BadItem('satellite is required')
    prods = d.get('products')
    if not isinstance(prods, dict) or not prods:
        raise BadItem('products must list at least one picture, like {"rgb-221": "rgb221.png"}')
    pics = [{'product': slug(k), 'source': _picture(folder, v, f'products.{k}')} for k, v in prods.items()]
    return {'hour_time': t, 'satellite': sat.strip(), 'pictures': pics}


def read_sstv(path):
    d = _read(path)
    folder = os.path.dirname(path)
    if 'time' in d:
        day = parse_time(d['time'], 'time').date()
    else:
        day = parse_date(d.get('date'), 'date')
    event = str(d.get('event') or 'ARISS SSTV')
    return {'date': day, 'event': event, 'source': _picture(folder, d.get('image'), 'image')}


def read_aprs(path):
    d = _read(path)
    day = parse_date(d.get('date'), 'date')
    n = d.get('packets')
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        raise BadItem('packets must be a whole number, 0 or more')
    return {'date': day, 'packets': n}


def read_failed(path):
    d = _read(path)
    return {'time': parse_time(d.get('time'), 'time')}


READERS = {'goes': read_goes, 'meteor': read_meteor, 'sstv': read_sstv, 'aprs': read_aprs, 'failed': read_failed}
