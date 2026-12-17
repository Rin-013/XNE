/* SPDX-License-Identifier: GPL-3.0-only */
#include "peak.h"

int xne_checked_peak(const xne_point *points, unsigned count,
                     const uint32_t *later, unsigned n_later, uint16_t *position) {
    if (!points || count < 3 || count > 2049 || !later || n_later < 2 || !position)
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

    /* Interpolate the zero of the derivative between the two interval
       midpoints. Scale both slope magnitudes by the product of widths.
       Their sum is below 2^43 even with full-width contrast scores. */
    const xne_point *p = points + peak;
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
    *position = (uint16_t)q;
    return 0;
}
