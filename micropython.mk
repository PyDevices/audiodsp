# MicroPython Make-based build glue for audiodsp (unix, windows).
# For CMake-based ports (esp32, rp2, …), see micropython.cmake in this dir.
#
# Discovered via USER_C_MODULES pointing at this repository, or at the
# directory that contains it.

# --- which modules: AUDIODSP_MODULES ----------------------------------------
#
# Every module by default. A firmware short of flash names the ones it needs,
# with spaces or commas: `make AUDIODSP_MODULES="audiopump audioanalysis"`. Each
# named module brings the ones it needs, audiocore always comes, and the rest
# aren't compiled, so importing one raises ImportError. micropython.cmake reads
# the same variable and keeps the same table; change both together.
#
# AUDIODSP_LEAVE_OUT is the other way round: every module but the ones it names
# and that no other module needs. AUDIODSP_MODULES wins when both are set.
MPAUDIO_ALL_MODULES := audioanalysis audiocore audiodelays audiofilters \
    audiofreeverb audiograph audiomixer audiomp3 audiopump audiospace audiospeed \
    audiotone audioutility audiovoices audiovorbis synthio
MPAUDIO_NEEDS_audioanalysis := audiopump audiomixer synthio
MPAUDIO_NEEDS_audiomixer := synthio
MPAUDIO_NEEDS_audiopump := audiomixer synthio
MPAUDIO_NEEDS_audiograph := audiopump audiomixer synthio
MPAUDIO_NEEDS_audiotone := synthio
MPAUDIO_NEEDS_audiovoices := synthio
MPAUDIO_NEEDS_audiofilters := synthio
MPAUDIO_NEEDS_audiodelays := audiofilters synthio
MPAUDIO_NEEDS_audiofreeverb := audiofilters synthio

# Source directories that still hold each group's implementations.
MPAUDIO_FOLDERS_audioutility := audioroute audiomath
MPAUDIO_FOLDERS_audiotone := audiobiquad audioshaper audioladder audiodynamics
MPAUDIO_FOLDERS_audiospace := audioecho audioverb audioconvolve
MPAUDIO_FOLDERS_audiovoices := audiosampler audiooscillator audiomodal audiofm
MPAUDIO_FOLDERS_audioanalysis := audiofeatures audiometer
MPAUDIO_COMMA := ,
MPAUDIO_NAMED := $(strip $(subst $(MPAUDIO_COMMA), ,$(AUDIODSP_MODULES)))
ifeq ($(MPAUDIO_NAMED),)
MPAUDIO_OMIT := $(strip $(subst $(MPAUDIO_COMMA), ,$(AUDIODSP_LEAVE_OUT)))
ifneq ($(filter-out $(MPAUDIO_ALL_MODULES),$(MPAUDIO_OMIT)),)
$(error audiodsp: invalid AUDIODSP_LEAVE_OUT: $(filter-out $(MPAUDIO_ALL_MODULES),$(MPAUDIO_OMIT)). Valid names: $(MPAUDIO_ALL_MODULES))
endif
ifneq ($(MPAUDIO_OMIT),)
MPAUDIO_NAMED := audiocore $(filter-out audiocore $(MPAUDIO_OMIT),$(MPAUDIO_ALL_MODULES))
endif
endif
ifeq ($(MPAUDIO_NAMED),)
MPAUDIO_MODULES := $(MPAUDIO_ALL_MODULES)
else
MPAUDIO_UNKNOWN := $(filter-out $(MPAUDIO_ALL_MODULES),$(MPAUDIO_NAMED))
ifneq ($(MPAUDIO_UNKNOWN),)
MPAUDIO_REPLACEMENTS := $(strip $(foreach m,$(MPAUDIO_UNKNOWN),$(foreach group,$(MPAUDIO_ALL_MODULES), \
    $(if $(filter $(MPAUDIO_FOLDERS_$(group)),$(m)),Use $(group) for $(m).))))
$(error audiodsp: invalid AUDIODSP_MODULES: $(MPAUDIO_UNKNOWN). $(MPAUDIO_REPLACEMENTS) Valid names: $(MPAUDIO_ALL_MODULES))
endif
MPAUDIO_MODULES := $(sort audiocore $(MPAUDIO_NAMED) $(foreach m,$(MPAUDIO_NAMED),$(MPAUDIO_NEEDS_$(m))))
endif
MPAUDIO_LEFT_OUT := $(filter-out $(MPAUDIO_MODULES),$(MPAUDIO_ALL_MODULES))
ifneq ($(MPAUDIO_LEFT_OUT),)
$(info audiodsp: building $(MPAUDIO_MODULES); left out: $(MPAUDIO_LEFT_OUT))
endif

# A CircuitPython tree builds this repository through circuitpython.mk instead:
# CircuitPython already has audiocore, synthio, audiomixer and the effects
# modules, so it compiles only the modules CircuitPython lacks. Its py/ has
# circuitpy_mpconfig.h and MicroPython's does not; that is the test, because
# the unix port never sets a CIRCUITPY make variable.
ifneq ($(wildcard $(TOP)/py/circuitpy_mpconfig.h),)
include $(USERMOD_DIR)/circuitpython.mk
else

MPAUDIO_MOD_DIR := $(USERMOD_DIR)
MPAUDIO_SRC_DIR := $(MPAUDIO_MOD_DIR)/src

CFLAGS_USERMOD += -I$(MPAUDIO_SRC_DIR)

# The stm32 port compiles with -Werror=double-promotion. The engine computes
# some coefficients in double on purpose, where the parity gates hold it to
# the reference, so the warning is off for this module's own objects; the rest
# of the firmware keeps it. An STM32H7's FPU does double in hardware.
$(BUILD)/$(notdir $(MPAUDIO_MOD_DIR))/%.o: CFLAGS += -Wno-double-promotion

# The stm32 port links with -nostdlib. The double-precision maths comes from
# the toolchain's libm, for the H7's double FPU, and src/mp_libc_shim.c has
# the rest (malloc and friends, stderr). This runs before the port has set
# its compiler flags, so the multilib is named here.
ifeq ($(MCU_SERIES),h7)
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/mp_libc_shim.c
LIBS_USERMOD += "$(shell $(or $(CROSS_COMPILE),arm-none-eabi-)gcc -mthumb -mcpu=cortex-m7 -mfpu=fpv5-d16 -mfloat-abi=hard -print-file-name=libm.a)"
endif

# --- which audiodsp this firmware was built from -----------------------------
#
# audiodsp#55. `os.uname().version` answers for MicroPython and says nothing
# about us, so a board digest that moves cannot be attributed to a revision.
# Computed HERE, from the directory the build is actually reading, because that
# is the only place that knows: on 2026-09-09 a firmware had been built from a
# throwaway source tree during a pin move, and the commit was not recoverable
# from the working tree or from the .bin files left on disk.
#
# `--tags --match 'v[0-9]*'` so it names the release: the release tags are
# lightweight, and a plain `git describe` skips those for the last annotated
# tag (v0.0.3). `--always --dirty` so a tree with uncommitted changes says so.
# Both default to "unknown" rather than guessing if git is absent or this is a
# tarball -- see src/cp_compat/audiodsp_build.c.
MPAUDIO_VERSION := $(shell cat $(MPAUDIO_MOD_DIR)/VERSION 2>/dev/null || echo 0.0.0+unknown)
MPAUDIO_REVISION := $(shell git -C $(MPAUDIO_MOD_DIR) describe --tags --match 'v[0-9]*' --always --dirty --abbrev=7 2>/dev/null || echo unknown)
CFLAGS_USERMOD += -DAUDIODSP_VERSION='"$(MPAUDIO_VERSION)"'
CFLAGS_USERMOD += -DAUDIODSP_REVISION='"$(MPAUDIO_REVISION)"'

# Make recompiles nothing when only a -D value changes, so in a reused build
# directory the strings above would stay those of the first build (#156). The
# one object that carries them depends on a stamp, rewritten only when they
# change. py.mk puts a module's objects under $(BUILD)/<module directory name>/.
MPAUDIO_BUILD_STAMP := $(BUILD)/audiodsp_build.stamp
$(shell mkdir -p $(BUILD) && echo '$(MPAUDIO_VERSION) $(MPAUDIO_REVISION)' > $(MPAUDIO_BUILD_STAMP).new && \
    { cmp -s $(MPAUDIO_BUILD_STAMP).new $(MPAUDIO_BUILD_STAMP) && rm -f $(MPAUDIO_BUILD_STAMP).new || mv -f $(MPAUDIO_BUILD_STAMP).new $(MPAUDIO_BUILD_STAMP); })
$(BUILD)/$(notdir $(MPAUDIO_MOD_DIR))/src/cp_compat/audiodsp_build.o: $(MPAUDIO_BUILD_STAMP)

# --- cp_compat: small shims for CircuitPython-only helpers (mp_arg_validate_*,
#     cp_enum, MP_PROPERTY_GETTER/GETSET, default___enter__/__exit__) that the
#     ported CircuitPython audio/synthio sources call directly. See
#     src/cp_compat/*.h for provenance.
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/cp_compat/audiodsp_build.c \
    $(MPAUDIO_SRC_DIR)/cp_compat/argcheck.c \
    $(MPAUDIO_SRC_DIR)/cp_compat/enum.c \
    $(MPAUDIO_SRC_DIR)/cp_compat/context_manager_helpers.c \
    $(MPAUDIO_SRC_DIR)/cp_compat/proto.c \
    $(MPAUDIO_SRC_DIR)/cp_compat/util.c \
    $(MPAUDIO_SRC_DIR)/cp_compat/objproperty.c \
    $(MPAUDIO_SRC_DIR)/cp_compat/namedtuple.c

# --- runtime-neutral sample protocol/state shared with the CPython wheel
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/shared/audiodsp_sample.c \
    $(MPAUDIO_SRC_DIR)/shared/audiodsp_port.c \
    $(MPAUDIO_SRC_DIR)/shared/audiodsp_pump_lock.c \
    $(MPAUDIO_SRC_DIR)/shared/audiodsp_rawsample.c \
    $(MPAUDIO_SRC_DIR)/shared/audiodsp_synth_dsp.c \
    $(MPAUDIO_SRC_DIR)/shared/audiodsp_envelope.c \
    $(MPAUDIO_SRC_DIR)/shared/audiodsp_distortion.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_biquad.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_echo.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_phaser.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_chorus.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_flanger.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_granular_pitch_shift.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_multitap.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_pitchshift.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_freeverb.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_dynamics.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_splitter.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_midside.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_remix.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_cast.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_multiply.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_suboctave.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_feedback_delay.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_rbj.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_filter_f32.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_shaper.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_samplehold.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_ladder.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_trig.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_fft.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_convolve.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_tank.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_modal.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_fm.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_oscillator.c
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_sampler.c

# --- the pump engine: the portable half of the live audio path --------------
#
# The pull loop, service(), the push ring, the event queue, the tap, the output
# ring, the status words, the fault register, retarget/park and the finaliser
# guard that makes the pump die with the VM. No thread, no mutex, no clock and
# no sink in any of it -- those arrive through shared/audiodsp_port.h from a
# driver that may or may not be linked. With none linked this is the
# WebAssembly shape: one thread, audiopump.service() drives the loop.
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/audiopump/audiopump.c \
    $(MPAUDIO_SRC_DIR)/audiopump/audiopump_ring.c \
    $(MPAUDIO_SRC_DIR)/audiopump/audiopump_events.c \
    $(MPAUDIO_SRC_DIR)/audiopump/audiopump_tap.c \
    $(MPAUDIO_SRC_DIR)/audiopump/audiopump_drift.c \
    $(MPAUDIO_SRC_DIR)/shared/audiodsp_drift.c

# --- audiocore (the audiosample protocol, block inputs, RawSample,
#     WaveFile) ---
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/audiocore/__init__.c \
    $(MPAUDIO_SRC_DIR)/audiocore/pull.c \
    $(MPAUDIO_SRC_DIR)/audiocore/block.c \
    $(MPAUDIO_SRC_DIR)/audiocore/block_clock.c \
    $(MPAUDIO_SRC_DIR)/audiocore/RawSample.c \
    $(MPAUDIO_SRC_DIR)/audiocore/WaveFile.c \
    $(MPAUDIO_SRC_DIR)/audiocore/module.c

# --- synthio (block layer, Math, LFO, Biquad, Note, Synthesizer,
#     MidiTrack) ---
#
# CIRCUITPY_SYNTHIO_MAX_CHANNELS: src/synthio/__init__.h defaults this to 2
# (CP's own conservative default -- see the comment there), which caps
# concurrent Notes across an entire Synthesizer, not per-key. Any
# realistic polyphonic patch blows past 2 immediately (two notes held on a
# 2-oscillator/detuned voice is already 4 concurrent Notes), and the excess
# is silently REFUSED -- not stolen, not truncated. Corrected 2026-09-02
# (audiodsp#14): this comment used to say "silently stealing/truncating",
# which describes a gentler failure than the one that happens.
# find_channel_with_note (src/synthio/__init__.c:361) scans only channels
# where the note is NOT playing and takes the quietest, so it reclaims from
# RELEASED notes only; with every channel held it returns -1 and
# synthio_span_change_note drops the press at :425. The difference matters:
# a stolen note is one you hear cut short, a refused note never sounds at
# all, and only the second is inaudible as a fault. Upstream
# handles this per-port (ports/raspberrypi/mpconfigport.mk: 24,
# ports/nordic: 12, ...); this repository's CircuitPython parity oracle
# (a circuitpython checkout's unix `coverage` variant, bin/circuitpython) is itself built with 14
# (ports/unix/variants/coverage/mpconfigvariant.mk).
# so this file matched that until 2026-09-03, when the ceiling moved to 64
# (#31). The oracle stays at 14 and is not rebuilt, so material that crosses
# 14 channels is non-parity by construction and declared as such in
# docs/dev/upstream-record.md. Everything under 14 channels still byte-matches: the
# mix-down limiter only reshapes samples past +/-28000, and all four parity
# gates are byte-identical at 14, 36 and 56 (measured).
#
# CORRECTION 2026-09-03: this comment used to say "unix/windows/wasm (every
# port this Make-based file covers)". That is wrong about its own reach and
# had been since it was written. py/py.mk globs every usermod .mk file in,
# so this line lands on EVERY Make port -- verified: samd, stm32, nrf,
# mimxrt, esp8266, renesas-ra, alif, cc3200, rp2, unix, windows,
# webassembly. It is not the desktop file; it is the default for everything
# not built through CMake, SAMD51 audio boards included. That mattered when
# this said 14 and CMake said 8, because a proposal to raise "desktop" here
# would silently have raised those mcu boards too. It matters less now that
# all three paths read 14 on purpose, but the comment should be true.
CFLAGS_USERMOD += -DCIRCUITPY_SYNTHIO_MAX_CHANNELS=64
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/synthio/__init__.c \
    $(MPAUDIO_SRC_DIR)/synthio/Math.c \
    $(MPAUDIO_SRC_DIR)/synthio/LFO.c \
    $(MPAUDIO_SRC_DIR)/synthio/Biquad.c \
    $(MPAUDIO_SRC_DIR)/synthio/Note.c \
    $(MPAUDIO_SRC_DIR)/synthio/Synthesizer.c \
    $(MPAUDIO_SRC_DIR)/synthio/MidiTrack.c

# --- audiomixer (Mixer, MixerVoice) ---
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/audiomixer/Mixer.c \
    $(MPAUDIO_SRC_DIR)/audiomixer/MixerVoice.c \
    $(MPAUDIO_SRC_DIR)/audiomixer/module.c

# --- effects (audiospeed) ---
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/audiospeed/Resampler.c \
    $(MPAUDIO_SRC_DIR)/audiospeed/SpeedChanger.c \
    $(MPAUDIO_SRC_DIR)/audiospeed/module.c

# --- effects (audiofreeverb) ---
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/audiofreeverb/Freeverb.c \
    $(MPAUDIO_SRC_DIR)/audiofreeverb/module.c

# --- effects (audiofilters) ---
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/audiofilters/__init__.c \
    $(MPAUDIO_SRC_DIR)/audiofilters/Filter.c \
    $(MPAUDIO_SRC_DIR)/audiofilters/Distortion.c \
    $(MPAUDIO_SRC_DIR)/audiofilters/Phaser.c \
    $(MPAUDIO_SRC_DIR)/audiofilters/module.c

# --- effects (audiodelays) ---
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/audiodelays/Chorus.c \
    $(MPAUDIO_SRC_DIR)/audiodelays/Echo.c \
    $(MPAUDIO_SRC_DIR)/audiodelays/Flanger.c \
    $(MPAUDIO_SRC_DIR)/audiodelays/GranularPitchShift.c \
    $(MPAUDIO_SRC_DIR)/audiodelays/MultiTapDelay.c \
    $(MPAUDIO_SRC_DIR)/audiodelays/PitchShift.c \
    $(MPAUDIO_SRC_DIR)/audiodelays/module.c

# audiodsp's own sound and effects modules. Each registers one import from its
# group directory. Its classes are compiled from the implementation directories.
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/audioutility/module.c \
    $(MPAUDIO_SRC_DIR)/audioroute/MidSide.c \
    $(MPAUDIO_SRC_DIR)/audioroute/Port.c \
    $(MPAUDIO_SRC_DIR)/audioroute/Splitter.c \
    $(MPAUDIO_SRC_DIR)/audioroute/SplitterTap.c \
    $(MPAUDIO_SRC_DIR)/audiomath/Multiply.c \
    $(MPAUDIO_SRC_DIR)/audiomath/SubOctave.c
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/audiotone/module.c \
    $(MPAUDIO_SRC_DIR)/audiobiquad/AllPass.c \
    $(MPAUDIO_SRC_DIR)/audiobiquad/Biquad.c \
    $(MPAUDIO_SRC_DIR)/audioshaper/SampleHold.c \
    $(MPAUDIO_SRC_DIR)/audioshaper/Waveshaper.c \
    $(MPAUDIO_SRC_DIR)/audioladder/Ladder.c \
    $(MPAUDIO_SRC_DIR)/audiodynamics/Dynamics.c
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/audiospace/module.c \
    $(MPAUDIO_SRC_DIR)/audioecho/FeedbackDelay.c \
    $(MPAUDIO_SRC_DIR)/audioverb/Tank.c \
    $(MPAUDIO_SRC_DIR)/audioconvolve/Convolver.c
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/audiovoices/module.c \
    $(MPAUDIO_SRC_DIR)/audiosampler/SampleBuffer.c \
    $(MPAUDIO_SRC_DIR)/audiosampler/Sampler.c \
    $(MPAUDIO_SRC_DIR)/audiosampler/SamplerVoice.c \
    $(MPAUDIO_SRC_DIR)/audiooscillator/Oscillator.c \
    $(MPAUDIO_SRC_DIR)/audiomodal/Bank.c \
    $(MPAUDIO_SRC_DIR)/audiofm/Patch.c \
    $(MPAUDIO_SRC_DIR)/audiofm/Synth.c
# audiograph: the graph runner. One C call renders a whole patch per block
# from the kernels above. MicroPython only (docs/how-it-works/audiograph.md).
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/shared/audiodsp_graph.c \
    $(MPAUDIO_SRC_DIR)/shared/audiodsp_graph_overdrive.c \
    $(MPAUDIO_SRC_DIR)/audiograph/Graph.c \
    $(MPAUDIO_SRC_DIR)/audiograph/module.c

# --- audiomp3 (MP3Decoder) ---
#
# lib/mp3: a cloned dependency (the upstream adafruit/Adafruit_MP3 repo,
# pinned in DEPENDENCIES.lock to the exact commit CircuitPython vendors in
# its own lib/mp3), not a port. Its `src/` is the Helix
# fixed-point MP3 decoder (RealNetworks, 2003), under RPSL 1.0/RCSL 1.0
# per-file headers, NOT MIT; CircuitPython itself carries it unmodified
# under those terms rather than relicensing it, and so does this port --
# see docs/dev/upstream-record.md, "audiomp3: license" for the full check.
# One local patch was needed on top of the pinned commit
# (mp3/src/assembly.h in that clone): its MSVC-only inline-asm branch
# guards on `defined _WIN32`, which mingw-w64 GCC (the Windows
# MicroPython target) also defines, so it now also excludes __GNUC__ and
# falls through to the portable C path instead -- CircuitPython itself never
# hits this, since it has no Windows port. See docs/dev/upstream-record.md for the
# full patch rationale.
# mp3dec.h picks its platform-specific fixed-point/asm path by matching a
# closed list of (__GNUC__ + arch) combinations, with an explicit
# MP3DEC_GENERIC escape hatch for anything else -- `#error No platform
# defined` otherwise. Emscripten/wasm32 matches none of the listed
# combinations (it's not __i386__/__amd64__/ARM), so it needs that escape
# hatch; unix (__amd64__) and windows/mingw-w64 (__i386__ or __amd64__,
# already covered by the same __GNUC__ branches unix uses) both match a
# named branch already and must NOT get this -- it would silently swap
# their working platform-specific path for the portable fallback. Detect
# the wasm port by its directory,
# since there's no other reliable way to ask "which port is this" from inside a
# Make port's shared USER_C_MODULES glue.
MPAUDIO_WASM_PORT := $(findstring /ports/webassembly,$(abspath $(CURDIR)))
ifneq ($(MPAUDIO_WASM_PORT),)
CFLAGS_USERMOD += -DMP3DEC_GENERIC
endif
# 64-bit ARM (a Raspberry Pi or other ARM Linux machine, an Apple Silicon
# Mac) matches none of the named branches either: its compilers define
# __aarch64__, not ARM or __ARMEL__. It takes the same escape hatch, which
# selects the portable C arithmetic in assembly.h -- the path x86-64 already
# uses, since assembly.h has no amd64 branch -- so it decodes the same bytes.
MPAUDIO_CC_MACHINE := $(shell $(CC) -dumpmachine 2>/dev/null)
ifneq ($(filter aarch64% arm64%,$(MPAUDIO_CC_MACHINE)),)
CFLAGS_USERMOD += -DMP3DEC_GENERIC
endif

ifneq ($(filter audiomp3,$(MPAUDIO_MODULES)),)
MPAUDIO_MP3_SRC_DIR := $(abspath $(MPAUDIO_MOD_DIR)/.deps/mp3/src)
ifeq ($(wildcard $(MPAUDIO_MP3_SRC_DIR)/mp3dec.c),)
MPAUDIO_MP3_SRC_DIR := $(abspath $(MPAUDIO_MOD_DIR)/../mp3/src)
endif
# Neither there: fetch our own pinned copy (DEPENDENCIES.lock, plus our
# patches) into .deps/, the way a fresh clone with nothing beside it builds.
ifeq ($(wildcard $(MPAUDIO_MP3_SRC_DIR)/mp3dec.c),)
ifneq ($(AUDIODSP_OPTIONAL_DEPS),1)
$(info audiodsp: fetching Adafruit_MP3 into .deps/ (scripts/fetch_deps.sh))
MPAUDIO_FETCH := $(shell bash $(MPAUDIO_MOD_DIR)/scripts/fetch_deps.sh 1>&2; echo $$?)
MPAUDIO_MP3_SRC_DIR := $(abspath $(MPAUDIO_MOD_DIR)/.deps/mp3/src)
ifeq ($(wildcard $(MPAUDIO_MP3_SRC_DIR)/mp3dec.c),)
$(error audiodsp: fetching Adafruit_MP3 failed (scripts/fetch_deps.sh exit $(MPAUDIO_FETCH)). Set AUDIODSP_OPTIONAL_DEPS=1 to build without audiomp3)
endif
endif
endif
ifneq ($(wildcard $(MPAUDIO_MP3_SRC_DIR)/mp3dec.c),)
CFLAGS_USERMOD += -I$(MPAUDIO_MP3_SRC_DIR)
SRC_USERMOD_C += $(addprefix $(MPAUDIO_MP3_SRC_DIR)/, \
    bitstream.c \
    dct32.c \
    dequant.c \
    dqchan.c \
    huffman.c \
    hufftabs.c \
    imdct.c \
    mp3dec.c \
    mp3tabs.c \
    polyphase.c \
    scalfact.c \
    stproc.c \
    subband.c \
    trigtabs.c \
    )

# buffers.c is compiled through src/audiomp3/mp3_buffers.c, which hands it
# this port's allocator, the same file the CMake build compiles. A per-object
# CFLAGS rule used to do it here, but the object's path depends on where the
# source was found and on the MicroPython version, and when the path missed,
# Helix fell back to its static buffers without a word.
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/audiomp3/mp3_alloc.c \
    $(MPAUDIO_SRC_DIR)/audiomp3/mp3_buffers.c \
    $(MPAUDIO_SRC_DIR)/audiomp3/MP3Decoder.c \
    $(MPAUDIO_SRC_DIR)/audiomp3/module.c
endif
endif # audiomp3

# --- audiovorbis (VorbisDecoder) ---
#
# Xiph's Tremor, carried in third_party/tremor (BSD-3-Clause) and compiled as
# one translation unit by src/shared/audiodsp_vorbis.c, which renames its
# symbols and silences its warnings for its own code only. No qstrs in that
# file, so it skips the qstr scan. Unlike audiomp3 there is nothing to fetch:
# the decoder is in this repository. docs/reference/vorbis.md has what it needs.
ifneq ($(filter audiovorbis,$(MPAUDIO_MODULES)),)
SRC_USERMOD_LIB_C += $(MPAUDIO_SRC_DIR)/shared/audiodsp_vorbis.c
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/audiovorbis/VorbisDecoder.c \
    $(MPAUDIO_SRC_DIR)/audiovorbis/module.c
# The decode worker pairs this decoder with the pump's rings.
ifneq ($(filter audiopump,$(MPAUDIO_MODULES)),)
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/audiopump/audiopump_decode.c \
    $(MPAUDIO_SRC_DIR)/audiopump/audiopump_decode_obj.c
endif
endif

# --- audioanalysis (Frontend and Meter) ---
#
# TensorFlow Lite Micro's audio microfrontend and the kissfft it calls, carried
# in third_party/microfrontend (Apache-2.0) and third_party/kissfft
# (BSD-3-Clause), compiled as one translation unit by
# src/shared/audiodsp_microfrontend.c the way Tremor is. The library names its
# headers by their full tensorflow/... path, hence the two include directories.
# docs/guides/speech-features.md has what it does.
ifneq ($(filter audioanalysis,$(MPAUDIO_MODULES)),)
CFLAGS_USERMOD += -I$(MPAUDIO_MOD_DIR)/third_party/microfrontend -I$(MPAUDIO_MOD_DIR)/third_party/kissfft
SRC_USERMOD_LIB_C += \
    $(MPAUDIO_SRC_DIR)/shared/audiodsp_microfrontend.c \
    $(MPAUDIO_SRC_DIR)/shared/audiodsp_features.c
SRC_USERMOD_C += \
    $(MPAUDIO_SRC_DIR)/shared/audiodsp_meter.c \
    $(MPAUDIO_SRC_DIR)/audiofeatures/Frontend.c \
    $(MPAUDIO_SRC_DIR)/audiometer/Meter.c \
    $(MPAUDIO_SRC_DIR)/audioanalysis/module.c
endif

# --- the modules AUDIODSP_MODULES left out (see the top of this file) -------
#
# Their own folders' sources come out of the build, and AUDIODSP_WITHOUT_<NAME>
# tells the C that stays (audiocore, audiopump) that they're gone.
ifneq ($(MPAUDIO_LEFT_OUT),)
SRC_USERMOD_C := $(filter-out $(addprefix $(MPAUDIO_SRC_DIR)/,$(addsuffix /%,$(MPAUDIO_LEFT_OUT) $(foreach m,$(MPAUDIO_LEFT_OUT),$(MPAUDIO_FOLDERS_$(m))))),$(SRC_USERMOD_C))
CFLAGS_USERMOD += $(addprefix -DAUDIODSP_WITHOUT_,$(addsuffix =1,$(shell echo $(MPAUDIO_LEFT_OUT) | tr a-z A-Z)))
endif

# Keep the ramp renderers even when the stock modules are omitted.
ifneq ($(filter audioutility,$(MPAUDIO_MODULES)),)
ifneq ($(filter audiomixer,$(MPAUDIO_LEFT_OUT)),)
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/audiomixer/Mixer.c \
    $(MPAUDIO_SRC_DIR)/audiomixer/MixerVoice.c
endif
endif
ifneq ($(filter audiospace,$(MPAUDIO_MODULES)),)
ifneq ($(filter audiodelays,$(MPAUDIO_LEFT_OUT)),)
SRC_USERMOD_C += $(MPAUDIO_SRC_DIR)/audiodelays/Flanger.c
endif
endif

endif # not CircuitPython
