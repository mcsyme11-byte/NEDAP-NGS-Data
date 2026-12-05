"""NEDAP Ground Station (NGS) patch: writes the patch and its two small marks as SVG files with no live text.

A companion to the NEDAP mission patch (brand/patch/ in the NASA-ESA-Data-and-API-Projects repository), drawn with
the same ring, colours, lettering and layout. The ring lettering is converted to outlines from Gelasio (SIL Open Font
License; the same letter widths as Georgia), so the files look the same on every device and in print. The stars are
drawn shapes. The centre symbol is original artwork drawn for this patch: a receiving dish on its mount, with its feed,
taking in radio waves. It shows no place: no skyline, mountains, landmarks or place names.

Usage:  python3 build_ngs_patch.py <path to Gelasio[wght].ttf> [output folder]
        (in the portfolio repository: python3 dev/build_ngs_patch.py <font> brand/patches)
Writes: ngs-patch.svg, ngs-mark.svg and ngs-mark-small.svg (next to this script, or in the folder given).
The PNG files are renders of these SVG files at their size, with a transparent background.

NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""
import math
import pathlib
import sys

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

HERE = pathlib.Path(__file__).resolve().parent
CREDIT = 'NEDAP Ground Station (NGS) patch · © 2026 Malcolm Syme · mcsyme11@gmail.com'

# The NEDAP patch's colours, unchanged.
NAVY_DEEP, BRASS, BRASS_DIM, BRASS_BRIGHT = '#0C1119', '#C0A062', '#7E6A45', '#E2C88E'
GREEN, CREAM, MUTED, CRATER = '#8FB996', '#EDE6D3', '#98A0AB', '#1A2333'
GRADIENT = ('<radialGradient id="ngs-g" cx="50%" cy="35%" r="70%"><stop offset="0" stop-color="#26324A"/>'
            '<stop offset="1" stop-color="#0E1520"/></radialGradient>')

# The centre symbol, on a 24-unit grid like the NEDAP asteroid: a dish tilted to the upper right (its rim a straight
# line, its bowl a parabola), the feed arm to the focus, the mount and its foot, and two waves arriving.
BOWL = 'M5.2 7.6Q5.2 18 15.6 18Z'
FEED = 'M8.1 15.1L13 10.2'
MOUNT = 'M9.4 18.6L10.6 21.2M7.2 21.2H14'
WAVES = ('M15.6 6.1A4.1 4.1 0 0 1 17.6 8.1'
         'M16.3 3.2A7.2 7.2 0 0 1 20.5 7.4')
FOCUS = (13.4, 9.8)
CENTRE = (12.85, 12.2)   # the middle of the drawing's bounds, placed on the patch's centre


def place(scale):
    return round(50 - CENTRE[0] * scale, 2), round(50 - CENTRE[1] * scale, 2)


def symbol(x, y, scale, width):
    return (f'<g transform="translate({x} {y}) scale({scale})" fill="none" stroke="{CREAM}" stroke-width="{width}" '
            f'stroke-linecap="round" stroke-linejoin="round"><path d="{BOWL}{FEED}{MOUNT}{WAVES}"/>'
            f'<circle cx="{FOCUS[0]}" cy="{FOCUS[1]}" r=".9" fill="{CREAM}" stroke="none"/></g>')


def star(cx, cy, r, rot):
    pts = []
    for i in range(10):
        a = rot + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.42
        pts.append(f'{cx + rr * math.cos(a):.3f},{cy + rr * math.sin(a):.3f}')
    return f'<polygon points="{" ".join(pts)}" fill="{MUTED}"/>'


class Ring:
    """Lays text along a circle the way SVG textPath does, as outlines (the same code as the NEDAP patch)."""

    def __init__(self, font):
        self.font = font
        self.glyphs = font.getGlyphSet()
        self.cmap = font.getBestCmap()
        self.upm = font['head'].unitsPerEm

    def advance(self, ch, size):
        return self.font['hmtx'][self.cmap[ord(ch)]][0] * size / self.upm

    def text(self, s, size, spacing, r, cx, cy, top, fill):
        adv = [self.advance(c, size) for c in s]
        total = sum(adv) + spacing * (len(s) - 1)
        out = []
        pos = -total / 2
        for ch, a in zip(s, adv):
            ang = (pos + a / 2) / r
            if top:
                phi = -math.pi / 2 + ang
                rot = phi + math.pi / 2
            else:
                phi = math.pi / 2 - ang
                rot = phi - math.pi / 2
            px, py = cx + r * math.cos(phi), cy + r * math.sin(phi)
            if ch.strip():
                pen = SVGPathPen(self.glyphs)
                k = size / self.upm
                c, sn = math.cos(rot), math.sin(rot)
                ax = -self.font['hmtx'][self.cmap[ord(ch)]][0] / 2
                tp = TransformPen(pen, (k * c, k * sn, k * sn, -k * c, px + k * c * ax, py + k * sn * ax))
                self.glyphs[self.cmap[ord(ch)]].draw(tp)
                d = pen.getCommands()
                if d:
                    out.append(f'<path d="{d}" fill="{fill}"/>')
            pos += a + spacing
        return out, total


def svg(body, label):
    return (f'<!-- {CREDIT} -->\n<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100" role="img" '
            f'aria-label="{label}"><defs>{GRADIENT}</defs>{body}</svg>\n')


def patch(ring):
    """64 px and larger: the NEDAP patch's layout with "NEDAP · GROUND STATION" on the ring."""
    parts = [f'<circle cx="50" cy="50" r="48" fill="{NAVY_DEEP}" stroke="{BRASS}" stroke-width="2.2"/>',
             f'<circle cx="50" cy="50" r="44.5" fill="none" stroke="{BRASS_DIM}" stroke-width=".8" stroke-dasharray="1.6 1.6"/>',
             f'<circle cx="50" cy="50" r="28" fill="url(#ngs-g)" stroke="{GREEN}" stroke-opacity=".7" stroke-width="1.2"/>']
    top, _ = ring.text('NEDAP · GROUND STATION', 6.0, 0.95, 36, 50, 50, True, BRASS_BRIGHT)
    year, width = ring.text('2026', 6.5, 2.0, 36, 50, 50, False, MUTED)
    parts += top + year
    for side in (-1, 1):
        ang = side * (width / 2 + 8.5) / 36
        phi = math.pi / 2 - ang
        rr = 36 - 2.4
        parts.append(star(50 + rr * math.cos(phi), 50 + rr * math.sin(phi), 2.9, -math.pi / 2 + (phi - math.pi / 2)))
    parts.append(symbol(*place(1.17), 1.17, 1.5))
    return svg(''.join(parts), 'NEDAP Ground Station (NGS) patch')


def mark():
    """About 32 to 64 px: the brass ring, the green inner ring and the dish; no lettering."""
    return svg(f'<circle cx="50" cy="50" r="47" fill="{NAVY_DEEP}" stroke="{BRASS}" stroke-width="5"/>'
               f'<circle cx="50" cy="50" r="35" fill="url(#ngs-g)" stroke="{GREEN}" stroke-opacity=".75" stroke-width="2.6"/>'
               + symbol(*place(2), 2, 1.7), 'NGS')


def mark_small():
    """16 to 24 px: the brass ring and the dish as a solid shape with its feed and one wave, since thin outlines blur at
    16 px."""
    return svg(f'<circle cx="50" cy="50" r="45" fill="url(#ngs-g)" stroke="{BRASS}" stroke-width="10"/>'
               f'<g transform="translate({place(3.2)[0]} {place(3.2)[1]}) scale(3.2)">'
               f'<path d="{BOWL}" fill="{CREAM}"/>'
               f'<path d="M10.4 12.8L13 10.2M9.6 18.4L10.8 21.2M7.4 21.2H14.2M14.6 5.2A5.4 5.4 0 0 1 18.8 9.4" fill="none" '
               f'stroke="{CREAM}" stroke-width="1.7" stroke-linecap="round"/>'
               f'<circle cx="{FOCUS[0]}" cy="{FOCUS[1]}" r="1.25" fill="{CREAM}"/>'
               f'</g>', 'NGS')


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    out = pathlib.Path(sys.argv[2]) if len(sys.argv) == 3 else HERE
    out.mkdir(parents=True, exist_ok=True)
    ring = Ring(TTFont(sys.argv[1]))
    (out / 'ngs-patch.svg').write_text(patch(ring))
    (out / 'ngs-mark.svg').write_text(mark())
    (out / 'ngs-mark-small.svg').write_text(mark_small())
    print('Wrote ngs-patch.svg, ngs-mark.svg and ngs-mark-small.svg in', out)


if __name__ == '__main__':
    main()
