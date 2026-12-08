# NEDAP Ground Station (NGS) · station/adsb/ngs_adsb/demod.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Finding Mode S messages in radio samples, written for NGS with NumPy.

Method (any sample rate of 2 MHz or more):
1. The signal's amplitude, and its running sum, so the energy in any time window, even one that starts or ends part
   way through a sample, is two look-ups (pulses are 0.5 µs; at 2.4 MHz that is 1.2 samples).
2. Preamble: at every sample, the energy in the four pulse windows (0, 1, 3.5 and 4.5 µs) against quiet windows
   well clear of them. Where the pulses together stand clearly above the quiet, and none is below it, a message
   may start; the best start in each run of neighbouring candidates is kept. The checksum is the final judge.
3. Bits: for each candidate, and a few sub-sample shifts of it, each bit is 1 if its first half-microsecond holds
   more energy than its second.
4. The checksum decides, and an aircraft must be confirmed before anything weaker is believed (rules below).

Rules that keep noise from inventing aircraft (measured: see README):
- An address is confirmed by two messages that check exactly (DF 17/18 with no error, or DF 11 with no error and
  no interrogator code) within a minute. The first message from an unconfirmed address is held, and released
  when the second arrives; if none arrives within a minute it is dropped. Noise would have to produce two valid
  messages with the same random address.
- Only for a confirmed address: a repaired DF 17/18 (one wrong bit anywhere, or two among its six least certain
  bits), and a DF 11 that carries an interrogator code.
- DF 0/4/5/16/20/21 are never accepted. They hide the address in their parity, so they have no checksum of their
  own: noise can match any known address. With 300 aircraft known, noise made about one a second; even with a
  much stronger preamble required, one in 20 s (Dec 7, 2026). The station's statistics do not need them.

Samples are processed in blocks; each block keeps the samples a message needs after its start and a little before
it, so the result does not depend on how a recording is split into blocks.
"""
from dataclasses import dataclass

import numpy as np

from . import modes

PULSES = (0.0, 1.0, 3.5, 4.5)                                   # µs: the four preamble pulses (0.5 µs each)
# Half-µs windows at least 0.5 µs from any pulse: energy from a pulse that starts part way through a sample can
# spill into the windows right beside it, but never into these.
FAR_QUIET = (2.0, 2.5, 5.5, 6.0, 6.5, 7.0)
SHIFTS = (0.0, -0.25, 0.25, -0.5, 0.5)                          # sub-sample shifts tried, in samples
WEAK_BITS = 6                                                   # least certain bits tried in pairs
PAIRS = np.array([(x, y) for x in range(WEAK_BITS) for y in range(x + 1, WEAK_BITS)])
BIT_SYN = np.array(modes.bit_syndromes(112), dtype=np.int64)
ONE_BIT_KEYS = np.array(list(modes._FIX[112]), dtype=np.int64)
KNOWN_DF = (11, 17, 18)                                         # the formats the decoder can accept
MESSAGE_US = 8 + 112                                            # the longest message, µs
ADDRESS_MEMORY_S = 60.0                                         # how long an address stays confirmed
LEAD = 2                                                        # samples kept before the first start judged


@dataclass(frozen=True)
class Frame:
    sample: float          # the sample (from the start of the stream) where the preamble starts
    msg: bytes
    level: float           # mean pulse amplitude, 0..1 (full scale)
    repaired_bit: object = None   # the bit (or pair of bits) repaired, if any

    @property
    def df(self):
        return modes.df(self.msg)

    def avr(self):
        """The message as an AVR line, '*8D4840D6...;', the text format readsb and dump1090 also write."""
        return '*' + self.msg.hex().upper() + ';'


class Demodulator:
    """Feed it blocks of complex samples (any length) with process(); it returns the messages found in each."""

    def __init__(self, fs, ratio=2.0, min_ratio=1.0, repair=True):
        if fs < 2.0e6:
            raise ValueError('Mode S needs at least 2 MHz of sample rate')
        self.fs = float(fs)
        self.spu = self.fs / 1e6                                 # samples per microsecond
        self.ratio = ratio                  # the pulses' mean must be this many times the quiet level
        self.min_ratio = min_ratio          # and each pulse at least this many times
        self.repair = repair
        self.need = int(np.ceil((MESSAGE_US + 1) * self.spu)) + 2   # samples one start needs after it
        self.kmax = int(np.ceil(0.5 * self.spu)) + 1             # most whole samples inside one half-µs window
        self.tail = np.zeros(LEAD, dtype=np.float32)             # samples kept from the previous block
        self.base = -LEAD                                       # stream index of tail[0]
        self.next_free = 0.0                                    # stream sample before which nothing new may start
        self.confirmed = {}                                     # address -> stream time (s) of its last exact message
        self.pending = {}                                       # address -> (time of its first exact message, frames)
        self._pruned_at = 0.0
        self.stats = {'candidates': 0, 'exact': 0, 'repaired': 0, 'confirmed': 0, 'held_dropped': 0}

    # --- energy in windows that may start and end part way through a sample ---------------------------------
    # Each window is summed from its own few samples, in a fixed order, and its position is kept as a whole
    # sample (from the block) plus a fraction (from the window's offset alone). So its energy is the same to the
    # last bit wherever a block boundary falls, and an exact tie between two starts is always settled the same way.
    def _energy(self, mag, base, off0, off1):
        """Sum of amplitude from base+off0 to base+off1 (samples; base whole, offsets may be fractional), with
        the samples at each end counted for the part of them inside the window."""
        f0, f1 = np.floor(off0), np.floor(off1)
        i0 = base + f0.astype(np.int64)
        i1 = base + f1.astype(np.int64)
        e = (off1 - f1) * mag[i1] - (off0 - f0) * mag[i0]
        n = i1 - i0
        for k in range(self.kmax):
            e = e + np.where(k < n, mag[np.minimum(i0 + k, mag.size - 1)], 0.0)
        return e

    def _window_all(self, mag, r0, r1, off_us, width_us=0.5):
        """The same sum as _energy, for every whole-sample start r0..r1-1 at once: the offsets are the same for all,
        so each term is a plain slice (fast), added in the same order."""
        off0, off1 = off_us * self.spu, (off_us + width_us) * self.spu
        f0, f1 = np.floor(off0), np.floor(off1)
        i0, i1 = r0 + int(f0), r0 + int(f1)
        m = r1 - r0
        e = (off1 - f1) * mag[i1:i1 + m] - (off0 - f0) * mag[i0:i0 + m]
        for k in range(i1 - i0):
            e = e + mag[i0 + k:i0 + k + m]
        return e

    def process(self, samples):
        mag = np.concatenate([self.tail, np.abs(np.asarray(samples, dtype=np.complex64)).astype(np.float32)])
        n_start = mag.size - self.need                          # starts LEAD .. n_start-1 can be judged now
        if n_start <= LEAD:
            self.tail = mag
            return []
        frames = self._scan(mag, n_start)
        keep_from = n_start - LEAD
        self.base += keep_from
        self.tail = mag[keep_from:]
        return frames

    def flush(self):
        """Judge whatever is left at the end of a recording; messages still held (never confirmed) are dropped."""
        frames = self.process(np.zeros(self.need, dtype=np.complex64))
        self.stats['held_dropped'] += sum(len(f) for _, f in self.pending.values())
        self.pending = {}
        return frames

    def _scan(self, mag, n_start):
        mag = mag.astype(np.float64)
        r0, r1 = LEAD - 1, n_start + 1                          # scores one beyond each end, for the neighbours

        # --- 2. preamble: the pulses together well above the quiet, none below it; the best start among neighbours
        high = np.stack([self._window_all(mag, r0, r1, t) for t in PULSES])
        quiet = np.mean([self._window_all(mag, r0, r1, t) for t in FAR_QUIET], axis=0)
        ok = (high.mean(axis=0) > self.ratio * quiet + 1e-9) & (high.min(axis=0) > self.min_ratio * quiet)
        score = np.where(ok, high.sum(axis=0), -np.inf)
        inner = np.arange(1, score.size - 1)                     # positions LEAD .. n_start-1
        is_peak = ok[inner] & (score[inner] >= score[inner - 1]) & (score[inner] > score[inner + 1])
        sel = inner[is_peak]                                    # indices into the score arrays
        if sel.size == 0:
            return []
        cand = sel + r0                                         # indices into mag
        self.stats['candidates'] += int(cand.size)

        # --- 3. bits for every candidate and shift. The offsets depend only on the shift and the bit, never on
        # where the candidate sits in the block. First the 5 format bits: a candidate that is not DF 11, 17 or 18
        # under any shift is dropped.
        shifts = np.array(SHIFTS)
        base = cand[:, None, None]
        t5 = 8.0 + np.arange(5)
        o5 = shifts[:, None] + t5[None, :] * self.spu            # (shifts, 5) in samples
        h = 0.5 * self.spu
        f5 = self._energy(mag, base, o5, o5 + h) > self._energy(mag, base, o5 + h, o5 + 2 * h)
        dfs = (f5 * np.array([16, 8, 4, 2, 1])).sum(axis=2)
        keep = np.isin(dfs, KNOWN_DF).any(axis=1)
        cand, sel = cand[keep], sel[keep]
        if cand.size == 0:
            return []
        base = cand[:, None, None]
        # window edges every half microsecond from 8 to 120 µs: bit i's halves are edges 2i..2i+1 and 2i+1..2i+2
        edges = shifts[:, None] + (8.0 + 0.5 * np.arange(225))[None, :] * self.spu      # (shifts, 225)
        a = self._energy(mag, base, edges[:, 0:-1:2], edges[:, 1::2])
        b = self._energy(mag, base, edges[:, 1::2], edges[:, 2::2])
        st = cand[:, None] + shifts[None, :]                    # start of each (candidate, shift), in the block
        packed = np.packbits(a > b, axis=2)                     # (candidates, shifts, 14 bytes)
        margin = np.abs(a - b)                                  # how clearly each bit was decided
        level = high[:, sel].mean(axis=0) / (0.5 * self.spu)

        # --- 4. checksums of every candidate and shift at once; Python sees only the few that could pass
        nc, ns = packed.shape[:2]
        flat = packed.reshape(nc * ns, 14)
        dfs = np.minimum(flat[:, 0] >> 3, 24)
        syn = np.where(dfs >= 16, modes.syndromes_array(flat), modes.syndromes_array(flat[:, :7]))
        syn, dfs = syn.reshape(nc, ns), dfs.reshape(nc, ns)
        es = (dfs == 17) | (dfs == 18)
        maybe = (es & (syn == 0)) | ((dfs == 11) & ((syn & 0xFFFF80) == 0))
        rows = np.arange(nc)
        best = np.argmax(margin.sum(axis=2), axis=1)
        bsyn, bes = syn[rows, best], es[rows, best]
        one = bes & np.isin(bsyn, ONE_BIT_KEYS)
        weak = np.argsort(margin[rows, best, 5:], axis=1)[:, :WEAK_BITS] + 5
        ws = BIT_SYN[weak]                                      # (candidates, WEAK_BITS)
        pair = ws[:, PAIRS[:, 0]] ^ ws[:, PAIRS[:, 1]]          # (candidates, pairs)
        two = bes & ~one & (pair == bsyn[:, None]).any(axis=1)
        hits = np.flatnonzero(maybe.any(axis=1) | (self.repair & (one | two)))

        frames = []
        for k in hits:
            if self.base + cand[k] < self.next_free:
                continue
            found, used = None, None
            ok_shifts = np.flatnonzero(maybe[k])
            for j in ok_shifts[np.argsort(-margin[k, ok_shifts].sum(axis=1))]:     # best-aligned first
                raw = packed[k, j].tobytes()
                msg = raw[:modes.length_bits(modes.df(raw)) // 8]
                found = self._judge(msg, self.base + st[k, j], float(level[k]))
                if found is not None:
                    used = (j, len(msg))
                    break
            if found is None and self.repair and (one[k] or two[k]):
                j = best[k]
                m = bytearray(packed[k, j].tobytes())
                if one[k]:
                    flips = (modes._FIX[112][int(bsyn[k])],)
                else:
                    p = int(np.flatnonzero(pair[k] == bsyn[k])[0])
                    flips = tuple(int(weak[k, i]) for i in PAIRS[p])
                for i in flips:
                    m[i // 8] ^= 0x80 >> (i % 8)
                found = self._judge_repaired(bytes(m), self.base + st[k, j], float(level[k]),
                                             flips if len(flips) > 1 else flips[0])
                if found is not None:
                    used = (j, 14)
            if found is not None:                       # accepted (emitted now, or held): it occupies its time
                frames += found
                j, nbytes = used
                self.next_free = self.base + st[k, j] + (8 + nbytes * 8) * self.spu
        return frames

    # --- the rules ----------------------------------------------------------------------------------------------
    def _is_confirmed(self, address, t_s):
        last = self.confirmed.get(address)
        return last is not None and t_s - last <= ADDRESS_MEMORY_S

    def _judge(self, msg, pos, level):
        """A message as received. Returns the frames to emit now ([] when held), or None if it is refused."""
        d = modes.df(msg)
        s = modes.syndrome(msg)
        t_s = pos / self.fs
        self._prune(t_s)
        frame = Frame(float(pos), msg, level)
        if (d in (17, 18) and s == 0) or (d == 11 and s == 0):
            self.stats['exact'] += 1
            return self._exact(modes.icao(msg), t_s, frame)
        if d == 11 and s & 0xFFFF80 == 0:                       # carries an interrogator code
            if self._is_confirmed(modes.icao(msg), t_s):
                return [frame]
            return None
        return None

    def _judge_repaired(self, msg, pos, level, flips):
        t_s = pos / self.fs
        if modes.syndrome(msg) == 0 and self._is_confirmed(modes.icao(msg), t_s):
            self.stats['repaired'] += 1
            return [Frame(float(pos), msg, level, flips)]
        return None

    def _exact(self, address, t_s, frame):
        if self._is_confirmed(address, t_s):
            self.confirmed[address] = t_s
            return [frame]
        held = self.pending.get(address)
        if held is not None and t_s - held[0] <= ADDRESS_MEMORY_S:
            del self.pending[address]
            self.confirmed[address] = t_s
            self.stats['confirmed'] += 1
            return held[1] + [frame]
        if held is not None:                                    # an older one never confirmed: it is dropped
            self.stats['held_dropped'] += len(held[1])
        self.pending[address] = (t_s, [frame])
        return []

    def _prune(self, t_s):
        """Forget addresses not heard for a minute, and drop held messages never confirmed (every 10 s)."""
        if t_s - self._pruned_at < 10.0:
            return
        self._pruned_at = t_s
        self.confirmed = {a: t for a, t in self.confirmed.items() if t_s - t <= ADDRESS_MEMORY_S}
        for a in [a for a, (t, _) in self.pending.items() if t_s - t > ADDRESS_MEMORY_S]:
            del self.pending[a]
            self.stats['held_dropped'] += 1
