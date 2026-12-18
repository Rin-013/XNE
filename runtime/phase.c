/* SPDX-License-Identifier: GPL-3.0-only */
#include "phase.h"

enum { ONE = 100000000, PIXEL = 1 << 24 };

/* Keep the product of the normalized powers within uint64_t. */
static int normalize(uint64_t *p) {
    int shift = 0;
    while (*p > UINT32_MAX) { *p >>= 2; --shift; }
    while (*p < (1u << 30)) { *p <<= 2; ++shift; }
    return shift;
}

static uint64_t root(uint64_t x) {
    uint64_t r = 0;
    for (uint64_t bit = 1ull << 62; bit; bit >>= 2) {
        if (x >= r + bit) {
            x -= r + bit;
            r = (r >> 1) + bit;
        } else r >>= 1;
    }
    return r;
}

/* Signed fractional division without floating point or a runtime helper.
   The numerator magnitude is at most the denominator before rounding. */
static int32_t fraction(int64_t num, uint64_t den, unsigned bits) {
    uint64_t rem = num < 0 ? -num : num;
    int32_t q = 0;
    if (rem >= den) q = 1 << bits;
    else {
        for (unsigned i = 0; i < bits; ++i) {
            rem <<= 1;
            q <<= 1;
            if (rem >= den) { rem -= den; ++q; }
        }
        if (2*rem > den || (2*rem == den && (q & 1))) ++q;
    }
    return num < 0 ? -q : q;
}

static int32_t correlation(int64_t xy, uint64_t xx, uint64_t yy, uint64_t minimum) {
    if (!xx || !yy) return 0;
    int shift = normalize(&xx) + normalize(&yy);
    uint64_t den = root(xx*yy);
    if (shift < 0) den <<= -shift;
    else {
        xy *= (int64_t)1 << shift;
        minimum <<= shift;
    }
    /* Round to decimal units so inclusive 0.55, 0.35 and 0.12 gates
       can be represented exactly, including differences of scores. */
    int64_t q = fraction(xy, den < minimum ? minimum : den, 29);
    int32_t score = (((q < 0 ? -q : q)*ONE + (1ll << 28)) >> 29);
    return q < 0 ? -score : score;
}

/* Center each column by using R*sum(x*y)-sum(x)*sum(y) for R row groups.
   Stream rows so that no full image, heap or persistent state is needed.
   A group is bounded by 255*6*4, a column by 255*6*24. The centered
   power and absolute dot product each fit in 44*(255*6*24)^2 < 2^36. */
static int match(const uint8_t *pairs, unsigned n, unsigned group, unsigned weak,
                 int32_t *shift) {
    int32_t columns[2][60];
    int64_t xy[17], yy[17], xx = 0;
    unsigned rows = 24;
    if (group == 4) rows = 6;
    for (unsigned x = 0; x < 60; ++x) columns[0][x] = columns[1][x] = 0;
    for (unsigned k = 0; k < 17; ++k) xy[k] = yy[k] = 0;
    for (unsigned y = 0; y < 24; y += group) {
        int16_t line[2][60];
        for (unsigned v = 0; v < 2; ++v) {
            for (unsigned x = 0; x < 60; ++x) {
                const uint8_t *at = pairs + (v*48+y)*64 + x;
                int sum = 0;
                for (unsigned f = 0; f < n; ++f) {
                    const uint8_t *p = at + f*XNE_PAIR_BYTES;
                    for (unsigned j = 0; j < group*64; j += 64)
                        sum += p[j+4]-p[j];
                }
                columns[v][x] += sum;
                line[v][x] = (int16_t)sum;
            }
        }
        for (unsigned x = 0; x < 44; ++x) {
            int a = line[0][x+8];
            xx += a*a;
            for (unsigned k = 0; k < 17; ++k) {
                int b = line[1][x+k];
                xy[k] += a*b;
                yy[k] += b*b;
            }
        }
    }
    xx *= rows;
    for (unsigned x = 8; x < 52; ++x)
        xx -= columns[0][x]*columns[0][x];
    if (!xx) return -1;
    /* Equivalent to Python's max(1, sqrt(power)) after scaling the bins. */
    unsigned minimum = rows*(n*group)*(n*group);
    int32_t scores[17];
    int peak = 0;
    for (int k = 0; k < 17; ++k) {
        xy[k] *= rows;
        yy[k] *= rows;
        for (int x = 0; x < 44; ++x) {
            int b = columns[1][x+k];
            xy[k] -= columns[0][x+8]*b;
            yy[k] -= b*b;
        }
        scores[k] = correlation(xy[k], xx, yy[k], minimum);
        if (scores[k] > scores[peak]) peak = k;
    }
    int32_t best = scores[peak];
    if (peak == 0 || peak == 16 || best < (weak ? 35 : 55)*(ONE/100))
        return -1;
    for (int k = 0; k < 17; ++k)
        if ((k < peak-1 || k > peak+1) && best-scores[k] < 12*(ONE/100))
            return -1;
    int32_t left = scores[peak-1], right = scores[peak+1];
    if (best <= left || best <= right) return -1;
    *shift = (peak-8)*PIXEL + fraction(right-left, 2ll*best-left-right, 23);
    return 0;
}

int xne_phase(const uint8_t *pairs, unsigned bytes, unsigned pool, unsigned weak,
              int16_t *error) {
    if (!pairs || !error || pool > 1 || weak > pool) return -1;
    unsigned n;
    if (bytes == XNE_PAIR_BYTES) n = 1;
    else if (bytes == 2*XNE_PAIR_BYTES) n = 2;
    else if (bytes == 6*XNE_PAIR_BYTES) n = 6;
    else return -1;

    int32_t a, b;
    unsigned group = pool ? 4 : 1;
    if (match(pairs, n, group, weak, &a) ||
        match(pairs+24*64, n, group, weak, &b) ||
        a-b > PIXEL/2 || b-a > PIXEL/2) return -1;

    /* Mean Q24 shift divided by the virtual scale, with even half ties. */
    int32_t num = (a+b)*5;
    const int32_t den = 99*16384;
    int32_t mag = num < 0 ? -num : num;
    int32_t q = mag/den, rem = mag%den;
    if (2*rem > den || (2*rem == den && (q & 1))) ++q;
    *error = (int16_t)(num < 0 ? -q : q);
    return 0;
}
