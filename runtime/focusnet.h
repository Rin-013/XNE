/* SPDX-License-Identifier: GPL-3.0-only */
#ifndef XNE_FOCUSNET_H
#define XNE_FOCUSNET_H
#include <stdint.h>

/* Weight scale = 2^-shift, activations and biases = Q12.
   Layout: output-major row order. No heap, I/O or device access. */
typedef struct {
    int8_t w0[16*4], w1[16*16], w2[16];
    int32_t b0[16], b1[16], b2[1];
    uint8_t shift[3];
} xne_focusnet;

/* Returns 0 on success, -1 for null pointers or invalid shifts.
   Output is a normalized prediction in [0,4096]. */
int xne_predict(const xne_focusnet *model, const int16_t input[4], uint16_t *output);

/* Experimental simulator policy. Q12 inputs are current position, the two
   most recent increments (newest first), and forecast periods / 10.
   Requires fresh, consecutive measurements. Does not check timestamps.
   Returns -1 on invalid input, leaving output unchanged. */
int xne_predict_motion(const xne_focusnet *model, const int16_t input[4], uint16_t *output);
#endif
