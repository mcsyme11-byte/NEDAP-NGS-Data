# NEDAP Ground Station (NGS) · station/goes/ngs_goes/products.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""From LRIT files to the pictures the upload publishes: the ABI cloud and moisture imagery (CMIP) segments joined into
whole pictures, then written to the upload's inbox (station/upload/README.md, "The inbox").

What HRIT carries (NOAA OSPO, HRIT/EMWIN pages and FAQ, read Dec 8, 2026): ABI bands 2, 7, 8, 9, 13, 14 and 15 over
the full disk at 2 km every 30 minutes, and mesoscale sectors for bands 2, 7 and 13.

How a picture is recognised (the headers, as read in lrit.py; field meanings from goestools' processing, BSD-2, read
for facts only; to confirm on the station's stream):
  - the NOAA header's product number is the satellite (16 to 19);
  - the ancillary text header holds "key = value" pairs separated by ";": "Satellite" (G16 ... G19), "Channel",
    "Region" ("Full Disk" or "Mesoscale"), "Time of frame start" (for example 2017-12-21T17:46:32.2Z), "Segmented";
  - the annotation (file name), for example OR_ABI-L2-CMIPF-M6C13_G16_..., gives the product (CMIP), the region
    (F, M1, M2) and, as a fallback, the channel (C13);
  - segments are strips placed by their start line and column (header 128), in any order; a picture is whole when all
    its segments (128's maximum) have come; segments of another image number mean the earlier picture will not finish.

Product names, decided here (docs/FORMAT.md leaves them to the receiving software): full-disk-chNN and meso-1-chNN,
meso-2-chNN (NN the ABI band, two digits), and full-disk-fc, meso-1-fc, meso-2-fc for the false-colour picture below.
Which of them the station writes is a setting (`wanted`), because each picture written is published; by default
the eight published (PUBLISHED below), and no others unless asked for outside the inbox.

False colour (the project's own recipe, Dec 8, 2026): band 2 (visible, 0.64 um) as red and green, band 13 (infrared,
10.3 um; its values already run cold = bright) as blue, from the two pictures of the same scan. High cold cloud comes
out white, low cloud pale yellow, land tan, the sea dark, thin high ice cloud blue; on the night side, where band 2
is dark, the clouds show in blue. When band 2 is finer than band 13, it is averaged down to band 13's size.
"""
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np

SATELLITES = {16: 'GOES-16', 17: 'GOES-17', 18: 'GOES-18', 19: 'GOES-19'}
# The products published (decided by Data & Publishing with the developer, Dec 8, 2026; docs/RETENTION.md, "GOES products
# published"): the seven full-disk bands HRIT carries and the false colour, the site's main picture. The upload's check
# (dev/check_data.py) refuses any other GOES product, so the decoder writes no other to the inbox; a test keeps the two
# lists the same.
PUBLISHED = re.compile(r'^full-disk-(ch(02|07|08|09|13|14|15)|fc)$')
DEFAULT_WANTED = ('full-disk-fc', 'full-disk-ch02', 'full-disk-ch07', 'full-disk-ch08', 'full-disk-ch09',
                  'full-disk-ch13', 'full-disk-ch14', 'full-disk-ch15')


def ancillary(f):
    """The ancillary text header's pairs, as a dict (empty when absent)."""
    h = f.headers.get(6)
    out = {}
    if isinstance(h, dict):
        for pair in h['text'].split(';'):
            if '=' in pair:
                k, v = pair.split('=', 1)
                out[k.strip()] = v.strip()
    return out


def frame_time(text):
    """'2017-12-21T17:46:32.2Z' -> datetime (UTC), or None."""
    m = re.fullmatch(r'(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(\.\d+)?Z', text.strip())
    if not m:
        return None
    t = datetime.strptime(m.group(1), '%Y-%m-%dT%H:%M:%S').replace(tzinfo=timezone.utc)
    if m.group(2):
        t = t.replace(microsecond=int(round(float(m.group(2)) * 1e6)) % 1000000)
    return t


@dataclass(frozen=True)
class Kind:
    satellite: str
    product: str          # CMIP
    region: str           # full-disk, meso-1, meso-2
    channel: int

    @property
    def name(self):
        return f'{self.region}-fc' if self.product == 'FC' else f'{self.region}-ch{self.channel:02d}'


def describe(f):
    """(Kind, time) for an ABI CMIP picture file, or None for anything else."""
    nh = f.headers.get(129)
    if f.image is None or not isinstance(nh, dict) or nh['product'] not in SATELLITES:
        return None
    a = ancillary(f)
    parts = f.name.split('-')
    if len(parts) < 4 or not parts[0].endswith('ABI') or not parts[2].startswith('CMIP'):
        return None
    sector = parts[2][4:]
    sat = a.get('Satellite', '')
    m = re.fullmatch(r'G(1[6-9])', sat)
    satellite = f'GOES-{m.group(1)}' if m else SATELLITES[nh['product']]
    region = {'F': 'full-disk', 'M1': 'meso-1', 'M2': 'meso-2'}.get(sector)
    if region is None:
        return None
    try:
        channel = int(a.get('Channel', ''))
    except ValueError:
        m = re.match(r'M\d+C(\d\d)', parts[3])
        if not m:
            return None
        channel = int(m.group(1))
    if not 1 <= channel <= 16:
        return None
    t = frame_time(a.get('Time of frame start', ''))
    if t is None and isinstance(f.headers.get(5), dict):
        t = f.headers[5]['time']
    if t is None:
        return None
    return Kind(satellite, 'CMIP', region, channel), t


@dataclass
class Picture:
    kind: Kind
    time: datetime
    image: object                  # numpy lines x columns
    lost_lines: int = 0
    notes: list = field(default_factory=list)
    bits: int = 8                  # bits per pixel, from the image structure header

    @property
    def name(self):
        return self.kind.name


class _Building:
    def __init__(self, kind, t, image_id, max_segment, width, height, dtype):
        self.kind, self.time, self.image_id, self.max_segment = kind, t, image_id, max_segment
        self.canvas = np.zeros((height, width), dtype)
        self.segments = set()
        self.lost = 0


class Mosaic:
    """LRIT files in (any kind; only CMIP pictures are kept), whole pictures out."""

    def __init__(self):
        self.building = {}
        self.stats = {'pictures': 0, 'segments': 0, 'unfinished': 0, 'bad_segments': 0, 'other_files': 0}

    def add(self, f):
        """The pictures this file completes (a list)."""
        d = describe(f)
        if d is None:
            self.stats['other_files'] += 1
            return []
        kind, t = d
        seg = f.headers.get(128)
        if not isinstance(seg, dict) or seg['max_segment'] <= 1:
            self.stats['pictures'] += 1
            return [Picture(kind, t, f.image, f.lost_lines, list(f.notes), f.headers[1]['bits_per_pixel'])]
        self.stats['segments'] += 1
        b = self.building.get(kind)
        if b is not None and (b.image_id != seg['image_id'] or b.max_segment != seg['max_segment']
                              or b.canvas.shape != (seg['max_line'], seg['max_column'])):
            self.stats['unfinished'] += 1
            b = None
        if b is None:
            if seg['max_line'] < 1 or seg['max_column'] < 1 or seg['max_line'] * seg['max_column'] > 1 << 26:
                self.stats['bad_segments'] += 1
                return []
            b = self.building[kind] = _Building(kind, t, seg['image_id'], seg['max_segment'], seg['max_column'],
                                                seg['max_line'], f.image.dtype)
        lines, cols = f.image.shape
        r, c = seg['start_line'], seg['start_column']
        if (seg['segment'] in b.segments or not 1 <= seg['segment'] <= b.max_segment or r + lines > b.canvas.shape[0]
                or c + cols > b.canvas.shape[1] or f.image.dtype != b.canvas.dtype):
            self.stats['bad_segments'] += 1
            return []
        b.canvas[r:r + lines, c:c + cols] = f.image
        b.segments.add(seg['segment'])
        b.lost += f.lost_lines
        b.time = min(b.time, t)
        if len(b.segments) < b.max_segment:
            return []
        del self.building[kind]
        self.stats['pictures'] += 1
        return [Picture(kind, b.time, b.canvas, b.lost, bits=f.headers[1]['bits_per_pixel'])]


FALSE_COLOUR = (2, 13)
PAIR_SECONDS = 120          # the two bands' pictures belong to one scan if their times are this close


def _shrink(img, shape):
    """img averaged down to shape, when shape divides it evenly; else None."""
    (h, w), (H, W) = img.shape, shape
    if h % H or w % W:
        return None
    fy, fx = h // H, w // W
    return img.reshape(H, fy, W, fx).mean(axis=(1, 3))


def false_colour(visible, infrared):
    """(lines, columns, 3) uint8 from the two bands' 8-bit pictures (visible may be an integer multiple larger)."""
    vis = np.asarray(visible, np.float64)
    ir = np.asarray(infrared, np.float64)
    if vis.shape != ir.shape:
        vis = _shrink(vis, ir.shape)
        if vis is None:
            raise ValueError('the two pictures cannot be matched in size')
    return np.dstack([vis, vis, ir]).round().clip(0, 255).astype(np.uint8)


class Composer:
    """Whole pictures in; false-colour pictures out, when both bands of one scan have come."""

    def __init__(self):
        self.latest = {}                         # (satellite, region, band) -> Picture
        self.stats = {'false_colour': 0, 'unmatched_sizes': 0}

    def add(self, pic):
        k = pic.kind
        if k.channel not in FALSE_COLOUR or pic.bits != 8:
            return []
        self.latest[(k.satellite, k.region, k.channel)] = pic
        vis = self.latest.get((k.satellite, k.region, FALSE_COLOUR[0]))
        ir = self.latest.get((k.satellite, k.region, FALSE_COLOUR[1]))
        if vis is None or ir is None or abs((vis.time - ir.time).total_seconds()) > PAIR_SECONDS:
            return []
        del self.latest[(k.satellite, k.region, FALSE_COLOUR[0])], self.latest[(k.satellite, k.region, FALSE_COLOUR[1])]
        try:
            rgb = false_colour(vis.image, ir.image)
        except ValueError:
            self.stats['unmatched_sizes'] += 1
            return []
        self.stats['false_colour'] += 1
        kind = Kind(k.satellite, 'FC', k.region, 0)
        return [Picture(kind, min(vis.time, ir.time), rgb, vis.lost_lines + ir.lost_lines)]


def _atomic(path, write):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix='.tmp-')
    try:
        with os.fdopen(fd, 'wb') as f:
            write(f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def save(picture, inbox):
    """The picture as <inbox>/goes/<time>-<name>.png, then its description (.json, written last): the form the upload
    reads. Returns the description's path."""
    from PIL import Image
    folder = os.path.join(os.path.expanduser(inbox), 'goes')
    os.makedirs(folder, exist_ok=True)
    stem = f"{picture.time.strftime('%Y%m%dT%H%M%SZ')}-{picture.name}"
    pixels = picture.image
    if picture.bits > 8:                               # keep the top 8 of the header's bits for the picture
        pixels = (pixels >> (picture.bits - 8)).astype(np.uint8)
    pixels = pixels.astype(np.uint8)                  # lines x columns (grey) or lines x columns x 3 (colour)
    _atomic(os.path.join(folder, stem + '.png'), lambda f: Image.fromarray(pixels).save(f, 'PNG'))
    desc = {'image': stem + '.png', 'time': picture.time.strftime('%Y-%m-%dT%H:%M:%SZ'), 'product': picture.name,
            'satellite': picture.kind.satellite}
    path = os.path.join(folder, stem + '.json')
    _atomic(path, lambda f: f.write(json.dumps(desc).encode()))
    return path
