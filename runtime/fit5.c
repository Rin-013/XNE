/* SPDX-License-Identifier: GPL-3.0-only */
#include "fit5.h"

int xne_fit5(const int16_t slots[5], uint32_t period, uint32_t horizon,
             uint16_t *position) {
    if (!slots || !period || !position || slots[4] < 0) return -1;
    int64_t n = 0, sx = 0, sy = 0, sxx = 0, sxy = 0;
    for (int i = 0; i < 5; ++i) {
        int x = i - 4, y = slots[i];
        if (y == -1) continue;
        if (y < 0 || y > 2048) return -1;
        ++n;
        sx += x;
        sy += y;
        sxx += x*x;
        sxy += x*y;
    }
    if (n == 1) {
        *position = (uint16_t)slots[4];
        return 0;
    }
    /* Evaluate the least-squares line at horizon / period. With five
       slots and uint32_t times even the unfolded numerator fits int64_t. */
    int64_t d = n*sxx - sx*sx, slope = n*sxy - sx*sy;
    int64_t den = n*d*period;
    int64_t num = sy*d*period + slope*(n*horizon - sx*period);

    /* Reflect at the simulation bounds, then round once, ties to even. */
    num %= 4096*den;
    if (num < 0) num = -num;
    if (num > 2048*den) num = 4096*den - num;
    int64_t q = num / den, twice = 2*(num % den);
    if (twice > den || (twice == den && (q & 1))) ++q;
    *position = (uint16_t)q;
    return 0;
}

int xne_fit5_bounded(const int16_t slots[5], uint32_t period, uint32_t horizon,
                     int gaps_only, uint16_t *position) {
    uint16_t raw;
    if (!position || xne_fit5(slots, period, horizon, &raw)) return -1;
    int latest = slots[4], low = latest, high = latest;
    int previous = -1, earlier = -1, gap = 0;
    for (int i = 3; i >= 0; --i) {
        int v = slots[i];
        if (v < 0) continue;
        if (slots[i+1] < 0) gap = 1;
        if (previous < 0) previous = v;
        else if (earlier < 0) earlier = v;
        if (v < low) low = v;
        if (v > high) high = v;
    }
    *position = raw;
    if (gaps_only && !gap) return 0;
    if (earlier >= 0 && ((earlier < previous && previous < latest && latest < raw) ||
                         (earlier > previous && previous > latest && latest > raw))) return 0;
    int limit = previous == latest ? 16 : 24;
    if (high - low <= 8) *position = (uint16_t)latest;
    else if (raw > latest + limit) *position = (uint16_t)(latest + limit);
    else if (raw < latest - limit) *position = (uint16_t)(latest - limit);
    return 0;
}

int xne_fit5_turn(const int16_t slots[5], uint32_t period, uint32_t horizon,
                  uint8_t clipped, uint16_t *position) {
    if (xne_fit5_bounded(slots, period, horizon, 0, position)) return -1;
    for (int i = 0; i < 5; ++i)
        if (slots[i] >= 0 && (clipped & (1u << (4-i)))) return 0;
    int pivot = 4, direction = 0, changes = 0;
    for (int i = 3; i >= 0; --i) {
        if (slots[i] < 0) continue;
        int step = slots[pivot] - slots[i];
        int minimum = 16 * (pivot-i);
        if (step > -minimum && step < minimum) break;
        if (direction * step < 0) {
            if (changes < 2) break;
            int16_t suffix[5] = {-1, -1, -1, -1, -1};
            for (int j = pivot; j < 5; ++j) suffix[j] = slots[j];
            return xne_fit5(suffix, period, horizon, position);
        }
        direction = step > 0 ? 1 : -1;
        pivot = i;
        ++changes;
    }
    return 0;
}
