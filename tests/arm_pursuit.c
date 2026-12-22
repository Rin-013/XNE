/* SPDX-License-Identifier: GPL-3.0-only */
#include "pursuit.h"
#include "stream.h"

/* One impulse per pupil in each half. Split the second pupil's pulse
   between neighboring columns for the subpixel tests. */
static void pulse(uint8_t *pair, int lag, int part, int sign) {
    for (unsigned i = 0; i < XNE_PAIR_BYTES; ++i) pair[i] = 0;
    for (int row = 5; row < 48; row += 24) {
        int x = row*64 + 24, other = x + XNE_PAIR_BYTES/2 + sign*lag;
        pair[x] = 160;
        pair[other] = (uint8_t)(160-part);
        pair[other+sign] = (uint8_t)part;
    }
}

int xne_test_pursuit(void) {
    xne_pursuit t;
    int32_t delta;
    int16_t fine;
    uint8_t pair[XNE_PAIR_BYTES];
    const unsigned n = sizeof(pair);
    const int pos = 1024*XNE_UNIT;
    pulse(pair, 0, 0, 1);
    if (!xne_near_focus(pair, n, &fine) || fine != 0 || xne_near_focus(pair, n, 0) ||
        xne_near_focus(0, n, &fine) || xne_near_focus(pair, n-1, &fine)) return 16;
    for (unsigned i = 0; i < n; ++i) pair[i] = 128;
    if (xne_near_focus(pair, n, &fine) || fine != 0) return 17;
    for (int sign = -1; sign <= 1; sign += 2) {
        xne_pursuit_init(&t);
        pulse(pair, 0, 48, sign);
        fine = INT16_MIN;
        if (xne_near_focus(pair, n, &fine) || fine != INT16_MIN) return 18;
        if (xne_fine(pair, n, &fine) || fine != sign*42 ||
            xne_pursue(&t, 1, 1, 1, pos, 4, pair, n, &delta) != 1 || delta) return 1;
        if (xne_pursue(&t, 2, 1, 1, pos, 4, pair, n, &delta) != 1 ||
            delta != sign*42*XNE_UNIT) return 2;
        /* Confirmation cannot survive missing data or a subject change. */
        if (xne_pursue(&t, 3, 1, 2, pos, 4, 0, 0, &delta) ||
            delta != sign*42*XNE_UNIT ||
            !xne_pursue(&t, 4, 1, 2, pos, 4, pair, n, &delta) || delta ||
            !xne_pursue(&t, 5, 2, 2, pos, 4, pair, n, &delta) || delta) return 3;
        /* Estimate 36 follows 14, so anchored speed is (22+36)/2. */
        pulse(pair, 0, 72, sign);
        if (!xne_pursue(&t, 6, 2, 2, pos, 4, pair, n, &delta) ||
            sign*delta < 39654579 || sign*delta > 39654583) return 4;
        pulse(pair, 1, 0, sign);
        if (xne_fine(pair, n, &fine) != -1 || fine != sign*42) return 5;
        if (!xne_pursue(&t, 8, 3, 3, pos, 4, pair, n, &delta) ||
            delta != sign*103*XNE_UNIT) return 6;
        /* A completed move spans two periods. Target speed is 103/2. */
        if (!xne_pursue(&t, 10, 3, 4, pos+delta, 4, pair, n, &delta) ||
            sign*delta < 106767391 || sign*delta > 106767395) return 7;

        /* At gap three, the last Q19 step that allowed a short exposure
           one frame earlier must give a direct correction. One unit
           farther, the same skipped frame was still settling. */
        for (int i = 0; i < 2; ++i) {
            xne_pursuit_init(&t);
            int32_t next = pos + sign*(95816908+i);
            if (xne_pursue(&t, 1, 1, 1, pos, 4, pair, n, &delta) != 1 ||
                xne_pursue(&t, 4, 1, 2, next, 4, pair, n, &delta) != 1) return 19;
            if (i ? sign*delta <= 103*XNE_UNIT : sign*delta != 103*XNE_UNIT) return 20;
        }

        xne_pursuit_init(&t);
        pulse(pair, 0, 0, sign);
        if (!xne_pursue(&t, 1, 1, 1, pos, 1, pair, n, &delta) || delta) return 8;
        pulse(pair, 1, 0, sign);
        if (!xne_pursue(&t, 2, 1, 1, pos, 1, pair, n, &delta) ||
            sign*delta < 115249841 || sign*delta > 115249845) return 9;
        int edge = sign > 0 ? XNE_LIMIT : 0;
        if (!xne_pursue(&t, 3, 2, 2, edge-sign*50*XNE_UNIT, 4, pair, n, &delta) ||
            delta != sign*50*XNE_UNIT ||
            !xne_pursue(&t, 5, 2, 3, edge, 4, pair, n, &delta) || delta) return 10;
    }
    pulse(pair, 7, 0, 1);
    if (!xne_pursue(&t, 6, 3, 4, pos, 4, pair, n, &delta) ||
        delta != 256*XNE_UNIT) return 11;
    if (xne_pursue(&t, 6, 3, 4, pos, 4, pair, n, &delta) ||
        xne_pursue(&t, 7, 3, 4, -1, 4, pair, n, &delta) ||
        xne_pursue(&t, 8, 3, 4, XNE_LIMIT+1, 4, pair, n, &delta) ||
        xne_pursue(&t, 9, 3, 4, pos, 4, pair, n, 0) || delta != 256*XNE_UNIT) return 12;
    /* Combined estimates never seed a later forecast. */
    xne_pursuit_init(&t);
    if (xne_pursue(&t, 1, 1, 1, pos, 1, bright[0], n, &delta) ||
        xne_pursue(&t, 2, 1, 1, pos, 4, bright[1], n, &delta) != 2 ||
        delta != 204*XNE_UNIT ||
        xne_pursue(&t, 5, 1, 2, pos+delta, 4, bright[2], n, &delta) != 1 ||
        delta != 209*XNE_UNIT) return 13;
    xne_pursuit_init(&t);
    for (unsigned j = 0; j < 7; ++j)
        if (xne_pursue(&t, j+1, 1, 1, pos, 4, faint[j], n, &delta)) return 14;
    if (xne_pursue(&t, 8, 1, 1, pos, 4, faint[7], n, &delta) != 6 ||
        delta != 211*XNE_UNIT) return 15;
    return 0;
}

#ifdef XNE_TEST_MAIN
int main(void) { return xne_test_pursuit(); }
#endif
