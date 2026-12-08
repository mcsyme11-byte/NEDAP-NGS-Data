# NEDAP Ground Station (NGS) · station/goes/ngs_goes/rice.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Rice decompression (CCSDS 121.0-B-3, "Lossless Data Compression"), as GOES HRIT uses it for image files: each
packet after a file's headers carries one scan line, compressed on its own (one reference sample interval per line,
no block header: the "raw" form of the szip interface).

The coded line, block by block (J samples per block; the first block of the line also carries the reference sample,
n bits, straight after its option ID, and then only J - 1 coded samples):

  option ID (3 bits for n <= 8, 4 for n <= 16; the basic set, not the restricted one; wider samples, which the
             standard allows with a 5-bit ID, are refused here: HRIT does not use them)
    all zeros + bit 0   zero blocks: a run of all-zero blocks, its length in a fundamental-sequence (FS) code;
                        FS value m: 0-3 -> m + 1 blocks, 4 -> ROS (the rest of this 64-block segment or of the
                        line, whichever ends first), 5 and above -> m blocks
    all zeros + bit 1   second extension: J/2 FS codes, each a pair (a, b) as (a+b)(a+b+1)/2 + b
                        (with a reference sample, the first pair's a is 0 and only b is kept)
    1 .. 2^len - 2      split: k = ID - 1 (k = 0 is the plain FS code); all the FS codes (value >> k), then all the
                        k-bit low parts
    all ones            no compression: each sample in n bits

An FS code for value v is v zeros then a one. With the nearest-neighbour option (NN) the values are the mapped
prediction errors of the unit-delay predictor, undone here (section 4 of the standard); without it they are the
samples themselves.

`decode_line` is the reference, in Python; `decode` uses the C version (rice.c) when it can be built, and is what the
station runs. Both are checked against libaec (BSD-2), run beside them, in the tests.
"""
import ctypes
import hashlib
import os
import subprocess
import sys

import numpy as np

NN = 32          # option bits, as the szip interface and NOAA's header type 131 give them
MSB = 16
K13 = 1          # "allow k = 13": no effect for the sample sizes here (n <= 16 never reaches k = 13)
RAW = 128
ROS = -1
SEGMENT = 64     # blocks per segment, for ROS


class RiceError(ValueError):
    pass


MAX_BITS = 16    # samples of 1 to 16 bits (HRIT uses 8); wider ones are refused


def id_length(n):
    if not 1 <= n <= MAX_BITS:
        raise ValueError(f'samples are 1 to {MAX_BITS} bits')
    return 3 if n <= 8 else 4


class _Bits:
    """An MSB-first bit reader that refuses to read past the end."""

    def __init__(self, data):
        self.bits = np.unpackbits(np.frombuffer(bytes(data), np.uint8))
        self.pos = 0

    def take(self, k):
        if k == 0:
            return 0
        if self.pos + k > len(self.bits):
            raise RiceError('the coded line ends too early')
        v = 0
        for b in self.bits[self.pos:self.pos + k]:
            v = (v << 1) | int(b)
        self.pos += k
        return v

    def fs(self):
        rest = self.bits[self.pos:]
        ones = np.flatnonzero(rest)
        if len(ones) == 0:
            raise RiceError('the coded line ends inside an FS code')
        v = int(ones[0])
        self.pos += v + 1
        return v


def _unmap(deltas, reference_first, n):
    """Samples from the mapped prediction errors; the first value is the reference sample itself."""
    xmax = (1 << n) - 1
    out = np.empty(len(deltas), np.int64)
    prev = None
    for i, d in enumerate(deltas):
        if i == 0 and reference_first:
            x = d
        else:
            theta = min(prev, xmax - prev)
            if d <= 2 * theta:
                x = prev + (d >> 1 if d % 2 == 0 else -((d + 1) >> 1))
            elif theta == prev:                       # the prediction is nearer the bottom of the range
                x = prev + d - theta
            else:
                x = prev - (d - theta)
            if not 0 <= x <= xmax:
                raise RiceError('a prediction error leads outside the sample range')
        out[i] = x
        prev = x
    return out


def decode_line(data, n, columns, block=16, options=NN | MSB | K13 | RAW):
    """One coded scan line -> `columns` samples (numpy, unsigned). Python reference; slow."""
    if block not in (8, 16, 32, 64) or not 1 <= n <= MAX_BITS or columns < 1:
        raise ValueError('bad parameters')
    nn = bool(options & NN)
    r = _Bits(data)
    idl = id_length(n)
    kmax = (1 << idl) - 3
    blocks = -(-columns // block)
    vals = []
    b = 0
    while b < blocks:
        ref = nn and b == 0
        count = block - ref                       # coded values in this block
        head = []
        op = r.take(idl)
        if op == 0:
            second = r.take(1)
            if ref:
                head = [r.take(n)]
            if second == 0:                       # zero blocks
                m = r.fs()
                run = m + 1 if m < 4 else ROS if m == 4 else m
                if run == ROS:
                    run = min(blocks - b, SEGMENT - b % SEGMENT)
                if b + run > blocks:
                    raise RiceError('a run of zero blocks goes past the line')
                vals += head + [0] * (run * block - len(head))
                b += run
                continue
            body = []                             # second extension
            i = 1 if ref else 0
            while i < block:
                m = r.fs()
                s = int((np.sqrt(8 * m + 1) - 1) // 2)       # a + b, from m = s(s+1)/2 + b with b <= s
                while s * (s + 1) // 2 > m:
                    s -= 1
                while (s + 1) * (s + 2) // 2 <= m:
                    s += 1
                bb = m - s * (s + 1) // 2
                if i % 2 == 0:
                    body.append(s - bb)
                    i += 1
                body.append(bb)
                i += 1
            vals += head + body
        elif op == (1 << idl) - 1:                # no compression
            if ref:
                head = [r.take(n)]
            vals += head + [r.take(n) for _ in range(count)]
        else:
            k = op - 1
            if k > kmax:
                raise RiceError('an option ID outside the basic set')
            if ref:
                head = [r.take(n)]
            hi = [r.fs() for _ in range(count)]
            vals += head + [(h << k) | r.take(k) for h in hi]
        b += 1
    vals = np.array(vals[:columns], np.int64)
    if not nn and (vals >= (1 << n)).any():
        raise RiceError('a prediction error leads outside the sample range')
    out = _unmap(vals, True, n) if nn else vals
    return out.astype(np.uint8 if n <= 8 else np.uint16)


# ---- the C version ---------------------------------------------------------------------------------------------

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, 'rice.c')
CACHE = os.path.join(os.path.expanduser(os.environ.get('NGS_CACHE', '~/.cache/ngs')), 'build')
_lib = None
_tried = False
ERRORS = {-1: 'the coded line ends too early', -2: 'a run of zero blocks goes past the line',
          -3: 'a prediction error leads outside the sample range', -4: 'bad parameters'}


def _load():
    global _lib, _tried
    if _tried:
        return _lib
    _tried = True
    try:
        with open(SOURCE, 'rb') as f:
            tag = hashlib.sha256(f.read()).hexdigest()[:16]
        path = os.path.join(CACHE, f'ngs_rice_{tag}.so')
        if not os.path.exists(path):
            os.makedirs(CACHE, exist_ok=True)
            tmp = path + f'.{os.getpid()}.tmp'
            subprocess.run([os.environ.get('CC', 'cc'), '-O2', '-shared', '-fPIC', '-o', tmp, SOURCE],
                           check=True, capture_output=True, timeout=120)
            os.replace(tmp, path)
        lib = ctypes.CDLL(path)
        lib.rice_line.restype = ctypes.c_long
        lib.rice_line.argtypes = [ctypes.c_char_p, ctypes.c_long, ctypes.c_int, ctypes.c_long, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_void_p]
        _lib = lib
    except (OSError, subprocess.SubprocessError) as e:
        print(f'note: the C Rice decoder could not be built ({e}); using the slower Python one', file=sys.stderr)
        _lib = None
    return _lib


def available():
    return _load() is not None


def decode(data, n, columns, block=16, options=NN | MSB | K13 | RAW):
    """One coded scan line -> `columns` samples; the C version when available, else the Python reference."""
    lib = _load()
    if lib is None:
        return decode_line(data, n, columns, block, options)
    if block not in (8, 16, 32, 64) or not 1 <= n <= MAX_BITS or columns < 1:
        raise ValueError('bad parameters')
    out = np.empty(columns, np.uint32)
    data = bytes(data)
    rv = lib.rice_line(data, len(data), n, columns, block, options, out.ctypes.data)
    if rv < 0:
        raise RiceError(ERRORS.get(rv, f'error {rv}'))
    return out.astype(np.uint8 if n <= 8 else np.uint16)
