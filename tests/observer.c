/* SPDX-License-Identifier: GPL-3.0-only */
#include <assert.h>
#include <stddef.h>
#include "weights.h"
#include "observer.h"

static void check(xne_observer *o, uint64_t now, xne_status status,
                  uint64_t sequence, uint16_t expected) {
    xne_reading r = xne_poll(o, now);
    assert(r.status == status && r.sequence == sequence && r.estimate == expected);
}

int main(void) {
    xne_observer o = {0};
    check(NULL, 1, XNE_DISABLED, 0, 0);
    check(&o, 1, XNE_DISABLED, 0, 0);
    xne_observer_init(&o, 0, 1);
    assert(!xne_offer(&o, 1, 1, 1, 4096));
    xne_observer_init(&o, 1, 0);
    assert(!xne_offer(&o, 1, 1, 1, 4096));
    xne_observer_init(&o, 1, 4097);
    check(&o, 1, XNE_DISABLED, 0, 0);

    xne_observer_init(&o, 10, 3072);
    check(&o, 0, XNE_WAITING, 0, 0);
    assert(!xne_offer(&o, 0, 0, 0, 4096));
    assert(xne_offer(&o, 2, 1, 0, 3072));
    check(&o, 2, XNE_PENDING, 1, 0);
    int16_t features[] = {1900, 20, 10, 1229};
    uint16_t estimate = 0;
    int result = xne_predict(&XNE_MODEL, features, &estimate);
    assert(!result && estimate > 0);
    xne_finish(&o, 3, 1, result, estimate);
    check(&o, 9, XNE_READY, 1, estimate);
    check(&o, 10, XNE_EXPIRED, 1, 0); /* Silence: no new submission or completion. */
    xne_finish(&o, 10, 1, 0, estimate);
    check(&o, 10, XNE_EXPIRED, 1, 0);

    assert(!xne_offer(&o, 14, 2, 4, 4096));
    check(&o, 14, XNE_EXPIRED, 2, 0);
    assert(xne_offer(&o, 15, 3, 14, 4096));
    xne_finish(&o, 24, 3, 0, estimate);
    check(&o, 24, XNE_EXPIRED, 3, 0);
    assert(xne_offer(&o, 25, 4, 25, 4096));
    assert(xne_offer(&o, 26, 5, 26, 4096));
    xne_finish(&o, 27, 4, 0, estimate);
    check(&o, 27, XNE_PENDING, 5, 0);
    xne_finish(&o, 28, 5, 0, 4096);
    xne_finish(&o, 29, 5, 0, 888); /* Duplicate completion cannot replace it. */
    assert(!xne_offer(&o, 29, 4, 28, 4096));
    check(&o, 29, XNE_READY, 5, 4096);
    assert(!xne_offer(&o, 30, 6, 30, 3071));
    xne_finish(&o, 31, 5, 0, estimate);
    check(&o, 31, XNE_UNCERTAIN, 6, 0);
    assert(!xne_offer(&o, 32, 7, 33, 4096));
    check(&o, 32, XNE_FAILED, 7, 0);
    assert(!xne_offer(&o, 33, 8, 29, 4096));
    assert(!xne_offer(&o, 34, 9, 34, UINT32_MAX));

    assert(xne_offer(&o, 35, 10, 35, 4096));
    xne_focusnet bad = XNE_MODEL;
    bad.shift[1] = 16;
    result = xne_predict(&bad, features, &estimate);
    assert(result != 0);
    xne_finish(&o, 36, 10, result, estimate);
    check(&o, 36, XNE_FAILED, 10, 0);
    assert(xne_offer(&o, 37, 11, 37, 4096));
    xne_finish(&o, 38, 11, 0, 4097);
    check(&o, 38, XNE_FAILED, 11, 0);
    assert(xne_offer(&o, 39, 12, 39, 4096));
    xne_finish(&o, 40, 12, 0, 0);
    check(&o, 40, XNE_READY, 12, 0); /* Zero is a valid estimate. */
    xne_abort(&o);
    assert(!xne_offer(&o, 41, 13, 41, 4096));
    xne_finish(&o, 42, 12, 0, estimate);
    check(&o, 42, XNE_ABORTED, 12, 0);

    xne_observer_init(&o, 10, 1);
    assert(xne_offer(&o, 1, 1, 1, 1));
    xne_finish(&o, 2, 1, 0, 2048);
    assert(!xne_offer(&o, 3, 2, 1, 1)); /* Same capture with a new ID. */
    check(&o, 3, XNE_FAILED, 2, 0);
    assert(xne_offer(&o, 4, 3, 4, 1));
    xne_finish(&o, 5, 3, 0, 100);
    assert(!xne_offer(&o, 6, 4, 7, 1));
    check(&o, 6, XNE_FAILED, 4, 0);
    assert(xne_offer(&o, 7, 5, 7, 1));
    check(&o, 17, XNE_EXPIRED, 5, 0);
    assert(xne_offer(&o, 18, 6, 18, 1));
    xne_abort(&o);
    xne_finish(&o, 19, 6, 0, 100);
    check(&o, 19, XNE_ABORTED, 6, 0);

    xne_observer_init(&o, 10, 1);
    assert(xne_offer(&o, UINT64_MAX-2, 1, UINT64_MAX-3, 1));
    xne_finish(&o, UINT64_MAX, 1, 0, 4000);
    check(&o, UINT64_MAX, XNE_READY, 1, 4000);
    check(&o, 0, XNE_ABORTED, 1, 0);
    assert(!xne_offer(&o, 1, 2, 1, 4096));
    return 0;
}
