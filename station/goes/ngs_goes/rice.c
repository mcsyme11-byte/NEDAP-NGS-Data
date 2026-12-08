/* NEDAP Ground Station (NGS) · station/goes/ngs_goes/rice.c · © 2026 Malcolm Syme · mcsyme11@gmail.com
 *
 * Rice decompression of one scan line (CCSDS 121.0-B-3), the same steps as rice.py's decode_line, which documents
 * the format. Written for the project from the standard; checked against rice.py and against libaec in the tests.
 *
 * rice_line(in, inlen, n, columns, block, options, out) -> columns written, or a negative error:
 *   -1 the coded line ends too early, -2 a run of zero blocks goes past the line,
 *   -3 a prediction error leads outside the sample range, -4 bad parameters.
 */
#include <stdint.h>
#include <stdlib.h>

#define NN 32
#define SEGMENT 64

typedef struct {
    const uint8_t *p;
    long nbits, pos;
} bits_t;

static int take(bits_t *b, int k, uint32_t *v) {
    uint32_t x = 0;
    if (b->pos + k > b->nbits) return -1;
    for (int i = 0; i < k; i++, b->pos++)
        x = (x << 1) | ((b->p[b->pos >> 3] >> (7 - (b->pos & 7))) & 1);
    *v = x;
    return 0;
}

static int fs(bits_t *b, uint32_t *v) {
    uint32_t z = 0;
    for (;;) {
        if (b->pos >= b->nbits) return -1;
        /* whole zero bytes at once */
        if ((b->pos & 7) == 0 && b->pos + 8 <= b->nbits && b->p[b->pos >> 3] == 0) {
            b->pos += 8;
            z += 8;
            continue;
        }
        int bit = (b->p[b->pos >> 3] >> (7 - (b->pos & 7))) & 1;
        b->pos++;
        if (bit) break;
        z++;
    }
    *v = z;
    return 0;
}

long rice_line(const uint8_t *in, long inlen, int n, long columns, int block, int options, uint32_t *out) {
    if (n < 1 || n > 16 || columns < 1 || !(block == 8 || block == 16 || block == 32 || block == 64)) return -4;
    int nn = (options & NN) != 0;
    int idl = n <= 8 ? 3 : 4;                                   /* n is 1 to 16 */
    uint32_t allones = (1u << idl) - 1, kmax = (1u << idl) - 3;
    long blocks = (columns + block - 1) / block, total = blocks * block;
    uint32_t *v = malloc(sizeof(uint32_t) * (size_t)total);
    if (!v) return -4;
    bits_t b = {in, inlen * 8, 0};
    long at = 0, bl = 0;
    uint32_t op, x, m;
    int err = 0;

#define TAKE(k, dst) do { if (take(&b, (k), &(dst))) { err = -1; goto done; } } while (0)
#define FS(dst) do { if (fs(&b, &(dst))) { err = -1; goto done; } } while (0)

    while (bl < blocks) {
        int ref = nn && bl == 0;
        TAKE(idl, op);
        if (op == 0) {
            uint32_t second;
            TAKE(1, second);
            if (ref) { TAKE(n, x); v[at++] = x; }
            if (second == 0) {                                  /* zero blocks */
                long run;
                FS(m);
                if (m < 4) run = m + 1;
                else if (m == 4) {                              /* ROS */
                    long rest = blocks - bl, seg = SEGMENT - bl % SEGMENT;
                    run = rest < seg ? rest : seg;
                } else run = m;
                if (bl + run > blocks) { err = -2; goto done; }
                long end = (bl + run) * block;
                while (at < end) v[at++] = 0;
                bl += run;
                continue;
            }
            for (int i = ref; i < block;) {                     /* second extension */
                FS(m);
                uint32_t s = 0;
                while ((uint64_t)(s + 1) * (s + 2) / 2 <= m) s++;
                uint32_t bb = m - s * (s + 1) / 2;
                if ((i & 1) == 0) { v[at++] = s - bb; i++; }
                v[at++] = bb;
                i++;
            }
        } else if (op == allones) {                             /* no compression */
            if (ref) { TAKE(n, x); v[at++] = x; }
            for (int i = ref; i < block; i++) { TAKE(n, x); v[at++] = x; }
        } else {                                                /* split, k = op - 1 */
            uint32_t k = op - 1;
            if (k > kmax) { err = -4; goto done; }
            if (ref) { TAKE(n, x); v[at++] = x; }
            long start = at;
            for (int i = ref; i < block; i++) { FS(m); v[at++] = m << k; }
            if (k) for (long i = start; i < at; i++) { TAKE((int)k, x); v[i] |= x; }
        }
        bl++;
    }

    if (nn) {                                                   /* undo the unit-delay predictor */
        uint64_t xmax = (1ull << n) - 1;
        int64_t prev = v[0];
        out[0] = v[0];
        for (long i = 1; i < columns; i++) {
            int64_t d = v[i], theta = prev < (int64_t)xmax - prev ? prev : (int64_t)xmax - prev, y;
            if (d <= 2 * theta) y = prev + ((d & 1) ? -((d + 1) >> 1) : (d >> 1));
            else if (theta == prev) y = prev + d - theta;
            else y = prev - (d - theta);
            if (y < 0 || y > (int64_t)xmax) { err = -3; goto done; }
            out[i] = (uint32_t)y;
            prev = y;
        }
    } else {
        uint64_t xmax = (1ull << n) - 1;
        for (long i = 0; i < columns; i++) {
            if (v[i] > xmax) { err = -3; goto done; }
            out[i] = v[i];
        }
    }

done:
    free(v);
    return err ? err : columns;
}
