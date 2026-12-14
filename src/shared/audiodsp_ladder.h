// Runtime-neutral transistor ladder filter: four one-pole stages round a
// global feedback loop with an odd saturator inside the loop.
//
// New code -- not a CircuitPython port, and not from vstaudio either. The
// palette could not reach it, and the gap is not a matter of degree:
//
//   * `audiofilters.Filter` cascades two RBJ biquads. It tracks the analytic
//     resonance of this filter to within a fraction of a dB at every
//     resonance short of self-oscillation -- and it is LINEAR, so from
//     silence it stays silent however far the resonance is pushed. A ladder's
//     defining behaviour is that it does not: at a feedback of 4 the loop
//     sustains a tone of its own, and what stops that tone growing without
//     bound is the saturator inside the loop, which is also where the growl
//     comes from.
//   * Nothing else in the palette closes a loop of the right shape. An
//     audiodsp graph is a pull DAG in which no node accepts its own output, so
//     a loop exists only inside one C kernel. `audiospace.FeedbackDelay`'s loop is
//     `echo * decay + sample` into a delay line -- one tap, no filter in the
//     path (audiodsp_echo.c:24, :31). `audiospace.FeedbackDelay`'s loop is a
//     comb: its resonances are harmonics of 1/delay, not one movable cutoff.
//     And a loop closed in Python runs at block rate, 187 Hz at 48 kHz,
//     which is 2.4 orders of magnitude too slow to be a filter at all.
//
// The pulling loop is not here, for the same reason it is not in
// audiodsp_dynamics.c or audiodsp_feedback_delay.c: each runtime reaches its
// audio graph differently.
//
// SPDX-License-Identifier: MIT

#pragma once

#include <stdbool.h>
#include <stdint.h>

//: Frames one output block carries. The same 256 audiotone.Dynamics, audioutility.Multiply and
//: audiospace.FeedbackDelay use, so a chain built out of several of them moves in one block
//: size.
#define AUDIODSP_LADDER_FRAMES 256u

//: One-pole stages in the ladder. Four is not a parameter: it is what makes
//: the loop's phase reach 180 degrees at the cutoff and nowhere else, which
//: is what puts the self-oscillation at the cutoff. `poles` selects which
//: stage the OUTPUT is taken from; the feedback is always the fourth.
#define AUDIODSP_LADDER_STAGES 4u

//: Iterations of the feedback solver (see audiodsp_ladder.c). Fixed, and
//: fixed on purpose: a convergence test would branch on the signal, and two
//: interpreters that took different branches would render different bytes.
#define AUDIODSP_LADDER_SOLVE_STEPS 4

//: The settable options, in the order the bindings' keyword tables list them.
typedef enum {
    AUDIODSP_LADDER_OPT_CUTOFF_HZ = 0,
    AUDIODSP_LADDER_OPT_RESONANCE,
    AUDIODSP_LADDER_OPT_DRIVE,
    AUDIODSP_LADDER_OPT_POLES,
    AUDIODSP_LADDER_OPT_PASSBAND_COMP,
    AUDIODSP_LADDER_OPT_OVERSAMPLE,
    AUDIODSP_LADDER_OPT_MIX,
    AUDIODSP_LADDER_OPT_CUTOFF_OCTAVES,
    AUDIODSP_LADDER_OPT_RAMP_MS,
} audiodsp_ladder_option_t;

//: Frames between two steps of a walk (`ramp_ms`): the settings move once
//: every this many frames, a straight line from where they stood.
#define AUDIODSP_LADDER_WALK_STEP 8u

//: The settings a walk moves. The cutoff walks evenly in pitch, the rest in
//: a straight line.
typedef struct {
    float cutoff_hz;
    float resonance;
    float drive;
    float passband_comp;
    float mix;
} audiodsp_ladder_walk_point_t;

//: What the per-sample loop reads that the cutoff moves. Held apart so the
//: cutoff input can derive a set of its own every sample, through the same
//: loop the configured set goes through.
typedef struct {
    // TPT one-pole coefficient: tan(pi*fc/fs') / (1 + tan(pi*fc/fs')), where
    // fs' is sample_rate * oversample.
    float g;
    // g to the fourth: the forward gain of the whole chain at DC.
    float g4;
    // resonance * g4 -- the loop gain the solver works against.
    float loop_gain;
    // 1 / (1 + loop_gain), and loop_gain/(3*(1 + loop_gain)). The solver is
    // written so that these two constants are all it needs: no division and
    // no library call per sample.
    float inv_one_plus_loop;
    float loop_over_three;
} audiodsp_ladder_coeffs_t;

//: Everything derived from the constructor/`set()` arguments. Held apart from
//: the running state so `set()` can rewrite it mid-stream without disturbing
//: the integrators.
typedef struct {
    uint32_t sample_rate;
    uint32_t channel_count;
    // The options as they were asked for, so a change to any one of them can
    // recompute the coefficients the others also depend on -- `oversample`
    // moves the rate the filter runs at, which moves `g`, which moves
    // everything below.
    float cutoff_hz;
    float resonance;
    float drive;
    float passband_comp;
    float mix;
    // Octaves the cutoff moves for a full-scale cutoff input.
    float cutoff_octaves;
    // How long a move of the cutoff, resonance, drive, passband_comp or mix
    // takes to walk there, in milliseconds; 0 lands it at once. And that
    // time in frames at this sample rate.
    float ramp_ms;
    uint32_t ramp_frames;
    uint8_t poles;
    uint8_t oversample;
    // --- derived, all computed in ladder_update_coefficients() ---
    // The coefficients at `cutoff_hz`. One tanf() per set(), never per
    // sample.
    audiodsp_ladder_coeffs_t coeffs;
    // 1 + passband_comp * resonance: what the tapped output is scaled by to
    // give back the passband the feedback subtracts.
    float output_gain;
    // What the cutoff input needs to derive its own coefficients: octaves per
    // input count, pi / fs', and the band the cutoff is clamped to.
    float cutoff_scale;
    float pi_over_rate;
    float cutoff_max;
    // Bumped by every change, so a coefficient set the state cached from the
    // cutoff input is known to be stale.
    uint32_t revision;
} audiodsp_ladder_config_t;

typedef struct {
    // TPT integrator state, one per stage per channel. The true state, not a
    // scaled copy: a scaled copy would be wrong the instant `cutoff_hz`
    // moved, which is once a block for anything with a macro on it.
    float integrator[2][AUDIODSP_LADDER_STAGES];
    // The last two solved fourth-stage outputs, per channel. The solver is
    // seeded by extrapolating from them, which is what keeps its fixed
    // iteration count enough.
    float last[2];
    float previous_last[2];
    // The previous input sample, per channel: the 2x upsampler interpolates
    // between it and the current one.
    float previous_input[2];
    // The last cutoff input, the config revision it was read against, and
    // the coefficients it gave, so a held cutoff costs nothing per sample.
    int32_t cutoff_last;
    uint32_t cutoff_revision;
    audiodsp_ladder_coeffs_t cutoff_coeffs;
    // A walk (`ramp_ms`): where the settings stand, where they left from and
    // are going, the frames left and in all, and the config revision the
    // target was read at. Not primed until the first block, which plays the
    // settings as they are, as a new node does.
    audiodsp_ladder_walk_point_t walk_now;
    audiodsp_ladder_walk_point_t walk_from;
    audiodsp_ladder_walk_point_t walk_to;
    // Octaves from walk_from's cutoff to walk_to's.
    float walk_octaves;
    uint32_t walk_left;
    uint32_t walk_total;
    uint32_t walk_revision;
    bool walk_primed;
} audiodsp_ladder_state_t;

void audiodsp_ladder_config_init(audiodsp_ladder_config_t *config,
    uint32_t sample_rate);

// Applies immediately, against whatever `sample_rate` is currently set --
// so set that first, as the bindings' keyword tables do.
void audiodsp_ladder_configure(audiodsp_ladder_config_t *config,
    audiodsp_ladder_option_t option, float value);

// Recomputes everything that depends on the sample rate. Call after changing
// it, and once after construction.
void audiodsp_ladder_config_finish(audiodsp_ladder_config_t *config);

void audiodsp_ladder_set_channel_count(audiodsp_ladder_config_t *config,
    uint32_t channel_count);

void audiodsp_ladder_state_init(audiodsp_ladder_state_t *state);

// Clears the integrators, the solver's history and the upsampler's. Like
// audiospace.FeedbackDelay and unlike audiotone.Dynamics, everything goes: a self-oscillating
// filter restarted with its integrators still charged carries the previous
// take's tone into the new one.
void audiodsp_ladder_reset(audiodsp_ladder_state_t *state);

// Interleaved frames in and out, `channel_count` samples per frame. `out` may
// alias `in`.
void audiodsp_ladder_process_s16(const audiodsp_ladder_config_t *config,
    audiodsp_ladder_state_t *state, int16_t *out, const int16_t *in,
    uint32_t frames);

// The same, with the cutoff read from an audio stream every sample:
// `frames` frames of signed 16-bit audio with `cutoff_stride` samples between
// frames, of which only the first channel is read. The cutoff is
//
//   cutoff_hz * 2^(cutoff/32768 * cutoff_octaves)
//
// clamped to the same band `cutoff_hz` is. An input of zero is the filter as
// configured, sample for sample; NULL is the same as
// audiodsp_ladder_process_s16(). With oversampling on, both of an output
// sample's steps run at that sample's cutoff.
void audiodsp_ladder_process_cutoff_s16(const audiodsp_ladder_config_t *config,
    audiodsp_ladder_state_t *state, int16_t *out, const int16_t *in,
    uint32_t frames, const int16_t *cutoff, uint32_t cutoff_stride);
