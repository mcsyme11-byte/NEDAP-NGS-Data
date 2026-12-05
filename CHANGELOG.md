<p align="center"><img src="https://raw.githubusercontent.com/mcsyme11-byte/NASA-ESA-Data-and-API-Projects/main/brand/patch/nedap-patch.svg" width="72" alt="The NEDAP mission patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Change log

## December 4, 2026 — The repository set up

- The repository's rules and format: `README.md`, `CLAUDE.md`, `LICENSE.md`, and in `docs/` the data format
  (schema 1), the privacy rules, the upload and retention rules and the sources with their checked facts.
- `dev/check_data.py`: the check before every upload (allowed file types, no picture metadata, no coordinates or pass
  times, size limits, the shape of `index.json`), with a self-test; run by GitHub on every push
  (`.github/workflows/check.yml`).
- The `data` branch, with an empty `index.json` in the published shape and a copy of the check workflow, so GitHub
  checks every push to it (the checker itself is always taken from `main`).
