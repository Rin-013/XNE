/* SPDX-License-Identifier: GPL-3.0-only */
#include "pursuit.h"
#include "phase_math.h"

/* Fit the left-right difference to the derivative of the average.
   Center each column using 24*sum(x*y)-sum(x)*sum(y). The derivative
   here is four times the reference gradient, hence 4*10240/99. */
static int fine_half(const uint8_t *left, int32_t *offset) {
    const uint8_t *right = left + XNE_PAIR_BYTES/2;
    int64_t dot = 0, power = 0;
    for (unsigned x = 1; x < 63; ++x) {
        int sd = 0, sg = 0, dg = 0, gg = 0;
        for (unsigned i = x; i < 24*64; i += 64) {
            int d = left[i] - right[i];
            int g = left[i+1] + right[i+1] - left[i-1] - right[i-1];
            sd += d;
            sg += g;
            dg += d*g;
            gg += g*g;
        }
        dot += 24*dg - sd*sg;
        power += 24*gg - sg*sg;
    }
    /* Each sum is bounded by 62*24*24*510^2 before scaling. */
    int64_t num = dot*40960, den = power*99*64;
    if (!den || num > den || num < -den) return -1;
    *offset = fraction(num, den, 29); /* signed Q23 virtual units */
    return 0;
}

int xne_fine(const uint8_t *pair, unsigned bytes, int16_t *error) {
    int32_t a, b;
    if (!pair || !error || bytes != XNE_PAIR_BYTES ||
        fine_half(pair, &a) || fine_half(pair+24*64, &b) ||
        a-b > (16 << 23) || b-a > (16 << 23)) return -1;
    int32_t sum = a+b, mag = sum < 0 ? -sum : sum;
    int q = mag >> 24, rem = mag & ((1 << 24)-1);
    if (rem > (1 << 23) || (rem == (1 << 23) && (q & 1))) ++q;
    *error = (int16_t)(sum < 0 ? -q : q);
    return 0;
}

void xne_pursuit_init(xne_pursuit *t) {
    xne_phase_init(&t->phase);
    t->subject = t->pose = t->duration = 0;
    t->position = t->target = t->check = 0;
}

/* Predict only for a receding target. Elapsed time is in sixteenths
   of a period. The largest interval used is 3 periods plus 3/16. */
static int32_t project(int32_t distance, int32_t room, int32_t change,
                       int elapsed, unsigned duration) {
    if (change <= elapsed*XNE_UNIT || distance >= 256*XNE_UNIT || distance >= room)
        return distance;
    int32_t speed = 64*XNE_UNIT;
    if (change < elapsed*4*XNE_UNIT)
        speed = (16*change + elapsed/2)/elapsed;
    /* Launch after 1/5 period plus half the exposure since its midpoint.
       Solve d = gap + 2*v*sqrt(d/360) for the larger root. */
    int32_t gap = distance + (speed*(16 + 5*(int)duration) + 40)/80;
    uint64_t s = root((int64_t)speed*speed + (int64_t)360*gap*XNE_UNIT);
    /* gap < 285, s < 327. Divide by 180*Q in two steps to avoid a
       64-bit division helper. The intermediate is below 2^32. */
    uint64_t product = speed*(speed+s) + 90*XNE_UNIT;
    int32_t lead = gap + (uint32_t)(product >> 21)/45u;
    if (lead > 256*XNE_UNIT) lead = 256*XNE_UNIT;
    return lead < room ? lead : room;
}

unsigned xne_pursue(xne_pursuit *t, uint32_t frame, uint32_t subject,
                    unsigned pose, int32_t position, unsigned duration,
                    const uint8_t *pair, unsigned bytes, int32_t *delta) {
    if (!t) return 0;
    uint32_t gap = frame - t->phase.last_frame;
    if (!delta || position < 0 || position > XNE_LIMIT) pair = 0;
    int16_t error;
    unsigned used = xne_phase_observe(&t->phase, frame, subject, pose, duration,
                                      pair, bytes, &error);
    /* Keep velocity only through the first available settled exposure.
       A silent drop must have the same effect as an explicit lost pair. */
    int prior = used == 1 && subject == t->subject;
    if (prior && pose != t->pose) {
        int32_t travel = position - t->position;
        if (travel < 0) travel = -travel;
        /* Pause profile: a short exposure ending two periods later fits
           if .2 + 2*sqrt(travel/360) + .25 <= 2 - .125. Floor the
           inclusive cutoff 90*(57/40)^2 in Q19 at compile time. */
        const int32_t cutoff = (90LL*57*57*XNE_UNIT)/(40*40);
        prior = travel > 32*XNE_UNIT && travel <= 256*XNE_UNIT &&
                gap == (travel <= cutoff ? 2u : 3u);
    } else {
        prior = prior && gap == 1 && position == t->position;
    }
    int check = prior && pose == t->pose ? t->check : 0;
    t->check = 0;
    t->subject = used == 1 ? subject : 0;
    if (!used) return 0;

    int32_t target = position + error*XNE_UNIT;
    int32_t change = prior ? target - t->target : 0;
    int elapsed = prior ? 16*(int)gap + (int)t->duration - (int)duration : 16;
    int32_t residual = t->target - position;
    if (prior && elapsed == 16 && residual >= -32*XNE_UNIT && residual <= 32*XNE_UNIT)
        change = (change + error*XNE_UNIT)/2;
    t->duration = duration;
    t->pose = pose;
    t->position = position;
    t->target = target;

    int small = error >= -32 && error <= 32;
    if (small) {
        int16_t fine;
        if (!xne_fine(pair, bytes, &fine) && (fine < -32 || fine > 32) && fine*error > 0) {
            if (check && fine-check >= -16 && fine-check <= 16) error = fine;
            else t->check = fine;
        }
    }
    int sign = error < 0 ? -1 : 1;
    int32_t room = sign > 0 ? XNE_LIMIT-position : position;
    int32_t distance = sign*error*XNE_UNIT;
    if (distance > room) distance = room;
    if (distance > 256*XNE_UNIT) distance = 256*XNE_UNIT;
    if (distance <= 32*XNE_UNIT) distance = 0;
    else if (prior && !small)
        distance = project(distance, room, sign*change, elapsed, duration);
    *delta = sign*distance;
    return used;
}

int xne_near_focus(const uint8_t *pair, unsigned bytes, int16_t *residual) {
    int16_t fine, phase;
    /* The cheaper gradient check can rule out a candidate first. */
    if (!residual || xne_fine(pair, bytes, &fine) || fine < -16 || fine > 16) return 0;
    if (xne_phase(pair, bytes, 0, 0, &phase) &&
        xne_phase(pair, bytes, 1, 0, &phase)) return 0;
    if (phase < -32 || phase > 32) return 0;
    *residual = fine;
    return 1;
}
