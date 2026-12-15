// Float arithmetic shared by FeedbackDelay and Tank.
// SPDX-License-Identifier: MIT

#pragma once

#include <math.h>
#include <stdbool.h>
#include <stdint.h>

#define AUDIODSP_SPACE_PI 3.14159265358979323846f

static inline float space_clampf(float value, float low, float high) {
    if (value < low) {
        return low;
    }
    if (value > high) {
        return high;
    }
    return value;
}

// Clamp the offset in the caller. Tank can read back length - 1 frames,
// while FeedbackDelay stops at length - 2. FeedbackDelay computes the
// position once for both stereo lanes.
typedef struct {
    uint32_t near_frame;
    uint32_t far_frame;
    float fraction;
} space_tap_t;

static inline space_tap_t space_tap_position(uint32_t write, uint32_t length,
    float offset) {
    const uint32_t whole = (uint32_t)offset;
    space_tap_t tap;
    tap.fraction = offset - (float)whole;
    tap.near_frame = (write + length - whole) % length;
    tap.far_frame = (tap.near_frame + length - 1u) % length;
    return tap;
}

static inline float space_read_tap(const int16_t *lane, const space_tap_t *tap) {
    const float near_sample = (float)lane[tap->near_frame];
    return near_sample +
        tap->fraction * ((float)lane[tap->far_frame] - near_sample);
}

// 1 - exp(-2*pi*fc/fs): the one-pole coefficient for the loop filters. Zero
// means "no filter", which is why a cutoff of zero has to fall out here
// rather than being special-cased in the loop.
static inline float space_one_pole_coefficient(float hz, uint32_t sample_rate) {
    if (hz <= 0.0f || sample_rate == 0) {
        return 0.0f;
    }
    float coefficient =
        1.0f - expf(-2.0f * AUDIODSP_SPACE_PI * hz / (float)sample_rate);
    return space_clampf(coefficient, 0.0f, 1.0f);
}

// The cubic is odd-symmetric, so it adds a third harmonic and no second.
static inline float space_soft_clip(float value, float drive) {
    const float normalized = space_clampf(value * (1.0f / 32768.0f), -1.0f, 1.0f);
    return 32768.0f *
        (normalized - drive * normalized * normalized * normalized / 3.0f);
}

static inline int16_t space_to_s16(float value) {
    if (value > 32767.0f) {
        return 32767;
    }
    if (value < -32768.0f) {
        return -32768;
    }
    return (int16_t)(value >= 0.0f ? value + 0.5f : value - 0.5f);
}

// When the lines are empty, filter state below this floor cannot
// contribute a sample. Clear it before the decay reaches denormals.
static inline bool space_below_floor(float value) {
    return (value < 0.0f ? -value : value) < (1.0f / 1024.0f);
}
