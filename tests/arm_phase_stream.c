/* SPDX-License-Identifier: GPL-3.0-only */
#include "phase.h"
#include "stream.h"

/* Separate signed impulses give 2/sqrt(399+k*k) after smoothing.
   The second test has so little energy that the norm floor applies. */
static int boundaries(uint8_t *live, uint8_t *old) {
    unsigned n = XNE_PAIR_BYTES;
    for (unsigned i = 0; i < n; ++i) live[i] = 0;
    for (unsigned i = 0; i < 5*n; ++i) old[i] = 0;
    for (unsigned k = 0; k < 3; ++k) {
        for (unsigned half = 0; half < 2; ++half) {
            unsigned a = (24*half+6)*64+12, b = a+10*64+n/2;
            live[a] = live[b] = 3;
            live[a+6] = live[b+6] = 19;
            live[a+12] = live[b+12] = 5;
            live[a+18] = live[b+18] = 2;
            live[a+24] = live[b+24] = (uint8_t)k;
            for (unsigned i = 0; i < 5*n; i += n) old[i+a] = old[i+b] = 1;
        }
        if (xne_phase_live(live, n, old, 5*n) != (k == 0)) return 0;
    }
    for (unsigned i = 0; i < n; ++i) live[i] = old[i];
    for (unsigned i = n; i < 5*n; ++i) old[i] = 0;
    if (xne_phase_live(live, n, old, 5*n)) return 0;
    for (unsigned i = 0; i < n; ++i) old[i] *= 2;
    return xne_phase_live(live, n, old, 5*n) &&
           !xne_phase_live(live, n, old, 5*n-1);
}

int xne_test_stream(void) {
    xne_phase_tracker t;
    uint8_t live[XNE_PAIR_BYTES];
    int16_t error = INT16_MIN;
    unsigned n = XNE_PAIR_BYTES;
    if (!boundaries(live, t.old)) return 1;
    xne_phase_init(&t);
    if (xne_phase_observe(&t, 1, 1, 1, 1, bright[0], n, &error) ||
        xne_phase_observe(&t, 2, 1, 1, 4, bright[1], n, &error) != 2 || error != 204 ||
        xne_phase_observe(&t, 3, 1, 1, 4, bright[2], n, &error) != 1 || error != 209)
        return 2;
    if (xne_phase_observe(&t, 3, 1, 1, 4, bright[2], n, &error) ||
        xne_phase_observe(&t, 2, 1, 1, 4, bright[2], n, &error) ||
        xne_phase_observe(&t, 4, 1, 1, 4, bright[2], n-1, &error) ||
        xne_phase_observe(&t, 5, 1, 1, 4, 0, n, &error) || error != 209) return 3;

    /* Seven rejections wrap the five-slot ring. Reuse the input buffer
       and change only the final observation or its metadata. */
    enum { SAME, GAP, SUBJECT, POSE, EXPOSURE, BLANK, REVERSE, HALF };
    for (unsigned trial = SAME; trial <= HALF; ++trial) {
        xne_phase_init(&t);
        error = INT16_MIN;
        for (unsigned j = 0; j < 7; ++j) {
            for (unsigned i = 0; i < n; ++i) live[i] = faint[j][i];
            if (xne_phase_observe(&t, j+1, 1, 1, 4, live, n, &error) ||
                error != INT16_MIN || t.count != (j < 5 ? j+1 : 5)) return 4;
        }
        for (unsigned i = 0; i < n; ++i) {
            int flip = trial == REVERSE || (trial == HALF && i%(n/2) >= n/4);
            live[i] = trial == BLANK ? 0 : faint[7][flip ? (i+n/2)%n : i];
        }
        unsigned used = xne_phase_observe(&t, trial == GAP ? 9 : 8,
            trial == SUBJECT ? 2 : 1, trial == POSE ? 2 : 1,
            trial == EXPOSURE ? 1 : 4, live, n, &error);
        if (trial == SAME) {
            if (used != 6 || error != 211 || t.count) return 5;
        } else if (used || error != INT16_MIN ||
                   t.count != (trial == BLANK ? 0u : trial <= EXPOSURE ? 1u : 5u))
            return 10 + (int)trial;
    }
    /* Opposite halves of two damaged observations must never form a
       good pair. Check every nonempty partition, including a whole
       pupil going missing. Use the ring as scratch for the batch test. */
    for (unsigned mask = 1; mask < 15; ++mask) {
        xne_phase_init(&t);
        for (unsigned frame = 0; frame < 2; ++frame) {
            for (unsigned h = 0; h < 4; ++h) {
                unsigned at = h*24*64;
                for (unsigned i = 0; i < 24*64; ++i) live[at+i] = 0;
                if (((mask >> h) & 1) == frame) live[at+5*64+24+(h/2)] = 160;
            }
            if (xne_phase_observe(&t, frame+1, 1, 1, 4, live, n, &error) ||
                error != INT16_MIN || t.count) return 18;
            for (unsigned i = 0; i < n; ++i) t.old[frame*n+i] = live[i];
        }
        if (!xne_phase(t.old, 2*n, 1, 0, &error) || error != INT16_MIN) return 19;
    }
    return 0;
}

#ifdef XNE_TEST_MAIN
int main(void) { return xne_test_stream(); }
#endif
