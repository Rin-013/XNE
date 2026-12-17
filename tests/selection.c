/* SPDX-License-Identifier: GPL-3.0-only */
#include "selection.h"
#include <inttypes.h>
#include <stdio.h>

/* Test events from the host only. One owner handles clock and worker events. */
int main(void) {
    xne_selector s = {0};
    uint64_t a, b, c;
    uint32_t d;
    char op;
    for (;;) {
        int n = scanf(" %c %" SCNu64 " %" SCNu64 " %" SCNu64 " %" SCNu32,
                      &op, &a, &b, &c, &d);
        if (n == EOF) return 0;
        if (n != 5) return 1;
        switch (op) {
            case 'I':
                if (b > UINT32_MAX) return 1;
                xne_selector_init(&s, a, (uint32_t)b, c, d);
                break;
            case 'O':
                xne_offer(&s.observer, a, b, c, d);
                break;
            case 'F':
                xne_finish(&s.observer, a, b, c != 0, d);
                break;
            case 'A':
                xne_abort(&s.observer);
                break;
            case 'R': {
                xne_choice r = xne_select(&s, a, b, c, d);
                printf("%d %u\n", (int)r.source, (unsigned)r.position);
                if (fflush(stdout)) return 1;
                break;
            }
            default: return 1;
        }
    }
}
