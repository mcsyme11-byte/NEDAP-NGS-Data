# NEDAP Ground Station (NGS) · station/passes/ngs_passes/schedule.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The schedule: which radio records which pass, and when (station/RESEARCH.md, "Pass prediction and scheduling":
"rise, highest point and set above each chain's minimum elevation; conflicts settled by rule; the result written as a
schedule file the chains read").

A chain is one kind of recording on one radio: its satellites, the frequency of each, its minimum elevation, the
margin before and after a pass, the shortest recording worth making, and the commands that record and then decode
(the commands are set at the bench build; runner.py runs them). An event is an announced period (an ARISS SSTV event,
kept by hand in the station's settings) inside which a chain records; outside its events such a chain records nothing.

The rules, in order (each radio records one thing at a time):
  1. a chain with a higher priority goes first (for example SSTV during an event over the packet listening);
  2. then the higher pass (a higher maximum elevation gives a stronger, longer signal);
  3. then the earlier one.
Each pass, in that order, gets the longest stretch of its window that no recording already planned on the same radio
uses; if that stretch is shorter than the chain's shortest recording, the pass is dropped, with the reason kept. The
window is the pass's rise to set above the chain's minimum elevation, widened by the chain's margin (and, for an
event chain, cut to the event).

The schedule file holds no position: times, satellites, frequencies and maximum elevations only (the station's
settings, where the position is, never leave the station anyway).
"""
import json
import os
import re
import shlex
import string
import tempfile
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone

PLACEHOLDERS = ('frequency_hz', 'seconds', 'output', 'start', 'satellite', 'norad', 'mode', 'chain', 'radio')


def slug(text):
    return re.sub(r'[^a-z0-9]+', '-', str(text).lower()).strip('-') or 'satellite'


def utc(t):
    """A datetime in UTC (a naive one is taken as UTC)."""
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t.astimezone(timezone.utc)


def check_command(template, what, allowed_names=PLACEHOLDERS):
    """Refuses a command template that shlex cannot split, or with any placeholder but the plain names in
    PLACEHOLDERS: no attribute or index (`{output.x}`, `{mode[0]}`), no conversion or format (`{seconds!r}`,
    `{norad:>8}`), no stray brace."""
    allowed = ', '.join('{' + k + '}' for k in allowed_names)
    try:
        words = shlex.split(template)
        for w in words:
            for _, name, spec, conv in string.Formatter().parse(w):
                if name is None:
                    continue
                if name not in allowed_names or spec or conv:
                    raise ValueError(f'{{{name}{"!" + conv if conv else ""}{":" + spec if spec else ""}}}')
    except ValueError as e:
        raise ValueError(f'{what}: {template!r}: {e}; allowed placeholders, as plain names: {allowed}') from None


@dataclass(frozen=True)
class Chain:
    name: str                      # e.g. meteor, iss-sstv, iss-aprs
    radio: str                     # the radio it uses (its serial or a name); one recording per radio at a time
    frequencies: dict              # NORAD number -> frequency in Hz (the satellites this chain records)
    min_elevation: float = 15.0    # degrees
    margin_s: float = 30.0         # recording starts this long before the rise and ends this long after the set
    min_record_s: float = 240.0    # a recording holding less of the pass itself (rise to set) is not made
    priority: int = 0              # higher goes first (rule 1)
    events_only: bool = False      # True: records only inside its events (ARISS SSTV)
    record: str = ''               # command templates (runner.py), set at the bench build
    decode: str = ''
    decode_timeout_s: float = 3600.0   # a decode still running this long after the pass is stopped

    def __post_init__(self):
        if not self.name or not self.radio:
            raise ValueError('a chain needs a name and a radio')
        if self.radio.isdigit():
            raise ValueError(f'chain {self.name}: radio {self.radio!r} is digits only; rtl_sdr -d reads that as a device '
                             'number, not a serial, and opens whichever radio has that place in the list; give the '
                             'radio a serial with a letter (for example NGS-R2)')
        if not self.frequencies:
            raise ValueError(f'chain {self.name}: no satellites')
        for k, v in self.frequencies.items():
            if not isinstance(k, int) or not 0 < float(v) < 1e11:
                raise ValueError(f'chain {self.name}: bad satellite or frequency {k!r}: {v!r}')
        if self.margin_s < 0 or self.min_record_s < 0 or not self.decode_timeout_s > 0:
            raise ValueError(f'chain {self.name}: negative margin or shortest recording, or no decode time')
        check_command(self.record, f'chain {self.name} record')
        check_command(self.decode, f'chain {self.name} decode')


@dataclass(frozen=True)
class Event:
    chain: str
    start: datetime
    end: datetime
    frequency_hz: float = 0.0      # 0: the chain's own frequency
    mode: str = ''                 # e.g. PD120 (passed to the commands)

    def __post_init__(self):
        object.__setattr__(self, 'start', utc(self.start))
        object.__setattr__(self, 'end', utc(self.end))
        if self.end <= self.start:
            raise ValueError(f'event of {self.chain}: it ends before it starts')


@dataclass
class Recording:
    chain: str
    radio: str
    norad: int
    satellite: str
    start: datetime                # when recording starts and stops (the margin included)
    end: datetime
    rise: datetime                 # the pass itself, above the chain's minimum elevation
    set: datetime
    max_elevation: float
    frequency_hz: float
    mode: str = ''
    note: str = ''                 # e.g. "shortened: radio2 busy with ..."

    @property
    def seconds(self):
        return (self.end - self.start).total_seconds()


@dataclass
class Plan:
    recordings: list
    dropped: list = field(default_factory=list)      # (Recording as it would have been, reason)


def _free(window, busy, core=None):
    """The part of window (start, end) that overlaps nothing in busy (a list of (start, end)) and holds the most of
    core (the pass itself), then the longest; None if nothing is free."""
    pieces = [window]
    for b0, b1 in busy:
        nxt = []
        for p0, p1 in pieces:
            if b1 <= p0 or b0 >= p1:
                nxt.append((p0, p1))
                continue
            if p0 < b0:
                nxt.append((p0, b0))
            if b1 < p1:
                nxt.append((b1, p1))
        pieces = nxt
    if not pieces:
        return None
    core = core or window
    return max(pieces, key=lambda p: (_overlap(p, core), p[1] - p[0], -p[0].timestamp()))


def _overlap(a, b):
    return max(0.0, (min(a[1], b[1]) - max(a[0], b[0])).total_seconds())


def candidates(chains, events, passes_by_norad):
    """Every pass each chain could record (before conflicts). passes_by_norad: NORAD -> list of passes found above
    the lowest minimum elevation of the chains that follow it; each chain keeps those above its own."""
    out = []
    for c in chains:
        mine = [e for e in events if e.chain == c.name]
        for norad, freq in c.frequencies.items():
            for p in passes_by_norad.get(norad, []):
                if p.max_elevation < c.min_elevation:
                    continue
                window = (p.rise - timedelta(seconds=c.margin_s), p.set + timedelta(seconds=c.margin_s))
                windows = [(window, freq, '')]
                if c.events_only:
                    windows = [((max(window[0], e.start), min(window[1], e.end)), e.frequency_hz or freq, e.mode)
                               for e in mine if e.start < window[1] and e.end > window[0]]
                for (w0, w1), f, mode in windows:
                    out.append(Recording(c.name, c.radio, norad, p.name or str(norad), w0, w1, p.rise, p.set,
                                         round(p.max_elevation, 1), float(f), mode))
    return out


def plan(chains, cands):
    """The rules above, applied to the candidates; returns a Plan with recordings in time order."""
    by_name = {c.name: c for c in chains}
    order = sorted(cands, key=lambda r: (-by_name[r.chain].priority, -r.max_elevation, r.start, r.chain, r.norad))
    busy = {}
    kept, dropped = [], []
    for r in order:
        c = by_name[r.chain]
        taken = busy.setdefault(r.radio, [])
        core = (max(r.rise, r.start), min(r.set, r.end))         # the pass itself (cut to an event)
        got = _free((r.start, r.end), [(k.start, k.end) for k in taken], core)
        if got is None or _overlap(got, core) < c.min_record_s:
            who = [k for k in taken if k.start < r.end and k.end > r.start]
            why = ('the radio is busy with ' + ', '.join(f'{k.satellite} ({k.chain})' for k in who)) if who \
                else 'less of the pass than the shortest recording'
            dropped.append((r, why))
            continue
        if got != (r.start, r.end):
            who = [k for k in taken if k.start < r.end and k.end > r.start]
            r.note = 'shortened: the radio is busy with ' + ', '.join(f'{k.satellite} ({k.chain})' for k in who)
            r.start, r.end = got
        taken.append(r)
        kept.append(r)
    kept.sort(key=lambda r: (r.start, r.radio))
    dropped.sort(key=lambda d: d[0].start)
    return Plan(kept, dropped)


def _zulu(t):
    return t.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _from_zulu(s):
    return datetime.strptime(s, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)


TIMES = ('start', 'end', 'rise', 'set')


def to_json(p, made):
    def rec(r):
        d = asdict(r)
        for k in TIMES:
            d[k] = _zulu(d[k])
        return d
    return {'made': _zulu(made), 'recordings': [rec(r) for r in p.recordings],
            'dropped': [dict(rec(r), reason=why) for r, why in p.dropped]}


def write(path, p, made):
    """The schedule file, written whole or not at all."""
    path = os.path.expanduser(path)
    folder = os.path.dirname(path) or '.'
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix='.schedule-')
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(to_json(p, made), f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def read(path):
    """(made, recordings) from a schedule file."""
    with open(os.path.expanduser(path)) as f:
        raw = json.load(f)
    recs = []
    for d in raw['recordings']:
        d = dict(d)
        for k in TIMES:
            d[k] = _from_zulu(d[k])
        recs.append(Recording(**d))
    return _from_zulu(raw['made']), recs


def idle_from_settings(raw, chains):
    """[schedule.idle]: radio -> the command that listens on it while it is free. The radio must be one a chain uses
    (else its recordings could never stop it: a misspelt name would keep the radio during them), and {radio} is the
    only placeholder."""
    radios = {c.radio for c in chains}
    out = {}
    for radio, cmd in raw.get('schedule', {}).get('idle', {}).items():
        if str(radio) not in radios:
            raise ValueError(f'idle {radio!r}: no chain uses this radio (chains use: {", ".join(sorted(radios)) or "none"})')
        check_command(str(cmd), f'idle {radio}', ('radio',))
        out[str(radio)] = str(cmd)
    return out


def chains_from_settings(raw):
    """Chains and events from the station's settings ([[schedule.chain]] and [[schedule.event]] tables)."""
    s = raw.get('schedule', {})
    chains = []
    for c in s.get('chain', []):
        chains.append(Chain(
            name=str(c['name']), radio=str(c['radio']),
            frequencies={int(k): float(v) for k, v in c.get('frequencies', {}).items()},
            min_elevation=float(c.get('min_elevation', 15.0)), margin_s=float(c.get('margin_s', 30.0)),
            min_record_s=float(c.get('min_record_s', 240.0)), priority=int(c.get('priority', 0)),
            events_only=bool(c.get('events_only', False)), record=str(c.get('record', '')),
            decode=str(c.get('decode', '')), decode_timeout_s=float(c.get('decode_timeout_s', 3600.0))))
    names = [c.name for c in chains]
    if len(set(names)) != len(names):
        raise ValueError('two chains have the same name')
    events = []
    for e in s.get('event', []):
        t0, t1 = e['start'], e['end']
        t0 = t0 if isinstance(t0, datetime) else _from_zulu(str(t0))
        t1 = t1 if isinstance(t1, datetime) else _from_zulu(str(t1))
        if e['chain'] not in names:
            raise ValueError(f"event for an unknown chain {e['chain']!r}")
        events.append(Event(str(e['chain']), t0, t1, float(e.get('frequency_hz', 0.0)), str(e.get('mode', ''))))
    return chains, events
