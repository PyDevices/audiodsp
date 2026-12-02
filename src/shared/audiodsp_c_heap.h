// SPDX-License-Identifier: MIT
// SPDX-FileCopyrightText: Copyright (c) 2026 PyDevices
//
// Where audiodsp's C state comes from when it calls malloc.
//
// MicroPython's rp2 port gives the C library no heap: every malloc fails, and
// the Pico SDK's malloc halts the chip when one does, taking USB and Wi-Fi
// with it. So on rp2 the C state this library keeps (a meter's buffers, a
// feature extractor, a decoder) comes from the interpreter's heap instead,
// through MicroPython's tracked allocator, which keeps each block alive until
// it is freed. That allocator is there whenever the build has networking or
// Bluetooth (MICROPY_TRACKED_ALLOC); an rp2 build with neither keeps the C
// library's. Every other build uses the C library as it is.
//
// Include this after <stdlib.h> in a file that allocates with malloc, calloc,
// realloc or free, including the third-party code it compiles in place.

#ifndef AUDIODSP_C_HEAP_H
#define AUDIODSP_C_HEAP_H

#include <stdlib.h>

#if (defined(PICO_RP2040) || defined(PICO_RP2350)) && !defined(CIRCUITPY)
#include "py/mpconfig.h"
#if MICROPY_TRACKED_ALLOC
#define AUDIODSP_C_HEAP_TRACKED (1)
#endif
#endif

#ifdef AUDIODSP_C_HEAP_TRACKED
#include "py/misc.h"
#undef malloc
#undef calloc
#undef realloc
#undef free
#define malloc(n) m_tracked_calloc(1, (n))
#define calloc(n, size) m_tracked_calloc((n), (size))
#define realloc(p, n) m_tracked_realloc((p), (n))
#define free(p) m_tracked_free(p)
#endif

#endif // AUDIODSP_C_HEAP_H
