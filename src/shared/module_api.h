// SPDX-FileCopyrightText: 2026 Brad Barnett
//
// SPDX-License-Identifier: MIT
//
// How one C module calls another: a table of functions, published as the
// module attribute `_api` and looked up by import. The provider's header
// declares its table; the consumer includes that header and calls through the
// pointer. Nothing is resolved by the linker, so either module builds without
// the other, and a native .mpy uses the same table as a module in firmware.
//
// The rules a table follows:
// - Its first member is a module_api_head_t.
// - Within a version, functions are only added at the end. A consumer asks for
//   the size it was compiled with, so an older provider is refused, not
//   misread. Any other change raises the version.
// - A native .mpy names MP_QSTR__api and MP_QSTR_ImportError in one of its own
//   .c files, because its build collects qstrs from sources and not headers.
// - Look it up on the interpreter's thread, when an object is created or a
//   native module is imported, and keep the pointer in that object. Never look
//   it up from an interrupt or another task, and never keep it in a C static
//   across a soft reset: a native module's table is gone by then.
#ifndef MODULE_API_H
#define MODULE_API_H

#include "module_api_head.h"
#include "py/runtime.h"
#include "py/objstr.h"

// Publishes a const table from a module in firmware. Put
//   { MP_ROM_QSTR(MP_QSTR__api), MP_ROM_PTR(&name) }
// in the module's globals. A native module fills its table when it is
// imported and stores mp_obj_new_bytearray_by_ref(sizeof(table), &table).
#define MODULE_API_DEFINE_OBJ(name, table) \
    static const MP_DEFINE_BYTES_OBJ(name, &(table), sizeof(table))

// The table in an imported module, or NULL if it has none this caller can use.
static inline const void *module_api_check(const mp_buffer_info_t *buf, uint16_t version, size_t size) {
    const module_api_head_t *head = (const module_api_head_t *)buf->buf;
    if (buf->len < sizeof(*head) || (uintptr_t)head % __alignof__(void *) != 0
        || head->magic != MODULE_API_MAGIC
        || head->version != version || head->size < size || buf->len < head->size) {
        return NULL;
    }
    return head;
}

static inline const void *module_api_lookup(mp_obj_t mod, qstr module, uint16_t version, size_t size) {
    mp_obj_t dest[2];
    mp_load_method_maybe(mod, MP_QSTR__api, dest);
    mp_buffer_info_t buf;
    const void *api = NULL;
    if (dest[0] != MP_OBJ_NULL && mp_get_buffer(dest[0], &buf, MP_BUFFER_READ)) {
        api = module_api_check(&buf, version, size);
    }
    if (api == NULL) {
        #if defined(MICROPY_ENABLE_DYNRUNTIME) && MICROPY_ENABLE_DYNRUNTIME
        mp_raise_msg((const mp_obj_type_t *)mp_load_global(MP_QSTR_ImportError), MP_ERROR_TEXT("C module version mismatch"));
        #else
        mp_raise_msg_varg(&mp_type_ImportError, MP_ERROR_TEXT("%q: C module version mismatch"), module);
        #endif
    }
    return api;
}

static inline const void *module_api_require(qstr module, uint16_t version, size_t size) {
    mp_obj_t mod = mp_import_name(module, mp_const_none, MP_OBJ_NEW_SMALL_INT(0));
    return module_api_lookup(mod, module, version, size);
}

#if !(defined(MICROPY_ENABLE_DYNRUNTIME) && MICROPY_ENABLE_DYNRUNTIME)
// The same, for a module the caller can do without: NULL when it isn't
// installed. A version mismatch still raises, so it can't pass for "absent".
static inline const void *module_api_find(qstr module, uint16_t version, size_t size) {
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_obj_t mod = mp_import_name(module, mp_const_none, MP_OBJ_NEW_SMALL_INT(0));
        nlr_pop();
        // Only import failure means absent. An installed provider must have a usable table.
        return module_api_lookup(mod, module, version, size);
    }
    if (mp_obj_exception_match(MP_OBJ_FROM_PTR(nlr.ret_val), MP_OBJ_FROM_PTR(&mp_type_ImportError))) {
        return NULL;
    }
    nlr_jump(nlr.ret_val);
}
#endif

#endif // MODULE_API_H
