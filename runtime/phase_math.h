/* SPDX-License-Identifier: GPL-3.0-only */
#ifndef XNE_PHASE_MATH_H
#define XNE_PHASE_MATH_H
#include <stdint.h>

static inline uint64_t root(uint64_t x) {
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
static inline int32_t fraction(int64_t num, uint64_t den, unsigned bits) {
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

#endif
