# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""audiodsp's manifest: it names the C module and freezes no Python.

A build includes this file from its own manifest (see the README), so
anything unconditional here would land in every firmware that includes it.
There is no Python to freeze:

- The native modules (``audiocore``, ``synthio``, ``audiodynamics``,
  ``audioroute``, ``audiomath``, ``audioecho``, ``audioshaper``,
  ``audioladder``, ``audioconvolve``, ``audiobiquad``, ``audioverb``,
  ``audiomodal``, ``audiosampler`` and the rest) are compiled into the firmware by
  ``micropython.mk`` /
  ``micropython.cmake`` (for CircuitPython, ``micropython.mk`` hands over to
  ``circuitpython.mk``).
  A manifest never sees them.
- ``lib/audiorender`` renders a whole composition offline with numpy and holds
  the finished song in memory, which is a desktop's job, not a board's. It
  ships in the wheel and stops there.
- The instrument and effect libraries (``audioinstruments``,
  ``audioeffects``) no longer live in this repository. They are developed
  and published from https://github.com/PyDevices/audioinstruments and
  https://github.com/PyDevices/audioeffects and reach boards by MIP from there. The opt-in ``AUDIODSP_FREEZE_LIBS`` switch that
  used to freeze this repository's copies went with them; a frozen copy
  would shadow the mip-installed one, and what is running would stop being
  what was published - the trap ``omnipython``'s own manifest refuses to walk
  into.
"""

# MicroPython 1.29: the manifest names its own C module with c_module(). It
# names no ulab: nothing in audiodsp uses it, and a build that wants ulab
# names it as a module of its own, so it is compiled once, from one place.
c_module(".")  # this directory holds the micropython.cmake / micropython.mk for the C half
