/* SPDX-License-Identifier: GPL-3.0-only */
#include "selection.h"

void xne_selector_init(xne_selector *s, uint64_t max_age, uint32_t min_confidence,
                       uint64_t min_interval, uint32_t max_delta) {
    if (!s) return;
    xne_observer_init(&s->observer, max_age, min_confidence);
    s->last_request = s->last_change = 0;
    s->changed = 0;
    s->min_interval = min_interval;
    s->max_delta = max_delta;
}

xne_choice xne_select(xne_selector *s, uint64_t now, uint64_t request,
                      uint64_t deadline, uint32_t guest) {
    if (!s) return (xne_choice){0};
    int before = s->observer.last_now < deadline;
    xne_reading r = xne_poll(&s->observer, now);
    if (now < deadline || request <= s->last_request) return (xne_choice){0};
    /* Close the request even if no frame arrived or work is still pending. */
    s->last_request = request;
    if (r.sequence <= request && (r.status == XNE_PENDING || r.status == XNE_READY)) {
        /* Keep the sequence and capture guards against late or repeated work. */
        s->observer.status = XNE_WAITING;
        s->observer.estimate = 0;
    }
    if (guest > 4096) return (xne_choice){0};
    xne_choice baseline = {XNE_GUEST, (uint16_t)guest};
    if (!before || now > deadline || r.status != XNE_READY || r.sequence != request ||
        !s->min_interval || !s->max_delta || s->max_delta > 4096 ||
        (s->changed && now - s->last_change < s->min_interval))
        return baseline;
    uint32_t delta = guest > r.estimate ? guest - r.estimate : r.estimate - guest;
    if (!delta || delta > s->max_delta) return baseline;
    s->last_change = now;
    s->changed = 1;
    return (xne_choice){XNE_PROPOSAL, r.estimate};
}
