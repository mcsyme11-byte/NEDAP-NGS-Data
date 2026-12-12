<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# Shared tools

Written Dec 7, 2026. The pieces every one of the station's own decoders uses. Python 3.11 or later and NumPy
(`python3-numpy` in Debian).

**Test:** from `station/common`, `python3 -m unittest discover -s tests -v`.

| File | What it does |
|---|---|
| `ngs_common/iq.py` | Reads radio samples from a file or a pipe in chunks, never splitting a sample: `cu8` (as `rtl_sdr` writes), `cs16`, `cf32`; and writes them (for our own signal simulators) |
| `ngs_common/astro.py` | The Sun and the Moon to the station's needs: altitude for a given position, the Moon's phase and lit fraction, day, twilight or night (low-precision formulas from Meeus; within 0.1 degree of USNO's 2026 phase times, tested) |
| `ngs_common/dsp.py` | A frequency shifter whose phase never drifts, low-pass filters (windowed sinc), a filter-and-decimate stage, signal power in dB, an FM demodulator and a narrowband FM receiver (channel filter with room for Doppler, thinning, demodulation). Each gives the same result whether a recording is processed whole or in chunks |

Samples come from the radio through `rtl_sdr`'s output (a pipe or a file), so our MIT code is never linked with the
GPL radio driver, and one radio's samples can feed both the proven decoder and ours (`station/RESEARCH.md`).
More tools are added here only when a second program needs them.
