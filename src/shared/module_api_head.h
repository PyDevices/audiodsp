// SPDX-FileCopyrightText: 2026 Brad Barnett
//
// SPDX-License-Identifier: MIT
//
// Shared with portable C providers that build without the interpreter.
#ifndef MODULE_API_HEAD_H
#define MODULE_API_HEAD_H

#include <stddef.h>
#include <stdint.h>

#define MODULE_API_MAGIC (0x4950414du) // "MAPI" in memory

typedef struct {
    uint32_t magic;
    uint16_t version;
    uint16_t size; // of the whole table, in bytes
} module_api_head_t;

#define MODULE_API_HEAD(table_type, api_version) \
    { MODULE_API_MAGIC, (api_version), sizeof(table_type) }

#endif
