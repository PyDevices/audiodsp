# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT
"""Build audiodsp's modules as native `.mpy` files for stock MicroPython.

    python natmod/build.py --mpy-dir ../micropython --arch xtensawin \\
        --out build-natmod audiocore audiotone audiofx=audiospace+audioutility

Each argument is one `.mpy`: a module by its own name, or `name=a+b+c` for one
file that holds the classes of several. MicroPython's `tools/mpy_ld.py` does the
last step, so it needs `pyelftools`, and `ar` for the libraries.

For an ESP32-P4 use rv32imafc: rv32imc files also load there, but do their
float maths in software, about ten times slower.

The modules' sources are the ones the firmware compiles. Two things in them
can't go into a native module as they stand, and this script deals with both:

- Their tables hold names (qstrs) and pointers to MicroPython's own types, and
  neither has a value until the module is imported. The script compiles the
  sources twice with two different sets of stand-in numbers. The bytes that
  differ are the places to fill in, and it links the list into the module,
  whose `mpy_init` fills them. If any code differs, the build stops.
- The effects share audiocore's lock and clock. In every module but audiocore,
  natmod_core.c stands in for the files that own them, and calls the audiocore
  it finds at import through its function table.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SRC = ROOT / "src"

COMMON = [
    "-std=c99", "-Os", "-DNDEBUG", "-DNO_QSTR", "-DMICROPY_ENABLE_DYNRUNTIME",
    "-fno-math-errno", "-fpic", "-fno-common", "-U_FORTIFY_SOURCE", "-ffunction-sections", "-fdata-sections",
    "-Werror=implicit-function-declaration", "-Werror=int-conversion",
    "-Werror=incompatible-pointer-types",
]
ARCHS = {
    "x64": ("x86_64-linux-gnu-", ["-fno-stack-protector"], "DOUBLE"),
    "xtensawin": ("xtensa-esp32-elf-", [], "FLOAT"),
    "rv32imc": ("riscv64-unknown-elf-", [
        "-march=rv32imc", "-mabi=ilp32", "-mno-relax", "-msmall-data-limit=0",
        "-specs=picolibc.specs"], "FLOAT"),
}
# For a chip with an FPU, such as the ESP32-P4. Stock MicroPython's native code
# passes floats in integer registers, so that stays; the maths inside a module
# uses the FPU. The firmware expects the fs registers to survive a call, but this
# calling convention doesn't save them, so a module must leave them alone.
ARCHS["rv32imafc"] = (ARCHS["rv32imc"][0], [
    "-march=rv32imafc", *ARCHS["rv32imc"][1][1:], *(f"-ffixed-fs{n}" for n in range(12))], "FLOAT")
# The name MicroPython's own tools and loader know an architecture by.
LOADS_AS = {"rv32imafc": "rv32imc"}

# Import names supported by the native build.
NATIVE_MODULES = (
    "audiocore", "audiodelays", "audiofilters", "audiofreeverb", "audiomixer",
    "audiomp3", "audiospace", "audiospeed", "audiotone", "audioutility",
    "audiovoices", "audiovorbis", "synthio",
)

# The files that own what must exist once in a program. Only audiocore has them.
CORE_ONLY = {
    "audiocore/pull.c", "audiocore/block_clock.c",
    "shared/audiodsp_port.c", "shared/audiodsp_pump_lock.c",
}
# Never part of a native module.
LEFT_OUT = ("cpython/", "circuitpython/", "audiopump/", "mp_libc_shim.c")

# Helix's MP3 decoder, fetched into .deps/mp3 by scripts/fetch_deps.sh.
# buffers.c is compiled through src/audiomp3/mp3_buffers.c.
MP3_SOURCES = (
    "bitstream.c", "dct32.c", "dequant.c", "dqchan.c", "huffman.c",
    "hufftabs.c", "imdct.c", "mp3dec.c", "mp3tabs.c", "polyphase.c",
    "scalfact.c", "stproc.c", "subband.c", "trigtabs.c",
)

# mpy_ld links these itself, in code and in data.
LINKED = {
    "mp_type_type", "mp_type_str", "mp_type_list", "mp_type_dict", "mp_type_Exception",
    "mp_type_fun_builtin_0", "mp_type_fun_builtin_1", "mp_type_fun_builtin_2",
    "mp_type_fun_builtin_3", "mp_type_fun_builtin_var",
}
# The rest of MicroPython's types are looked up at import, by name unless
# there's an expression here.
LOOKUPS = {
    "mp_type_module": "mp_obj_get_type(mp_import_name(MP_QSTR_sys, mp_const_none, MP_OBJ_NEW_SMALL_INT(0)))",
    "mp_type_NoneType": "mp_obj_get_type(mp_const_none)",
    "mp_const_empty_tuple_obj": "MP_OBJ_TO_PTR(mp_obj_new_tuple(0, NULL))",
    # What CircuitPython's named tuples take from the tuple type.
    **{f"mp_obj_tuple_{f}": "MP_OBJ_TYPE_GET_SLOT((const mp_obj_type_t *)mp_load_global(MP_QSTR_tuple), %s)" % slot
       for f, slot in (("unary_op", "unary_op"), ("binary_op", "binary_op"), ("subscr", "subscr"), ("getiter", "iter"))},
}

BASES = (0x5000, 0x2000)
OBJECT_IDS = 0x800

TOKEN = re.compile(
    r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|^[ \t]*#.*$|[A-Za-z_]\w*|[{}();]|[^\s\w]|\d\w*', re.M)


def run(cmd, **kw):
    """Run a command, and stop the build with its output if it fails."""
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    if r.returncode:
        raise BuildError(" ".join(map(str, cmd))[:300] + "\n" + (r.stdout + r.stderr)[-6000:])
    return r.stdout


class BuildError(Exception):
    """A step failed, or a source can't go into a native module."""


def rewrite(text, name_in_code, name_in_data):
    """Replace each qstr and looked-up type, one way in code and another in data.

    Data is everything at file scope, and a `static` variable in a function.
    """
    out, at = [], 0
    depth, in_function, static_at, previous = 0, False, None, ""
    for m in TOKEN.finditer(text):
        t = m.group()
        c = t[0]
        if c == "{":
            if depth == 0:
                in_function = previous == ")"
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                in_function, static_at = False, None
        elif c == ";":
            if static_at == depth:
                static_at = None
        elif t == "static" and in_function:
            static_at = depth
        elif replaceable(t) and not declaration(text, m):
            new = (name_in_code if in_function and static_at is None else name_in_data)(t)
            if new is not None:
                out.append(text[at:m.start()])
                out.append(new)
                at = m.end()
        previous = t
    out.append(text[at:])
    return "".join(out)


def replaceable(t):
    """Whether a name has no value until the module is imported."""
    return t.startswith("MP_QSTR_") or t in LOOKUPS or t.startswith("mp_type_") and t not in LINKED


def declaration(text, m):
    """Whether this mention of a type or function only declares it."""
    if m.group().startswith("MP_QSTR_"):
        return False
    line = text[text.rfind("\n", 0, m.start()) + 1:m.start()]
    return "extern" in line or text[m.end()] == "("


STATIC = re.compile(r"^static\b([^;(){}=]*)(?=[;=])", re.M)


def share_variables(text):
    """Make some of each file's own data global.

    mpy_ld can't reach a static variable. And gcc may copy a value out of a
    table into code, where a name can't be filled in later; it doesn't for a
    weak one.
    """
    shared = set()

    def one(m):
        constant = "const" in m[1].split() and "*" not in m[1]
        if constant and (text[m.end()] == ";" or "MP_QSTR_" not in text[m.end():text.find(";", m.end())]
                         or "mp_rom_map_elem_t" in m[1]):
            return m[0]
        shared.add(re.match(r"[^\[]*?(\w+)\s*(\[|$)", m[1])[1])
        return ("__attribute__((weak)) " if constant else "") + m[1].lstrip()
    text = STATIC.sub(one, text)
    for name in shared:  # and a table's forward declaration, to match
        text = re.sub(rf"^static(\b[^;(){{}}=]*\b{name}\s*\[[^;=]*;)", r"extern\1", text, flags=re.M)
    return text


class Toolchain:
    """The compiler, linker and flags for one architecture."""

    def __init__(self, arch, mpy_dir, cross, work, mp3_dir=None, jobs=None):
        prefix, flags, float_impl = ARCHS[arch]
        self.arch, self.mpy_dir, self.work, self.mp3_dir = LOADS_AS.get(arch, arch), mpy_dir, work, mp3_dir
        self.jobs = jobs
        self.cross = cross if cross is not None else prefix
        self.flags = COMMON + flags
        self.includes = [
            f"-I{HERE}", f"-I{SRC}", f"-I{mpy_dir}", '-DMP_CONFIGFILE="natmod_config.h"',
            f"-DMICROPY_FLOAT_IMPL=MICROPY_FLOAT_IMPL_{float_impl}",
            "-include", str(HERE / "natmod_prefix.h")]
        if mp3_dir is not None:
            self.includes += [f"-I{mp3_dir}"]
            if arch != "x64":
                self.includes += ["-DMP3DEC_GENERIC"]
        version = (ROOT / "VERSION").read_text().strip()
        revision = subprocess.run(
            ["git", "-C", str(ROOT), "describe", "--tags", "--match", "v[0-9]*", "--always",
             "--dirty", "--abbrev=7"], capture_output=True, text=True).stdout.strip() or "unknown"
        self.version = [f'-DAUDIODSP_VERSION="{version}"', f'-DAUDIODSP_REVISION="{revision}"']

    def tool(self, name):
        return self.cross + name

    def preprocess(self, path):
        extra = self.version if path.name == "audiodsp_build.c" else []
        return share_variables(run([self.tool("gcc"), "-E", *self.flags, *self.includes, *extra, path]))

    def compile(self, text, stem):
        """Compile preprocessed text, reusing the object if it's unchanged."""
        key = hashlib.sha1((" ".join([self.cross, *self.flags]) + text).encode()).hexdigest()[:20]
        obj = self.work / "obj" / f"{stem}-{key}.o"
        if not obj.exists():
            source = obj.with_suffix(".i")
            source.write_text(text)
            tmp = obj.with_suffix(".tmp")
            run([self.tool("gcc"), *self.flags, "-x", "cpp-output", "-c", source, "-o", tmp])
            tmp.rename(obj)
            source.unlink()
        return obj

    def symbols(self, obj):
        """The global names an object defines, and those it needs."""
        defined, needed = set(), set()
        for line in run([self.tool("nm"), "-g", obj]).splitlines():
            kind, name = line.split()[-2:]
            (needed if kind in "Uw" else defined).add(name)
        return defined, needed

    def libraries(self):
        """The maths and compiler support libraries, in link order."""
        gcc = [self.tool("gcc"), *self.flags]
        libgcc = run([*gcc, "-print-libgcc-file-name"]).strip()
        if self.arch == "xtensawin":
            return [Path(run([*gcc, "-print-file-name=libm.a"]).strip()), libgcc]
        # The others' own maths libraries can't go into a native module: x64's
        # picks its functions at load time, and RISC-V's only works at a fixed
        # address. So build the ones MicroPython carries.
        return [self.local_libm(), libgcc]

    def local_libm(self):
        lib = self.work / "libm.a"
        if not lib.exists():
            objs = []
            # Some of its names are ones a hosted math.h also declares.
            names = self.work / "libm_names.h"
            names.write_text("#include <math.h>\n" + "".join(
                f"#define __{f} k_{f}\n" for f in ("sin", "cos", "tan", "signbit", "fpclassify")))
            lib_dir = self.mpy_dir / "lib"
            sources = [HERE / "natmod_libm.c", *sorted((lib_dir / "libm_dbl").glob("*.c"))]
            if self.arch != "x64":
                sources += sorted((lib_dir / "libm").glob("*.c"))
            for src in sources:
                if not src.name.startswith("thumb_"):
                    objs.append(self.work / "obj" / f"{src.parent.name}-{src.stem}.o")
                    run([self.tool("gcc"), *self.flags, "-fno-builtin", "-w", "-include", names, "-c", src, "-o", objs[-1]])
            run([self.tool("ar"), "rcs", lib, *objs])
        return lib


class Pool:
    """Every source file, preprocessed once, with what each defines and needs."""

    def __init__(self, tools):
        self.tools = tools
        files = [p for p in SRC.rglob("*.c") if not p.relative_to(SRC).as_posix().startswith(LEFT_OUT)]
        files += [HERE / "natmod_core.c", HERE / "natmod_shims.c"]
        if tools.mp3_dir is not None:
            files += [tools.mp3_dir / s for s in MP3_SOURCES]

        def rel(p):
            if SRC in p.parents:
                return p.relative_to(SRC).as_posix()
            if HERE in p.parents:
                return p.relative_to(HERE).as_posix()
            return f"mp3/{p.name}"
        self.name = {p: rel(p) for p in files}
        self.text, self.defined, self.needed, self.failed = {}, {}, {}, {}
        with concurrent.futures.ThreadPoolExecutor(tools.jobs) as ex:
            list(ex.map(self.add, files))

    def add(self, path):
        name = self.name[path]
        try:
            text = self.tools.preprocess(path)
            # In this first pass each name in code is a symbol, so the linker
            # can say which ones are left once it has dropped unused code.
            obj = self.tools.compile(
                rewrite(text, self.first_in_code, lambda t: first_in_data(t)), stem(name))
        except BuildError as e:
            self.failed[name] = str(e)
            return
        self.text[name] = text
        self.defined[name], self.needed[name] = self.tools.symbols(obj)
        self.first = getattr(self, "first", {})
        self.first[name] = obj

    @staticmethod
    def first_in_code(t):
        if t.startswith("MP_QSTR_"):
            return f"(({{ extern const uint16_t natmod_q_{t[8:]}; natmod_q_{t[8:]}; }}))"
        return looked_up(t, f"({{ extern const char natmod_t_{t}[]; natmod_t_{t}; }})")

    def closure(self, modules, core):
        """The files that make up `modules`, starting from the ones that define them."""
        out = {"natmod_core.c"} if core else CORE_ONLY
        owner = {}
        for name, syms in self.defined.items():
            if name not in out:
                for s in syms:
                    owner.setdefault(s, name)
        todo, used = [f"{m}_module" for m in modules], ["natmod_shims.c"]
        for m in todo:
            if m not in owner:
                raise BuildError(f"no file defines {m}; these didn't compile:\n" + "\n".join(
                    f"{n}: {first_errors(e)}" for n, e in self.failed.items() if n.startswith(m[:-7])))
        if not core:
            todo.append("natmod_core_find")
        while todo:
            name = owner.get(todo.pop())
            if name and name not in used:
                used.append(name)
                todo += self.needed[name]
        # The linker would quietly keep one of two weak tables with one name.
        seen = {}
        for name in used:
            for symbol in self.defined[name]:
                if seen.setdefault(symbol, name) != name:
                    raise BuildError(f"{seen[symbol]} and {name} both define {symbol}")
        return used


def first_errors(text):
    """The first few errors of a compiler's output."""
    return "\n".join([line for line in text.splitlines() if "error:" in line][:4])


def stem(name):
    return name.replace("/", "-")[:-2]


def first_in_data(t):
    return "(0x5000)" if t.startswith("MP_QSTR_") else looked_up(t, "0x5800")


def looked_up(t, pointer):
    """A MicroPython object or function as C, given where its address is."""
    if t.startswith("mp_type_"):
        return f"(*(const mp_obj_type_t *)({pointer}))"
    return f"((const void *)({pointer}))"


INIT = """\
#include "natmod_prefix.h"
#include "shared/module_api.h"

extern const uint16_t natmod_fixups[];
extern char natmod_rodata[], natmod_relro[];
const void *natmod_objs[%(objects)d];
void natmod_core_find(void);
%(externs)s

static const uint16_t *natmod_fix(char *base, const uint16_t *f) {
    for (uint32_t n = *f++; n > 0; n--, f += 2) {
        char *at = base + 2 * (uint32_t)f[0];
        const uint32_t id = f[1] & 0x0fff;
        if (id >= %(object_ids)d) {
            *(const void **)at = natmod_objs[id - %(object_ids)d];
        } else if (f[1] & 0x8000) {
            *(uintptr_t *)at = (uintptr_t)MP_OBJ_NEW_QSTR(mp_native_qstr_table[id]);
        } else {
            *(uint16_t *)at = mp_native_qstr_table[id];
        }
    }
    return f;
}

static void natmod_publish(const mp_obj_module_t *module) {
    const mp_map_t *map = &module->globals->map;
    for (size_t i = 0; i < map->alloc; i++) {
        const qstr name = MP_OBJ_QSTR_VALUE(map->table[i].key);
        if (name != MP_QSTR___name__) {
            mp_store_global(name, map->table[i].value);
        }
    }
}

mp_obj_t mpy_init(mp_obj_fun_bc_t *self, size_t n_args, size_t n_kw, mp_obj_t *args) {
    MP_DYNRUNTIME_INIT_ENTRY
#if __riscv_flen
    // Nothing in the file tells the loader it needs an FPU, so ask the chip.
    uint32_t misa;
    __asm__ volatile ("csrr %%0, misa" : "=r" (misa));
    if (!(misa & 1 << ('F' - 'A'))) {
        mp_raise_msg(&mp_type_ImportError, MP_ERROR_TEXT("needs a chip with an FPU"));
    }
#endif
%(lookups)s
    natmod_fix(natmod_relro, natmod_fix(natmod_rodata, natmod_fixups));
%(body)s
    MP_DYNRUNTIME_INIT_EXIT
}
"""


class Module:
    """One `.mpy` file: its sources, the names it uses and the link."""

    def __init__(self, tools, pool, name, modules, out):
        self.tools, self.pool, self.name, self.modules, self.out = tools, pool, name, modules, out
        self.core = "audiocore" in modules
        self.dir = tools.work / name
        shutil.rmtree(self.dir, ignore_errors=True)
        self.dir.mkdir(parents=True)

    def init_source(self, objects):
        lookups = "\n".join(
            "    natmod_objs[%d] = %s;" % (i, LOOKUPS.get(t, f"MP_OBJ_TO_PTR(mp_load_global(MP_QSTR_{t[8:]}))"))
            for i, t in enumerate(objects))
        body = []
        if not self.core:
            # The module's own reference keeps audiocore's table from being
            # collected for as long as this module's functions can be called.
            body += ["    natmod_core_find();",
                     "    mp_store_global(MP_QSTR__core, mp_import_name(MP_QSTR_audiocore, "
                     "mp_const_none, MP_OBJ_NEW_SMALL_INT(0)));"]
        body += [f"    natmod_publish(&{m}_module);" for m in self.modules]
        if "audiovoices" in self.modules:
            # Keep the renderer and both pairs of types in synthio.mpy.
            # A bundle has one namespace, so expose the extended pair there.
            if "synthio" in self.modules:
                lookup = "mp_load_global("
            else:
                body += ["    mp_obj_t synthio = mp_import_name(MP_QSTR_synthio, mp_const_none, MP_OBJ_NEW_SMALL_INT(0));",
                         "    mp_store_global(MP_QSTR__synthio, synthio);"]
                lookup = "mp_load_attr(synthio, "
            body += [f"    mp_store_global(MP_QSTR_Note, {lookup}MP_QSTR__voice_note));",
                     f"    mp_store_global(MP_QSTR_Synthesizer, {lookup}MP_QSTR__voice_synth));"]
        return INIT % {
            "objects": max(1, len(objects)), "object_ids": OBJECT_IDS, "lookups": lookups,
            "externs": "\n".join(f"extern const mp_obj_module_t {m}_module;" for m in self.modules),
            "body": "\n".join(body)}

    def link(self, objs, out, script="merge.ld", libs=True, gc=True):
        cmd = [self.tools.tool("ld"), "-r", "-T", HERE / script, "-o", out]
        cmd += ["-m", "elf32lriscv"] if self.tools.arch == "rv32imc" else []
        cmd += ["--no-relax"] if self.tools.arch != "x64" else []
        cmd += ["--gc-sections", "-u", "mpy_init"] if gc else []
        cmd += objs
        if libs:
            cmd += ["--start-group", *self.tools.libraries(), "--end-group"]
        run(cmd)
        if gc:
            # ld -r --gc-sections drops unused code, and leaves the names only
            # that code asked for in the symbol table.
            run([self.tools.tool("strip"), "--strip-unneeded", out])
        return out

    def build(self):
        tools, pool = self.tools, self.pool
        used = pool.closure(self.modules, self.core)

        # First pass: which names and types are left in the linked code.
        data_names, data_types = set(), set()

        def note(t):
            (data_names if t.startswith("MP_QSTR_") else data_types).add(t)
        for name in used:
            rewrite(pool.text[name], lambda t: None, note)
        init = self.dir / "init.c"
        objects = sorted(data_types)
        for _ in range(2):  # the types found in code add lookups to mpy_init
            init.write_text(self.init_source(objects))
            first = tools.compile(
                rewrite(tools.preprocess(init), pool.first_in_code, first_in_data), self.name + "-init")
            merged = self.link([first, *(pool.first[n] for n in used)], self.dir / "first.o")
            _, needed = tools.symbols(merged)
            objects = sorted(data_types | {s[9:] for s in needed if s.startswith("natmod_t_")})
        names = sorted(data_names | {"MP_QSTR_" + s[9:] for s in needed if s.startswith("natmod_q_")})
        known = {"natmod_fixups", "mp_native_qstr_table", "mp_fun_table", "memcpy", "memset", "memmove",
                 "_GLOBAL_OFFSET_TABLE_"} | LINKED
        missing = sorted(s for s in needed if not s.startswith(("natmod_q_", "natmod_t_")) and s not in known)
        if missing:
            raise BuildError(f"{self.name}: nothing defines {', '.join(missing)}")
        static = {"MP_QSTR_" + q: i + 1 for i, q in enumerate(static_qstrs(tools.mpy_dir))}
        own = [n for n in names if n not in static]
        ids = {n: i + 1 for i, n in enumerate(own)}
        ids.update(static)
        object_ids = {t: i for i, t in enumerate(objects)}
        qstrs = self.dir / "qstrs.h"
        qstrs.write_text("".join(f"#define {n} (mp_native_qstr_table[{ids[n]}])\n" for n in own))

        # Two compiles that differ only in the stand-ins in data.
        def in_code(t):
            if t.startswith("MP_QSTR_"):
                return f"({ids[t]})" if t in static else f"(mp_native_qstr_table[{ids.get(t, 0)}])"
            return looked_up(t, f"natmod_objs[{object_ids.get(t, 0)}]")

        def variant(base):
            def in_data(t):
                if t.startswith("MP_QSTR_"):
                    return f"({ids[t]})" if t in static else f"({base | ids.get(t, 0)})"
                return looked_up(t, f"{base | OBJECT_IDS | object_ids.get(t, 0)}")
            texts = [(self.name + "-init", tools.preprocess(init))]
            texts += [(stem(n), pool.text[n]) for n in used]
            with concurrent.futures.ThreadPoolExecutor(tools.jobs) as ex:
                objs = list(ex.map(
                    lambda a: tools.compile(rewrite(a[1], in_code, in_data), a[0]), texts))
            return self.link(objs, self.dir / f"merged-{base:x}.o")

        a, b = (variant(base) for base in BASES)
        fixups = self.fixups(a, b)
        source = self.dir / "fixups.c"
        source.write_text(
            "#include <stdint.h>\nextern const uint16_t natmod_fixups[];\n"
            "const uint16_t natmod_fixups[] = {" + ", ".join(map(str, fixups)) + "};\n")
        table = self.dir / "fixups.o"
        run([tools.tool("gcc"), *tools.flags, "-c", source, "-o", table])
        whole = self.link([a, table], self.dir / "whole.o", "merge_again.ld", libs=False, gc=False)

        self.check_relocations(whole)
        self.check_registers(whole)

        mpy = self.out / f"{self.name}.mpy"
        log = run([sys.executable, tools.mpy_dir / "tools/mpy_ld.py", "--arch", tools.arch, "--qstrs", qstrs,
                   "-o", mpy, whole])
        sizes = {k: int(v) for k, v in re.findall(r"(\w+) size:\s*(\d+)", log)}
        return {"module": self.name, "holds": self.modules, "arch": tools.arch, "mpy": mpy.stat().st_size,
                **sizes, "qstrs": len(own), "fixups": len(fixups) // 2, "files": used}

    def check_relocations(self, path):
        """Settle two kinds of address that mpy_ld gets wrong."""
        from elftools.elf.elffile import ELFFile

        data = bytearray(path.read_bytes())
        with open(path, "rb") as f:
            elf = ELFFile(f)
            symbols = list(elf.get_section_by_name(".symtab").iter_symbols())
            whole = {s["st_shndx"]: i for i, s in enumerate(symbols) if s["st_info"]["type"] == "STT_SECTION"}
            if self.tools.arch == "rv32imc":
                for s in elf.iter_sections():
                    if s.name == ".rela.text":
                        for r in s.iter_relocations():
                            if r["r_info_type"] == 26:  # R_RISCV_HI20
                                raise BuildError(f"{self.name}: the code at {r['r_offset']:#x} needs "
                                                 f"{symbols[r['r_info_sym']].name} at a fixed address")
            literal = elf.get_section_by_name(".literal")
            relocations = elf.get_section_by_name(".rela.literal")
            for i, r in enumerate(relocations.iter_relocations() if literal else ()):
                # A pointer part-way into a global table. mpy_ld only takes
                # one that counts from the start of the section.
                at = literal["sh_offset"] + r["r_offset"]
                offset, symbol = int.from_bytes(data[at:at + 4], "little"), symbols[r["r_info_sym"]]
                if offset and symbol["st_info"]["type"] != "STT_SECTION":
                    data[at:at + 4] = (offset + symbol["st_value"]).to_bytes(4, "little")
                    info = whole[symbol["st_shndx"]] << 8 | r["r_info_type"]
                    entry = relocations["sh_offset"] + i * relocations["sh_entsize"]
                    data[entry + 4:entry + 8] = info.to_bytes(4, "little")
        path.write_bytes(data)

    def check_registers(self, path):
        """Refuse RISC-V code that would change a float its caller is holding."""
        if self.tools.arch != "rv32imc":
            return
        for line in run([self.tools.tool("objdump"), "-d", path]).splitlines():
            if re.search(r"\bfs\d+\b", line):
                raise BuildError(f"{self.name}: uses a float register that belongs to the caller: {line.strip()}")

    def fixups(self, a, b):
        """Compare the two links: where each stand-in sits, and what it stands for."""
        from elftools.elf.elffile import ELFFile

        def sections(path):
            with open(path, "rb") as f:
                return {s.name: s.data() for s in ELFFile(f).iter_sections()
                        if s.name.startswith((".text", ".literal", ".rodata", ".data"))}
        one, two = sections(a), sections(b)
        if {k: len(v) for k, v in one.items()} != {k: len(v) for k, v in two.items()}:
            raise BuildError(f"{self.name}: the two builds have different sizes")
        out = []
        for name, data in one.items():
            if name not in (".rodata", ".data.rel.ro") and data != two[name]:
                raise BuildError(f"{self.name}: a name in static data is read in {name}, "
                                 "where it can't be filled in")
        for name in (".rodata", ".data.rel.ro"):
            x, y, found, at = one.get(name, b""), two.get(name, b""), [], 0
            while at + 2 <= len(x):
                if x[at:at + 2] == y[at:at + 2]:
                    at += 2
                    continue
                half = [int.from_bytes(v[at:at + 2], "little") for v in (x, y)]
                word = [int.from_bytes(v[at:at + 4], "little") for v in (x, y)]
                if half[0] & 0xf000 == BASES[0] and half[0] - half[1] == BASES[0] - BASES[1]:
                    found += [at // 2, half[0] & 0x0fff]
                    at += 2
                elif word[0] - word[1] == (BASES[0] - BASES[1]) << 3 and word[0] & 7 == 2 and at % 4 == 0:
                    found += [at // 2, 0x8000 | (word[0] >> 3 & 0x0fff)]
                    at += 4
                else:
                    raise BuildError(f"{self.name}: can't tell what is at {name}+{at:#x}")
            if len(x) > 0x1ffff:
                raise BuildError(f"{self.name}: {name} is too large for the list of places")
            out += [len(found) // 2, *found]
        return out


def static_qstrs(mpy_dir):
    """The names every MicroPython has at a fixed number."""
    sys.path.insert(0, str(mpy_dir / "py"))
    return importlib.import_module("makeqstrdata").static_qstr_list


def find_mp3(need_fetch):
    """Where Adafruit_MP3's sources sit, fetching them if audiomp3 is asked for."""
    for candidate in (ROOT / ".deps" / "mp3" / "src", ROOT.parent / "mp3" / "src"):
        if (candidate / "mp3dec.c").is_file():
            return candidate
    if need_fetch and os.environ.get("AUDIODSP_OPTIONAL_DEPS") != "1":
        run(["bash", ROOT / "scripts" / "fetch_deps.sh"])
        candidate = ROOT / ".deps" / "mp3" / "src"
        if (candidate / "mp3dec.c").is_file():
            return candidate
    return None


def main():
    """Parse the command line and build each module named on it."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--mpy-dir", type=Path, required=True, help="a MicroPython checkout, for py/ and tools/")
    p.add_argument("--arch", choices=sorted(ARCHS), default="x64")
    p.add_argument("--cross", help="compiler prefix, if it isn't the usual one or isn't on PATH")
    p.add_argument("--out", type=Path, default=Path("build-natmod"), help="output folder")
    p.add_argument("-j", "--jobs", type=int, help="number of compiler jobs to run concurrently")
    p.add_argument("modules", nargs="+", help="a module, or name=a+b+c")
    args = p.parse_args()
    if args.jobs is not None and args.jobs < 1:
        p.error("--jobs must be positive")
    wanted = {m for spec in args.modules for m in (spec.partition("=")[2] or spec).split("+")}
    unknown = wanted.difference(NATIVE_MODULES)
    if unknown:
        p.error("unsupported native modules: %s. Use one of %s. See docs/reference/modules.md for renamed imports."
                % (", ".join(sorted(unknown)), ", ".join(NATIVE_MODULES)))
    out = args.out.resolve() / args.arch
    work = out / "work"
    (work / "obj").mkdir(parents=True, exist_ok=True)
    tools = Toolchain(args.arch, args.mpy_dir.resolve(), args.cross, work, find_mp3("audiomp3" in wanted), args.jobs)
    pool = Pool(tools)
    (work / "failed.txt").write_text("\n\n".join(f"{n}: {e}" for n, e in sorted(pool.failed.items())))
    failed = 0
    for spec in args.modules:
        name, _, parts = spec.partition("=")
        try:
            got = Module(tools, pool, name, (parts or name).split("+"), out).build()
        except BuildError as e:
            failed += 1
            print(f"{name}: FAILED\n{e}", file=sys.stderr)
            continue
        (work / name / "size.json").write_text(json.dumps(got, indent=1))
        print(f"{name}.mpy {args.arch}: " + ", ".join(
            f"{k} {got[k]}" for k in got if isinstance(got[k], int)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
