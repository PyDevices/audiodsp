// SPDX-License-Identifier: MIT

#include "shared/audiodsp_fp_contract.h"

#include "shared/audiodsp_rbj.h"

double audiodsp_rbj_normalize(audiodsp_rbj_coefficients_t *result,
    int mode, double cosine, double alpha, double A, double root) {
    double a0, a1, a2, b0, b1, b2;
    if (mode < AUDIODSP_RBJ_PEAKING_EQ) {
        a0 = 1 + alpha;
        a1 = -2 * cosine;
        a2 = 1 - alpha;
        if (mode == AUDIODSP_RBJ_LOW_PASS) {
            b2 = b0 = (1 - cosine) * .5;
            b1 = 1 - cosine;
        } else if (mode == AUDIODSP_RBJ_HIGH_PASS) {
            b2 = b0 = (1 + cosine) * .5;
            b1 = -(1 + cosine);
        } else if (mode == AUDIODSP_RBJ_BAND_PASS) {
            b0 = alpha;
            b1 = 0;
            b2 = -b0;
        } else {
            b0 = 1;
            b1 = -2 * cosine;
            b2 = 1;
        }
    } else if (mode == AUDIODSP_RBJ_PEAKING_EQ) {
        // The minus in b2 keeps the peaking filter at unity gain at DC
        // (docs/dev/upstream-record.md: Peaking EQ computed b2 with the wrong sign).
        b0 = 1 + alpha * A;
        b1 = -2 * cosine;
        b2 = 1 - alpha * A;
        a0 = 1 + alpha / A;
        a1 = -2 * cosine;
        a2 = 1 - alpha / A;
    } else if (mode == AUDIODSP_RBJ_LOW_SHELF) {
        b0 = A * ((A + 1) - (A - 1) * cosine + 2 * root * alpha);
        b1 = 2 * A * ((A - 1) - (A + 1) * cosine);
        b2 = A * ((A + 1) - (A - 1) * cosine - 2 * root * alpha);
        a0 = (A + 1) + (A - 1) * cosine + 2 * root * alpha;
        a1 = -2 * ((A - 1) + (A + 1) * cosine);
        a2 = (A + 1) + (A - 1) * cosine - 2 * root * alpha;
    } else {
        b0 = A * ((A + 1) + (A - 1) * cosine + 2 * root * alpha);
        b1 = -2 * A * ((A - 1) + (A + 1) * cosine);
        b2 = A * ((A + 1) + (A - 1) * cosine - 2 * root * alpha);
        a0 = (A + 1) - (A - 1) * cosine + 2 * root * alpha;
        a1 = 2 * ((A - 1) - (A + 1) * cosine);
        a2 = (A + 1) - (A - 1) * cosine - 2 * root * alpha;
    }
    const double reciprocal = 1 / a0;
    result->a1 = a1 * reciprocal;
    result->a2 = a2 * reciprocal;
    result->b0 = b0 * reciprocal;
    result->b1 = b1 * reciprocal;
    result->b2 = b2 * reciprocal;
    return a0;
}
