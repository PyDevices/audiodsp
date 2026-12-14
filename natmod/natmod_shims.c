// SPDX-FileCopyrightText: 2026 Brad Barnett
//
// SPDX-License-Identifier: MIT
//
// The MicroPython and libc functions the modules call that a native module
// isn't handed. natmod_prefix.h points the usual names here, and only the ones
// a module uses are linked into it.

#include "py/stream.h"

mp_obj_t natmod_call_1(mp_obj_t fun, mp_obj_t arg) {
    return mp_call_function_n_kw(fun, 1, 0, &arg);
}

mp_obj_t natmod_call_2(mp_obj_t fun, mp_obj_t a, mp_obj_t b) {
    mp_obj_t args[2] = { a, b };
    return mp_call_function_n_kw(fun, 2, 0, args);
}

// Every key looked up here is a qstr, so equal means identical.
mp_map_elem_t *natmod_map_lookup(mp_map_t *map, mp_obj_t index, mp_map_lookup_kind_t kind) {
    (void)kind; // only ever MP_MAP_LOOKUP
    for (size_t i = 0; i < map->alloc; i++) {
        if (map->table[i].key == index) {
            return &map->table[i];
        }
    }
    return NULL;
}

// The modules only ask this of keyword arguments' names, which the interpreter
// has already made qstrs.
qstr natmod_obj_str_get_qstr(mp_obj_t o) {
    if (((mp_uint_t)o & 7) != 2) {
        mp_raise_TypeError(MP_ERROR_TEXT("not a keyword"));
    }
    return MP_OBJ_QSTR_VALUE(o);
}

void natmod_map_init_fixed_table(mp_map_t *map, size_t n, const mp_obj_t *table) {
    map->alloc = n;
    map->used = n;
    map->all_keys_are_qstrs = 1;
    map->is_fixed = 1;
    map->is_ordered = 1;
    map->table = (mp_map_elem_t *)table;
}

bool natmod_obj_get_int_maybe(mp_const_obj_t arg, mp_int_t *value) {
    const mp_obj_type_t *type = mp_obj_get_type((mp_obj_t)arg);
    if (type != &mp_type_int && type != &mp_type_bool) {
        return false;
    }
    *value = mp_obj_get_int((mp_obj_t)arg);
    return true;
}

bool natmod_obj_get_float_maybe(mp_obj_t arg, mp_float_t *value) {
    const mp_obj_type_t *type = mp_obj_get_type(arg);
    if (type != &mp_type_int && type != &mp_type_float && type != &mp_type_bool) {
        return false;
    }
    *value = mp_obj_get_float(arg);
    return true;
}

typedef struct {
    char *buf;
    size_t len, alloc;
} natmod_text_t;

static void natmod_text_add(void *data, const char *s, size_t n) {
    natmod_text_t *t = data;
    if (t->len + n > t->alloc) {
        size_t grow = t->len + n + 32;
        t->buf = m_renew(char, t->buf, t->alloc, grow);
        t->alloc = grow;
    }
    memcpy(t->buf + t->len, s, n);
    t->len += n;
}

mp_obj_t natmod_new_exception_msg_vlist(const mp_obj_type_t *type, const char *fmt, va_list ap) {
    natmod_text_t t = { NULL, 0, 0 };
    mp_print_t print = { &t, natmod_text_add };
    mp_vprintf(&print, fmt, ap);
    mp_obj_t msg = mp_obj_new_str(t.buf, t.len);
    return mp_call_function_n_kw(MP_OBJ_FROM_PTR(type), 1, 0, &msg);
}

MP_NORETURN void natmod_raise_msg_varg(const mp_obj_type_t *type, const char *fmt, ...) {
    va_list ap;
    va_start(ap, fmt);
    mp_obj_t exc = natmod_new_exception_msg_vlist(type, fmt, ap);
    va_end(ap);
    nlr_raise(exc);
}

void natmod_obj_print_helper(const mp_print_t *print, mp_obj_t o, mp_print_kind_t kind) {
    mp_obj_t text = mp_call_function_1(
        mp_load_global(kind == PRINT_STR ? MP_QSTR_str : MP_QSTR_repr), o);
    mp_printf(print, "%s", mp_obj_str_get_str(text));
}

void natmod_vstr_init_len(vstr_t *vstr, size_t len) {
    vstr->buf = m_new(char, len + 1);
    vstr->alloc = len + 1;
    vstr->len = len;
    vstr->fixed_buf = false;
}

mp_obj_t natmod_new_bytearray(size_t n, const void *items) {
    mp_obj_t bytes = mp_obj_new_bytes((const byte *)items, n);
    return mp_call_function_1(mp_load_global(MP_QSTR_bytearray), bytes);
}

mp_obj_t natmod_new_memoryview(size_t n, void *items) {
    return mp_call_function_1(mp_load_global(MP_QSTR_memoryview),
        mp_obj_new_bytearray_by_ref(n, items));
}

mp_uint_t natmod_stream_rw(mp_obj_t stream, void *buf, mp_uint_t size, int *errcode, byte flags) {
    const mp_stream_p_t *proto = MP_OBJ_TYPE_GET_SLOT(mp_obj_get_type(stream), protocol);
    byte *at = buf;
    mp_uint_t done = 0;
    *errcode = 0;
    while (done < size) {
        mp_uint_t n = (flags & MP_STREAM_RW_WRITE)
            ? proto->write(stream, at + done, size - done, errcode)
            : proto->read(stream, at + done, size - done, errcode);
        if (n == MP_STREAM_ERROR) {
            return done;
        }
        if (n == 0 || (flags & MP_STREAM_RW_ONCE)) {
            return done + n;
        }
        done += n;
    }
    return done;
}

mp_off_t natmod_stream_seek(mp_obj_t stream, mp_off_t offset, int whence, int *errcode) {
    const mp_stream_p_t *proto = MP_OBJ_TYPE_GET_SLOT(mp_obj_get_type(stream), protocol);
    struct mp_stream_seek_t seek = { .offset = offset, .whence = whence };
    if (proto->ioctl(stream, MP_STREAM_SEEK, (uintptr_t)&seek, errcode) == MP_STREAM_ERROR) {
        return (mp_off_t)-1;
    }
    return seek.offset;
}

// What CircuitPython's named tuples call in MicroPython, under its own names.
size_t mp_obj_namedtuple_find_field(const mp_obj_namedtuple_type_t *type, qstr name) {
    for (size_t i = 0; i < type->n_fields; i++) {
        if (type->fields[i] == name) {
            return i;
        }
    }
    return (size_t)-1;
}

void mp_obj_attrtuple_print_helper(const mp_print_t *print, const qstr *fields, mp_obj_tuple_t *o) {
    for (size_t i = 0; i < o->len; i++) {
        mp_printf(print, "%s%q=", i ? ", " : "(", fields[i]);
        mp_obj_print_helper(print, o->items[i], PRINT_REPR);
    }
    mp_print_str(print, ")");
}

static mp_obj_t natmod_identity(mp_obj_t self) {
    return self;
}
MP_DEFINE_CONST_FUN_OBJ_1(natmod_identity_obj, natmod_identity);

__attribute__((optimize("no-tree-loop-distribute-patterns")))
size_t strlen(const char *s) {
    const char *p = s;
    while (*p) {
        p++;
    }
    return (size_t)(p - s);
}

int memcmp(const void *a, const void *b, size_t n) {
    const unsigned char *x = a, *y = b;
    for (size_t i = 0; i < n; i++) {
        if (x[i] != y[i]) {
            return x[i] < y[i] ? -1 : 1;
        }
    }
    return 0;
}

void *memchr(const void *s, int c, size_t n) {
    const unsigned char *p = s;
    unsigned char want = (unsigned char)c;
    for (size_t i = 0; i < n; i++) {
        if (p[i] == want) {
            return (void *)(p + i);
        }
    }
    return NULL;
}

// Where the xtensa maths library reports an error. Nothing reads it.
int natmod_errno;
int *__errno(void) {
    return &natmod_errno;
}

// A native module can't read the interpreter's stack limit. mp_iternext checks
// the stack before it calls a type's iternext, so an iterator that asks for its
// own next item steps down the stack with a check at every step, and the
// interpreter raises before any step passes the limit. STEP stays well inside
// the margin a port keeps below that limit (1 KB on esp32).
#define NATMOD_STACK_STEP (256)

typedef struct {
    mp_obj_base_t base;
    uintptr_t start;
    size_t bytes;
} natmod_stack_walk_t;

static mp_obj_t natmod_stack_walk_iternext(mp_obj_t self_in) {
    natmod_stack_walk_t *self = MP_OBJ_TO_PTR(self_in);
    volatile char step[NATMOD_STACK_STEP];
    step[0] = 0;
    if (self->start - (uintptr_t)&step[0] < self->bytes) {
        mp_iternext(self_in);
    }
    return step[0] == 0 ? MP_OBJ_STOP_ITERATION : mp_const_none;
}

static MP_DEFINE_CONST_OBJ_TYPE(
    natmod_stack_walk_type,
    MP_QSTR_iterator,
    MP_TYPE_FLAG_ITER_IS_ITERNEXT,
    iter, natmod_stack_walk_iternext
    );

bool natmod_stack_has(size_t bytes) {
    natmod_stack_walk_t walk = { { &natmod_stack_walk_type }, (uintptr_t)&walk, bytes };
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_iternext(MP_OBJ_FROM_PTR(&walk));
        nlr_pop();
        return true;
    }
    return false;
}
