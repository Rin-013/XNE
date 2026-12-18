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
static int match(const uint8_t *const views[], unsigned base, unsigned n,
                 unsigned group, unsigned weak, int32_t *shift) {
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
                unsigned at = base + (v*48+y)*64 + x;
                int sum = 0;
                for (unsigned f = 0; f < n; ++f) {
                    const uint8_t *p = views[f] + at;
                    for (unsigned j = 0; j < group*64; j += 64)
                        sum += p[j+4]-p[j];
                }
                columns[v][x] += sum;
                line[v][x] = (int16_t)sum;
            }
        }
        for (unsigned x = 8; x < 52; ++x)
            xx += line[0][x]*line[0][x];
        /* Each row fits in signed 32 bits (44*6120^2). Accumulate
           locally so we only update the wide totals once per lag. */
        for (unsigned k = 0; k < 17; ++k) {
            int32_t dot = 0, power = 0;
            for (unsigned x = 0; x < 44; ++x) {
                int b = line[1][x+k];
                dot += line[0][x+8]*b;
                power += b*b;
            }
            xy[k] += dot;
            yy[k] += power;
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

static int estimate(const uint8_t *const views[], unsigned n, unsigned pool,
                    unsigned weak, int16_t *error) {
    int32_t a, b;
    unsigned group = pool ? 4 : 1;
    if (match(views, 0, n, group, weak, &a) ||
        match(views, 24*64, n, group, weak, &b) ||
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

int xne_phase(const uint8_t *pairs, unsigned bytes, unsigned pool, unsigned weak,
              int16_t *error) {
    if (!pairs || !error || pool > 1 || weak > pool) return -1;
    unsigned n;
    if (bytes == XNE_PAIR_BYTES) n = 1;
    else if (bytes == 2*XNE_PAIR_BYTES) n = 2;
    else if (bytes == 6*XNE_PAIR_BYTES) n = 6;
    else return -1;

    const uint8_t *views[6];
    for (unsigned i = 0; i < n; ++i) views[i] = pairs + i*XNE_PAIR_BYTES;
    return estimate(views, n, pool, weak, error);
}

/* Signed left-minus-right differences in one half, working one column
   at a time. Smooth only the old views with [1,2,1] in both axes.
   Center before trimming the outer row of each half. */
static int32_t agreement(const uint8_t *pair, const uint8_t *old) {
    int16_t sums[3][24], column[3];
    int64_t xx = 0, yy = 0, xy = 0;
    const unsigned plane = XNE_PAIR_BYTES/2;
    unsigned l = 1, m = 2, r = 0;
    for (unsigned x = 0; x < 64; ++x) {
        int total = 0;
        for (unsigned y = 0; y < 24; ++y) {
            int sum = 0;
            for (unsigned f = 0; f < 5; ++f) {
                unsigned i = f*XNE_PAIR_BYTES + y*64 + x;
                sum += old[i] - old[i+plane];
            }
            sums[r][y] = (int16_t)sum;
            total += sum;
        }
        column[r] = (int16_t)total; /* at most 5*24*255 */
        if (x >= 2) {
            int16_t h[24], live[24];
            int mean = 0;
            for (unsigned y = 0; y < 24; ++y) {
                unsigned i = y*64 + x-1;
                live[y] = pair[i] - pair[i+plane];
                mean += live[y];
                h[y] = sums[l][y] + 2*sums[m][y] + sums[r][y];
            }
            int offset = 4*(column[l] + 2*column[m] + column[r]);
            for (unsigned y = 1; y < 23; ++y) {
                /* Bounds are 11730 and 938400. Widen before multiplying. */
                int a = 24*live[y] - mean;
                int b = 24*(h[y-1] + 2*h[y] + h[y+1]) - offset;
                xx += a*a;
                yy += (int64_t)b*b;
                xy += (int64_t)a*b;
            }
        }
        unsigned next = l;
        l = m;
        m = r;
        r = next;
    }
    /* Live scale 24, prior scale 24*5*16. Require positive support. */
    return xy > 0 ? correlation(xy, xx, yy, 24*24*5*16) : 0;
}

int xne_phase_live(const uint8_t *pair, unsigned bytes,
                   const uint8_t *history, unsigned history_bytes) {
    if (!pair || !history || bytes != XNE_PAIR_BYTES ||
        history_bytes != 5*XNE_PAIR_BYTES) return 0;
    int32_t top = agreement(pair, history);
    if (!top) return 0;
    int32_t bottom = agreement(pair+24*64, history+24*64);
    return bottom > 0 && top+bottom > ONE/5;
}

void xne_phase_init(xne_phase_tracker *t) {
    t->last_frame = t->subject = 0;
    t->pose = t->duration = t->count = t->next = 0;
}

unsigned xne_phase_observe(xne_phase_tracker *t, uint32_t frame, uint32_t subject,
                           unsigned pose, unsigned duration,
                           const uint8_t *pair, unsigned bytes, int16_t *error) {
    if (!t) return 0;
    uint32_t last = t->last_frame;
    if (frame > last) t->last_frame = frame;
    if (frame <= last || !subject || !pose ||
        (duration != 1 && duration != 4) || !pair || bytes != XNE_PAIR_BYTES || !error) {
        t->count = 0;
        return 0;
    }
    const uint8_t *views[6];
    views[0] = pair;
    if (!estimate(views, 1, 0, 0, error) || !estimate(views, 1, 1, 0, error)) {
        t->count = 0;
        return 1;
    }
    if (frame-last != 1 || subject != t->subject || pose != t->pose)
        t->count = 0;

    int16_t combined;
    unsigned used = 0;
    if (t->count) {
        /* Like the host control, the strict two-frame check may span
           the transition from a short to a long settled exposure. */
        views[1] = t->old + (t->next ? t->next-1 : 4)*XNE_PAIR_BYTES;
        if (!estimate(views, 2, 1, 0, &combined)) used = 2;
    }
    if (duration != t->duration) t->count = 0;
    if (!used && t->count == 5 && xne_phase_live(pair, bytes, t->old, sizeof(t->old))) {
        for (unsigned i = 0; i < 5; ++i) views[i+1] = t->old + i*XNE_PAIR_BYTES;
        if (!estimate(views, 6, 1, 1, &combined)) used = 6;
    }
    if (used) {
        t->count = 0;
        if (combined < -64 || combined > 64) {
            *error = combined;
            return used;
        }
    }
    t->subject = subject;
    t->pose = pose;
    t->duration = duration;
    uint8_t *dest = t->old + t->next*XNE_PAIR_BYTES;
    for (unsigned i = 0; i < XNE_PAIR_BYTES; ++i) dest[i] = pair[i];
    if (t->count < 5) ++t->count;
    if (++t->next == 5) t->next = 0;
    return 0;
}
