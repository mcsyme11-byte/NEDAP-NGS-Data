<p align="center"><img src="brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Instructions for Claude working in this repository

This repository holds the data published by the **NEDAP Ground Station (NGS)**, part of the developer's NASA and ESA
Data Projects (NEDAP; https://github.com/mcsyme11-byte/NASA-ESA-Data-and-API-Projects). 
Since Dec 7, 2026 the station has its own Claude Project, **NEDAP Ground Station (NGS)**, with six chats: **NGS
General** (plans, budget, orders, emails, documents, coordination), **Build & Install** (the bench build, the mast, the
wall entry, the shelf, hardware faults), **Station Software** (the mini PC, the project's own decoders, scheduling,
the camera and radar code), **Data & Publishing** (this data repository, the NGS page on the site, sources, the
ISED and licence questions), and **Repo/Files Maintenance** (the checks and upkeep of the NGS repositories and the laptop copy, on the
developer's instructions; added Dec 7, 2026), and **Finance** (funding and grants for the station; added Dec 10, 2026). Each works only on its own part; anything else goes to the owning chat as a handoff.

**Keeping everyone in step (decided Dec 7, 2026):** handoffs between the NGS chats and the NEDAP project's chats
go in the NEDAP repository's `docs/handoffs/` (rules in its README, "Keeping NEDAP and NGS in step"); handoffs
between NGS chats that mention anything private go in `NEDAP-NGS-Private/handoffs/`. The receiver marks each one
Received and Done. The plan and the to-do list are in section 7 of the NEDAP repository's `docs/ROADMAP.md` and the
private `TODO.md`. Start every chat by reading the handoffs addressed to it in both places, then this repository's
`README.md` and `docs/`.

## Standing rules

- When the developer asks a question, answer it only. Build or change nothing until he says go.
- **Be proactive (decided Dec 12, 2026 by the developer).** Every reply ends with "**What I need from you:**".
  When the chat has work it could do (a new handoff's to-do list, a follow-up, a fix it found), it says so on that
  line and asks for the go there, even when the developer only asked a question; it never waits to be asked what is
  left. When a handoff is sent, the reply gives a ready-to-paste message for each receiving chat.
- **The station's location is never published**, in any form, on either branch, in commit messages or in documents
  (`docs/PRIVACY.md`). Meteor and ISS times carry the date and hour only. **One dated exception (decided Dec 11, 2026
  by the developer):** the sky camera's pictures are published, accepting that the station's latitude can be worked
  out from the stars or the Sun's path; they are not a mistake. Nothing else about the place is published, the 20°
  horizon mask stays, and their times carry the date and hour only (`docs/PRIVACY.md`, "Sky camera pictures").
- **Only signals broadcast for the public are published**; ISS packet radio as counts only.
- **No secrets.** The station's key lives only on the station.
- **Two branches:** `main` (documents, checks, software; history kept, never force-pushed) and `data` (published data;
  rebuilt as one commit on every upload, `docs/RETENTION.md`).
- **Every upload passes** `python3 dev/check_data.py <folder>`. A finding the check let through is added to the check
  in the same change.
- Facts about signals and sources come from the operators and credible references, recorded with their date in
  `docs/SOURCES.md`; anything unconfirmed is marked "to confirm" and is not written on the site.
- The credit "© 2026 Malcolm Syme · mcsyme11@gmail.com" is on every document and file of code (first comment line in
  code; the header line in Markdown). The NGS patch (`brand/ngs-patch.svg`, master copy in `brand/`) heads every
  document; its rules are in `brand/README.md`.
- Documents are written in a professional tone, as project documentation; decisions are recorded as dated facts.
- After every finished, checked change: commit with a short plain-English message starting "NGS:", push, and update
  `CHANGELOG.md` here and the NGS items in the NEDAP repository's `docs/ROADMAP.md`.
