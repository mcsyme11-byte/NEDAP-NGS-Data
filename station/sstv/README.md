<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# SSTV decoder (the project's own)

Written Dec 7, 2026, for NGS: the third of the project's own decoders (`station/RESEARCH.md`), for the pictures the
ISS sends on 145.800 MHz during ARISS SSTV events. It finds each picture in a recording of a pass, decodes it, and
writes it with its description into the upload's inbox (`station/upload/README.md`). The pictures are broadcast for
the public and are published. Python 3.11 or later, NumPy, and Pillow for writing PNGs; it uses `station/common/`
for the FM receiver.

**Test:** from `station/sstv`, `python3 -m unittest discover -s tests -v`.

## Modes

From J.L. Barber, "Proposal for SSTV Mode Specifications" (Dayton, 2000), read Dec 7, 2026.

| Mode | VIS code | Picture | Line | Length |
|---|---|---|---|---|
| PD 120 (the ISS's usual mode) | 95 | 640 x 496 | sync 20 ms, porch 2.08 ms, then Y, R-Y, B-Y, Y (121.6 ms each) for two lines | about 126.1 s |
| Robot 36 | 8 | 320 x 240 (the width is to confirm: the paper gives none; 320 is what decoders use) | sync 9 ms, porch 3 ms, Y 88 ms, separator 4.5 ms, porch 1.5 ms, R-Y or B-Y 44 ms | about 36 s |

A header naming any other mode (Martin 1, Scottie 1, PD 90, PD 180 ...) is recognised as valid and skipped. Further
modes can be added in `modes.py` if an event uses them.

## What each part does

| File | What it does |
|---|---|
| `ngs_sstv/modes.py` | The mode timings, the VIS tones, and the colour conversion (ITU-R BT.601, as in Barber's paper) |
| `ngs_sstv/decode.py` | The decoder (method in the file's opening comment): a frequency track of the audio, the VIS header (bits, even parity, stop bit), the line timing fitted through every sync found (so a transmitter whose clock runs fast or slow gives a straight picture), and the pixels |
| `ngs_sstv/sim.py` | Our own transmitter, for tests: any picture in either mode, with noise and a clock error |
| `ngs_sstv/__main__.py` | The command line, below |

## How it was checked (Dec 7, 2026)

| Check | Result |
|---|---|
| VIS header tones and parity, mode timings (126.1 s and 36 s) and colour conversion, from Barber's paper and BT.601 | All exact |
| Pure red, against BT.601 (Y 81.5, Cr 240, Cb 90.2) | Exact |
| A clean picture through our transmitter and back | Brightness 37 to 38 dB PSNR; every sync found; clock ratio exact. Colour overall 20 to 21 dB, because the test picture's random-pixel block has colour detail finer than either mode carries (both send colour at half resolution) |
| Noise over the whole audio band, compared with the clean decode (both modes) | 22.6 dB at 17 dB audio SNR; 16.8 at 11 dB; 13.6 at 7.4 dB; 10.0 at 3 dB; every sync found at all four |
| A transmitter clock 0.2 % and 0.5 % fast, 0.5 % and 0.9 % slow (both modes) | Measured to within 0.01 %; the slant removed. Beyond 1 % (far more than any real transmitter): no picture |
| The first 70 lines lost in noise, with the clock 0.1 % fast | The rest placed right (the window searched grows until three syncs are found, and only a steady tone counts as a sync until then) |
| The first 100 lines lost in noise with the clock 0.5 % slow (too much drift to tell one line from the next) | Refused, not published: most of its Robot 36 separators disagree with their lines |
| Only the last 40 of 240 lines received | Refused: a picture needs syncs on at least a fifth of its lines |
| A header followed by noise; a header with three lines, one of them 7 ms late | No picture, and no error |
| Audio at 44.1, 22.05 and 11.025 kHz; a value that is not a number in the audio | All decoded |
| A damaged header (wrong parity); a header for a mode not decoded here | Nothing decoded |
| A recording cut off half way; two pictures in one recording | About half the lines, with a note; both pictures, at the right times |
| The signal fading after 60 of 240 lines, noise after | Only the 60 lines' syncs counted; the fit unbent; separators in noise ignored |
| The whole chain from 8-bit radio samples at 240 kHz, FM with 3 kHz of Doppler shift and noise | Every sync; picture as from audio |
| 10 minutes of noise (half of it filtered to the SSTV band) | No pictures |
| Speed on this workspace's processor (one core) | About 94 x real time (PD 120), 120 x (Robot 36) |
| A 10-minute recording through the command line | 662 MB of memory at most (audio is worked through in chunks, radio samples streamed) |

Each part was also broken on purpose (26 breaks: the parity check, the bit order, a mode left out, the clock fit,
the Doppler removal, the separator, the line count at the end of a recording, the sync threshold, the pixel scale,
the colour order, the date of a picture, the time zone of `--start`, the growing search window, the steady-tone test,
the share of syncs, the separator check, the clock limit, the handling of values that are not numbers, the
picture's temporary name, the required start time) to confirm a test fails. Two guards are not reached by any test
alone, because other checks stop the same inputs first: the refit stops when fewer than three syncs are left, and an
error in one picture never loses the others.

An independent review (Dec 7, 2026) found these, all fixed with tests the same day: the sync refit could stop with an
error and lose every picture in the recording; pictures with almost no syncs were kept; a picture whose first lines
were lost in noise was lost if the transmitter's clock was off; the time of a recording defaulted to the time of
decoding (`--start` is now required); a picture could be overwritten in place under its description; a 10-minute
recording needed up to 4.9 GB of memory.

Not yet checked here: real recordings of ARISS events, and an established decoder beside ours (test levels 3 and 4).
Both are for the station; then the developer decides whether ours takes over.

## Command line

Run from `station/sstv`, on a recording of one pass:

```
python3 -m ngs_sstv --audio 48000 pass.wav --to ~/ngs/inbox --start 2026-12-24T18:30:00
python3 -m ngs_sstv --iq 240000 pass.cu8 --to ~/ngs/inbox --start 2026-12-24T18:30:00   # radio samples, as rtl_sdr writes them
```

Each picture is written to `<inbox>/iss/sstv/` as a PNG, then its description (`image`, `date`, `event`), through a
temporary name and flushed to the disk first, so a description that exists always describes a complete picture.
`--start` (required) is the recording's start time: without a zone it is taken as UTC; with one, it is converted. A
picture's time, in its file name, and its date are those of its VIS start bit (0.61 s after the header's first tone),
in UTC. `--event` sets the event name (default `ARISS SSTV`). It exits with 0 when it writes a picture and 3 when it
finds none, so the scheduler (`station/passes/`) can count the pass as failed. Without `--to`,
pictures are written to the current folder. A WAV file must be 16-bit; its first channel and its own sample rate are
used. The picture, too, is written through a temporary name, so decoding a recording again never leaves a
description over a half-written picture.
