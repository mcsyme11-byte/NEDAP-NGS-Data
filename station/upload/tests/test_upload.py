# NEDAP Ground Station (NGS) · station/upload/tests/test_upload.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of the NGS upload, with made-up products and a local repository standing in for GitHub.

Run from station/upload:  python3 -m unittest discover -s tests -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from PIL import Image, PngImagePlugin  # noqa: E402

from ngs_upload import catalog as cl  # noqa: E402
from ngs_upload import run as rn  # noqa: E402
from ngs_upload.config import Config, REPO_ROOT  # noqa: E402

T0 = datetime(2026, 12, 20, 17, 45, tzinfo=timezone.utc)


def git(*args, cwd=None):
    return subprocess.run(['git'] + list(args), cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def jpeg_with_gps(path, size=(3000, 3000), colour=(20, 60, 120)):
    im = Image.new('RGB', size, colour)
    exif = Image.Exif()
    exif[0x010F] = 'Camera maker'                      # Make
    exif[0x8825] = {1: 'N', 2: (51.0, 5.0, 0.0), 3: 'W', 4: (115.0, 20.0, 0.0)}   # GPS IFD
    im.save(path, 'JPEG', exif=exif, quality=90)


def png_with_text(path, size=(800, 600)):
    im = Image.new('RGBA', size, (200, 100, 50, 128))
    info = PngImagePlugin.PngInfo()
    info.add_text('Comment', 'station position here')
    im.save(path, 'PNG', pnginfo=info)


def read(path):
    with open(path) as f:
        return json.load(f)


def read_text(path):
    with open(path) as f:
        return f.read()


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(obj, f)
    os.replace(tmp, path)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='ngs-test-')
        self.inbox = os.path.join(self.tmp, 'inbox')
        self.remote = os.path.join(self.tmp, 'remote.git')
        git('init', '-q', '--bare', '-b', 'main', self.remote)
        seed = os.path.join(self.tmp, 'seed')
        git('init', '-q', '-b', 'main', seed)
        with open(os.path.join(seed, 'README.md'), 'w') as f:
            f.write('main branch\n')
        git('add', '.', cwd=seed)
        git('-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q', '-m', 'main', cwd=seed)
        git('push', '-q', self.remote, 'main', cwd=seed)
        self.main_head = git('rev-parse', 'main', cwd=self.remote)
        self.cfg = Config(inbox=self.inbox, state=os.path.join(self.tmp, 'state'), remote=self.remote,
                          repo_root=REPO_ROOT)
        os.makedirs(self.inbox)
        self.out = []
        p = mock.patch.object(rn, 'log', side_effect=lambda m: self.out.append(m))
        p.start()
        self.addCleanup(p.stop)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def goes(self, t, name='fd', product='full-disk-fc'):
        d = os.path.join(self.inbox, 'goes')
        os.makedirs(d, exist_ok=True)
        jpeg_with_gps(os.path.join(d, name + '.jpg'))
        write_json(os.path.join(d, name + '.json'),
                   {'image': name + '.jpg', 'time': t.strftime('%Y-%m-%dT%H:%M:%SZ'), 'product': product,
                    'satellite': 'GOES-18', 'lat': 51.1})

    def meteor(self, start, folder='pass1', sat='Meteor-M N2-4'):
        d = os.path.join(self.inbox, 'meteor', folder)
        os.makedirs(d, exist_ok=True)
        png_with_text(os.path.join(d, 'rgb.png'), (1568, 3200))
        jpeg_with_gps(os.path.join(d, 'ir.jpg'), (1568, 3200))
        write_json(os.path.join(d, 'pass.json'), {'start': start.strftime('%Y-%m-%dT%H:%M:%SZ'), 'satellite': sat,
                                                  'products': {'rgb-221': 'rgb.png', 'IR 4': 'ir.jpg'},
                                                  'aos': 'x', 'los': 'y'})

    def sstv(self, day, name):
        d = os.path.join(self.inbox, 'iss', 'sstv')
        os.makedirs(d, exist_ok=True)
        png_with_text(os.path.join(d, name + '.png'), (640, 496))
        write_json(os.path.join(d, name + '.json'), {'image': name + '.png', 'date': day, 'event': 'ARISS SSTV'})

    def published(self):
        with open(os.path.join(self.cfg.site, 'index.json')) as f:
            return json.load(f)

    def data_commit(self):
        return git('rev-parse', 'data', cwd=self.remote)

    def check(self):
        return rn.checker(self.cfg)(self.cfg.site)


class TestPrepareAndIndex(Base):
    def test_goes_meteor_sstv_aprs(self):
        self.goes(T0 - timedelta(minutes=15))
        self.meteor(T0 - timedelta(hours=1, minutes=3, seconds=10))
        self.sstv('2026-12-18', 'a')
        self.sstv('2026-12-18', 'b')
        write_json(os.path.join(self.inbox, 'iss', 'aprs', '2026-12-14.json'), {'date': '2026-12-14', 'packets': 5})
        write_json(os.path.join(self.inbox, 'iss', 'aprs', '2026-12-16.json'), {'date': '2026-12-16', 'packets': 7})
        self.assertEqual(rn.run(self.cfg, now=T0), 0)
        self.assertEqual(self.check(), [])
        idx = self.published()
        g = idx['goes']['pictures'][0]
        self.assertEqual(g['file'], 'goes/20261220T1730Z-full-disk-fc.jpg')
        self.assertEqual(g['time'], '2026-12-20T17:30:00Z')
        self.assertLessEqual(max(g['width'], g['height']), self.cfg.goes_max_px)
        p = idx['meteor']['passes'][0]
        self.assertEqual(p['hour'], '2026-12-20T16')
        self.assertEqual(sorted(x['file'] for x in p['pictures']),
                         ['meteor/20261220T16Z-m2-4-ir-4.jpg', 'meteor/20261220T16Z-m2-4-rgb-221.jpg'])
        self.assertEqual(sorted(s['file'] for s in idx['iss']['sstv']),
                         ['iss/sstv/20261218-ariss-1.jpg', 'iss/sstv/20261218-ariss-2.jpg'])
        self.assertEqual(idx['iss']['aprs_weeks'], [{'week_start': '2026-12-14', 'packets': 12}])
        text = json.dumps(idx)
        for word in ('lat', 'aos', 'los', '16:42', 'key', 'source'):
            self.assertNotIn(f'"{word}"' if word in ('lat', 'aos', 'los', 'key', 'source') else word, text)
        # the published data branch: one commit, no parent, the workflow file included, main untouched
        c = self.data_commit()
        self.assertEqual(git('rev-list', '--count', c, cwd=self.remote), '1')
        files = git('ls-tree', '-r', '--name-only', c, cwd=self.remote).splitlines()
        self.assertIn('.github/workflows/check.yml', files)
        self.assertIn('index.json', files)
        self.assertEqual(git('rev-parse', 'main', cwd=self.remote), self.main_head)

    def test_pictures_have_no_metadata(self):
        self.goes(T0)
        self.meteor(T0)
        rn.run(self.cfg, now=T0)
        for root, _d, names in os.walk(self.cfg.site):
            for n in names:
                if n.endswith('.jpg'):
                    with Image.open(os.path.join(root, n)) as im:
                        self.assertEqual(len(im.getexif()), 0, n)
                        self.assertNotIn('icc_profile', im.info, n)
                        self.assertNotIn('comment', im.info, n)

    def test_bad_description_is_skipped_and_the_rest_published(self):
        self.goes(T0)
        write_json(os.path.join(self.inbox, 'goes', 'bad.json'), {'image': 'nope.jpg', 'time': '2026-12-20 17:00'})
        d = os.path.join(self.inbox, 'iss', 'sstv')
        os.makedirs(d)
        with open(os.path.join(d, 'broken.png'), 'wb') as f:
            f.write(b'not a picture')
        write_json(os.path.join(d, 'broken.json'), {'image': 'broken.png', 'date': '2026-12-19'})
        self.assertEqual(rn.run(self.cfg, now=T0), 0)
        self.assertEqual(len(self.published()['goes']['pictures']), 1)
        self.assertEqual(self.published()['iss']['sstv'], [])
        self.assertTrue(any('Skipped goes/bad.json' in m for m in self.out))
        self.assertTrue(any('Skipped iss/sstv/broken.json' in m for m in self.out))
        # skipped items are not read again until they change
        self.out.clear()
        rn.run(self.cfg, now=T0 + timedelta(minutes=5))
        self.assertFalse(any('Skipped' in m for m in self.out))

    def test_paths_cannot_leave_the_inbox(self):
        write_json(os.path.join(self.inbox, 'goes', 'x.json'), {'image': '../../etc/passwd', 'time': '2026-12-20T17:00:00Z'})
        rn.run(self.cfg, now=T0)
        self.assertTrue(any('plain file name' in m for m in self.out))

    def test_empty_station(self):
        self.assertEqual(rn.run(self.cfg, now=T0), 0)
        idx = self.published()
        self.assertIsNone(idx['updated'])
        self.assertEqual(idx['goes']['pictures'], [])
        self.assertEqual(self.check(), [])


class TestWindow(Base):
    def test_goes_meteor_sstv_window(self):
        # GOES: 3 in the last day, 2 on each of 3 older days, 1 older than 7 days
        for h in (1, 5, 20):
            self.goes(T0 - timedelta(hours=h), name=f'r{h}')
        for d in (2, 3, 4):
            for h in (2, 8):
                self.goes(T0 - timedelta(days=d, hours=h), name=f'o{d}{h}')
        self.goes(T0 - timedelta(days=9), name='old')
        self.meteor(T0 - timedelta(days=8), folder='oldpass')
        self.meteor(T0 - timedelta(days=2), folder='newpass')
        self.sstv('2026-12-01', 'lastevent')                      # older than 7 days but the last event
        rn.run(self.cfg, now=T0)
        idx = self.published()
        times = [g['time'] for g in idx['goes']['pictures']]
        self.assertEqual(len(times), 3 + 3)
        self.assertNotIn((T0 - timedelta(days=9)).strftime('%Y-%m-%d'), ' '.join(times))
        days = [t[:10] for t in times[3:]]
        self.assertEqual(len(days), len(set(days)))               # one per older day
        self.assertEqual(len(idx['meteor']['passes']), 1)
        self.assertEqual([s['date'] for s in idx['iss']['sstv']], ['2026-12-01'])
        # a newer event retires the old one once it is past 7 days
        self.sstv('2026-12-19', 'newevent')
        rn.run(self.cfg, now=T0 + timedelta(minutes=5))
        self.assertEqual([s['date'] for s in self.published()['iss']['sstv']], ['2026-12-19'])
        self.assertFalse(os.path.exists(os.path.join(self.cfg.site, 'iss/sstv/20261201-ariss-1.jpg')))
        self.assertEqual(self.check(), [])

    def test_goes_keeps_a_daily_picture_of_each_product(self):
        """Days 2 to 7 keep the latest picture of each day for each product, not one for all products together
        (docs/RETENTION.md, "The window"; the Data & Publishing handoff of Dec 8, 2026)."""
        products = ('full-disk-fc', 'full-disk-ch02', 'full-disk-ch13')
        for d in (2, 3):
            for h in (2, 8):
                for p in products:
                    self.goes(T0 - timedelta(days=d, hours=h), name=f'{p}-{d}{h}', product=p)
        rn.run(self.cfg, now=T0, push=False)
        kept = sorted((g['product'], g['time']) for g in self.published()['goes']['pictures'])
        want = sorted((p, (T0 - timedelta(days=d, hours=2)).strftime('%Y-%m-%dT%H:%M:00Z'))
                      for d in (2, 3) for p in products)
        self.assertEqual(kept, want)                                   # each product's latest on each day
        self.assertEqual(self.check(), [])

    def test_size_limit_removes_oldest_first(self):
        for h in range(6):
            self.goes(T0 - timedelta(hours=h), name=f'g{h}')
        rn.run(self.cfg, now=T0, push=False)
        sizes = sorted(g['bytes'] for g in self.published()['goes']['pictures'])
        self.cfg.max_total_bytes = 64 * 1024 + sum(sizes[:3]) + 10
        os.utime(os.path.join(self.inbox, 'goes', 'g0.json'))         # nothing new; prune runs anyway
        rn.run(self.cfg, now=T0 + timedelta(minutes=1), push=False)
        left = self.published()['goes']['pictures']
        self.assertLessEqual(len(left), 3)
        self.assertEqual(left[0]['time'], '2026-12-20T17:45:00Z')    # the newest stays

    def test_aprs_keeps_eight_weeks(self):
        for w in range(10):
            day = (T0.date() - timedelta(weeks=w)).isoformat()
            write_json(os.path.join(self.inbox, 'iss', 'aprs', f'{day}.json'), {'date': day, 'packets': 1})
        rn.run(self.cfg, now=T0, push=False)
        self.assertEqual(len(self.published()['iss']['aprs_weeks']), 8)


class TestPublishing(Base):
    def test_offline_then_back(self):
        self.goes(T0)
        good = self.cfg.remote
        self.cfg.remote = os.path.join(self.tmp, 'nowhere.git')
        self.assertEqual(rn.run(self.cfg, now=T0), 2)
        ob = read(self.cfg.outbox)
        self.assertTrue(ob['pending'])
        self.assertEqual(ob['next_try'], '2026-12-20T17:47:00Z')
        self.assertEqual(rn.run(self.cfg, now=T0 + timedelta(minutes=1)), 2)    # still waiting
        self.assertTrue(any('waits until' in m for m in self.out))
        self.cfg.remote = good
        self.assertEqual(rn.run(self.cfg, now=T0 + timedelta(minutes=3)), 0)
        self.assertFalse(read(self.cfg.outbox)['pending'])
        files = git('ls-tree', '-r', '--name-only', 'data', cwd=self.remote).splitlines()
        self.assertIn('goes/20261220T1745Z-full-disk-fc.jpg', files)

    def test_no_change_no_push_until_heartbeat(self):
        self.goes(T0)
        rn.run(self.cfg, now=T0)
        first = self.data_commit()
        rn.run(self.cfg, now=T0 + timedelta(minutes=15))
        self.assertEqual(self.data_commit(), first)
        rn.run(self.cfg, now=T0 + timedelta(minutes=61))           # the hourly heartbeat
        second = self.data_commit()
        self.assertNotEqual(second, first)
        self.assertEqual(git('rev-list', '--count', second, cwd=self.remote), '1')

    def test_new_product_replaces_the_branch(self):
        self.goes(T0)
        rn.run(self.cfg, now=T0)
        self.goes(T0 + timedelta(minutes=15), name='fd2')
        rn.run(self.cfg, now=T0 + timedelta(minutes=16))
        c = self.data_commit()
        self.assertEqual(git('rev-list', '--count', c, cwd=self.remote), '1')
        files = git('ls-tree', '-r', '--name-only', c, cwd=self.remote).splitlines()
        self.assertEqual(len([f for f in files if f.startswith('goes/')]), 2)

    def test_dry_run_does_not_push(self):
        self.goes(T0)
        rn.run(self.cfg, now=T0, push=False)
        with self.assertRaises(subprocess.CalledProcessError):
            self.data_commit()

    def test_a_failed_check_changes_nothing(self):
        self.goes(T0)
        rn.run(self.cfg, now=T0)
        before = read_text(os.path.join(self.cfg.site, 'index.json'))
        commit = self.data_commit()
        real = cl.index

        def leaky(*a, **k):
            idx = real(*a, **k)
            idx['station'] = {'name': 'NGS', 'latitude': 51.0}
            return idx
        self.goes(T0 + timedelta(minutes=15), name='fd2')
        with mock.patch.object(cl, 'index', leaky):
            self.assertEqual(rn.run(self.cfg, now=T0 + timedelta(minutes=16)), 1)
        self.assertEqual(read_text(os.path.join(self.cfg.site, 'index.json')), before)
        self.assertEqual(self.data_commit(), commit)
        self.assertTrue(os.path.isfile(os.path.join(self.cfg.state, 'check_failed.json')))
        # once the fault is gone, the waiting product goes out
        self.assertEqual(rn.run(self.cfg, now=T0 + timedelta(minutes=20)), 0)
        self.assertEqual(len(self.published()['goes']['pictures']), 2)
        self.assertFalse(os.path.isfile(os.path.join(self.cfg.state, 'check_failed.json')))


if __name__ == '__main__':
    unittest.main()
