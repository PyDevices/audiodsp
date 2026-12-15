// SPDX-FileCopyrightText: 2026 Brad Barnett
//
// SPDX-License-Identifier: MIT
//
// Included ahead of every source in a native build. dynruntime.h routes
// MicroPython's C API through the function table a native module is handed, and
// this file adds the calls that table doesn't have.
#ifndef NATMOD_PREFIX_H
#define NATMOD_PREFIX_H

#define MICROPY_PY_ARRAY (1)
#define AUDIODSP_NATIVE_MODULE (1)

// What build.py fills in when the module is imported.
extern const void *natmod_objs[];

#include <errno.h>
#include <math.h>
#include <stdarg.h>
#include <string.h>

#include "py/builtin.h"
#include "py/dynruntime.h"
#include "py/nlr.h"
#include "py/objnamedtuple.h"
#include "py/objtuple.h"
#include "py/stream.h"

#undef errno
extern int natmod_errno;
#define errno natmod_errno

typedef struct {
    union {
        nlr_buf_t nlr;
        struct {
            nlr_buf_t *prev;
            void *ret_val;
        };
    };
    void *pystack;
} natmod_nlr_buf_t;
#undef nlr_push
#undef nlr_pop
#define nlr_buf_t natmod_nlr_buf_t
#if MICROPY_NLR_SETJMP
#define nlr_push(b) (mp_fun_table.nlr_push(&(b)->nlr), ((int (*)(void *))mp_fun_table.setjmp_)((b)->nlr.jmpbuf))
#else
#define nlr_push(b) (mp_fun_table.nlr_push(&(b)->nlr))
#endif
#define nlr_pop() (mp_fun_table.nlr_pop())

// dynruntime.h asks the interpreter for these. They are the same numbers in
// every build with MicroPython's usual object layout, which is every port with
// a native module architecture this is built for, and as numbers they can be
// used in static data.
#undef MP_OBJ_NEW_QSTR
#undef MP_OBJ_QSTR_VALUE
#undef MP_ROM_QSTR
#define MP_ROM_QSTR(q) ((mp_const_obj_t)((((mp_uint_t)(q)) << 3) | 2))
#define MP_OBJ_NEW_QSTR(q) ((mp_obj_t)((((mp_uint_t)(q)) << 3) | 2))
#define MP_OBJ_QSTR_VALUE(o) (((mp_uint_t)(o)) >> 3)
#undef mp_const_empty_tuple
#define mp_const_empty_tuple ((mp_obj_t)mp_const_empty_tuple_obj)
#undef mp_const_none
#undef mp_const_false
#undef mp_const_true
#define mp_const_none MP_OBJ_NEW_IMMEDIATE_OBJ(0)
#define mp_const_false MP_OBJ_NEW_IMMEDIATE_OBJ(1)
#define mp_const_true MP_OBJ_NEW_IMMEDIATE_OBJ(3)

// build.py writes each of these its own way in code and in static data, so
// they have to reach it as plain names.
#undef mp_type_type
#undef mp_type_NoneType
#undef mp_type_bool
#undef mp_type_int
#undef mp_type_str
#undef mp_type_bytes
#undef mp_type_bytearray
#undef mp_type_tuple
#undef mp_type_list
#undef mp_type_Exception
#undef mp_type_EOFError
#undef mp_type_IndexError
#undef mp_type_KeyError
#undef mp_type_NotImplementedError
#undef mp_type_RuntimeError
#undef mp_type_TypeError
#undef mp_type_ValueError

#undef MP_REGISTER_MODULE
#define MP_REGISTER_MODULE(name, module)

// On RISC-V, firmware for a chip with an FPU passes a float in a float register
// and this module doesn't. Both pass a double in the same place.
#ifdef __riscv
#undef mp_obj_new_float
#undef mp_obj_get_float
#define mp_obj_new_float(f) (mp_obj_new_float_from_d((double)(f)))
#define mp_obj_get_float(o) ((mp_float_t)mp_obj_get_float_to_d((o)))
#endif

#define mp_call_function_0(fun) (mp_call_function_n_kw((fun), 0, 0, NULL))
#define mp_call_function_1(fun, arg) natmod_call_1((fun), (arg))
#define mp_call_function_2(fun, a, b) natmod_call_2((fun), (a), (b))
#define mp_call_method_n_kw(n_args, n_kw, args) (mp_fun_table.call_method_n_kw((n_args), (n_kw), (args)))
#define mp_getiter(o, iter_buf) ((void)(iter_buf), mp_fun_table.getiter((o), NULL))
#define mp_iternext(o) (mp_fun_table.iternext((o)))
#define mp_obj_str_get_qstr natmod_obj_str_get_qstr
#define mp_map_lookup natmod_map_lookup
#define mp_map_init_fixed_table natmod_map_init_fixed_table
#define mp_obj_get_float_maybe natmod_obj_get_float_maybe
#define mp_obj_get_int_maybe natmod_obj_get_int_maybe
#define mp_obj_float_get mp_obj_get_float
#define mp_raise_msg_varg natmod_raise_msg_varg
#define mp_obj_new_exception_msg_vlist natmod_new_exception_msg_vlist
#define mp_print_str(print, s) (mp_printf((print), "%s", (s)))
#define mp_obj_print_helper natmod_obj_print_helper
#define mp_obj_new_bytearray natmod_new_bytearray
#define mp_obj_new_memoryview(typecode, n, items) natmod_new_memoryview((n), (items))
#define mp_stream_rw natmod_stream_rw
#define mp_stream_seek natmod_stream_seek
#define mp_builtin_open_obj (*(const mp_obj_base_t *)MP_OBJ_TO_PTR(mp_load_global(MP_QSTR_open)))
#define vstr_init_len natmod_vstr_init_len
#define mp_obj_new_bytes_from_vstr(v) (mp_obj_new_bytes((const byte *)(v)->buf, (v)->len))
#define mp_identity_obj natmod_identity_obj
#undef m_malloc_maybe
#define m_malloc_maybe(n) (mp_fun_table.realloc_(NULL, (n), false))
// Leaves the lookup to the interpreter, which does the same thing next.
#define mp_convert_member_lookup(self, type, member, dest) ((dest)[1] = MP_OBJ_SENTINEL)

mp_obj_t natmod_call_1(mp_obj_t fun, mp_obj_t arg);
mp_obj_t natmod_call_2(mp_obj_t fun, mp_obj_t a, mp_obj_t b);
mp_map_elem_t *natmod_map_lookup(mp_map_t *map, mp_obj_t index, mp_map_lookup_kind_t kind);
qstr natmod_obj_str_get_qstr(mp_obj_t o);
void natmod_map_init_fixed_table(mp_map_t *map, size_t n, const mp_obj_t *table);
bool natmod_obj_get_int_maybe(mp_const_obj_t arg, mp_int_t *value);
bool natmod_obj_get_float_maybe(mp_obj_t arg, mp_float_t *value);
MP_NORETURN void natmod_raise_msg_varg(const mp_obj_type_t *type, const char *fmt, ...);
mp_obj_t natmod_new_exception_msg_vlist(const mp_obj_type_t *type, const char *fmt, va_list ap);
void natmod_obj_print_helper(const mp_print_t *print, mp_obj_t o, mp_print_kind_t kind);
void natmod_vstr_init_len(vstr_t *vstr, size_t len);
mp_obj_t natmod_new_bytearray(size_t n, const void *items);
mp_obj_t natmod_new_memoryview(size_t n, void *items);
mp_uint_t natmod_stream_rw(mp_obj_t stream, void *buf, mp_uint_t size, int *errcode, byte flags);
mp_off_t natmod_stream_seek(mp_obj_t stream, mp_off_t offset, int whence, int *errcode);
extern const mp_obj_fun_builtin_fixed_t natmod_identity_obj;

// Whether `bytes` more of C stack can be used before the interpreter's limit.
bool natmod_stack_has(size_t bytes);

#endif // NATMOD_PREFIX_H
