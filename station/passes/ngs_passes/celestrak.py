# NEDAP Ground Station (NGS) · station/passes/ngs_passes/celestrak.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Downloading orbital elements from CelesTrak, following its usage policy (celestrak.org/usage-policy.php, read
Dec 7, 2026):

- the data changes once every 2 hours, so each satellite is downloaded at most once every 2 hours;
- the OMM format as CSV (the smallest), compressed when CelesTrak offers it;
- any answer other than 200 stops all downloads: after a 500 or 503 for at least 15 minutes (we wait 30); after
  anything else (301, 403, 404 ...) until a person has looked, by deleting the stop file the message names.
  Redirects are not followed: a 301 means the address in this file needs updating;
- every request counts toward the 2 hours, even one whose answer could not be used, so a satellite CelesTrak no
  longer lists is not asked for again on every run.

A failed download never removes the last good elements; pass prediction keeps using them and reports their age.
"""
import gzip
import http.client
import json
import os
import tempfile
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

from . import elements

URL = 'https://celestrak.org/NORAD/elements/gp.php?CATNR={norad}&FORMAT=CSV'
USER_AGENT = 'NEDAP-Ground-Station/1 (mcsyme11@gmail.com)'
MIN_INTERVAL = timedelta(hours=2)
SERVER_ERROR_PAUSE = timedelta(minutes=30)
TIMEOUT_S = 30


def _write_atomic(path, data):
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=d, prefix='.tmp-')
    with os.fdopen(fd, 'wb') as f:
        f.write(data)
    os.replace(tmp, path)


class Cache:
    """The folder that keeps the last good elements of each satellite and the download state."""

    def __init__(self, folder):
        self.folder = os.path.expanduser(folder)
        os.makedirs(self.folder, exist_ok=True)
        self.state_path = os.path.join(self.folder, 'state.json')
        self.stop_path = os.path.join(self.folder, 'STOPPED.json')

    def path(self, norad):
        return os.path.join(self.folder, f'{int(norad)}.csv')

    def state(self):
        try:
            with open(self.state_path) as f:
                return json.load(f)
        except FileNotFoundError:
            return {'downloaded': {}, 'pause_until': None}

    def save_state(self, st):
        _write_atomic(self.state_path, json.dumps(st, indent=1, sort_keys=True).encode())

    def load(self, norad):
        """The cached elements of one satellite, or None."""
        try:
            with open(self.path(norad)) as f:
                found = elements.parse_omm_csv(f.read())
        except FileNotFoundError:
            return None
        return found[0] if found else None


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects, so a 301 or 302 arrives as an HTTPError and stops downloads (the usage policy)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPEN = urllib.request.build_opener(_NoRedirect).open


def _get(url, opener):
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept-Encoding': 'gzip'})
    with opener(req, timeout=TIMEOUT_S) as resp:
        body = resp.read()
        if (resp.headers.get('Content-Encoding') or '').lower() == 'gzip':
            body = gzip.decompress(body)
        return resp.status, resp.geturl(), body


def update(norad_ids, cache, now=None, opener=OPEN):
    """Download what is due. Returns a list of plain-language notes (for the log and the station's status)."""
    now = now or datetime.now(timezone.utc)
    notes = []
    if os.path.exists(cache.stop_path):
        with open(cache.stop_path) as f:
            reason = json.load(f).get('reason', '')
        return [f'CelesTrak downloads are stopped ({reason}); after checking, delete {cache.stop_path} to resume']
    st = cache.state()
    if st.get('pause_until') and now < datetime.fromisoformat(st['pause_until']):
        return [f'CelesTrak downloads paused until {st["pause_until"]} after a server error']

    try:
        for norad in norad_ids:
            last = st['downloaded'].get(str(norad))
            if last and now - datetime.fromisoformat(last) < MIN_INTERVAL:
                continue
            url = URL.format(norad=int(norad))
            try:
                status, final_url, body = _get(url, opener)
            except urllib.error.HTTPError as e:
                status, final_url, body = e.code, url, b''
            except (http.client.HTTPException, EOFError, gzip.BadGzipFile) as e:   # before OSError: BadGzipFile is one
                st['downloaded'][str(norad)] = now.isoformat()   # CelesTrak was asked: counts toward 2 hours
                notes.append(f'{norad}: the answer was cut off ({e!r}); keeping the last elements')
                continue
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                notes.append(f'{norad}: CelesTrak not reachable ({e}); keeping the last elements')
                break                                     # the network is down; try again on the next run
            if status in (500, 503):                              # the 30-minute pause covers this case
                st['pause_until'] = (now + SERVER_ERROR_PAUSE).isoformat()
                notes.append(f'{norad}: CelesTrak answered {status}; pausing all downloads for 30 minutes')
                break
            st['downloaded'][str(norad)] = now.isoformat()        # every other answer counts toward 2 hours
            if status != 200 or final_url != url:
                why = f'HTTP {status} for {url}' if status != 200 else f'redirected from {url} to {final_url}'
                _write_atomic(cache.stop_path, json.dumps({'reason': why, 'time': now.isoformat()}).encode())
                notes.append(f'{norad}: {why}; all downloads stopped until a person checks')
                break
            try:
                found = elements.parse_omm_csv(body.decode('utf-8-sig'))
            except (ValueError, KeyError, UnicodeDecodeError) as e:
                notes.append(f'{norad}: the answer could not be read ({e}); keeping the last elements')
                continue
            if len(found) != 1 or found[0].norad_id != int(norad):
                notes.append(f'{norad}: the answer did not hold this satellite; keeping the last elements')
                continue
            _write_atomic(cache.path(norad), body)
            notes.append(f'{norad}: updated, epoch {found[0].epoch:%Y-%m-%d %H:%M} UTC')
    finally:
        cache.save_state(st)                               # whatever happens, what was asked is remembered
    return notes
