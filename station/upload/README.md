<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# The upload

Written Dec 7, 2026. The program that takes the station's finished products and publishes them to this repository's
`data` branch, following [`docs/RETENTION.md`](../../docs/RETENTION.md), [`docs/FORMAT.md`](../../docs/FORMAT.md) and
[`docs/PRIVACY.md`](../../docs/PRIVACY.md). Python 3.11 or later and Pillow (both in Debian 13, the station's
system), and git. Tested on Python 3.11 with Pillow 9.4 and on Python 3.13 (Debian 13's version) with Pillow 13.

## What one run does

Started every 15 minutes by a systemd timer; runs never overlap.

1. **Collect.** Reads every new description in the inbox (below). Each is read once; one that changes is read again.
   A description that breaks the rules, or a picture that cannot be read, is skipped and reported, and the rest go on.
2. **Prepare.** Each picture is resized (longest side: GOES 1808 px, Meteor 2600 px, SSTV 1024 px), re-saved as JPEG
   from its pixels alone, so no metadata of any kind survives, and named as `docs/FORMAT.md` says. Meteor times are
   cut to the hour and ISS times to the day before anything is written. The sky camera's, the sky brightness's and
   the radar's files are read from the products folder (below).
3. **Prune** to the window of `docs/RETENTION.md` (GOES: the last 24 hours, then one a day for 7 days; Meteor: 7 days;
   SSTV: the last event and 7 days; ISS packets: 8 weeks), then to the size limit, oldest pictures first.
4. **Index.** Writes `index.json` (schema 1) field by field, so nothing internal is ever published.
5. **Check.** Runs `dev/check_data.py` on the result. If it finds anything, nothing changes, nothing is published, and
   the problems are written to `check_failed.json` in the working folder for the station's status.
6. **Publish** when something changed, and once an hour regardless (so the site sees the station online): one new
   commit with no history, holding the data and a copy of `.github/workflows/check.yml`, force-pushed to `data`. The
   `main` branch is never touched.
7. **Offline:** if GitHub cannot be reached, the data stays waiting and is retried after 2, 4, 8 ... minutes, up to an
   hour apart. Nothing is lost: what waits is the whole current data, not a list of changes.

## The inbox

Each receiving chain writes its finished products into the inbox, and describes each one with a small JSON file
written **last**, through a temporary name and a rename, so a description that exists always describes a complete
product. The upload reads only these descriptions and the pictures they name, never anything else (SatDump's product
files, which can hold the station's position, are never named). Times are UTC and end in `Z`.

| Folder | Description file | Fields |
|---|---|---|
| `goes/` | any name ending in `.json`, beside its picture | `image` (the picture's file name in the same folder), `time`, `product` (for example `full-disk-fc`), `satellite` |
| `meteor/<pass>/` | `pass.json`, in one folder per pass | `start` (used only to find the hour), `satellite` (for example `Meteor-M N2-4`), `products` (name to picture file, for example `{"rgb-221": "rgb221.png"}`) |
| `iss/sstv/` | any `.json` beside its picture | `image`, `date` (or `time`), `event` (for example `ARISS SSTV`) |
| `iss/aprs/` | one `.json` per day | `date`, `packets` (the day's count; a newer file for the same day replaces it) |
| `failed/` | one `.json` per failed pass | `time` (counted for "failed passes in 24 hours") |

Any other field is ignored and never published. Pictures may be PNG or JPEG. The upload never deletes anything in the
inbox; the full-size originals stay on the station.

## The products (since Dec 12, 2026)

The sky camera (`station/skycam/`), the sky-brightness reader (`station/skyq/`) and the meteor radar
(`station/radar/`) write their files already in the layout of `docs/FORMAT.md` to the products folder (`products`,
`~/ngs/outbox`), with no description files (Data & Publishing's handoff of Dec 11, 2026). The radar runs on the mini
PC; the camera's Pi copies its `sky/` files there every 5 minutes (`station/skycam/systemd/ngs-skycam-sync.*`).
On every run (`ngs_upload/sky.py`):

| Step | Rule |
|---|---|
| Read | only the paths `docs/FORMAT.md` names (`sky/latest.jpg`, `sky/nights/<night>/keogram.jpg`, `radar/<date>-<n>.png` ...); anything else, and names starting with a dot (files being written), is ignored |
| JSON | rewritten key by key from the format's list (others dropped), then refused if the data check would refuse it (a minute, a frequency) |
| JPEG, PNG | re-encoded from their pixels (no size change) |
| MP4 | copied as it is if under 50 MB and the data check's MP4 test passes (no tags, times or encoder settings) |
| Window | the latest frame (with its description, or neither); tonight's timelapse until the newest night's whole timelapse is as new; the last 7 nights (dated up to 8 days back) and the newest night's timelapse; 30 days of sky brightness and radar counts; 7 days of echo pictures |
| Size limit | the sky files count toward it; the oldest night's or day's pictures go first, with the other pictures |
| Publish | a changed picture under the same name and hour (the latest frame every 10 minutes) counts as a change |
| Clean | dated files older than 40 days are removed from the products folder |

A file that fails is skipped with a message; the rest are published.

## Installing on the station

Done in the bench build guide, step by step. In short, as the station's user `ngs`:

```
git clone https://github.com/mcsyme11-byte/NEDAP-NGS-Data.git ~/NEDAP-NGS-Data
sudo apt install python3-pil git
cp ~/NEDAP-NGS-Data/station/config.example.toml ~/NEDAP-NGS-Data/station/config.local.toml   # then fill it in
cd ~/NEDAP-NGS-Data/station/upload && python3 -m unittest discover -s tests                   # must pass
python3 -m ngs_upload --config ../config.local.toml --dry-run                                  # everything but the push
sudo cp systemd/ngs-upload.* /etc/systemd/system/ && sudo systemctl enable --now ngs-upload.timer
journalctl -u ngs-upload -n 50                                                                 # what it did
```

The deploy key (write access to this repository only) is made on the station and added on GitHub by the developer; it
is never copied anywhere else.

## Tests

`python3 -m unittest discover -s tests -v`, from this folder. 28 tests (`test_upload.py`, 14; `test_sky.py`, 14), with made-up products and a local
repository standing in for GitHub: names and times, metadata removal (pictures made with GPS data and text chunks),
skipped bad descriptions and unreadable pictures, paths that try to leave the inbox, the empty station, every rule of
the window, the size limit, one-commit publishing with `main` untouched, offline and back online, no push without a
change until the hourly heartbeat, the dry run, and a failed check that changes nothing; and for the products folder:
everything published and passing the check, no folder, JSON rewritten from the format's keys, a refused file skipped,
pictures re-encoded without EXIF or text chunks, a tagged video skipped, the latest frame needing its description,
other names ignored, every window, tonight giving way to the whole night, a new latest frame published, the size limit
dropping the oldest night, and the cleaning. 16 parts of the products code were broken on purpose; each is caught.
GitHub runs them on every push to `main`.
