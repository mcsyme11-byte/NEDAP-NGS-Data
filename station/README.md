<p align="center"><img src="../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Station software

Its research and design are in [`DESIGN.md`](DESIGN.md) (Dec 6, 2026). The research for the project's own programs, how they are tested and the plan awaiting
approval are in [`RESEARCH.md`](RESEARCH.md) (Dec 7, 2026). The software that runs on the station computer
(a mini PC running Debian, decided Dec 7, 2026) lives here. **Written:** the upload, [`upload/`](upload/README.md) (Dec 7, 2026), with its tests.
**Still to write:**

- the receiving set-up for each of the four radios (GOES full time; Meteor; the ISS; SatNOGS), with SatDump and the SatNOGS
  client;
- the station's status for `index.json`.

The upload's settings are described in [`config.example.toml`](config.example.toml). Settings that differ per
station, including anything that holds the station's position (which the receiving software needs), stay in
`station/config.local.*` on the station only. That pattern is in `.gitignore` and is never committed.
