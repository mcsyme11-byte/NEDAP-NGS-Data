# NEDAP Ground Station (NGS) · station/sstv/ngs_sstv/sim.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""Our own SSTV transmitter, for tests (test level 2 in station/RESEARCH.md): a picture as SSTV audio, exactly as
modes.py specifies, with the faults real reception has: noise, and a transmitter whose clock runs fast or slow
(which slants the picture)."""
import numpy as np

from . import modes as M


def _tones(seq, fs, clock_error_ppm=0.0, phase=0.0):
    """Continuous-phase audio from (frequency array, duration ms) pieces. A frequency array is spread evenly over
    its duration (a scan); a single value is a steady tone."""
    k = 1.0 + clock_error_ppm * 1e-6                      # the transmitter's own clock
    freqs = []
    t_end = 0.0
    n_done = 0
    for f, ms in seq:
        t_end += ms * k / 1000.0
        n = int(round(t_end * fs)) - n_done
        n_done += n
        f = np.atleast_1d(np.asarray(f, dtype=np.float64))
        if f.size == 1:
            freqs.append(np.full(n, f[0]))
        else:
            freqs.append(f[np.minimum((np.arange(n) * f.size / max(n, 1)).astype(np.int64), f.size - 1)])
    fr = np.concatenate(freqs)
    return np.sin(phase + 2 * np.pi * np.cumsum(fr) / fs).astype(np.float32)


def vis_header(code):
    bits = [(code >> i) & 1 for i in range(7)]
    parity = sum(bits) % 2                                 # even parity: the bit makes the count of 1s even
    seq = [(M.LEADER_HZ, M.LEADER_MS), (M.BREAK_HZ, M.BREAK_MS), (M.LEADER_HZ, M.LEADER_MS),
           (M.SYNC_HZ, M.BIT_MS)]
    seq += [(M.BIT1_HZ if b else M.BIT0_HZ, M.BIT_MS) for b in bits]
    seq += [(M.BIT1_HZ if parity else M.BIT0_HZ, M.BIT_MS), (M.SYNC_HZ, M.BIT_MS)]
    return seq


def _hz(values):
    return M.BLACK_HZ + np.asarray(values, dtype=np.float64) * M.HZ_PER_STEP


def picture(rgb, mode):
    """The (frequency, ms) pieces of a picture (rgb: height x width x 3, uint8) in the given mode."""
    img = np.asarray(rgb, dtype=np.float64)
    if img.shape[:2] != (mode.height, mode.width):
        raise ValueError(f'{mode.name} pictures are {mode.width} x {mode.height}')
    y, ry, by = M.from_rgb(img[..., 0], img[..., 1], img[..., 2])
    seq = []
    if mode is M.PD120:
        for k in range(M.repeats(mode)):
            a, b = 2 * k, 2 * k + 1
            cr = (ry[a] + ry[b]) / 2                       # averaged over the two lines
            cb = (by[a] + by[b]) / 2
            seq += [(M.SYNC_HZ, mode.sync_ms), (M.BLACK_HZ, 2.08), (_hz(y[a]), 121.6), (_hz(cr), 121.6),
                    (_hz(cb), 121.6), (_hz(y[b]), 121.6)]
    elif mode is M.ROBOT36:
        for line in range(mode.height):
            even = line % 2 == 0
            pair = slice(line - line % 2, line - line % 2 + 2)
            c = (ry if even else by)[pair].mean(axis=0)    # R-Y on even lines, B-Y on odd, averaged over two
            seq += [(M.SYNC_HZ, 9.0), (M.BLACK_HZ, 3.0), (_hz(y[line]), 88.0),
                    (M.BLACK_HZ if even else M.WHITE_HZ, 4.5), (1900.0, 1.5), (_hz(c), 44.0)]
    return seq


def transmission(rgb, mode, fs, clock_error_ppm=0.0, noise=0.0, lead_s=0.5, tail_s=0.5, rng=None):
    """Audio: silence (or noise), the VIS header and the picture, silence."""
    rng = rng or np.random.default_rng(0)
    body = _tones(vis_header(mode.vis) + picture(rgb, mode), fs, clock_error_ppm, rng.uniform(0, 2 * np.pi))
    a = np.concatenate([np.zeros(int(lead_s * fs), np.float32), body, np.zeros(int(tail_s * fs), np.float32)])
    if noise:
        a = a + rng.normal(0, noise, a.size).astype(np.float32)
    return a


def test_picture(mode, seed=0):
    """A picture with colour bars, a gradient and fine detail, for testing."""
    h, w = mode.height, mode.width
    img = np.zeros((h, w, 3), dtype=np.uint8)
    bars = [(255, 255, 255), (255, 255, 0), (0, 255, 255), (0, 255, 0), (255, 0, 255), (255, 0, 0), (0, 0, 255),
            (0, 0, 0)]
    for i, c in enumerate(bars):
        img[: h // 2, i * w // 8:(i + 1) * w // 8] = c
    ramp = np.linspace(0, 255, w).astype(np.uint8)
    img[h // 2: 3 * h // 4] = ramp[None, :, None]
    rng = np.random.default_rng(seed)
    img[3 * h // 4:] = rng.integers(0, 256, (h - 3 * h // 4, w // 8, 3), dtype=np.uint8).repeat(8, axis=1)[:, :w]
    return img
