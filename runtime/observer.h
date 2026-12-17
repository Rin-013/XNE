/* SPDX-License-Identifier: GPL-3.0-only */
#ifndef XNE_OBSERVER_H
#define XNE_OBSERVER_H
#include <stdint.h>

/* Observation only. A single owner serializes these calls. No device I/O. */
typedef enum {
    XNE_DISABLED = 0, XNE_WAITING, XNE_PENDING, XNE_READY,
    XNE_UNCERTAIN, XNE_EXPIRED, XNE_FAILED, XNE_ABORTED
} xne_status;

typedef struct {
    uint64_t max_age, last_now, sequence, capture;
    uint16_t min_confidence, estimate;
    xne_status status;
} xne_observer;

typedef struct {
    xne_status status;
    uint64_t sequence;
    uint16_t estimate; /* Normalized Q12. Meaningful only when status == XNE_READY. */
} xne_reading;

/* Drain old work before starting a new session. All times are monotonic ticks
   on one clock. The owner samples now when handling each event.
   Neither timing nor confidence defaults are assumed. */
void xne_observer_init(xne_observer *o, uint64_t max_age, uint32_t min_confidence);
/* Submit increasing capture times and increasing nonzero sequence numbers.
   Confidence is Q12 in [0,4096]. Zero means unknown.
   Returns 1 only if the latest frame is eligible for inference. */
int xne_offer(xne_observer *o, uint64_t now, uint64_t sequence,
              uint64_t capture, uint32_t confidence);
/* A result belongs to its original sequence, even if newer work has started.
   Nonzero error includes dropped work, overload and prediction failure. */
void xne_finish(xne_observer *o, uint64_t now, uint64_t sequence,
                int error, uint32_t estimate);
/* Poll at use time, independently of the producer. Never cache a reading. */
xne_reading xne_poll(xne_observer *o, uint64_t now);
void xne_abort(xne_observer *o);
#endif
