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
   Combining pairs requires horizontal detail in each half of both
   pupils on every input. The caller must check freshness, identity
   and any temporal gates. */
int xne_phase(const uint8_t *pairs, unsigned bytes, unsigned pool, unsigned weak,
              int16_t *error);

/* Latest signal vs five older pairs at one exposure and position.
   Returns 1 only with support in both halves. No timing checks here. */
int xne_phase_live(const uint8_t *pair, unsigned bytes,
                   const uint8_t *history, unsigned history_bytes);

/* One owner per stream. Initialize on session start and before frame
   numbers wrap. The five saved pairs are private copies of rejections. */
typedef struct {
    uint32_t last_frame, subject;
    unsigned pose, duration, count, next;
    uint8_t old[5*XNE_PAIR_BYTES];
} xne_phase_tracker;

void xne_phase_init(xne_phase_tracker *t);

/* Observe one settled synthetic frame. Use nonzero frame,
   subject and pose IDs. Advance the pose ID after every move, including
   a return to the same position. Duration is 1 or 4 eighths of a period.
   Returns the number of pairs used (1, 2 or 6), or 0 without writing
   error. Never use combined readings for a velocity forecast. The caller
   supplies subject identity and enforces the deadline for each result. */
unsigned xne_phase_observe(xne_phase_tracker *t, uint32_t frame, uint32_t subject,
                           unsigned pose, unsigned duration,
                           const uint8_t *pair, unsigned bytes, int16_t *error);
#endif
