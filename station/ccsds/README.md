<p align="center"><img src="../../brand/ngs-patch.svg" width="72" alt="The NEDAP Ground Station (NGS) patch"><br><sub>NEDAP Ground Station (NGS) · © 2026 Malcolm Syme · <a href="mailto:mcsyme11@gmail.com">mcsyme11@gmail.com</a></sub></p>

# CCSDS channel coding (shared by the Meteor and GOES decoders)

Written Dec 7, 2026, for NGS: the first part of the project's own Meteor LRPT decoder (`station/RESEARCH.md`), and
later of GOES HRIT, which uses the same coding. It turns the demodulator's soft symbols into corrected frames:
Viterbi decoding of the convolutional code, the sync marker, derandomizing, and Reed-Solomon correction. Written from
CCSDS 131.0-B, "TM Synchronization and Channel Coding" (public.ccsds.org; Issue 2 read Dec 7, 2026; the parts used
are unchanged in later issues, to confirm against Issue 5). Python 3.11 or later and NumPy.

**Test:** from `station/ccsds`, `python3 -m unittest discover -s tests -v`.

## What each part does

| File | What it does |
|---|---|
| `ngs_ccsds/coding.py` | The rate 1/2 convolutional code (constraint length 7, G1 = 171 and G2 = 133 octal, G2 inverted as CCSDS sends it, or not), a streaming soft-decision Viterbi decoder, the pseudo-randomizer (x^8 + x^7 + x^5 + x^3 + 1), NRZ-M differential coding (Meteor), and the sync marker search (1ACFFC1D, either polarity) |
| `ngs_ccsds/rs.py` | The Reed-Solomon (255,223) code: the field on x^8 + x^7 + x^2 + x + 1, roots alpha^(11 j) for j = 112 ... 143, the dual-basis conversion, interleaving of depth I, an encoder (for tests) and a decoder that corrects up to 16 wrong bytes per codeword and reports any codeword it cannot correct |
| `ngs_ccsds/viterbi.c`, `cviterbi.py` | The same Viterbi decoder in C, built with the system's C compiler on first use (into `~/.cache/ngs/build`) and loaded with ctypes; it gives the same bits as the Python one (tested, including exact ties from hard or erased symbols), about 50 times faster since its inner loop was made branch-free on Dec 8, 2026 (2.7 times the earlier C version; about 0.1 s for a second of GOES). Where no compiler is found, the Python decoder is used, with a note |
| `ngs_ccsds/frames.py` | CADUs from decoded bits: finds a marker confirmed by another one or two CADUs later; once locked, follows the markers in either polarity, re-aligns after a bit slip or a gap, keeps the lock through markers hit by noise, and gives it up after 5 bad CADUs in a row; refuses a constant codeblock (decoded silence); derandomizes and corrects each CADU, and reports how many bytes were corrected in each codeword and whether its own marker was found |

## How it was checked (Dec 7, 2026)

| Check | Result |
|---|---|
| The dual-basis conversion, against the standard's two worked examples (Annex F) | Both exact (the two matrices, from section 4.3.9, are each other's inverse) |
| Every codeword evaluated at the generator's 32 roots, with this test's own field arithmetic | All zero; the generator is a palindrome, as roots in inverse pairs require |
| 1, 8 and 16 wrong bytes in every codeword, interleaving depths 1, 4 and 5; every count from 0 to 16 at depth 8, at the first and last bytes and in the check bytes | All corrected, and the counts right |
| 17 to 80 wrong bytes in a codeword (30 trials) | All refused; never a wrong "correction" |
| The randomizer's first 40 bits, against section 9.4 | Exact; period 255 |
| The encoded sync marker, plain and after NRZ-M, against Friedt's Meteor-M2 paper and the ccsds-meteor-lrpt-receiver signal specification (added Dec 8, 2026) | All four exact |
| Reed-Solomon in the conventional basis (Meteor), interleaved 4 times | Corrects; a block in one basis is not a codeword in the other |
| The convolutional code's response to a single 1, against G1 and G2 | Exact |
| Viterbi on a clean signal, whole and in blocks of 333 symbols | Exact |
| Soft values that are not numbers, infinite or 1e308 | Errors only in the few bits around them |
| Viterbi in noise, streamed in blocks of 250 symbols | Bit error rate 2e-4 at Eb/N0 3 dB (uncoded: 2.3e-2), none in 60,000 bits at 4 dB |
| CADUs: both polarities, a marker hit by noise (before and after the lock), every marker with 5 wrong bits, the signal lost, the last CADU of a stream | All read right; the CADUs read in noise after the signal is lost are marked bad, and the lock is dropped |
| CADUs through the convolutional code at Eb/N0 2.5 dB | All exact |
| Silence (all 0 or all 1 bits) while locked; every bit inverted from the fourth CADU on | No CADU from the silence passes; the polarity followed, every CADU right |
| One bit lost, one bit added, 777 bits lost, 12,345 bits of noise inserted | Only the CADU the damage fell in is lost |
| Identical CADUs holding the marker pattern 100 bytes in, then real ones | The false lock is given up; every real CADU read |
| One CADU alone; the deframer used again after a flush | Read (it corrects); positions right |
| 2 million random bits | No CADUs |
| Speed on this workspace's processor (one core) | Viterbi about 170,000 bits a second in Python and 2.2 to 3 million in C (Meteor needs 72,000: two code bits a symbol at 72,000 symbols a second, rate 1/2; GOES about 464,000); Reed-Solomon about 1.7 ms a codeword (Meteor needs about 35 a second) |
| The C decoder against the Python one: 30,000 bits at 1, 3 and 6 dB, blocks of 0 to 4097 symbols, bad values | The same bits |

Each part was also broken on purpose (24 breaks: the field polynomial, the first root, the root step, a dual-basis
bit, Forney's formula, the dual-basis conversion in the encoder, the randomizer's taps, G1 and G2 swapped, the G2
inversion, the Viterbi decision, the decision delay, the marker allowance, the polarity, the second confirmation,
the last CADUs, the constant-block refusal, the polarity check while locked, the re-alignment, the bad-CADU limit,
the lone CADU, the position after a flush, the guard on bad soft values) to confirm a test fails. Two guards are not
reached by any test alone: the Reed-Solomon decoder re-checks every correction (a case too rare to meet in random
trials), and the lock is given up after 5 missed markers (the bad-CADU limit stops the same inputs first).

An independent review (Dec 7, 2026) found these, all fixed with tests the same day: decoded silence, and a stream
whose polarity flipped, were read as good CADUs (both are valid Reed-Solomon codeblocks, so frames read where the
marker is missing were trusted wrongly); a bit slip or gap lost several good CADUs; repeated data holding a
marker-like pattern could hold a false lock; one bad soft value spoiled the Viterbi decoder for good; positions were
wrong after a flush; a lone CADU was never read. Also noted: in Python the Viterbi decoder is fast enough for Meteor
but about 3 times too slow for GOES (moved to C on Dec 8, 2026), and it should always be fed in blocks, as the
station does: a whole pass at once would need several GB.

To confirm for each satellite, against the operators' documents and a real recording (test level 3): whether its G2
symbols are inverted, the CADU length and interleaving depth (both 1024 bytes and I = 4, as published decoders use),
and the bit order of the connection vectors as the standard's figure draws them (taken here as the newest bit first;
a mistake there would fail on the first real recording, never silently).
