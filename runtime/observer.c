/* SPDX-License-Identifier: GPL-3.0-only */
#include "observer.h"

static void clear_result(xne_observer *o, xne_status status) {
    o->estimate = 0;
    o->status = status;
}

void xne_observer_init(xne_observer *o, uint64_t max_age, uint32_t min_confidence) {
    if (!o) return;
    o->max_age = max_age;
    o->last_now = 0;
    o->sequence = 0;
    o->capture = 0;
    o->min_confidence = min_confidence <= 4096 ? (uint16_t)min_confidence : 0;
    clear_result(o, max_age && o->min_confidence ? XNE_WAITING : XNE_DISABLED);
}

void xne_abort(xne_observer *o) {
    if (o) clear_result(o, XNE_ABORTED);
}

static int advance(xne_observer *o, uint64_t now) {
    if (!o || o->status == XNE_DISABLED || o->status == XNE_ABORTED) return 0;
    if (now < o->last_now) {
        xne_abort(o);
        return 0;
    }
    o->last_now = now;
    if ((o->status == XNE_PENDING || o->status == XNE_READY)
        && now - o->capture >= o->max_age)
        clear_result(o, XNE_EXPIRED);
    return 1;
}

int xne_offer(xne_observer *o, uint64_t now, uint64_t sequence,
              uint64_t capture, uint32_t confidence) {
    if (!advance(o, now) || sequence <= o->sequence) return 0;
    /* Even a rejected newer frame invalidates the previous suggestion. */
    int repeated = o->sequence && capture == o->capture;
    o->sequence = sequence;
    clear_result(o, XNE_FAILED);
    if (repeated || capture > now || capture < o->capture) return 0;
    o->capture = capture;
    if (confidence > 4096) return 0;
    if (now - capture >= o->max_age) {
        o->status = XNE_EXPIRED;
    } else if (confidence < o->min_confidence) {
        o->status = XNE_UNCERTAIN;
    } else {
        o->status = XNE_PENDING;
    }
    return o->status == XNE_PENDING;
}

void xne_finish(xne_observer *o, uint64_t now, uint64_t sequence,
                int error, uint32_t estimate) {
    if (!advance(o, now) || sequence != o->sequence || o->status != XNE_PENDING) return;
    if (error || estimate > 4096) {
        clear_result(o, XNE_FAILED);
        return;
    }
    o->estimate = (uint16_t)estimate;
    o->status = XNE_READY;
}

xne_reading xne_poll(xne_observer *o, uint64_t now) {
    if (!o) return (xne_reading){0};
    advance(o, now);
    return (xne_reading){o->status, o->sequence, o->status == XNE_READY ? o->estimate : 0};
}
