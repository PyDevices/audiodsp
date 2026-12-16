// Runtime-neutral band-limited oscillator. See audiodsp_oscillator.h.
// SPDX-License-Identifier: MIT

#include "shared/audiodsp_fp_contract.h"
#include "shared/audiodsp_hot.h"

#include "shared/audiodsp_oscillator.h"
#include "shared/audiodsp_exp2.h"

#include <stdbool.h>
#include <stddef.h>
#include <string.h>

enum { SAW = 0, PULSE = 1, TRIANGLE = 2, SINE = 3 };

#define TWO_PI 6.28318530717958647692f
#define PW_MIN 0.05f
#define PW_MAX 0.95f

void audiodsp_oscillator_config_init(audiodsp_oscillator_config_t *config,
    uint32_t sample_rate) {
    config->sample_rate = sample_rate < 1u ? 1u : sample_rate;
    config->channel_count = 1;
    config->frequency = 440.0f;
    config->pulse_width = 0.5f;
    config->level = 1.0f;
    config->pitch_octaves = 10.0f;
    config->fm_depth = 0.0f;
    config->pwm_depth = 0.5f;
    config->waveform[0] = AUDIODSP_OSCILLATOR_SAW;
    config->waveform[1] = AUDIODSP_OSCILLATOR_SAW;
    audiodsp_oscillator_config_finish(config);
}

void audiodsp_oscillator_set_channel_count(
    audiodsp_oscillator_config_t *config, uint32_t channel_count) {
    config->channel_count = channel_count == 2u ? 2u : 1u;
}

static uint8_t to_waveform(float value) {
    if (!(value > 0.0f)) {
        return 0;
    }
    if (value >= (float)AUDIODSP_OSCILLATOR_WAVES) {
        return AUDIODSP_OSCILLATOR_WAVES;
    }
    return (uint8_t)value;
}

void audiodsp_oscillator_configure(audiodsp_oscillator_config_t *config,
    audiodsp_oscillator_option_t option, float value) {
    switch (option) {
        case AUDIODSP_OSCILLATOR_OPT_FREQUENCY:
            config->frequency = value;
            break;
        case AUDIODSP_OSCILLATOR_OPT_WAVEFORM:
            config->waveform[0] = to_waveform(value);
            break;
        case AUDIODSP_OSCILLATOR_OPT_WAVEFORM_RIGHT:
            config->waveform[1] = to_waveform(value);
            break;
        case AUDIODSP_OSCILLATOR_OPT_PULSE_WIDTH:
            config->pulse_width = value;
            break;
        case AUDIODSP_OSCILLATOR_OPT_LEVEL:
            config->level = value;
            break;
        case AUDIODSP_OSCILLATOR_OPT_PITCH_OCTAVES:
            config->pitch_octaves = value;
            break;
        case AUDIODSP_OSCILLATOR_OPT_FM_DEPTH:
            config->fm_depth = value;
            break;
        case AUDIODSP_OSCILLATOR_OPT_PWM_DEPTH:
            config->pwm_depth = value;
            break;
        default:
            break;
    }
}

static float clampf(float value, float low, float high) {
    if (!(value >= low)) {
        return low;
    }
    return value > high ? high : value;
}

void audiodsp_oscillator_config_finish(audiodsp_oscillator_config_t *config) {
    const float rate = (float)config->sample_rate;
    const float inv_rate = 1.0f / rate;
    config->inv_rate = inv_rate;
    config->dt_min = 0.1f * inv_rate;
    config->dt_max = 0.49f;
    config->base_dt = clampf(config->frequency * inv_rate, config->dt_min,
        config->dt_max);
    config->pulse_width = clampf(config->pulse_width, PW_MIN, PW_MAX);
    config->pitch_scale = config->pitch_octaves * (1.0f / 32768.0f);
    config->fm_scale = config->fm_depth * inv_rate * (1.0f / 32768.0f);
    config->pwm_scale = config->pwm_depth * (1.0f / 32768.0f);
    config->gain = config->level * 32768.0f;
    config->waves = config->waveform[0];
    if (config->channel_count == 2u) {
        config->waves |= config->waveform[1];
    }
}

static void reset_pending(audiodsp_oscillator_state_t *state) {
    // Every waveform's value at phase 0: the saw and the triangle at the
    // bottom, the pulse high, the sine at zero.
    state->pending[SAW] = -1.0f;
    state->pending[PULSE] = 1.0f;
    state->pending[TRIANGLE] = -1.0f;
    state->pending[SINE] = 0.0f;
}

void audiodsp_oscillator_state_init(audiodsp_oscillator_state_t *state) {
    state->pitch_last = INT32_MIN;
    state->pitch_scale = 0.0f;
    state->pitch_ratio = 1.0f;
    audiodsp_oscillator_reset(state);
}

void audiodsp_oscillator_reset(audiodsp_oscillator_state_t *state) {
    state->phase = 0.0f;
    state->sync_last = 0.0f;
    state->pulse_high = 1;
    reset_pending(state);
}

// sin(2 pi phase) for phase in [0, 1), deterministic for the same reason.
// Folded into a quarter either side of zero, then an odd series to the
// eleventh power.
AUDIODSP_GRAPH_HOT
static float sin_cycle(float phase) {
    float y;
    if (phase < 0.25f) {
        y = phase;
    } else if (phase < 0.75f) {
        y = 0.5f - phase;
    } else {
        y = phase - 1.0f;
    }
    const float x = y * TWO_PI;
    const float x2 = x * x;
    return x * (1.0f + x2 * (-1.0f / 6.0f + x2 * (1.0f / 120.0f
        + x2 * (-1.0f / 5040.0f + x2 * (1.0f / 362880.0f
        + x2 * (-1.0f / 39916800.0f))))));
}

static float triangle_at(float phase) {
    return phase < 0.5f ? 4.0f * phase - 1.0f : 3.0f - 4.0f * phase;
}

// A step of `height` that happened `t` samples before the sample being
// computed (0 <= t <= 1): half of the PolyBLEP residual goes on the sample
// before the step, half on the one after.
static void blep(float *before, float *after, float height, float t) {
    const float u = 1.0f - t;
    *before += height * 0.5f * t * t;
    *after -= height * 0.5f * u * u;
}

// A change of `slope` (in units per sample) at the same place: the integral
// of the residual above.
static void blamp(float *before, float *after, float slope, float t) {
    const float u = 1.0f - t;
    *before += slope * (1.0f / 6.0f) * t * t * t;
    *after += slope * (1.0f / 6.0f) * u * u * u;
}

static float clamp_t(float t) {
    return t < 0.0f ? 0.0f : (t > 1.0f ? 1.0f : t);
}

// 1 / dt, worked out the first time an event needs it. `*inv_dt` is 0 until
// then: a sample with no event in it, which is most of them, never divides.
static float seg_inv_dt(float dt, float *inv_dt) {
    if (*inv_dt == 0.0f) {
        *inv_dt = 1.0f / dt;
    }
    return *inv_dt;
}

// Advances `*phase` to `end` (unwrapped, so at most one reset), placing the
// events crossed on the way. `offset` is how many samples the segment ends
// before the sample being computed.
AUDIODSP_GRAPH_HOT
static void run_segment(audiodsp_oscillator_state_t *state, float *next,
    uint8_t waves, float *phase, float end, float dt, float *inv_dt, float pw,
    float offset) {
    float *cur = state->pending;
    float start = *phase;
    for (;;) {
        if (state->pulse_high && end >= pw) {
            const float at = start > pw ? start : pw;
            if (waves & AUDIODSP_OSCILLATOR_PULSE) {
                blep(&cur[PULSE], &next[PULSE], -2.0f,
                    clamp_t(offset + (end - at) * seg_inv_dt(dt, inv_dt)));
            }
            state->pulse_high = 0;
        }
        if ((waves & AUDIODSP_OSCILLATOR_TRIANGLE) && start < 0.5f &&
            end >= 0.5f) {
            blamp(&cur[TRIANGLE], &next[TRIANGLE], -8.0f * dt,
                clamp_t(offset + (end - 0.5f) * seg_inv_dt(dt, inv_dt)));
        }
        if (end < 1.0f) {
            break;
        }
        end -= 1.0f;
        // Only the saw, the pulse and the triangle place anything at the
        // wrap.
        const bool edges = (waves & (AUDIODSP_OSCILLATOR_SAW |
            AUDIODSP_OSCILLATOR_TRIANGLE)) ||
            (!state->pulse_high && (waves & AUDIODSP_OSCILLATOR_PULSE));
        const float t = edges
            ? clamp_t(offset + end * seg_inv_dt(dt, inv_dt)) : 0.0f;
        if (waves & AUDIODSP_OSCILLATOR_SAW) {
            blep(&cur[SAW], &next[SAW], -2.0f, t);
        }
        if (!state->pulse_high) {
            if (waves & AUDIODSP_OSCILLATOR_PULSE) {
                blep(&cur[PULSE], &next[PULSE], 2.0f, t);
            }
            state->pulse_high = 1;
        }
        if (waves & AUDIODSP_OSCILLATOR_TRIANGLE) {
            blamp(&cur[TRIANGLE], &next[TRIANGLE], 8.0f * dt, t);
        }
        start = 0.0f;
    }
    *phase = end;
}

// A hard sync `t` samples before the sample being computed: every waveform
// jumps from where it was to its value at phase 0, and the triangle and sine
// also turn a corner.
static void sync_reset(audiodsp_oscillator_state_t *state, float *next,
    uint8_t waves, float at, float dt, float t) {
    float *cur = state->pending;
    if (waves & AUDIODSP_OSCILLATOR_SAW) {
        blep(&cur[SAW], &next[SAW], -2.0f * at, t);
    }
    if (!state->pulse_high) {
        if (waves & AUDIODSP_OSCILLATOR_PULSE) {
            blep(&cur[PULSE], &next[PULSE], 2.0f, t);
        }
        state->pulse_high = 1;
    }
    if (waves & AUDIODSP_OSCILLATOR_TRIANGLE) {
        blep(&cur[TRIANGLE], &next[TRIANGLE], -1.0f - triangle_at(at), t);
        if (at >= 0.5f) {
            blamp(&cur[TRIANGLE], &next[TRIANGLE], 8.0f * dt, t);
        }
    }
    if (waves & AUDIODSP_OSCILLATOR_SINE) {
        float quarter = at + 0.25f;
        if (quarter >= 1.0f) {
            quarter -= 1.0f;
        }
        blep(&cur[SINE], &next[SINE], -sin_cycle(at), t);
        blamp(&cur[SINE], &next[SINE],
            TWO_PI * dt * (1.0f - sin_cycle(quarter)), t);
    }
}

// Inline: called, as the compiler chose to, it was a call a sample.
#if defined(__GNUC__) || defined(__clang__)
static inline __attribute__((always_inline))
#else
static inline
#endif
int16_t to_s16(float value) {
    if (value > 32767.0f) {
        return 32767;
    }
    if (value < -32768.0f) {
        return -32768;
    }
    return (int16_t)(value >= 0.0f ? value + 0.5f : value - 0.5f);
}

static float mix_waves(const float *values, uint8_t waves) {
    float sum = 0.0f;
    if (waves & AUDIODSP_OSCILLATOR_SAW) {
        sum += values[SAW];
    }
    if (waves & AUDIODSP_OSCILLATOR_PULSE) {
        sum += values[PULSE];
    }
    if (waves & AUDIODSP_OSCILLATOR_TRIANGLE) {
        sum += values[TRIANGLE];
    }
    if (waves & AUDIODSP_OSCILLATOR_SINE) {
        sum += values[SINE];
    }
    return sum;
}

// One sample of a free-running oscillator: the loop below with no inputs.
AUDIODSP_GRAPH_HOT
static void free_step(const audiodsp_oscillator_config_t *config,
    audiodsp_oscillator_state_t *state, int16_t *out, uint32_t channels,
    float *phase, float dt, float inv_dt, float pw) {
    const uint8_t waves = config->waves;
    float next[4] = { 0.0f, 0.0f, 0.0f, 0.0f };
    run_segment(state, next, waves, phase, *phase + dt, dt, &inv_dt, pw, 0.0f);
    if (waves & AUDIODSP_OSCILLATOR_SAW) {
        next[SAW] += 2.0f * *phase - 1.0f;
    }
    if (waves & AUDIODSP_OSCILLATOR_PULSE) {
        next[PULSE] += state->pulse_high ? 1.0f : -1.0f;
    }
    if (waves & AUDIODSP_OSCILLATOR_TRIANGLE) {
        next[TRIANGLE] += triangle_at(*phase);
    }
    if (waves & AUDIODSP_OSCILLATOR_SINE) {
        next[SINE] += sin_cycle(*phase);
    }
    float *cur = state->pending;
    out[0] = to_s16(mix_waves(cur, config->waveform[0]) * config->gain);
    if (channels == 2u) {
        out[1] = to_s16(mix_waves(cur, config->waveform[1]) * config->gain);
    }
    cur[SAW] = next[SAW];
    cur[PULSE] = next[PULSE];
    cur[TRIANGLE] = next[TRIANGLE];
    cur[SINE] = next[SINE];
}

// With nothing patched into it, an oscillator's step, its reciprocal and its
// pulse width hold for the whole block, so they are worked out once. The
// clamps the loop below applies each sample change nothing here:
// config_finish has already clamped the step and the pulse width to the same
// bounds. A mono pulse, as a metal bank's six are, writes the same sample
// every frame between two edges, so those frames only advance the phase; a
// frame with an edge, or the one just after it, takes the full step. Every
// sample comes out as the loop below would make it.
AUDIODSP_GRAPH_HOT
static void free_run(const audiodsp_oscillator_config_t *config,
    audiodsp_oscillator_state_t *state, int16_t *out, uint32_t frames,
    uint32_t channels) {
    const float dt = config->base_dt;
    const float inv_dt = 1.0f / dt;
    const float pw = config->pulse_width;
    float phase = state->phase;
    uint32_t i = 0;
    if (channels == 1u && config->waves == AUDIODSP_OSCILLATOR_PULSE &&
        config->waveform[0] == AUDIODSP_OSCILLATOR_PULSE && frames > 0u) {
        const float zero = 0.0f;
        const int16_t high = to_s16((zero + 1.0f) * config->gain);
        const int16_t low = to_s16((zero + -1.0f) * config->gain);
        while (i < frames) {
            const bool up = state->pulse_high != 0;
            if (state->pending[PULSE] == (up ? 1.0f : -1.0f)) {
                // The next edge: the fall at the pulse width while high, the
                // rise at the wrap while low.
                const float edge = up ? pw : 1.0f;
                const int16_t v = up ? high : low;
                while (i < frames) {
                    const float end = phase + dt;
                    if (end >= edge) {
                        break;
                    }
                    phase = end;
                    out[i++] = v;
                }
                if (i == frames) {
                    break;
                }
            }
            free_step(config, state, &out[i], 1u, &phase, dt, inv_dt, pw);
            ++i;
        }
        // The loop below leaves the waveforms not playing at zero.
        state->pending[SAW] = 0.0f;
        state->pending[TRIANGLE] = 0.0f;
        state->pending[SINE] = 0.0f;
    } else {
        for (; i < frames; ++i) {
            free_step(config, state, &out[i * channels], channels, &phase,
                dt, inv_dt, pw);
        }
    }
    state->phase = phase;
}

static inline float pitched_dt(const audiodsp_oscillator_config_t *config,
    audiodsp_oscillator_state_t *state, int32_t value) {
    if (value != state->pitch_last || config->pitch_scale != state->pitch_scale) {
        state->pitch_last = value;
        state->pitch_scale = config->pitch_scale;
        state->pitch_ratio = audiodsp_exp2_poly((float)value * config->pitch_scale);
    }
    return clampf(config->frequency * config->inv_rate * state->pitch_ratio,
        config->dt_min, config->dt_max);
}

// A sine without hard sync has no edge residuals. Only the sample at the
// final phase can carry into the next block. Keep the same phase additions,
// wraps, and pulse crossings in case another waveform is selected later.
AUDIODSP_GRAPH_HOT
static void silent_sine(const audiodsp_oscillator_config_t *config,
    audiodsp_oscillator_state_t *state, uint32_t frames,
    const int16_t *pitch, uint32_t stride) {
    float phase = state->phase;
    uint8_t high = state->pulse_high;
    const float pw = config->pulse_width;
    for (uint32_t frame = 0; frame < frames; ++frame) {
        const float dt = pitch == NULL ? config->base_dt :
            pitched_dt(config, state, pitch[frame * stride]);
        float end = phase + dt;
        if (end >= 1.0f) {
            end -= 1.0f;
            high = end < pw;
        } else if (end >= pw) {
            high = 0;
        }
        phase = end;
    }
    state->phase = phase;
    state->pulse_high = high;
    state->pending[SAW] = 0.0f;
    state->pending[PULSE] = 0.0f;
    state->pending[TRIANGLE] = 0.0f;
    state->pending[SINE] = 0.0f + sin_cycle(phase);
}

// A sine and nothing else, free-running or with only its pitch patched in.
// The loop below, sample for sample, without the events a
// sine never has. The phase still wraps where that loop wraps it, and the
// pulse's high/low state, which a sine does not read, still moves as it would,
// so a waveform switched on later starts from the same place.
AUDIODSP_GRAPH_HOT
static void render_sine(
    const audiodsp_oscillator_config_t *config,
    audiodsp_oscillator_state_t *state, int16_t *out, uint32_t frames,
    uint32_t channels, const int16_t *pitch, uint32_t stride) {
    const float gain = config->gain;
    const float pw = config->pulse_width;
    float phase = state->phase;
    uint8_t high = state->pulse_high;
    float *cur = state->pending;
    float sine = cur[SINE];
    for (uint32_t frame = 0; frame < frames; ++frame) {
        const float dt = pitch == NULL ? config->base_dt :
            pitched_dt(config, state, pitch[frame * stride]);
        float end = phase + dt;
        if (high && end >= pw) {
            high = 0;
        }
        if (!(end < 1.0f)) {
            end -= 1.0f;
            high = end >= pw ? 0 : 1;
        }
        phase = end;
        const int16_t v = to_s16((0.0f + sine) * gain);
        out[frame * channels] = v;
        if (channels == 2u) {
            out[frame * channels + 1u] = v;
        }
        sine = 0.0f + sin_cycle(phase);
    }
    cur[SAW] = 0.0f;
    cur[PULSE] = 0.0f;
    cur[TRIANGLE] = 0.0f;
    cur[SINE] = sine;
    state->pulse_high = high;
    state->phase = phase;
}

// Mono with a contiguous pitch wire. Convert CV to a step only when the
// pitch sample changes. Phase still advances through every rounded addition.
#if defined(__GNUC__)
__attribute__((always_inline))
#endif
static inline void render_mono_sine(
    const audiodsp_oscillator_config_t *config,
    audiodsp_oscillator_state_t *state, int16_t *out, uint32_t frames,
    const int16_t *pitch, bool varying_pitch) {
    const float gain = config->gain;
    const float base = config->frequency * config->inv_rate;
    const float pitch_scale = config->pitch_scale;
    float phase = state->phase;
    bool high = state->pulse_high != 0;
    float sine = state->pending[SINE];
    int32_t last = 0;
    float ratio = state->pitch_ratio;
    float dt = config->base_dt;
    if (pitch != NULL) {
        last = pitch[0];
        if (last != state->pitch_last || pitch_scale != state->pitch_scale) {
            ratio = audiodsp_exp2_poly((float)last * pitch_scale);
        }
        dt = clampf(base * ratio, config->dt_min, config->dt_max);
    }
    for (uint32_t i = 0; i < frames; ++i) {
        if (varying_pitch) {
            const int32_t value = pitch[i];
            if (value != last) {
                last = value;
                ratio = audiodsp_exp2_poly((float)last * pitch_scale);
                dt = clampf(base * ratio, config->dt_min, config->dt_max);
            }
        }
        phase += dt;
        if (phase >= 1.0f) {
            phase -= 1.0f;
            high = true;
        }
        out[i] = to_s16((0.0f + sine) * gain);
        sine = 0.0f + sin_cycle(phase);
    }
    if (pitch != NULL) {
        state->pitch_last = last;
        state->pitch_scale = pitch_scale;
        state->pitch_ratio = ratio;
    }
    state->phase = phase;
    // Within the final cycle phase can only advance. Only a wrap can raise
    // the pulse again, so its fall can be checked at the final phase.
    state->pulse_high = high && phase < config->pulse_width;
    state->pending[SAW] = 0.0f;
    state->pending[PULSE] = 0.0f;
    state->pending[TRIANGLE] = 0.0f;
    state->pending[SINE] = sine;
}

// A mono saw with its pitch, its pulse width or both patched in: every synth
// voice's oscillator. The loop below, sample for sample, with what a saw never
// reads left out and what it carries from sample to sample kept in locals
// rather than written back through the state every frame. The pulse's
// high/low state still moves as it would, since the pulse width input can
// move it, so a waveform switched on later starts from the same place.
AUDIODSP_GRAPH_HOT
static void patched_saw(
    const audiodsp_oscillator_config_t *config,
    audiodsp_oscillator_state_t *state, int16_t *out, uint32_t frames,
    const int16_t *pitch, uint32_t pitch_stride, const int16_t *pwm,
    uint32_t pwm_stride) {
    const float gain = config->gain;
    float phase = state->phase;
    uint8_t high = state->pulse_high;
    float saw = state->pending[SAW];
    for (uint32_t frame = 0; frame < frames; ++frame) {
        float dt = config->base_dt;
        if (pitch != NULL) {
            const int32_t value = pitch[frame * pitch_stride];
            if (value != state->pitch_last ||
                config->pitch_scale != state->pitch_scale) {
                state->pitch_last = value;
                state->pitch_scale = config->pitch_scale;
                state->pitch_ratio = audiodsp_exp2_poly((float)value
                    * config->pitch_scale);
            }
            dt = config->frequency * config->inv_rate * state->pitch_ratio;
        }
        dt = clampf(dt, config->dt_min, config->dt_max);
        float inv_dt = 0.0f;
        float pw = config->pulse_width;
        if (pwm != NULL) {
            pw = clampf(pw + (float)pwm[frame * pwm_stride]
                * config->pwm_scale, PW_MIN, PW_MAX);
        }
        // run_segment() for a saw alone.
        float next = 0.0f;
        float end = phase + dt;
        for (;;) {
            if (high && end >= pw) {
                high = 0;
            }
            if (end < 1.0f) {
                break;
            }
            end -= 1.0f;
            const float t = clamp_t(0.0f + end * seg_inv_dt(dt, &inv_dt));
            blep(&saw, &next, -2.0f, t);
            high = 1;
        }
        phase = end;
        next += 2.0f * phase - 1.0f;
        out[frame] = to_s16((0.0f + saw) * gain);
        saw = next;
    }
    if (frames > 0u) {
        state->pending[SAW] = saw;
        state->pending[PULSE] = 0.0f;
        state->pending[TRIANGLE] = 0.0f;
        state->pending[SINE] = 0.0f;
    }
    state->pulse_high = high;
    state->phase = phase;
}

AUDIODSP_GRAPH_HOT
void audiodsp_oscillator_process_s16(
    const audiodsp_oscillator_config_t *config,
    audiodsp_oscillator_state_t *state, int16_t *out, uint32_t frames,
    const int16_t *const inputs[AUDIODSP_OSCILLATOR_INPUTS],
    const uint32_t strides[AUDIODSP_OSCILLATOR_INPUTS]) {
    const int16_t *pitch = inputs[AUDIODSP_OSCILLATOR_IN_PITCH];
    const int16_t *fm = inputs[AUDIODSP_OSCILLATOR_IN_FM];
    const int16_t *pwm = inputs[AUDIODSP_OSCILLATOR_IN_PWM];
    const int16_t *sync = inputs[AUDIODSP_OSCILLATOR_IN_SYNC];
    const uint32_t channels = config->channel_count == 2u ? 2u : 1u;
    const uint8_t waves = config->waves;
    if (fm == NULL && pwm == NULL && sync == NULL) {
        if (waves == AUDIODSP_OSCILLATOR_SINE) {
            if (frames == 0u) {
                return;
            }
            if (config->gain == 0.0f) {
                silent_sine(config, state, frames, pitch, strides[0]);
                memset(out, 0, (size_t)frames * channels * sizeof(*out));
                return;
            }
            if (config->waveform[0] == AUDIODSP_OSCILLATOR_SINE &&
                (channels == 1u || config->waveform[1] == AUDIODSP_OSCILLATOR_SINE)) {
                if (channels == 1u && pitch == NULL) {
                    render_mono_sine(config, state, out, frames, NULL, false);
                } else if (channels == 1u && pitch != NULL && strides[0] == 1u &&
                    config->pitch_scale == config->pitch_scale) {
                    // A pitch envelope at rest or with zero depth gives a
                    // zero wire. Prove that once in blocks of up to 256.
                    static const int16_t zero_pitch[256];
                    if (frames <= sizeof(zero_pitch) / sizeof(zero_pitch[0]) &&
                        pitch[0] == 0 && pitch[frames - 1] == 0 &&
                        memcmp(pitch, zero_pitch, frames * sizeof(*pitch)) == 0) {
                        render_mono_sine(config, state, out, frames, pitch, false);
                    } else {
                        render_mono_sine(config, state, out, frames, pitch, true);
                    }
                } else {
                    render_sine(config, state, out, frames, channels, pitch, strides[0]);
                }
                return;
            }
        }
        if (pitch == NULL) {
            free_run(config, state, out, frames, channels);
            return;
        }
    }
    const float gain = config->gain;
    float phase = state->phase;
    if (fm == NULL && sync == NULL && channels == 1u &&
        waves == AUDIODSP_OSCILLATOR_SAW &&
        config->waveform[0] == AUDIODSP_OSCILLATOR_SAW) {
        patched_saw(config, state, out, frames, pitch, strides[0], pwm,
            strides[2]);
        return;
    }
    for (uint32_t frame = 0; frame < frames; ++frame) {
        float dt = config->base_dt;
        if (pitch != NULL) {
            const int32_t value = pitch[frame * strides[0]];
            if (value != state->pitch_last ||
                config->pitch_scale != state->pitch_scale) {
                state->pitch_last = value;
                state->pitch_scale = config->pitch_scale;
                state->pitch_ratio = audiodsp_exp2_poly((float)value
                    * config->pitch_scale);
            }
            dt = config->frequency * config->inv_rate * state->pitch_ratio;
        }
        if (fm != NULL) {
            dt += (float)fm[frame * strides[1]] * config->fm_scale;
        }
        dt = clampf(dt, config->dt_min, config->dt_max);
        float inv_dt = 0.0f;
        float pw = config->pulse_width;
        if (pwm != NULL) {
            pw = clampf(pw + (float)pwm[frame * strides[2]]
                * config->pwm_scale, PW_MIN, PW_MAX);
        }

        float next[4] = { 0.0f, 0.0f, 0.0f, 0.0f };
        bool synced = false;
        float since = 0.0f;
        if (sync != NULL) {
            const float value = (float)sync[frame * strides[3]];
            const float last = state->sync_last;
            if (last <= 0.0f && value > 0.0f) {
                // Where between the two samples the input crossed zero, as a
                // fraction of the way from the last one.
                const float crossed = last / (last - value);
                since = 1.0f - crossed;
                synced = true;
            }
            state->sync_last = value;
        }
        if (synced) {
            run_segment(state, next, waves, &phase,
                phase + (1.0f - since) * dt, dt, &inv_dt, pw, since);
            sync_reset(state, next, waves, phase, dt, since);
            phase = 0.0f;
            run_segment(state, next, waves, &phase, since * dt, dt, &inv_dt,
                pw, 0.0f);
        } else {
            run_segment(state, next, waves, &phase, phase + dt, dt, &inv_dt,
                pw, 0.0f);
        }

        // The new sample's own value goes on top of the half-kernels its
        // events left on it; the finished sample before it goes out.
        if (waves & AUDIODSP_OSCILLATOR_SAW) {
            next[SAW] += 2.0f * phase - 1.0f;
        }
        if (waves & AUDIODSP_OSCILLATOR_PULSE) {
            next[PULSE] += state->pulse_high ? 1.0f : -1.0f;
        }
        if (waves & AUDIODSP_OSCILLATOR_TRIANGLE) {
            next[TRIANGLE] += triangle_at(phase);
        }
        if (waves & AUDIODSP_OSCILLATOR_SINE) {
            next[SINE] += sin_cycle(phase);
        }
        float *cur = state->pending;
        out[frame * channels] = to_s16(mix_waves(cur, config->waveform[0])
            * gain);
        if (channels == 2u) {
            out[frame * channels + 1u] = to_s16(
                mix_waves(cur, config->waveform[1]) * gain);
        }
        cur[SAW] = next[SAW];
        cur[PULSE] = next[PULSE];
        cur[TRIANGLE] = next[TRIANGLE];
        cur[SINE] = next[SINE];
    }
    state->phase = phase;
}
