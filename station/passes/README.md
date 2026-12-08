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
| `ngs_passes/schedule.py` | The schedule: which radio records which pass, by the rules below; the schedule file; the `[schedule]` settings |
| `ngs_passes/runner.py` | Keeps to the schedule: starts each recording's command, stops it, then starts its decode command in the background |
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
python3 -m ngs_passes schedule --config ../config.local.toml --hours 24     plan, write and show the schedule
python3 -m ngs_passes run --config ../config.local.toml                     keep to it, day and night
```

The settings it reads are in `station/config.example.toml` (`[passes]`) and the station's position in a
`[station]` table that exists only in the local file. The position is never printed or written anywhere else.
**The `list` output stays on the station:** times to the second with directions are enough to work out where the
station is, so it is never pasted into a published log, issue, page or handoff.

## The schedule (written Dec 8, 2026)

A **chain** is one kind of recording on one radio (`[[schedule.chain]]` in the settings; `config.example.toml`
shows them): its satellites and their frequencies, its minimum elevation, a margin before the rise and after the set,
the shortest recording worth making, a priority, and the commands that record and then decode. An **event** is an
announced period (an ARISS SSTV event, `[[schedule.event]]`, kept by hand) inside which an `events_only` chain records.

The rules, each radio recording one thing at a time:

1. the higher priority goes first (SSTV during an event before the packet listening on the same radio);
2. then the higher pass (a stronger, longer signal);
3. then the earlier one.

Each pass, in that order, gets the stretch of its window (rise to set, widened by the margin, cut to the event) that
nothing already planned on its radio uses and that holds the most of the pass itself; if that holds less of the pass
(rise to set, not the margins) than the chain's shortest recording, it is dropped and the reason kept. Example: Meteor-M N2-3 at 30° from 12:00 to 12:12 and N2-4 at 70° from 12:08 to 12:20 on
one radio: N2-4 is recorded whole, N2-3 from 12:00 to 12:08 ("shortened: the radio is busy with N2-4").

`run` plans again every hour (fetching elements when due), starts each recording when its time comes and stops it at
the end, then starts its decode command in the background so the radio is free. Each command runs in a process group
of its own, and the whole group is stopped (SIGTERM, then SIGKILL after 10 s), so nothing it started can keep the
radio; a process that will not die even then is noted and left, never waited for. A decode still running after the
chain's `decode_timeout_s` (default an hour) is stopped the same way. All times, in commands and folder names too, are
UTC, whatever zone an event was written in.
Each recording gets a folder, `<recordings>/<chain>/<start>-<satellite>/`, with `recording.json` (as planned, then
what happened, exit codes included), `record.log` and `decode.log`. Commands are split into words before their
placeholders are filled in, and no shell is used unless a chain asks for one (`sh -c '...'`). After a restart, a
recording already under way starts at once if enough of it is left, with `{seconds}` the time left. A pass is never
recorded twice: a new plan's recording is left out if one of the same chain and satellite already made or under way
overlaps it in time, however its predicted times moved.

Nothing that goes wrong with one recording (a full disk, a deleted folder, a command that cannot start or that fails)
stops the runner: it is printed (`journalctl -u ngs-schedule`), noted in `recording.json` where it can be, and the
next recording goes ahead; stopping the service stops every recording under way within a second or two. A failed pass
(the recording or its decode failed, or the decoder found nothing: exit 3) is reported to the upload's inbox
(`<inbox>/failed/`, the `inbox` setting), which counts it in the station's status; `report_failed = false` in
`[schedule]` turns that off. `systemd/ngs-schedule.service` keeps `run` going (installed at the bench build).

A radio may also have an **idle command** (`[schedule.idle]`), for listening while it is free: radio 3's ISS packet
listening outside the SSTV recordings that need the same radio. It runs whenever its radio has no recording under way
or starting within 15 s; it is stopped (its whole process group) before a recording on its radio and started again
afterwards, and if it ends by itself it is started again 30 s later. Recordings on other radios do not touch it
(tested: it gives way and comes back, stays off during the recording, frees the radio before a recording already due
starts, and restarts after ending). If it will not die when stopped, its radio counts as held: no recording starts on
it (each is reported as a failed pass) and no second idle command, until it is gone. Its radio must be one a chain
uses, and `{radio}` is its only placeholder (a misspelt name would otherwise keep the radio during recordings).

The record and decode commands are set at the bench build, once each radio is tested; until then the chains in the
settings stay commented out. **The schedule file and the recording folders stay on the station**, like the `list`
output: pass times to the second with their elevations, over several passes, could narrow down where it is.

Checked (Dec 8, 2026; `tests/test_schedule.py`, 22 tests): the rules on made-up passes (the higher pass whole and the
other shortened or dropped, the longer free stretch kept, margins, minimum elevations, separate radios, events and
priority); the file (read back the same; no position words in it); the settings (unknown placeholders, stray braces,
two chains of one name and events of no chain refused); the runner with real commands and a simulated clock
(placeholders filled, one word per folder, stopped and decoded, exit codes kept, not started twice, a restart in the
middle of a pass, a command that cannot start, one that ignores SIGTERM and is killed); and a day of Meteor-M N2-4
passes over Greenwich from real elements. An independent review (Dec 8, 2026) found ten defects, all fixed, each with
a test: a file error (a full disk, a deleted folder) could stop the runner with recordings left running; a command's
child process outlived its stop; an event written with a time zone gave local times labelled UTC; a process that
would not die could hang the runner; planning followed the wall clock; placeholders such as `{mode[0]}` or an
unclosed quote passed the settings check; the second part of a pass split by two events was lost; a recording could
be made only of a pass's margin; a pass whose predicted times moved could be recorded again; and a decode had no time
limit. The parts were then broken on purpose again (see the change log for the count).
