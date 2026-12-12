# NEDAP Ground Station (NGS) · station/upload/ngs_upload/catalog.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The catalog: what the data branch holds. Adding products, pruning to the window, writing index.json.

The window and the limits are those of docs/RETENTION.md; the file names and index.json those of docs/FORMAT.md.
The catalog is kept on the station only; index.json is written from it field by field, so nothing internal (such as
which inbox file a picture came from) is ever published.
"""
import json
import os
from datetime import datetime, timedelta, timezone

from . import inbox as ib
from .pictures import prepare

CREDITS = {
    'goes': 'NOAA',
    'meteor': 'Roshydromet / Roscosmos',
    'iss': 'ARISS',
    'satnogs': 'SatNOGS / Libre Space Foundation, CC BY-SA 4.0',
}


def empty():
    return {'goes': [], 'meteor': [], 'sstv': [], 'aprs': {}, 'failed': [], 'sky': None}


def load(path):
    if not os.path.isfile(path):
        return empty()
    with open(path, encoding='utf-8') as f:
        c = json.load(f)
    base = empty()
    base.update(c)
    return base


def save(cat, path):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(cat, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


def zulu(t):
    return t.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def from_zulu(s):
    return datetime.fromisoformat(s[:-1]).replace(tzinfo=timezone.utc)


def from_hour(s):
    return datetime.strptime(s, '%Y-%m-%dT%H').replace(tzinfo=timezone.utc)


# ---------- adding products ----------

def add(cat, kind, item, key, site, cfg):
    """Adds one product read from the inbox; returns the files written (relative to the site)."""
    if kind == 'goes':
        t = item['time']
        rel = f"goes/{t.strftime('%Y%m%dT%H%MZ')}-{item['product']}.jpg"
        w, h, n = prepare(item['source'], os.path.join(site, rel), cfg.goes_max_px, cfg.jpeg_quality, cfg.max_file_bytes)
        cat['goes'] = [g for g in cat['goes'] if g['file'] != rel]
        cat['goes'].append({'time': zulu(t.replace(second=0, microsecond=0)), 'product': item['product'],
                            'file': rel, 'width': w, 'height': h, 'bytes': n,
                            'satellite': item['satellite'] or cfg.goes_satellite})
        return [rel]
    if kind == 'meteor':
        hour = item['hour_time'].strftime('%Y-%m-%dT%H')
        sat = item['satellite']
        stem = f"meteor/{item['hour_time'].strftime('%Y%m%dT%H')}Z-{ib.satellite_slug(sat)}"
        pas = next((p for p in cat['meteor'] if p['hour'] == hour and p['satellite'] == sat), None)
        if pas is None:
            pas = {'hour': hour, 'satellite': sat, 'pictures': []}
            cat['meteor'].append(pas)
        written = []
        for pic in item['pictures']:
            rel = f"{stem}-{pic['product']}.jpg"
            w, h, n = prepare(pic['source'], os.path.join(site, rel), cfg.meteor_max_px, cfg.jpeg_quality,
                              cfg.max_file_bytes)
            pas['pictures'] = [p for p in pas['pictures'] if p['file'] != rel]
            pas['pictures'].append({'product': pic['product'], 'file': rel, 'width': w, 'height': h, 'bytes': n})
            written.append(rel)
        return written
    if kind == 'sstv':
        day = item['date'].isoformat()
        ev = ib.slug(item['event'].split()[0] if item['event'].split() else 'sstv', 'sstv')
        old = next((s for s in cat['sstv'] if s.get('key') == key), None)
        if old:
            rel = old['file']
        else:
            taken = {s['file'] for s in cat['sstv']}
            n = 1
            while f"iss/sstv/{day.replace('-', '')}-{ev}-{n}.jpg" in taken:
                n += 1
            rel = f"iss/sstv/{day.replace('-', '')}-{ev}-{n}.jpg"
        w, h, b = prepare(item['source'], os.path.join(site, rel), cfg.sstv_max_px, cfg.jpeg_quality, cfg.max_file_bytes)
        cat['sstv'] = [s for s in cat['sstv'] if s['file'] != rel]
        cat['sstv'].append({'date': day, 'event': item['event'], 'file': rel, 'width': w, 'height': h, 'bytes': b,
                            'key': key})
        return [rel]
    if kind == 'aprs':
        cat['aprs'][item['date'].isoformat()] = item['packets']
        return []
    if kind == 'failed':
        z = zulu(item['time'])
        if z not in cat['failed']:
            cat['failed'].append(z)
        return []
    raise ValueError(kind)


# ---------- the window ----------

def monday(d):
    return d - timedelta(days=d.weekday())


def prune(cat, now, cfg):
    """Applies the window of docs/RETENTION.md, then the size limit; returns the files no longer kept."""
    keep_files_before = set(files(cat))
    day_ago, week_ago = now - timedelta(hours=24), now - timedelta(days=7)

    recent = [g for g in cat['goes'] if from_zulu(g['time']) >= day_ago]
    older = [g for g in cat['goes'] if week_ago <= from_zulu(g['time']) < day_ago]
    per_day = {}
    for g in older:                                     # one picture per day for each product: its latest that UTC day
        d = (g['product'], g['time'][:10])
        if d not in per_day or g['time'] > per_day[d]['time']:
            per_day[d] = g
    cat['goes'] = recent + list(per_day.values())

    cat['meteor'] = [p for p in cat['meteor'] if from_hour(p['hour']) >= week_ago.replace(minute=0, second=0)
                     and p['pictures']]

    if cat['sstv']:
        last_day = max(s['date'] for s in cat['sstv'])
        cutoff = (now - timedelta(days=7)).date().isoformat()
        cat['sstv'] = [s for s in cat['sstv'] if s['date'] >= cutoff or s['date'] == last_day]

    first_week = monday(now.date()) - timedelta(weeks=7)
    cat['aprs'] = {d: n for d, n in cat['aprs'].items() if datetime.strptime(d, '%Y-%m-%d').date() >= first_week}
    cat['failed'] = [f for f in cat['failed'] if from_zulu(f) >= day_ago]
    # the sky camera, the sky brightness and the radar keep their own windows (ngs_upload/sky.py), set as they are read

    # the size limit: the oldest pictures go first
    while total_bytes(cat) > cfg.max_total_bytes:
        if not drop_oldest(cat):
            break
    return sorted(keep_files_before - set(files(cat)))


def pictures(cat):
    """Every picture as (time, remover), for the size limit."""
    out = []
    sky = cat.get('sky') or {}
    for n in (sky.get('sky') or {}).get('nights', []):     # a night's pictures and video go together
        out.append((datetime.strptime(n['night'], '%Y-%m-%d').replace(tzinfo=timezone.utc), ('night', n)))
    for d in (sky.get('radar') or {}).get('days', []):
        if d['echoes']:
            out.append((datetime.strptime(d['date'], '%Y-%m-%d').replace(tzinfo=timezone.utc), ('echoes', d)))
    for g in cat['goes']:
        out.append((from_zulu(g['time']), ('goes', g)))
    for p in cat['meteor']:
        for pic in p['pictures']:
            out.append((from_hour(p['hour']), ('meteor', (p, pic))))
    for s in cat['sstv']:
        out.append((datetime.strptime(s['date'], '%Y-%m-%d').replace(tzinfo=timezone.utc), ('sstv', s)))
    return out


def drop_oldest(cat):
    pics = pictures(cat)
    if not pics:
        return False
    _, (kind, obj) = min(pics, key=lambda x: x[0])
    if kind == 'night':
        cat['sky']['sky']['nights'].remove(obj)
        _forget(cat, [obj[k] for k in ('keogram', 'startrails', 'timelapse', 'meteors')])
    elif kind == 'echoes':
        _forget(cat, [x for e in obj['echoes'] for x in (e['image'], e['file'])])
        obj['echoes'] = []
    elif kind == 'goes':
        cat['goes'].remove(obj)
    elif kind == 'sstv':
        cat['sstv'].remove(obj)
    else:
        p, pic = obj
        p['pictures'].remove(pic)
        if not p['pictures']:
            cat['meteor'].remove(p)
    return True


def _forget(cat, rels):
    for r in rels:
        if r:
            cat['sky']['files'].pop(r, None)


def files(cat):
    out = [g['file'] for g in cat['goes']] + [s['file'] for s in cat['sstv']]
    out += list(((cat.get('sky') or {}).get('files') or {}).keys())
    for p in cat['meteor']:
        out += [pic['file'] for pic in p['pictures']]
    return out


def total_bytes(cat):
    n = sum(g['bytes'] for g in cat['goes']) + sum(s['bytes'] for s in cat['sstv'])
    n += sum(((cat.get('sky') or {}).get('files') or {}).values())
    for p in cat['meteor']:
        n += sum(pic['bytes'] for pic in p['pictures'])
    return n + 64 * 1024                                  # room for index.json and the workflow file


# ---------- index.json ----------

def index(cat, now, cfg):
    """index.json, schema 1 (docs/FORMAT.md), written field by field from the catalog."""
    goes = sorted(cat['goes'], key=lambda g: g['time'], reverse=True)
    meteor = sorted(cat['meteor'], key=lambda p: (p['hour'], p['satellite']), reverse=True)
    sstv = sorted(cat['sstv'], key=lambda s: (s['date'], s['file']), reverse=True)
    weeks = {}
    for d, n in cat['aprs'].items():
        w = monday(datetime.strptime(d, '%Y-%m-%d').date()).isoformat()
        weeks[w] = weeks.get(w, 0) + n
    sky = cat.get('sky') or {}
    has_data = bool(goes or meteor or sstv or weeks or sky.get('files'))
    stamp = zulu(now.replace(microsecond=0))
    return {
        'schema': 1,
        'station': 'NEDAP Ground Station (NGS)',
        'updated': stamp if has_data else None,
        'status': {'online': True, 'last_upload': stamp, 'failed_passes_24h': len(cat['failed'])},
        'goes': {
            'satellite': goes[0].get('satellite', cfg.goes_satellite) if goes else cfg.goes_satellite,
            'pictures': [{'time': g['time'], 'product': g['product'], 'file': g['file'], 'width': g['width'],
                          'height': g['height'], 'bytes': g['bytes']} for g in goes],
        },
        'meteor': {'passes': [{'hour': p['hour'], 'satellite': p['satellite'],
                               'pictures': [{'product': x['product'], 'file': x['file'], 'width': x['width'],
                                             'height': x['height'], 'bytes': x['bytes']}
                                            for x in sorted(p['pictures'], key=lambda x: x['product'])]}
                              for p in meteor]},
        'iss': {'aprs_weeks': [{'week_start': w, 'packets': weeks[w]} for w in sorted(weeks, reverse=True)],
                'sstv': [{'date': s['date'], 'event': s['event'], 'file': s['file']} for s in sstv]},
        'satnogs': {'observations': []},
        'sky': _sky_index((sky.get('sky') or {})),
        'radar': {'days': [{'date': d['date'], 'file': d['file'],
                            'echoes': [{'image': e['image'], 'file': e['file']} for e in d['echoes']]}
                           for d in (sky.get('radar') or {}).get('days', [])]},
        'credits': dict(CREDITS),
    }


def _sky_index(sky):
    """index.json's "sky" (docs/FORMAT.md), field by field."""
    latest = sky.get('latest')
    return {
        'latest': {'file': latest['file'], 'time': latest['time']} if latest else None,
        'tonight': {'file': sky['tonight']['file']} if sky.get('tonight') else None,
        'nights': [{k: n[k] for k in ('night', 'keogram', 'startrails', 'timelapse', 'meteors')}
                   for n in sky.get('nights', [])],
        'brightness': [{'date': b['date'], 'file': b['file']} for b in sky.get('brightness', [])],
    }


def content_signature(idx):
    """index.json without the times of this run, to tell whether anything published has changed."""
    c = json.loads(json.dumps(idx))
    c['updated'] = None
    c['status'].pop('last_upload', None)
    return json.dumps(c, sort_keys=True)
