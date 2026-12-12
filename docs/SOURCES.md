<p align="center"><img src="../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Sources

Approved by the developer on Dec 4, 2026: NOAA (GOES), Roshydromet/Roscosmos (Meteor), SatNOGS and ARISS. Facts
come from the operators and other credible, widely used references (WMO OSCAR, the SatNOGS database, manufacturers'
datasheets), each with the date it was checked. A fact marked **to confirm** is checked before it is written on the site.
Meteor frequencies change at short notice, so they are checked again before each change to the site.

## Signals

| Signal | Facts | Reference | Checked |
|---|---|---|---|
| GOES-18 (GOES-West) HRIT/EMWIN | Geostationary at 137° W; operational GOES-West since Jan 4, 2023; HRIT/EMWIN downlink 1694.1 MHz, 927 kbps | WMO OSCAR, GOES-18 (space.oscar.wmo.int/satellites/view/goes_18); NOAA GOES-R, "GOES-18 Post-Launch Testing and Transition to Operations" (137.0° W) | Dec 4, 2026 |
| GOES-19 (GOES-East) HRIT/EMWIN | Geostationary at 75.2° W; operational GOES-East since Apr 7, 2025 (replacing GOES-16); HRIT/EMWIN downlink 1694.1 MHz | WMO OSCAR, GOES-19 (last updated 2025-11-17); NOAA OSPO, "HRIT/EMWIN" and the operational declaration of Apr 7, 2025 | Dec 7, 2026 |
| Meteor-M N2-4 LRPT | Operational (launched Feb 29, 2024; end of life 2029 or later). LRPT on 137.900 MHz in late 2026, with 137.100 MHz as the alternate channel, used at times; the operators switch with little notice (it moved to 137.1 MHz on May 7, 2024, and was back on 137.9 MHz by November 2026, when passes were decoded with SatDump) | WMO OSCAR, Meteor-M N2-4 (last updated 2026-01-23); Signal Identification Wiki, "Low Rate Picture Transmission"; SDR-software issue reports of Nov 2026 (137.900 MHz primary, 137.100 alternate); usradioguy.com, Meteor M2 status log | Dec 7, 2026 (checked again before the station is set up) |
| Meteor-M N2-3 LRPT | Operational; its antenna did not deploy fully, so its signal is weaker. LRPT on 137.900 MHz (WMO OSCAR lists 137.9125 MHz); 137.100 MHz also listed | WMO OSCAR, Meteor-M N2-3; SatNOGS DB, satellite 57166; Signal Identification Wiki, "Low Rate Picture Transmission" | Dec 7, 2026 |
| NOAA-15, -18, -19 APT | Ended in 2025; not planned | | |
| ISS SSTV (ARISS events) | During announced events only; the frequency and mode differ by event: PD120 on 145.800 MHz FM for the Russian-segment events (AMSAT-UK), Robot36 on 437.550 MHz listed by ARISS, 145.800 or 437.800 MHz listed by SkyRoof; each event checked when announced | AMSAT-UK, "ISS Slow Scan TV"; ARISS, "Contact the ISS"; SkyRoof user's guide | Dec 6, 2026 (per event) |
| ISS packet radio (APRS) | 145.825 MHz (VHF packet uplink and downlink; UHF packet 437.825 MHz); counts only | ARISS, "Contact the ISS" | Dec 6, 2026 |
| SatNOGS telemetry | About 435–438 MHz (UHF); per satellite from the SatNOGS DB | SatNOGS DB | Per observation |
| ADS-B (aircraft; planned Dec 7, 2026) | 1090 MHz; not broadcasting. Subsection 9(2) of the Radiocommunication Act forbids intercepting and using or divulging a radiocommunication other than broadcasting, except as prescribed or with the originator's (or intended recipient's) permission; subsection 9(3) exempts broadcasting. ISED's general guidance: listening is not prohibited, but divulging or using information from non-broadcast signals without permission is an offence. No ISED guidance specific to ADS-B was found (searched Dec 7, 2026); the question was put to ISED's Spectrum Management Operations Branch by email on Dec 7, 2026 (sent that day); ISED acknowledged it on Dec 10, 2026 (to be reviewed; no answer yet). Nothing from ADS-B is published before ISED's answer, and then statistics at most unless the answer allows more | Justice Laws, Radiocommunication Act, R.S.C. 1985, c. R-2 (current to 2026-05-26), s. 2, 9(2), 9(3); ISED, "Everything you wanted to know about cellular radiotelephones and privacy" (Regulation) | Dec 10, 2026 (acknowledged by ISED; answer awaited) |
| Meteor radar (planned Dec 7, 2026) | Echoes of a distant FM broadcast station (88–108 MHz) off meteor trails; broadcasting is exempt from 9(2), and only echo timing, strength and length are recorded, never the program. The station used is kept private | Radiocommunication Act, s. 9(3) | Dec 7, 2026 |

## Terms and credits

| Source | Terms | Credit line | Checked |
|---|---|---|---|
| SatNOGS | All data public and freely distributed under Creative Commons Attribution-ShareAlike 4.0 | "SatNOGS / Libre Space Foundation, CC BY-SA 4.0" | Dec 4, 2026 (db.satnogs.org/about) |
| NOAA (GOES) | NOAA's data and images are in the public domain unless marked otherwise; attribution to NOAA is requested, and the data may not be presented as official government material or used to imply an endorsement | "NOAA" | Dec 7, 2026 (NOAA OSPO, "Use of Data and Products"; NESDIS, satellite maps FAQ: cite as "NOAA") |
| Roshydromet / Roscosmos (Meteor) | Decided Dec 7, 2026 by the developer's delegation: Meteor pictures are published, credited "Roshydromet / Roscosmos". LRPT is a real-time broadcast of selected images for direct reception (WMO OSCAR); no operator terms for pictures received directly exist on Roshydromet's or SRC Planeta's sites; Roshydromet's open-data terms ask for the source to be credited (research of Dec 7, 2026, below). Revised if the operators publish terms | "Roshydromet / Roscosmos" | Dec 7, 2026 |
| ARISS (ISS SSTV) | ARISS invites everyone who receives its SSTV images to share them (its public SSTV gallery); some events ask receivers to hold images back for a time (Fram2, 2025: no posting until 72 hours after the mission), so each event's announcement is read before publishing | "ARISS" | Dec 7, 2026 (AMSAT-UK and ARRL notices of ARISS events) |

### Meteor terms: research of Dec 7, 2026

- **Operators.** Roshydromet is the agency responsible for the Meteor-3M programme (the Meteor-M satellites), and
  Roscosmos is responsible for the space segment. Roshydromet's SRC Planeta receives, processes and distributes the
  data (WMO OSCAR, "Satellite Programme: Meteor-3M"; Roshydromet press releases "по материалам ФГБУ НИЦ Планета").
- **The signal is a broadcast.** WMO OSCAR describes LRPT as real-time broadcasting of a selection of images and
  other data, and lists it under "Data access" for the Meteor-M satellites (for example Meteor-M N2 and N2-6). It is
  therefore broadcasting in the sense of the Radiocommunication Act, s. 9(3), and receiving and publishing it is
  consistent with this repository's rule.
- **Roshydromet's open-data terms** (meteorf.gov.ru, "Открытые данные", page last updated Dec 21, 2016; read directly
  on Dec 7, 2026): open data may be used and reused freely, without charge or time limit, in any territory, for
  non-commercial and commercial purposes; the user must use it lawfully, must not distort it, and must keep a
  reference to the source. The register these terms cover lists only administrative data sets (territorial bodies,
  inspections, vacancies, licences, as CSV files); it holds no satellite data and does not mention LRPT.
- **SRC Planeta** (planet.rssi.ru, read directly on Dec 7, 2026) operates the onboard information systems of the
  Russian meteorological satellites, Meteor-M N2-3 and N2-4 among them ("Космические аппараты"). Its site has no
  terms of use, licence or credit line for its data or pictures; its "Документы" page lists regulations, orders,
  licences and certificates only. Questions can go to the contacts on its "Контакты" page.
- **WMO data policy.** WMO Resolution 40 (Cg-XII) and the WMO Unified Data Policy (2021) commit members to the free
  and unrestricted exchange of core satellite data agreed with the operators. This sets the general intent; it is not
  a licence for an individual station's pictures.
- **Not found:** a licence, terms of use or credit line from Roshydromet, SRC Planeta or Roscosmos for LRPT pictures
  received by independent stations (Roshydromet's and SRC Planeta's sites read directly on Dec 7, 2026).
- **Decision (Dec 7, 2026).** The developer left the choice to Data & Publishing, which decided to publish Meteor
  pictures with the credit "Roshydromet / Roscosmos": it names the responsible agency and the builder of the space
  segment, meets the one condition Roshydromet states for its open data (credit the source), and fits a signal
  broadcast for direct reception. The pictures are published as received (`docs/PRIVACY.md`). If Roshydromet, SRC
  Planeta or Roscosmos publish terms for LRPT pictures, the credit and this decision are revised to match.

### Sky-quality sensor: what may be written (Dec 11, 2026)

- **The sensor and its limit.** The planned Adafruit TSL2591 on the sky camera's Pi reads sky brightness down to about
  20 mag/arcsec² (at 600 ms and 9876x gain, a 20.0 sky gives about 49 counts, twice the dark count of up to 25; a
  21.8 sky gives about 9, inside the dark noise; ams TSL2591 datasheet, Apr 2013; conversion by Unihedron;
  `station/RESEARCH.md`). The limit is **to confirm** on the station, with the sensor covered.
- **Wording, if the site shows sky brightness:** every value is labelled as an estimate (the sensor is not calibrated);
  a reading past the limit is written "darker than 20", never as a number; the limit itself is not stated on the site
  until it is measured. Times carry the date and hour only (`docs/PRIVACY.md`).

Each source is also added to the NEDAP site's `CREDITS.md`, Credits page and Privacy page (if a visitor's browser
contacts it) in the same change as its first appearance on the site.
