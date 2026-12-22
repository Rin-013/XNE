/* SPDX-License-Identifier: GPL-3.0-only */
/* Self-checking, synthetic histories and archived virtual scans. No system calls or camera ABI. */
#include "fit5.h"
#include "peak.h"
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

typedef struct {
    unsigned reset;
    uint64_t frame, read, decision, request;
    uint16_t guest;
    int16_t expected, log_expected;
    unsigned count, n_later;
    xne_point points[7];
    uint32_t later[2];
} rescan;

static const rescan scans[] = {
#include "scans.h"
};

static int peak_edges(void) {
    static const struct {
        xne_point points[3];
        uint32_t later[3];
        int expected;
    } tests[] = {
        {{{0,14},{1,15},{13,1}}, {1,1,1}, 4},
        {{{0,1},{2,2},{21,1}}, {1,1,1}, 10},
        {{{0,1},{2047,UINT32_MAX},{2048,1}}, {1,1,1}, 1024},
        {{{1,100},{2,200},{3,100}}, {100,100,90}, 2},
        {{{1,100},{2,200},{3,100}}, {100,100,89}, -1},
        {{{1,100},{2,200},{3,100}}, {100,100,UINT32_MAX}, -1},
        {{{1,100},{2,200},{3,0}}, {0,0,0}, -1},
        {{{1,100},{2,200},{2,100}}, {100,100,100}, -1},
        {{{1,100},{2,200},{2049,100}}, {100,100,100}, -1},
        {{{1,100},{2,200},{3,200}}, {200,200,200}, -1}
    };
    for (unsigned i = 0; i < sizeof tests / sizeof tests[0]; ++i) {
        uint16_t fit = UINT16_MAX;
        int rc = xne_checked_peak(tests[i].points, 3, tests[i].later, 3, &fit);
        if (tests[i].expected < 0 ? (rc != -1 || fit != UINT16_MAX)
                                  : (rc || fit != tests[i].expected)) return 0;
    }
    return 1;
}

/* Keep the whole request sequence per run. The fit sees only the paired
   readings. Supply the original guest destination at selection time. */
static int replay_scans(int gaussian) {
    enum { NORMAL, LOST, LOW, STALL, ERROR, OLD, TIE, AFTER, OVERLOAD, ABORT };
    const unsigned count = sizeof scans / sizeof scans[0];
    if (count != 20 || !scans[0].reset) return 0;
    for (int fault = NORMAL; fault <= ABORT; ++fault) {
        xne_selector s;
        unsigned changes = 0;
        for (unsigned i = 0; i < count; ++i) {
            const rescan *r = &scans[i];
            if (r->reset)
                xne_selector_init(&s, (fault == OLD ? 8 : 9)*800000, 3072, 800000, 512);
            uint16_t fit = UINT16_MAX;
            int expected = gaussian ? r->log_expected : r->expected;
            int status = (gaussian ? xne_gaussian_peak : xne_checked_peak)(
                r->points, r->count, r->later, r->n_later, &fit);
            if (expected < 0) {
                if (status != -1 || fit != UINT16_MAX) return 0;
            } else if (status || fit != expected) return 0;

            unsigned token = i+1;
            if (fault != LOST && xne_offer(&s.observer, r->read, token, r->frame,
                                           status ? 0 : (fault == LOW ? 3071 : 4096))
                && fault != STALL && fault != AFTER)
                xne_finish(&s.observer, fault == TIE ? r->request : r->decision,
                           token, fault == ERROR, 2*fit);
            if (fault == ABORT) xne_abort(&s.observer);
            xne_choice pick = xne_select(&s, r->request + (fault == OVERLOAD),
                                         token, r->request, 2*r->guest);
            if (fault == AFTER && !status)
                xne_finish(&s.observer, r->request+1, token, 0, 2*fit);
            int diff = expected - r->guest;
            if (fault == NORMAL && expected >= 0 && diff && diff >= -256 && diff <= 256) {
                if (pick.source != XNE_PROPOSAL || pick.position != 2*expected) return 0;
                ++changes;
            } else if (pick.source != XNE_GUEST || pick.position != 2*r->guest) return 0;
        }
        if (changes != (fault == NORMAL ? 2u : 0u)) return 0;
    }
    return 1;
}

/* The first scans have no fit. Inject a pending job there so a real
   completion can race the next eligible scan without resetting the owner. */
static int recover_scans(int gaussian) {
    enum { BEFORE_OFFER, BEFORE_FINISH, AFTER_FINISH, AT_DEADLINE, MANUAL_ABORT };
    for (unsigned token = 4; token <= 8; token += 4) {
        const rescan *a = &scans[token-2], *b = &scans[token-1];
        uint16_t fit;
        if (!a->reset || b->reset || (gaussian ? xne_gaussian_peak : xne_checked_peak)(
                b->points, b->count, b->later, b->n_later, &fit)
            || fit != (gaussian ? b->log_expected : b->expected)) return 0;
        for (int when = BEFORE_OFFER; when <= MANUAL_ABORT; ++when) {
            xne_selector s;
            xne_selector_init(&s, 9*800000, 3072, 800000, 512);
            if (!xne_offer(&s.observer, a->read, token-1, a->frame, 4096)) return 0;
            xne_choice first = xne_select(&s, a->request, token-1, a->request, 2*a->guest);
            if (first.source != XNE_GUEST || first.position != 2*a->guest) return 0;

            /* 2304 is within both change limits but differs from both fits. */
            if (when == MANUAL_ABORT) xne_abort(&s.observer);
            if (when == BEFORE_OFFER || when == MANUAL_ABORT)
                xne_finish(&s.observer, a->request+1, token-1, 0, 2304);
            xne_reading old = xne_poll(&s.observer, a->request+1);
            if (old.status == XNE_PENDING || old.status == XNE_READY || old.estimate) return 0;
            if (xne_offer(&s.observer, b->read, token, b->frame, 4096)
                != (when != MANUAL_ABORT)) return 0;
            if (when == BEFORE_FINISH)
                xne_finish(&s.observer, b->decision-1, token-1, 0, 2304);
            xne_finish(&s.observer, b->decision, token, 0, 2*fit);
            if (when == AFTER_FINISH || when == AT_DEADLINE)
                xne_finish(&s.observer, b->request-(when == AFTER_FINISH), token-1, 0, 2304);
            xne_choice next = xne_select(&s, b->request, token, b->request, 2*b->guest);
            int recover = when < AT_DEADLINE;
            if (next.source != (recover ? XNE_PROPOSAL : XNE_GUEST)
                || next.position != 2*(recover ? fit : b->guest)
                || xne_poll(&s.observer, b->request).status == XNE_READY) return 0;
        }
    }
    return 1;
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
    if (!replay_scans(0)) return 0x80000001u;
    if (!replay_scans(1)) return 0x80000003u;
    if (!recover_scans(0) || !recover_scans(1)) return 0x80000004u;
    if (!peak_edges()) return 0x80000002u;
    return 0x584e0000u | count;
}

/* Separate entry for interrupting the archived selector in isolation. */
int xne_test_scans(void) { return replay_scans(0); }
int xne_test_gaussian(void) { return replay_scans(1); }

#ifdef XNE_TEST_MAIN
int main(void) {
    return xne_test() != 0x584e0200u;
}
#endif
