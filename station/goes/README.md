<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# GOES HRIT decoder (the project's own; in progress)

Started Dec 8, 2026, for NGS: the last of the project's own decoders (`station/RESEARCH.md`, which holds the plan),
for the HRIT broadcast of the GOES-R satellites on 1694.1 MHz. Written so far: the BPSK demodulator, feeding the frame
path already written for Meteor; the file layer (packets, files, LRIT headers); Rice decompression; the pictures,
joined from their segments and written to the upload's inbox. Still to do: running continuously from the radio in
real time (below), and checking it all on the station's own stream.

## Running it

From `station/goes`, on a recording or on a file of corrected VCDUs:

```
python3 -m ngs_goes hrit.cs16 --rate 2400000 --format cs16 --to ~/ngs/inbox
python3 -m ngs_goes --vcdus frames.bin --to ~/ngs/inbox --products full-disk-fc,full-disk-ch13
rtl_sdr -f 1694100000 -s 2400000 - | python3 -m ngs_goes - --rate 2400000 --format cu8 --to ~/ngs/inbox
```

A source of `-` reads the radio's samples from a pipe for as long as they come, each picture written as soon as its
last segment is in, with a summary line every 10 minutes for the service's log. If no frame is corrected for
`--silence-limit` seconds (default 900 when reading a pipe), it stops with exit status 4, so the service starts the
radio again: a stalled radio, or a pipe that went quiet, would otherwise wait for ever (tested with a pipe that
stalls). `systemd/ngs-goes.service` runs it around the clock from the GOES radio; its radio serial and gain
are set at the bench build. While SatDump is the decoder that publishes (the side-by-side run), the service writes our
pictures to a comparison folder, not the inbox, or both would publish; it moves to the inbox only when the developer
approves the switch.

Products are named `full-disk-chNN`, `meso-1-chNN` and `meso-2-chNN` (NN the ABI band; HRIT carries bands 2, 7, 8,
9, 13, 14 and 15 over the full disk every 30 minutes, and bands 2, 7 and 13 in the mesoscale sectors), and
`full-disk-fc`, `meso-1-fc` and `meso-2-fc`: a false-colour picture of the project's own recipe, band 2 (visible) as
red and green and band 13 (infrared, cold = bright) as blue, from the two pictures of one scan. High cloud comes out
white, low cloud pale yellow, land tan, the sea dark, thin ice cloud blue, and the night side's clouds blue. Only those
named by `--products` are written, because every picture written to the inbox is published. By default these are
the eight published (decided Dec 8, 2026; `docs/RETENTION.md`, "GOES products published"): `full-disk-fc`, the
site's main picture, and `full-disk-ch02`, `-ch07`, `-ch08`, `-ch09`, `-ch13`, `-ch14` and `-ch15`. The upload's
check refuses any other GOES product, so other names are refused unless `--unpublished` is given, for a folder that
is not the inbox; a test keeps the decoder's list the same as the check's.

**Test:** from `station/goes`, `python3 -m unittest discover -s tests -v`. Some Rice tests run libaec (BSD-2) beside
ours when it is installed (`sudo apt install libaec-dev`, on the test machine only; the station does not need it);
without it they are skipped with a note, and the known answers made with it still run.

## The signal

From NOAA OSPO's HRIT/EMWIN broadcast page and goestools' source (BSD-2, read for facts only), Dec 8, 2026; to
confirm on the station's own recordings: BPSK at 927,000 symbols a second, root-raised cosine (roll-off 0.3 per NOAA),
one code bit a symbol; the frame bits NRZ-M coded, then the CCSDS convolutional code with G2 **not** inverted; CADUs of
1024 bytes with Reed-Solomon (255,223) interleaved 4 times in the CCSDS **dual** basis. The frame path is Meteor's
(`station/meteor/ngs_meteor/receive.py` with `nrzm=True, dual=True, invert_g2=False`).

## What each part does

| File | What it does |
|---|---|
| `ngs_goes/lrit.py` | The file layer: VCDUs (no insert zone; channel 63 is fill) through the same strict packet demux as Meteor; each packet's CRC checked; packets joined into files by APID with their sequence flags and counts; the transport header; the LRIT headers read (primary, image structure, navigation, annotation, time stamp, segment, NOAA, Rice and others); Rice images decoded line by line. A lost or damaged line packet leaves that line black and is counted; a loss in any other file drops the file |
| `ngs_goes/rice.py`, `rice.c` | Rice decompression (CCSDS 121.0-B-3), one scan line per packet as GOES sends it: a Python reference and a C version built on first use, like the Viterbi; the C one decodes a 5424 x 5424 picture in about 0.3 s |
| `ngs_goes/products.py` | The pictures: ABI cloud and moisture imagery (CMIP) recognised from its headers (satellite, band, sector, time of frame start), segments joined in any order, a picture given out when all its segments are in; then the PNG and its description written to `<inbox>/goes/`, the description last |
| `ngs_goes/__main__.py` | The command line (above) |
| `ngs_goes/sim.py` | Our transmitter above the frames, for tests: LRIT files and their headers, packets with the transport header and CRC, Rice lines (the no-compression option), VCDUs |
| `ngs_goes/bpsk.py` | Our transmitter (for tests), and the demodulator: Meteor's, with BPSK's powers (the carrier from the square, the phase from the square of the symbols; NRZ-M removes the half turn left open), one sample a symbol, in chunks of 2 s; `ParallelDemodulator` demodulates the chunks in worker processes and joins them in order |

## How it was checked (Dec 8, 2026)

| Check | Result |
|---|---|
| Bit error rates at 4 and 7 dB (2.4 MS/s, 12 kHz off, clock 30 ppm off), against BPSK theory | Within 30 % (1.26e-2 against 1.25e-2 at 4 dB) |
| HRIT frames at Es/N0 1.5 dB (Eb/N0 4.5 dB, about NOAA's figure for 1e-8 after decoding), 15 kHz off, clock 20 ppm off | All |
| 3 MS/s, 30 kHz off, both half turns | All frames |
| 1 s of noise | No frames |
| Speed on this workspace's processor (one core) | About 0.9 x real time: not yet enough for a broadcast that never stops |

| Rice: five lines coded by libaec 1.1.2 (known answers, kept in the tests) | Equal |
| Rice against libaec run beside it: 8, 10, 12 and 16 bits; with and without the predictor; blocks of 8, 16 and 32; lines of 16 to 5424 samples, whole blocks or not; seven kinds of line (flat, walks, noise, extremes, steps, sparse) | 840 of 840 equal (C and Python) |
| Rice: damaged lines | A cut line refused; 300 single-bit errors each refused or decoded, the C and Python versions always agreeing |
| The packet CRC | The catalogue's known answer (0x29B1 for "123456789") |
| Files through VCDUs: a Rice image (with NOAA, annotation, time and segment headers), a text file, an uncompressed image whose count wraps, two files taking turns on one channel, fill VCDUs | Every byte, every header field |
| A libaec-compressed 40 x 5424 image | Equal, at under half its size |
| Losses: a lost or damaged line packet (also where the count wraps); the header packet lost; a loss in a text file; a new file before the last packet; bad headers | The line black and counted; the file dropped and counted; refused and counted |
| Files through the full frame layer (Reed-Solomon, randomizer) with 300 bit errors | The image exact |
| Pictures: segments in any order; three pictures (two bands and a mesoscale sector) taking turns on two channels; the time from the earliest segment | Every pixel; names and times right |
| Pictures: a lost line; a missing segment followed by the next picture; a repeated segment; files that are not CMIP pictures | The line black and counted; the unfinished picture dropped and counted; refused; ignored |
| The inbox: the PNG and the description the upload reads; 10-bit pictures; the command line on a VCDU file, writing only the products asked for | As the upload's README says |
| False colour: the recipe on known values; band 2 finer than band 13 (averaged down); pairing only the two bands of one scan, of one sector, once; saved as a colour PNG; chosen on the command line | As described above; 7 of 8 breaks caught (the eighth, keeping other bands' pictures, cannot change a result) |
| The whole chain: our transmitter's radio samples piped into the command line (cs16, 2.4 MS/s, 7 kHz off), through demodulator, frames, files and segments | The picture in the inbox, every pixel |

The phase and output-format parts were broken on purpose to confirm a test fails; so were 28 parts of the Rice decoders and the file layer and 12 of the pictures and the
command line (each caught, after new test cases where one was missed; one change is not caught because a second
check refuses the same input).

An independent review (Dec 8, 2026) ran the C decoder against libaec on 19,200 more lines (1 to 24 bits, every
option and block size), 20,000 damaged lines against the Python version, and 2,000,000 random inputs under the
address and undefined-behaviour checkers: no memory fault. It found seven defects in the file layer, all fixed with a
test each: a damaged last line lost the whole image (now the image comes out, that line black); a packet given twice
blanked the rest of an image (now ignored); a header could ask for any image size (now at most 2^26 pixels); a gap
across two files was miscounted; samples wider than 16 bits were read differently by the C and Python versions (now
refused: HRIT uses 8); a frame of the wrong size raised an error; short headers were read as if whole. Taking the carrier from the 4th
power instead of the square also works (BPSK leaves a tone there too, only weaker), so no test fails for that change.

## Next: real time

GOES never stops, so the station must decode at least as fast as it receives. Measured here on Dec 8, 2026 (2.4 MS/s,
500 frames, one core): the demodulator needs about 0.6 s for each second of signal and the frame path about 0.14 s
(after the Viterbi was made 2.7 times faster), so the whole chain keeps up on one core, about 0.8 s a second. The demodulator does its per-sample work in
single precision since Dec 8, 2026 (about 16 % faster; the same decisions on 1.85 million symbols as before), keeping
the phases and the symbol clock in double precision. `ParallelDemodulator` (written
Dec 8, 2026; every frame, joins exact) moves the demodulator into worker processes; this workspace has only two
virtual cores, which the main process and one worker share, so it gains nothing here. On the mini PC's four cores,
two or three workers should give about 2 to 3 x; that is to be measured on the station's own processor. Acquiring the
carrier costs little (the same time with or without a hint), so the next saving is the demodulator's per-sample work.
