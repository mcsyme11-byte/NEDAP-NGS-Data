<p align="center"><img src="../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Station software

Not written yet; its research and design are in [`DESIGN.md`](DESIGN.md) (Dec 6, 2026). The software that runs on the
station computer (a Raspberry Pi 5) will live here:

- the receiving set-up for each of the four radios (GOES full time; Meteor; the ISS; SatNOGS), with SatDump and the SatNOGS
  client;
- the upload: collect, prepare (resize, strip metadata), prune, check with `dev/check_data.py`, push to the `data`
  branch, queue and retry when offline (`docs/RETENTION.md`);
- the station's status for `index.json`.

Settings that differ per station, including anything that holds the station's position (which the receiving software
needs), stay in `station/config.local.*` on the station only. That pattern is in `.gitignore` and is never committed.
