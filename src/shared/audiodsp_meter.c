// audioanalysis.Meter's engine. See audiodsp_meter.h for the method.
//
// SPDX-License-Identifier: MIT

#include <float.h>
#include <math.h>
#include <stdlib.h>
#include <string.h>

#include "shared/audiodsp_c_heap.h"
#include "shared/audiodsp_fft.h"
#include "shared/audiodsp_hot.h"
#include "shared/audiodsp_meter.h"
#include "shared/audiodsp_port.h"
#include "shared/audiodsp_trig.h"

#if defined(__GNUC__) || defined(__clang__)
#define METER_LOAD_ACQ(p)     __atomic_load_n((p), __ATOMIC_ACQUIRE)
#define METER_STORE_REL(p, v) __atomic_store_n((p), (v), __ATOMIC_RELEASE)
#define METER_FENCE()         __atomic_thread_fence(__ATOMIC_SEQ_CST)
#else
// MSVC: the CPython wheel, where one thread feeds and reads.
#define METER_LOAD_ACQ(p)     (*(volatile uint32_t *)(p))
#define METER_STORE_REL(p, v) (*(volatile uint32_t *)(p) = (v))
#define METER_FENCE()         ((void)0)
#endif

#define HI_N (1024)
#define LO_N (512)
#define LO_DEC (16)
#define METER_HZ (60)
#define LP_HZ (700.0)
#define SPLIT_HZ (400.0)
#define NSEC (3)
// The feed is timed one block in this many and scaled: a clock read costs
// about as much as a block of a few frames, and the sound card's pump feeds
// 8000 of those a second.
#define FEED_SAMPLE (16)

typedef struct {
    float b0, b1, b2, a1, a2;
    float z1, z2;
} biquad_t;

// One band: which FFT, and the bins it covers. Bin k spans k - 1/2 to
// k + 1/2; the band takes all of bins k0+1 .. k1-1 and the part of k0 and k1
// that lies inside it, so its power is the spectrum integrated over the band.
// (Whole bins only, as the spike had it, put a band one to three bins wide up
// to 4 dB out on pink noise.)
typedef struct {
    uint8_t lo;       // 1: the decimated FFT
    uint16_t k0, k1;  // first and last bin, k0 <= k1
    float w0, w1;     // the share of bin k0 and of bin k1 (one bin: w0 alone)
} band_t;

struct audiodsp_meter {
    // Asked for by configure(); picked up by the feeder at its next block.
    uint32_t want_config;
    uint8_t want_bands;
    float want_lo_hz, want_hi_hz;

    bool enabled;
    uint8_t nbands;
    float lo_hz, hi_hz;
    uint32_t rate;

    float *hi_ring, *lo_ring;
    uint32_t hi_pos, lo_pos;
    float *win_hi, *win_lo;
    float *lin, *scratch, *spec, *pw;
    float *tab_hi, *tab_lo;
    bool hooked;                            // the buffers came from the port's mem_alloc
    audiodsp_rfft_t fft_hi, fft_lo;
    float norm_hi, norm_lo;
    biquad_t lp[NSEC];
    uint32_t dec_phase;
    uint32_t hop, hop_count;
    float peak, sumsq;
    uint32_t nsum;
    band_t band[AUDIODSP_METER_MAX_BANDS];
    uint8_t out[AUDIODSP_METER_MAX_BANDS];

    // Published: a sequence count (odd while writing) and the levels.
    uint32_t seq;
    uint8_t levels[AUDIODSP_METER_MAX_BANDS];
    uint8_t peak_b, rms_b;

    // Cost, from the port's clock.
    uint64_t feed_us, analysis_us, t0;
    uint32_t analyses, max_analysis_us;
    uint32_t blocks;    // feeds since configure(): one in FEED_SAMPLE is timed
    uint32_t clock_ns;  // what one reading of the clock costs, taken out of each
    uint64_t feed_ns;   // timed block (a sound-card block is ~6 frames, which
                        // costs about as much as the reading does)
};

// --- log and exp, the same on every interpreter ---------------------------
//
// libm's agree to an ulp and differ in the last place, and a band edge or a
// half-dB rounding sits on whatever that place says. These are frexp/ldexp
// (exact everywhere) around short series evaluated in a fixed order.

static double meter_ln(double x) {
    int e;
    double m = frexp(x, &e);        // x = m * 2^e, m in [0.5, 1)
    if (m < 0.70710678118654752) {
        m *= 2.0;
        e -= 1;
    }
    // ln m = 2 atanh(t), |t| <= 0.172: eight odd terms reach 1e-13
    const double t = (m - 1.0) / (m + 1.0), t2 = t * t;
    double sum = 0.0, p = t;
    for (int k = 1; k <= 15; k += 2) {
        sum += p / k;
        p *= t2;
    }
    return 2.0 * sum + e * 0.69314718055994530942;
}

// floor(), for values well inside an int. libm's floor() and ldexp() are
// not here because CircuitPython's RP2040 build has no double versions of
// them to link (tests/test_circuitpython_libm.py); these give the same
// results.
static int meter_floor(double x) {
    const int i = (int)x;
    return (double)i > x ? i - 1 : i;
}

// x * 2^k, exactly, while the result is a normal number. Some firmware builds
// make double a 32-bit float (MICROPY_FLOAT_IMPL_FLOAT on a single-precision
// part), so the steps stay inside float's range (2^100) and the power of two
// is built in whichever format double really is.
static double meter_scale2(double x, int k) {
    while (k > 100) {
        x *= 0x1p100;
        k -= 100;
    }
    while (k < -100) {
        x *= 0x1p-100;
        k += 100;
    }
#if DBL_MANT_DIG == 24
    union {
        uint32_t u;
        float d;
    } p;
    p.u = (uint32_t)(k + 127) << 23;
#else
    union {
        uint64_t u;
        double d;
    } p;
    p.u = (uint64_t)(k + 1023) << 52;
#endif
    return x * p.d;
}

static double meter_exp(double y) {
    const double ln2 = 0.69314718055994530942;
    const int k = meter_floor(y / ln2 + 0.5);
    const double f = y - k * ln2;     // |f| <= 0.347
    double sum = 1.0, term = 1.0;
    for (int i = 1; i <= 14; i++) {
        term *= f / i;
        sum += term;
    }
    return meter_scale2(sum, k);
}

// Byte b is 2 * (10 log10 p + 100), rounded: p at or above step[b - 1] is
// byte b or more. The steps are worked out once, with the log above, so a
// level costs eight comparisons rather than a double-precision series, which
// on a board with a single-precision FPU is all software.
//
// A host with threads calls audiodsp_meter_init() once before any can meter
// (the CPython extension does it when it loads), so the table is never filled
// while another thread reads it. Without that it is filled on first use, which
// is fine where only one thread meters.
static float meter_steps[255];

void audiodsp_meter_init(void) {
    if (meter_steps[0] != 0) {
        return;
    }
    const double ln10 = 2.30258509299404568402;
    // Top down, so step 0 -- the "filled" mark -- is written last.
    for (int b = 255; b >= 1; b--) {
        // v = b - 1/2  <=>  p = 10 ^ ((b - 1/2 - 200) / 20)
        meter_steps[b - 1] = (float)meter_exp((b - 0.5 - 200.0) / 20.0 * ln10);
    }
}

uint8_t AUDIODSP_METER_HOT audiodsp_meter_db_byte(float power) {
    if (meter_steps[0] == 0) {
        audiodsp_meter_init();
    }
    if (!(power > 1e-10f)) {
        return 0;
    }
    int lo = 0, hi = 255;                   // the answer is in lo .. hi
    while (lo < hi) {
        const int mid = (lo + hi + 1) / 2;
        if (power >= meter_steps[mid - 1]) {
            lo = mid;
        } else {
            hi = mid - 1;
        }
    }
    return (uint8_t)lo;
}

// --- set-up -----------------------------------------------------------------

static uint64_t meter_now(void) {
    const audiodsp_port_ops_t *port = audiodsp_port();
    return port->now_us ? port->now_us() : 0;
}

static void meter_hann(float *w, int n, float *norm) {
    double s2 = 0;
    for (int i = 0; i < n; i++) {
        audiodsp_sincos_t sc;
        audiodsp_sincos(2.0 * AUDIODSP_PI * i / n, &sc);
        w[i] = (float)(0.5 - 0.5 * sc.c);
        s2 += (double)w[i] * (double)w[i];
    }
    *norm = (float)(2.0 / (n * s2));
}

// The buffers (about 38 KB) go where the port puts a decoder's state
// (shared/audiodsp_port.h, "memory for a decoder"): PSRAM on a board that has
// it, which leaves internal RAM to Wi-Fi and DMA. The meter only runs on the
// thread that reads it, so the slower memory costs it nothing.
static float *meter_alloc(const audiodsp_meter_t *m, size_t floats) {
    const size_t n = floats * sizeof(float);
    float *p = m->hooked ? audiodsp_port()->mem_alloc(n) : malloc(n);
    if (p != NULL) {
        memset(p, 0, n);
    }
    return p;
}

static void meter_release(const audiodsp_meter_t *m, float *p) {
    if (p == NULL) {
        return;
    }
    if (m->hooked) {
        audiodsp_port()->mem_free(p);
    } else {
        free(p);
    }
}

audiodsp_meter_t *audiodsp_meter_new(void) {
    audiodsp_meter_t *m = calloc(1, sizeof(audiodsp_meter_t));
    if (m == NULL) {
        return NULL;
    }
    const audiodsp_port_ops_t *port = audiodsp_port();
    m->hooked = port->mem_alloc != NULL && port->mem_free != NULL;
    m->hi_ring = meter_alloc(m, HI_N);
    m->lo_ring = meter_alloc(m, LO_N);
    m->win_hi = meter_alloc(m, HI_N);
    m->win_lo = meter_alloc(m, LO_N);
    m->lin = meter_alloc(m, HI_N);
    m->scratch = meter_alloc(m, HI_N);
    m->spec = meter_alloc(m, HI_N + 2);
    m->pw = meter_alloc(m, HI_N / 2);
    m->tab_hi = meter_alloc(m, audiodsp_rfft_table_floats(HI_N));
    m->tab_lo = meter_alloc(m, audiodsp_rfft_table_floats(LO_N));
    if (!m->hi_ring || !m->lo_ring || !m->win_hi || !m->win_lo || !m->lin || !m->scratch
        || !m->spec || !m->pw || !m->tab_hi || !m->tab_lo) {
        audiodsp_meter_free(m);
        return NULL;
    }
    audiodsp_meter_init();
    meter_hann(m->win_hi, HI_N, &m->norm_hi);
    meter_hann(m->win_lo, LO_N, &m->norm_lo);
    audiodsp_rfft_init(&m->fft_hi, HI_N, m->tab_hi);
    audiodsp_rfft_init(&m->fft_lo, LO_N, m->tab_lo);
    return m;
}

void audiodsp_meter_free(audiodsp_meter_t *m) {
    if (m == NULL) {
        return;
    }
    meter_release(m, m->hi_ring), meter_release(m, m->lo_ring), meter_release(m, m->win_hi);
    meter_release(m, m->win_lo), meter_release(m, m->lin), meter_release(m, m->scratch);
    meter_release(m, m->spec), meter_release(m, m->pw), meter_release(m, m->tab_hi);
    meter_release(m, m->tab_lo);
    free(m);
}

void audiodsp_meter_configure(audiodsp_meter_t *m, int bands, float lo_hz, float hi_hz) {
    if (bands > AUDIODSP_METER_MAX_BANDS) {
        bands = AUDIODSP_METER_MAX_BANDS;
    }
    m->want_bands = (uint8_t)(bands < 0 ? 0 : bands);
    m->want_lo_hz = lo_hz;
    m->want_hi_hz = hi_hz;
    METER_STORE_REL(&m->want_config, 1);
}

// Butterworth low-pass sections (RBJ biquads at the Butterworth Qs), the
// hop, and each band's bins.
static void meter_design(audiodsp_meter_t *m, uint32_t rate) {
    static const double q[NSEC] = { 0.51764, 0.70711, 1.93185 };
    audiodsp_sincos_t sc;
    audiodsp_sincos(2.0 * AUDIODSP_PI * LP_HZ / rate, &sc);
    for (int i = 0; i < NSEC; i++) {
        const double alpha = sc.s / (2.0 * q[i]);
        const double a0 = 1.0 + alpha;
        biquad_t *b = &m->lp[i];
        b->b0 = (float)((1.0 - sc.c) / 2.0 / a0);
        b->b1 = (float)((1.0 - sc.c) / a0);
        b->b2 = b->b0;
        b->a1 = (float)(-2.0 * sc.c / a0);
        b->a2 = (float)((1.0 - alpha) / a0);
        b->z1 = b->z2 = 0;
    }
    m->hop = rate / METER_HZ;
    m->hop_count = 0;
    m->dec_phase = 0;

    const double r = meter_exp(meter_ln((double)m->hi_hz / (double)m->lo_hz) / m->nbands);
    const double lo_rate = (double)rate / LO_DEC;
    double f0 = (double)m->lo_hz;
    for (int i = 0; i < m->nbands; i++, f0 *= r) {
        const double f1 = f0 * r;
        const double fc = sqrt(f0 * f1);
        band_t *b = &m->band[i];
        b->lo = (fc < SPLIT_HZ);
        const double w = b->lo ? lo_rate / LO_N : (double)rate / HI_N;
        const int last = (b->lo ? LO_N : HI_N) / 2 - 1;    // pw[] holds bins 0 .. n/2 - 1
        double a = f0 / w, z = f1 / w;
        if (z > last + 0.5) {
            z = last + 0.5;
        }
        if (a < 0.5) {
            a = 0.5;                            // bin 0 is DC, and pw[0] is 0
        }
        if (a > z) {
            a = z;
        }
        int k0 = meter_floor(a + 0.5), k1 = meter_floor(z + 0.5);
        k0 = k0 > last ? last : k0;
        k1 = k1 > last ? last : k1;
        b->k0 = (uint16_t)k0;
        b->k1 = (uint16_t)k1;
        if (k0 == k1) {
            b->w0 = (float)(z - a);
            b->w1 = 0;
        } else {
            b->w0 = (float)(k0 + 0.5 - a);
            b->w1 = (float)(z - (k1 - 0.5));
        }
    }
}

// --- the analysis -----------------------------------------------------------

// The ring, oldest first, windowed, into lin; transformed; |X[k]|^2 into pw.
static void AUDIODSP_METER_HOT meter_power(audiodsp_meter_t *m, const float *ring, uint32_t pos,
    const float *win, const audiodsp_rfft_t *fft, int n) {
    const uint32_t mask = (uint32_t)n - 1;
    float *lin = m->lin;
    for (int i = 0; i < n; i++) {
        lin[i] = ring[(pos + i) & mask] * win[i];
    }
    audiodsp_rfft_forward(fft, lin, m->spec, m->scratch);
    const float *s = m->spec;
    float *pw = m->pw;
    pw[0] = 0;
    for (int k = 1; k < n / 2; k++) {
        pw[k] = s[2 * k] * s[2 * k] + s[2 * k + 1] * s[2 * k + 1];
    }
}

static float AUDIODSP_METER_HOT band_power(const audiodsp_meter_t *m, const band_t *b, float norm) {
    const float *pw = m->pw;
    float s = pw[b->k0] * b->w0;
    if (b->k1 > b->k0) {
        for (int k = b->k0 + 1; k < b->k1; k++) {
            s += pw[k];
        }
        s += pw[b->k1] * b->w1;
    }
    return s * norm;
}

static void AUDIODSP_METER_HOT meter_analyse(audiodsp_meter_t *m) {
    uint8_t *out = m->out;
    // The fast FFT for the upper bands.
    meter_power(m, m->hi_ring, m->hi_pos, m->win_hi, &m->fft_hi, HI_N);
    for (int i = 0; i < m->nbands; i++) {
        if (!m->band[i].lo) {
            out[i] = audiodsp_meter_db_byte(band_power(m, &m->band[i], m->norm_hi) * 2.0f);
        }
    }
    // The slow, sharp one for the bottom. Its window is 171 ms long, so
    // every other hop is plenty.
    if (m->band[0].lo && (m->analyses & 1) == 0) {
        meter_power(m, m->lo_ring, m->lo_pos, m->win_lo, &m->fft_lo, LO_N);
        for (int i = 0; i < m->nbands; i++) {
            if (m->band[i].lo) {
                out[i] = audiodsp_meter_db_byte(band_power(m, &m->band[i], m->norm_lo) * 2.0f);
            }
        }
    }
    const uint8_t pk = audiodsp_meter_db_byte(m->peak * m->peak);
    const uint8_t rms = audiodsp_meter_db_byte(m->nsum ? m->sumsq / m->nsum : 0);
    m->peak = 0;
    m->sumsq = 0;
    m->nsum = 0;

    METER_STORE_REL(&m->seq, m->seq + 1);
    METER_FENCE();
    memcpy(m->levels, out, m->nbands);
    m->peak_b = pk;
    m->rms_b = rms;
    METER_FENCE();
    METER_STORE_REL(&m->seq, m->seq + 1);
}

void AUDIODSP_METER_HOT audiodsp_meter_feed_s16(audiodsp_meter_t *m, const int16_t *frames,
    uint32_t n, uint32_t channels, uint32_t rate) {
    if (METER_LOAD_ACQ(&m->want_config)) {
        METER_STORE_REL(&m->want_config, 0);
        m->nbands = m->want_bands;
        m->lo_hz = m->want_lo_hz;
        m->hi_hz = m->want_hi_hz;
        m->enabled = m->nbands > 0;
        m->rate = 0;  // redesign below
        memset(m->out, 0, sizeof(m->out));
        m->feed_us = m->analysis_us = 0;
        m->analyses = m->max_analysis_us = 0;
        m->blocks = 0;
        m->feed_ns = 0;
        // 32 readings back to back, in nanoseconds each
        const uint64_t c0 = meter_now();
        for (int i = 0; i < 31; i++) {
            (void)meter_now();
        }
        m->clock_ns = (uint32_t)((meter_now() - c0) * 1000 / 32);
        m->t0 = meter_now();
    }
    if (!m->enabled || n == 0 || rate == 0 || channels == 0) {
        return;
    }
    const bool timed = (m->blocks++ % FEED_SAMPLE) == 0;
    const uint64_t t0 = timed ? meter_now() : 0;
    uint64_t in_analysis = 0;
    if (rate != m->rate) {
        m->rate = rate;
        meter_design(m, rate);
    }
    const float k = 1.0f / 32768.0f;
    float pk = m->peak, ss = m->sumsq;
    uint32_t ns = m->nsum, hp = m->hi_pos, lp = m->lo_pos, ph = m->dec_phase;
    uint32_t hc = m->hop_count;
    const uint32_t hop = m->hop;
    float *hr = m->hi_ring, *lr = m->lo_ring;
    // The three low-pass sections, held in registers for the block.
    biquad_t q0 = m->lp[0], q1 = m->lp[1], q2 = m->lp[2];
    for (uint32_t f = 0; f < n; f++) {
        float x;
        if (channels >= 2) {
            x = ((float)frames[channels * f] + (float)frames[channels * f + 1]) * (0.5f * k);
        } else {
            x = (float)frames[f] * k;
        }
        const float ax = fabsf(x);
        if (ax > pk) {
            pk = ax;
        }
        ss += x * x;
        ns++;
        hr[hp] = x;
        hp = (hp + 1) & (HI_N - 1);
        // Low-pass, then keep one sample in LO_DEC.
        float o = q0.b0 * x + q0.z1;
        q0.z1 = q0.b1 * x - q0.a1 * o + q0.z2;
        q0.z2 = q0.b2 * x - q0.a2 * o;
        float y = o;
        o = q1.b0 * y + q1.z1;
        q1.z1 = q1.b1 * y - q1.a1 * o + q1.z2;
        q1.z2 = q1.b2 * y - q1.a2 * o;
        y = o;
        o = q2.b0 * y + q2.z1;
        q2.z1 = q2.b1 * y - q2.a1 * o + q2.z2;
        q2.z2 = q2.b2 * y - q2.a2 * o;
        if (++ph == LO_DEC) {
            ph = 0;
            lr[lp] = o;
            lp = (lp + 1) & (LO_N - 1);
        }
        // A hop ends mid-block as often as not: analyse there, so the levels
        // describe the same samples however the stream is cut into blocks.
        if (++hc == hop) {
            hc = 0;
            m->hi_pos = hp;
            m->lo_pos = lp;
            m->peak = pk;
            m->sumsq = ss;
            m->nsum = ns;
            const uint64_t a0 = meter_now();
            meter_analyse(m);
            const uint64_t d = meter_now() - a0;
            in_analysis += d;
            m->analysis_us += d;
            m->analyses++;
            if (d > m->max_analysis_us) {
                m->max_analysis_us = (uint32_t)d;
            }
            pk = 0;
            ss = 0;
            ns = 0;
        }
    }
    m->lp[0] = q0;
    m->lp[1] = q1;
    m->lp[2] = q2;
    m->peak = pk;
    m->sumsq = ss;
    m->nsum = ns;
    m->hi_pos = hp;
    m->lo_pos = lp;
    m->dec_phase = ph;
    m->hop_count = hc;
    if (timed) {
        const uint64_t d = (meter_now() - t0) * 1000;
        const uint64_t off = in_analysis * 1000 + m->clock_ns;
        m->feed_ns += (d > off ? d - off : 0) * FEED_SAMPLE;
        m->feed_us = m->feed_ns / 1000;
    }
}

uint32_t audiodsp_meter_read(audiodsp_meter_t *m, uint8_t *levels, uint32_t max,
    uint8_t *peak, uint8_t *rms, uint32_t *nbands) {
    for (int tries = 0; tries < 4; tries++) {
        const uint32_t s = METER_LOAD_ACQ(&m->seq);
        if (s & 1) {
            continue;
        }
        METER_FENCE();
        const uint32_t n = m->nbands < max ? m->nbands : max;
        memcpy(levels, m->levels, n);
        *peak = m->peak_b;
        *rms = m->rms_b;
        *nbands = n;
        METER_FENCE();
        if (METER_LOAD_ACQ(&m->seq) == s) {
            return s / 2;
        }
    }
    *nbands = 0;
    return 0;
}

void audiodsp_meter_stats(audiodsp_meter_t *m, audiodsp_meter_stats_t *st) {
    st->enabled = m->enabled;
    st->bands = m->nbands;
    st->analyses = m->analyses;
    st->analysis_us = m->analysis_us;
    st->max_analysis_us = m->max_analysis_us;
    st->feed_us = m->feed_us;   // sampled, one block in FEED_SAMPLE, and scaled
    st->elapsed_us = m->enabled && m->t0 ? meter_now() - m->t0 : 0;
}
