# NEDAP Ground Station (NGS) · station/passes/ngs_passes/runner.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Runs the schedule (schedule.py): starts each recording's command when its time comes, stops it when its time is up,
then starts the chain's decode command in the background, so the radio is free for the next pass.

Each recording gets its own folder, <recordings>/<chain>/<start>-<satellite>, holding:
  recording.json   the recording as scheduled, then what happened (started, stopped, exit codes)
  record.log       the record command's output; decode.log the decode command's

Commands are the chain's templates (set at the bench build), split into words first and then filled in word by word,
so a folder name can never become two words; no shell is used (a chain that needs a pipe says so itself with
"sh -c '...'"). The placeholders: {frequency_hz} {seconds} {output} {start} {satellite} {norad} {mode} {chain} {radio}.

A recording is stopped with SIGTERM, then SIGKILL if it has not ended 10 seconds later. A recording already under way
when the runner starts (after a restart) is started at once if enough of it is left.
"""
import json
import math
import os
import shlex
import signal
import subprocess
import tempfile

from . import schedule as S

STOP_GRACE_S = 10.0


def _write_json(path, data):
    folder = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix='.tmp-')
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, indent=1, default=str)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def key(rec):
    return (rec.chain, rec.norad, S._zulu(rec.rise))


def command(template, values):
    """The template's words, each filled in (no shell)."""
    return [w.format(**values) for w in shlex.split(template)]


class Runner:
    def __init__(self, chains, recordings_dir, popen=subprocess.Popen, log=print):
        self.chains = {c.name: c for c in chains}
        self.dir = os.path.expanduser(recordings_dir)
        self.popen = popen
        self.log = log
        self.pending = []              # recordings not yet started
        self.active = {}               # key -> (recording, process, folder, info)
        self.decoding = []             # (process, folder, info)
        self.done = set()              # keys started (so a new schedule does not start them twice)

    def load(self, recordings):
        """Takes a new schedule: recordings not yet started, not already done, and not clashing on a radio with one
        under way."""
        busy = [(r.radio, r.start, r.end) for r, *_ in self.active.values()]
        self.pending = sorted((r for r in recordings if key(r) not in self.done and key(r) not in self.active
                               and not any(r.radio == b and r.start < e and r.end > s for b, s, e in busy)),
                              key=lambda r: r.start)

    def _values(self, rec, folder, seconds):
        return {'frequency_hz': str(int(round(rec.frequency_hz))), 'seconds': str(int(math.ceil(seconds))),
                'output': folder, 'start': rec.start.strftime('%Y%m%dT%H%M%SZ'), 'satellite': S.slug(rec.satellite),
                'norad': str(rec.norad), 'mode': rec.mode, 'chain': rec.chain, 'radio': rec.radio}

    def _start(self, rec, now):
        c = self.chains.get(rec.chain)
        k = key(rec)
        self.done.add(k)
        if c is None or not c.record:
            self.log(f'{rec.chain}: no record command set; {rec.satellite} not recorded')
            return
        folder = os.path.join(self.dir, S.slug(rec.chain), f"{rec.start.strftime('%Y%m%dT%H%M%SZ')}-{S.slug(rec.satellite)}")
        os.makedirs(folder, exist_ok=True)
        info = {'scheduled': S.to_json(S.Plan([rec]), now)['recordings'][0], 'started': S._zulu(now)}
        seconds = (rec.end - now).total_seconds()
        try:
            out = open(os.path.join(folder, 'record.log'), 'ab')
            try:
                proc = self.popen(command(c.record, self._values(rec, folder, seconds)), stdout=out,
                                  stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
            finally:
                out.close()
        except (OSError, ValueError) as e:
            info['error'] = f'the record command could not start: {e}'
            _write_json(os.path.join(folder, 'recording.json'), info)
            self.log(f'{rec.satellite} ({rec.chain}): {info["error"]}')
            return
        _write_json(os.path.join(folder, 'recording.json'), info)
        self.active[k] = (rec, proc, folder, info)
        self.log(f'{S._zulu(now)} recording {rec.satellite} ({rec.chain}, {rec.radio}) until {S._zulu(rec.end)}')

    def _stop(self, k, now, wait):
        rec, proc, folder, info = self.active.pop(k)
        code = proc.poll()
        if code is None:
            _signal(proc, signal.SIGTERM)
            try:
                code = wait(proc, STOP_GRACE_S)
            except subprocess.TimeoutExpired:
                _signal(proc, signal.SIGKILL)
                code = wait(proc, None)
                info['killed'] = True
        info.update(stopped=S._zulu(now), record_exit=code)
        _write_json(os.path.join(folder, 'recording.json'), info)
        c = self.chains.get(rec.chain)
        if c is not None and c.decode:
            try:
                out = open(os.path.join(folder, 'decode.log'), 'ab')
                try:
                    dp = self.popen(command(c.decode, self._values(rec, folder, rec.seconds)), stdout=out,
                                    stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
                finally:
                    out.close()
                self.decoding.append((dp, folder, info))
                info['decode_started'] = S._zulu(now)
            except (OSError, ValueError) as e:
                info['error'] = f'the decode command could not start: {e}'
            _write_json(os.path.join(folder, 'recording.json'), info)
        self.log(f'{S._zulu(now)} stopped {rec.satellite} ({rec.chain}), exit {code}')

    def tick(self, now, wait=None):
        """Starts and stops what is due at `now`; notes finished decodes. Returns the time of the next thing due."""
        wait = wait or (lambda p, t: p.wait(timeout=t))
        for k in [k for k, (r, p, *_) in self.active.items() if r.end <= now or p.poll() is not None]:
            self._stop(k, now, wait)
        still = []
        for r in self.pending:
            if r.start > now:
                still.append(r)
                continue
            c = self.chains.get(r.chain)
            left = (r.end - now).total_seconds()
            if c is not None and left >= c.min_record_s and not any(a.radio == r.radio for a, *_ in self.active.values()):
                self._start(r, now)
            else:
                self.done.add(key(r))
                self.log(f'{r.satellite} ({r.chain}): too little left, or its radio busy; skipped')
        self.pending = still
        for dp, folder, info in list(self.decoding):
            code = dp.poll()
            if code is not None:
                self.decoding.remove((dp, folder, info))
                info.update(decode_exit=code, decoded=S._zulu(now))
                _write_json(os.path.join(folder, 'recording.json'), info)
        due = [r.start for r in self.pending] + [r.end for r, *_ in self.active.values()]
        return min(due) if due else None

    def stop_all(self, now, wait=None):
        wait = wait or (lambda p, t: p.wait(timeout=t))
        for k in list(self.active):
            self._stop(k, now, wait)


def _signal(proc, sig):
    """The signal to the command's whole process group (it may have started others), else to it alone."""
    try:
        pid = proc.pid
        if not isinstance(pid, int) or pid <= 1 or os.getpgid(pid) != pid:      # not its own group: it alone
            raise ProcessLookupError
        os.killpg(pid, sig)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            proc.send_signal(sig)
        except (ProcessLookupError, OSError):
            pass
