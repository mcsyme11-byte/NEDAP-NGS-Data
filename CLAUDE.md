<p align="center"><img src="https://raw.githubusercontent.com/mcsyme11-byte/NASA-ESA-Data-and-API-Projects/main/brand/patch/nedap-patch.svg" width="72" alt="The NEDAP mission patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Instructions for Claude working in this repository

This repository holds the data published by the **NEDAP Ground Station (NGS)**, part of the developer's NASA and ESA
Data Projects (NEDAP; https://github.com/mcsyme11-byte/NASA-ESA-Data-and-API-Projects). It is looked after by the
**Ground Station (NGS)** chat. The plan, the decisions and the to-do list are in the NEDAP repository: the handoffs of
Dec 4, 2026 in `docs/handoffs/` and section 7 of `docs/ROADMAP.md`. Start every chat by reading them, then this
repository's `README.md` and `docs/`.

## Standing rules

- When the developer asks a question, answer it only. Build or change nothing until he says go.
- **The station's location is never published**, in any form, on either branch, in commit messages or in documents
  (`docs/PRIVACY.md`). Meteor and ISS times carry the date and hour only.
- **Only signals broadcast for the public are published**; ISS packet radio as counts only.
- **No secrets.** The station's key lives only on the station.
- **Two branches:** `main` (documents, checks, software; history kept, never force-pushed) and `data` (published data;
  rebuilt as one commit on every upload, `docs/RETENTION.md`).
- **Every upload passes** `python3 dev/check_data.py <folder>`. A finding the check let through is added to the check
  in the same change.
- Facts about signals and sources come from the operators and credible references, recorded with their date in
  `docs/SOURCES.md`; anything unconfirmed is marked "to confirm" and is not written on the site.
- The credit "© 2026 Malcolm Syme · mcsyme11@gmail.com" is on every document and file of code (first comment line in
  code; the header line in Markdown). The NEDAP mission patch heads the documents until the NGS logo is set up.
- Documents are written in a professional tone, as project documentation; decisions are recorded as dated facts.
- After every finished, checked change: commit with a short plain-English message starting "NGS:", push, and update
  `CHANGELOG.md` here and the NGS items in the NEDAP repository's `docs/ROADMAP.md`.
