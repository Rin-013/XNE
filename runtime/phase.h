/* SPDX-License-Identifier: GPL-3.0-only */
#ifndef XNE_PHASE_H
#define XNE_PHASE_H
#include <stdint.h>

enum { XNE_PAIR_BYTES = 2*48*64 };

/* Observation only. Each synthetic pair is a contiguous left then right
   48 x 64 byte plane. Supply 1, 2 or 6 pairs at one settled position.
   pool averages groups of four rows. weak selects the experimental
   lower peak threshold for pooled data. Returns 0 and writes a signed
   virtual error (99/10240 pixels per unit), or returns -1 on rejection
   without touching the output.
   The caller must check freshness, identity and any temporal gates. */
int xne_phase(const uint8_t *pairs, unsigned bytes, unsigned pool, unsigned weak,
              int16_t *error);
#endif
