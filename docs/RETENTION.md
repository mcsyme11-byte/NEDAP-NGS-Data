<p align="center"><img src="../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Uploads and retention

Decided Dec 4, 2026: the data goes to this separate repository, provided the transfer is handled well. These rules
say how.

## Why the data branch is rebuilt, not added to

Deleting a file in Git does not remove it from the history, so a branch that gains pictures every day grows without
limit even when old pictures are deleted. The `data` branch therefore never keeps history: each upload replaces it with
a single new commit that holds only the current data. Old pictures leave the repository completely. The `main` branch
(documents, checks, software) keeps its history as usual.

## Each upload

1. **After each pass or batch, not each file.** The station collects new results and uploads them together: at most
   once every 15 minutes for GOES, and once after each Meteor pass or SSTV event. The site's copy of `index.json`
   is cached for about 5 minutes by GitHub, so more frequent uploads would not be seen sooner.
2. **Prepared for the web.** Pictures are resized for the site and re-encoded with all metadata removed
   (`docs/PRIVACY.md`). The full-size originals stay on the station.
3. **Pruned to the window** (below), then `index.json` is rewritten to list exactly the files present.
4. **Checked.** `python3 dev/check_data.py <folder>` must pass. If it fails, nothing is pushed and the previous
   data stays published.
5. **Pushed as one commit** to the `data` branch (a forced push of a single-commit branch), with a copy of
   `.github/workflows/check.yml` from `main`, because GitHub runs a check only on a branch that holds the workflow file.
   The `main` branch is never force-pushed.
6. **Queued when offline.** If the internet or GitHub cannot be reached, the batch waits in a queue on the station and
   is retried with increasing waits. A batch is removed from the queue only after GitHub has accepted it, so nothing
   is lost; each file's name includes its time, so a retried batch never creates duplicates.

## The window

| Data | Kept on the `data` branch |
|---|---|
| GOES full-Earth pictures | For each published product: the last 24 hours at the site's display size, and one picture per day for the last 7 days |
| Meteor pictures | The last 7 days of passes |
| ISS SSTV pictures | The last ARISS event, plus the last 7 days |
| ISS packet counts | The last 8 weeks (numbers only) |
| Sky camera (since Dec 11, 2026) | The latest frame and its description; tonight's timelapse (the last hour) until the morning's whole-night timelapse replaces it; each night's keogram, star trails and meteor counts for the last 7 nights; the whole-night timelapse for the last night only |
| Sky brightness | The hourly values of the last 30 days (one small JSON file a day) |
| Meteor radar | The hourly counts of the last 30 days; the day's five strongest echoes, as pictures, for the last 7 days |
| SatNOGS | No copies: links to the observations on the SatNOGS network |
| Station status | The current state only |

## GOES products published

Decided Dec 8, 2026 (the developer asked for as many as the limits allow): the full-disk pictures of all seven ABI
bands that GOES HRIT carries, every 30 minutes (NOAA OSPO, Dec 8, 2026), and the false-colour picture (made by the
station's decoder since Dec 8, 2026), which is the site's main picture.

| Product | ABI band | Shows |
|---|---|---|
| `full-disk-ch02` | 2, red visible (0.64 µm) | The sharpest picture, by day only; the night side is dark |
| `full-disk-ch07` | 7, shortwave infrared (3.9 µm) | Fog, low cloud and fires |
| `full-disk-ch08` | 8, upper-level water vapour (6.2 µm) | Moisture and jet streams high in the atmosphere |
| `full-disk-ch09` | 9, mid-level water vapour (6.9 µm) | Moisture in the middle of the atmosphere |
| `full-disk-ch13` | 13, clean longwave infrared (10.3 µm) | Clouds day and night; the default picture |
| `full-disk-ch14` | 14, longwave infrared (11.2 µm) | Clouds and cloud-top temperature |
| `full-disk-ch15` | 15, "dirty" longwave infrared (12.3 µm) | Dust, ash and low-level moisture |
| `full-disk-fc` | 2 and 13 combined | The false-colour picture, the main one: band 2 as red and green, band 13 as blue; high cloud white, low cloud pale yellow, land tan, sea dark, the night side's clouds blue |

**Not published:** the mesoscale pictures (`meso-1-chNN`, `meso-2-chNN`). Their areas are moved by NOAA from day to day,
and the eight full-disk products already use most of the space.

**Space (estimate, Dec 8, 2026).** Each product keeps up to 48 pictures from the last 24 hours plus 6 daily pictures,
about 54 files of roughly 0.3–0.45 MB at 1808 px: about 20 MB per product and about 160 MB for all eight, leaving
room under the 290 MB the upload keeps for Meteor passes (about 60–70 MB for 7 days) and SSTV. The estimate is
replaced with measured sizes after the first week of uploads; if the total nears the limit, the oldest pictures are
removed first, and the developer decides whether to drop a product or shorten its window.

**The sky camera and the radar (estimate, Dec 11, 2026).** A night's keogram and star trails are about 1 MB together
(7 MB for 7 nights); a whole-night timelapse is likely tens of MB (about 3,000 frames at 25 a second, H.264), to be
measured on the first nights; the radar's 35 echo pictures and the daily JSON files are under 3 MB. With the GOES
products (about 160 MB) and the Meteor passes (60 to 70 MB), the total may come close to the limit: after the first
week the sizes are measured and the developer decides whether to shorten a window or drop a product.

**Size limits** (checked by `dev/check_data.py`): at most 5 MB per file (a timelapse 50 MB) and 300 MB for the whole
`data` branch. When a limit would be passed, the oldest pictures are removed first.

The window and the limits can be changed by the developer; any change is recorded here and in `CHANGELOG.md`.
