/* SPDX-License-Identifier: GPL-3.0-only */
#include "weights.h"
#include <inttypes.h>
#include <stdio.h>

int main(void) {
    uint16_t y = 123;
    int16_t x[4] = {0};
    xne_focusnet bad = XNE_MODEL;
    bad.shift[1] = 16;
    if (xne_predict_motion(NULL, x, &y) != -1 ||
        xne_predict_motion(&bad, x, &y) != -1 ||
        xne_predict_motion(&XNE_MODEL, NULL, &y) != -1 ||
        xne_predict_motion(&XNE_MODEL, x, NULL) != -1 || y != 123) return 1;

    const int16_t invalid[][4] = {
        {-1,0,0,0}, {4097,0,0,0}, {0,-4097,0,0},
        {0,0,4097,0}, {0,0,0,-1}, {0,-32768,-32768,0}
    };
    for (unsigned i = 0; i < sizeof(invalid)/sizeof(invalid[0]); i++)
        if (xne_predict_motion(&XNE_MODEL, invalid[i], &y) != -1 || y != 123) return 2;

    for (int pos = 0; pos <= 4096; pos++) {
        for (int horizon = 1605; horizon <= 1919; horizon += 314) {
            int16_t stationary[4] = {(int16_t)pos, 0, 0, (int16_t)horizon};
            if (xne_predict_motion(&XNE_MODEL, stationary, &y) || y != pos) return 3;
        }
    }
    for (;;) {
        int count = scanf("%" SCNd16 " %" SCNd16 " %" SCNd16 " %" SCNd16,
                          x, x+1, x+2, x+3);
        if (count == EOF) return 0;
        if (count != 4 || xne_predict_motion(&XNE_MODEL, x, &y)) return 4;
        printf("%u\n", (unsigned)y);
    }
}
