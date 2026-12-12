# NEDAP Ground Station (NGS) · station/skycam/ngs_skycam/frames.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Measuring a frame's sky level and writing pictures with nothing in them but the picture.

JPEGs are written by OpenCV's encoder, which writes only the JFIF header and the image: no EXIF (no camera, time or
position), no comments. `strip_check` reads a JPEG's markers back and refuses anything else, so a change of library
cannot slip metadata in unnoticed.
"""
import os
import tempfile

import cv2
import numpy as np

QUALITY = 85


def sky_level(frame, mask):
    """The median level (0-255) of the sky inside the mask, from the green channel (the brightest in a Bayer camera)."""
    g = frame[:, :, 1] if frame.ndim == 3 else frame
    return float(np.median(g[mask > 0]))


def jpeg(img, quality=QUALITY):
    ok, buf = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, quality])
    if not ok:
        raise ValueError('the picture could not be encoded')
    data = buf.tobytes()
    strip_check(data)
    return data


ALLOWED = {0xD8, 0xE0, 0xDB, 0xC0, 0xC2, 0xC4, 0xDD, 0xDA}   # SOI, APP0 (JFIF), DQT, SOF0, SOF2, DHT, DRI, SOS


def strip_check(data):
    """Raises ValueError if the JPEG holds any segment other than the image's own (EXIF, XMP, comments...)."""
    if data[:2] != b'\xff\xd8':
        raise ValueError('not a JPEG')
    i = 2
    while i < len(data) - 1:
        if data[i] != 0xFF:
            raise ValueError('a damaged JPEG')
        m = data[i + 1]
        if m not in ALLOWED:
            raise ValueError(f'the JPEG holds a 0xFF{m:02X} segment (metadata?)')
        if m == 0xE0 and data[i + 4:i + 9] != b'JFIF\x00':
            raise ValueError('an APP0 segment that is not JFIF')
        if m == 0xDA:
            return                                           # the image data follows
        i += 2 + int.from_bytes(data[i + 2:i + 4], 'big')
    raise ValueError('a JPEG with no image')


def write_atomic(path, data):
    os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path) or '.', prefix='.tmp-')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data if isinstance(data, bytes) else data.encode())
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
