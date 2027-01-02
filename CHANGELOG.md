## v0.7.1.dev7 (2027-01-02)

- audiopump: stop wakes the pacing sleep; an upgraded park is honoured (#626)
- audiopump: a fading retarget drops a plain retarget queued before it (#637)
- audiopump: Vorbis decode waits out a gap in its input instead of failing (#627)
- audiopump: retargets as the pump stops on an error or block limit raise (#624)
- audiopump: a zero-byte write is not republished; oversized blocks refused (#625)
- Clean build: the toolchain install stops after 10 minutes (#622)
- Native modules: a stalled toolchain download retries, and a release missing its .mpy files fails (#621)
- Release workflows: verification waits for PyPI's file list (#620)
- Release workflows: verification waits for PyPI's index (#617)

## v0.7.1.dev6 (2027-01-02)

- audiopump: retarget after a one-shot ends raises instead of not playing (#610)
- Publish release packages: refuse a wrong ref before the gates (#616)
- Release workflows: shared publishing-v42 and release verification (#611)
- Gate: count other jobs named gate or evaluate (#607)
- audiopump: a fading retarget plays when a one-shot ends with no last block (#606)
- audiopump: a retarget to bigger blocks waits for ring room in service mode (#602)
- Gate: decide from events and never hold a runner while other checks wait (#601)
- audiopump: keep writing while the sink makes progress (#587) (#600)
- audiopump: wait for the current park request to be acknowledged (#584) (#599)
- audiopump: keep the rest of a service-mode write on pause (#585) (#598)

## v0.7.1.dev5 (2027-01-01)

- audiopump: deinit of a held sample waits for the writer (#594)
- audiopump: a fading retarget into a one-shot's last block plays the new sample (#593)
- audiopump: a retarget during a one-shot's last block plays the new sample (#590)

## v0.7.1.dev4 (2027-01-01)

- audiopump: test pause against a threaded blocking sink (#582)
- audiopump: pause() silences a long looped sample within about 10 ms, not after the whole block plays (#580)
- picotts: build from the picotts repository at v0.2.0 (#579)
- native modules: build with the micropython-natmod v0.1.0 kit (#578)
- CI: a gate job that waits for every other check (#577)
- audiovorbis: report late read errors after valid audio (#576)
- Publishing: require the selected Audio DSP release tag before building (#575)

## v0.7.1.dev3 (2026-12-30)

- Skip the unused consumer digest on Decode’s private ring (#573)
- Tremor: check Ogg framing allocations and propagate OV_ENOMEM (#572)

## v0.7.1.dev2 (2026-12-29)

- Release cached PCM when a mixer voice stops (#570)

## v0.7.1.dev1 (2026-12-28)

- audiopump.Decode: Ogg Vorbis decoded on the driver's worker (#567)
- audiopump: a decode worker beside the pump (port hooks and portable loop) (#566)

## v0.7.0 (2026-12-28)

- CI: check a Release pull request's version and changelog (#563)

## v0.6.21rc14 (2026-12-23)

- wheels: build and test Intel Mac wheels (#561)
- CI: macOS runs the oldest and newest Python on main, not all six (#560)

## v0.6.21rc13 (2026-12-22)

- audiopump: return zero at the end of a MicroPython WAV (#558)
- audiopump: return zero at the end of a CircuitPython WAV (#556)

## v0.6.21rc12 (2026-12-22)

- Build audiovorbis native releases for ARM MicroPython (#553)

## v0.6.21rc11 (2026-12-22)

- audiodsp: attach object representation evidence to native releases (#551)
- Audio: reuse caller buffers and resample to lower rates (#549)

## v0.6.21rc10 (2026-12-18)

- audiograph: DECAY adds a re-strike to the ringing level and pulses on strikes from silence (#547)

## v0.6.21rc9 (2026-12-17)

- ci: bump pypa/cibuildwheel from 4.3.5 to 4.4.0 in the actions group (#506)
- examples: a simpletest for every module, under its current name (#545)

## v0.6.21rc8 (2026-12-16)

- audiograph: render organ and drum graphs with less work (#543)

## v0.6.21rc7 (2026-12-16)

- audiodsp: match CircuitPython audio names in the wheel (#541)
- audiocore: restore typed samples and match stock audio calls (#540)
- audiograph: render rotary, decay and sample-and-hold faster (#538)
- oscillator: render pitched mono sine waves faster (#539)
- audiograph: skip rendering muted sine oscillators (#537)
- audiograph: skip silent mixer inputs and copy at unity gain (#536)

## v0.6.21rc6 (2026-12-15)

- audiospace: Flanger builds on CircuitPython's ESP32 ports (#534)
- audiodelays: share Echo’s delay cursor and feedback writes (#528)

## v0.6.21rc5 (2026-12-15)

- native modules: release builds for stock MicroPython (#532)
- ESP32: compile audiodsp for speed in firmware built for size (#531)
- native modules: build with the shared MicroPython kit (#530)
- audiofreeverb: share the reverb bank with filtered playback (#526)
- audiograph: LPG and ROTARY share synthio’s fixed low-pass filter (#525)
- audiopump: pull into a caller's buffer on CircuitPython (#517)
- audiodsp: one copy of the seven RBJ biquad formulas (#523)
- synthio, audiofilters: filter arguments match CircuitPython's (#521)
- Test CPython: pull requests run five cells, main runs all 24 (#529)
- Stubs CI: run the binding checker even when mypy fails (#520)
- audiospace: share fractional reads in Tank and FeedbackDelay (#524)
- parity: pin every filter, reverb and delay path sample by sample (#519)
- audioutility: I2SOut, AudioOut and I2SIn from the port's own drivers (#518)
- Docs: start audio playback from audiodev (#522)
- audioutility, audiospace: ramps for Mixer and Flanger (#515)
- audiovoices: Note with filter cascades and a 64-voice Synthesizer (#516)
- audioutility: read owned byte blocks and select a channel (#513)
- Release: ask the library index to publish audiocomponent (#514)
- audio bindings: check names and calls against CircuitPython 11 (#512)
- audiospace: one Freeverb kernel, shared delay and tank arithmetic, no dead biquad (#510)

## v0.6.21rc4 (2026-12-15)

- audiocomponent: one contract for effects and instruments (#509)
- tests: MicroPython bindings checked against CircuitPython's audio tests (#508)
- audiovorbis: each release asks lib.omnipython.org to publish its files (#507)
- Stock MicroPython guide: measured S3 memory, and what has run on a P4 (#504)

## v0.6.21rc3 (2026-12-14)

- AUDIODSP_LEAVE_OUT: naming every module builds audiocore alone (#503)
- audiovorbis: ready-made .mpy files on each release, and a build without it (#502)

## v0.6.21rc2 (2026-12-14)

- audiodsp: fifteen modules become five, and the old names are gone (#500)
- natmod: audiomp3 and audiovorbis as native .mpy files (#499)
- natmod: audiodsp's modules as native .mpy files for stock MicroPython (#498)
- Roadmap: native modules for stock MicroPython, one audio surface (#497)

## v0.6.21rc1 (2026-12-09)


## v0.6.21.dev2 (2026-12-09)

- ROADMAP: get_buffer into a buffer the caller passes (#494)
- audiopump: a sink with its own buffer lets the pump wait out a dry ring (#493)
- audiocore: file sources pull without the pump lock (#491) (#492)
- Release workflows: move to publishing-v33 (#490)

## v0.6.21.dev1 (2026-12-07)

- MicroPython builds: name the modules a firmware needs (AUDIODSP_MODULES) (#488)

## v0.6.21.dev0 (2026-12-07)

- audiomp3: how fast it decodes on a classic ESP32, and what slows it (#486)
- audiopump: a park that times out no longer leaves the pump parked (#484)

## v0.6.20 (2026-12-04)

- Meter: scale by 2^k correctly where double is a 32-bit float (#482)

## v0.6.19 (2026-12-04)

- Roadmap: the RP2 pump driver names its chips and the DAC it plays to (#480)
- audiometer, audiofeatures and audiofm on CircuitPython (#479)
- audiometer: every rp2 build takes C state from the interpreter's heap (#478)
- audiometer: Meter() on rp2 takes its memory from the interpreter's heap (#476)

## v0.6.18 (2026-12-02)

- Releases: an sdist on PyPI beside the wheels (#473)

## v0.6.18.dev3 (2026-12-02)

- picotts: text to speech in the wheel, voice included (#470)
- ROADMAP: planned work for audiodsp (#469)

## v0.6.18.dev2 (2026-11-30)

- audiooscillator, audioladder: a synth voice costs a tenth less on a board, same samples (#467)
- gitignore: comment wording (#466)

## v0.6.18.dev1 (2026-11-30)

- audiocore: WaveFile on CPython reads the blocks a board reads (#464)
- docs: audioinstruments and audioeffects replace the archived audiocomponents links (#462)
- examples: a simple test for every audio module, audiodsp_util and audiorender (#463)

## v0.6.18.dev0 (2026-11-30)

- cp_compat: print qstr names as qstr (#458)
- audiometer: a spectrum meter's buffers go in PSRAM on a board that has it (#459)

## v0.6.17 (2026-11-26)


## v0.6.17rc1 (2026-11-25)

- audiograph: drum-machine graphs render a block in less time (#454)
- audiomixer: stopping a voice while the pump plays no longer hangs (#453)
- audiooscillator: an oscillator with nothing patched in works out its step once a block (#452)
- audiograph: mixers, VCAs and the output take a tenth less on RISC-V (#451)
- twins: CPython and MicroPython take the same arguments (#450)

## v0.6.17.dev1 (2026-11-23)

- audiopump: a pump that falls behind cedes its core; silent mixing chains cost nothing (#448)

## v0.6.17.dev0 (2026-11-20)

- audiofm: match the classic instrument's timing, detune, tremolo and output, with headroom for chords (#445)
- Roadmap: audiofm on CircuitPython-compatible boards (#444)
- audiofm: six-operator FM voices that play the classic voice format and its 32-voice banks (#443)
- audiograph: a graph can take its memory from the driver, and gives it back (#442)
- CPython twins: press, release, note_info, file are positional only (#441)
- Parity gate: the Flanger's mix_ramp probe skips CircuitPython; the CircuitPython glue folder is src/circuitpython (#440)

## v0.6.16 (2026-11-17)

- Install: every release is on PyPI (#437)

## v0.6.16.dev6 (2026-11-17)

- Publishing: pre-releases reach PyPI as well as finals (#435)

## v0.6.16.dev5 (2026-11-17)

- audiocore (CPython): reading a live node's attributes costs nothing extra (#433)
- audiocore: WaveFile refuses an audio object as its file instead of crashing (#432)
- Release workflows: pinned to publishing-v28 (#431)

## v0.6.16.dev4 (2026-11-17)

- Type stubs: stubtest holds each one to its module, and audiorender is typed (#427)
- Changelog: the tilt entry drops a reference readers can't follow (#425)
- Changelog: entries drop internal round and program labels (#424)
- docs: a short page on where audiodsp differs from CircuitPython (#423)
- Docs: maintainer notes leave the published site (#422)
- audiopump: the pump plays to a C sink, such as a USB speaker's stream (#420)
- Docs and examples: mpftp is now mcuctl (#421)

## v0.6.16.dev2 (2026-11-11)

- audiomath.Multiply: a mix move walks over 20 ms (#411)

## v0.6.16.dev1 (2026-11-10)

- docs: generate the module reference from the type stubs (#407)
- ci: a stub or the stub test runs the interpreter build (#408)
- stubs: type stubs for the twelve modules that lacked one (#404)
- Level ramps: build under CircuitPython's -Werror=float-equal (#405)
- audiograph: a set lands within one block, and the docs say so (#406)
- audiopump: a port with no threads can render from an interrupt (#403)
- Level and Mix moves walk over 20 ms: Mixer.level_ramp, the nodes, Port.play(after=) (#400)
- DEPENDENCIES.lock: the CircuitPython oracle pin joins the one pin file (#402)
- audiodsp: type stubs for thirteen modules, a check, and wheel packaging (#401)
- audioverb: the tank compiles for speed in size-optimised firmware (#399)
- audiomp3: decoder buffers from the driver's fast memory when it has some (#398)
- Getters stop taking the pump lock to check deinit, so a second thread can read a playing decoder (#397)
- audiopump: the pump runs above the Bluetooth host on ESP32 (#395)
- ci: bump pypa/cibuildwheel from 4.3.4 to 4.3.5 in the actions group (#377)
- Docs: install omnipython-audiodsp, not the old pydevices-audiodsp (#394)

## v0.6.16.dev0 (2026-11-07)

- audiometer: attach() meters a pump tap on CPython too (#392)

## v0.6.15.dev0 (2026-11-07)

- audiomp3: MP3 files decode on CPython with the boards' Helix decoder (#390)
- Docs: Raspberry Pi 5 should take the aarch64 wheel; reports welcome (#389)

## v0.6.14.dev0 (2026-11-07)

- audiomp3: build into MicroPython on 64-bit ARM Linux and macOS (#387)
- Wheels for Linux on ARM64, such as 64-bit Raspberry Pi OS (#386)
- audiopump: a sink with no thread keeps the rest of a long block for later (#385)
- MicroPython: audiodsp builds and links on the stm32 port (#384)
- Style check: fail a pull request on the mechanical style rules (#383)
- LICENSE: copyright Brad Barnett, as the file headers say (#382)
- Docstrings: Google sections and cross-references; licence headers on every file (#381)

## v0.6.13 (2026-11-03)


## v0.6.13.dev8 (2026-11-03)

- audiograph: BIQUAD_RAMP sets how long a biquad walks to new coefficients (#378)

## v0.6.13.dev7 (2026-11-02)

- ladder: keep a channel's state in locals for the block (#375)

## v0.6.13.dev6 (2026-11-02)

- audiomodal: skip idle modes per block and run ringing ones four at a time (#373)
- audiomodal: run the bank mode by mode, bit-identical and about twice as fast (#370)
- Docs: GLISS_STEP's grid is step times UNIT over 12, so a semitone at 1 V/octave is 0.1 (#372)

## v0.6.13.dev5 (2026-11-02)

- audiograph: WAVETABLE and ROTARY nodes (#369)
- audiograph: retune a STRUCK bank in table(), not in the block that strikes (#368)

## v0.6.13.dev4 (2026-11-02)

- audiograph: ACID, SPRING, ADSR2, GLISS and FOLLOW nodes (#365)
- audiograph: take struck and decay tables while the pump plays (#364)

## v0.6.13.dev3 (2026-11-01)

- audiograph: DECAY, PINK and CRUSH nodes for the drum machines (#362)

## v0.6.13.dev2 (2026-11-01)

- audiograph: STRUCK, PICKUP and TREMOLO nodes (#360)
- CI: run the jobs a change can reach; a release bump and docs run nothing, a weekly run checks everything (#352)
- audiograph: round a sample with two adds instead of a branchy helper (#359)

## v0.6.13.dev1 (2026-10-31)

- audiosampler: CircuitPython's binding tests vibrato depth without == (#357)

## v0.6.12 (2026-10-31)

- audiosampler: keep the filter and LFO state out of the voice table (#355)

## v0.6.11 (2026-10-31)

- synthio.Biquad: take CircuitPython main's widened biquad (#353)

## v0.6.11.dev10 (2026-10-30)

- audiograph: Graph.swap, so a graph the pump is playing trades patches with a freshly compiled one at a block boundary; carry works on a parked graph; a carry no longer copies the source's whole table list on every node (#350)

## v0.6.11.dev9 (2026-10-30)

- Graph carry probe: compare as it renders, so it fits MicroPython's heap; install setuptools for the fault builds
- audiograph: Graph.carry, so a graph built beside a running one takes over its nodes' state

## v0.6.11.dev8 (2026-10-30)

- audiograph: a MODAL node, a struck modal resonator bank

## v0.6.11.dev7 (2026-10-30)

- audiograph: an LPG node, the vactrol low-pass gate (#344)
- audiograph: a WAVEFOLD node, the West Coast wavefolder (#343)
- Graph nodes probe: run on CircuitPython, which has no OVERDRIVE (#342)

## v0.6.11.dev6 (2026-10-30)

- audiograph: a PAN node, a stereo mixer with a balance on each input (#340)
- audiopump: DriftResampler, which holds a Ring filled on another clock at its target fill (#339)
- Roadmap: the native-module kit's remaining pieces (#338)
- audiosampler: a resonant low-pass, a modulation envelope and two LFOs per voice (#337)
- audiofeatures: a voice activity flag per slice (#336)
- audiofeatures: speech features for a wake word model (#334)
- audiopump.Ring: prove an underrun is silence and a count, and an overrun a short write (#335)

## v0.6.11.dev5 (2026-10-29)

- audiograph: a TANH node, so a saturating mixer renders the same bytes everywhere (#332)
- AGENTS.md: say how examples are written (#331)
- Point at PyDevices/gallery (#330)

## v0.6.11.dev4 (2026-10-28)

- audiograph: tables in pages, so a large patch fits a fragmented heap (#328)
- Shorten AGENTS.md to tips; the parity-gate and oracle rules move to a docs page (#327)
- Add a simpletest: a synthio chord through a low-pass, saved as a WAV (#325)

## v0.6.11.dev3 (2026-10-28)

- audiobiquad: buffer_size, so a host's 64-frame blocks need no chunking

## v0.6.11.dev2 (2026-10-27)

- audiograph: OVERDRIVE in its own file, left out of CircuitPython
- docs: the graph's oscillator plays a triangle and a sine too
- audiograph: an exponential curve for the VCA
- audiograph: a clipping two-pole filter and an overdrive
- ci: bump pypa/cibuildwheel from 4.3.1 to 4.3.4 in the actions group (#316)
- Docs: link the repo paths the prose names (#321)
- Docs: README to the short form, the rest into a docs tree
- audiograph: a graph is an audio sample the pump pulls, changed through its own queue

## v0.6.11.dev1 (2026-10-27)

- Publish as omnipython-audiodsp (#318)
- upstream-sync: list upstream's audio modules at each resync, so a new one is noticed there (#315)
- audiograph: round without lrintf so RP2350 CircuitPython links (#311) (#314)
- Resync the CircuitPython modules with 11.0.0-alpha.2 (#313)
- AGENTS.md, porting plan: 55 instruments and 45 effect classes (#312)

## v0.6.10 (2026-10-22)

- audiograph: Graph.get converts its float to mp_float_t, so double-float builds compile

## v0.6.9 (2026-10-22)

- Roadmap: audiograph as a source the pump pulls
- audiograph on CircuitPython: go through void * for the output block's int16 pointer

## v0.6.9.dev5 (2026-10-21)

- audiograph: a phaser, a glide, LFO shapes and a clocked sample-and-hold

## v0.6.9.dev4 (2026-10-21)

- audiograph on CPython and CircuitPython, and a three-way render comparison
- audiopump.Ring on CircuitPython: size the ring for ESP32's I2SOut, and the board check
- audiopump.Ring on CircuitPython: the README, a parity check against the pump's Ring, and the mixer test on MicroPython in CI
- audiopump.Ring on CircuitPython: a stream sample Python fills and the board's outputs pull

## v0.6.9.dev3 (2026-10-21)

- audiograph: a C graph runner over the existing kernels (MicroPython only)
- Spike: audiograph, a C graph runner over the existing kernels (MicroPython only)

## v0.6.9.dev2 (2026-10-21)

- audiomath.cast_into: a float block into an int16 buffer, allocating nothing

## v0.6.9.dev1 (2026-10-21)

- deinit probe: call Ladder.modulate with the cutoff input it takes
- audioladder: a cutoff input read every sample, for audio-rate filter FM

## v0.6.8 (2026-10-21)

- audioecho.FeedbackDelay: a splice on a fading repeat does not search on
- audiosampler: raise the voice ceiling from 64 to 128 (#289)

## v0.6.8.dev4 (2026-10-20)

- audiooscillator: a band-limited oscillator with sync, FM, PWM and pitch at audio rate
- audioladder: buffer_size, so a host's 64-frame blocks need no chunking
- audiomixer (CPython): scale a voice at any level in C, not in Python (#273)
- audioecho.FeedbackDelay: a splice that nothing near fits searches on

## v0.6.8.dev3 (2026-10-20)

- audiosampler: SampleBuffer, sample memory outside the collected heap; and a voice renders its clean frames in a loop of their own
- tests: drop an unused import
- synthio (CPython): a block where nothing sounds returns silence without mixing down (#278)

## v0.6.8.dev2 (2026-10-19)

- audiodsp_sampler.h: the play() comment, unscrambled
- audiosampler: fade a stopped or stolen voice out over 5 ms
- audiomixer: pass a unity-level voice through without scaling it

## v0.6.8.dev1 (2026-10-19)

- Roadmap: more sampler voices, and a fade on a stolen voice
- audiopump.Ring: a C producer's write, for a USB host's capture stream
- audiosampler: a sample player with pitch, loops and an envelope (#272)
- audiometer: the UAC source goes with usbif's device pump; a Tap meters any pump stream
- audiopump: Ring.from_usb takes a USB streaming endpoint straight into the ring
- ci: bump pypa/cibuildwheel from 4.2.1 to 4.3.1 in the actions group

## v0.6.7 (2026-10-16)


## v0.6.7.dev1 (2026-10-15)

- CPython extension: declare that it doesn't need the GIL (free-threaded 3.15t) (#268)
- Retire the soundtrack render reference (#269)
- synthio (CPython): one block clock per thread, so threads stop stepping each other's LFOs (#266)
- CPython extension: lock each node per call, fill the meter table at load, own TankState's table items (#267)
- Build wheels for CPython 3.15 and 3.15t (#265)
- Biquad: spell out the float-to-double promotions in the SVF handover (#264)
- Changelog: say what 0.6.6 carries (#263)

## v0.6.6 (2026-10-15)

- The same source as v0.6.6rc9; the release candidates below list what changed since 0.6.5

## v0.6.6rc9 (2026-10-15)

- audiobiquad.Biquad: a coefficient move walks over 20 ms instead of thumping
- Roadmap: a level ramp on audiomixer voices

## v0.6.6rc8 (2026-10-15)

- audioecho.FeedbackDelay: a new wow_shape dips the depth to zero and swaps there

## v0.6.6rc7 (2026-10-15)

- audioroute.Splitter: clear(), which lets go of what the ring holds and no tap has read
- audiodynamics.Dynamics: a mono block is written at its own stride, so short source buffers no longer leave stale frames
- CPython: don't traverse a held Py_buffer's exporter

## v0.6.6rc6 (2026-10-14)

- deinit probe: a call recipe for Waveshaper.recentre()
- audioshaper.Waveshaper: recentre(), the play operator let go once the input has been silent a block
- audioecho.FeedbackDelay: wow_depth_ramp_ms, how long a wow depth change takes to arrive

## v0.6.6rc5 (2026-10-14)

- audioconvolve: room_peak_gain's reading starts initialised, and the deinit probe calls room_peak_gain_for
- audioconvolve.Convolver: room_peak_gain_for, the reading before the room is built
- audioconvolve.Convolver: room_peak_gain, the synthesized room's peak gain on low material

## v0.6.6rc4 (2026-10-14)

- multitap_reset_probe: tap levels exact in binary, so the float build agrees
- audioconvolve.Convolver: a wet gain moved with the room fades with it
- audioconvolve.Convolver: wet_gain, a gain on the wet path alone
- audiodelays.MultiTapDelay: a reset puts the write heads back at the top

## v0.6.6rc3 (2026-10-14)

- audioecho.FeedbackDelay: the chord splice's attacker findings
- audioecho.FeedbackDelay: the loop shifter's splice matches a chord as a chord
- Shifters: the first channel alone places a splice, so a stereo node splices its left channel as a mono one does
- Shifters: the attacker's findings on the band limit and the splice
- PitchShift and the loop shifter: a splice lands in phase, so a held note plays its shifted pitch
- audioecho.FeedbackDelay: an upward loop shift is band-limited, so a climb no longer folds back past Nyquist
- audiodelays.Flanger: in the lifecycle matrix, and a pull returns when the source has nothing to give

## v0.6.6rc1 (2026-10-13)

- PitchShift and GranularPitchShift: a pull returns when the source has nothing to give (#243)
- audiodelays.Echo: a looped source that comes back empty no longer hangs the pull (#242)
- audiodelays.Echo and MultiTapDelay: a Time brought back after a shorter one plays nothing from before (#241)
- PitchShift and GranularPitchShift: a reset starts them again where a new node starts (#240)
- audiovorbis: a deep caller or a crafted file can no longer crash the board (#239)
- Play Ogg Vorbis files with audiovorbis.VorbisDecoder (#238)
- audioconvolve.Convolver: a reload keeps the audio in flight and crossfades the block being played (#237)

## v0.6.5 (2026-10-10)

- ROADMAP: the patch-change fade has landed (#234) (#235)
- audiopump: a swap that outlasts the ring fades out and back in (park and retarget take fade=) (#234)
- A set() lands whole: options are staged off the lock and swapped in at once (#109) (#233)
- Re-capture the render reference for Perihelion, Automata and ShimmerLab, and record what each capture came from (#232)
- Re-pin the CircuitPython 11.0.0-alpha.1 oracle, rebuilt with audiodsp at 12cf627 (#231)
- audiomixer: a host reset keeps every voice where it was (#178) (#229)
- Delay nodes: one lifecycle matrix, and the two things it found (#218) (#226)
- audioroute: a mono tap's buffer is the tap's own on CPython too, and Port gets its tests (#178) (#228)
- audioverb.Tank: a filter or the modulation brought back from 0 starts from what is playing (#207) (#227)
- Correctness standard: a setting derived through libm differs on the boards, and that is audiodsp#183 (#230)
- audiodsp_trig: reduce angles without fmod, so CircuitPython links on the RP2040 (#210) (#225)

## v0.6.5.dev1 (2026-10-09)

- audiodelays.PitchShift: freeze, from CircuitPython 11.0.0-alpha.1 (#222)
- README: what a build from this repository alone does, and no workspace paths (#223)
- Resync the CircuitPython modules with 11.0.0-alpha.1 (#221)
- audiomp3: a looping MP3 plays its second lap like its first (#219)
- Re-pin the CircuitPython 11.0.0-alpha.1 oracle, rebuilt with audiodsp at 43a871e (#217)
- MultiTapDelay keeps its lanes and never spins; FeedbackDelay's wow and pitch shift park at a zero crossing (#177) (#216)
- Port upstream's 6dddbda87 buffer-length and silence-fill fixes, and move the oracle to CircuitPython 11.0.0-alpha.1 (#201) (#215)
- CircuitPython builds audiodsp as a user C module only (#212)
- FeedbackDelay, Tank and Convolver: a tail rings out when its source ends, then the node rests (#180) (#213)
- A host reset keeps the source frames a node has already taken (#181) (#211)
- audioecho.FeedbackDelay: delay_frames, a delay in frames that always lands on the frame (#206)
- audioroute: the CPython Splitter drops a part-frame block, MidSide's surface is the native one, and set() takes the pump lock (#209)
- audiomixer.Mixer: deinit() lets go of every voice's source (#208)
- audiomixer on CPython: a pending level move is forced per source stretch, as the native mixer does (#203)
- Delays: control writes take the pump lock, released effects let go of their source, and the MultiTapDelay twin clears its line as the native node does (#205)
- audioconvolve.Convolver: load() and synthesize() build off the lock and swap the impulse in under it (#204)
- __revision__ is computed when the firmware builds, and names the release tag (#202)
- audiodelays.Echo: a delay line shorter than one buffer stays inside its allocation (#200)
- audiodelays.Echo on CPython: default mix is 0.25, as on MicroPython and CircuitPython (#197)
- Released nodes refuse every method, and give their storage back at deinit() (#198)
- audiometer builds on the webassembly port (#199)
- Android wheels: fetch the target Pythons with retries before cibuildwheel does (#196)
- Build into CircuitPython 11 as a user C module (#195)

## v0.6.4 (2026-10-08)

- CI: run once per change, and skip documentation-only changes (#192)
- audiopump on CPython: the service-mode engine, with the native module's names and bytes (#190)
- Comments: reword notes for users (#188)
- Add ROADMAP.md for planned work, and make public text stand on its own (#187)
- Release PRs from publishing-v13: the description says what the PR changes and what merging does
- audiometer: band levels for a spectrum meter, out of usbif (#186)
- ci: bump actions/checkout (#175)
- Fetch Adafruit_MP3 at its pin when it's missing, instead of stopping: a fresh clone builds outside any workspace (#185)
- audiodsp brings no ulab: a build that wants ulab names it (#184)

## v0.6.3 (2026-09-29)

- The same code as v0.6.3rc3. What changed since v0.6.2 is listed under the three release candidates below.

## v0.6.3rc3 (2026-09-29)

- tests/parity: tank_state_probe cuts its networks in integers
- audioecho.FeedbackDelay: a cross-fed stereo tail reaches exact zero (#170)
- audioverb.Tank: set(delays=..., taps=...) re-cuts a playing node in place (#169)
- audioverb.Tank: the tilt's pole keeps tracking while tone_db is 0 (#168)
- Tag release: a manual run, for a merge whose push event never arrived

## v0.6.3rc2 (2026-09-28)

- audioconvolve.Convolver: each side of a synthesized stereo room is normalised on its own (#164)
- audioconvolve.Convolver: a re-synthesis keeps the audio in flight and crossfades the block being played (#163)

## v0.6.3rc1 (2026-09-28)

- audioecho.FeedbackDelay: a new wow_depth_ms ramps in over 20 ms (#160)
- audioecho.FeedbackDelay: the loop high-pass holds a zero state while cut_hz is 0 (#159)
- audioecho.FeedbackDelay: the loop low-pass follows the tap while damping_hz is 0 (#158)
- audioecho.FeedbackDelay: with damping_hz in, a tail still reaches exact zero (#157)

## v0.6.2 (2026-09-27)

- audioecho.FeedbackDelay: a tail reaches exact zero at every feedback (#153) (#154)
- audiopump.Tap: a C stream reader (position, frame size, read_since) for readers that cannot wait on the interpreter (#152)
- Upload to production PyPI from this workflow (needs .github#53 and a new publishing tag first) (#151)

## v0.6.1 (2026-09-25)

- README: install from PyPI; audiocomponents counts are 55 and 45
- README: add this module to your own MicroPython build with one include() line (#148)
- Publish final releases to production PyPI as well (#147)

## v0.6.0 (2026-09-23)

- docs: add audiodsp newcomer guide (#145)
- AGENTS.md: the interpreters, the oracle and the CircuitPython checkout no longer live in cmods
- tests: the oracle and the interpreters are found in the bin/ beside the checkout
- ulab is named by the manifest, once, for every port (#144)
- flake8: c_module is manifest vocabulary, not an undefined name
- manifest: name this repo's C module with c_module() (MicroPython 1.29)
- The pump's per-block path can be placed in IRAM, behind a knob (#142) (#143)
- audiopump: a strike on a modal bank can carry a frame (#138)
- synthio: a refused press is counted, so the instrument layer can see it (#137)
- audiopump.Tap: a read with nothing new says so, instead of answering with history (#136)
- the float family: bounded in the gate, written down, six issues closed (#141)
- docs: two numbers that stopped being true (#140)
- audiomodal: the inner loop runs over the modes that can sound (#139)
- audiocore: the funnel refuses a loop entered at any node, not only at a Port (#135)
- audiopump: a file-backed source is refused at handover, however deep (#134)
- audiopump: the 64-bit status words, audited against the 32-bit-atomics rule (#133)
- audiodsp: a deinit() holds the pump lock over its whole body, and it is checked (#132)
- audioshaper: the oversample ceiling is 16, and a build-time knob (#131)
- docs: the Phaser's held DC, re-measured and traced to its fixed point (#130)
- audiomixer: a voice at level 1.0 is a wire (#129)
- tests: a live set() on Ladder and FeedbackDelay lands, measured rather than assumed (#128)
- ci: bump pypa/cibuildwheel in the actions group across 1 directory (#65)

## v0.5.1 (2026-09-22)

- The release gate expects the 18 wheels this tree builds, not the 21 it built with Python 3.10 (#123)
- **v0.5.0 was tagged and published nothing.** Its release run built every
  wheel this tree builds — eighteen — and then stopped at a gate that still
  expected twenty-one: Python 3.10 had been dropped on 2026-09-10, so the three
  cp310 wheels were no longer built, and the expected count in the publish
  workflow had not followed. The count is 18 now, the dead `cp310-*` selector is
  gone, and the README and the wheel-building notes say 3.11. The tag cannot be
  reused, so the first published release of `pydevices-audiodsp` is this one
  (#122).

## v0.5.0 (2026-09-21)

- audioif is audiodsp: every identifier, header, build knob and package name (#119)
- The audio pull runs off the interpreter thread, and a component's output stops changing identity (#107)
- A mixer voice borrows its source's buffer; the twin copied it
- The oracle is rebuilt with SampleHold in it, and re-pinned
- Parenthesise the Flanger's int32 alternative so it reads as the shift it is
- Prepare three CircuitPython PRs: the SpeedChanger rate and phase, and the Flanger overflow (audioif#94, audioif#76)
- A setting derived in Python gets rounded the way a board would (audioif#80)
- The soundtrack render gate points at mpvst again (audioif#88)
- audioshaper: name the Waveshaper's own headroom ceiling, CLIP_HEADROOM (audioif#99)
- Write down the hold: what it is, and why it is not a SpeedChanger rate
- The hold's gates: three-way agreement, and traits that measure exactness
- audioshaper.SampleHold: a hold that counts instead of drifting
- CIRCUITPYTHON_ORACLE declares the 10.3.0 tag the tree has been at since 2026-09-09
- The oracle moves to a path no build script writes, and is re-pinned at 977ef26 (#89)
- A SpeedChanger carries its phase across a source buffer instead of restarting
- A SpeedChanger's rate rounds to its Q16 step instead of falling short of it
- The CircuitPython copy manifest carries audiomodal's shared kernel
- A Splitter writes a block bigger than its ring in pieces, not over itself
- A mixer voice will not loop a sample too short to fill one word
- aarch64 reproduces the effects oracle now, so its allowance goes
- No fused multiply-add anywhere in the shared kernel, not just in dynamics
- The mixer twin scales a voice in float32, because the kernel does
- Record audiomodal's measured cost on the P4
- audiomodal: muting a mode must not stop it, and M12 says so
- Record audiomodal in upstream-diff, README and the module lists
- audiomodal: the CircuitPython half, the gates, and the limit cycle M7 found
- audiomodal: a resonator bank, because a chain of biquads cannot be one
- Add remix_s16 so a stereo push path can feed a mono wire (#81)
- The float cell diverges on six probes, not three
- Drop Python 3.10
- verify_dsp: narrow the float cell to the divergences already filed
- The revision test skips where a build cannot know its revision
- **This repository is `audiodsp` now.** It was named `audioif` until
  2026-09-21; that name now belongs to the audio hardware layer (the pump's
  platform drivers), which lines audio up with `displayif` and `usbif`. What
  changes for you: the PyPI distribution is `pydevices-audiodsp`, the
  pure-Python helper package is `audiodsp_util`, the CPython extension is
  `_audiodsp`, and every C identifier, header and build knob carries the
  `audiodsp_` / `AUDIODSP_` prefix. The modules you import — `audiocore`,
  `synthio`, `audiopump` and the rest — are unchanged. Issue numbers carried
  over with the rename.
- **`audiopump`: the audio pull, off the interpreter thread.** A new module
  runs the block pull in C on a thread the interpreter is not on — a task
  pinned to the other core on esp32, a native thread on unix and Windows, the
  calling thread through `service()` where there are none — so a graph keeps
  an exact clock while a screen redraws and a USB stack runs. `spawn`,
  `pull`, `service`, `retarget(sample, loop=…)`, `park`/`unpark`, `shutdown`
  and a status `bytearray` of counters; `Ring` (an audiosample node Python
  pushes PCM into), `Events` (frame-stamped presses the pump applies at block
  boundaries), `Tap` (read what is going out without being in the path) and
  `now()`. The pull never raises: it publishes a fault code and stops,
  because there is no interpreter on that thread to raise on.

  **A full output ring makes the pump wait rather than drop the block**, and
  `audiopump.backpressure()` is the new public question a driver asks before
  deciding whether to park the pump between ticks. It is True on a threaded
  port whose driver fills in `park_spin` and True in service mode, where the
  loop hands the thread back on a full ring; False only on a threaded build
  with no `park_spin`, which is a driver that is not finished. On the
  **desktop unix build**, with an app doing 3.5 ms of work a tick, the
  interpreter spends **52 ms per 10 s on audio against 862 ms on the old
  interpreter-thread path** — a parked pump cost 923 ms and spun 94 % of a
  core, and now sleeps at 1 %. With no app work the two are level (758 ms
  against 713). A WAV plays back byte-identically 10 times out of 10 with
  all eight cores of that box busy, overflow count 0 by construction; with
  the drop planted back, 0 of 10.

  `retarget`'s `loop=` travels **with** the swap rather than being stored
  when it is called, because the old tail is pulled until the next block
  boundary; lowering the flag early kills the pump one block before the new
  tail runs. Omitted, it leaves the flag as `spawn()` set it.

  It is in **every MicroPython port** — unix, Windows, WebAssembly, esp32 —
  and in **neither the CPython wheel nor CircuitPython**. The wheel excludes
  it rather than stubbing it, because it is a MicroPython C module
  (`MP_REGISTER_MODULE`, `mp_obj_t`, a VM root array) and a desktop Python
  program has threads of its own; CircuitPython's playback layer already
  pulls natively from its own audio thread, so a second loop would be a
  second owner of the same graph. Both still take the lock and the hook
  table on default hooks, which cost a load and a branch, and `nm -u` on the
  wheel finds **no pthread symbol at all** where the old lock had a real
  recursive mutex.

  The platform half is not here. The thread, the mutex, the clock and the
  sink arrive through sixteen hooks in `src/shared/audiodsp_port.h`, every one
  of which may be NULL — a table of nothing but NULLs is a complete
  one-thread port. `audiopump.driver()` says at run time which driver bound
  (`esp32`, `pthread`, `win32`, `none`), so a build whose driver silently did
  not link says so out loud. Writing one: `docs/pump-ports.md`.

  `tools/check_portable.py` keeps this repository's C free of platform
  includes and platform calls, and is armed rather than merely quiet: clean
  across 280 files, three hits with a `<pthread.h>` and a `clock_gettime()`
  planted in the lock. It found one real hit — `src/audiomp3/MP3Decoder.c`
  had carried `#include <unistd.h>` all along for `SEEK_SET`, which is ISO C
  and is `<stdio.h>` now.

- **`audioroute.Port`: a component's output stops changing identity.** A
  zero-copy pass-through whose `get_buffer` hands back its source's own
  pointer, length and result, and whose `play(source)` re-points it against a
  pull in flight — the lookup, the deinit check and the format match on the
  calling thread where raising is free, then the lock for three stores. A
  consumer takes it once and keeps it.

  What it fixes, in one line each: build an effect with Mix at 0, wire it to
  a mixer voice and turn Mix up — before, nothing happens; after, the effect
  is heard. Move a Phaser's Stages — before, the consumer goes silent; after,
  it phases. About twenty classes replace their output node after
  construction and no consumer was ever told.

  Eleven classes across the families render the same digest with the port in
  the path as without it, on MicroPython and on CircuitPython. Cost is about
  **20 ns a block on x86-64** (the slope of 0, 25, 50 and 100 stacked ports);
  on an ESP32-P4 it is unmeasured, and the estimate from four classes timed
  on both is about 700 ns. `Port` has no `stop()` — it always has a source —
  and a port pulled while already inside itself publishes a loop fault and
  returns an error in 17 us rather than recursing until the stack is gone.

- **The pull is a critical section, and nothing in it raises.** One
  recursive, priority-inheriting mutex (`src/shared/audiodsp_pump_lock.{c,h}`)
  is held by the pump for one block pull and by a control path around its
  final swap only — never across an allocation, never across anything that
  can raise. So a knob moves, a patch changes and a note is pressed with no
  ceremony at all from the caller. A swap holds the audio for **1 us median
  and 1.1 ms worst** against a 5333 us block on x86-64, and 180 storms over
  45 classes — 4.4 M control moves against 16.7 M blocks — found no crash and
  no bad digest, where five runs out of five crash with the lock compiled
  out.

  The two funnel sites in `audiosample_get_buffer`/`reset_buffer` — the
  protocol lookup and the deinit check — return `GET_BUFFER_ERROR` and leave
  a code in a fault register instead of raising. Every node in the palette
  already turns that into silence, so a torn graph is a quiet block rather
  than a core dump. **`audiocore.get_buffer()` and `reset_buffer()` still
  raise** — the two checks moved up into `audiocore_check()` in
  `src/audiocore/module.c`, where there is a thread to raise on, so the
  promise made to a script is kept on the same call with the same exception.
  The fault is published only from the pump's own thread: a control
  thread legitimately pulls released nodes (a rack's `deinit()` stops each
  child in turn), and publishing there took the audio down on the first patch
  change on an ESP32-P4.

- **`synthio.Synthesizer` pulls its free-running blocks without re-entering
  the interpreter.** `get_buffer` walked `synth.blocks` with
  `mp_getiter`/`mp_iternext` on every block. `mp_iternext` calls
  `mp_cstack_check()`, which reads the calling thread's registered stack
  limits — and a C pump thread has none, so it read garbage and segfaulted
  before anything else could go wrong. It walks the list directly now.
  `blocks` is created as a list and exposed read-only, so the traversal is
  identical with no runtime in it; anything that is not a list is skipped
  rather than iterated, because a custom iterable's `__next__` is Python and
  Python cannot run on that thread at all.

- **A mixer voice mixes its source's buffer as it stands at mix time, on the
  CPython twin too.** `common_hal_audiomixer_mixervoice_play` keeps what
  `audiosample_get_buffer` handed back, and what it hands back is a pointer
  into the source node's own buffer — one buffer per node, not a queue. So
  anything that pulls the source between the fetch and the mix overwrites it,
  and the voice mixes the later block. The twin copied instead, and a class
  that settles a filter behind a voice it has already attached therefore
  rendered its first block differently on CPython than on desktop
  MicroPython, desktop CircuitPython and both boards: `Saturation`'s two
  `Bias`-off-centre patches came out `3b0e6b65f9c782d0` where every native
  leg said `1f9bcf50dc14a4ee`.

  `audiocore._AudioSample._publish` is the rule now — a node hands back its
  own buffer, refilled, with as many slots as the native rotates through (one
  for the nodes audiodsp wrote, two for the ported CircuitPython effects, for
  `Mixer` and for the synthesizer) — and `audiocore._borrow` is the in-graph
  pull that does not copy. `audiocore.get_buffer` still copies, on both
  targets, because it is the script-facing one.
  `tests/parity/mixer_borrowed_block_probe.py` is the gate, and
  [docs/correctness-standard.md](docs/correctness-standard.md) carries this as
  the third way one twin and three natives part company. audiodsp#89.

- **The soundtrack render gate runs again.**
  `tests/parity/capture_render_reference.py` had not been able to start since
  micropython-vst3 became mpvst. It looked for `<checkout>/soundtrack` and ran
  `tools/render_preview.py`; mpvst `ef0bed5` moved both composers beside their
  songs, so the soundtrack is `examples/soundtrack/` and the renderer is
  `examples/soundtrack/composer/preview.py` with `harness.py`. The script
  drives that, invoked as mpvst documents it, with the checkout defaulting to
  `../mpvst` (`--mpvst`; `--vst3` still answers). What it measures is
  unchanged: the old renderer and the new one are both thin shims over this
  repository's own `audiorender`, so the report is the same report and
  `normalize()`, `TRACK_LINE`, `SECTION_LINE` and `MASTER_LINE` read it as
  they did. One parser did need loosening — the renderer prints an elapsed
  time it gets by subtracting two wall-clock readings, and under WSL the clock
  resyncs backwards often enough that the figure comes out negative, which the
  normalizer's pattern did not match and which would have left an
  irreproducible number in a report that is diffed.

  `preview.py` loads an instrument the way the sidecar does, through the
  bundle's `mpvst_instrument_adapter`, so it wants MPVST installed. Rather
  than require a build, the gate points `MPVST_BUNDLE` at mpvst's own `lib/`,
  which is the directory an install is staged from and holds the adapters and
  nothing else. That is not a convenience: a staged bundle also carries
  *copies* of `audioinstruments` and `audioeffects`, and `harness.py` puts the
  bundle ahead of `PYTHONPATH`, so pointing at a real install would have made
  `--components-lib` inert and quietly graded a stale library instead of the
  one asked for. `MPVST_COMPONENTS_LIB` is set from the same directory, so the
  patches the composer reads and the packages the render imports cannot come
  from two different trees.

  A piece that cannot be rendered at all is now reported and the run carries
  on, rather than ending the gate. That is not hypothetical: two pieces build
  a `Chorus` the way `audioeffects` used to take one and fail immediately
  ([mpvst#8](https://github.com/PyDevices/mpvst/issues/8)), and stopping at
  the first of them left the other six unmeasured — which is the shape of
  failure this gate exists to avoid.

  The golden was **not** re-captured. It holds seven pieces from 2026-09-03
  and the soundtrack has grown since; whether that baseline is still the
  reference or should be re-taken against today's pieces and today's DSP is
  a human's call, never an automated one (audiodsp#88).
- **`audiodsp_util.float32`, and the rule that a setting derived in Python
  goes through it.** A Python float is the interpreter's `mp_float_t` — a
  double here and on the desktop MicroPython, a **single** on every board and
  on a `MICROPY_FLOAT_IMPL_FLOAT` build — so `node.mix = 0.35` is two
  different numbers and the node renders different bytes on a board before
  its kernel is reached. `lib/audiodsp_util/` is `struct` and two functions:
  `float32(value)`, the round trip that is the identity on a single-precision
  target and a rounding on a double one, and `float32_bits(value)`, the exact
  way to print a float that two interpreters have to agree on.
  `docs/correctness-standard.md` carries the rule; it is also what
  audiocomponents#75 needs on the class side.

  What found it: `clean-build.yml`'s `unix-usermod (float-precision)` cell,
  where `verify_dsp` had six probes disagreeing with CPython. Four were the
  probes' own arithmetic and are fixed here. Three printed a gain reduction
  as `"%.6f"` whose **float32 bits were identical on all three targets** —
  MicroPython's single-precision formatter is not correctly rounded to seven
  significant digits, so that column compared formatters, not DSP; they print
  the bit pattern now. `granular_pitch_shift_probe` passed `mix=0.35`.
  `biquad_component_probe` derived its square wave from a Python float phase,
  so on a single-precision build it was filtering a *different waveform* (8
  frames flipped in mono, 96 in stereo); its material is integer arithmetic
  now, which is not byte-identical to the old float form on a double build
  either, so `golden/biquad_component.json` was re-captured. The CI cell's
  `--known-divergent` list drops from six probes to two.

  The two that are left are below the probes and each has its own issue:
  audiodsp#101, `synthio.Biquad` deriving W0 at `mp_float_t` width where the
  CPython extension calls the shared `double` `audiodsp_biquad_cp_w0()`; and
  audiodsp#102, a filtered `audiodelays.Echo` doing `echo * decay + sample` at
  `mp_float_t` width in C and in double in the twin. Both were proved by
  landing the CPython twin on the float build's bytes exactly, and both move
  board digests, so neither is folded in here (audiodsp#80).

- **`audioshaper.Waveshaper`'s own headroom is documented, and pinned by a
  trait test.** A curve that reaches the rails and a `post_gain` above about
  0.74 saturates the node's *own* output: the half-band decimator rings
  about a third past the rails on a hard edge, at the base rate, after the
  oversampling is already done, where no factor of it reaches. Measured on
  a hard-clipping table driven hard (x4, 1010 Hz, 48 kHz, bare node): the
  alias floor is flat through `post_gain` 0.80 and 13 dB worse by 0.90.
  `audioshaper.CLIP_HEADROOM = 0.74` names the ceiling — keep
  `post_gain * max(abs(curve))` at or below it for a curve that reaches the
  rails, and put the rest of the wanted level on a mixer voice after this
  node. No DSP changed: the docstring, `docs/upstream-diff.md` and a new
  `HeadroomTest` in `tests/test_cpython_audioshaper.py` say what a drive
  class (Distortion's second set of fixes) had already found and was carrying
  its own 0.74 ceiling for, uncredited. The constant lives on the CPython
  twin only — neither the MicroPython usermod's module globals nor the
  CircuitPython spike's export anything past `__version__`/`__revision__`
  and the two types, the same as `GROUP_DELAY_SAMPLES` beside it
  (audiodsp#99).

- **`audioshaper.SampleHold`**, a new node: a zero-order hold in which `num`
  source frames carry `den` new values, at a ratio that is exact. One frame
  in, one frame out, at the source's own rate, channels and bit depth; the
  accumulator is the remainder of `n·den` modulo `num`, so 26 040 Hz at
  48 kHz is 400/217 and stays 400/217 however long the render runs.
  `num == den` is a wire byte for byte, `latency` is 0, and `set(num, den)`
  moves the ratio mid-stream.

  It exists because the palette's sample-and-hold was a pair of
  `audiospeed.SpeedChanger` nodes, down by the hold ratio and up by its
  reciprocal, and that pair cannot be made reciprocal: the rate is 16.16
  fixed point and inverts exactly only at powers of two. Measured on the
  audioeffects' shipped hold, the two rates multiplied to 0.9999947 at
  48 kHz — one sample late per 189 339 frames — and 1.0000108 at 44.1 kHz,
  one sample early per 92 708. A click read delay 1 at frame 256 and 2 at
  frame 196 608; at Mix 0.5 a steady 12 kHz tone swung 10.74 dB over a
  twelve-second render, which is a slow flange on a setting nobody was
  touching. The rate form was **not** added to `SpeedChanger`: that module is
  a CircuitPython port, an argument added to audiodsp's copy would not exist
  on a stock board, and `audiospeed` is byte-identical to what it was
  (audiodsp#97).

- `audiospeed.SpeedChanger` **carries its phase across a source buffer**.
  Upstream zeroes the accumulator every time it takes a new buffer, so what the
  node renders depends on how the node above it chunks its output: the same
  hold over 64- and 256-frame buffers differed in 1947 frames of 2048. A
  sample-and-hold built from a pair therefore drifted (73 codes over 65536
  frames at 48 kHz, 430 at 44.1) and spread its images instead of placing them
  — a 1 kHz image under a 7 kHz tone held at 8 kHz read −39.9 dB where a
  zero-order hold puts it at −0.22. All of it is 0 now, and the render matches
  `source[(((n·up)>>16)·down)>>16]` exactly. A rate that divides the buffer
  length was always right, which is why the parity gate never saw it.
  `reset_buffer` still starts the stream over. Upstream still restarts, so this
  is a named departure — `docs/upstream-diff.md`, report drafted (audiodsp#91).

- `audiospeed`: the 16.16 rate **rounds** now instead of truncating. Upstream
  casts, so a float landing a hair below its Q16 neighbour lost a whole LSB —
  `1/1.0000000000000004` came back as 65535/65536, and a `SpeedChanger` pair
  asked for "the hold rate = the running rate" was not an identity at 44.1 kHz
  (27666 codes of error on a full-scale tone; 48 and 22.05 kHz happened to land
  on 1.0 and looked fine). `Resampler`'s bound ratio rounds too: 48000/44100 is
  71332, not 71331. Upstream CircuitPython still truncates, so this is a named
  departure — `docs/upstream-diff.md`, report drafted (audiodsp#92).

- `audioroute.Splitter` lost the head of any block bigger than its
  8192-frame ring. `audiocore.get_buffer` takes no length, so a source hands
  back what it has — a `RawSample` over a table returns the whole table — and
  writing 9600 frames lapped every cursor including the one about to read:
  1408 frames gone, and a seam at 8192. It writes in ring-sized pieces now
  and keeps the remainder. Lapping a *laggard* tap is unchanged and still
  deliberate. `audioroute.RING_FRAMES` is exposed for callers who need the
  number (audiodsp#87).

- `audiomixer`: a mixer voice looping a sample too short to fill one packed
  32-bit word — a one-frame mono `RawSample` is two bytes — never returned
  from `get_buffer` on the native builds. `play(loop=True)` now raises
  `ValueError` instead, and the mix-down carries a backstop that stops such a
  voice rather than spinning on it. Refused rather than padded: padding a
  one-frame loop halves its loop rate, and would have to copy a buffer
  `RawSample` deliberately does not own. Upstream CircuitPython still spins
  here (audiodsp#85). `MixerVoice.loop` gains a property on the CPython target,
  which had only the `play(loop=)` argument.

- `audiomodal.Bank`: a bank of resonators, which is what a struck object
  is. N two-pole resonators fed one excitation, summed in float and
  quantised once, parameterised by 60 dB decay time rather than Q. It is
  a node rather than a chain of `audiobiquad.Biquad` because the sum has
  to happen before the quantiser: a six-mode 58 Hz kick built out of
  `Biquad` nodes measures a 4113 Hz spectral centroid against 73.8 Hz
  summed in float, and `audioroute.Splitter` stops at four taps anyway.
  Reaches CircuitPython through the additive path. Shared C in
  `src/shared/audiodsp_modal.c`.

- `audiomath.remix_s16`: interleaved native-endian s16 1↔2 channel convert
  (stereo frames to (L+R)/2, or a mono sample duplicated). Shared C in
  `src/shared/audiodsp_remix.c`, bound on the usermod and the CPython
  extension. Not a graph node — `audiomixer.Mixer` still requires sources
  that already match `channel_count`.

## v0.4.0 (2026-09-10)

Brings `synthio` and `audiomixer` up to CircuitPython 10.3.0, which moves
rendered audio: a pan control now works the other way round, and level changes
wait for a zero crossing. The comparison build is now made at the same version
and voice ceiling this port ships, which is what found those two changes and
retires the last ceiling deviation. See
[docs/correctness-standard.md](docs/correctness-standard.md).

### Breaking

- A released node raises `ValueError`, not `RuntimeError` on the CPython target.
  Same type and message as the native builds now. Code catching `RuntimeError`
  around a teardown path should be changed to `ValueError`. (#73)
- `synthio`, `audiomixer`: `panning > 0` attenuates the **left** channel.
  Upstream flipped `synthio.Note` to match `audiomixer.Mixer`; both were
  reversed here, so the direction of every pan is inverted. A patch or a
  composition that sets `panning` should have its sign flipped.
- `synthio`, `audiomixer`: a level, amplitude or pan change now waits for a zero
  crossing, so it cannot click. Delayed by at most one block.
- `synthio`: a voice at envelope level 0 renders nothing, as the native builds
  do. Previously it kept sounding at its previous loudness for up to a block.
  (#78)
- `synthio.Biquad`, and so `audiofilters.Filter`, runs CircuitPython's Q15
  arithmetic on all three targets. `audiobiquad` keeps the widened kernel. The
  deviation had been applied on one target only, 11 LSB apart by the eighth
  sample of an 800 Hz low-pass. (#77) — **use `audiobiquad` below 100 Hz**, see
  [which filter to reach for](docs/upstream-diff.md#which-filter-to-reach-for)
- `audiobiquad`: transposed direct form II. 7 of 56 f0/Q cells outside 0.05 dB
  becomes 1, at no measurable cost. (#64)

### Added

- Every module of ours reports `__version__` and `__revision__`, so a firmware
  can name the audiodsp it was built from. A published wheel reports `unknown`
  for the revision -- it is built from an sdist with no `.git`, and its
  `__version__` already names it exactly. (#55)
- `audiodelays.Flanger`, `audiodelays.GranularPitchShift`, `audiospeed.Resampler`
  and the `audiofilters` filter chain on MicroPython, so all three targets carry
  CircuitPython 10.3.0's nodes. (#74)
- `audiodelays.Echo.filter`, `audiofreeverb.Freeverb.pre_filter`/`post_filter`.
- `audiodynamics`: `gain_smooth_ms`, a one-pole on the computed gain (#61), and
  `feedback_gain_corrected`, so a feedback loop lands on its ratio (#62). Both
  default off.
- `audioroute.MidSide`, and `audiomath.SubOctave` as an analog octave divider.
- `deinit()` on the twelve node types that had none, plus the deinitialised guard
  on the one funnel every pull goes through. (#58, #59, #60, #63)

### Fixed

- `audiodynamics`: the ESP32-P4 and ESP32-S3 rendered the transient attack path
  differently. Fused multiply-add, forbidden in that kernel; the two boards now
  agree byte for byte. (#66)
- `audiodynamics`: `reset()` clears the key filters, so a reset node is a fresh
  one. (#56)
- `audioconvolve.Convolver.latency` reports 0 when nothing is loaded. (#44)
- `audioecho.FeedbackDelay` renders mono correctly when a source block is short.
- `audioroute.Splitter` can be released, and releasing it releases its taps.
- `audiodelays.Flanger`: the wet interpolation overflowed `int32` on full-scale
  material. Upstream's still does. (#76)
- `audioeffects.Phaser` and `audioeffects.LowPass` return to exact silence.
  `audiofilters.Phaser` still holds DC. (#23, #36)
- The comparison build was made at a different CircuitPython version and voice
  ceiling than this port ships, so nothing above the mix-down knee could agree
  with it. It is now built at 10.3.0 at our own ceiling, and the 14 → 64
  deviation is retired rather than documented. (#27, #31)
- `biquad_component_probe` was graded against its own stored digest, so it could
  not see two of our own targets disagreeing. `verify_dsp` now compares the
  three interpreters.
- Nothing held the MicroPython and CircuitPython bindings to the same surface;
  three changes drifted in one day. `tests/test_binding_parity.py` does. (#75)
- Stored digests were a reference of record, and a digest can be re-blessed.
  Replaced by numeric traits with planted faults for every own node. See
  [docs/correctness-standard.md](docs/correctness-standard.md).

### Documentation

- [docs/correctness-standard.md](docs/correctness-standard.md): what audiodsp is
  held to, in one page.
- [docs/upstream-diff.md](docs/upstream-diff.md) records what CircuitPython's
  Q15 biquad does below 100 Hz, where `b0` rounds to zero, and which filter to
  reach for.

## v0.3.0 (2026-09-09)

- Give the CPython target CircuitPython 10.3.0's new delay, speed and filter-chain nodes.
- Enable audiospeed on coverage, with the warning downgraded for its objects only
- Neither audiospeed nor audiofilewriter can be reached on unix coverage
- Compile audiospeed and audiofilewriter into the unix coverage build
- --dry-run now checks the anchors it claims it would insert after
- --status exits nonzero when the tree is not in the applied state
- apply_cp_patches: the mid/side kernel is listed in the CircuitPython variant Makefile too
- flake8: .deps on its own line
- parity: the mid/side probe runs on MicroPython too, and flake8 skips the vendored ulab
- build: every merged source block in micropython.mk opens its own SRC_USERMOD_C list
- build: the ladder's sources get their own SRC_USERMOD_C block again
- mpaudio_modules: the own-module roll call names all six, not four
- Effects integration: re-capture the DSP golden with the oracle
- Smoke audioshaper in the clean-build workflow, and name it in the porting plan
- Record audioshaper: what the palette could not do, and what the node measures
- apply_cp_patches.sh carries audioshaper into a CircuitPython tree
- porting-plan: the palette lacked a frequency divider, not just a stream multiply
- The hysteresis half-width is a coercivity, not a post-gain number
- Cover MidSide's surface where Dynamics' and Splitter's is covered
- Give audiomath an analog octave divider, so a sub-octave is not a pitch shift
- Reading a coefficient should not move an LFO along
- Record MidSide where the other four own nodes are recorded
- Give audioroute a mid/side matrix, so a drive can work on the middle of an image
- Write down what audiobiquad is for, and where the numbers came from
- A parity probe and a golden for audioshaper.Waveshaper
- Cite the Freeverb kernel by line, and say precisely where its all-passes sit
- audiobiquad reaches CircuitPython too, additively
- The tilt converts dB through expf, not powf
- audioshaper.Waveshaper: the curve arrives as data, and the shaping happens above the sample rate
- Record audioverb in upstream-diff, README and the module lists, and test it
- audiobiquad on MicroPython: the same two kernels, the same block reads
- Golden the ladder, and assert in numbers that the bytes are a ladder
- audioverb reaches CircuitPython too, through the additive path
- audioverb.Tank: a reverberation tank whose network comes from Python
- Give the palette a filter whose tail actually reaches zero
- audioladder on the other three targets: MicroPython, and the CP tree
- A transistor ladder, solved rather than delayed, on the CPython target
- audiodynamics: record the twenty-one options as a deviation, with the measurements
- audiodynamics: a parity probe for the twenty-one options, and its golden
- audiodynamics: the new options on all four targets, and an external key input
- audiodynamics: twenty-one additive options on the shared dynamics kernel
- Say what the loop shift costs in repeat time, in all three places it is documented
- Record the four FeedbackDelay options: what they were asked for, what they measure
- A parity probe and a golden for the four new FeedbackDelay options
- Four options on audioecho.FeedbackDelay, all off by default
- upstream-diff: the audible half of the ceiling raise is refused voices, not the knee
- upstream-diff: the voice ceiling is 64 where CircuitPython builds 14
- Re-pin the CircuitPython oracle to the bytes it has, with the provenance the relink never recorded
- Clean the single-precision narrowing, so the float CI cell can run at -Werror
- A fifth parity gate whose material crosses the mix-down knee
- build: micropython.cmake finds ulab in .deps/ or a sibling, so the standalone claim holds on CMake ports
- packaging: numpy is the [render] extra, so a bare install is honest about audiorender
- Move the attribution out of LICENSE so GitHub can detect MIT
- PR #11289: the reply is posted
- PR #11289: draft reply to relic-se, with the measurement behind it
- synthio: raise the voice ceiling from 14 to 64
- tests: assert the five voice-ceiling sites agree, and pin the oracle's bytes
- parity: re-capture the vst3 render reference against audiocomponents at the v0.2.0 core
- lib: delete audioinstruments and audioeffects -- they live in audiocomponents

- audiodynamics: twenty-one additive options and an external key input (#38)
- audioroute: MidSide, a zero-latency mid/side matrix, exact identity at width=1
- audioshaper: a new audiodsp-own module -- a table waveshaper, oversampled x2/x4/x8, with an off-by-default hysteresis option
- packaging: numpy is the `render` extra, so a bare install says honestly what audiorender needs

## v0.2.0 (2026-09-03)

- test-cpython: the matrix comment no longer names a validator that left with the components
- synthio: one polyphony ceiling, 14, on every build path
- docs: the instrument and effect libraries live in audiocomponents
- packaging: nothing here freezes or ships the component packages
- publish: audiodsp no longer publishes the component packages or MIP
- tests: component tests and the instruments gate go to audiocomponents
- ci: bump the actions group across 1 directory with 2 updates (#10)
- README: the standalone claim holds for Make ports; CMake ports still need a sibling ulab
- verify_effects: re-accept aarch64 under the byte-checksum format, from the CI report
- parity: the acceptance gate now sees byte order, not just a sum
- parity: the effects gate hashes bytes, not just their sum
- parity: the biquad gate now covers Note.filter, Q and A, and sees byte order
- audiomixer: a source that promises data and delivers none must not hang
- parity: retire the 40 instruments af837de changed on purpose
- parity: re-capture 19 cpython digests stranded by b420dac
- AGENTS.md: the stored parity digests stay (#26 reversed) and why
- AGENTS.md: two kinds of golden, two rules
- parity: verify_acceptance no longer discards the caller's PYTHONPATH
- docs: fix the four audit defects in the readability pass, and the aarch64 note
- parity scripts: drop hardcoded cmods paths
- apply_cp_patches.sh: drop the cmods-specific sibling fallback
- docs: reword cmods-workspace mentions to a generic term
- readme: document a standalone MicroPython build recipe
- readme: add Installation section to audiorender
- readmes: add Installation sections to audioeffects and audioinstruments
- readme: restructure for scannability, add direct audiodsp install line
- docs: note where the component docs will live
- spec: record why patch values are integers, and that it is settled
- instruments: log-map time and filter-frequency macros, and re-derive patch 0
- build: the excess voices are REFUSED, not stolen - fix both comments
- cpython: give a released note's channel back before its tail ends
- wheels: record what the ARM lane found, and the rule it settled
- verify_effects: per-architecture exact baselines, no tolerance anywhere
- verify_effects: report WHAT differs, not just that a hash moved
- wheels: add Linux aarch64 (CI-proven), keep musllinux skipped
- _support: asym wavetables crash on ulab -- np.abs does not exist there
- cpython: make envelope reassignment live, matching the oracle
- synthio: implement ring modulation on the CPython target
- upstream: synthio re-press fix submitted as circuitpython#11289
- PR: describe the test we actually ship, not the two-note bisection
- PR: cut the body to house style, 163 words to 75
- PR draft: record the independent mechanism check against upstream main
- check_attribution: drop an unused import that would have reddened CI
- Attribution: catch the 12 the first sweep missed, and guard it in CI
- Prepare upstream PR for synthio note re-press dropping at envelope level 0
- upstream-diff: we filed five and four are merged, not 'none has been filed'
- Restore upstream copyright attribution to every ported file
- synthio: a re-pressed finished note is a new hit, not a swell
- synthio: oracle-exact press semantics on CPython; Note.filter cascades
- ci: let Dependabot watch this repo's GitHub Actions
- upstream ledger: band-edges reframed and posted on #11269; PR waits on maintainer appetite
- upstream ledger: all four fix PRs merged upstream (#11275-#11278)
- upstream ledger: four fix PRs filed (adafruit/circuitpython #11275-#11278); band-edges awaits its design framing

## v0.1.1 (2026-08-31)

- release chain: publishing-v7 -> publishing-v8

## v0.1.0 (2026-08-31)

- Prepare upstream PRs for dds-oscillator-off-by-one, distortion-soft-clip-union, biquad-reset
- docs: prepared upstream PR for peaking-eq-sign (#11265) -- patch and paste-ready body
- docs: the two-layer sound guarantee -- the CircuitPython-parity core is the floor, the components evolve
- docs: the sound-stability contract on all three front pages
- release chain: pin publishing-v7, expect 21 wheels (macOS arm64 joins)
- docs: racks are delivered — shipped-status recordings and the 46-class count everywhere
- audioeffects: effect racks — Rack mechanism plus ShimmerHall and AirSpace, ported from micropython-vst3
- setup.py: -ffp-contract=off on macOS so arm64 wheels match the parity oracle
- CI: turn on the macOS lane — test matrix, wheel-build proof, arm64 config
- CI: add a single-precision cell to the clean build, complete the smoke imports
- patches: give the Adafruit_MP3 patch its provenance header and fix the dead path
- audioinstruments README: match the documented API to the implemented one
- docs: correct stale claims -- publishing pin, wheel exclusions, Android, effect count, parity locality
- README: fix the quickstart install and the wheel-contents claim
- docs: record the specified-but-unshipped component surface honestly
- CI: run every tests/test_*.py, not just test_cpython_*
- Fix MultiTapDelay tap_levels type mismatch on MCU float builds

## v0.0.5 (2026-08-29)

- Adopt publishing-v6 (MIP second-publication race fix)
- clean-build: USER_C_MODULES is the parent directory of the module
- Standalone builds: pinned deps, owned patch queue, clean-build CI
- Declare the CircuitPython oracle pin in a checked-in file
