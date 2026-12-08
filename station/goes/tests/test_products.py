# NEDAP Ground Station (NGS) · station/goes/tests/test_products.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of GOES pictures: segments joined into whole pictures (in any order, with losses, from several bands and
sectors at once), the names and times, the files written to the upload's inbox, and the command line end to end."""
import datetime
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))

from ngs_goes import __main__ as M  # noqa: E402
from ngs_goes import lrit as L  # noqa: E402
from ngs_goes import products as PR  # noqa: E402
from ngs_goes import sim as S  # noqa: E402

T = datetime.datetime(2026, 12, 8, 15, 30, 21, 300000, tzinfo=datetime.timezone.utc)


def picture(seed, shape=(90, 120)):
    r = np.random.default_rng(seed)
    return (np.cumsum(r.integers(-3, 4, shape), axis=1) % 256).astype(np.uint8)


def files_of(vcdus):
    fs = L.FileStream()
    out = []
    for v in vcdus:
        out += fs.process(v)
    return out


def pictures_of(files):
    m = PR.Mosaic()
    out = []
    for f in files:
        out += m.add(f)
    return out, m


class MosaicTest(unittest.TestCase):
    def test_segments_in_any_order(self):
        img = picture(1)
        packets, _ = S.cmip_segments(img, 13, T, segments=4, order=[3, 1, 4, 2])
        pics, m = pictures_of(files_of(S.vcdus(packets, vcid=5)))
        self.assertEqual(len(pics), 1)
        p = pics[0]
        self.assertTrue(np.array_equal(p.image, img))
        self.assertEqual((p.name, p.kind.satellite, p.time, p.lost_lines), ('full-disk-ch13', 'GOES-19', T, 0))
        self.assertEqual(m.stats['segments'], 4)

    def test_time_is_the_earliest_segments(self):
        img = picture(12)
        later = T + datetime.timedelta(seconds=40)
        p1, _ = S.cmip_segments(img, 13, later, segments=3, order=[2, 3], apid=905)
        p2, _ = S.cmip_segments(img, 13, T, segments=3, order=[1], apid=906)
        pics, _ = pictures_of(files_of(S.vcdus(p2 + p1, vcid=5)))       # the earliest first
        self.assertEqual(pics[0].time, T)
        self.assertTrue(np.array_equal(pics[0].image, img))

    def test_bands_and_sectors_at_once(self):
        """Pictures of several bands and a mesoscale sector, their segments taking turns on two channels."""
        a, b, c = picture(2), picture(3), picture(4, (40, 50))
        pa, s = S.cmip_segments(a, 13, T, segments=3, apid=901)
        pb, _ = S.cmip_segments(b, 2, T, segments=3, apid=902, order=[2, 3, 1])
        pc, _ = S.cmip_segments(c, 7, T, sector='M1', segments=2, apid=903)
        mixed = [p for trio in zip(pa, pb) for p in trio]
        pics, _ = pictures_of(files_of(S.vcdus(mixed, vcid=5) + S.vcdus(pc, vcid=6)))
        got = {p.name: p for p in pics}
        self.assertEqual(sorted(got), ['full-disk-ch02', 'full-disk-ch13', 'meso-1-ch07'])
        self.assertTrue(np.array_equal(got['full-disk-ch13'].image, a))
        self.assertTrue(np.array_equal(got['full-disk-ch02'].image, b))
        self.assertTrue(np.array_equal(got['meso-1-ch07'].image, c))

    def test_losses(self):
        img = picture(5)
        packets, _ = S.cmip_segments(img, 13, T, segments=3)
        files = files_of(S.vcdus(packets, vcid=5))
        # a lost line inside a segment: the picture comes out with it black, counted
        lost = [p for p in packets if p != packets[5]]
        pics, _ = pictures_of(files_of(S.vcdus(lost, vcid=5)))
        self.assertEqual(pics[0].lost_lines, 1)
        self.assertEqual(int((pics[0].image != img).any(axis=1).sum()), 1)
        # a whole segment missing, then the next picture starts: the first never finishes, the second does
        img2 = picture(6)
        nxt, _ = S.cmip_segments(img2, 13, T + datetime.timedelta(minutes=30), segments=3, image_id=2, counter=9)
        pics, m = pictures_of(files[:2] + files_of(S.vcdus(nxt, vcid=5)))
        self.assertEqual(len(pics), 1)
        self.assertTrue(np.array_equal(pics[0].image, img2))
        self.assertEqual(m.stats['unfinished'], 1)
        # the same segment twice: counted once, refused once
        pics, m = pictures_of([files[0], files[0], files[1], files[2]])
        self.assertEqual((len(pics), m.stats['bad_segments']), (1, 1))

    def test_not_pictures(self):
        text, _ = S.data_file(401, 0, 8, 2, [S.annotation('text.txt')], b'words ' * 100)
        other, _ = S.rice_image(402, 0, 1, picture(7, (10, 20)),
                                extra=[S.noaa(19, 0, 0, 0), S.annotation('OR_ABI-L2-ACHAF-M6_G19_x.lrit')])
        pics, m = pictures_of(files_of(S.vcdus(text + other, vcid=5)))
        self.assertEqual((pics, m.stats['other_files']), ([], 2))

    def test_names_and_times(self):
        self.assertEqual(PR.frame_time('2017-12-21T17:46:32.2Z'),
                         datetime.datetime(2017, 12, 21, 17, 46, 32, 200000, tzinfo=datetime.timezone.utc))
        self.assertIsNone(PR.frame_time('N/A'))
        self.assertEqual(PR.Kind('GOES-18', 'CMIP', 'meso-2', 7).name, 'meso-2-ch07')


class SaveTest(unittest.TestCase):
    def test_save_writes_what_the_upload_reads(self):
        from PIL import Image
        img = picture(8)
        pics, _ = pictures_of(files_of(S.vcdus(S.cmip_segments(img, 13, T)[0], vcid=5)))
        with tempfile.TemporaryDirectory() as inbox:
            path = PR.save(pics[0], inbox)
            self.assertEqual(sorted(os.listdir(os.path.join(inbox, 'goes'))),
                             ['20261208T153021Z-full-disk-ch13.json', '20261208T153021Z-full-disk-ch13.png'])
            with open(path) as f:
                desc = json.load(f)
            self.assertEqual(desc, {'image': '20261208T153021Z-full-disk-ch13.png', 'time': '2026-12-08T15:30:21Z',
                                    'product': 'full-disk-ch13', 'satellite': 'GOES-19'})
            with Image.open(os.path.join(inbox, 'goes', desc['image'])) as im:
                self.assertTrue(np.array_equal(np.asarray(im), img))

    def test_more_than_eight_bits(self):
        img = (picture(9).astype(np.uint16) << 2) | 3
        pic = PR.Picture(PR.Kind('GOES-19', 'CMIP', 'full-disk', 13), T, img, bits=10)
        from PIL import Image
        with tempfile.TemporaryDirectory() as inbox:
            with open(PR.save(pic, inbox)) as f:
                name = json.load(f)['image']
            with Image.open(os.path.join(inbox, 'goes', name)) as im:
                self.assertTrue(np.array_equal(np.asarray(im), picture(9)))


class PublishedTest(unittest.TestCase):
    def test_same_list_as_the_upload_check(self):
        """The decoder's published products are exactly those dev/check_data.py lets through."""
        import importlib.util
        path = os.path.join(HERE, '..', '..', '..', 'dev', 'check_data.py')
        spec = importlib.util.spec_from_file_location('check_data', path)
        check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(check)
        names = [f'{r}-{p}' for r in ('full-disk', 'meso-1', 'meso-2')
                 for p in ['fc'] + [f'ch{b:02d}' for b in range(1, 17)]]
        self.assertEqual([n for n in names if PR.PUBLISHED.match(n)], [n for n in names if check.GOES_PRODUCT.match(n)])
        self.assertEqual(sorted(PR.DEFAULT_WANTED), sorted(n for n in names if check.GOES_PRODUCT.match(n)))


class FalseColourTest(unittest.TestCase):
    def test_recipe(self):
        vis = np.array([[0, 255], [200, 30]], np.uint8)
        ir = np.array([[255, 250], [60, 10]], np.uint8)
        rgb = PR.false_colour(vis, ir)
        self.assertEqual(rgb.shape, (2, 2, 3))
        self.assertEqual(rgb[0, 0].tolist(), [0, 0, 255])         # night, cold cloud: blue
        self.assertEqual(rgb[0, 1].tolist(), [255, 255, 250])     # bright and cold: white
        self.assertEqual(rgb[1, 1].tolist(), [30, 30, 10])        # dark and warm (sea): dark
        big = np.array([[0, 0, 250, 254], [0, 0, 255, 255], [200, 202, 30, 31], [198, 200, 29, 30]], np.uint8)
        fine = PR.false_colour(big, ir)                                        # band 2 twice as fine: averaged
        self.assertEqual(fine[..., 0].tolist(), [[0, 254], [200, 30]])         # 253.5 rounds to the even 254
        self.assertEqual(fine[..., 2].tolist(), ir.tolist())
        with self.assertRaises(ValueError):
            PR.false_colour(np.zeros((3, 3)), ir)

    def test_pairs_the_two_bands_of_one_scan(self):
        c = PR.Composer()
        k = lambda band, region='full-disk': PR.Kind('GOES-19', 'CMIP', region, band)
        vis, ir = picture(20), picture(21)
        self.assertEqual(c.add(PR.Picture(k(13), T, ir)), [])
        self.assertEqual(c.add(PR.Picture(k(7), T, ir)), [])                       # another band: ignored
        self.assertEqual(c.add(PR.Picture(k(2, 'meso-1'), T, vis[:10, :10])), [])  # another sector: waits apart
        late = T + datetime.timedelta(minutes=30)
        self.assertEqual(c.add(PR.Picture(k(2), late, vis)), [])                  # another scan: not paired
        paired = c.add(PR.Picture(k(13), late, ir))                               # the same scan: paired
        self.assertEqual([(p.name, p.time) for p in paired], [('full-disk-fc', late)])
        c2 = PR.Composer()
        c2.add(PR.Picture(k(2), T, vis))
        out = c2.add(PR.Picture(k(13), T + datetime.timedelta(seconds=30), ir))
        self.assertEqual([p.name for p in out], ['full-disk-fc'])
        self.assertEqual(out[0].time, T)
        self.assertEqual(out[0].image.tolist(), PR.false_colour(vis, ir).tolist())
        self.assertEqual(c2.add(PR.Picture(k(13), T, ir)), [])                    # used once only

    def test_saved_in_colour(self):
        from PIL import Image
        rgb = PR.false_colour(picture(22), picture(23))
        pic = PR.Picture(PR.Kind('GOES-19', 'FC', 'full-disk', 0), T, rgb)
        with tempfile.TemporaryDirectory() as inbox:
            with open(PR.save(pic, inbox)) as f:
                desc = json.load(f)
            self.assertEqual(desc['product'], 'full-disk-fc')
            with Image.open(os.path.join(inbox, 'goes', desc['image'])) as im:
                self.assertEqual(im.mode, 'RGB')
                self.assertTrue(np.array_equal(np.asarray(im), rgb))


class CommandLineTest(unittest.TestCase):
    def test_vcdus_to_inbox(self):
        a, b = picture(10), picture(11)
        pa, _ = S.cmip_segments(a, 13, T, segments=3, apid=901)
        pb, _ = S.cmip_segments(b, 2, T, segments=3, apid=902)
        with tempfile.TemporaryDirectory() as d:
            frames = os.path.join(d, 'frames.bin')
            with open(frames, 'wb') as f:
                f.write(b''.join(S.vcdus(pa + pb, vcid=5) + [S.fill(1)]))
            inbox = os.path.join(d, 'inbox')
            out = io.StringIO()
            with redirect_stdout(out):
                M.main(['--vcdus', frames, '--to', inbox])
            names = sorted(os.listdir(os.path.join(inbox, 'goes')))                # by default the published
            self.assertEqual(names, [f'20261208T153021Z-full-disk-{p}.{e}' for p in ('ch02', 'ch13', 'fc')
                                     for e in ('json', 'png')])
            self.assertIn('6 files; 2 pictures', out.getvalue())
            only = os.path.join(d, 'only')
            with redirect_stdout(io.StringIO()):
                M.main(['--vcdus', frames, '--to', only, '--products', 'full-disk-ch13'])
            self.assertEqual(len(os.listdir(os.path.join(only, 'goes'))), 2)          # only the products asked for
            with self.assertRaises(SystemExit):                                         # the upload would refuse it
                M.main(['--vcdus', frames, '--to', inbox, '--products', 'full-disk-ch13,meso-1-ch13'])
            saved, M.REPORT_S = M.REPORT_S, 0.0                                       # a summary line as it goes
            try:
                out = io.StringIO()
                with redirect_stdout(out):
                    M.main(['--vcdus', frames, '--to', os.path.join(d, 'r')])
            finally:
                M.REPORT_S = saved
            self.assertGreater(out.getvalue().count('frames used'), 2)
            other = os.path.join(d, 'other')
            with redirect_stdout(io.StringIO()):
                M.main(['--vcdus', frames, '--to', other, '--products', 'meso-1-ch13', '--unpublished'])
            with self.assertRaises(SystemExit):
                M.main(['--to', inbox])

    def test_a_stalled_radio_stops_the_decoder(self):
        """Samples that stop coming (the pipe stays open): exit status 4 after the silence limit, so the service
        starts the radio again, instead of waiting for ever."""
        import subprocess
        import time
        writer = subprocess.Popen([sys.executable, '-c', 'import sys, time, os; '
                                   'sys.stdout.buffer.write(os.urandom(2400000)); sys.stdout.flush(); time.sleep(60)'],
                                  stdout=subprocess.PIPE)
        try:
            t = time.time()
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
            with tempfile.TemporaryDirectory() as d:
                r = subprocess.run([sys.executable, '-m', 'ngs_goes', '-', '--rate', '2400000', '--format', 'cu8',
                                    '--to', d, '--silence-limit', '3'], stdin=writer.stdout, capture_output=True,
                                   cwd=os.path.join(HERE, '..'), env=env, timeout=120)
            self.assertEqual(r.returncode, 4, r.stderr.decode())
            self.assertIn('no frame corrected for 3 s', r.stderr.decode())
            self.assertLess(time.time() - t, 60)
        finally:
            writer.kill()
            writer.wait()

    def test_frames_that_keep_coming_keep_it_running(self):
        """Frames every 0.3 s and a 2 s limit: the watchdog is re-armed in time and does not stop the decoder."""
        import threading
        import time
        vcdus = S.vcdus(S.cmip_segments(picture(14, (8, 40)), 13, T, segments=1)[0], vcid=5) + \
            [S.fill(k) for k in range(12)]
        with tempfile.TemporaryDirectory() as d:
            fifo = os.path.join(d, 'frames.fifo')
            os.mkfifo(fifo)

            def feed():
                with open(fifo, 'wb') as f:
                    for v in vcdus:
                        f.write(v)
                        f.flush()
                        time.sleep(0.3)
            t = threading.Thread(target=feed)
            t.start()
            try:
                with redirect_stdout(io.StringIO()):
                    code = M.main(['--vcdus', fifo, '--to', os.path.join(d, 'inbox'), '--silence-limit', '2'])
            finally:
                t.join()
            self.assertGreater(len(vcdus) * 0.3, 2 * 2)               # it ran well past the limit
            self.assertEqual(code, 0)

    def test_bad_limits_are_refused_before_anything_is_written(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.path.join(d, 'old.bin')
            with open(old, 'wb') as f:
                f.write(b'kept')
            for limit in ('-1', '99999999999'):
                with self.assertRaises(SystemExit):
                    M.main(['--vcdus', old, '--frames', old, '--silence-limit', limit])
                with open(old, 'rb') as f:
                    self.assertEqual(f.read(), b'kept')

    def test_samples_from_standard_input(self):
        """The whole chain from radio samples piped in (as from rtl_sdr), to the picture in the inbox."""
        import subprocess
        sys.path.insert(0, os.path.join(HERE, '..', '..', 'ccsds'))
        sys.path.insert(0, os.path.join(HERE, '..', '..', 'common'))
        from ngs_ccsds import coding as C, frames as F
        from ngs_common import iq
        from ngs_goes import bpsk as B
        img = picture(13, (24, 200))
        packets, _ = S.cmip_segments(img, 13, T, segments=2)
        vcdus = [S.fill(k) for k in range(150)] + S.vcdus(packets, vcid=5) + [S.fill(k) for k in range(150, 200)]
        bits = np.unpackbits(np.frombuffer(b''.join(F.build(v, dual=True) for v in vcdus), np.uint8))
        x = B.modulate(C.encode(C.nrzm_encode(bits), invert_g2=False), 2.4e6, freq_hz=7000)
        x = x / np.max(np.abs(x)) * 0.7 + (np.random.default_rng(3).normal(size=(x.size, 2)) * 0.02 @ [1, 1j])
        with tempfile.TemporaryDirectory() as d:
            inbox = os.path.join(d, 'inbox')
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
            r = subprocess.run([sys.executable, '-m', 'ngs_goes', '-', '--rate', '2400000', '--format', 'cs16',
                                '--to', inbox], input=iq.to_bytes(x, 'cs16'), capture_output=True,
                               cwd=os.path.join(HERE, '..'), env=env, timeout=600)
            self.assertEqual(r.returncode, 0, r.stderr.decode())
            self.assertIn('1 pictures', r.stdout.decode())
            from PIL import Image
            with Image.open(os.path.join(inbox, 'goes', '20261208T153021Z-full-disk-ch13.png')) as im:
                self.assertTrue(np.array_equal(np.asarray(im), img))


if __name__ == '__main__':
    unittest.main()
