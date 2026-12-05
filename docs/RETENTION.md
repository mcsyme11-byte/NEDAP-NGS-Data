<p align="center"><img src="https://raw.githubusercontent.com/mcsyme11-byte/NASA-ESA-Data-and-API-Projects/main/brand/patch/nedap-patch.svg" width="72" alt="The NEDAP mission patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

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
| GOES full-Earth pictures | The last 24 hours at the site's display size, and one picture per day for the last 7 days |
| Meteor pictures | The last 7 days of passes |
| ISS SSTV pictures | The last ARISS event, plus the last 7 days |
| ISS packet counts | The last 8 weeks (numbers only) |
| SatNOGS | No copies: links to the observations on the SatNOGS network |
| Station status | The current state only |

**Size limits** (checked by `dev/check_data.py`): at most 5 MB per file and 300 MB for the whole `data` branch. When a
limit would be passed, the oldest pictures are removed first.

The window and the limits can be changed by the developer; any change is recorded here and in `CHANGELOG.md`.
