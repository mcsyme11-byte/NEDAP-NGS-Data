<p align="center"><img src="ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# The NGS patch

Decided Dec 4, 2026: the NGS patch is the station's logo. This folder is its **master copy**; other copies (the
portfolio site's) are taken from here.

A companion to the NEDAP mission patch, in the same family: the same brass rim and stitching, colours, star-and-year
bottom and green inner ring, with "NEDAP · GROUND STATION" on the ring and 2026 between the stars. The centre is
original line art: a receiving dish on its mount, with its feed, taking in radio waves. It carries no "NASA" or "ESA",
no agency insignia, and nothing that could identify the station's location. The lettering is converted to outlines
from Gelasio (SIL Open Font License), so no font is needed. Each SVG carries the credit in its first line.

## Files

| File | What it is | Use it for |
|---|---|---|
| `ngs-patch.svg` | The full patch, lettering as outlines | 64 px and larger: README headers, the NGS page head, documents, print |
| `ngs-patch-1024.png`, `-512`, `-256`, `-128` | The patch as pictures, transparent background | Where an SVG can't be used (the 512 px copy for a record cover or a social card) |
| `ngs-mark.svg` (+ `ngs-mark-128.png`, `-64`) | The mark: brass ring, green inner ring and the dish, no lettering | About 32 to 63 px: icons, a repository avatar, small cards |
| `ngs-mark-small.svg` (+ `ngs-mark-small-32.png`, `-24`, `-16`) | The small mark: brass ring, the dish as a solid shape with its feed and one wave | 16 to 31 px: browser tab, footers, lists |
| `build_ngs_patch.py` | Draws the three SVGs | Run after any change to the drawing |

## Rules for every version

- Keep clear space of at least a tenth of the width.
- Don't recolour, stretch, rotate, crop or add effects.
- Never put the ring lettering back as live text.
- On the NEDAP site, the NGS patch appears only on the NGS pages (`ground-station/`); everywhere else the NEDAP patch
  is the site's logo (NEDAP `CLAUDE.md` and `docs/DESIGN.md`, "Logo and icons", decided Dec 4, 2026).

## Remaking the files

`python3 brand/build_ngs_patch.py <path to Gelasio[wght].ttf> brand` reproduces the committed SVGs byte for byte. The
PNGs are renders of the SVGs at their size, with a transparent background (any SVG renderer; rsvg-convert was used).

## Marks

© 2026 Malcolm Syme · mcsyme11@gmail.com. The NEDAP and NEDAP Ground Station (NGS) names and patches are the
developer's marks and are not covered by this repository's licence.
