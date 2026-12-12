<p align="center"><img src="../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Data format (schema 1)

Decided Dec 4, 2026. The `data` branch holds only `index.json` and the files it lists. The NEDAP site reads
`index.json` first and then only the files named in it.

## Layout of the `data` branch

```
index.json
goes/        full-Earth pictures: goes/<YYYYMMDDTHHMMZ>-<product>.jpg
meteor/      pass pictures:       meteor/<YYYYMMDDTHH>Z-<satellite>-<product>.jpg
iss/sstv/    SSTV pictures:       iss/sstv/<YYYYMMDD>-<event>-<n>.jpg
sky/         the sky camera and the sky-brightness sensor (added Dec 11, 2026):
             sky/latest.jpg, sky/latest.json, sky/tonight.mp4,
             sky/nights/<YYYY-MM-DD>/keogram.jpg, startrails.jpg, timelapse.mp4, meteors.json,
             sky/brightness/<YYYY-MM-DD>.json
radar/       the meteor radar (added Dec 11, 2026):
             radar/<YYYY-MM-DD>.json, radar/<YYYY-MM-DD>-<1 to 5>.png and .json
```

- File names use UTC. Meteor and ISS names carry only the date and hour (`docs/PRIVACY.md`, rule 1).
- Allowed file types: `.json`, `.jpg`, `.png`, `.webp`, and `.mp4` under `sky/` only. Anything else is refused by
  `dev/check_data.py`, and so is any file under `sky/` or `radar/` not named above.
- Paths in `index.json` are relative to the branch root.

## index.json

```json
{
  "schema": 1,
  "station": "NEDAP Ground Station (NGS)",
  "updated": "2026-12-20T17:45:00Z",
  "status": {
    "online": true,
    "last_upload": "2026-12-20T17:45:00Z",
    "failed_passes_24h": 0
  },
  "goes": {
    "satellite": "GOES-18",
    "pictures": [
      { "time": "2026-12-20T17:30:00Z", "product": "full-disk-ch13", "file": "goes/20261220T1730Z-full-disk-ch13.jpg",
        "width": 1808, "height": 1808, "bytes": 412345 }
    ]
  },
  "meteor": {
    "passes": [
      { "hour": "2026-12-20T16", "satellite": "Meteor-M N2-4",
        "pictures": [ { "product": "rgb-221", "file": "meteor/20261220T16Z-m2-4-rgb-221.jpg",
                        "width": 1568, "height": 2600, "bytes": 803211 } ] }
    ]
  },
  "iss": {
    "aprs_weeks": [ { "week_start": "2026-12-14", "packets": 37 } ],
    "sstv": [ { "date": "2026-12-18", "event": "ARISS SSTV", "file": "iss/sstv/20261218-ariss-1.jpg" } ]
  },
  "satnogs": { "observations": [] },
  "credits": {
    "goes": "NOAA",
    "meteor": "Roshydromet / Roscosmos",
    "iss": "ARISS",
    "satnogs": "SatNOGS / Libre Space Foundation, CC BY-SA 4.0"
  }
}
```

The values above are made-up examples. Product names follow the receiving software.

**GOES product names** (fixed Dec 8, 2026): `full-disk-chNN`, where `NN` is the two-digit ABI band, and `full-disk-fc`
for the false-colour picture. The station's decoder also names mesoscale pictures `meso-1-chNN` and `meso-2-chNN`;
those are not published. Which products are published is set in `docs/RETENTION.md`, and `dev/check_data.py` refuses
any other.

| Field | Rule |
|---|---|
| `schema` | `1`. A change that breaks readers raises it, and the NEDAP page is updated in the same change. |
| `updated`, `last_upload`, GOES `time` | UTC, ISO 8601, ending in `Z`. |
| Meteor `hour` | UTC date and hour only (`YYYY-MM-DDTHH`). |
| ISS `date`, `week_start` | UTC date only. |
| `status.online` | `false` when the station has not uploaded for more than 2 hours (set by the reader from `last_upload`; the station writes `true`). |
| `satnogs.observations` | Links to observations on network.satnogs.org, added once the developer decides whether the site names the station (`docs/PRIVACY.md`). |
| Never present | Any coordinate, locator, address, place name, pass start or end time, or pass prediction. `dev/check_data.py` refuses them. |

An empty station publishes the same shape with empty lists and `"updated": null`.

## The sky camera, the sky brightness and the meteor radar (added Dec 11, 2026)

Written by the station's own programs (`station/skycam/`, `station/skyq/`, `station/radar/`, each README describing
its files) and published as they are. Every time is the UTC date and hour only (`2026-12-20T03`), every day a date
(`2026-12-20`); a night is named by the local date of its evening. No file names a position, a frequency, a channel or
a minute: `dev/check_data.py` refuses any key not listed below in these files, any time finer than the hour, and any
key or value naming a frequency (the radar's `offset_hz`, relative to the channel's middle, is the one exception). The
sky camera's pictures are the dated exception of `docs/PRIVACY.md` ("Sky camera pictures").

In `index.json` (new keys of schema 1; readers that do not know them ignore them):

```json
"sky": {
  "latest": { "file": "sky/latest.jpg", "time": "2026-12-20T03" },
  "tonight": { "file": "sky/tonight.mp4" },
  "nights": [ { "night": "2026-12-19", "keogram": "sky/nights/2026-12-19/keogram.jpg",
                "startrails": "sky/nights/2026-12-19/startrails.jpg",
                "timelapse": "sky/nights/2026-12-19/timelapse.mp4",
                "meteors": "sky/nights/2026-12-19/meteors.json" } ],
  "brightness": [ { "date": "2026-12-20", "file": "sky/brightness/2026-12-20.json" } ]
},
"radar": {
  "days": [ { "date": "2026-12-20", "file": "radar/2026-12-20.json",
              "echoes": [ { "image": "radar/2026-12-20-1.png", "file": "radar/2026-12-20-1.json" } ] } ]
}
```

`latest`, `tonight` and `timelapse` are `null` or left out when there is none.

| File | Keys |
|---|---|
| `sky/latest.json` | `time` (date and hour), `exposure_s`, `gain`, `mode` (`day` or `night`), `moon` (its phase), `moon_illuminated` (0 to 1) |
| `sky/nights/<night>/meteors.json` | `night`; `hours`: `hour`, `meteors`, `minutes_watched` |
| `sky/brightness/<date>.json` | `date`, `unit` (`mag/arcsec2`), `estimate` (always `true`), `limit` (20.0); `hours`: `hour`, `readings`, `moon_up`, and `value` or `darker_than` (a reading past the limit is "darker than 20", never a number; `docs/SOURCES.md`) |
| `radar/<date>.json` | `date`; `hours`: `hour`, `meteors`, `long_echoes` (echoes over 10 s, not meteors), `minutes_listened` |
| `radar/<date>-<n>.json` | `image`, `hour`, `duration_s`, `peak_db`, `seconds_per_pixel`, `offset_hz` (`[lo, hi]` relative to the channel's middle), `colour_db` |

Pictures and videos: JPEGs with the JFIF header only; PNGs with no text, time or EXIF chunks; MP4s (H.264) with no
tags, zero creation and change times and no encoder version or settings (an empty tag list and ffmpeg's generic
stream label "Lavc libx264" are allowed). A timelapse may be up to 50 MB; every other file 5 MB.
