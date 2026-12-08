# NEDAP Ground Station (NGS) · station/adsb/ngs_adsb/sim.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Our own Mode S transmitter, for testing (test level 2 in station/RESEARCH.md): it builds messages from known
values and turns them into the radio samples an RTL-SDR would give, with noise, so the demodulator's answers can be
checked against the truth.

The signal (Mode S, 1090 MHz): pulse-position modulation at 1 Mbit/s. A message starts with an 8 µs preamble of four
0.5 µs pulses (at 0, 1, 3.5 and 4.5 µs); each data bit is 1 µs long, with its pulse in the first half for a 1 and
the second half for a 0.
"""
import math

import numpy as np

from . import modes

OVERSAMPLE = 20                          # pulses are drawn at 20 x the sample rate, then averaged per sample


# --- message fields (the reverse of modes.py) -------------------------------------------------------------------

def identification(callsign, category=0, tc=4):
    text = callsign.upper().ljust(8)[:8]
    me = (tc << 51) | (category << 48)
    for k, ch in enumerate(text):
        me |= modes.CHARSET.index(ch) << (42 - 6 * k)
    return me


def encode_altitude_12(alt_ft):
    """25-ft steps (Q bit set), the form modern transponders use."""
    n = int(round((alt_ft + 1000) / 25.0))
    if not 0 <= n < 2048:
        raise ValueError('altitude out of range')
    return ((n & 0x7F0) << 1) | 0x010 | (n & 0x00F)


def cpr_encode(lat, lon, odd):
    """The 17-bit CPR latitude and longitude of a position, for an even (odd=0) or odd (odd=1) message."""
    d_lat = 360.0 / (4 * modes.NZ - odd)
    yz = math.floor(131072 * (lat % d_lat) / d_lat + 0.5)
    r_lat = d_lat * (yz / 131072.0 + math.floor(lat / d_lat))
    n = modes.nl(r_lat) - odd
    d_lon = 360.0 / n if n > 0 else 360.0
    xz = math.floor(131072 * (lon % d_lon) / d_lon + 0.5)
    return yz % 131072, xz % 131072


def airborne_position(alt_ft, lat, lon, odd, tc=11):
    yz, xz = cpr_encode(lat, lon, odd)
    return (tc << 51) | (encode_altitude_12(alt_ft) << 36) | (odd << 34) | (yz << 17) | xz


def airborne_velocity(ground_speed, track, vertical_rate):
    """Subtype 1 (subsonic ground speed)."""
    vx = ground_speed * math.sin(math.radians(track))
    vy = ground_speed * math.cos(math.radians(track))
    vew, vns = int(round(abs(vx))) + 1, int(round(abs(vy))) + 1
    vr = int(round(abs(vertical_rate) / 64.0)) + 1
    me = (19 << 51) | (1 << 48)
    me |= (int(vx < 0) << 42) | (vew << 32) | (int(vy < 0) << 31) | (vns << 21)
    me |= (int(vertical_rate < 0) << 19) | (vr << 10)
    return me


def extended_squitter(icao, me, df=17, ca=5):
    """A complete DF 17 message: 14 bytes with its parity."""
    data = bytes([(df << 3) | ca]) + icao.to_bytes(3, 'big') + me.to_bytes(7, 'big')
    return modes.with_parity(data)


# --- the radio signal -------------------------------------------------------------------------------------------

def _envelope(msg, fs):
    """The pulse envelope of one message at OVERSAMPLE x fs (amplitude 0 or 1), starting with the preamble."""
    fine = fs * OVERSAMPLE / 1e6                     # fine samples per microsecond
    nbits = len(msg) * 8
    env = np.zeros(int(math.ceil((8 + nbits) * fine)) + 1, dtype=np.float32)

    def pulse(t_us):
        a, b = int(round(t_us * fine)), int(round((t_us + 0.5) * fine))
        env[a:b] = 1.0
    for t in (0.0, 1.0, 3.5, 4.5):
        pulse(t)
    for i in range(nbits):
        bit = (msg[i // 8] >> (7 - i % 8)) & 1
        pulse(8.0 + i + (0.0 if bit else 0.5))
    return env


def signal(messages, fs, duration_s, noise=0.05, rng=None, freq_offset_hz=0.0):
    """Complex samples at fs holding the given messages.

    messages: iterable of (start time in seconds, message bytes, amplitude 0..1). Each starts at a random carrier
    phase; freq_offset_hz shifts the carrier (a tuning error), which an amplitude detector must not mind.
    noise: the standard deviation of the complex Gaussian noise (per component); 0 for none.
    """
    rng = rng or np.random.default_rng(0)
    n = int(round(duration_s * fs))
    fine = np.zeros(n * OVERSAMPLE + 1, dtype=np.complex64)
    for t0, msg, amp in messages:
        env = _envelope(msg, fs)
        start = int(round(t0 * fs * OVERSAMPLE))
        stop = min(start + env.size, fine.size)
        if start >= fine.size:
            continue
        k = np.arange(start, stop)
        phase = rng.uniform(0, 2 * math.pi) + 2 * math.pi * freq_offset_hz * k / (fs * OVERSAMPLE)
        fine[start:stop] += amp * env[:stop - start] * np.exp(1j * phase).astype(np.complex64)
    x = fine[:n * OVERSAMPLE].reshape(n, OVERSAMPLE).mean(axis=1)   # what one sample of the radio sees
    if noise:
        x = x + (rng.normal(0, noise, n) + 1j * rng.normal(0, noise, n)).astype(np.complex64)
    return x.astype(np.complex64)


def all_call_reply(icao, ca=5):
    """DF 11: the reply (or acquisition squitter) that names the aircraft; its parity is the plain checksum."""
    return modes.with_parity(bytes([(11 << 3) | ca]) + icao.to_bytes(3, 'big'))


def altitude_reply(icao, ac13=0x0C38, fs=0, dr=0, um=0):
    """DF 4: DF(5) FS(3) DR(5) UM(6) AC(13), then the parity, which is the checksum XOR the address (the address
    is not sent openly)."""
    body = (dr << 19) | (um << 13) | (ac13 & 0x1FFF)
    data = bytes([(4 << 3) | fs]) + body.to_bytes(3, 'big')
    return data + (modes.crc(data) ^ icao).to_bytes(3, 'big')
