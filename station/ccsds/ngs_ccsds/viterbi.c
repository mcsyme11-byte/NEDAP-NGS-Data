/* NEDAP Ground Station (NGS) · station/ccsds/ngs_ccsds/viterbi.c · © 2026 Malcolm Syme · mcsyme11@gmail.com
 *
 * The soft-decision Viterbi decoder of coding.py (constraint length 7, rate 1/2), in C for speed: the same states,
 * the same branch metrics (sum of symbol x expected sign), the same choice on a tie (the first way in), the same
 * normalising after every step and the same traceback, so it gives the same bits as the Python one (tested).
 * Built by cviterbi.py with the system's C compiler; loaded with ctypes.
 */
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    double metric[64];
    double sign[64][2][2];      /* expected sign of each code symbol, for each new state and way in */
    uint64_t *hist;             /* one bit per state per step: the way into it (0 or 1) */
    long n, cap;
} vit_t;

void *vit_new(const double *sign) {
    vit_t *v = calloc(1, sizeof(vit_t));
    if (!v) return NULL;
    memcpy(v->sign, sign, sizeof(v->sign));
    v->cap = 4096;
    v->hist = malloc(v->cap * sizeof(uint64_t));
    if (!v->hist) { free(v); return NULL; }
    return v;
}

void vit_free(void *p) {
    vit_t *v = p;
    if (v) { free(v->hist); free(v); }
}

/* Runs n steps (2 n soft symbols), then decides every step but the newest `keep`, writing one bit per decided step
 * to out (which must hold v->n + n bytes). Returns how many bits were written, or -1 if memory ran out. */
long vit_step(void *p, const double *sym, long n, long keep, uint8_t *out) {
    vit_t *v = p;
    if (v->n + n > v->cap) {
        long cap = v->cap;
        while (cap < v->n + n) cap *= 2;
        uint64_t *h = realloc(v->hist, cap * sizeof(uint64_t));
        if (!h) return -1;
        v->hist = h;
        v->cap = cap;
    }
    double next[64];
    for (long k = 0; k < n; k++) {
        double s0 = sym[2 * k], s1 = sym[2 * k + 1];
        uint64_t ways = 0;
        double top = -1e308;
        for (int t = 0; t < 64; t++) {
            int p0 = (t << 1) & 63;
            double c0 = v->metric[p0] + (v->sign[t][0][0] * s0 + v->sign[t][0][1] * s1);
            double c1 = v->metric[p0 | 1] + (v->sign[t][1][0] * s0 + v->sign[t][1][1] * s1);
            uint64_t w = c1 > c0;                       /* branch-free: the same choice, ties to the first way */
            double m = w ? c1 : c0;
            ways |= w << t;
            next[t] = m;
            top = m > top ? m : top;
        }
        for (int t = 0; t < 64; t++) v->metric[t] = next[t] - top;
        v->hist[v->n++] = ways;
    }
    long n_out = v->n - keep;
    if (n_out <= 0) return 0;
    int s = 0;
    for (int t = 1; t < 64; t++) if (v->metric[t] > v->metric[s]) s = t;     /* the first best, as numpy.argmax */
    for (long k = v->n - 1; k >= 0; k--) {
        if (k < n_out) out[k] = (uint8_t)(s >> 5);
        int way = (int)((v->hist[k] >> s) & 1);
        s = ((s << 1) & 63) | way;
    }
    memmove(v->hist, v->hist + n_out, (v->n - n_out) * sizeof(uint64_t));
    v->n -= n_out;
    return n_out;
}
