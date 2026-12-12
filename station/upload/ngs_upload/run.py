# NEDAP Ground Station (NGS) · station/upload/ngs_upload/run.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""One run of the upload, as the systemd timer starts it every few minutes (docs/RETENTION.md, "Each upload").

1. Collect the new products from the inbox (each read once; a changed file is read again).
2. Prepare them in a staging copy of the site: resized, re-encoded without metadata, named as docs/FORMAT.md says.
3. Prune to the window and the size limit; write index.json.
4. Check the staging copy with dev/check_data.py. If it fails, nothing changes and nothing is pushed.
5. Swap the staging copy in, and mark it waiting to be published.
6. Publish when something waits, or as a heartbeat once an hour so the site sees the station online; if GitHub
   cannot be reached, keep it waiting and retry with growing waits (2, 4, 8 ... minutes, up to the set maximum).
"""
import fcntl
import hashlib
import importlib.util
import json
import os
import shutil
from datetime import datetime, timedelta, timezone

from PIL import UnidentifiedImageError

from . import catalog as cl
from . import inbox as ib
from . import sky as sk
from .publish import PublishError, publish

HEARTBEAT = timedelta(minutes=60)


def log(msg):
    print(msg, flush=True)


def _load_json(path, default):
    if not os.path.isfile(path):
        return default
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def _save_json(path, obj):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(obj, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


def check_module(cfg):
    path = os.path.join(cfg.repo_root, 'dev', 'check_data.py')
    spec = importlib.util.spec_from_file_location('ngs_check_data', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def checker(cfg):
    return check_module(cfg).check


def files_signature(site, rels):
    """A digest of the sky and radar files: they keep their names when their pictures change."""
    h = hashlib.sha256()
    for rel in sorted(rels):
        h.update(rel.encode())
        with open(os.path.join(site, rel), 'rb') as f:
            h.update(hashlib.sha256(f.read()).digest())
    return h.hexdigest()


def write_index(folder, cat, now, cfg):
    idx = cl.index(cat, now, cfg)
    _save_json(os.path.join(folder, 'index.json'), idx)
    return idx


def run(cfg, now=None, push=True):
    """Returns 0 when all is well, 1 when the check refused the data, 2 when publishing must wait."""
    now = now or datetime.now(timezone.utc)
    os.makedirs(cfg.state, exist_ok=True)
    lock = open(os.path.join(cfg.state, '.lock'), 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log('Another run is still working; this one stops.')
        return 0
    try:
        return _run(cfg, now, push)
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


def _run(cfg, now, push):
    mod = check_module(cfg)
    check = mod.check
    cat = cl.load(cfg.catalog)
    registry = _load_json(cfg.registry, {})
    outbox = _load_json(cfg.outbox, {'pending': False, 'attempts': 0, 'next_try': None, 'last_success': None,
                                     'signature': None})
    os.makedirs(cfg.site, exist_ok=True)

    staging = os.path.join(cfg.state, 'staging')
    if os.path.isdir(staging):
        shutil.rmtree(staging)
    shutil.copytree(cfg.site, staging)

    new_registry, added, bad = dict(registry), 0, 0
    for key, kind, path in ib.scan(cfg.inbox):
        try:
            st = ib.stamp(path)
        except OSError:
            continue
        if registry.get(key) == st:
            continue
        try:
            item = ib.READERS[kind](path)
            cl.add(cat, kind, item, key, staging, cfg)
            added += 1
        except ib.BadItem as e:
            bad += 1
            log(f'Skipped {key}: {e}')
        except UnidentifiedImageError as e:       # a damaged or unknown picture: skipped until the file changes
            bad += 1
            log(f'Skipped {key}: {e}')
        except OSError as e:                      # a full disk or a file being written: tried again next run
            bad += 1
            log(f'Skipped {key} for now: {e}')
            continue
        new_registry[key] = st
    # the sky camera's, the sky brightness's and the radar's files, read afresh from the products folder each run
    cat['sky'] = sk.collect(cfg.products, staging, now, cfg, mod, log)
    sk.clean(cfg.products, now, log)
    # forget registry entries whose inbox file is gone (the station clears its originals on its own schedule)
    present = {k for k, _, _ in ib.scan(cfg.inbox)}
    new_registry = {k: v for k, v in new_registry.items() if k in present}

    removed = cl.prune(cat, now, cfg)
    keep = set(cl.files(cat))
    for root, _dirs, names in os.walk(staging):
        for n in names:
            rel = os.path.relpath(os.path.join(root, n), staging).replace(os.sep, '/')
            if rel != 'index.json' and rel not in keep:
                os.remove(os.path.join(root, n))
    for root, dirs, _names in os.walk(staging, topdown=False):
        for d in dirs:
            p = os.path.join(root, d)
            if not os.listdir(p):
                os.rmdir(p)

    idx = write_index(staging, cat, now, cfg)
    problems = check(staging)
    if problems:
        for p in problems:
            log('  ' + p)
        log(f'Data check: {len(problems)} problem(s); nothing changed and nothing is published.')
        _save_json(os.path.join(cfg.state, 'check_failed.json'), {'time': cl.zulu(now), 'problems': problems})
        shutil.rmtree(staging)
        return 1
    if os.path.exists(os.path.join(cfg.state, 'check_failed.json')):
        os.remove(os.path.join(cfg.state, 'check_failed.json'))

    sig = cl.content_signature(idx) + files_signature(staging, (cat.get('sky') or {}).get('files', {}))
    changed = sig != outbox.get('signature')
    old = cfg.site + '.old'
    if os.path.isdir(old):
        shutil.rmtree(old)
    os.replace(cfg.site, old)
    os.replace(staging, cfg.site)
    shutil.rmtree(old)
    cl.save(cat, cfg.catalog)
    _save_json(cfg.registry, new_registry)
    if changed:
        outbox['pending'] = True
        outbox['signature'] = sig
    log(f'Collected {added} new product(s), skipped {bad}, pruned {len(removed)} file(s); '
        f'{"changes waiting" if outbox["pending"] else "no changes"}.')

    last = outbox.get('last_success')
    due_heartbeat = last is None or now - cl.from_zulu(last) >= HEARTBEAT
    if not (outbox['pending'] or due_heartbeat):
        _save_json(cfg.outbox, outbox)
        return 0
    if outbox.get('next_try') and now < cl.from_zulu(outbox['next_try']):
        log(f'Publishing waits until {outbox["next_try"]} (attempt {outbox["attempts"] + 1}).')
        _save_json(cfg.outbox, outbox)
        return 2
    if not push:
        log('Publishing skipped (dry run).')
        _save_json(cfg.outbox, outbox)
        return 0

    idx = write_index(cfg.site, cat, now, cfg)            # the upload time is the time of this push
    problems = check(cfg.site)
    if problems:
        for p in problems:
            log('  ' + p)
        log('Data check failed at publishing; nothing is published.')
        return 1
    try:
        commit = publish(cfg, f'NGS data, {idx["status"]["last_upload"]}')
    except PublishError as e:
        outbox['attempts'] = outbox.get('attempts', 0) + 1
        wait = min(2 ** outbox['attempts'], cfg.retry_max_minutes)
        outbox['next_try'] = cl.zulu(now + timedelta(minutes=wait))
        outbox['pending'] = True
        _save_json(cfg.outbox, outbox)
        log(f'Publishing failed ({e}); it stays waiting and is retried after {outbox["next_try"]}.')
        return 2
    outbox.update({'pending': False, 'attempts': 0, 'next_try': None, 'last_success': idx['status']['last_upload']})
    _save_json(cfg.outbox, outbox)
    log(f'Published {commit[:12]} to {cfg.branch} ({len(cl.files(cat))} file(s)).')
    return 0
