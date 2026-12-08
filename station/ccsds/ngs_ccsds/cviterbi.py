# NEDAP Ground Station (NGS) · station/ccsds/ngs_ccsds/cviterbi.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The C Viterbi decoder (viterbi.c): built with the system's C compiler on first use, into a cache folder, and loaded
with ctypes. available() says whether it could be built; if not, coding.Viterbi falls back to the Python decoder."""
import ctypes
import hashlib
import os
import subprocess
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, 'viterbi.c')
CACHE = os.path.join(os.path.expanduser(os.environ.get('NGS_CACHE', '~/.cache/ngs')), 'build')

_lib = None
_tried = False


def _load():
    global _lib, _tried
    if _tried:
        return _lib
    _tried = True
    try:
        with open(SOURCE, 'rb') as f:
            tag = hashlib.sha256(f.read()).hexdigest()[:16]
        path = os.path.join(CACHE, f'ngs_viterbi_{tag}.so')
        if not os.path.exists(path):
            os.makedirs(CACHE, exist_ok=True)
            tmp = path + f'.{os.getpid()}.tmp'
            subprocess.run([os.environ.get('CC', 'cc'), '-O3', '-shared', '-fPIC', '-o', tmp, SOURCE],
                           check=True, capture_output=True, timeout=120)
            os.replace(tmp, path)
        lib = ctypes.CDLL(path)
        lib.vit_new.restype = ctypes.c_void_p
        lib.vit_new.argtypes = [ctypes.c_void_p]
        lib.vit_free.argtypes = [ctypes.c_void_p]
        lib.vit_step.restype = ctypes.c_long
        lib.vit_step.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long, ctypes.c_long, ctypes.c_void_p]
        _lib = lib
    except (OSError, subprocess.SubprocessError) as e:
        print(f'note: the C Viterbi decoder could not be built ({e}); using the slower Python one', file=sys.stderr)
        _lib = None
    return _lib


def available():
    return _load() is not None


class CViterbi:
    """The same interface as coding.PyViterbi: process(soft) -> bits decided so far; flush() -> the rest."""

    def __init__(self, sign, traceback):
        self.lib = _load()
        if self.lib is None:
            raise OSError('the C Viterbi decoder is not available')
        self.sign = np.ascontiguousarray(sign, dtype=np.float64)          # 64 x 2 x 2
        self.handle = self.lib.vit_new(self.sign.ctypes.data)
        if not self.handle:
            raise MemoryError
        self.traceback = traceback
        self.carry = np.zeros(0)
        self.held = 0                                                       # steps not yet decided

    def __del__(self):
        if getattr(self, 'handle', None):
            self.lib.vit_free(self.handle)
            self.handle = None

    def _run(self, sym, keep):
        n = sym.size // 2
        out = np.empty(self.held + n, dtype=np.uint8)
        got = self.lib.vit_step(self.handle, sym.ctypes.data, n, keep, out.ctypes.data)
        if got < 0:
            raise MemoryError
        self.held = self.held + n - got
        return out[:got]

    def process(self, soft):
        soft = np.concatenate([self.carry, np.asarray(soft, dtype=np.float64)])
        n = soft.size // 2
        self.carry = soft[2 * n:]
        return self._run(np.ascontiguousarray(soft[:2 * n]), self.traceback)

    def flush(self):
        return self._run(np.zeros(0), 0)
