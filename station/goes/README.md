<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# GOES HRIT decoder (the project's own; in progress)

Started Dec 8, 2026, for NGS: the last of the project's own decoders (`station/RESEARCH.md`, which holds the plan),
for the HRIT broadcast of the GOES-R satellites on 1694.1 MHz. Written so far: the BPSK demodulator, feeding the frame
path already written for Meteor. Still to write: running in real time (below), the file layer (LRIT/HRIT headers),
Rice decompression, and the full-disk pictures.

**Test:** from `station/goes`, `python3 -m unittest discover -s tests -v`.

## The signal

From NOAA OSPO's HRIT/EMWIN broadcast page and goestools' source (BSD-2, read for facts only), Dec 8, 2026; to
confirm on the station's own recordings: BPSK at 927,000 symbols a second, root-raised cosine (roll-off 0.3 per NOAA),
one code bit a symbol; the frame bits NRZ-M coded, then the CCSDS convolutional code with G2 **not** inverted; CADUs of
1024 bytes with Reed-Solomon (255,223) interleaved 4 times in the CCSDS **dual** basis. The frame path is Meteor's
(`station/meteor/ngs_meteor/receive.py` with `nrzm=True, dual=True, invert_g2=False`).

## What each part does

| File | What it does |
|---|---|
| `ngs_goes/bpsk.py` | Our transmitter (for tests), and the demodulator: Meteor's, with BPSK's powers (the carrier from the square, the phase from the square of the symbols; NRZ-M removes the half turn left open), one sample a symbol, in chunks of 2 s |

## How it was checked (Dec 8, 2026)

| Check | Result |
|---|---|
| Bit error rates at 4 and 7 dB (2.4 MS/s, 12 kHz off, clock 30 ppm off), against BPSK theory | Within 30 % (1.26e-2 against 1.25e-2 at 4 dB) |
| HRIT frames at Es/N0 1.5 dB (Eb/N0 4.5 dB, about NOAA's figure for 1e-8 after decoding), 15 kHz off, clock 20 ppm off | All |
| 3 MS/s, 30 kHz off, both half turns | All frames |
| 1 s of noise | No frames |
| Speed on this workspace's processor (one core) | About 0.9 x real time: not yet enough for a broadcast that never stops |

The phase and output-format parts were broken on purpose to confirm a test fails. Taking the carrier from the 4th
power instead of the square also works (BPSK leaves a tone there too, only weaker), so no test fails for that change.

## Next: real time

GOES never stops, so the station must decode at least as fast as it receives. One core here gives 0.9 x. The chunks
of the demodulator are independent, so the plan is to demodulate them in parallel on the mini PC's four cores while
the frame path runs in the main process (expected about 2.5 x), and to measure it on the station's own processor.
