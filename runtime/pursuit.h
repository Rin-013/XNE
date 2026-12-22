/* SPDX-License-Identifier: GPL-3.0-only */
#ifndef XNE_PURSUIT_H
#define XNE_PURSUIT_H
#include "phase.h"

enum { XNE_UNIT = 1 << 19, XNE_LIMIT = 2048 * XNE_UNIT };

typedef struct {
    xne_phase_tracker phase;
    uint32_t subject;
    unsigned pose, duration;
    int32_t position, target;
    int16_t check;
} xne_pursuit;

/* Centered gradient residual in virtual units. Returns zero on success. */
int xne_fine(const uint8_t *pair, unsigned bytes, int16_t *error);

/* Diagnostic only. Return 1 and write the signed gradient residual if
   both estimates are near center. Leave the output untouched otherwise.
   No motion, lock or timing claim. */
int xne_near_focus(const uint8_t *pair, unsigned bytes, int16_t *residual);

void xne_pursuit_init(xne_pursuit *t);

/* Simulation only. Same input contract as xne_phase_observe. Provide the
   settled position in Q19 virtual units. Returns the observation count
   and writes a signed Q19 proposal (zero means hold). On rejection,
   returns zero without writing delta. The caller owns exposure timing,
   deadlines, acceptance and fallback. For prediction across poses the
   controller assumes the pause profile and a short exposure whenever
   the long exposure would overlap settling. Count every period in
   frame, including periods with no delivered image. */
unsigned xne_pursue(xne_pursuit *t, uint32_t frame, uint32_t subject,
                    unsigned pose, int32_t position, unsigned duration,
                    const uint8_t *pair, unsigned bytes, int32_t *delta);
#endif
