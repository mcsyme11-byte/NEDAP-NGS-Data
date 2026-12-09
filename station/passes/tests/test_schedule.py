# NEDAP Ground Station (NGS) · station/passes/tests/test_schedule.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of the schedule (the rules, the file, the settings) and of the runner (real commands, a simulated clock),
and one plan from a real orbit over the test position (the Royal Observatory, Greenwich; never the station's)."""
import json
import os
import sys
import tempfile
import time
import tomllib
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))

from ngs_passes import __main__ as M  # noqa: E402
from ngs_passes import elements, frames, runner  # noqa: E402
from ngs_passes import schedule as S  # noqa: E402
from ngs_passes.passes import Pass  # noqa: E402

T = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
PY = sys.executable
GREENWICH = frames.Station(51.4769, -0.0005, 46.0)
M24 = ('1 59051U 24039A   26167.62069696  .00000001  00000-0  19950-4 0  9993',
       '2 59051  98.7010 126.9258 0007253 162.5453 197.5976 14.22429458119188')


def pas(norad, name, rise_min, minutes, el):
    rise = T + timedelta(minutes=rise_min)
    return Pass(norad, name, rise, rise + timedelta(minutes=minutes / 2), rise + timedelta(minutes=minutes), el,
                10.0, 190.0)


def meteor(**kw):
    return S.Chain('meteor', 'radio2', {57166: 137.9e6, 59051: 137.9e6}, **kw)


class RulesTest(unittest.TestCase):
    def test_the_higher_pass_wins_the_other_is_shortened_or_dropped(self):
        c = meteor(margin_s=0, min_record_s=240)
        found = {57166: [pas(57166, 'N2-3', 0, 12, 30.0)],               # 12:00 to 12:12
                 59051: [pas(59051, 'N2-4', 8, 12, 70.0)]}               # 12:08 to 12:20, higher
        p = S.plan([c], S.candidates([c], [], found))
        self.assertEqual([(r.satellite, r.start, r.end) for r in p.recordings],
                         [('N2-3', T, T + timedelta(minutes=8)), ('N2-4', T + timedelta(minutes=8),
                                                                    T + timedelta(minutes=20))])
        self.assertIn('busy with N2-4', p.recordings[0].note)
        self.assertEqual(p.recordings[1].note, '')
        # with only 2 minutes left, the lower pass is dropped, the reason kept
        found[59051] = [pas(59051, 'N2-4', 2, 12, 70.0)]
        p = S.plan([c], S.candidates([c], [], found))
        self.assertEqual([r.satellite for r in p.recordings], ['N2-4'])
        self.assertEqual([(r.satellite, why) for r, why in p.dropped], [('N2-3', 'the radio is busy with N2-4 (meteor)')])

    def test_margin_minimum_elevation_and_other_radios(self):
        c = meteor(margin_s=30, min_elevation=20)
        iss = S.Chain('iss-aprs', 'radio3', {25544: 145.825e6})
        found = {57166: [pas(57166, 'N2-3', 0, 12, 15.0), pas(57166, 'N2-3', 100, 12, 45.0)],
                 25544: [pas(25544, 'ISS', 100, 10, 60.0)]}
        p = S.plan([c, iss], S.candidates([c, iss], [], found))
        got = [(r.satellite, r.radio, r.start, r.end) for r in p.recordings]
        self.assertEqual(got, [('N2-3', 'radio2', T + timedelta(minutes=100, seconds=-30),
                                T + timedelta(minutes=112, seconds=30)),          # 15° is under 20°: not recorded
                               ('ISS', 'radio3', T + timedelta(minutes=100, seconds=-30),
                                T + timedelta(minutes=110, seconds=30))])         # another radio: no conflict

    def test_events_and_priority(self):
        aprs = S.Chain('iss-aprs', 'radio3', {25544: 145.825e6}, margin_s=0)
        sstv = S.Chain('iss-sstv', 'radio3', {25544: 145.8e6}, margin_s=0, priority=1, events_only=True)
        found = {25544: [pas(25544, 'ISS', 0, 10, 20.0), pas(25544, 'ISS', 300, 10, 80.0)]}
        ev = S.Event('iss-sstv', T - timedelta(hours=1), T + timedelta(minutes=6), 145.8e6, 'PD120')
        p = S.plan([aprs, sstv], S.candidates([aprs, sstv], [ev], found))
        got = [(r.chain, r.start, r.end, r.frequency_hz, r.mode) for r in p.recordings]
        self.assertEqual(got, [
            ('iss-sstv', T, T + timedelta(minutes=6), 145.8e6, 'PD120'),          # cut to the event; it goes first
            ('iss-aprs', T + timedelta(minutes=6), T + timedelta(minutes=10), 145.825e6, ''),
            ('iss-aprs', T + timedelta(minutes=300), T + timedelta(minutes=310), 145.825e6, '')])  # no event: packet

    def test_the_longer_free_stretch_is_kept(self):
        """A short high pass in the middle of a long low one: the low one keeps its longer free stretch (after)."""
        c = meteor(margin_s=0, min_record_s=60)
        found = {57166: [pas(57166, 'N2-3', 0, 20, 30.0)], 59051: [pas(59051, 'N2-4', 4, 4, 80.0)]}
        p = S.plan([c], S.candidates([c], [], found))
        low = [r for r in p.recordings if r.satellite == 'N2-3'][0]
        self.assertEqual((low.start, low.end), (T + timedelta(minutes=8), T + timedelta(minutes=20)))

    def test_a_pass_after_another_on_the_same_radio_is_untouched(self):
        c = meteor(margin_s=60)
        found = {57166: [pas(57166, 'N2-3', 0, 10, 30.0)], 59051: [pas(59051, 'N2-4', 12, 10, 50.0)]}
        p = S.plan([c], S.candidates([c], [], found))
        self.assertEqual([(r.start, r.end) for r in p.recordings][0], (T - timedelta(minutes=1), T + timedelta(minutes=11)))
        self.assertEqual(p.recordings[1].start, T + timedelta(minutes=11))      # the margins meet: trimmed there
        self.assertEqual(p.dropped, [])


class FileAndSettingsTest(unittest.TestCase):
    def test_file_round_trip_and_no_position(self):
        c = meteor()
        p = S.plan([c], S.candidates([c], [], {57166: [pas(57166, 'N2-3', 0, 12, 30.0)]}))
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'sub', 'schedule.json')
            S.write(path, p, T)
            made, recs = S.read(path)
            with open(path) as f:
                text = f.read()
        self.assertEqual(made, T)
        self.assertEqual([(r.satellite, r.start, r.end, r.frequency_hz) for r in recs],
                         [(r.satellite, r.start, r.end, r.frequency_hz) for r in p.recordings])
        for word in ('lat', 'lon', 'azimuth', 'height'):
            self.assertNotIn(word, text)

    def test_settings(self):
        raw = tomllib.loads('''
[schedule]
file = "~/ngs/schedule.json"

[[schedule.chain]]
name = "meteor"
radio = "radio2"
frequencies = { 57166 = 137.9e6, 59051 = 137.9e6 }
min_elevation = 20
record = "rtl_fm -d {radio} -f {frequency_hz} -s 288000 {output}/pass.cu8"
decode = "python3 -m ngs_meteor {output}/pass.cu8 --start {start}"

[[schedule.chain]]
name = "iss-sstv"
radio = "radio3"
frequencies = { 25544 = 145.8e6 }
priority = 1
events_only = true

[[schedule.event]]
chain = "iss-sstv"
start = 2026-12-20T10:00:00Z
end = 2026-12-22T18:00:00Z
mode = "PD120"
''')
        chains, events = S.chains_from_settings(raw)
        self.assertEqual([c.name for c in chains], ['meteor', 'iss-sstv'])
        self.assertEqual(chains[0].frequencies, {57166: 137.9e6, 59051: 137.9e6})
        self.assertEqual((events[0].chain, events[0].start, events[0].mode), ('iss-sstv', T - timedelta(hours=2), 'PD120'))
        bad = [('record = "x {where}"', 'unknown placeholder'), ('record = "x {"', 'stray brace')]
        for line, _ in bad:
            r = tomllib.loads(f'[[schedule.chain]]\nname = "a"\nradio = "r"\nfrequencies = {{ 1 = 1e6 }}\n{line}\n')
            with self.assertRaises(ValueError):
                S.chains_from_settings(r)
        two = tomllib.loads('[[schedule.chain]]\nname = "a"\nradio = "r"\nfrequencies = { 1 = 1e6 }\n' * 2)
        with self.assertRaises(ValueError):
            S.chains_from_settings(two)
        orphan = tomllib.loads('[[schedule.event]]\nchain = "b"\nstart = 2026-12-20T10:00:00Z\n'
                               'end = 2026-12-20T11:00:00Z\n')
        with self.assertRaises(ValueError):
            S.chains_from_settings(orphan)
        with self.assertRaises(ValueError):
            S.Chain('a', 'r', {})
        with self.assertRaises(ValueError):                 # rtl_sdr -d would read it as a device number
            S.Chain('a', '00000002', {1: 1e6})


def chain_writing(folder_word='{output}', record_extra='', min_record_s=60, decode=True):
    rec = (f'{PY} -c "import sys,time; open(sys.argv[1]+\'/rec.txt\',\'w\').write(\' \'.join(sys.argv[2:])); '
           f'time.sleep(60)" {folder_word} {{frequency_hz}} {{seconds}} {{satellite}} {{mode}}{record_extra}')
    dec = f'{PY} -c "import sys; open(sys.argv[1]+\'/decoded.txt\',\'w\').write(\'ok\')" {{output}}' if decode else ''
    return S.Chain('meteor', 'radio2', {57166: 137.9e6}, margin_s=0, min_record_s=min_record_s, record=rec, decode=dec)


def rec_for(c, start, minutes=10, name='Meteor M2-3 (test)'):
    return S.Recording(c.name, c.radio, 57166, name, start, start + timedelta(minutes=minutes), start,
                       start + timedelta(minutes=minutes), 40.0, 137.9e6, 'x')


def wait_for(path, seconds=20):
    t = time.time()
    while not os.path.exists(path) and time.time() - t < seconds:
        time.sleep(0.05)
    return os.path.exists(path)


class RunnerTest(unittest.TestCase):
    def test_records_stops_and_decodes(self):
        c = chain_writing()
        with tempfile.TemporaryDirectory() as d:
            logs = []
            r = runner.Runner([c], d, log=logs.append)
            rec = rec_for(c, T)
            r.load([rec])
            self.assertEqual(r.tick(T - timedelta(minutes=1)), T)            # nothing yet; next due at T
            self.assertEqual(r.tick(T), rec.end)                              # started; due again at its end
            folder = os.path.join(d, 'meteor', '20261220T120000Z-meteor-m2-3-test')
            self.assertTrue(wait_for(os.path.join(folder, 'rec.txt')))
            with open(os.path.join(folder, 'rec.txt')) as f:
                self.assertEqual(f.read(), '137900000 600 meteor-m2-3-test x')   # placeholders filled in
            self.assertEqual(r.tick(rec.end), rec.end + timedelta(hours=1))     # stopped; due: the decode's limit
            self.assertTrue(wait_for(os.path.join(folder, 'decoded.txt')))
            for _ in range(200):
                r.tick(rec.end + timedelta(seconds=1))
                if not r.decoding:
                    break
                time.sleep(0.05)
            with open(os.path.join(folder, 'recording.json')) as f:
                info = json.load(f)
            self.assertNotEqual(info['record_exit'], 0)                         # stopped by SIGTERM
            self.assertEqual((info['decode_exit'], info['scheduled']['satellite']), (0, 'Meteor M2-3 (test)'))
            r.load([rec])                                                     # a new schedule: not started twice
            self.assertEqual(r.pending, [])

    def test_restart_mid_pass_and_too_late(self):
        c = chain_writing(min_record_s=120, decode=False)
        with tempfile.TemporaryDirectory() as d:
            r = runner.Runner([c], d, log=lambda m: None)
            a, b = rec_for(c, T, 10), rec_for(c, T + timedelta(minutes=30), 10, 'Late one')
            r.load([a, b])
            r.tick(T + timedelta(minutes=7))                                  # 3 minutes left: started
            self.assertEqual(len(r.active), 1)
            arg = os.path.join(d, 'meteor', '20261220T120000Z-meteor-m2-3-test', 'rec.txt')
            self.assertTrue(wait_for(arg))
            with open(arg) as f:
                self.assertEqual(f.read().split()[1], '180')                  # {seconds}: what is left
            r.tick(a.end)
            r.tick(b.end - timedelta(minutes=1))                              # 1 minute left: skipped
            self.assertEqual((len(r.active), r.pending), (0, []))

    def test_command_that_cannot_start_and_one_that_ignores_sigterm(self):
        broken = S.Chain('meteor', 'radio2', {57166: 1e8}, margin_s=0, min_record_s=0,
                         record='/nonexistent/program {output}')
        with tempfile.TemporaryDirectory() as d:
            r = runner.Runner([broken], d, log=lambda m: None)
            r.load([rec_for(broken, T)])
            r.tick(T)                                                         # no crash; the error kept
            with open(os.path.join(d, 'meteor', '20261220T120000Z-meteor-m2-3-test', 'recording.json')) as f:
                self.assertIn('could not start', json.load(f)['error'])
        stubborn = S.Chain('meteor', 'radio2', {57166: 1e8}, margin_s=0, min_record_s=0,
                           record=f'{PY} -c "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); '
                                  f'open(\'{{output}}/up\',\'w\').close(); time.sleep(60)"')
        saved = runner.STOP_GRACE_S
        runner.STOP_GRACE_S = 0.5
        try:
            with tempfile.TemporaryDirectory() as d:
                r = runner.Runner([stubborn], d, log=lambda m: None)
                rec = rec_for(stubborn, T)
                r.load([rec])
                r.tick(T)
                folder = os.path.join(d, 'meteor', '20261220T120000Z-meteor-m2-3-test')
                self.assertTrue(wait_for(os.path.join(folder, 'up')))
                t = time.time()
                r.tick(rec.end)
                self.assertLess(time.time() - t, 10)
                with open(os.path.join(folder, 'recording.json')) as f:
                    self.assertTrue(json.load(f).get('killed'))
        finally:
            runner.STOP_GRACE_S = saved

    def test_a_folder_name_stays_one_word(self):
        self.assertEqual(runner.command('rec -o {output}/a.wav -f {frequency_hz}',
                                        {'output': '/tmp/x y', 'frequency_hz': '1'}),
                         ['rec', '-o', '/tmp/x y/a.wav', '-f', '1'])


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:                                                   # a zombie (ended, not yet collected) counts as gone
        with open(f'/proc/{pid}/stat') as f:
            return f.read().split(')')[-1].split()[0] != 'Z'
    except OSError:
        return False


class ReviewTest(unittest.TestCase):
    """The cases found by the independent review of Dec 8, 2026."""

    def test_a_deleted_folder_or_full_disk_does_not_stop_the_runner(self):
        import shutil
        c = chain_writing()
        with tempfile.TemporaryDirectory() as d:
            inbox = os.path.join(d, 'inbox')
            r = runner.Runner([c], os.path.join(d, 'rec'), log=lambda m: None, inbox=inbox)
            rec = rec_for(c, T)
            later = rec_for(c, T + timedelta(minutes=30), name='Next one')
            r.load([rec, later])
            r.tick(T)
            shutil.rmtree(os.path.join(d, 'rec'))                   # the folder gone mid-pass
            r.tick(rec.end)                                         # no exception
            self.assertEqual(r.active, [])
            self.assertEqual(len(os.listdir(os.path.join(inbox, 'failed'))), 1)   # reported as a failed pass
            r.tick(later.start)                                     # the next pass still goes ahead
            self.assertEqual(len(r.active), 1)
            r.stop_all(later.start + timedelta(minutes=1))

    def test_a_child_left_by_the_record_command_is_stopped(self):
        c = S.Chain('meteor', 'radio2', {57166: 1e8}, margin_s=0, min_record_s=0,
                    record="sh -c 'sleep 300 & echo $! > {output}/child; exit 0'")
        with tempfile.TemporaryDirectory() as d:
            r = runner.Runner([c], d, log=lambda m: None)
            rec = rec_for(c, T)
            r.load([rec])
            r.tick(T)
            path = os.path.join(d, 'meteor', '20261220T120000Z-meteor-m2-3-test', 'child')
            self.assertTrue(wait_for(path))
            time.sleep(0.2)
            with open(path) as f:
                child = int(f.read())
            self.assertTrue(alive(child))
            r.tick(T + timedelta(minutes=1))                        # the command has ended: stopped, group and all
            for _ in range(100):
                if not alive(child):
                    break
                time.sleep(0.05)
            self.assertFalse(alive(child))

    def test_times_are_utc(self):
        raw = tomllib.loads('[[schedule.chain]]\nname = "s"\nradio = "r"\nfrequencies = { 25544 = 145.8e6 }\n'
                            'events_only = true\n[[schedule.event]]\nchain = "s"\nstart = 2026-12-20T05:05:00-07:00\n'
                            'end = 2026-12-20T06:00:00-07:00\n')
        _, events = S.chains_from_settings(raw)
        self.assertEqual(events[0].start, datetime(2026, 12, 20, 12, 5, tzinfo=timezone.utc))
        self.assertEqual(events[0].start.utcoffset(), timedelta(0))
        c = chain_writing()
        r = runner.Runner([c], '/tmp', log=lambda m: None)
        local = rec_for(c, datetime(2026, 12, 20, 5, 5, tzinfo=timezone(timedelta(hours=-7))))
        self.assertEqual(r._values(local, '/x', 60)['start'], '20261220T120500Z')

    def test_a_process_that_will_not_die_is_left_behind_not_waited_for(self):
        class Stuck:
            pid = None
            def poll(self):
                return None
            def send_signal(self, sig):
                pass
        saved = runner.STOP_GRACE_S, runner.KILL_WAIT_S
        runner.STOP_GRACE_S, runner.KILL_WAIT_S = 0.2, 0.2
        try:
            c = S.Chain('meteor', 'radio2', {57166: 1e8}, margin_s=0, min_record_s=0, record='x {output}')
            with tempfile.TemporaryDirectory() as d:
                r = runner.Runner([c], d, popen=lambda *a, **k: Stuck(), log=lambda m: None)
                rec = rec_for(c, T)
                r.load([rec])
                r.tick(T)
                t = time.time()
                r.tick(rec.end)
                self.assertLess(time.time() - t, 3)
                self.assertEqual((len(r.active), len(r.stuck)), (0, 1))
        finally:
            runner.STOP_GRACE_S, runner.KILL_WAIT_S = saved

    def test_placeholders_are_plain_names_only(self):
        for bad in ('x {mode[0]}', 'x {output.foo}', 'x {seconds!r}', 'x {norad:>8}', "x 'unclosed {output}",
                    'x {', 'x {where}'):
            with self.assertRaises(ValueError, msg=bad):
                S.check_command(bad, 'test')
        S.check_command("sh -c 'rtl_fm -f {frequency_hz} > {output}/a.wav'", 'test')

    def test_both_parts_of_a_pass_split_by_two_events_are_recorded(self):
        sstv = S.Chain('iss-sstv', 'radio3', {25544: 145.8e6}, margin_s=0, min_record_s=60, events_only=True,
                       record=chain_writing().record)
        found = {25544: [pas(25544, 'ISS', 0, 10, 50.0)]}
        evs = [S.Event('iss-sstv', T - timedelta(hours=1), T + timedelta(minutes=3)),
               S.Event('iss-sstv', T + timedelta(minutes=5), T + timedelta(hours=1))]
        p = S.plan([sstv], S.candidates([sstv], evs, found))
        self.assertEqual([(x.start, x.end) for x in p.recordings],
                         [(T, T + timedelta(minutes=3)), (T + timedelta(minutes=5), T + timedelta(minutes=10))])
        with tempfile.TemporaryDirectory() as d:
            r = runner.Runner([sstv], d, log=lambda m: None)
            r.load(p.recordings)
            r.tick(T)
            p2 = S.plan([sstv], S.candidates([sstv], evs, found))          # the hourly plan, after the first began
            r.load(p2.recordings)
            self.assertEqual([x.start for x in r.pending], [T + timedelta(minutes=5)])
            r.stop_all(T + timedelta(minutes=1))

    def test_the_stretch_holding_more_of_the_pass_wins_over_a_longer_one(self):
        """A low pass with long margins between two higher ones: the free stretch with more of the pass itself is
        kept, not the longer one made mostly of margin."""
        high = S.Chain('a', 'radio2', {59051: 1e8}, margin_s=0, min_record_s=0, priority=1)
        low = S.Chain('b', 'radio2', {57166: 1e8}, margin_s=300, min_record_s=60)
        found = {59051: [pas(59051, 'Before', -10, 8, 60.0), pas(59051, 'Inside', 5.5, 1.5, 60.0)],
                 57166: [pas(57166, 'Low', 0, 10, 30.0)]}       # free: 11:58-12:05:30 (5.5 min of the pass), 12:07-12:15 (3)
        p = S.plan([high, low], S.candidates([high, low], [], found))
        got = [(x.start, x.end) for x in p.recordings if x.satellite == 'Low']
        self.assertEqual(got, [(T - timedelta(minutes=2), T + timedelta(minutes=5, seconds=30))])

    def test_an_unexpected_error_in_one_recording_does_not_stop_the_runner(self):
        c = chain_writing(decode=False)
        calls = []

        def popen(*a, **k):
            calls.append(1)
            raise RuntimeError('something nobody expected')
        with tempfile.TemporaryDirectory() as d:
            logs = []
            r = runner.Runner([c], d, popen=popen, log=logs.append)
            r.load([rec_for(c, T), rec_for(c, T + timedelta(minutes=20), name='Next')])
            r.tick(T)                                                   # no exception
            r.tick(T + timedelta(minutes=20))
            self.assertEqual(len(calls), 2)                             # the next one was still tried
            self.assertTrue(any('unexpected error' in m for m in logs))

    def test_no_recording_made_only_of_the_margin(self):
        high = S.Chain('a', 'radio2', {59051: 1e8}, margin_s=0, priority=1)
        low = S.Chain('b', 'radio2', {57166: 1e8}, margin_s=300, min_record_s=60)
        found = {59051: [pas(59051, 'High', 0, 10, 80.0)], 57166: [pas(57166, 'Low', 0, 10, 30.0)]}
        p = S.plan([high, low], S.candidates([high, low], [], found))
        self.assertEqual([x.satellite for x in p.recordings], ['High'])           # Low would be only its margins
        self.assertEqual([x[0].satellite for x in p.dropped], ['Low'])

    def test_a_pass_whose_predicted_times_moved_is_not_recorded_again(self):
        c = chain_writing(decode=False)
        with tempfile.TemporaryDirectory() as d:
            r = runner.Runner([c], d, log=lambda m: None)
            rec = rec_for(c, T)
            r.load([rec])
            r.tick(T)
            r.stop_all(T + timedelta(minutes=2))                    # it ended early
            r.stopping = False
            moved = rec_for(c, T + timedelta(seconds=1))              # the next plan: the rise a second later
            r.load([moved])
            self.assertEqual(r.pending, [])

    def test_a_decode_that_never_ends_is_stopped_and_reported(self):
        c = S.Chain('meteor', 'radio2', {57166: 1e8}, margin_s=0, min_record_s=0, decode_timeout_s=60,
                    record=f'{PY} -c "import time; time.sleep(60)"', decode=f'{PY} -c "import time; time.sleep(600)"')
        saved = runner.STOP_GRACE_S
        runner.STOP_GRACE_S = 0.5
        try:
            with tempfile.TemporaryDirectory() as d:
                inbox = os.path.join(d, 'inbox')
                r = runner.Runner([c], os.path.join(d, 'rec'), log=lambda m: None, inbox=inbox)
                rec = rec_for(c, T)
                r.load([rec])
                r.tick(T)
                r.tick(rec.end)
                self.assertEqual(len(r.decoding), 1)
                r.tick(rec.end + timedelta(seconds=61))
                self.assertEqual(r.decoding, [])
                with open(os.path.join(inbox, 'failed', os.listdir(os.path.join(inbox, 'failed'))[0])) as f:
                    self.assertEqual(json.load(f), {'time': '2026-12-20T12:00:00Z'})
        finally:
            runner.STOP_GRACE_S = saved

    def test_nothing_decoded_is_a_failed_pass(self):
        c = S.Chain('meteor', 'radio2', {57166: 1e8}, margin_s=0, min_record_s=0,
                    record=f'{PY} -c "import time; time.sleep(60)"', decode=f'{PY} -c "raise SystemExit(3)"')
        with tempfile.TemporaryDirectory() as d:
            inbox = os.path.join(d, 'inbox')
            logs = []
            r = runner.Runner([c], os.path.join(d, 'rec'), log=logs.append, inbox=inbox)
            rec = rec_for(c, T)
            r.load([rec])
            r.tick(T)
            r.tick(rec.end)
            for _ in range(200):
                r.tick(rec.end + timedelta(seconds=5))
                if not r.decoding:
                    break
                time.sleep(0.05)
            self.assertEqual(len(os.listdir(os.path.join(inbox, 'failed'))), 1)
            self.assertTrue(any('nothing decoded' in m for m in logs))


class IdleTest(unittest.TestCase):
    """Continuous listening on a radio while it is free (radio 3's ISS packet listening)."""

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.saved = runner.STOP_GRACE_S
        runner.STOP_GRACE_S = 2.0
        self.idle = (f'{PY} -c "import os,sys,time; open(sys.argv[1]+\'/idle-\'+str(os.getpid()),\'w\').close(); '
                     f'time.sleep(120)" {self.d}')
        self.c = S.Chain('iss-sstv', 'radio3', {25544: 145.8e6}, margin_s=0, min_record_s=0,
                         record=f'{PY} -c "import time; time.sleep(120)"')

    def tearDown(self):
        import shutil
        runner.STOP_GRACE_S = self.saved
        shutil.rmtree(self.d, ignore_errors=True)

    def test_idle_gives_way_to_a_recording_and_comes_back(self):
        r = runner.Runner([self.c], os.path.join(self.d, 'rec'), log=lambda m: None,
                          idle={'radio3': self.idle, 'radio9': self.idle})
        rec = rec_for(self.c, T)
        rec.radio = 'radio3'
        r.load([rec])
        due = r.tick(T - timedelta(minutes=5))                     # both radios free: both listen
        self.assertEqual(sorted(r.idle_jobs), ['radio3', 'radio9'])
        self.assertEqual(due, T - timedelta(seconds=runner.IDLE_LEAD_S))   # it wakes in time to free radio 3
        first3 = r.idle_jobs['radio3']
        r.tick(due)                                                # radio 3 freed ahead of its recording
        self.assertEqual(sorted(r.idle_jobs), ['radio9'])          # radio 9 untouched
        self.assertFalse(first3.alive())
        r.tick(T)
        self.assertEqual(len(r.active), 1)
        self.assertNotIn('radio3', r.idle_jobs)                    # not during the recording
        r.tick(T + timedelta(minutes=5))
        self.assertNotIn('radio3', r.idle_jobs)
        r.tick(rec.end)                                            # the recording over: listening again
        self.assertEqual(sorted(r.idle_jobs), ['radio3', 'radio9'])
        self.assertIsNot(r.idle_jobs['radio3'], first3)
        r.stop_all(rec.end + timedelta(minutes=1))                 # everything stops
        self.assertEqual(r.idle_jobs, {})

    def test_a_recording_already_due_frees_the_radio_first(self):
        logs = []
        r = runner.Runner([self.c], os.path.join(self.d, 'rec'), log=logs.append, idle={'radio3': self.idle})
        r.tick(T - timedelta(hours=1))
        job = r.idle_jobs['radio3']
        rec = rec_for(self.c, T)
        rec.radio = 'radio3'
        r.load([rec])                                              # a new plan, its recording due at once
        r.tick(T)
        self.assertFalse(job.alive())
        self.assertEqual(len(r.active), 1)
        stopped = [i for i, m in enumerate(logs) if 'idle radio3 stopped' in m]
        started = [i for i, m in enumerate(logs) if 'recording Meteor' in m]
        self.assertTrue(stopped and started and stopped[0] < started[0], logs)   # the radio freed first
        r.stop_all(T + timedelta(minutes=1))

    def test_idle_that_ends_is_started_again_later(self):
        r = runner.Runner([self.c], os.path.join(self.d, 'rec'), log=lambda m: None,
                          idle={'radio3': f'{PY} -c "raise SystemExit(1)"'})
        r.tick(T)
        job = r.idle_jobs['radio3']
        job.proc.wait(timeout=30)
        r.tick(T + timedelta(seconds=1))                           # it ended: a pause first
        self.assertNotIn('radio3', r.idle_jobs)
        self.assertEqual(r.idle_next['radio3'], T + timedelta(seconds=1 + runner.IDLE_RETRY_S))
        r.tick(T + timedelta(seconds=1 + runner.IDLE_RETRY_S))
        self.assertIn('radio3', r.idle_jobs)
        r.stop_all(T + timedelta(minutes=5))

    def test_settings(self):
        raw = tomllib.loads('[schedule.idle]\nradio3 = "rtl_sdr -d {radio} -"\n')
        self.assertEqual(S.idle_from_settings(raw, [self.c]), {'radio3': 'rtl_sdr -d {radio} -'})
        for bad in ('radio3 = "x {where}"', 'radio3 = "rtl_fm -f {frequency_hz}"',   # {radio} is the only one
                    '"radio 3" = "x {radio}"'):                                       # no chain uses that radio
            with self.assertRaises(ValueError, msg=bad):
                S.idle_from_settings(tomllib.loads(f'[schedule.idle]\n{bad}\n'), [self.c])

    def test_an_idle_command_that_will_not_stop_holds_the_radio(self):
        class Stuck:
            pid = None

            def poll(self):
                return None

            def send_signal(self, sig):
                pass
        saved = runner.STOP_GRACE_S, runner.KILL_WAIT_S
        runner.STOP_GRACE_S, runner.KILL_WAIT_S = 0.1, 0.1
        launched = []

        def popen(argv, **k):
            launched.append(argv[0])
            return Stuck()
        try:
            inbox = os.path.join(self.d, 'inbox')
            r = runner.Runner([self.c], os.path.join(self.d, 'rec'), popen=popen, log=lambda m: None,
                              idle={'radio3': 'listen {radio}'}, inbox=inbox)
            rec = rec_for(self.c, T)
            rec.radio = 'radio3'
            r.tick(T - timedelta(hours=1))
            r.load([rec])
            r.tick(T)                                              # idle will not stop: the recording is not started
            self.assertEqual((r.active, launched), ([], ['listen']))
            self.assertEqual(len(os.listdir(os.path.join(inbox, 'failed'))), 1)
            r.tick(rec.end)                                        # and no second idle beside it
            self.assertEqual(launched, ['listen'])
        finally:
            runner.STOP_GRACE_S, runner.KILL_WAIT_S = saved


class RealOrbitTest(unittest.TestCase):
    def test_plan_from_real_elements(self):
        """A day of Meteor-M N2-4 passes over Greenwich, from the elements the pass tests use."""
        class Cache:
            def load(self, norad):
                return elements.parse_tle(*M24, name='METEOR-M2 4') if norad == 59051 else None
        raw = tomllib.loads('''
[[schedule.chain]]
name = "meteor"
radio = "radio2"
frequencies = { 59051 = 137.9e6 }
min_elevation = 20
''')
        now = datetime(2026, 6, 17, 0, 0, tzinfo=timezone.utc)
        notes = []
        chains, p = M.make_plan(raw, Cache(), GREENWICH, now, 24, warn=notes.append)
        self.assertEqual(notes, [])
        self.assertGreaterEqual(len(p.recordings), 2)                         # a polar orbit: a few passes a day
        for r in p.recordings:
            self.assertGreaterEqual(r.max_elevation, 20)
            self.assertGreater(r.end, r.start)
            self.assertEqual(r.satellite, 'METEOR-M2 4')
        for a, b in zip(p.recordings, p.recordings[1:]):
            self.assertLessEqual(a.end, b.start)                              # one radio: never two at once


if __name__ == '__main__':
    unittest.main()
