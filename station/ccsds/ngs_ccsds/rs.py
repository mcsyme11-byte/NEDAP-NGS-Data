# NEDAP Ground Station (NGS) · station/ccsds/ngs_ccsds/rs.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The CCSDS Reed-Solomon (255,223) code, written for NGS from CCSDS 131.0-B, section 4 and Annex F.

The code (section 4.3):
- symbols of 8 bits in GF(256), the field built on F(x) = x^8 + x^7 + x^2 + x + 1 (alpha is a root of F);
- generator g(x) = product of (x - alpha^(11 j)) for j = 112 ... 143 (E = 16: up to 16 wrong bytes corrected);
- systematic: 223 data bytes, then 32 check bytes;
- on the link, every byte is in the "dual basis" (Berlekamp) representation; the code itself is defined in the
  conventional one. Meteor departs from this and sends the conventional representation (`dual=False`; read from
  SatDump's Meteor pipeline and confirmed on a real Meteor-M N2-4 pass, ccsds-meteor-lrpt-receiver's signal-spec.md). The two 8 x 8 bit matrices below are the standard's (section 4.3.9.3); each reproduces one of
  Annex F's worked examples (tested);
- interleaving depth I (1 to 5, or 8): codeword k holds the bytes k, k + I, k + 2I ... of a block of 255 I bytes.
  Meteor and GOES both use I = 4 (to confirm for each against the operators' documents).

The decoder is the usual one: syndromes, Berlekamp-Massey for the error locator, a search over every position
(Chien) for its roots, and Forney's formula for each error's value. With beta = alpha^11 as the code's own primitive
element, the roots are beta^112 ... beta^143, and an error at position i (counting from the last byte, 0) has locator
beta^i.
"""
import numpy as np

N, K, E = 255, 223, 16
POLY = 0x187                     # x^8 + x^7 + x^2 + x + 1
FCR = 112                        # first root: beta^112
STEP = 11                        # beta = alpha^11

# alpha^k for k = 0 ... 509 (doubled so a sum of two logs needs no modulo), and log_alpha of every non-zero byte
EXP = np.zeros(510, dtype=np.int64)
LOG = np.zeros(256, dtype=np.int64)
_v = 1
for _k in range(255):
    EXP[_k] = _v
    LOG[_v] = _k
    _v <<= 1
    if _v & 0x100:
        _v ^= POLY
EXP[255:] = EXP[:255]


def mul(a, b):
    return 0 if a == 0 or b == 0 else int(EXP[LOG[a] + LOG[b]])


def inv(a):
    if a == 0:
        raise ZeroDivisionError('0 has no inverse')
    return int(EXP[(255 - LOG[a]) % 255])


def apow(k):
    """alpha^k for any integer k."""
    return int(EXP[k % 255])


def _generator():
    g = [1]                                           # coefficients, highest power first
    for j in range(FCR, FCR + 2 * E):
        root = apow(STEP * j)
        out = g + [0]
        for i, c in enumerate(g):                     # g(x) * (x - root); minus is plus in GF(2^8)
            out[i + 1] ^= mul(c, root)
        g = out
    return g


GENERATOR = _generator()                              # 33 coefficients, highest power first; GENERATOR[0] = 1

# --- dual basis (CCSDS 131.0-B section 4.3.9.3): [z0 ... z7] = [u7 ... u0] x TO_DUAL ; [u7 ... u0] = [z0 ... z7] x
# TO_CONV, where u7 ... u0 are a conventional byte's bits from the highest and z0 ... z7 the dual byte's bits, z0 sent
# first (the byte's highest bit). Both read as bit strings left to right, so both are plain bytes here.
_TO_DUAL_ROWS = ['10001101', '11101111', '11101100', '10000110', '11111010', '10011001', '10101111', '01111011']
_TO_CONV_ROWS = ['11000101', '01000010', '00101110', '11111101', '11110000', '01111001', '10101100', '11001100']


def _table(rows):
    m = [int(r, 2) for r in rows]                     # row k: the output bits for input bit k (from the left)
    out = np.zeros(256, dtype=np.uint8)
    for x in range(256):
        y = 0
        for k in range(8):
            if (x >> (7 - k)) & 1:
                y ^= m[k]
        out[x] = y
    return out


TO_DUAL = _table(_TO_DUAL_ROWS)
TO_CONV = _table(_TO_CONV_ROWS)
_SAME = np.arange(256, dtype=np.uint8)


# --- encoding -----------------------------------------------------------------------------------------------

def encode_conventional(data):
    """223 bytes (conventional basis) -> 255: the data then 32 check bytes, the remainder of data(x) x^32 / g(x)."""
    if len(data) != K:
        raise ValueError(f'need {K} bytes')
    reg = [0] * (2 * E)
    for d in data:
        fb = d ^ reg[0]
        reg = reg[1:] + [0]
        if fb:
            for i in range(2 * E):
                reg[i] ^= mul(fb, GENERATOR[i + 1])
    return bytes(data) + bytes(reg)


def encode(data, depth=1, dual=True):
    """223 I bytes as sent -> the 255 I byte block with I interleaved codewords, as sent (in the dual basis, or with
    dual=False the conventional one)."""
    to_conv = TO_CONV if dual else _SAME
    to_dual = TO_DUAL if dual else _SAME
    data = np.frombuffer(bytes(data), dtype=np.uint8)
    if data.size != K * depth:
        raise ValueError(f'need {K * depth} bytes')
    out = np.zeros(N * depth, dtype=np.uint8)
    for k in range(depth):
        cw = encode_conventional(bytes(to_conv[data[k::depth]]))
        out[k::depth] = to_dual[np.frombuffer(cw, dtype=np.uint8)]
    return out.tobytes()


# --- decoding -----------------------------------------------------------------------------------------------

def _poly_eval(p, x):
    """p (lowest power first) at x."""
    y = 0
    for c in reversed(p):
        y = mul(y, x) ^ c
    return y


def syndromes(cw):
    """The 32 syndromes S_j = c(beta^(112 + j)), j = 0 ... 31, of a conventional-basis codeword (bytes, first =
    highest power). All zero for a valid codeword. All 32 at once: each non-zero byte's log, plus its power of x times
    each root's log, looked up and XORed together."""
    c = np.frombuffer(bytes(cw), dtype=np.uint8).astype(np.int64)
    nz = np.flatnonzero(c)
    if nz.size == 0:
        return [0] * (2 * E)
    e = (LOG[c[nz]][:, None] + _ROOT_POWERS[nz]) % 255          # n x 32
    return [int(v) for v in np.bitwise_xor.reduce(EXP[e], axis=0)]


# for byte k (power N - 1 - k) and root j: the log of (beta^(112 + j))^(N - 1 - k)
_ROOT_POWERS = (np.arange(N - 1, -1, -1)[:, None] * STEP * (FCR + np.arange(2 * E))[None, :]) % 255


def decode_conventional(cw):
    """Corrects one conventional-basis codeword. Returns (corrected 255 bytes, number of bytes corrected), or
    (None, -1) if it cannot be corrected (more than 16 wrong bytes, detected)."""
    cw = bytearray(cw)
    if len(cw) != N:
        raise ValueError(f'need {N} bytes')
    S = syndromes(cw)
    if not any(S):
        return bytes(cw), 0
    # Berlekamp-Massey: the shortest locator Lambda(x) (lowest power first) generating the syndromes
    lam, prev = [1], [1]
    L, m, b = 0, 1, 1
    for n in range(2 * E):
        d = S[n]
        for i in range(1, L + 1):
            if i < len(lam):
                d ^= mul(lam[i], S[n - i])
        if d == 0:
            m += 1
            continue
        coef = mul(d, inv(b))
        shifted = [0] * m + [mul(coef, c) for c in prev]
        new = [(lam[i] if i < len(lam) else 0) ^ (shifted[i] if i < len(shifted) else 0)
               for i in range(max(len(lam), len(shifted)))]
        if 2 * L <= n:
            prev, L, b, m = lam, n + 1 - L, d, 1
        else:
            m += 1
        lam = new
    while len(lam) > 1 and lam[-1] == 0:
        lam.pop()
    if L > E or len(lam) - 1 != L:
        return None, -1
    # Chien search: position i (from the end) is wrong where Lambda(beta^-i) = 0
    positions = [i for i in range(N) if _poly_eval(lam, apow(-STEP * i)) == 0]
    if len(positions) != L:
        return None, -1
    # Forney: Omega(x) = S(x) Lambda(x) mod x^32; e_i = X^(1 - FCR) Omega(X^-1) / Lambda'(X^-1), X = beta^i
    omega = [0] * (2 * E)
    for i, s in enumerate(S):
        if s:
            for k, l in enumerate(lam):
                if i + k < 2 * E:
                    omega[i + k] ^= mul(s, l)
    dlam = [lam[i] if i % 2 else 0 for i in range(1, len(lam))]   # formal derivative (characteristic 2)
    for i in positions:
        x_inv = apow(-STEP * i)
        den = _poly_eval(dlam, x_inv)
        if den == 0:
            return None, -1
        e = mul(mul(_poly_eval(omega, x_inv), inv(den)), apow(STEP * i * (1 - FCR)))
        cw[N - 1 - i] ^= e
    if any(syndromes(cw)):                           # never hand on a "correction" that is not a codeword
        return None, -1
    return bytes(cw), len(positions)


def decode(block, depth=1, dual=True):
    """Corrects a block as received (I interleaved codewords; dual basis unless dual=False). Returns (the 223 I data
    bytes, the number of bytes corrected in each codeword, -1 where one could not be corrected). Data from a codeword
    that could not be corrected is returned as received."""
    raw = np.frombuffer(bytes(block), dtype=np.uint8)
    if raw.size != N * depth:
        raise ValueError(f'need {N * depth} bytes')
    out = raw.copy()
    counts = []
    for k in range(depth):
        to_conv = TO_CONV if dual else _SAME
        to_dual = TO_DUAL if dual else _SAME
        fixed, n = decode_conventional(bytes(to_conv[raw[k::depth]]))
        counts.append(n)
        if fixed is not None:
            out[k::depth] = to_dual[np.frombuffer(fixed, dtype=np.uint8)]
    data = np.concatenate([out[k * depth:(k + 1) * depth] for k in range(K)]) if depth > 1 else out[:K]
    return data.tobytes(), counts
