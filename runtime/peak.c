/* SPDX-License-Identifier: GPL-3.0-only */
#include "peak.h"

static int peak_index(const xne_point *points, unsigned count,
                     const uint32_t *later, unsigned n_later) {
    if (!points || count < 3 || count > 2049 || !later || n_later < 2)
        return -1;
    unsigned peak = 0;
    int tied = 0;
    for (unsigned i = 1; i < count; ++i) {
        if (points[i].position <= points[i-1].position || points[i].position > 2048)
            return -1;
        if (points[i].score > points[peak].score) {
            peak = i;
            tied = 0;
        } else if (points[i].score == points[peak].score) {
            tied = 1;
        }
    }
    if (tied || peak == 0 || peak == count-1) return -1;

    uint32_t low = points[count-1].score, high = low;
    for (unsigned i = 0; i < n_later; ++i) {
        if (later[i] < low) low = later[i];
        if (later[i] > high) high = later[i];
    }
    if (!low || high - low > high / 10) return -1;

    return (int)peak;
}

static uint16_t interpolate(const xne_point *p) {
    /* Interpolate the zero of the derivative between the two interval
       midpoints. Scale both slope magnitudes by the product of widths.
       Their sum is below 2^43 even with full-width contrast scores. */
    uint32_t x = p[-1].position, y = p->position, z = p[1].position;
    uint64_t a = (uint64_t)(p->score - p[-1].score) * (z-y);
    uint64_t b = (uint64_t)(p->score - p[1].score) * (y-x);
    uint64_t rem = (y+z)*a + (x+y)*b, den = 2*(a+b);

    /* The vertex is strictly inside (0,2048). Divide in eleven steps
       without a 64-bit runtime helper, then round half ties to even. */
    unsigned q = 0;
    for (uint64_t unit = den << 10; unit >= den; unit >>= 1) {
        q <<= 1;
        if (rem >= unit) {
            rem -= unit;
            ++q;
        }
    }
    if (2*rem > den || (2*rem == den && (q & 1))) ++q;
    return (uint16_t)q;
}

int xne_checked_peak(const xne_point *points, unsigned count,
                     const uint32_t *later, unsigned n_later, uint16_t *position) {
    if (!position) return -1;
    int peak = peak_index(points, count, later, n_later);
    if (peak < 0) return -1;
    *position = interpolate(points + peak);
    return 0;
}

/* Positive input. Normalize to [1,2) in Q31, then take one log2 bit
   per squaring, renormalizing whenever the square reaches two. */
static uint32_t log_q12(uint32_t x) {
    unsigned n = 31;
    while (x < 0x80000000u) { x <<= 1; --n; }
    for (unsigned i = 0; i < 12; ++i) {
        uint64_t square = (uint64_t)x*x;
        unsigned bit = (unsigned)(square >> 63);
        x = (uint32_t)(square >> (31 + bit));
        n = 2*n + bit;
    }
    return n;
}

int xne_gaussian_peak(const xne_point *points, unsigned count,
                      const uint32_t *later, unsigned n_later, uint16_t *position) {
    if (!position || count < 4 || count > 7) return -1;
    int peak = peak_index(points, count, later, n_later);
    if (peak < 0) return -1;
    xne_point logs[7];
    for (unsigned i = 0; i < count; ++i) {
        if (!points[i].score) return -1;
        logs[i].position = points[i].position;
        logs[i].score = log_q12(points[i].score);
    }
    for (unsigned i = 0; i < count; ++i)
        if (i != (unsigned)peak && logs[i].score >= logs[peak].score) return -1;

    uint16_t center = interpolate(logs + peak);
    /* For the simulated eight-pixel grating, log2(score) + k*d^2
       should be constant. k = pi^2/(2*1024^2*ln(2)) in Q30.
       Require all inferred amplitudes to agree within 10%. */
    uint32_t low = UINT32_MAX, high = 0;
    for (unsigned i = 0; i < count; ++i) {
        int d = logs[i].position - (int)center;
        uint32_t value = logs[i].score + (uint32_t)((7290ull*(d*d)) >> 18);
        if (value < low) low = value;
        if (value > high) high = value;
    }
    if (high - low > 622) return -1;
    *position = center;
    return 0;
}
