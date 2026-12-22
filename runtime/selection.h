/* SPDX-License-Identifier: GPL-3.0-only */
#ifndef XNE_SELECTION_H
#define XNE_SELECTION_H
#include "observer.h"

/* Offline replay only. All positions and differences are normalized Q12.
   NONE means no decision, including invalid or duplicate guest input. */
typedef enum { XNE_NONE, XNE_GUEST, XNE_PROPOSAL } xne_source;
typedef struct {
    xne_source source;
    uint16_t position;
} xne_choice;

typedef struct {
    xne_observer observer;
    uint64_t last_request, last_change, min_interval;
    uint32_t max_delta;
    int changed;
} xne_selector;

/* One serialized owner per run. Drain old events before resetting. Zero or
   invalid limits disable substitutions. No thresholds are camera defaults. */
void xne_selector_init(xne_selector *s, uint64_t max_age, uint32_t min_confidence,
                       uint64_t min_interval, uint32_t max_delta);

/* Offer/finish through s->observer with the unique token allocated for the
   upcoming guest request. At each guest request, even with no input or a
   stalled worker, call once with its independently expected increasing ID.
   Supply the scheduled request tick separately from the handling time.
   Early calls do not close a request. Late handling or an observer event
   at the deadline retains the guest position. Closing a request retires
   pending and ready observations through its ID, preserving later work.
   No waiting, queuing, device I/O or motor control. */
xne_choice xne_select(xne_selector *s, uint64_t now, uint64_t request,
                      uint64_t deadline, uint32_t guest);
#endif
