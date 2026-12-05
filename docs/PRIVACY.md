<p align="center"><img src="https://raw.githubusercontent.com/mcsyme11-byte/NASA-ESA-Data-and-API-Projects/main/brand/patch/nedap-patch.svg" width="72" alt="The NEDAP mission patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Privacy

Decided Dec 4, 2026. These rules apply to every file in this repository, on both branches, to the NEDAP site's NGS
pages, and to commit messages, photos and documents about the station.

## 1. The station's location is never published

Not as coordinates, a grid locator, an address, a place name, a map, a photo or anything from which it can be worked
out. In practice:

- **No coordinates in any file.** `dev/check_data.py` refuses data files with fields such as `lat`, `lon`,
  `latitude`, `longitude`, `altitude`, `qth`, `locator`, `grid` or `position`.
- **No metadata in pictures.** Every picture is re-encoded before upload with all metadata removed (EXIF, XMP, PNG
  text chunks). SatDump's product files (`.cbor`, `product.cbor`, projection and calibration files) can hold the
  station's position and are never uploaded; only the finished pictures are. The check refuses any picture that still
  carries metadata, and any file type not on the allowed list.
- **No exact pass times for polar satellites.** The moments a Meteor or ISS pass starts and ends, together with the
  satellite's published orbit, give away where the station is. For these passes only the UTC date and hour are
  published (`2026-12-20T17` form), never the start, end or highest point of the pass, and no pass predictions. GOES
  pictures carry their full time, which reveals nothing: a geostationary satellite looks the same from anywhere in its
  view.
- **Pictures as received.** Meteor pictures are published as the whole received swath, never cropped or zoomed to the
  area around the station, and with no marker for it.
- **SatNOGS.** SatNOGS shows each station's position on its public network page. NGS enters a position rounded to one
  decimal (about 11 km), or coarser if observations still work. Whether the NEDAP site names or links the station's
  SatNOGS page is the developer's decision, recorded here once made; until then nothing in this repository names it.
- **Photos of the station** show the hardware only: no house, street, skyline, mountain or landmark.
- **No local details** in commit messages, documents or file names (no place names, street names or local weather
  references).

## 2. Only signals broadcast for the public are published

In Canada, listening is not prohibited, but divulging or using non-broadcast radiocommunications without the senders'
permission is an offence under the Radiocommunication Act; broadcasting is exempt (ISED). So:

- Published: weather-satellite broadcasts (GOES HRIT and EMWIN, Meteor LRPT), amateur-satellite telemetry through
  SatNOGS, and ISS SSTV pictures sent during announced ARISS events.
- Counts only: ISS packet radio (APRS). The messages carry other people's call signs and positions, so only the number
  of packets heard is published (for example "packets heard this week"), never their content.
- Never published: anything addressed to specific people, and any signal not on the list in `docs/SOURCES.md`.

## 3. No secrets

The station's key writes only to this repository and is kept only on the station. No key, password or token is ever
written into a file, a commit or a document.
