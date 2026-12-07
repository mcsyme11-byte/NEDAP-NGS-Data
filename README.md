<p align="center"><img src="brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# NEDAP-NGS-Data

Data received by the **NEDAP Ground Station (NGS)** for the
[NASA and ESA Data Projects](https://github.com/mcsyme11-byte/NASA-ESA-Data-and-API-Projects) site (NEDAP).

The NEDAP Ground Station (NGS) is a receiving station built by the developer. It receives signals broadcast for the
public and publishes what it receives here, beside the agencies' data on the NEDAP site. It adds to the site's sources
and replaces none of them.

| Signal | Satellite | Band | Published here |
|---|---|---|---|
| HRIT full-Earth pictures and EMWIN bulletins | GOES-18 or GOES-19 (chosen after the sky check) | 1694.1 MHz (L-band) | Recent full-Earth pictures |
| LRPT weather pictures | Meteor-M N2-3 and N2-4 | 137 MHz | Pictures of recent passes |
| ISS SSTV pictures | ISS, during announced ARISS events | 145.800 MHz | Pictures received during events |
| ISS packet radio (APRS) | ISS | 145.825 MHz | Counts only, never the messages |
| Amateur and CubeSat telemetry | Many, through SatNOGS | About 435–438 MHz (UHF) | Links to the station's public SatNOGS observations |

Status: **planned** (decided Dec 4, 2026). The station is not built yet; this repository holds the format, the rules,
the checks that every upload must pass, the station's upload software and the build guides.

## How the repository is organised

There are two branches:

- **`main`**: the documents, the format, the checks and the station's software (`station/`; the upload written
  Dec 7, 2026). Its history is kept.
- **`data`**: the published data only (`index.json` and the files it lists). The station rebuilds this branch as a
  single commit on every upload, so its size stays bounded and old pictures leave the repository entirely
  (`docs/RETENTION.md`).

The NEDAP site reads `index.json` from the `data` branch:
`https://raw.githubusercontent.com/mcsyme11-byte/NEDAP-NGS-Data/data/index.json`

| Document | What it holds |
|---|---|
| [docs/FORMAT.md](docs/FORMAT.md) | The layout of the `data` branch and the fields of `index.json` |
| [docs/PRIVACY.md](docs/PRIVACY.md) | What is never published: the station's location in any form, and messages addressed to people |
| [docs/RETENTION.md](docs/RETENTION.md) | How uploads are made and how old data is removed |
| [docs/SOURCES.md](docs/SOURCES.md) | Each signal's frequency, status, terms and credit, with the reference and the date checked |
| [docs/build/](docs/build/README.md) | The build guides, step by step with a check at each step (guide 1, the bench build, written Dec 7, 2026) |
| [LICENSE.md](LICENSE.md) | The licence of the code and the terms of each kind of data |
| [CHANGELOG.md](CHANGELOG.md) | Every change |

## The check before every upload

`python3 dev/check_data.py <folder>` checks a copy of the `data` branch before it is pushed: only the allowed file
types, no metadata in pictures, no coordinates in data files, the size limits and the shape of `index.json`. The
station runs it before every upload, and GitHub runs it on every push to either branch
(`.github/workflows/check.yml`). A failing check stops the upload; the previous data stays published.

## Credits

NEDAP Ground Station (NGS) and NEDAP are the developer's projects: © 2026 Malcolm Syme · mcsyme11@gmail.com. The data
received from each satellite is credited to its operator, as listed in [docs/SOURCES.md](docs/SOURCES.md). The project
is not endorsed by NASA, ESA, NOAA, Roshydromet, Roscosmos, the Libre Space Foundation or ARISS.
