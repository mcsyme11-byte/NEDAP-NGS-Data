<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Pass prediction

Written Dec 7, 2026, for NGS (`station/RESEARCH.md`, section 3). It finds when each satellite the station follows
passes over, from public orbital elements, with the project's own SGP4. Python 3.11 or later; standard library only.

**Test:** from `station/passes`, `python3 -m unittest discover -s tests -v` (or `python3 station/run_tests.py passes`
from the repository). With `python3-sgp4` and Skyfield installed, three more tests compare against them; without
them those three are skipped.

## What each part does

| File | What it does |
|---|---|
| `ngs_passes/elements.py` | Reads orbital elements: CelesTrak's OMM files (CSV or JSON) and two-line element sets (TLE), checksums and the "Alpha-5" catalogue numbers included |
| `ngs_passes/sgp4.py` | SGP4, written from Vallado et al., "Revisiting Spacetrack Report #3" (AIAA 2006-6753), WGS-72. Near-Earth orbits only (period under 225 minutes, which covers every satellite the station follows); a deep-space orbit is refused, not guessed |
| `ngs_passes/frames.py` | From the orbit position to the direction from the station: sidereal time (IAU-82), Earth-fixed coordinates, azimuth, elevation, range and range rate (for Doppler) |
| `ngs_passes/passes.py` | The passes above a minimum elevation: rise, highest point and set, found to 0.1 s |
| `ngs_passes/celestrak.py` | Downloads elements following CelesTrak's usage policy: each satellite at most once every 2 hours; any answer other than 200 stops downloading (30 minutes after a server error; until a person checks after anything else); a failure never loses the last good elements |
| `ngs_passes/__main__.py` | The command line, below |

## How it was checked (Dec 7, 2026)

- **SGP4:** all 158 near-Earth results published with the model (Vallado's `tcppver.out`) agree to within 0.00001 m
  in position; the four decay cases fail at the same step with the same error code as the reference. Against
  python-sgp4 (the reference C++ code) for nine kinds of orbit, including both low-perigee drag branches.
- **Directions and passes:** against Skyfield, a separate library, over two days: elevation and azimuth within
  0.001°, range within 0.02 km, range rate within 0.001 km/s, every rise, highest point and set within 1 s.
- **The tests themselves:** each check was broken on purpose (constants, signs, branches, tolerances, the 2-hour
  rule) to confirm a test fails.

Not yet allowed for: UT1-UTC and polar motion (under a second at the station); the elements' own age, which matters
far more: elements more than a few days old can put a pass seconds to minutes out, so the command warns past 7 days.

## Command line

Run from `station/passes`, with the station's settings file (`station/config.local.toml`, on the station only):

```
python3 -m ngs_passes fetch --config ../config.local.toml
python3 -m ngs_passes list  --config ../config.local.toml --hours 24 --min-elevation 15
```

The settings it reads are in `station/config.example.toml` (`[passes]`) and the station's position in a
`[station]` table that exists only in the local file. The position is never printed or written anywhere else.
**The `list` output stays on the station:** times to the second with directions are enough to work out where the
station is, so it is never pasted into a published log, issue, page or handoff.

## Still to write

- The scheduler: from the passes of every chain, a schedule the receiving programs follow, with conflicts settled by
  rule. It waits until the chains' own settings are decided at the bench build, since those may change.
