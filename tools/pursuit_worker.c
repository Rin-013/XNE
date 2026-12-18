/* SPDX-License-Identifier: GPL-3.0-only */
/* Native host replay only. Private little-endian stream from pursuit_watchdog. */
#include "pursuit.h"
#include <stdio.h>

int main(void) {
    const uint32_t one = 1;
    if (*(const unsigned char *)&one != 1) return 1;
    xne_pursuit tracker;
    xne_pursuit_init(&tracker);
    uint32_t job[4];
    uint8_t pair[XNE_PAIR_BYTES];
    for (;;) {
        size_t bytes = fread(job, 1, sizeof(job), stdin);
        if (!bytes && feof(stdin)) return 0;
        if (bytes != sizeof(job) || job[2] > XNE_LIMIT ||
            fread(pair, 1, sizeof(pair), stdin) != sizeof(pair)) return 1;
        int32_t delta = 0;
        unsigned used = xne_pursue(&tracker, job[0], 1, job[1], job[2], job[3],
                                   pair, sizeof(pair), &delta);
        uint32_t reply[] = {job[0], used, (uint32_t)delta};
        if (fwrite(reply, 1, sizeof(reply), stdout) != sizeof(reply) ||
            fflush(stdout)) return 1;
    }
}
