/* SPDX-License-Identifier: GPL-3.0-only */
/* Mac/Linux benchmark only. Simulated ticks are independent of host timing. */
#define _DARWIN_C_SOURCE
#define _POSIX_C_SOURCE 200809L
#include "observer.h"
#include "focusnet_weights.h"
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

enum { WARMUP = 1000, RUNS = 100000 };
static uint64_t times[RUNS];

static uint64_t now_ns(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC_RAW, &t)) abort();
    return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}

static int order(const void *a, const void *b) {
    uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
    return (x > y) - (x < y);
}

int main(int argc, char **argv) {
    int motion = argc == 2 && strcmp(argv[1], "--motion") == 0;
    if (argc != 1 && !motion) return 3;
    xne_observer observer;
    xne_observer_init(&observer, 100, 3072);
    uint32_t seed = 64101;
    uint64_t sum = 0;
    for (uint64_t i = 1; i <= RUNS + WARMUP; ++i) {
        seed = 1664525u * seed + 1013904223u;
        int16_t x[4] = {(int16_t)(seed & 4095), (int16_t)((int)((seed >> 12) & 511) - 256),
                        (int16_t)((int)((seed >> 21) & 511) - 256), 1229};
        uint16_t y = 0;
        uint64_t tick = i * 100;
        uint64_t start = now_ns();
        if (!xne_offer(&observer, tick, i, tick - 1, 4096)) return 1;
        int error = motion ? xne_predict_motion(&XNE_MODEL, x, &y) : xne_predict(&XNE_MODEL, x, &y);
        xne_finish(&observer, tick + 10, i, error, y);
        xne_reading r = xne_poll(&observer, tick + 11);
        uint64_t elapsed = now_ns() - start;
        if (error || r.status != XNE_READY || r.estimate != y || r.sequence != i) return 2;
        if (i <= WARMUP) continue;
        times[i - WARMUP - 1] = elapsed;
        sum += r.estimate;
    }
    qsort(times, RUNS, sizeof(times[0]), order);
    printf("model=%zu observer=%zu reading=%zu bytes\n",
           sizeof(XNE_MODEL), sizeof(observer), sizeof(xne_reading));
    printf("calls=%d sum=%" PRIu64 " ns p50=%" PRIu64 " p95=%" PRIu64
           " p99=%" PRIu64 " max=%" PRIu64 "\n", RUNS, sum, times[RUNS / 2 - 1],
           times[RUNS * 95 / 100 - 1], times[RUNS * 99 / 100 - 1], times[RUNS - 1]);
    return 0;
}
