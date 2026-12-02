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

AUDIODSP_CP_MODULES := audiodynamics audioroute audiomath audioecho audioshaper \
	audioladder audiooscillator audioconvolve audiobiquad audioverb audiomodal \
	audiosampler audiovorbis audiopump audiograph

AUDIODSP_CP_SOURCES := \
	$(foreach m,$(AUDIODSP_CP_MODULES),$(sort $(wildcard $(AUDIODSP_CP_GLUE)/shared-bindings/$(m)/*.c))) \
	$(foreach m,$(AUDIODSP_CP_MODULES),$(sort $(wildcard $(AUDIODSP_CP_GLUE)/shared-module/$(m)/*.c)))

# These modules have one binding, src/<module>/*.c, that both interpreters
# compile. audiometer and audiofeatures only read memory and an
# audiopump.Tap, and audiofm.Synth speaks the audiosample protocol, which
# CircuitPython's audiocore has in the same shape as audiodsp's. The few
# lines that differ are under AUDIODSP_CIRCUITPYTHON.
AUDIODSP_CP_SHARED_MODULES := audiometer audiofeatures audiofm

AUDIODSP_CP_SOURCES += \
	$(foreach m,$(AUDIODSP_CP_SHARED_MODULES),$(sort $(wildcard $(AUDIODSP_CP_SRC)/$(m)/*.c))) \
	$(AUDIODSP_CP_SRC)/audiopump/audiopump_tap.c \
	$(AUDIODSP_CP_SRC)/cp_compat/audiodsp_build.c \
	$(AUDIODSP_CP_SRC)/cp_compat/objproperty.c
CFLAGS_USERMOD += -DAUDIODSP_CIRCUITPYTHON=1

# __version__ and __revision__ on those modules, as on MicroPython.
AUDIODSP_CP_VERSION := $(shell cat $(AUDIODSP_CP_DIR)/VERSION 2>/dev/null || echo 0.0.0+unknown)
AUDIODSP_CP_REVISION := $(shell git -C $(AUDIODSP_CP_DIR) describe --tags --match 'v[0-9]*' --always --dirty --abbrev=7 2>/dev/null || echo unknown)
CFLAGS_USERMOD += -DAUDIODSP_VERSION='"$(AUDIODSP_CP_VERSION)"' -DAUDIODSP_REVISION='"$(AUDIODSP_CP_REVISION)"'

# audiofeatures' speech frontend and the FFT under it, vendored, which name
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
