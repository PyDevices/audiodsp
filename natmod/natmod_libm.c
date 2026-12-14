// SPDX-FileCopyrightText: 2026 Brad Barnett
//
// SPDX-License-Identifier: MIT
//
// The maths the modules need that MicroPython's own libraries lack. One has
// the double-precision functions and the other the single-precision ones, and
// x64 only uses the first.

double fabs(double x) {
    return __builtin_fabs(x);
}

float fabsf(float x) {
    return __builtin_fabsf(x);
}

float fminf(float x, float y) {
    return x < y || y != y ? x : y;
}

float fmaxf(float x, float y) {
    return x > y || y != y ? x : y;
}

#if defined(__x86_64__)
double exp(double), log(double), pow(double, double), sin(double), cos(double), tan(double);
double floor(double), tanh(double), sqrt(double), fabs(double), log2(double);

float expf(float x) {
    return (float)exp(x);
}

float logf(float x) {
    return (float)log(x);
}

float powf(float x, float y) {
    return (float)pow(x, y);
}

float sinf(float x) {
    return (float)sin(x);
}

float cosf(float x) {
    return (float)cos(x);
}

float tanf(float x) {
    return (float)tan(x);
}

float tanhf(float x) {
    return (float)tanh(x);
}

float floorf(float x) {
    return (float)floor(x);
}
#endif
