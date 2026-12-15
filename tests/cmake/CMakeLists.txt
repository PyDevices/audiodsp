# Configure-only harness for audiodsp's CMake glue (audiodsp#35).
#
#   cmake -S tests/cmake -B <build dir> \
#         -DMICROPY_DIR=<micropython checkout> \
#         -DMICROPY_FROZEN_MANIFEST=<this checkout>/manifest.py \
#         -DUSER_C_MODULES=<this checkout>
#
# Nothing in CI ran CMake until this existed: `clean-build.yml` builds through
# `micropython.mk` only, so an edit to `micropython.cmake` -- or to the CMake
# recipe in the README -- could break the standalone CMake path exactly as it
# was broken before, and every workflow would stay green. The whole check is
# the *configure* step, which takes seconds and needs no compiler and no
# firmware: it drives MicroPython's own `py/usermod.cmake` the way a real port
# does, and then asserts what that must have produced.
#
# `project(... NONE)` on purpose: no language is enabled, so this never looks
# for a cross-compiler.
cmake_minimum_required(VERSION 3.16)
project(audiodsp_usermod_configure NONE)

foreach(required MICROPY_DIR USER_C_MODULES)
    if(NOT DEFINED ${required})
        message(FATAL_ERROR "pass -D${required}=<path>")
    endif()
    if(NOT EXISTS ${${required}})
        message(FATAL_ERROR "${required} does not exist: ${${required}}")
    endif()
endforeach()

# What a port does. `usermod.cmake` creates the `usermod` target, includes
# `py/manifest.cmake`, and then includes each USER_C_MODULES entry's
# `micropython.cmake`. A port has `py/py.cmake` set MICROPY_LIB_DIR before
# it gets here; `py/manifest.cmake` reads the manifest's c_module() lines
# only when `${MICROPY_LIB_DIR}/README.md` exists, and with the variable
# unset it warns "micropython-lib not initialised" and names nothing --
# which is how this harness once lost a c_module() without a word.
if(NOT MICROPY_LIB_DIR)
    set(MICROPY_LIB_DIR ${MICROPY_DIR}/lib/micropython-lib)
endif()
# There is no port here, but `makemanifest.py` refuses to run unless
# PORT_DIR is defined (an undefined CMake variable is dropped from its
# argument list, and the failure surfaces as an empty error). The
# manifest uses neither $(PORT_DIR) nor $(BOARD_DIR); this directory
# stands in for both so either would resolve to something real.
if(NOT MICROPY_PORT_DIR)
    set(MICROPY_PORT_DIR ${CMAKE_CURRENT_SOURCE_DIR})
endif()
if(NOT MICROPY_BOARD_DIR)
    set(MICROPY_BOARD_DIR ${CMAKE_CURRENT_SOURCE_DIR})
endif()
include(${MICROPY_DIR}/py/usermod.cmake)

# 1. The targets. `usermod_mpaudio` is this repo's own, named by the
#    c_module() line in manifest.py - so its absence is a failure here, not a
#    warning. (ulab is not audiodsp's: a build that wants it names it.)
foreach(target usermod usermod_mpaudio)
    if(NOT TARGET ${target})
        message(FATAL_ERROR
            "audiodsp's CMake glue did not define the ${target} target")
    endif()
    message(STATUS "audiodsp cmake check: target ${target} ok")
endforeach()

# 2. `usermod_mpaudio` is linked into `usermod`, which is what actually makes
#    a port compile any of it. A target that exists but is not linked builds
#    nothing.
get_target_property(linked usermod INTERFACE_LINK_LIBRARIES)
if(NOT linked MATCHES "usermod_mpaudio")
    message(FATAL_ERROR
        "usermod_mpaudio is not linked into usermod (link libraries: ${linked})")
endif()
message(STATUS "audiodsp cmake check: usermod_mpaudio is linked into usermod")

# 3. The source list is real and every file in it is on disk. A path typo in
#    `micropython.cmake` is invisible until a port compiles, and this is the
#    cheap place to catch it.
get_target_property(sources usermod_mpaudio INTERFACE_SOURCES)
list(LENGTH sources source_count)
if(NOT AUDIODSP_MODULES AND NOT AUDIODSP_LEAVE_OUT AND source_count LESS 50)
    message(FATAL_ERROR
        "usermod_mpaudio carries only ${source_count} sources, which cannot be right")
endif()
foreach(source ${sources})
    if(NOT EXISTS ${source})
        message(FATAL_ERROR "usermod_mpaudio names a source that does not exist: ${source}")
    endif()
endforeach()
message(STATUS "audiodsp cmake check: ${source_count} sources, all present")

# 4. The voice ceiling, printed rather than compared. `micropython.cmake`'s
#    own comment on that line says "no gate anywhere exercises this constant:
#    nothing in .github/ or tools/ invokes CMake", and that is now half true -
#    nothing invokes CMake before this job, but the *value* has been held
#    across all five of its sites by `tests/test_voice_ceiling_consistency.py`
#    since before this harness existed. That test is the authority; this only
#    asserts the CMake path defines it at all, so a deleted line fails here
#    rather than silently falling back to the header default.
get_target_property(definitions usermod_mpaudio INTERFACE_COMPILE_DEFINITIONS)
set(ceiling "")
foreach(definition ${definitions})
    if(definition MATCHES "^CIRCUITPY_SYNTHIO_MAX_CHANNELS=(.+)$")
        set(ceiling ${CMAKE_MATCH_1})
    endif()
endforeach()
if(ceiling STREQUAL "")
    message(FATAL_ERROR
        "the CMake path defines no CIRCUITPY_SYNTHIO_MAX_CHANNELS")
endif()
message(STATUS "audiodsp cmake check: CIRCUITPY_SYNTHIO_MAX_CHANNELS=${ceiling}")

# 5. AUDIODSP_MODULES. Unset, every module is built and nothing is marked left
#    out. Set (configure again with -DAUDIODSP_MODULES=...), each module the
#    build keeps has its sources, each one it leaves out has none and an
#    AUDIODSP_WITHOUT_<NAME> definition, and audiocore is always kept.
#    With -DAUDIODSP_LEAVE_OUT=..., exactly the modules it names are left out,
#    audiocore excepted.
get_target_property(definitions usermod_mpaudio INTERFACE_COMPILE_DEFINITIONS)
if(AUDIODSP_LEAVE_OUT)
    set(expected ${AUDIODSP_LEAVE_OUT})
    list(REMOVE_ITEM expected audiocore)
    if(NOT "${MPAUDIO_LEFT_OUT}" STREQUAL "${expected}")
        message(FATAL_ERROR "asked to leave out ${expected}, left out '${MPAUDIO_LEFT_OUT}'")
    endif()
elseif(NOT AUDIODSP_MODULES AND MPAUDIO_LEFT_OUT)
    message(FATAL_ERROR "with AUDIODSP_MODULES unset, ${MPAUDIO_LEFT_OUT} were left out")
endif()
if(NOT "audiocore" IN_LIST MPAUDIO_MODULES)
    message(FATAL_ERROR "audiocore was left out")
endif()
# A grouped module can need the renderer without the stock module table.
# Check those files separately so a missing or unwanted table still fails.
function(check_renderer stock group)
    foreach(file ${ARGN})
        set(source "${MPAUDIO_SRC_DIR}/${stock}/${file}.c")
        if(stock IN_LIST MPAUDIO_MODULES OR group IN_LIST MPAUDIO_MODULES)
            if(NOT source IN_LIST sources)
                message(FATAL_ERROR "${stock} or ${group} needs ${file}.c")
            endif()
            list(REMOVE_ITEM sources "${source}")
        endif()
    endforeach()
    set(sources "${sources}" PARENT_SCOPE)
endfunction()
check_renderer(audiomixer audioutility Mixer MixerVoice)
check_renderer(audiodelays audiospace Flanger)

foreach(module ${MPAUDIO_ALL_MODULES})
    foreach(folder ${module} ${MPAUDIO_FOLDERS_${module}})
        set(found FALSE)
        foreach(source ${sources})
            if(source MATCHES "/src/${folder}/")
                set(found TRUE)
            endif()
        endforeach()
        if(module IN_LIST MPAUDIO_MODULES AND NOT found)
            message(FATAL_ERROR "${module} is kept but missing sources from ${folder}")
        elseif(NOT module IN_LIST MPAUDIO_MODULES AND found)
            message(FATAL_ERROR "${module} is left out but still has sources from ${folder}")
        endif()
    endforeach()
    string(TOUPPER ${module} upper)
    if(module IN_LIST MPAUDIO_MODULES)
        if("AUDIODSP_WITHOUT_${upper}=1" IN_LIST definitions)
            message(FATAL_ERROR "${module} is kept but marked AUDIODSP_WITHOUT_${upper}")
        endif()
    else()
        if(NOT "AUDIODSP_WITHOUT_${upper}=1" IN_LIST definitions)
            message(FATAL_ERROR "${module} is left out without AUDIODSP_WITHOUT_${upper}")
        endif()
    endif()
endforeach()
list(LENGTH MPAUDIO_MODULES kept_count)
message(STATUS "audiodsp cmake check: ${kept_count} modules kept, left out: ${MPAUDIO_LEFT_OUT}")
