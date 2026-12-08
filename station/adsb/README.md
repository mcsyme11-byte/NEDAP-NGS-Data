<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# ADS-B decoder (the project's own)

Written Dec 7, 2026, for NGS: the first of the project's own decoders (`station/RESEARCH.md`). It finds Mode S
messages (1090 MHz) in radio samples and decodes the ADS-B fields. Python 3.11 or later and NumPy; it uses
`station/common/` to read samples. **Nothing it decodes is published** until ISED answers the question of
Dec 7, 2026 (`docs/SOURCES.md`); even then, only hourly statistics.

**Test:** from `station/adsb`, `python3 -m unittest discover -s tests -v`. First run
`python3 station/testdata/fetch.py` from the repository for the recording test, and install pyModeS for the two
tests that compare against it (both are skipped otherwise).

## What each part does

| File | What it does |
|---|---|
| `ngs_adsb/modes.py` | The message layer: the 24-bit checksum (one message at a time, or thousands at once), repairing one wrong bit, and the fields: aircraft address, callsign, altitude (both codes), position (CPR, from a pair or from a reference point), velocity |
| `ngs_adsb/demod.py` | The demodulator, for any sample rate of 2 MHz or more: preamble search, bit decisions with a certainty for each bit, the checksum as final judge (method in the file's opening comment) |
| `ngs_adsb/sim.py` | Our own transmitter, for tests: builds messages from known values and makes the samples an RTL-SDR would give, with noise and tuning error |
| `ngs_adsb/compare.py` | Compares our messages with a reference decoder's on the same samples (readsb on the station) |
| `ngs_adsb/__main__.py` | The command line, below |

## Rules that keep false messages out

Decided Dec 7, 2026, after two separate reviews (the first found noise could invent aircraft; the second, that an
exact tie between two starts could depend on where a block began):

- **An aircraft is confirmed by two messages that check exactly** (DF 17/18 with no error, or DF 11 with no error
  and no interrogator code) within a minute. Its first message is held and released with the second; if no second
  comes within a minute, it is dropped. Noise would have to produce two valid messages with the same random address.
- **Only for a confirmed aircraft:** a repaired DF 17/18 (one wrong bit anywhere, or two among its six least certain
  bits) and a DF 11 that carries an interrogator code.
- **DF 0/4/5/16/20/21 are never accepted.** They hide the address in their parity, so they have no checksum of
  their own: with 300 aircraft known, noise matched one about every second, and still one in 20 s with a much
  stronger preamble required. readsb shows them; the comparison report lists them as "only reference".

## How it was checked (Dec 7, 2026)

| Check | Result |
|---|---|
| The book's worked examples (callsign, position, altitude, two kinds of velocity) | All exact |
| Checksum, against pyModeS, 600 random messages | All agree |
| Every 12-bit altitude code against pyModeS | 4,096 of 4,096 agree |
| Position from a pair: 3,000 random pairs against pyModeS | All agree (we also refuse a pair whose older half lies past a pole) |
| Position from one message and a reference on whole and half degrees: 2,000 against pyModeS | All agree |
| Random messages from our transmitter: speed, track, climb rate against pyModeS | All agree |
| One wrong bit in each of 107 places | Always repaired to the original |
| Simulated signal, 2.4 MHz, no noise | 300 of 300, each start found within 0.3 sample |
| Simulated signal, 2.4 MHz, 14 dB (20 aircraft, 15 messages each) | 286 of 300; none false |
| Simulated signal, 2.4 MHz, 11 dB | About a third; none false |
| Noise with 0.5 µs impulses, 3 × 120 s (4.9 million candidate starts each) | No messages (before the rules: 6 to 10 phantoms each) |
| The one-minute rules, called at chosen times (exactly 60 s, just over, between prunes, after the end) | As specified |
| Noise with 300 aircraft already confirmed | No messages |
| The same signal in blocks of 1 to 4,096 samples, with and without noise (60 clean cases at 2.0 and 2.4 MHz) | Identical to one piece, exact ties included |
| dump1090's sample recording (2 MHz) | 265 messages (DF 11 and 17), every field the same as pyModeS's |
| Speed on this workspace's processor (Xeon, 2.3 GHz, one core) | 2.5 to 4 x real time on noise at 2.4 MHz; the busiest simulated traffic (5,000 messages a second) about 2.2 x |

Each rule was also broken on purpose to confirm a test fails.

Known limits: at 2 MHz a message that starts half a sample off leaves each bit evenly split between two samples,
so 2 MHz decodes less than 2.4 MHz does (the station runs at 2.4 MHz). Weak signals: readsb is expected to do
better at first; the side-by-side comparison on the station (test level 4) will measure by how much, and where to
improve. The speed on the station's N150 is to be measured at the bench build; if it is too slow, the bit
decisions are the part to move to C (`station/RESEARCH.md`).

## Command line

Run from `station/adsb`:

```
rtl_sdr -d <serial> -f 1090e6 -s 2.4e6 - | python3 -m ngs_adsb --rate 2.4e6 -     # live, from the radio
python3 -m ngs_adsb --rate 2.0e6 ../testdata/modes1.bin                           # a recording
python3 -m ngs_adsb.compare ours.avr readsb.avr                                   # compare with readsb
```

Each message is printed as an AVR line (`*8D4840D6202CC371C32CE0576098;`). The output stays on the station: a list
of aircraft heard over time can reveal where the station is.

## Still to write

- The hourly statistics (aircraft heard per hour and day, busiest hours, highest and farthest), in the form Data &
  Publishing chooses for `index.json`, once ISED has answered.
- At the bench build: the side-by-side run with readsb on the same radio (one `rtl_sdr` feeding both), and the
  comparison over several days before ours may take over (the developer approves the switch).
