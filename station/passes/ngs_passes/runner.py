# NEDAP Ground Station (NGS) · station/passes/ngs_passes/runner.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Runs the schedule (schedule.py): starts each recording's command when its time comes, stops it when its time is up,
then starts the chain's decode command in the background, so the radio is free for the next pass.

Each recording gets its own folder, <recordings>/<chain>/<start>-<satellite>, holding:
  recording.json   the recording as scheduled, then what happened (started, stopped, exit codes)
  record.log       the record command's output; decode.log the decode command's

Commands are the chain's templates (set at the bench build), split into words first and then filled in word by word,
so a folder name can never become two words; no shell is used (a chain that needs a pipe says so itself with
"sh -c '...'"). The placeholders: {frequency_hz} {seconds} {output} {start} {satellite} {norad} {mode} {chain} {radio}.
Times in them and in folder names are UTC.

Stopping: each command runs in a process group of its own; at its end the whole group gets SIGTERM, then SIGKILL if
anything of it is left STOP_GRACE_S later (so a child it started cannot keep the radio). A process that will not die
even then (stuck in the kernel) is noted and left behind rather than waited for: the runner never blocks on one.
A decode that runs longer than the chain's decode_timeout_s is stopped the same way.

Nothing that goes wrong with one recording (a full disk, a deleted folder, a command that cannot start) stops the
runner: it is noted in the log and, where it can be, in recording.json, and the next recording goes ahead. With an
inbox given, a failed pass (the recording or its decode failed, or the decoder found nothing: exit 3) is reported to
<inbox>/failed/ as the upload expects (station/upload/README.md), for the station's status.

A radio may also have an idle command ([schedule.idle] in the settings), for continuous listening while it is free:
radio 3's ISS packet listening, outside the SSTV recordings that need the same radio. It runs whenever its radio has
no recording under way and none starting within IDLE_LEAD_S; it is stopped (its whole process group) that long before
a recording on its radio, and started again once the radio is free; if it ends by itself it is started again after
IDLE_RETRY_S. Its output goes to <recordings>/idle/<radio>.log. Recordings on other radios do not touch it. If it will
not die when stopped, its radio counts as held: no recording starts on it (each is reported as a failed pass) and no
second idle command, until it is gone.

A recording is taken from a new schedule only if no recording of the same chain and satellite already made or under
way overlaps it in time (so a pass is never recorded twice, however its predicted times move between plans), and its
radio is free.
"""
import json
import math
import os
import shlex
import signal
import subprocess
import tempfile
import time
from datetime import timedelta

from . import schedule as S

STOP_GRACE_S = 10.0
KILL_WAIT_S = 5.0
IDLE_LEAD_S = 15.0
IDLE_RETRY_S = 30.0
KEEP_DONE = timedelta(days=1)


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


def command(template, values):
    """The template's words, each filled in (no shell)."""
    return [w.format(**values) for w in shlex.split(template)]


def _group_alive(pgid):
    try:
        os.killpg(pgid, 0)
        return True
    except (ProcessLookupError, PermissionError, OSError):
        return False


class _Job:
    """A command running in its own process group (its pid is the group's id, saved at the start, so the group can
    be signalled after its first process has ended)."""

    def __init__(self, proc):
        self.proc = proc
        pid = getattr(proc, 'pid', None)
        self.pgid = pid if isinstance(pid, int) and pid > 1 and pid != os.getpgrp() else None

    def poll(self):
        return self.proc.poll()

    def signal(self, sig):
        if self.pgid is not None and _group_alive(self.pgid):
            try:
                os.killpg(self.pgid, sig)
                return
            except (ProcessLookupError, PermissionError, OSError):
                pass
        if self.proc.poll() is None:
            try:
                self.proc.send_signal(sig)
            except (ProcessLookupError, OSError):
                pass

    def alive(self):
        return self.proc.poll() is None or (self.pgid is not None and _group_alive(self.pgid))

    def stop(self, grace):
        """SIGTERM to the group; SIGKILL to whatever is left after `grace` s. Returns (exit code or None, killed)."""
        if not self.alive():
            return self.proc.poll(), False
        self.signal(signal.SIGTERM)
        t = time.monotonic() + grace
        while time.monotonic() < t and self.alive():
            time.sleep(0.05)
        killed = False
        if self.alive():
            self.signal(signal.SIGKILL)
            killed = True
            t = time.monotonic() + KILL_WAIT_S
            while time.monotonic() < t and self.alive():
                time.sleep(0.05)
        return self.proc.poll(), killed


class Runner:
    def __init__(self, chains, recordings_dir, popen=subprocess.Popen, log=print, inbox=None, idle=None):
        self.chains = {c.name: c for c in chains}
        self.dir = os.path.expanduser(recordings_dir)
        self.inbox = os.path.expanduser(inbox) if inbox else None
        self.popen = popen
        self.log = log
        self.pending = []              # recordings not yet started
        self.active = []               # [recording, job, folder, info]
        self.decoding = []             # [recording, job, folder, info, deadline]
        self.done = []                 # recordings started or given up (for duplicates), the last day's
        self.stuck = []                # processes that would not die
        self.stopping = False          # stop_all under way: no decode is started
        self.idle = dict(idle or {})   # radio -> idle command template
        self.idle_jobs = {}            # radio -> job
        self.idle_stuck = {}           # radio -> an idle job that would not die (the radio is held)
        self.idle_next = {}            # radio -> earliest time to start it again

    # ---- taking a schedule ----------------------------------------------------------------------------------

    @staticmethod
    def _same(a, b):
        return a.chain == b.chain and a.norad == b.norad and a.start < b.end and a.end > b.start

    def load(self, recordings):
        """Takes a new schedule (see the opening comment for what is left out)."""
        under_way = [a[0] for a in self.active]
        taken = self.done + under_way
        self.pending = sorted((r for r in recordings
                               if not any(self._same(r, t) for t in taken)
                               and not any(r.radio == t.radio and r.start < t.end and r.end > t.start
                                           for t in under_way)),
                              key=lambda r: r.start)

    # ---- helpers --------------------------------------------------------------------------------------------

    def _note(self, folder, info):
        """recording.json, if it can be written; a failure is logged, never raised."""
        try:
            _write_json(os.path.join(folder, 'recording.json'), info)
        except OSError as e:
            self.log(f'cannot write {folder}/recording.json: {e}')

    def _failed(self, rec, why):
        self.log(f'failed pass: {rec.satellite} ({rec.chain}): {why}')
        if not self.inbox:
            return
        try:
            folder = os.path.join(self.inbox, 'failed')
            os.makedirs(folder, exist_ok=True)
            stamp = S.utc(rec.start).strftime('%Y%m%dT%H%M%SZ')
            _write_json(os.path.join(folder, f'{stamp}-{S.slug(rec.chain)}-{S.slug(rec.satellite)}.json'),
                        {'time': S._zulu(rec.start)})
        except OSError as e:
            self.log(f'cannot report the failed pass: {e}')

    def _values(self, rec, folder, seconds):
        return {'frequency_hz': str(int(round(rec.frequency_hz))), 'seconds': str(max(1, int(math.ceil(seconds)))),
                'output': folder, 'start': S.utc(rec.start).strftime('%Y%m%dT%H%M%SZ'),
                'satellite': S.slug(rec.satellite), 'norad': str(rec.norad), 'mode': rec.mode, 'chain': rec.chain,
                'radio': rec.radio}

    def _launch(self, template, values, folder, logname):
        """A command in its own process group, its output to a log in the folder. Raises OSError or ValueError."""
        argv = command(template, values)
        out = open(os.path.join(folder, logname), 'ab')
        try:
            return _Job(self.popen(argv, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                   start_new_session=True))
        finally:
            out.close()

    # ---- the steps ------------------------------------------------------------------------------------------

    def _start(self, rec, now):
        self.done.append(rec)
        c = self.chains.get(rec.chain)
        if c is None or not c.record:
            self.log(f'{rec.chain}: no record command set; {rec.satellite} not recorded')
            return
        folder = os.path.join(self.dir, S.slug(rec.chain),
                              f"{S.utc(rec.start).strftime('%Y%m%dT%H%M%SZ')}-{S.slug(rec.satellite)}")
        info = {'scheduled': S.to_json(S.Plan([rec]), now)['recordings'][0], 'started': S._zulu(now)}
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            self._failed(rec, f'its folder cannot be made: {e}')
            return
        try:
            job = self._launch(c.record, self._values(rec, folder, (rec.end - now).total_seconds()), folder,
                               'record.log')
        except (OSError, ValueError, KeyError, IndexError, AttributeError) as e:
            info['error'] = f'the record command could not start: {e}'
            self._note(folder, info)
            self._failed(rec, info['error'])
            return
        self._note(folder, info)
        self.active.append([rec, job, folder, info])
        self.log(f'{S._zulu(now)} recording {rec.satellite} ({rec.chain}, {rec.radio}) until {S._zulu(rec.end)}')

    def _stop(self, entry, now):
        rec, job, folder, info = entry
        self.active.remove(entry)
        early = job.poll() is not None and now < rec.end
        code, killed = job.stop(STOP_GRACE_S)
        if job.alive():
            self.stuck.append(job)
            info['stuck'] = True
        info.update(stopped=S._zulu(now), record_exit=code, killed=killed, ended_early=early)
        self._note(folder, info)
        c = self.chains.get(rec.chain)
        if early and code != 0:
            self._failed(rec, f'the record command ended early with {code}')
        elif c is not None and c.decode and self.stopping:
            info['decode_started'] = None
            self._note(folder, info)
            self._failed(rec, 'not decoded: the runner stopped')
        elif c is not None and c.decode:
            try:
                dj = self._launch(c.decode, self._values(rec, folder, rec.seconds), folder, 'decode.log')
                self.decoding.append([rec, dj, folder, info, now + timedelta(seconds=c.decode_timeout_s)])
                info['decode_started'] = S._zulu(now)
            except (OSError, ValueError, KeyError, IndexError, AttributeError) as e:
                info['error'] = f'the decode command could not start: {e}'
                self._failed(rec, info['error'])
            self._note(folder, info)
        self.log(f'{S._zulu(now)} stopped {rec.satellite} ({rec.chain}), exit {code}')

    def _decoded(self, entry, now, why=None):
        rec, job, folder, info, _ = entry
        self.decoding.remove(entry)
        code = job.poll()
        if why:
            code, _ = job.stop(STOP_GRACE_S)
            info['decode_stopped'] = why
            if job.alive():
                self.stuck.append(job)
        info.update(decode_exit=code, decoded=S._zulu(now))
        self._note(folder, info)
        if why:
            self._failed(rec, f'the decode was stopped: {why}')
        elif code == 3:
            self._failed(rec, 'nothing decoded')
        elif code != 0:
            self._failed(rec, f'the decode ended with {code}')

    def tick(self, now):
        """Starts and stops what is due at `now`; notes finished decodes. Returns the time of the next thing due.
        Never raises because of one recording: such an error is logged and the rest goes on."""
        t0 = time.monotonic()
        for entry in [e for e in self.active if e[0].end <= now or e[1].poll() is not None]:
            self._guard(lambda e=entry: self._stop(e, now), entry[0])
        blocked = time.monotonic() - t0
        if blocked > 1.0:                                  # slow stops: the clock has moved on meanwhile
            now = now + timedelta(seconds=blocked)
        for radio in self.idle:                            # free a radio before a recording on it starts
            if radio in self.idle_jobs and self._radio_needed(radio, now):
                self._guard_idle(radio, now)
        still = []
        for r in self.pending:
            if r.start > now:
                still.append(r)
                continue
            c = self.chains.get(r.chain)
            left = (r.end - now).total_seconds()
            if self._held(r.radio):
                self.done.append(r)
                self._failed(r, 'its radio is held by an idle command that would not stop')
            elif c is not None and left >= c.min_record_s and not any(a[0].radio == r.radio for a in self.active):
                self._guard(lambda r=r: self._start(r, now), r)
            else:
                self.done.append(r)
                self.log(f'{r.satellite} ({r.chain}): too little left, or its radio busy; skipped')
        self.pending = still
        for entry in list(self.decoding):
            if entry[1].poll() is not None:
                self._guard(lambda e=entry: self._decoded(e, now), entry[0])
            elif now >= entry[4]:
                self._guard(lambda e=entry: self._decoded(e, now, 'it ran longer than decode_timeout_s'), entry[0])
        self.done = [d for d in self.done if d.end > now - KEEP_DONE]
        idle_due = []
        for radio in self.idle:
            self._guard_idle(radio, now)
            soon = [r.start - timedelta(seconds=IDLE_LEAD_S) for r in self.pending if r.radio == radio]
            idle_due += [t for t in soon if t > now][:1]
            if radio not in self.idle_jobs and radio in self.idle_next:
                idle_due.append(self.idle_next[radio])
        self.stuck = [j for j in self.stuck if j.alive()]
        due = [r.start for r in self.pending] + [a[0].end for a in self.active] + [d[4] for d in self.decoding]
        due += [t for t in idle_due if t > now]
        return min(due) if due else None

    # ---- idle listening -------------------------------------------------------------------------------------

    def _held(self, radio):
        job = self.idle_stuck.get(radio)
        if job is not None and not job.alive():
            del self.idle_stuck[radio]
            return False
        return job is not None

    def _radio_needed(self, radio, now):
        return (any(a[0].radio == radio for a in self.active)
                or any(r.radio == radio and r.start <= now + timedelta(seconds=IDLE_LEAD_S) for r in self.pending))

    def _guard_idle(self, radio, now):
        try:
            self._idle(radio, now)
        except Exception as e:                             # never stops the runner either
            self.log(f'idle {radio}: unexpected error: {e!r}')
            self.idle_next[radio] = now + timedelta(seconds=IDLE_RETRY_S)

    def _idle(self, radio, now):
        job = self.idle_jobs.get(radio)
        if job is not None and job.poll() is not None:     # it ended by itself
            job.stop(STOP_GRACE_S)                         # anything left of its group
            del self.idle_jobs[radio]
            if job.alive():
                self.idle_stuck[radio] = job
            self.idle_next[radio] = now + timedelta(seconds=IDLE_RETRY_S)
            self.log(f'{S._zulu(now)} idle {radio} ended (exit {job.poll()}); again in {IDLE_RETRY_S:g} s')
            job = None
        needed = self._radio_needed(radio, now)
        if job is not None and (needed or self.stopping):
            code, _ = job.stop(STOP_GRACE_S)
            del self.idle_jobs[radio]
            if job.alive():
                self.idle_stuck[radio] = job
                self.log(f'{S._zulu(now)} idle {radio} would not stop: the radio is held')
            why = 'the runner is stopping' if self.stopping else 'for a recording'
            self.log(f'{S._zulu(now)} idle {radio} stopped {why} (exit {code})')
        elif (job is None and not needed and not self.stopping and not self._held(radio)
              and now >= self.idle_next.get(radio, now)):
            folder = os.path.join(self.dir, 'idle')
            try:
                os.makedirs(folder, exist_ok=True)
                self.idle_jobs[radio] = self._launch(self.idle[radio], {'radio': radio}, folder,
                                                     f'{S.slug(radio)}.log')
                self.idle_next.pop(radio, None)
                self.log(f'{S._zulu(now)} idle {radio} started')
            except (OSError, ValueError, KeyError, IndexError, AttributeError) as e:
                self.idle_next[radio] = now + timedelta(seconds=IDLE_RETRY_S)
                self.log(f'idle {radio}: could not start: {e}')

    def _guard(self, step, rec):
        try:
            step()
        except Exception as e:                             # one recording's trouble never stops the station
            self.log(f'{rec.satellite} ({rec.chain}): unexpected error: {e!r}')
            for lst in (self.active, self.decoding):
                for entry in [x for x in lst if x[0] is rec]:
                    lst.remove(entry)
                    try:
                        entry[1].stop(STOP_GRACE_S)
                    except Exception:
                        pass

    def stop_all(self, now):
        """Stops every recording and decode under way (the runner is stopping)."""
        self.stopping = True
        for entry in list(self.active):
            self._guard(lambda e=entry: self._stop(e, now), entry[0])
        for entry in list(self.decoding):
            self._guard(lambda e=entry: self._decoded(e, now, 'the runner stopped'), entry[0])
        for radio in list(self.idle_jobs):
            self._guard_idle(radio, now)
