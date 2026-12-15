// SPDX-License-Identifier: MIT

#include "shared/audiodsp_fp_contract.h"

#include "shared/audiodsp_biquad.h"

#include "shared/audiodsp_biquad_fixed.h"

#include <math.h>
#include <stdint.h>
#include <string.h>

static double fast_sqrt(double input) {
    float number = (float)input;
    union { float f; uint32_t i; } value = {.f = number};
    value.i = 0x5f3759df - (value.i >> 1);
    value.f *= 1.5F - (number * 0.5F * value.f * value.f);
    return input * (double)value.f;
}

void audiodsp_biquad_reset(audiodsp_biquad_state_t *state) {
    // Upstream writes `memset(&st->x, 0, 4 * sizeof(int16_t))` over a struct
    // of four int32_t -- eight bytes of sixteen. It clears `x` and leaves `y`,
    // the feedback memory, so a filter that has been reset carries on
    // recursing on the previous audio: fed silence, it plays a decaying burst
    // of whatever was there before, at -1.3 dBFS for a low-pass. Both callers
    // (a note starting, and a chain's reset_buffer) mean a full reset.
    //
    // The fifth approved deviation from the oracle. Reported upstream.
    memset(state, 0, sizeof(*state));
}

// This follows shared-module/synthio/Biquad.c as of CircuitPython main ae47a3f15d,
// which is ahead of the pinned 11.0.0-alpha.2 in two commits from
// adafruit/circuitpython#11679 (taken in upstream's words, ahead of the pin;
// docs/dev/upstream-and-parity.md):
//
//   * 24546b7d1d: fast_sincos() reflects the angle into [0, pi/4] and
//     evaluates a minimax polynomial there, where it used to extrapolate one
//     fit over [0, pi/2] all the way to Nyquist.
//   * 0a7df85004: the coefficients have as many fractional bits as the
//     largest of them leaves room for (up to 30), the feedback state keeps
//     BIQUAD_STATE_SHIFT bits below the sample, the sum of products is an
//     int64_t, and the result rounds to nearest. The old Q15 sum rounded every
//     negative result one count high, so a 200 Hz shelf at A = 1.0 settled
//     371 counts off zero in silence (audiodsp#310).
//
// Both are departures from the pinned oracle until the pin moves to a release
// that contains them.
#define CP_BIQUAD_MAX_SHIFT (30)

static int32_t cp_scale(double arg, int shift) {
    double scaled = round(ldexp(arg, shift));
    // cp_choose_shift() leaves room for this; the clamp is so that a
    // rounding tick at the very top of the range cannot wrap the sign.
    if (scaled >= 2147483648.0) {
        return INT32_MAX;
    }
    if (scaled <= -2147483648.0) {
        return INT32_MIN;
    }
    return (int32_t)scaled;
}

// The most fractional bits that all five coefficients can share and still fit
// in an int32_t, up to CP_BIQUAD_MAX_SHIFT. A plain low-pass tops out just
// under 2 (that is a1) and gets 30; a shelf with 24 dB of gain reaches almost
// 32 and gets 26.
static int cp_choose_shift(const double *coefficients, size_t count) {
    double largest = 1;
    for (size_t i = 0; i < count; i++) {
        double magnitude = fabs(coefficients[i]);
        if (magnitude > largest) {
            largest = magnitude;
        }
    }
    int exponent;
    frexp(largest, &exponent); // largest < 2 ** exponent
    int shift = 31 - exponent;
    if (shift > CP_BIQUAD_MAX_SHIFT) {
        shift = CP_BIQUAD_MAX_SHIFT;
    }
    // The rounding term in the filter needs at least one bit.
    return shift < 1 ? 1 : shift;
}

void audiodsp_biquad_cp_init(audiodsp_biquad_cp_coefficients_t *coefficients) {
    coefficients->a1 = coefficients->a2 = 0;
    coefficients->b1 = coefficients->b2 = 0;
    coefficients->shift = AUDIODSP_BIQUAD_CP_DEFAULT_SHIFT;
    coefficients->b0 = 1 << AUDIODSP_BIQUAD_CP_DEFAULT_SHIFT;
}

double audiodsp_biquad_cp_w0(double frequency, uint32_t sample_rate) {
    return fixed_biquad_w0(frequency, sample_rate);
}

double audiodsp_biquad_cp_normalize(audiodsp_rbj_coefficients_t *rbj,
    int mode, double w0, double Q, double A, double root) {
    return fixed_biquad_normalize(rbj, mode, w0, Q, A, root);
}

void audiodsp_biquad_cp_configure(audiodsp_biquad_cp_coefficients_t *coefficients,
    int mode, double W0, double Q, double A) {
    double root = mode >= AUDIODSP_RBJ_LOW_SHELF ? fast_sqrt(A) : 0;
    audiodsp_rbj_coefficients_t rbj;
    fixed_biquad_normalize(&rbj, mode, W0, Q, A, root);

    double values[] = {rbj.a1, rbj.a2, rbj.b0, rbj.b1, rbj.b2};
    int shift = cp_choose_shift(values, sizeof(values) / sizeof(values[0]));
    coefficients->shift = shift;
    coefficients->a1 = cp_scale(rbj.a1, shift);
    coefficients->a2 = cp_scale(rbj.a2, shift);
    coefficients->b0 = cp_scale(rbj.b0, shift);
    coefficients->b1 = cp_scale(rbj.b1, shift);
    coefficients->b2 = cp_scale(rbj.b2, shift);
}

int32_t audiodsp_biquad_cp_sample(
    const audiodsp_biquad_cp_coefficients_t *coefficients,
    audiodsp_biquad_state_t *state, int32_t input) {
    return fixed_biquad_sample(coefficients, state, input);
}

void audiodsp_biquad_cp_process(
    const audiodsp_biquad_cp_coefficients_t *coefficients,
    audiodsp_biquad_state_t *state, int32_t *buffer, size_t sample_count) {
    const audiodsp_biquad_cp_coefficients_t taps = *coefficients;
    audiodsp_biquad_state_t history = *state;
    for (size_t n = sample_count; n; --n, ++buffer) {
        *buffer = fixed_biquad_sample(&taps, &history, *buffer);
    }
    *state = history;
}
