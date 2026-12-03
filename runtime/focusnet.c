/* SPDX-License-Identifier: GPL-3.0-only */
#include "focusnet.h"
#include <stddef.h>

static int64_t rounded_shift(int64_t v, unsigned s) {
    if (!s) return v;
    const int64_t half = INT64_C(1) << (s-1);
    return v >= 0 ? (v+half) >> s : -(((-v)+half) >> s);
}
static int16_t sat16(int64_t x) {
    if (x > INT16_MAX) return INT16_MAX;
    if (x < INT16_MIN) return INT16_MIN;
    return (int16_t)x;
}
static void dense(const int16_t *x, const int8_t *w, const int32_t *b,
                  unsigned ni, unsigned no, unsigned shift, int relu, int16_t *y) {
    for (unsigned i=0; i<no; ++i) {
        int64_t acc = (int64_t)b[i] * (INT64_C(1) << shift);
        for (unsigned j=0; j<ni; ++j) acc += (int32_t)x[j] * w[i*ni+j];
        int64_t v = rounded_shift(acc,shift);
        y[i] = sat16(relu && v<0 ? 0 : v);
    }
}
static uint16_t sigmoid(int16_t x) {
    static const uint16_t lut[33] = {1, 2, 4, 6, 10, 17, 27, 45, 74, 120, 194, 311, 488, 747, 1102, 1546, 2048, 2550, 2994, 3349, 3608, 3785, 3902, 3976, 4022, 4051, 4069, 4079, 4086, 4090, 4092, 4094, 4095};
    const uint32_t pos = (uint32_t)((int32_t)x + 32768);
    const uint32_t i = pos / 2048, frac = pos % 2048;
    return (uint16_t)((lut[i]*(2048-frac)+lut[i+1]*frac+1024)/2048);
}
int xne_predict(const xne_focusnet *m, const int16_t x[4], uint16_t *y) {
    if (!m || !x || !y || m->shift[0]>15 || m->shift[1]>15 || m->shift[2]>15)
        return -1;
    int16_t a[16], b[16], z[1];
    dense(x,m->w0,m->b0,4,16,m->shift[0],1,a);
    dense(a,m->w1,m->b1,16,16,m->shift[1],1,b);
    dense(b,m->w2,m->b2,16,1,m->shift[2],0,z);
    *y = sigmoid(z[0]);
    return 0;
}
