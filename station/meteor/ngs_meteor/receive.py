# NEDAP Ground Station (NGS) · station/meteor/ngs_meteor/receive.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""From the demodulator's samples to corrected CADUs, written for NGS.

Meteor-M N2-3 and N2-4 (72k mode), from ccsds-meteor-lrpt-receiver's signal-spec.md (read from SatDump 1.2.2 and
confirmed on a real N2-4 pass, Nov 21, 2026; to confirm on the station's own recordings):
- the frame bits are NRZ-M coded before the convolutional code, so after Viterbi each bit is XORed with the one
  before (coding.NrzmDecoder);
- the convolutional code has G1 = 171 first, then G2 = 133, neither inverted;
- Reed-Solomon in the conventional basis, not the dual basis CCSDS uses (dual=False).

The demodulator leaves open which rail leads, the quarter turn, and which sample starts a symbol (qpsk.serial). All
are settled the same way: the sync marker, NRZ-M coded and convolutionally encoded, is a fixed pattern of code bits
(after its first 6 bits, which also depend on the bits before it), and its complement when the bit before the marker
is a 1. For each way of reading the samples, the pattern (or its complement) is searched for in the hard decisions;
the way that finds it is used and kept while it goes on finding it. The search over all ways is repeated only in a
segment (half a second) where the current way no longer finds it, so a slip of the carrier phase costs only the
frames around it. A half turn needs no search: it inverts every bit, which NRZ-M decoding undoes.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'ccsds'))
from ngs_ccsds import coding, frames  # noqa: E402

from . import qpsk  # noqa: E402

SEGMENT_S = 0.5
PATTERN_ERRORS = 6                   # wrong code bits allowed in the 52-bit encoded marker
WAYS = [(swap, rot, start) for swap in (False, True) for rot in (0, 1) for start in (0, 1)]


def encoded_marker(nrzm=True, invert_g2=False):
    """The marker's code bits that depend only on the marker (its bits 6 to 31): 52 bits."""
    bits = np.unpackbits(np.frombuffer(coding.ASM, dtype=np.uint8))
    if nrzm:
        bits = coding.nrzm_encode(bits, 0)
    return coding.encode(bits, invert_g2=invert_g2)[12:]


def marker_hits(soft, pattern):
    """How many places in a run of soft bits hold the pattern or its complement (within PATTERN_ERRORS), checked at
    every pair boundary."""
    hard = (np.asarray(soft) < 0).astype(np.int8)
    n = hard.size - hard.size % 2
    if n < pattern.size + 2:
        return 0
    w = np.lib.stride_tricks.sliding_window_view(hard[:n], pattern.size)[::2]
    wrong = np.sum(w != pattern.astype(np.int8), axis=1)
    return int(np.sum((wrong <= PATTERN_ERRORS) | (wrong >= pattern.size - PATTERN_ERRORS)))


class Receiver:
    """Samples in (two a symbol), CADUs out. Feed it the demodulator's output in pieces of any size. The defaults are
    Meteor-M N2-3 and N2-4's; nrzm=False, dual=True, invert_g2=True give plain CCSDS."""

    def __init__(self, symbol_rate=qpsk.SYMBOL_RATE, nrzm=True, dual=False, invert_g2=False):
        self.seg = 2 * int(SEGMENT_S * symbol_rate)
        self.nrzm, self.invert_g2 = nrzm, invert_g2
        self.pattern = encoded_marker(nrzm, invert_g2)
        self.pending = np.zeros(0, dtype=np.complex128)
        self.way = None
        self.viterbi = None
        self.diff = None
        self.deframer = frames.Deframer(dual=dual)
        self.stats = {'way_changes': 0}

    def process(self, samples):
        self.pending = np.concatenate([self.pending, np.asarray(samples, dtype=np.complex128)])
        out = []
        while self.pending.size >= self.seg:
            part, self.pending = self.pending[:self.seg], self.pending[self.seg:]
            out += self._segment(part)
        return out

    def flush(self):
        out = self._segment(self.pending) if self.pending.size else []
        self.pending = np.zeros(0, dtype=np.complex128)
        if self.viterbi is not None:
            out += self.deframer.process(self._bits(self.viterbi.flush()))
        return out + self.deframer.flush()

    def _bits(self, decoded):
        return self.diff.process(decoded) if self.nrzm else decoded

    def _segment(self, part):
        # keep the current way while it still finds the marker (switching between equivalent ways would restart the
        # decoder for nothing); search them all only when it stops finding it
        if self.way is not None and marker_hits(qpsk.serial(part, *self.way), self.pattern) > 0:
            way = self.way
        else:
            scores = [marker_hits(qpsk.serial(part, *w), self.pattern) for w in WAYS]
            k = int(np.argmax(scores))
            way = WAYS[k] if scores[k] > 0 else None
        out = []
        restart = way is not None and way != self.way
        if restart:
            if self.viterbi is not None:
                out += self.deframer.process(self._bits(self.viterbi.flush()))
            self.way = way
            self.viterbi = coding.Viterbi(invert_g2=self.invert_g2)
            self.diff = coding.NrzmDecoder()
            self.stats['way_changes'] += 1
        if self.viterbi is None:
            return out
        # the start offset applies only where the decoder starts; after that the stream continues sample by sample
        soft = qpsk.serial(part, self.way[0], self.way[1], self.way[2] if restart else 0)
        return out + self.deframer.process(self._bits(self.viterbi.process(soft)))
