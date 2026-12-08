# NEDAP Ground Station (NGS) · station/common/ngs_common/iq.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Reading radio samples (I/Q) from a file or a pipe, in chunks, as complex numbers.

Formats (the names SatDump and readsb use):
  cu8   unsigned 8-bit I then Q, as written by rtl_sdr; 127.5 is zero
  cs16  signed 16-bit little-endian I then Q
  cf32  32-bit float little-endian I then Q

Samples come back as numpy complex64 arrays scaled to about -1..+1. Reading from a pipe (for example
`rtl_sdr -f 1090e6 -s 2.4e6 - | python3 -m ...`) keeps our code separate from the radio driver.
"""
import numpy as np

FORMATS = {
    # name: (numpy dtype of one component, bytes per complex sample)
    'cu8': (np.uint8, 2),
    'cs16': (np.dtype('<i2'), 4),
    'cf32': (np.dtype('<f4'), 8),
}


def bytes_per_sample(fmt):
    """The size in bytes of one complex sample in the given format."""
    try:
        return FORMATS[fmt][1]
    except KeyError:
        raise ValueError(f'unknown sample format {fmt!r}; known: {", ".join(FORMATS)}') from None


def from_bytes(data, fmt):
    """Convert raw bytes (a whole number of samples) to a complex64 array."""
    size = bytes_per_sample(fmt)
    if len(data) % size:
        raise ValueError(f'{len(data)} bytes is not a whole number of {fmt} samples')
    raw = np.frombuffer(data, dtype=FORMATS[fmt][0]).astype(np.float32)
    if fmt == 'cu8':
        raw = (raw - 127.5) / 127.5
    elif fmt == 'cs16':
        raw = raw / 32768.0
    out = np.empty(raw.size // 2, dtype=np.complex64)
    out.real = raw[0::2]
    out.imag = raw[1::2]
    return out


def to_bytes(samples, fmt):
    """Convert complex samples to raw bytes (used by tests and by our own signal simulators)."""
    x = np.asarray(samples, dtype=np.complex64)
    raw = np.empty(x.size * 2, dtype=np.float32)
    raw[0::2] = x.real
    raw[1::2] = x.imag
    if fmt == 'cu8':
        return np.clip(np.rint(raw * 127.5 + 127.5), 0, 255).astype(np.uint8).tobytes()
    if fmt == 'cs16':
        return np.clip(np.rint(raw * 32768.0), -32768, 32767).astype('<i2').tobytes()
    if fmt == 'cf32':
        return raw.astype('<f4').tobytes()
    raise ValueError(f'unknown sample format {fmt!r}')


def read_chunks(stream, fmt, chunk_samples=262144):
    """Yield complex64 arrays of up to chunk_samples samples from a binary stream until it ends.

    A pipe may return a partial sample; the left-over bytes are kept for the next read, so no sample is ever split.
    """
    size = bytes_per_sample(fmt)
    want = chunk_samples * size
    carry = b''
    while True:
        data = stream.read(want - len(carry))
        if not data:
            break
        data = carry + data
        whole = len(data) - len(data) % size
        carry = data[whole:]
        if whole:
            yield from_bytes(data[:whole], fmt)


def read_file(path, fmt, chunk_samples=262144):
    """Yield complex64 chunks from a recording on disk."""
    with open(path, 'rb') as f:
        yield from read_chunks(f, fmt, chunk_samples)
