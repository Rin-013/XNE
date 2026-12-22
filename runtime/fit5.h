/* SPDX-License-Identifier: GPL-3.0-only */
#ifndef XNE_FIT5_H
#define XNE_FIT5_H
#include <stdint.h>

/* Observation-only forecast for the virtual chart. Five consecutive capture
   slots, oldest first, in [0,2048]. Use -1 for padding or missing transport.
   Clear history on invalid input. The newest slot must be present. Period
   and horizon use the same ticks, measured from capture, not delivery.
   Returns 0 on success. Output is a virtual position, not a motor command. */
int xne_fit5(const int16_t slots[5], uint32_t period, uint32_t horizon,
             uint16_t *position);
/* Same contract. Limit unsupported projections, optionally only when
   a missing transmission separates observations in the five slots. */
int xne_fit5_bounded(const int16_t slots[5], uint32_t period, uint32_t horizon,
                     int gaps_only, uint16_t *position);
/* Refit from an observed turn. A set bit vetoes the refit for that
   reading (bit zero = newest). Zero disables the quality veto. */
int xne_fit5_turn(const int16_t slots[5], uint32_t period, uint32_t horizon,
                  uint8_t clipped, uint16_t *position);
#endif
