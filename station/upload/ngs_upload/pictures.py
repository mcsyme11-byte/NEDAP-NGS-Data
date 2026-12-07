# NEDAP Ground Station (NGS) · station/upload/ngs_upload/pictures.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Preparing a picture for the web: resized, re-encoded as JPEG, with every piece of metadata removed.

Only the pixels are kept. Pillow writes no EXIF, XMP, ICC or comment unless asked to, and nothing is passed to it, so
the saved file carries none (docs/PRIVACY.md); dev/check_data.py checks the result again before any upload.
"""
import io
import os

from PIL import Image

QUALITY_FLOOR = 60


def prepare(source, dest, max_px, quality, max_bytes):
    """Writes the web copy of `source` to `dest`; returns (width, height, bytes)."""
    with Image.open(source) as im:
        im.load()
        if im.mode in ('RGBA', 'LA') or (im.mode == 'P' and 'transparency' in im.info):
            rgba = im.convert('RGBA')
            flat = Image.new('RGB', rgba.size, (0, 0, 0))
            flat.paste(rgba, mask=rgba.split()[3])
            im2 = flat
        elif im.mode == 'L':
            im2 = im.copy()
        else:
            im2 = im.convert('RGB')
    im2.thumbnail((max_px, max_px), Image.LANCZOS)
    # A brand-new image object holds no metadata from the source file.
    clean = Image.new(im2.mode, im2.size)
    clean.paste(im2)
    q = quality
    while True:
        buf = io.BytesIO()
        clean.save(buf, 'JPEG', quality=q, optimize=True)
        data = buf.getvalue()
        if len(data) <= max_bytes or q <= QUALITY_FLOOR:
            break
        q -= 10
    if len(data) > max_bytes:
        scale = (max_bytes / len(data)) ** 0.5 * 0.95
        clean = clean.resize((max(1, int(clean.width * scale)), max(1, int(clean.height * scale))), Image.LANCZOS)
        buf = io.BytesIO()
        clean.save(buf, 'JPEG', quality=QUALITY_FLOOR, optimize=True)
        data = buf.getvalue()
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + '.tmp'
    with open(tmp, 'wb') as f:
        f.write(data)
    os.replace(tmp, dest)
    return clean.width, clean.height, len(data)
