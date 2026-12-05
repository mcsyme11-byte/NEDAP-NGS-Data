<p align="center"><img src="https://raw.githubusercontent.com/mcsyme11-byte/NASA-ESA-Data-and-API-Projects/main/brand/patch/nedap-patch.svg" width="72" alt="The NEDAP mission patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Sources

Approved by the developer on Dec 4, 2026: NOAA (GOES), Roshydromet/Roscosmos (Meteor), SatNOGS and ARISS. Facts
come from the operators and other credible, widely used references (WMO OSCAR, the SatNOGS database, manufacturers'
datasheets), each with the date it was checked. A fact marked **to confirm** is checked before it is written on the site.
Meteor frequencies change at short notice, so they are checked again before each change to the site.

## Signals

| Signal | Facts | Reference | Checked |
|---|---|---|---|
| GOES-18 (GOES-West) HRIT/EMWIN | Geostationary at 137° W; operational GOES-West since Jan 4, 2023; HRIT/EMWIN downlink 1694.1 MHz, 927 kbps | WMO OSCAR, GOES-18 (space.oscar.wmo.int/satellites/view/goes_18); NOAA GOES-R, "GOES-18 Post-Launch Testing and Transition to Operations" (137.0° W) | Dec 4, 2026 |
| GOES-19 (GOES-East) HRIT/EMWIN | 75.2° W and 1694.1 MHz | To confirm (WMO OSCAR, GOES-19) | To confirm |
| Meteor-M N2-4 LRPT | Operational (launched Feb 29, 2024); LRPT listed at 137.900 and 137.100 MHz; moved to 137.1 MHz on May 7, 2024 | WMO OSCAR, Meteor-M N2-4; SatNOGS DB, satellite 59051 | Dec 4, 2026 (current frequency to confirm before use) |
| Meteor-M N2-3 LRPT | Operational; its antenna did not deploy fully, so its signal is weaker; LRPT listed at 137.100 MHz | WMO OSCAR, Meteor-M N2-3; SatNOGS DB, satellite 57166 | Dec 4, 2026 (current frequency to confirm before use) |
| NOAA-15, -18, -19 APT | Ended in 2025; not planned | | |
| ISS SSTV (ARISS events) | 145.800 MHz, during announced events only | To confirm (ARISS) | To confirm |
| ISS packet radio (APRS) | 145.825 MHz; counts only | To confirm (ARISS) | To confirm |
| SatNOGS telemetry | About 435–438 MHz (UHF); per satellite from the SatNOGS DB | SatNOGS DB | Per observation |

## Terms and credits

| Source | Terms | Credit line | Checked |
|---|---|---|---|
| SatNOGS | All data public and freely distributed under Creative Commons Attribution-ShareAlike 4.0 | "SatNOGS / Libre Space Foundation, CC BY-SA 4.0" | Dec 4, 2026 (db.satnogs.org/about) |
| NOAA (GOES) | To confirm from NOAA's current statement on the use of its data | "NOAA" (to confirm) | To confirm |
| Roshydromet / Roscosmos (Meteor) | To confirm | "Roshydromet / Roscosmos" (to confirm) | To confirm |
| ARISS (ISS SSTV) | To confirm | "ARISS" (to confirm) | To confirm |

Each source is also added to the NEDAP site's `CREDITS.md`, Credits page and Privacy page (if a visitor's browser
contacts it) in the same change as its first appearance on the site.
