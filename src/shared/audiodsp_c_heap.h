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
// it is freed. Every rp2 build has that allocator (MICROPY_TRACKED_ALLOC), with
// or without networking, because the port always builds mbedtls; a build that
// somehow lacks it stops here rather than build firmware that halts on its first
// allocation. When the heap is full the allocator returns NULL, as malloc does,
// and the Python call that asked raises MemoryError. Every other build uses the
// C library as it is.
//
// Include this after <stdlib.h> in a file that allocates with malloc, calloc,
// realloc or free, including the third-party code it compiles in place.

#ifndef AUDIODSP_C_HEAP_H
#define AUDIODSP_C_HEAP_H

#include <stdlib.h>

#if (defined(PICO_RP2040) || defined(PICO_RP2350)) && !defined(CIRCUITPY)
#include "py/mpconfig.h"
#if !MICROPY_TRACKED_ALLOC
#error "audiodsp on rp2 needs MICROPY_TRACKED_ALLOC: the C library has no heap there"
#endif
#define AUDIODSP_C_HEAP_TRACKED (1)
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

// A native module can't reach the C library's heap. Its buffers come from the
// collected one, where the object that points to a buffer keeps it. Zeroing
// every fresh block clears any leftover heap addresses from earlier sweeps, and
// matches what Tremor's error teardown expects when a header fails halfway.
#if defined(MICROPY_ENABLE_DYNRUNTIME) && MICROPY_ENABLE_DYNRUNTIME
#include <string.h>

static inline void *audiodsp_dyn_calloc(size_t count, size_t size) {
    if (size != 0 && count > (size_t)-1 / size) {
        return NULL;
    }
    size_t n = count * size;
    void *p = m_malloc_maybe(n);
    if (p != NULL) {
        memset(p, 0, n);
    }
    return p;
}

#undef malloc
#undef calloc
#undef realloc
#undef free
#define malloc(n) audiodsp_dyn_calloc(1, (n))
#define calloc(n, size) audiodsp_dyn_calloc((n), (size))
#define realloc(p, n) m_realloc_maybe((p), (n), true)
#define free(p) m_free(p)
#endif

#endif // AUDIODSP_C_HEAP_H
