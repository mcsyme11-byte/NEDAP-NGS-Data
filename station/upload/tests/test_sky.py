# NEDAP Ground Station (NGS) · station/upload/tests/test_sky.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Tests of the upload's products folder: the sky camera's, the sky brightness's and the radar's files
(docs/FORMAT.md, docs/RETENTION.md). Run from station/upload:  python3 -m unittest discover -s tests
"""
import json
import os
import shutil
import subprocess
import sys
import unittest
from datetime import timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from PIL import Image, PngImagePlugin  # noqa: E402

from test_upload import Base, T0, read, write_json  # noqa: E402
from ngs_upload import run as rn  # noqa: E402
from ngs_upload import sky as sk  # noqa: E402

FFMPEG = shutil.which('ffmpeg')
DAY = T0.date()


def d(n):
    """The date n days before T0's."""
    return (DAY - timedelta(days=n)).isoformat()


def video(path, title=None, seconds=1):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'lavfi', '-i', f'color=c=navy:s=64x64:d={seconds}', '-c:v', 'libx264',
           '-preset', 'veryfast', '-pix_fmt', 'yuv420p', '-bsf:v', 'filter_units=remove_types=6',
           '-map_metadata', '-1', '-fflags', '+bitexact', '-flags:v', '+bitexact']
    if title:
        cmd += ['-metadata', f'title={title}']
    subprocess.run(cmd + ['-f', 'mp4', path], check=True, capture_output=True)


def jpeg(path, colour=(10, 20, 40), exif=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im = Image.new('RGB', (120, 120), colour)
    if exif:
        e = Image.Exif()
        e[0x010F] = 'Raspberry Pi'
        im.save(path, 'JPEG', exif=e.tobytes())
    else:
        im.save(path, 'JPEG')


def png(path, text=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    info = PngImagePlugin.PngInfo()
    if text:
        info.add_text('Comment', 'somewhere')
    Image.new('RGB', (256, 60), (0, 0, 80)).save(path, 'PNG', pnginfo=info)


class SkyTest(Base):
    def setUp(self):
        super().setUp()
        self.products = os.path.join(self.tmp, 'outbox')
        self.cfg.products = self.products

    def p(self, rel):
        return os.path.join(self.products, rel)

    def site(self, rel):
        return os.path.join(self.cfg.site, rel)

    def night(self, night, timelapse=True):
        jpeg(self.p(f'sky/nights/{night}/keogram.jpg'))
        jpeg(self.p(f'sky/nights/{night}/startrails.jpg'))
        write_json(self.p(f'sky/nights/{night}/meteors.json'),
                   {'night': night, 'hours': [{'hour': night + 'T05', 'meteors': 2, 'minutes_watched': 55.0}]})
        if timelapse and FFMPEG:
            video(self.p(f'sky/nights/{night}/timelapse.mp4'))

    def latest(self, colour=(10, 20, 40), time='2026-12-20T17'):
        jpeg(self.p('sky/latest.jpg'), colour)
        write_json(self.p('sky/latest.json'), {'time': time, 'exposure_s': 15.0, 'gain': 8.0, 'mode': 'night',
                                               'moon': 'waning crescent', 'moon_illuminated': 0.03})

    def brightness(self, date):
        write_json(self.p(f'sky/brightness/{date}.json'), {
            'date': date, 'unit': 'mag/arcsec2', 'estimate': True, 'limit': 20.0,
            'hours': [{'hour': date + 'T06', 'readings': 60, 'moon_up': False, 'value': 19.4},
                      {'hour': date + 'T07', 'readings': 60, 'moon_up': False, 'darker_than': 20.0}]})

    def radar(self, date, echoes=2):
        write_json(self.p(f'radar/{date}.json'), {'date': date, 'hours': [
            {'hour': date + 'T03', 'meteors': 14, 'long_echoes': 1, 'minutes_listened': 60.0}]})
        for n in range(1, echoes + 1):
            png(self.p(f'radar/{date}-{n}.png'))
            write_json(self.p(f'radar/{date}-{n}.json'), {
                'image': f'{date}-{n}.png', 'hour': date + 'T03', 'duration_s': 0.6, 'peak_db': 14.2,
                'seconds_per_pixel': 0.0246, 'offset_hz': [-74974, 50026], 'colour_db': [0.0, 30.0]})

    def everything(self):
        self.latest()
        self.night(d(1))
        self.brightness(d(0))
        self.radar(d(0))
        if FFMPEG:
            video(self.p('sky/tonight.mp4'))

    def run_once(self, now=T0):
        return rn.run(self.cfg, now, push=False)

    # ---------- the files and index.json ----------

    def test_everything_is_published_and_passes_the_check(self):
        self.everything()
        self.assertEqual(self.run_once(), 0, self.out)
        idx = read(self.site('index.json'))
        self.assertEqual(idx['sky']['latest'], {'file': 'sky/latest.jpg', 'time': '2026-12-20T17'})
        self.assertEqual([n['night'] for n in idx['sky']['nights']], [d(1)])
        n = idx['sky']['nights'][0]
        self.assertEqual(n['keogram'], f'sky/nights/{d(1)}/keogram.jpg')
        self.assertEqual(n['meteors'], f'sky/nights/{d(1)}/meteors.json')
        self.assertEqual(idx['sky']['brightness'], [{'date': d(0), 'file': f'sky/brightness/{d(0)}.json'}])
        self.assertEqual(idx['radar']['days'][0]['file'], f'radar/{d(0)}.json')
        self.assertEqual(len(idx['radar']['days'][0]['echoes']), 2)
        if FFMPEG:
            self.assertEqual(n['timelapse'], f'sky/nights/{d(1)}/timelapse.mp4')
            self.assertEqual(idx['sky']['tonight'], {'file': 'sky/tonight.mp4'})
        self.assertEqual(rn.checker(self.cfg)(self.cfg.site), [])
        self.assertIsNotNone(idx['updated'])

    def test_without_a_products_folder_the_lists_are_empty(self):
        self.cfg.products = ''
        self.assertEqual(self.run_once(), 0, self.out)
        idx = read(self.site('index.json'))
        self.assertEqual(idx['sky'], {'latest': None, 'tonight': None, 'nights': [], 'brightness': []})
        self.assertEqual(idx['radar'], {'days': []})

    def test_json_is_rewritten_from_the_format_keys(self):
        self.radar(d(0), echoes=0)
        raw = read(self.p(f'radar/{d(0)}.json'))
        raw['tuned'] = 'x'                                     # a key the format does not list
        raw['hours'][0]['note'] = 'x'
        write_json(self.p(f'radar/{d(0)}.json'), raw)
        self.assertEqual(self.run_once(), 0, self.out)
        out = read(self.site(f'radar/{d(0)}.json'))
        self.assertEqual(list(out), ['date', 'hours'])
        self.assertEqual(list(out['hours'][0]), ['hour', 'meteors', 'long_echoes', 'minutes_listened'])

    def test_a_refused_file_is_skipped_and_the_rest_go_on(self):
        self.everything()
        self.brightness(d(1))
        bad = read(self.p(f'sky/brightness/{d(1)}.json'))
        bad['hours'][0]['hour'] = d(1) + 'T06:41'               # a minute
        write_json(self.p(f'sky/brightness/{d(1)}.json'), bad)
        self.assertEqual(self.run_once(), 0, self.out)
        self.assertFalse(os.path.exists(self.site(f'sky/brightness/{d(1)}.json')))
        self.assertTrue(os.path.exists(self.site(f'sky/brightness/{d(0)}.json')))
        self.assertTrue(any('Skipped sky/brightness' in m for m in self.out), self.out)

    def test_pictures_are_re_encoded_without_metadata(self):
        self.latest()
        jpeg(self.p('sky/latest.jpg'), exif=True)
        self.radar(d(0), echoes=1)
        png(self.p(f'radar/{d(0)}-1.png'), text=True)
        self.assertEqual(self.run_once(), 0, self.out)
        with open(self.site('sky/latest.jpg'), 'rb') as f:
            data = f.read()
        self.assertNotIn(b'Exif', data)
        self.assertNotIn(b'Raspberry', data)
        with open(self.site(f'radar/{d(0)}-1.png'), 'rb') as f:
            data = f.read()
        self.assertNotIn(b'tEXt', data)
        self.assertNotIn(b'somewhere', data)

    @unittest.skipUnless(FFMPEG, 'ffmpeg is not installed')
    def test_a_video_with_tags_is_skipped(self):
        self.night(d(1))
        video(self.p(f'sky/nights/{d(1)}/timelapse.mp4'), title='Somewhere')
        self.assertEqual(self.run_once(), 0, self.out)
        idx = read(self.site('index.json'))
        self.assertIsNone(idx['sky']['nights'][0]['timelapse'])
        self.assertIsNotNone(idx['sky']['nights'][0]['keogram'])
        self.assertTrue(any('timelapse.mp4' in m for m in self.out))

    def test_latest_needs_both_its_picture_and_its_description(self):
        jpeg(self.p('sky/latest.jpg'))
        self.assertEqual(self.run_once(), 0, self.out)
        self.assertIsNone(read(self.site('index.json'))['sky']['latest'])
        self.assertFalse(os.path.exists(self.site('sky/latest.jpg')))

    def test_only_the_format_names_are_read(self):
        self.everything()
        jpeg(self.p('sky/frame-0341.jpg'))
        jpeg(self.p('sky/nights/notes.jpg'))
        with open(self.p('radar/echoes.jsonl'), 'w') as f:
            f.write('{}\n')
        jpeg(self.p('sky/.tmp-latest.jpg'))
        self.assertEqual(self.run_once(), 0, self.out)
        for rel in ('sky/frame-0341.jpg', 'sky/nights/notes.jpg', 'radar/echoes.jsonl', 'sky/.tmp-latest.jpg'):
            self.assertFalse(os.path.exists(self.site(rel)), rel)

    # ---------- the window ----------

    def test_the_window(self):
        for n in range(0, 10):
            self.night(d(n), timelapse=(n < 2))
        for n in range(0, 33):
            self.brightness(d(n))
        for n in range(0, 9):
            self.radar(d(n), echoes=1)
        self.assertEqual(self.run_once(), 0, self.out)
        idx = read(self.site('index.json'))
        nights = idx['sky']['nights']
        self.assertEqual([x['night'] for x in nights], [d(n) for n in range(7)])        # the last 7 nights
        if FFMPEG:
            self.assertEqual([x['night'] for x in nights if x['timelapse']], [d(0)])   # the newest night's only
            self.assertFalse(os.path.exists(self.site(f'sky/nights/{d(1)}/timelapse.mp4')))
        self.assertEqual(len(idx['sky']['brightness']), 30)
        self.assertEqual(idx['sky']['brightness'][-1]['date'], d(29))
        days = idx['radar']['days']
        self.assertEqual(len(days), 9)
        self.assertEqual([x['date'] for x in days if x['echoes']], [d(n) for n in range(7)])
        self.assertFalse(os.path.exists(self.site(f'radar/{d(8)}-1.png')))
        self.assertTrue(os.path.exists(self.site(f'radar/{d(8)}.json')))

    @unittest.skipUnless(FFMPEG, 'ffmpeg is not installed')
    def test_tonight_gives_way_to_the_whole_night(self):
        video(self.p('sky/tonight.mp4'))
        self.night(d(0))
        t = os.path.getmtime(self.p('sky/tonight.mp4'))
        os.utime(self.p(f'sky/nights/{d(0)}/timelapse.mp4'), (t + 60, t + 60))      # the morning's, made later
        self.assertEqual(self.run_once(), 0, self.out)
        self.assertIsNone(read(self.site('index.json'))['sky']['tonight'])
        os.utime(self.p('sky/tonight.mp4'), (t + 3600, t + 3600))                    # the next night's first hour
        self.assertEqual(self.run_once(T0 + timedelta(minutes=15)), 0, self.out)
        self.assertEqual(read(self.site('index.json'))['sky']['tonight'], {'file': 'sky/tonight.mp4'})

    def test_a_new_latest_frame_is_published_although_its_name_and_hour_stay(self):
        self.latest((10, 20, 40))
        self.assertEqual(self.run_once(), 0)
        with open(os.path.join(self.cfg.state, 'outbox.json')) as f:
            first = json.load(f)['signature']
        self.latest((200, 20, 40))                                                    # ten minutes later
        self.assertEqual(self.run_once(T0 + timedelta(minutes=10)), 0)
        with open(os.path.join(self.cfg.state, 'outbox.json')) as f:
            o = json.load(f)
        self.assertNotEqual(o['signature'], first)
        self.assertTrue(o['pending'])

    def test_the_size_limit_drops_the_oldest_nights_first(self):
        for n in range(4):
            self.night(d(n), timelapse=False)
        self.run_once()
        total = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(self.cfg.site) for f in fs
                    if f != 'index.json')
        self.cfg.max_total_bytes = 64 * 1024 + total - 1                               # one night too many
        self.assertEqual(self.run_once(T0 + timedelta(minutes=15)), 0, self.out)
        nights = [x['night'] for x in read(self.site('index.json'))['sky']['nights']]
        self.assertEqual(nights, [d(0), d(1), d(2)])
        self.assertFalse(os.path.exists(self.site(f'sky/nights/{d(3)}/keogram.jpg')))

    def test_old_files_are_cleaned_from_the_products_folder(self):
        self.latest()
        self.night(d(41), timelapse=False)
        self.brightness(d(41))
        self.brightness(d(39))
        self.radar(d(45))
        self.run_once()
        self.assertFalse(os.path.exists(self.p(f'sky/nights/{d(41)}')))
        self.assertFalse(os.path.exists(self.p(f'sky/brightness/{d(41)}.json')))
        self.assertFalse(os.path.exists(self.p(f'radar/{d(45)}-1.png')))
        self.assertTrue(os.path.exists(self.p(f'sky/brightness/{d(39)}.json')))
        self.assertTrue(os.path.exists(self.p('sky/latest.jpg')))

    def test_scan_names(self):
        kinds = {rel: k for rel, (k, _) in sk.scan(self.products).items()} if os.path.isdir(self.products) else {}
        self.assertEqual(kinds, {})
        self.everything()
        kinds = {rel: k for rel, (k, _) in sk.scan(self.products).items()}
        self.assertEqual(kinds['sky/latest.jpg'], 'latest_jpg')
        self.assertEqual(kinds[f'radar/{d(0)}-2.png'], 'echo_png')
        self.assertEqual(kinds[f'sky/nights/{d(1)}/meteors.json'], 'night_meteors')


if __name__ == '__main__':
    unittest.main()
