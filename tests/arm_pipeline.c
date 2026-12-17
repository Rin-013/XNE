/* SPDX-License-Identifier: GPL-3.0-only */
/* Self-checking, synthetic inputs only. No system calls or camera ABI. */
#include "fit5.h"
#include "selection.h"
#include "weights.h"

typedef struct {
    int16_t slots[5];
    uint32_t horizon;
    int16_t lead_q12;
    uint16_t fit, turn, raw, motion;
} sample;

static const sample cases[] = {
#include "cases.h"
};

enum scenario { READY, LATE, STALLED, FAILED, EXPIRED, ABORTED, UNCERTAIN, TOO_FAR };

static int check_choice(uint16_t proposal, enum scenario problem) {
    /* Cross the 32-bit clock boundary. Make a successful change exactly
       one unit so that returning the guest unconditionally cannot pass. */
    const uint64_t capture = UINT32_MAX - 3u, deadline = capture + 8;
    const uint16_t delta = problem == TOO_FAR ? 2 : 1;
    const uint16_t guest = proposal < 2048 ? proposal + delta : proposal - delta;
    xne_selector s;
    xne_selector_init(&s, problem == EXPIRED ? 8 : 9, 100, 1, 1);
    if (xne_offer(&s.observer, capture + 1, 1, capture, problem == UNCERTAIN ? 99 : 100)
        != (problem != UNCERTAIN)) return 0;
    if (problem != STALLED)
        xne_finish(&s.observer, problem == LATE ? deadline : deadline - 1, 1, problem == FAILED, proposal);
    if (problem == ABORTED) xne_abort(&s.observer);
    xne_choice pick = xne_select(&s, deadline, 1, deadline, guest);
    return pick.source == (problem == READY ? XNE_PROPOSAL : XNE_GUEST)
        && pick.position == (problem == READY ? proposal : guest)
        && xne_select(&s, deadline, 1, deadline, guest).source == XNE_NONE;
}

/* Return a positive signature with the row count, or the 1-based failing
   row in the upper bits and the failing check in the low byte. */
uint32_t xne_test(void) {
    const unsigned count = sizeof cases / sizeof cases[0];
    for (unsigned i = 0; i < count; ++i) {
        const sample *c = &cases[i];
        const int16_t *p = c->slots;
        const int16_t x[4] = {2*p[4], 2*(p[4]-p[3]), 2*(p[3]-p[2]), c->lead_q12};
        uint16_t fit, turn, raw, motion;
        uint32_t row = (i+1) << 8;
        if (xne_fit5(p, 800000, c->horizon, &fit) || fit != c->fit) return row | 1;
        if (xne_fit5_turn(p, 800000, c->horizon, 0, &turn) || turn != c->turn) return row | 2;
        if (xne_predict(&XNE_MODEL, x, &raw) || raw != c->raw) return row | 3;
        if (xne_predict_motion(&XNE_MODEL, x, &motion) || motion != c->motion) return row | 4;
        for (int fault = READY; fault <= TOO_FAR; ++fault) {
            if (!check_choice(2*turn, fault)) return row | (16u + fault);
            if (!check_choice(motion, fault)) return row | (32u + fault);
        }
    }
    return 0x584e0000u | count;
}

#ifdef XNE_TEST_MAIN
int main(void) {
    return xne_test() != 0x584e0200u;
}
#endif
