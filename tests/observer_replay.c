/* SPDX-License-Identifier: GPL-3.0-only */
#include "observer.h"
#include <inttypes.h>
#include <stdio.h>

int main(void) {
    uint64_t age, frame, read, decision, request;
    uint32_t proposal;
    while (1) {
        int count = scanf("%" SCNu64 " %" SCNu64 " %" SCNu64 " %" SCNu64
                          " %" SCNu64 " %" SCNu32,
                          &age, &frame, &read, &decision, &request, &proposal);
        if (count == EOF) return 0;
        if (count != 6) return 1;
        xne_observer o;
        xne_observer_init(&o, age, 4096);
        if (xne_offer(&o, read, 1, frame, 4096))
            xne_finish(&o, decision, 1, 0, proposal);
        xne_reading r = xne_poll(&o, request);
        if (r.status != XNE_EXPIRED && r.status != XNE_READY) return 2;
        printf("%d %u\n", r.status == XNE_READY, (unsigned)r.estimate);
    }
}
