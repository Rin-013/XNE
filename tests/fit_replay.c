/* SPDX-License-Identifier: GPL-3.0-only */
#include <assert.h>
#include <inttypes.h>
#include <stdio.h>
#include "fit5.h"
#include "observer.h"

/* Synthetic preview stream. Negative lag means no delivery. Negative
   estimate means delivered but invalid. No output is sent to a device. */
int replay_turn(uint64_t start, uint64_t decision, const int32_t *delays,
                const int16_t *samples, int count, int method,
                const uint8_t *clipped, int lead) {
    const uint32_t frame = 800000, travel = 2880000;
    xne_observer observer;
    xne_observer_init(&observer, 1200000, 1);
    int16_t slots[5] = {-1, -1, -1, -1, -1};
    uint8_t mask = 0;
    for (int i = 0; i < count; ++i) {
        uint64_t capture = start + (uint64_t)i*frame;
        if (capture >= decision) break;
        uint64_t now = capture + (uint32_t)delays[i];
        if (delays[i] >= 0 && now >= decision) break;
        for (int j = 0; j < 4; ++j) slots[j] = slots[j+1];
        slots[4] = -1;
        mask = (uint8_t)(mask << 1);
        if (delays[i] < 0) continue;
        if (!xne_offer(&observer, now, i+1, capture, samples[i] < 0 ? 0 : 4096)) {
            for (int j = 0; j < 5; ++j) slots[j] = -1;
            mask = 0;
            continue;
        }
        slots[4] = samples[i];
        if (clipped && clipped[i]) mask |= 1;
        uint16_t y = 0;
        uint32_t horizon = (uint32_t)(decision-capture)+travel+lead*frame;
        int error;
        if (method == 3) error = xne_fit5_turn(slots, frame, horizon, mask, &y);
        else if (method) error = xne_fit5_bounded(slots, frame, horizon, method == 1, &y);
        else error = xne_fit5(slots, frame, horizon, &y);
        xne_finish(&observer, now, i+1, error, 2u*y);
    }
    xne_reading result = xne_poll(&observer, decision);
    return result.status == XNE_READY ? result.estimate/2 : -1;
}

int replay_fit(uint64_t start, uint64_t decision, const int32_t *delays,
               const int16_t *samples, int count, int bounded) {
    return replay_turn(start, decision, delays, samples, count, bounded, NULL, 0);
}

int replay(uint64_t start, uint64_t decision, const int32_t delays[9],
           const int16_t samples[9]) {
    return replay_fit(start, decision, delays, samples, 9, 0);
}

int main(void) {
    int16_t x[5] = {0, -1, 0, 0, 2048};
    uint16_t y;
    assert(xne_fit5(NULL, 1, 1, &y) && xne_fit5(x, 1, 1, NULL));
    assert(xne_fit5_bounded(NULL, 1, 1, 0, &y) && xne_fit5_bounded(x, 1, 1, 1, NULL));
    assert(xne_fit5_turn(NULL, 1, 1, 0, &y) && xne_fit5_turn(x, 1, 1, 0, NULL));
    int16_t turn[5] = {500, 532, -1, 484, 460};
    assert(!xne_fit5_turn(turn, 1, 4, 0, &y) && y == 364);
    assert(!xne_fit5_turn(turn, 1, 4, 4, &y) && y == 364);
    uint16_t original;
    assert(!xne_fit5_bounded(turn, 1, 4, 0, &original) && original != 364);
    assert(!xne_fit5_turn(turn, 1, 4, 8, &y) && y == original);
    turn[0] = 2049;
    assert(xne_fit5_turn(turn, 1, 4, 31, &y));
    assert(xne_fit5(x, 0, 1, &y));
    x[4] = -1;
    assert(xne_fit5(x, 1, 1, &y));
    x[4] = 2048;
    x[0] = -2;
    assert(xne_fit5(x, 1, 1, &y));
    x[0] = 2049;
    assert(xne_fit5(x, 1, 1, &y));
    int16_t samples[9] = {0, 0, 0, 90, 100, 110, 120, 130, 140};
    int32_t delays[9] = {0, 0, 0, 0, 0, 0, -1, 0, 0};
    assert(replay(0, 6720000, delays, samples) == 180);
    assert(replay_fit(0, 6720000, delays, samples, 9, 2) == 180);
    samples[8] = 130;
    assert(replay_fit(0, 6720000, delays, samples, 9, 1) == 146);
    assert(replay_fit(0, 6720000, delays, samples, 9, 2) == 146);
    samples[8] = 200;
    delays[8] = 320000;
    assert(replay(0, 6720000, delays, samples) == 180);
    samples[8] = 140;
    delays[8] = 0;
    samples[7] = -1;
    assert(replay(0, 6720000, delays, samples) == 140);
    assert(replay(0, 7599999, delays, samples) == 140);
    assert(replay(0, 7600000, delays, samples) == -1);
    samples[8] = -1;
    assert(replay(0, 6720000, delays, samples) == -1);
    uint32_t period, horizon;
    while (scanf("%" SCNu32 " %" SCNu32, &period, &horizon) == 2) {
        for (int i = 0; i < 5; ++i)
            if (scanf("%" SCNd16, &x[i]) != 1) return 2;
        if (xne_fit5(x, period, horizon, &y)) return 1;
        printf("%u\n", (unsigned)y);
    }
    return 0;
}
