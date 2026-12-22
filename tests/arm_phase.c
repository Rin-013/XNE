/* SPDX-License-Identifier: GPL-3.0-only */
#include "phase.h"

enum { REJECT = INT16_MIN };
struct sample {
    unsigned bytes, pool, weak;
    int expected;
    const uint8_t *data;
};
#include "phase_cases.h"

int xne_test_phase(void) {
    int16_t result = REJECT;
    const uint8_t *p = cases[0].data;
    if (xne_phase(0, XNE_PAIR_BYTES, 0, 0, &result) != -1 ||
        xne_phase(p, XNE_PAIR_BYTES, 0, 0, 0) != -1 ||
        xne_phase(p, XNE_PAIR_BYTES-1, 0, 0, &result) != -1 ||
        xne_phase(p, XNE_PAIR_BYTES, 2, 0, &result) != -1 ||
        xne_phase(p, XNE_PAIR_BYTES, 0, 1, &result) != -1 ||
        result != REJECT) return 1;
    for (unsigned i = 0; i < sizeof(cases)/sizeof(*cases); ++i) {
        const struct sample *s = &cases[i];
        result = REJECT;
        int rc = xne_phase(s->data, s->bytes, s->pool, s->weak, &result);
        if (rc != (s->expected == REJECT ? -1 : 0) || result != s->expected)
            return (int)i + 2;
    }
    return 0;
}

#ifdef XNE_TEST_MAIN
int main(void) { return xne_test_phase(); }
#endif
