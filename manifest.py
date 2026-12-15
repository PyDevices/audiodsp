# SPDX-FileCopyrightText: 2026 Brad Barnett
#
# SPDX-License-Identifier: MIT

"""Freeze the component API alongside the native audio modules.

The desktop renderer needs NumPy. Instruments and effects ship separately.
"""

import os

# CircuitPython builds register native modules through USER_C_MODULES and
# skip manifests with a direct c_module call. Only MicroPython needs this
# registration, while both interpreters need the Python package.
if os.environ.get("OMNIPYTHON_INTERPRETER") != "circuitpython":
    register_native = c_module
    register_native(".")

package("audiocomponent", base_path="lib", files=["__init__.py"], opt=3)
