// SPDX-License-Identifier: MIT

#pragma once

// In synthio.FilterMode order.
enum {
    AUDIODSP_RBJ_LOW_PASS = 0,
    AUDIODSP_RBJ_HIGH_PASS = 1,
    AUDIODSP_RBJ_BAND_PASS = 2,
    AUDIODSP_RBJ_NOTCH = 3,
    AUDIODSP_RBJ_PEAKING_EQ = 4,
    AUDIODSP_RBJ_LOW_SHELF = 5,
    AUDIODSP_RBJ_HIGH_SHELF = 6,
};

typedef struct {
    double a1, a2, b0, b1, b2;
} audiodsp_rbj_coefficients_t;

// Each filter supplies its own cosine, alpha = sin(W0) / (2 * Q), amplitude
// and (for shelves) square root of that amplitude. Keep all five normalized
// coefficients in double until the caller chooses how to round them.
// Return the original a0 so Python can preserve its division-by-zero error.
double audiodsp_rbj_normalize(audiodsp_rbj_coefficients_t *result,
    int mode, double cosine, double alpha, double A, double root);
