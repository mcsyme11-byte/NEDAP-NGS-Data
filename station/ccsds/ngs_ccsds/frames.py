# NEDAP Ground Station (NGS) · station/ccsds/ngs_ccsds/frames.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Channel access data units (CADUs) from a stream of decoded bits, written for NGS from CCSDS 131.0-B.

A CADU is the attached sync marker (4 bytes, never randomized) and a Reed-Solomon codeblock of 255 I bytes,
randomized. The receiver:
1. finds the marker (or its inverse: a receiver locked 180 degrees out inverts every bit), allowing a few wrong bits,
   and believes it only when another follows one or two CADUs later;
2. once locked, expects the next marker exactly one CADU later, in either polarity (the polarity can flip during a
   pass). If it is not there, it looks for a confirmed marker anywhere up to the CADU after (a bit slipped, inserted
   or lost, or a gap); if none is found, it keeps the lock through a few missed markers ("flywheel"), so a CADU whose
   marker alone was hit by noise is still read;
3. derandomizes the codeblock and corrects it (rs.decode).

Some patterns that are not frames are still valid Reed-Solomon codeblocks: a constant run of bits (silence, decoded)
and any codeblock with every bit inverted. So a codeblock of (almost) one bit value is refused, polarity is checked at
every marker, and a lock that yields only bad CADUs is given up and searched for again.
Meteor and GOES both send CADUs of 1024 bytes (I = 4); to confirm for each against the operators' documents.
"""
from dataclasses import dataclass

import numpy as np

from . import coding, rs

SEARCH_ERRORS = 3                    # wrong bits allowed in a marker found by search
LOCKED_ERRORS = 8                    # ... and in one where a locked receiver expects it
MISSES_ALLOWED = 4                   # markers missed in a row before the lock is given up
BAD_ALLOWED = 4                      # uncorrectable CADUs in a row before the lock is given up
CONSTANT = 0.98                      # a codeblock with more than this share of one bit value is refused

_ASM_BITS = np.unpackbits(np.frombuffer(coding.ASM, dtype=np.uint8))


@dataclass
class Cadu:
    bit_pos: int                     # where its marker starts, in bits of the whole stream
    inverted: bool
    data: bytes                      # the 223 I data bytes, corrected where possible
    corrected: list                  # bytes corrected per codeword; -1 where one could not be corrected
    marker: bool = True              # whether its own marker was found (False: placed by the flywheel)

    @property
    def ok(self):
        return all(c >= 0 for c in self.corrected)


def build(data, depth=4, dual=True):
    """The bytes of a CADU carrying 223 I data bytes (for tests: our own transmitter)."""
    return coding.ASM + coding.derandomize(rs.encode(data, depth, dual))


class Deframer:
    def __init__(self, depth=4, dual=True):
        self.depth = depth
        self.dual = dual
        self.length = 8 * (4 + 255 * depth)          # bits from one marker to the next
        self.buf = np.zeros(0, dtype=np.uint8)
        self.base = 0                                 # stream position of buf[0]
        self.locked = None                            # polarity (inverted?) while locked; the marker is at buf[0]
        self.marker_here = True
        self.misses = 0
        self.bad_run = 0
        self.stats = {'cadus': 0, 'uncorrectable': 0, 'constant': 0, 'lock_lost': 0, 'realigned': 0,
                      'polarity_flips': 0}

    def process(self, bits):
        """Decoded bits in (any number); the complete CADUs found so far out. Blocks of a few thousand bits or more
        keep the search cheap."""
        self.buf = np.concatenate([self.buf, np.asarray(bits, dtype=np.uint8)])
        out = []
        L = self.length
        while True:
            if self.locked is None:
                found = self._search()
                if found is None:
                    break
                self.locked, self.marker_here, self.misses, self.bad_run = found, True, 0, 0
            if self.buf.size < 3 * L + 32:            # this CADU, and room to look for a marker up to two later
                break
            inverted = self.locked
            cadu = self._read(0, inverted, self.marker_here)
            out.append(cadu)
            self.bad_run = 0 if cadu.ok else self.bad_run + 1
            if self.bad_run > BAD_ALLOWED:            # a false lock (or the signal is gone): search again
                self._unlock(33)
                continue
            if self._marker_errors(L, inverted) <= LOCKED_ERRORS:
                nxt, self.marker_here = L, True
            elif self._marker_errors(L, not inverted) <= LOCKED_ERRORS:
                nxt, self.marker_here, self.locked = L, True, not inverted
                self.stats['polarity_flips'] += 1
            else:
                q = self._confirmed(32, 2 * L - 32, LOCKED_ERRORS)
                if q is not None:                      # a bit slipped, or a gap: follow the markers
                    nxt, self.locked = q
                    self.marker_here = True
                    self.stats['realigned'] += 1
                else:
                    nxt, self.marker_here = L, False
            if self.marker_here:
                self.misses = 0
            else:
                self.misses += 1
                if self.misses > MISSES_ALLOWED:
                    self._unlock(L)
                    continue
            self._drop(nxt)
        if self.locked is None and self.buf.size > 3 * L:    # nothing found: keep only what a search still needs
            self._drop(self.buf.size - 2 * L - 32)
        return out

    def flush(self):
        """At the end of the stream: the CADUs still held, as far as their bits arrived (they have no later markers to
        check against); a lone marker with no confirmation is read only if its codeblock corrects."""
        out = []
        L = self.length
        if self.locked is None:
            normal, inv = coding.find_asm(self.buf, SEARCH_ERRORS)
            for p, inverted in sorted([(p, False) for p in normal] + [(p, True) for p in inv]):
                if p + L <= self.buf.size:
                    cadu = self._read(p, inverted, True)
                    if cadu.ok:
                        out.append(cadu)
                        self._drop(p + L)
                        self.locked = inverted
                        break
        while self.locked is not None and self.buf.size >= L:
            if self._marker_errors(0, not self.locked) <= LOCKED_ERRORS < self._marker_errors(0, self.locked):
                self.locked = not self.locked
            here = self._marker_errors(0, self.locked) <= LOCKED_ERRORS
            out.append(self._read(0, self.locked, here))
            self._drop(L)
        self._drop(self.buf.size)
        self.locked = None
        return out

    def _unlock(self, n):
        self.locked = None
        self.stats['lock_lost'] += 1
        self._drop(n)

    def _drop(self, n):
        self.buf = self.buf[n:]
        self.base += n

    def _marker_errors(self, p, inverted):
        seg = self.buf[p:p + 32]
        if seg.size < 32:
            return 32
        return int(np.sum((seg ^ (1 if inverted else 0)) != _ASM_BITS))

    def _confirmed(self, lo, hi, confirm_errors):
        """The first marker starting in buf[lo:hi], either polarity, with another one CADU later: (position,
        inverted), or None."""
        normal, inv = coding.find_asm(self.buf[lo:hi + 31], SEARCH_ERRORS)
        for p, inverted in sorted([(p + lo, False) for p in normal] + [(p + lo, True) for p in inv]):
            if self._marker_errors(p + self.length, inverted) <= confirm_errors:
                return p, inverted
        return None

    def _search(self):
        """The first marker (either polarity) confirmed by another exactly one CADU later, or two (in case noise hit
        the next one). A candidate whose confirmation has not arrived yet is kept for the next call."""
        L = self.length
        normal, inv = coding.find_asm(self.buf, SEARCH_ERRORS)
        for p, inverted in sorted([(p, False) for p in normal] + [(p, True) for p in inv]):
            if p + 2 * L + 32 > self.buf.size:
                self._drop(p)                         # wait for more bits before judging it
                return None
            if (self._marker_errors(p + L, inverted) <= LOCKED_ERRORS
                    or self._marker_errors(p + 2 * L, inverted) <= LOCKED_ERRORS):
                self._drop(p)
                return inverted
        return None

    def _read(self, p, inverted, marker):
        start = p + 32
        bits = self.buf[start:start + self.length - 32]
        if inverted:
            bits = bits ^ 1
        self.stats['cadus'] += 1
        share = float(np.mean(bits)) if bits.size else 0.0
        if share > CONSTANT or share < 1 - CONSTANT:  # silence decodes to a constant: a codeword, but no frame
            self.stats['constant'] += 1
            self.stats['uncorrectable'] += 1
            return Cadu(self.base + p, inverted, b'\0' * (223 * self.depth), [-1] * self.depth, marker)
        block = coding.derandomize(np.packbits(bits).tobytes())
        data, counts = rs.decode(block, self.depth, self.dual)
        if any(c < 0 for c in counts):
            self.stats['uncorrectable'] += 1
        return Cadu(self.base + p, inverted, data, counts, marker)
