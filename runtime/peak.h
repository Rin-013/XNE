/* SPDX-License-Identifier: GPL-3.0-only */
#ifndef XNE_PEAK_H
#define XNE_PEAK_H
#include <stdint.h>

typedef struct {
    uint16_t position;
    uint32_t score;
} xne_point;

/* Offline virtual scan, positions in [0,2048]. Caller pairs completed
   observations and supplies only consecutive later scores at the held
   endpoint. No timestamps or confidence inferred here. Return 0 on a
   unique bracketed peak and stable endpoint, -1 with output untouched
   otherwise. Double the result to obtain a normalized Q12 position. */
int xne_checked_peak(const xne_point *points, unsigned count,
                     const uint32_t *later, unsigned n_later, uint16_t *position);

/* Experimental, only for the eight-pixel Gaussian fixture. Requires
   4..7 positive samples, the same endpoint checks, a unique log peak
   and consistency with the calibrated response across the whole scan.
   Returns -1 without writing a position on disagreement. */
int xne_gaussian_peak(const xne_point *points, unsigned count,
                      const uint32_t *later, unsigned n_later, uint16_t *position);
#endif
