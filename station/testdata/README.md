<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Test recordings

The recordings and reference files the station's own decoders are tested on (test levels 2 and 3 in
`station/RESEARCH.md`). They are **never committed** (`.gitignore` refuses `*.iq`, `*.raw` and `*.wav`): each is
listed here with where it comes from, its licence and its checksum, and downloaded when needed. Recordings made by the
station itself are kept on the station; any that could reveal where it is (for example by which aircraft or
transmitters they hear) are never shared.

| File | For | Source | Licence | SHA-256 | Checked |
|---|---|---|---|---|---|
| `modes1.bin` | ADS-B (2 MHz, cu8) | GitHub antirez/dump1090, `testfiles/modes1.bin` | BSD-3-Clause | `3a33e160…60d5fb3094` | Dec 7, 2026 |
| `meteor-n2-4-2.4s.cu8` | Meteor LRPT: 2.4 s of a real Meteor-M N2-4 pass (Nov 21, 2026), 1.024 MS/s, the signal 150 kHz above the tuned frequency | GitHub RodeanAzari/ccsds-meteor-lrpt-receiver, `data/samples/`, commit `7893738e` (© 2026 Rodean Azari) | MIT | `9773c9ab…c3c8dd3314b1` | Dec 8, 2026 |
| `meteor-n2-4-satdump.cadu` | SatDump 1.2.2's 20 frames from that recording, to compare ours with | the same | MIT | `76a09ecd…444b87a15` | Dec 8, 2026 |

`python3 station/testdata/fetch.py` downloads them and checks each checksum (the full checksums are in the
script). Tests that need a recording are skipped when it is not here.

Candidates found Dec 7, 2026, each to be checked (licence and checksum) before it is added:

- APRS: WA8LMF's TNC Test CD (wa8lmf.net; terms to confirm).
- GOES: NOAA's sample HRIT/EMWIN `.lrit` files (noaasis.noaa.gov, "Sample Imagery HRIT/EMWIN").
- SGP4: Vallado's verification files `SGP4-VER.TLE` and `tcppver.out` (distributed with python-sgp4, MIT); a small
  part is copied into `station/passes/tests/` with its source named.
