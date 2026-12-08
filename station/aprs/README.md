<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# APRS decoder (the project's own)

Written Dec 7, 2026, for NGS: the second of the project's own decoders (`station/RESEARCH.md`), for the ISS packet
radio on 145.825 MHz. It turns the radio's samples (or audio) into AX.25 frames and keeps the day's count for the
upload. **Only that daily count is ever published** (`docs/PRIVACY.md`): packets can carry people's positions, so
they stay on the station. Python 3.11 or later and NumPy; it uses `station/common/` for the FM receiver.

**Test:** from `station/aprs`, `python3 -m unittest discover -s tests -v`.

## What each part does

| File | What it does |
|---|---|
| `ngs_aprs/ax25.py` | The frame layer: the 16-bit check sequence, HDLC flags and bit stuffing, NRZI, the address field, and a strict reader that refuses anything that is not a valid AX.25 UI frame |
| `ngs_aprs/afsk.py` | The Bell 202 demodulator (1200 bit/s, 1200 and 2200 Hz): the two tones measured continuously, five slicers for radios that make one tone louder than the other, a clock-recovery loop each (method in the file's opening comment) |
| `ngs_aprs/sim.py` | Our own transmitter, for tests: frames as audio, with noise, unequal tones, tones off frequency and a bit clock off speed; and the audio as an FM radio signal |
| `ngs_aprs/compare.py` | Compares our frames with Dire Wolf's on the same recording (before comparing, '*' marks are removed from the path and bytes that are not plain text are written as `<0xNN>`, because Dire Wolf's habits for both are to confirm) |
| `ngs_aprs/__main__.py` | The command line, below |
| `station/common/ngs_common/dsp.py` | `FmReceiver`: channel filter (wide enough for the ISS's Doppler shift), thinning to audio rate, FM demodulation |

## How it was checked (Dec 7, 2026)

| Check | Result |
|---|---|
| The check sequence: the CRC catalogue's check value, and ISO 3309's fixed remainder over frame and FCS | Both exact |
| Address bytes, bit stuffing, flags and NRZI, worked out from the AX.25 2.2 rules | All exact |
| 500 random frames with random bits around them, through bits and back | All exact; a frame broken by seven 1s is dropped |
| Our transmitter, 60 frames, noise over the whole 24 kHz audio band | All at 3 dB signal-to-noise; all at 0 dB with equal tones; none false |
| One tone 6 dB louder, tones 100 Hz off, bit clock 2.5 % off (with noise) | All |
| One tone 12 dB louder (with noise) | 23 to 27 of 30 (one slicer alone: 4) |
| 22.05, 24, 44.1 and 48 kHz audio | All |
| The same audio in blocks of 1 to 48,000 samples | Identical results |
| 20 minutes of noise | No frames (107 candidates reached the check sequence; all failed it) |
| The independent review's 2.8 hours of noise (Gaussian, impulsive, in-band, and FM receiver output) | No frames (868 candidates; all failed the check sequence) |
| The same frame sent again 0, 0.3 and 1.5 s after the first ends | Counted twice each time (copies from different slicers end within 0.1 ms, so they are merged within 50 ms) |
| The longest frame AX.25 allows (8 digipeaters, 256 bytes); one byte longer; 100,000 zero bits inside a frame | Decoded; refused; dropped, memory bounded |
| The whole chain from 8-bit radio samples at 240 kHz, FM with 3.5 kHz of Doppler shift and noise | All frames |
| Speed on this workspace's processor (one core) | About 110 x real time on audio |

Each part was also broken on purpose (the check sequence, stuffing, aborts, the frame checks, the slicers, the clock
loop, NRZI, duplicate removal, the FM receiver's memory between blocks, and each fix below) to confirm a test fails.

An independent review (Dec 7, 2026) found four defects, all fixed with tests the same day: a real repeat of a frame
within one second was counted once; a `--start` time with a time zone put frames on the wrong day; a damaged count
file stopped the decoder or was overwritten as 0 (it is now kept aside under a name starting with a dot, which the
upload ignores, with a warning, and the count file is flushed to the disk before its rename); and a frame without an
end could grow without limit. Also fixed: received bytes that are not plain text are printed as `<0xNN>`, so a frame
cannot split a log line; a WAV file given as raw audio is refused; frames are built with the AX.25 2.2 command bits.

Not yet checked here: real recordings. WA8LMF's TNC Test CD (the usual benchmark) could not be reached from this
workspace, and Dire Wolf could not be installed here. Both are for the station (Dire Wolf is a Debian 13 package):
test levels 3 and 4, then the developer decides whether ours takes over.

## Command line

Run from `station/aprs`:

```
rtl_sdr -d <serial> -f 145.825e6 -s 240000 - | python3 -m ngs_aprs --iq 240000 - --count-to ~/ngs/inbox
python3 -m ngs_aprs --audio 48000 recording.wav                       # a recording (WAV, or raw 16-bit mono)
atest recording.wav > direwolf.txt                                    # Dire Wolf, on the station
python3 -m ngs_aprs.compare ours.txt direwolf.txt                     # counts only
```

With `--count-to`, the day's count (UTC) is kept in `<inbox>/iss/aprs/<date>.json`, the form the upload reads.
`--start` gives a recording's start time; a time without a zone is taken as UTC, one with a zone is converted.
Frames are printed in the usual text form for the station's own log; `--quiet` prints none.
