<p align="center"><img src="../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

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
  decimal (about 11 km), or coarser if observations still work. Decided Dec 7, 2026 by the developer: the NGS page
  links the station's SatNOGS page. The link is added only once the position entered in SatNOGS has been checked as
  rounded, and the station's name there contains no place name.
- **Photos of the station** show the hardware only: no house, street, skyline, mountain or landmark.
- **Sky camera pictures: a dated exception (decided Dec 11, 2026 by the developer).** The sky camera's pictures are
  published (the latest frame, tonight's timelapse, each night's keogram, star trails and timelapse), accepting that
  the station's **latitude** can be worked out from them: the star overhead and the pole that the star trails circle
  give it, as does the Sun's path across the day's pictures. Nothing else about the place is published: not the
  longitude by design, nor the town, the house or anything that could find them. What stays: everything under 20° of
  altitude is masked black (the horizon, the house and the neighbours; the camera's program refuses a lower mask);
  pictures and videos carry no metadata (`dev/check_data.py` refuses JPEG segments other than the JFIF header, PNG
  text and time chunks, and MP4 tags, creation times and encoder settings); every time is the UTC date and hour only,
  which keeps the longitude rough (about 7°). A night is named by the local date of its evening. The station's SatNOGS
  page already gives its position to about 11 km. The reasoning is in `station/skycam/README.md`.
- **Sky brightness** (planned addition, decided Dec 11, 2026): the sky-quality sensor's readings, if published, are
  values in magnitudes per square arcsecond with the date and hour only, labelled as an estimate (the sensor is not
  calibrated), with no coordinates, place names or horizon views beside them. How they are shown on the NGS page is
  set from a mock-up the developer approves, when the page sections for the additions are planned.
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
