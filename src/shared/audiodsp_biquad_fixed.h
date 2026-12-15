// Fixed biquad arithmetic for synthio and the graph's LPG and ROTARY.
// CircuitPython omits audiodsp_biquad.c. Keep these helpers free of double libm.
// SPDX-License-Identifier: MIT

#pragma once

#include "shared/audiodsp_biquad.h"
#include "shared/audiodsp_rbj.h"
#include "shared/audiodsp_trig.h"

#include <stdbool.h>

#define CP_BIQUAD_STATE_MAX (32767 * (1 << AUDIODSP_BIQUAD_STATE_SHIFT))
#define CP_BIQUAD_STATE_MIN (-32768 * (1 << AUDIODSP_BIQUAD_STATE_SHIFT))

static inline double fixed_biquad_w0(double frequency, uint32_t sample_rate) {
    // A multiply by a reciprocal, matching synthio_global_W_scale exactly.
    // `frequency * (2 * PI) / sample_rate` differs in the last bits, and
    // rounding the coefficients turns that into different ones.
    double reciprocal = 1.0 / sample_rate;
    return frequency * ((2 * AUDIODSP_PI) * reciprocal);
}

// Sine and cosine of theta, evaluated together. theta is the filter's angle
// 2 * pi * f / sample_rate, which is in [0, pi] up to Nyquist.
//
// Reflect into [0, pi / 2] (sin(pi - t) = sin(t), cos(pi - t) = -cos(t)), then
// into [0, pi / 4] by swapping the two (sin(pi / 2 - t) = cos(t)). On that
// interval a four-term polynomial for each, fitted to minimise the worst-case
// error, is accurate to the last bit or two of a float.
static inline void fixed_biquad_sincos(double theta, audiodsp_sincos_t *result) {
    bool negate_cos = theta > (AUDIODSP_PI / 2);
    double t = negate_cos ? (AUDIODSP_PI - theta) : theta;
    bool swap = t > (AUDIODSP_PI / 4);
    if (swap) {
        t = (AUDIODSP_PI / 2) - t;
    }
    double t2 = t * t;
    double s = t * (1 + t2 * (-0.16666651 + t2 * (0.0083319786 + t2 * -0.00019495635)));
    double c = 1 + t2 * (-0.5 + t2 * (0.041666647 + t2 * (-0.0013887368 + t2 * 0.000024438452)));
    double sin_theta = swap ? c : s;
    double cos_theta = swap ? s : c;
    result->s = sin_theta;
    result->c = negate_cos ? -cos_theta : cos_theta;
}

static inline double fixed_biquad_normalize(audiodsp_rbj_coefficients_t *rbj,
    int mode, double w0, double Q, double A, double root) {
    audiodsp_sincos_t sc;
    fixed_biquad_sincos(w0, &sc);
    return audiodsp_rbj_normalize(rbj, mode, sc.c, sc.s / (2 * Q), A, root);
}

// The wheel supplies its own shelf root and needs a0 to detect division by
// zero. Evaluate the polynomial in audiodsp_biquad.c with contraction off.
double audiodsp_biquad_cp_normalize(audiodsp_rbj_coefficients_t *rbj,
    int mode, double w0, double Q, double A, double root);

// Near 0 Hz a biquad turns each unit of feedback error into thousands of
// units of output. Keep the extra bits in y until after saving the history.
// Up to 30 fractional coefficient bits make the sum a 64-bit calculation.
static inline int32_t fixed_biquad_sample(
    const audiodsp_biquad_cp_coefficients_t *c,
    audiodsp_biquad_state_t *state, int32_t input) {
    int64_t acc = ((int64_t)c->b0 * input + (int64_t)c->b1 * state->x[0]
        + (int64_t)c->b2 * state->x[1]) * (1 << AUDIODSP_BIQUAD_STATE_SHIFT)
        - (int64_t)c->a1 * state->y[0] - (int64_t)c->a2 * state->y[1];
    acc = (acc + ((int64_t)1 << (c->shift - 1))) >> c->shift;
    if (acc > CP_BIQUAD_STATE_MAX) {
        acc = CP_BIQUAD_STATE_MAX;
    } else if (acc < CP_BIQUAD_STATE_MIN) {
        acc = CP_BIQUAD_STATE_MIN;
    }
    state->x[1] = state->x[0];
    state->x[0] = input;
    state->y[1] = state->y[0];
    state->y[0] = (int32_t)acc;
    return (state->y[0] + (1 << (AUDIODSP_BIQUAD_STATE_SHIFT - 1))) >> AUDIODSP_BIQUAD_STATE_SHIFT;
}
