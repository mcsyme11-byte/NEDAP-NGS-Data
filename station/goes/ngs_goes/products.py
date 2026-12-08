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
meso-2-chNN (NN the ABI band, two digits). Which of them the station writes is a setting (`wanted`), because each
picture written is published.
"""
import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np

SATELLITES = {16: 'GOES-16', 17: 'GOES-17', 18: 'GOES-18', 19: 'GOES-19'}
DEFAULT_WANTED = ('full-disk-ch13',)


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
        return f'{self.region}-ch{self.channel:02d}'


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
    pixels = pixels.astype(np.uint8)
    _atomic(os.path.join(folder, stem + '.png'), lambda f: Image.fromarray(pixels).save(f, 'PNG'))
    desc = {'image': stem + '.png', 'time': picture.time.strftime('%Y-%m-%dT%H:%M:%SZ'), 'product': picture.name,
            'satellite': picture.kind.satellite}
    path = os.path.join(folder, stem + '.json')
    _atomic(path, lambda f: f.write(json.dumps(desc).encode()))
    return path
