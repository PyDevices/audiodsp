# CircuitPython build glue for audiodsp, read through USER_C_MODULES.
#
# micropython.mk includes this file when the tree being built is CircuitPython,
# so one module directory serves both interpreters:
#
#   make -C ports/unix USER_C_MODULES=/path/to/audiodsp
#   make -C ports/espressif BOARD=... USER_C_MODULES=/path/to/audiodsp
#
# CircuitPython already has audiocore, synthio, audiomixer, audiomp3,
# audiofilters, audiodelays, audiofreeverb and audiospeed, and its audio
# outputs (audiobusio, audioio, audiopwmio) play anything that speaks its
# audiosample protocol. So this compiles only the modules CircuitPython lacks,
# written against that protocol (src/circuitpython/), plus the
# runtime-neutral DSP they share with the MicroPython and CPython builds
# (src/shared/). CircuitPython's own audio modules stay CircuitPython's: a
# second audiocore under the same name would not link, and boards' audio
# outputs are built against theirs.
#
# Each binding registers its module with MP_REGISTER_MODULE, so nothing in
# CircuitPython's own tree is edited and no CIRCUITPY_* switch is needed for
# these modules. CircuitPython's audiocore is needed (CIRCUITPY_AUDIOCORE=1,
# the default wherever a board has an audio output, and on the unix port).

AUDIODSP_CP_DIR := $(USERMOD_DIR)
AUDIODSP_CP_SRC := $(AUDIODSP_CP_DIR)/src
AUDIODSP_CP_GLUE := $(AUDIODSP_CP_SRC)/circuitpython

# The bindings include "shared-bindings/<module>/..." and "shared-module/...",
# and the DSP "shared/audiodsp_*.h". CircuitPython's own -I$(TOP) comes first,
# so its audiocore and synthio headers are the ones these resolve to.
CFLAGS_USERMOD += -I$(AUDIODSP_CP_GLUE) -I$(AUDIODSP_CP_SRC)

# Only these import names need CircuitPython glue. The other selected names
# are supplied by CircuitPython itself.
AUDIODSP_CP_MODULES := audioanalysis audiograph audiopump audiospace audiotone \
    audioutility audiovoices audiovorbis

AUDIODSP_CP_SELECTED := $(filter $(AUDIODSP_CP_MODULES),$(MPAUDIO_MODULES))
AUDIODSP_CP_DIRS := $(AUDIODSP_CP_SELECTED) \
    $(foreach m,$(AUDIODSP_CP_SELECTED),$(MPAUDIO_FOLDERS_$(m)))
AUDIODSP_CP_SOURCES := \
    $(foreach m,$(AUDIODSP_CP_DIRS),$(sort $(wildcard $(AUDIODSP_CP_GLUE)/shared-bindings/$(m)/*.c))) \
    $(foreach m,$(AUDIODSP_CP_DIRS),$(sort $(wildcard $(AUDIODSP_CP_GLUE)/shared-module/$(m)/*.c)))

# The analysis bindings only read memory or an audiopump.Tap, and the FM
# source uses the same audiosample protocol on both interpreters.
AUDIODSP_CP_SHARED_audioanalysis := audioanalysis audiofeatures audiometer
AUDIODSP_CP_SHARED_audiovoices := audiofm
AUDIODSP_CP_SHARED_DIRS := $(foreach m,$(AUDIODSP_CP_SELECTED),$(AUDIODSP_CP_SHARED_$(m)))
AUDIODSP_CP_SOURCES += \
    $(foreach m,$(AUDIODSP_CP_SHARED_DIRS),$(sort $(wildcard $(AUDIODSP_CP_SRC)/$(m)/*.c))) \
    $(AUDIODSP_CP_SRC)/cp_compat/audiodsp_build.c \
    $(AUDIODSP_CP_SRC)/cp_compat/objproperty.c
ifneq ($(filter audiopump,$(AUDIODSP_CP_SELECTED)),)
AUDIODSP_CP_SOURCES += $(AUDIODSP_CP_SRC)/audiopump/audiopump_tap.c
endif
# audiopump.Decode is built where the driver's flags define
# AUDIOPUMP_DECODE_WORKER, as on MicroPython; no CircuitPython build does yet,
# so nothing here compiles it by default. audiodsp_vorbis.c is already in the
# DSP list below.
ifneq ($(filter audiopump,$(AUDIODSP_CP_SELECTED)),)
ifneq ($(filter audiovorbis,$(AUDIODSP_CP_SELECTED)),)
ifneq ($(filter -DAUDIOPUMP_DECODE_WORKER=1,$(CFLAGS_USERMOD)),)
AUDIODSP_CP_SOURCES += \
    $(AUDIODSP_CP_SRC)/audiopump/audiopump_decode.c \
    $(AUDIODSP_CP_SRC)/audiopump/audiopump_decode_obj.c
endif
endif
endif
ifneq ($(filter audiovoices,$(AUDIODSP_CP_SELECTED)),)
AUDIODSP_CP_SOURCES += $(addprefix $(AUDIODSP_CP_SRC)/, \
    synthio/__init__.c synthio/Note.c synthio/Synthesizer.c \
    shared/audiodsp_envelope.c shared/audiodsp_pump_lock.c)
endif
# Use the same ramp renderers alongside CircuitPython's stock types.
ifneq ($(filter audioutility,$(AUDIODSP_CP_SELECTED)),)
AUDIODSP_CP_SOURCES += $(AUDIODSP_CP_SRC)/audiomixer/Mixer.c \
    $(AUDIODSP_CP_SRC)/audiomixer/MixerVoice.c
endif
ifneq ($(filter audiospace,$(AUDIODSP_CP_SELECTED)),)
AUDIODSP_CP_SOURCES += $(AUDIODSP_CP_SRC)/audiodelays/Flanger.c \
    $(AUDIODSP_CP_SRC)/shared/audiodsp_flanger.c
endif
# Older CircuitPython releases fetch on the interpreter thread and have
# no audio lock. Newer ports can fetch from another task.
ifneq ($(findstring audiocore_lock,$(file <$(TOP)/shared-module/audiocore/__init__.h)),)
CFLAGS_USERMOD += -DAUDIODSP_HAS_AUDIOCORE_LOCK=1
endif
CFLAGS_USERMOD += -DAUDIODSP_CIRCUITPYTHON=1
ifneq ($(MPAUDIO_LEFT_OUT),)
CFLAGS_USERMOD += $(addprefix -DAUDIODSP_WITHOUT_,$(addsuffix =1,$(shell echo $(MPAUDIO_LEFT_OUT) | tr a-z A-Z)))
endif

# __version__ and __revision__ on those modules, as on MicroPython.
AUDIODSP_CP_VERSION := $(shell cat $(AUDIODSP_CP_DIR)/VERSION 2>/dev/null || echo 0.0.0+unknown)
AUDIODSP_CP_REVISION := $(shell git -C $(AUDIODSP_CP_DIR) describe --tags --match 'v[0-9]*' --always --dirty --abbrev=7 2>/dev/null || echo unknown)
CFLAGS_USERMOD += -DAUDIODSP_VERSION='"$(AUDIODSP_CP_VERSION)"' -DAUDIODSP_REVISION='"$(AUDIODSP_CP_REVISION)"'

# audioanalysis's speech frontend and the FFT under it, vendored, which name
# their headers by their full paths.
CFLAGS_USERMOD += -I$(AUDIODSP_CP_DIR)/third_party/microfrontend -I$(AUDIODSP_CP_DIR)/third_party/kissfft

AUDIODSP_CP_SOURCES += $(addprefix $(AUDIODSP_CP_SRC)/shared/, \
	audiodsp_dynamics.c \
	audiodsp_splitter.c \
	audiodsp_midside.c \
	audiodsp_cast.c \
	audiodsp_multiply.c \
	audiodsp_suboctave.c \
	audiodsp_feedback_delay.c \
	audiodsp_shaper.c \
	audiodsp_samplehold.c \
	audiodsp_ladder.c \
	audiodsp_oscillator.c \
	audiodsp_trig.c \
	audiodsp_fft.c \
	audiodsp_convolve.c \
	audiodsp_rbj.c \
	audiodsp_filter_f32.c \
	audiodsp_tank.c \
	audiodsp_modal.c \
	audiodsp_sampler.c \
	audiodsp_vorbis.c \
	audiodsp_port.c \
	audiodsp_graph.c \
	audiodsp_freeverb.c \
	audiodsp_synth_dsp.c \
	audiodsp_drift.c \
	audiodsp_meter.c \
	audiodsp_microfrontend.c \
	audiodsp_features.c \
	audiodsp_fm.c \
	)

# The graph's OVERDRIVE node needs double-precision libm the RP2040 build
# cannot link (audiodsp_graph_overdrive.h), so CircuitPython leaves it out.
CFLAGS_USERMOD += -DAUDIODSP_GRAPH_HAS_OVERDRIVE=0

SRC_USERMOD_C += $(AUDIODSP_CP_SOURCES)

# CircuitPython's board ports append -Werror=float-equal and
# -Werror=double-promotion (espressif, among others) after CFLAGS_USERMOD, so a
# module-wide -Wno-* would lose. The shared float kernels compare against exact
# zero on purpose (a tail that reaches exact zero is the point of several of
# them) and are byte-for-byte the code the MicroPython and CPython builds run,
# so they are built as they are, with the two warnings off for their objects
# only. py.mk puts a module's objects under $(BUILD)/<module directory name>/.
AUDIODSP_CP_OBJ_CFLAGS := -Wno-float-equal -Wno-double-promotion
$(foreach _s,$(filter $(AUDIODSP_CP_SRC)/shared/%,$(AUDIODSP_CP_SOURCES)),\
    $(eval $(BUILD)/$(notdir $(AUDIODSP_CP_DIR))/$(patsubst $(AUDIODSP_CP_DIR)/%.c,%.o,$(_s)): CFLAGS += $(AUDIODSP_CP_OBJ_CFLAGS)))

# CircuitPython compiles with -fsingle-precision-constant, which would round
# the double constants in the meter, the speech frontend and the FM kernel to
# float and break their agreement with MicroPython and CPython. Those four
# keep their constants as written.
AUDIODSP_CP_DOUBLE_SOURCES := audiodsp_meter.c audiodsp_features.c audiodsp_microfrontend.c audiodsp_fm.c
$(foreach _s,$(AUDIODSP_CP_DOUBLE_SOURCES),\
    $(eval $(BUILD)/$(notdir $(AUDIODSP_CP_DIR))/src/shared/$(_s:.c=.o): CFLAGS += -fno-single-precision-constant))
