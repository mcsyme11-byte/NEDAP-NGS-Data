<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Meteor-M LRPT decoder (the project's own)

Written Dec 7–8, 2026, for NGS: the fourth of the project's own decoders (`station/RESEARCH.md`), for the pictures
Meteor-M N2-3 and N2-4 send on 137.1 and 137.9 MHz. It reads a recording of a pass (radio samples), and writes the
pass's pictures and their description into the upload's inbox (`station/upload/README.md`). The pictures are
broadcast for the public and are published. Python 3.11 or later, NumPy, and Pillow for the PNGs; it uses
`station/ccsds/` (Viterbi, sync, Reed-Solomon) and `station/common/` (reading samples).

**Test:** from `station/meteor`, `python3 -m unittest discover -s tests -v` (about 1.5 minutes). The test on a real
recording runs when `python3 station/testdata/fetch.py` has downloaded it, and is skipped otherwise.

## The signal

From the signal specification of the ccsds-meteor-lrpt-receiver project (`docs/signal-spec.md`, MIT licence), read
from SatDump 1.2.2's source and confirmed by that project on a real Meteor-M N2-4 pass of Nov 21, 2026 (every data
byte of 4,557 frames equal to SatDump's); read Dec 8, 2026. Where it agrees with J.-M. Friedt's paper on Meteor-M2
LRPT and with published known answers, the tests check those too. Everything here is still **to confirm** on the
station's own recordings (test level 3), and against SatDump beside ours (level 4).

| Layer | Meteor-M N2-3 and N2-4 (72k mode) |
|---|---|
| Modulation | Offset QPSK, 72,000 symbols a second, root-raised cosine with roll-off 0.5; the leading rail carries G1 |
| Coding | NRZ-M on the frame bits, then the CCSDS convolutional code (K = 7, G1 = 171 then G2 = 133, neither inverted) |
| Frames | 1024-byte CADUs: marker 1ACFFC1D, CCSDS randomizer, Reed-Solomon (255,223) interleaved 4 times, in the **conventional** basis (not CCSDS's dual basis) |
| Packets | VCDUs of 892 bytes (6-byte header, 2-byte insert zone, first-header pointer, 882-byte zone); the imager on virtual channel 5; space packets |
| Pictures | MSU-MR channels on APIDs 64-69; each packet a strip of 14 blocks of 8 x 8, compressed as baseline JPEG (Tables K.1, K.3, K.5) with a quality factor; 1568 pixels a line; 43 packets per 8-line scan |

Plain QPSK (both rails at once, no NRZ-M, the CCSDS dual basis), used by earlier Meteor satellites, is kept (`--qpsk`).
The 80k interleaved mode is not handled (not in use on N2-3 or N2-4 as of Dec 2026).

## What each part does

| File | What it does |
|---|---|
| `ngs_meteor/qpsk.py` | Our transmitter (for tests), and the demodulator: a front end that shifts the frequency and brings any sample rate down to about 4 samples a symbol; carrier acquired and tracked from the 4th power (with the Doppler's rate taken out), the symbol clock measured from its spectral line, timing and carrier phase from the square of the signal (offset QPSK) or the envelope and 4th power (QPSK); in chunks of 8 s, joined seamlessly, so a whole pass needs little memory |
| `ngs_meteor/receive.py` | Settles which rail leads, the quarter turn and where a symbol starts by finding the encoded sync marker; then Viterbi, NRZ-M decoding and the CCSDS frames |
| `ngs_meteor/packets.py` | VCDUs into space packets, strictly: a lost frame never splices two packets together |
| `ngs_meteor/msumr.py` | Segments into pictures: Huffman, dequantization, inverse DCT, and placement by the packets' shared count; the colour composite lined up by the segments' times |
| `ngs_meteor/sim.py` | Our transmitter above the frames: packets and VCDUs (for tests) |
| `ngs_meteor/__main__.py` | The command line, below |
| `ngs_meteor/compare.py` | Compares our frames with SatDump's on the same recording (for the station) |

## How it was checked (Dec 8, 2026)

| Check | Result |
|---|---|
| **A real Meteor-M N2-4 pass** (2.4 s, Nov 21, 2026, 1.024 MS/s, tuned 150 kHz off; `station/testdata/`), through the whole receiver, against SatDump 1.2.2's frames for the same recording | 20 of 20 frames, every data byte equal to SatDump's; 84 image segments (two scans of channels 1, 2 and 4), the colour composite lined up by time |
| The encoded sync marker, with and without NRZ-M, against Friedt's paper and the signal specification | All four exact |
| Code-bit error rates of both demodulators in noise (6 and 9 dB), against QPSK theory | Within 30 % of theory |
| Carrier tracking at 2.5 dB with the Doppler moving 30 Hz/s, and through a squeezed Doppler S-curve | Within 2 Hz rms |
| The symbol clock 50 ppm fast | Measured to 3 ppm |
| Frames through the whole chain, 3 dB, Doppler moving 25 Hz/s, clock 25 ppm off | All |
| 25 s through the chunked demodulator, 2 to 3 dB, Doppler moving 25 to 30 Hz/s, clock 25 to 40 ppm off, both modes (measured while building) | 220 of 220 each time |
| Every starting carrier phase and timing; the rails swapped | All frames |
| A pass starting with 2 s of noise, and fading out for 2.5 s; 3 s of noise then a quarter-turn jump, chunked | Acquired when the signal starts; every frame outside the fade; at most the frames around the jump |
| 1.024 MS/s, the signal 150 kHz from the tuned frequency, a sample that is not a number | Every frame |
| 3.1 s of exact zeros (a whole chunk of silence) | Every frame before it, and every frame from 1.5 s after it (the carrier is found again in about 1.1 s) |
| The independent review's long runs (its own transmitter): 10-minute Doppler S-curves (up to 31 Hz/s), 3 to 5 dB, clocks 40 to 60 ppm off; 250 kHz; offsets of 7.9 kHz; plain QPSK starting in noise | 5273 of 5273 frames, both 10-minute runs; every frame in each of the others |
| 5 s of noise | No frames |
| 300 packets of 1 to 3000 bytes across VCDUs, the counter wrapping; a VCDU lost at four different places | All exact; with one lost, only the packets it held are missing, never a spliced one |
| The quantization tables for quality factors 49-100, and the zigzag order, against libjpeg | Equal |
| Image segments made by libjpeg (Pillow) at four quality factors, decoded by ours | Within 1 level of libjpeg's own decode (rounding in the inverse DCT) |
| Four scans of three channels and telemetry, the shared count wrapping, through VCDUs; one VCDU lost | Pictures within 1 level; the colour composite lined up; the lost segments missing, nothing misplaced |
| A whole pass from a cu8 recording to the inbox through the command line (1 s of noise, 4 dB, Doppler, clock error) | 106 of 107 frames (the first is cut by the recording's start), all 420 segments, every picture within 1 level of libjpeg's |
| Speed and memory on this workspace's processor (one core) | About 3.5 x real time for the whole chain with the C Viterbi decoder (1.5 x with the Python one); 439 MB at most |

Each part was also broken on purpose (the acquisition threshold, losing the carrier, the tracker's rate, the symbol
clock, the timing's half-symbol unit, the rail swap, the joins, the start of a symbol, NRZ-M, the frame counter, the
packet length check, the first-header pointer, the sign of coefficients, the zigzag order, the quality scaling, the
43 packets a scan, the count's wrap, the colour alignment, the last coefficient, the time zone of `--start`, the
front end's lower rate and frequency shift, silence, a silent join) to confirm a test fails. One guard is not reached
by any test alone: samples that are not numbers are cleared before the front end's filter as well as in the
demodulator (the filter's short memory lets them pass out anyway).

An independent review (Dec 8, 2026) found, all fixed with tests the same day: at 1.024 MS/s and above the carrier was
never acquired, because the noise outside the signal sank the 4th-power tone (the samples are now filtered and
brought down to about 4 a symbol first); a chunk of exact zeros made everything after it NaN; acquisition needed
about 0.5 to 1 dB more signal than decoding (it now searches 1.8 s at once instead of 0.9 s). It also decoded the real
recording above, independently, with the same result.

**To confirm on the station's own recordings:** the rest of "The signal" (the real recording above confirms the
modulation, NRZ-M, the code, the frames and the packets for N2-4); the quality scaling for quality factors 21 to 48
(Meteor's ground software uses floating point there, where libjpeg uses whole numbers); the order of channels within a
scan (only the per-channel placement relies on it); the inverse DCT, which differs from SatDump's fixed-point one by
1 or 2 levels at most.

## Command line

Run from `station/meteor`, on a recording of one pass:

```
python3 -m ngs_meteor pass.cu8 --rate 288000 --start 2026-12-24T18:30:00 --satellite "Meteor-M N2-4" --to ~/ngs/inbox
```

The samples are read as they come (`cu8`, as `rtl_sdr` writes them, or `--format cs16`/`cf32`), at any rate of
180 kHz or more. The pictures go to `<inbox>/meteor/<start>/`: one PNG per channel received (`msu-mr-1` ...
`msu-mr-6`) and `rgb-221` (channel 2 as red and green, channel 1 as blue) when both are there; then `pass.json`
(`start`, `satellite`, `products`), written last through a temporary name. `--start` is required (without a zone it is
taken as UTC). `--frames FILE` also keeps every corrected VCDU, for `python3 -m ngs_meteor.compare FILE satdump.cadu`.
`--qpsk` reads plain QPSK. It exits with 0 when it writes pictures and 3 when it decodes nothing, so the scheduler
(`station/passes/`) can count the pass as failed.
