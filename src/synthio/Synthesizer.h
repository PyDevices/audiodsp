// Ported from CircuitPython's shared-bindings/synthio/Synthesizer.h and
// shared-module/synthio/Synthesizer.h (upstream repo:
// https://github.com/adafruit/circuitpython, MIT), merged into one file.
//
// SPDX-FileCopyrightText: Copyright (c) 2021 Artyom Skrobov
// SPDX-FileCopyrightText: Copyright (c) 2023 Jeff Epler for Adafruit Industries
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
// SPDX-License-Identifier: MIT

#pragma once

#include "py/obj.h"

#include "synthio/__init__.h"

typedef struct {
    synthio_synth_t synth;
    mp_obj_t blocks;
} synthio_synthesizer_obj_t;

extern const mp_obj_type_t synthio_synthesizer_type;

void audiodsp_synthesizer_release_all(synthio_synthesizer_obj_t *self);
