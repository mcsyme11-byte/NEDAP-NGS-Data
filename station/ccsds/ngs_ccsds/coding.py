# NEDAP Ground Station (NGS) · station/ccsds/ngs_ccsds/coding.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The CCSDS pseudo-randomizer, attached sync marker and rate 1/2 convolutional code, with a soft-decision Viterbi
decoder, written for NGS from CCSDS 131.0-B (sections 3, 8 and 9).

Convolutional code (section 3): constraint length 7, connection vectors G1 = 1111001 (171 octal) and G2 = 1011011
(133 octal), the newest bit first; for each input bit the G1 symbol is sent, then the G2 symbol. CCSDS inverts the
G2 symbol; `invert_g2` lets a decoder follow a satellite that does not (to confirm for Meteor and GOES).

Soft symbols: a float per symbol, positive for a 0 bit sent and negative for a 1 (the usual BPSK mapping 0 -> +1,
1 -> -1); the size says how sure. The Viterbi decoder keeps, for each of the 64 states, the best path's metric (the
sum of symbol x expected sign) and its last bits, and makes its decisions TRACEBACK bits late, which a path that long
has almost always agreed on.

Randomizer (section 9): the sequence from h(x) = x^8 + x^7 + x^5 + x^3 + 1, started at all ones for each frame,
period 255 bits, XORed with every bit after the attached sync marker (which is not randomized).
Attached sync marker (section 8): 1ACFFC1D.
"""
import numpy as np

ASM = bytes.fromhex('1ACFFC1D')
G1, G2 = 0o171, 0o133
K = 7
TRACEBACK = 35 * 2                   # 5 x the constraint length is the usual rule; twice that, for weak signals


def _parity(x):
    return bin(x).count('1') & 1


def randomizer_bits(n):
    """The first n bits of the CCSDS pseudo-random sequence (h(x) = x^8 + x^7 + x^5 + x^3 + 1, all ones at the
    start). As a Fibonacci register: each output bit is the oldest of the last eight, and the new bit is the XOR of the
    bits the polynomial's lower terms select."""
    reg = [1] * 8                     # reg[0] is the next bit out
    out = []
    for _ in range(n):
        out.append(reg[0])
        new = reg[0] ^ reg[3] ^ reg[5] ^ reg[7]       # x^8 + x^5 + x^3 + 1 -> taps 0, 3, 5 and 7 of the window
        reg = reg[1:] + [new]
    return np.array(out, dtype=np.uint8)


RANDOMIZER = np.packbits(randomizer_bits(255 * 8)).tobytes()   # 255 bytes: the sequence repeats every 255 bits


def derandomize(data):
    """XOR with the sequence (the same operation randomizes and derandomizes)."""
    d = np.frombuffer(bytes(data), dtype=np.uint8)
    seq = np.frombuffer(RANDOMIZER * (d.size // 255 + 1), dtype=np.uint8)[:d.size]
    return (d ^ seq).tobytes()


# --- convolutional code ------------------------------------------------------------------------------------

def _outputs(invert_g2):
    """For each state (the last 6 bits, newest highest) and input bit: the two code bits."""
    out = np.zeros((64, 2, 2), dtype=np.uint8)
    for s in range(64):
        for b in (0, 1):
            reg = (b << 6) | s                        # bit 6 is the newest, matching G's highest bit
            out[s, b, 0] = _parity(reg & G1)
            out[s, b, 1] = _parity(reg & G2) ^ (1 if invert_g2 else 0)
    return out


def encode(bits, invert_g2=True, state=0):
    """Bits in -> code bits out (two per input bit: G1, then G2)."""
    table = _outputs(invert_g2)
    out = np.zeros(2 * len(bits), dtype=np.uint8)
    for i, b in enumerate(bits):
        out[2 * i], out[2 * i + 1] = table[state, b]
        state = ((b << 6) | state) >> 1
    return out


class PyViterbi:
    """A streaming soft-decision decoder. process() takes soft symbols (any number) and returns the bits it has
    decided so far; flush() returns the rest."""

    def __init__(self, invert_g2=True):
        out = _outputs(invert_g2)
        # state s with input b goes to state ((b << 6) | s) >> 1; seen from the new state t, the two ways in are the
        # old states p = ((t << 1) & 63) | q, q = 0 or 1, both with input bit b = t >> 5
        t = np.arange(64)
        self.prev = np.stack([((t << 1) & 63), ((t << 1) & 63) | 1], axis=1)      # 64 x 2
        b = t >> 5
        self.sign = np.zeros((64, 2, 2))
        for q in (0, 1):
            bits = out[self.prev[:, q], b]                                        # 64 x 2 code bits
            self.sign[:, q, :] = 1.0 - 2.0 * bits                                 # 0 -> +1, 1 -> -1
        self.bit_of_state = b.astype(np.uint8)
        self.metric = np.zeros(64)
        self.history = []                            # per step: which way in (0/1) for each state
        self.carry = np.zeros(0)
        self.decided = 0

    def process(self, soft):
        soft = np.asarray(soft, dtype=np.float64)
        if not np.all(np.isfinite(soft)) or np.any(np.abs(soft) > 1e6):
            soft = np.clip(np.nan_to_num(soft, nan=0.0), -1e6, 1e6)   # one bad value must not spoil every metric
        soft = np.concatenate([self.carry, soft])
        n = soft.size // 2
        self.carry = soft[2 * n:]
        sym = soft[:2 * n].reshape(n, 2)
        for k in range(n):
            cand = self.metric[self.prev] + self.sign @ sym[k]                   # 64 x 2
            way = (cand[:, 1] > cand[:, 0]).astype(np.uint8)
            self.metric = np.where(way, cand[:, 1], cand[:, 0])
            self.metric -= self.metric.max()                                      # keep the numbers small
            self.history.append(way)
        return self._decide(final=False)

    def flush(self):
        return self._decide(final=True)

    def _decide(self, final):
        keep = 0 if final else TRACEBACK
        n_out = len(self.history) - keep
        if n_out <= 0:
            return np.zeros(0, dtype=np.uint8)
        s = int(np.argmax(self.metric))
        path = np.zeros(len(self.history), dtype=np.uint8)
        for k in range(len(self.history) - 1, -1, -1):
            path[k] = self.bit_of_state[s]
            s = int(self.prev[s, self.history[k][s]])
        out = path[:n_out]
        self.history = self.history[n_out:]
        self.decided += n_out
        return out


def Viterbi(invert_g2=True):
    """The C decoder (cviterbi.py) when it can be built, else the Python one: the same bits either way (tested)."""
    from . import cviterbi
    py = PyViterbi(invert_g2)
    if cviterbi.available():
        return _Cleaned(cviterbi.CViterbi(py.sign, TRACEBACK))
    return py


class _Cleaned:
    """Bad soft values cleaned before the C decoder, as PyViterbi.process does."""

    def __init__(self, inner):
        self.inner = inner

    def process(self, soft):
        soft = np.asarray(soft, dtype=np.float64)
        if not np.all(np.isfinite(soft)) or np.any(np.abs(soft) > 1e6):
            soft = np.clip(np.nan_to_num(soft, nan=0.0), -1e6, 1e6)
        return self.inner.process(soft)

    def flush(self):
        return self.inner.flush()


def decode(soft, invert_g2=True):
    v = Viterbi(invert_g2)
    return np.concatenate([v.process(soft), v.flush()])


# --- NRZ-M (differential) coding --------------------------------------------------------------------------

def nrzm_encode(bits, last=0):
    """NRZ-M: a 1 is sent as a change of level, a 0 as no change: out[n] = in[n] XOR out[n-1]."""
    b = np.asarray(bits, dtype=np.uint8)
    return (np.bitwise_xor.accumulate(np.concatenate([[last], b])) [1:]).astype(np.uint8)


class NrzmDecoder:
    """The inverse, streaming: out[n] = in[n] XOR in[n-1]. Inverting every bit of the input leaves the output
    unchanged (apart from the first bit), which is why a receiver with NRZ-M need not tell 0 from 180 degrees."""

    def __init__(self):
        self.last = 0

    def process(self, bits):
        b = np.asarray(bits, dtype=np.uint8)
        if b.size == 0:
            return b
        out = b ^ np.concatenate([[self.last], b[:-1]]).astype(np.uint8)
        self.last = int(b[-1])
        return out


# --- frame sync --------------------------------------------------------------------------------------------

def find_asm(bits, max_errors=0):
    """Positions in a bit array where the attached sync marker starts, with at most max_errors wrong bits; and the
    same for the inverted marker (a receiver whose phase is 180 degrees out gives every bit inverted)."""
    asm = np.unpackbits(np.frombuffer(ASM, dtype=np.uint8)).astype(np.int8)
    b = np.asarray(bits, dtype=np.int8)
    if b.size < 32:
        return [], []
    windows = np.lib.stride_tricks.sliding_window_view(b, 32)
    wrong = np.sum(windows != asm, axis=1)
    return list(np.flatnonzero(wrong <= max_errors)), list(np.flatnonzero(32 - wrong <= max_errors))
