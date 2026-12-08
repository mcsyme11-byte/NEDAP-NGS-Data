# NEDAP Ground Station (NGS) · station/sstv/ngs_sstv/modes.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""The SSTV modes the ISS uses, with their timings from J.L. Barber, "Proposal for SSTV Mode Specifications"
(Dayton, 2000), read Dec 7, 2026.

Every mode starts with the VIS header: 1900 Hz for 300 ms, 1200 Hz for 10 ms, 1900 Hz for 300 ms, a 30 ms start bit
at 1200 Hz, seven data bits of 30 ms (1100 Hz = 1, 1300 Hz = 0) least significant bit first, an even-parity bit
(1300 Hz when the count of 1s is even), and a 30 ms stop bit at 1200 Hz. The picture starts straight after.

Picture tones: 1500 Hz is black (or 0), 2300 Hz is white (or 255): value = (frequency - 1500) / 3.1372549.
"""
from dataclasses import dataclass

SYNC_HZ = 1200.0
BLACK_HZ, WHITE_HZ = 1500.0, 2300.0
HZ_PER_STEP = 3.1372549            # (2300 - 1500) / 255
LEADER_HZ, BREAK_HZ = 1900.0, 1200.0
BIT1_HZ, BIT0_HZ = 1100.0, 1300.0
LEADER_MS, BREAK_MS, BIT_MS = 300.0, 10.0, 30.0


@dataclass(frozen=True)
class Mode:
    name: str
    vis: int
    width: int
    height: int
    period_ms: float                # one repeat of the sequence (PD: two picture lines; Robot 36: one line)
    sync_ms: float
    segments: tuple                 # (kind, ms, frequency for fixed tones or None for a scan), after the sync


# PD 120: per repeat, sync 20 ms, porch 2.08 ms, then Y (odd line), R-Y, B-Y (both averaged over the two lines),
# Y (even line), 121.6 ms each; 640 x 496, so 248 repeats (about 126.1 s).
PD120 = Mode('PD120', 95, 640, 496, 20.0 + 2.08 + 4 * 121.6, 20.0,
             (('porch', 2.08, BLACK_HZ), ('Y0', 121.6, None), ('RY', 121.6, None), ('BY', 121.6, None),
              ('Y1', 121.6, None)))

# Robot 36: per line, sync 9 ms, porch 3 ms (1500 Hz), Y 88 ms, a 4.5 ms separator (1500 Hz on even lines, which
# then carry R-Y; 2300 Hz on odd lines, which carry B-Y), porch 1.5 ms (1900 Hz), the colour difference 44 ms.
# 240 lines (about 36 s). Width: the paper gives none; 320 is what decoders use (to confirm).
ROBOT36 = Mode('Robot36', 8, 320, 240, 9.0 + 3.0 + 88.0 + 4.5 + 1.5 + 44.0, 9.0,
               (('porch', 3.0, BLACK_HZ), ('Y', 88.0, None), ('sep', 4.5, None), ('porch2', 1.5, 1900.0),
                ('C', 44.0, None)))

MODES = {m.vis: m for m in (PD120, ROBOT36)}


def offsets(mode):
    """Start (ms, from the start of the sync) and length of each segment of one repeat."""
    out = {}
    t = mode.sync_ms
    for kind, ms, _ in mode.segments:
        out[kind] = (t, ms)
        t += ms
    return out


def repeats(mode):
    return mode.height // 2 if mode is PD120 else mode.height


def to_rgb(y, ry, by):
    """Y, R-Y, B-Y (0..255, as sent) to R, G, B (0..255): Barber's conversion (ITU-R BT.601)."""
    import numpy as np
    y, ry, by = (np.asarray(v, dtype=np.float64) for v in (y, ry, by))
    r = 0.003906 * (298.082 * (y - 16.0) + 408.583 * (ry - 128.0))
    g = 0.003906 * (298.082 * (y - 16.0) - 100.291 * (by - 128.0) - 208.12 * (ry - 128.0))
    b = 0.003906 * (298.082 * (y - 16.0) + 516.411 * (by - 128.0))
    return [np.clip(np.rint(c), 0, 255).astype(np.uint8) for c in (r, g, b)]


def from_rgb(r, g, b):
    """R, G, B (0..255) to Y, R-Y, B-Y (0..255): Barber's conversion."""
    import numpy as np
    r, g, b = (np.asarray(v, dtype=np.float64) for v in (r, g, b))
    y = 16.0 + 0.003906 * (65.738 * r + 129.057 * g + 25.064 * b)
    ry = 128.0 + 0.003906 * (112.439 * r - 94.154 * g - 18.285 * b)
    by = 128.0 + 0.003906 * (-37.945 * r - 74.494 * g + 112.439 * b)
    return y, ry, by
