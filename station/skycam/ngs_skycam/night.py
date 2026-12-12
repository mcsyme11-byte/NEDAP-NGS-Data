# NEDAP Ground Station (NGS) · station/skycam/ngs_skycam/night.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The night's products, built from its saved web frames:

  keogram      one column per frame: the north-south line through the zenith (north at the top), side by side in time,
               so a night's cloud, twilight, the Moon and aurora show as bands
  star trails  each pixel's brightest value over the night's dark frames (frames brighter than TRAILS_MAX_LEVEL,
               such as twilight or a passing car's glow on cloud, would wash it out and are left out)
  timelapse    the frames as an H.264 video (ffmpeg, 25 frames a second), with no metadata: no time, place or title,
               no encoder settings (the SEI units are dropped); MP4 keeps only its generic stream labels. Kept under
               45 MB (the data check allows 50): a bigger one is compressed harder, then made smaller
"""
import os
import subprocess
import tempfile

import cv2
import numpy as np

KEOGRAM_HEIGHT = 540
TRAILS_MAX_LEVEL = 60
FPS = 25


class Keogram:
    def __init__(self, view):
        self.x, self.y0, self.y1 = view.meridian()
        self.cols = []

    def add(self, img):
        col = img[self.y0:self.y1, self.x - 1:self.x + 2].mean(axis=1)            # 3 px wide, averaged
        col = col.reshape(len(col), 1, -1).astype(np.uint8)
        self.cols.append(cv2.resize(col, (1, KEOGRAM_HEIGHT), interpolation=cv2.INTER_AREA).reshape(KEOGRAM_HEIGHT, -1))

    def image(self):
        """(KEOGRAM_HEIGHT x frames) picture, or None with no frames."""
        if not self.cols:
            return None
        k = np.stack(self.cols, axis=1)
        return k[:, :, 0] if k.shape[2] == 1 else k


class StarTrails:
    def __init__(self, mask):
        self.mask = mask
        self.img = None
        self.used = 0

    def add(self, img, level):
        if level > TRAILS_MAX_LEVEL:
            return False
        self.img = img.copy() if self.img is None else cv2.max(self.img, img)
        self.used += 1
        return True


MAX_BYTES = 45 * 1024 * 1024          # under the data check's 50 MB for a video
TRIES = ((26, None), (32, None), (32, 720), (36, 540))   # (CRF, longest side): each smaller than the one before


def timelapse(frames, out_path, fps=FPS, max_bytes=MAX_BYTES):
    """Writes an MP4 of the frames (paths of same-sized JPEGs, in order). Returns False if there were none. A night
    whose video would pass max_bytes is encoded again with stronger compression, then smaller, until it fits."""
    frames = list(frames)
    if not frames:
        return False
    os.makedirs(os.path.dirname(out_path) or '.', exist_ok=True)
    part = os.path.join(os.path.dirname(out_path) or '.', '.part-' + os.path.basename(out_path))
    with tempfile.TemporaryDirectory() as tmp:
        for i, p in enumerate(frames):                        # numbered links: ffmpeg's own image sequence
            os.symlink(os.path.abspath(p), os.path.join(tmp, f'{i:06d}.jpg'))
        for crf, side in TRIES:
            scale = f'scale={side}:{side}:force_original_aspect_ratio=decrease,' if side else ''
            cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'image2', '-framerate', str(fps),
                   '-i', os.path.join(tmp, '%06d.jpg'), '-c:v', 'libx264', '-preset', 'veryfast', '-crf', str(crf),
                   '-pix_fmt', 'yuv420p', '-vf', scale + 'pad=ceil(iw/2)*2:ceil(ih/2)*2',
                   '-bsf:v', 'filter_units=remove_types=6',          # no SEI: x264 writes its version and settings there
                   '-map_metadata', '-1', '-fflags', '+bitexact', '-flags:v', '+bitexact',
                   '-movflags', '+faststart', '-f', 'mp4', part]
            try:
                subprocess.run(cmd, check=True, capture_output=True, timeout=3600)
            except FileNotFoundError:
                raise RuntimeError('ffmpeg is not installed (sudo apt install ffmpeg)') from None
            except subprocess.CalledProcessError as e:
                if os.path.exists(part):
                    os.unlink(part)
                raise RuntimeError(f'ffmpeg failed: {e.stderr.decode(errors="replace").strip()[-300:]}') from None
            if os.path.getsize(part) <= max_bytes:
                os.replace(part, out_path)
                return True
        os.unlink(part)
        raise RuntimeError(f'the timelapse is over {max_bytes // 1048576} MB even at its smallest; not written')
