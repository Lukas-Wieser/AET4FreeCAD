# SPDX-License-Identifier: MIT
"""Einhaken in die Fasteners Workbench, ohne deren Dateien zu aendern.

Ein Import-Hook wartet, bis das Fasteners-Modul ``FastenersCmd`` ausgefuehrt
wurde (beim Aktivieren der Workbench oder beim Oeffnen eines Dokuments mit
Verbindungsmitteln), und ruft dann die Registrierfunktionen auf:

- FstRivets.register:  Nieten als zusaetzliche Fasteners-Typen
- AetLazy.registerInFasteners: Befehl "Garnitur" (nur mit GUI)

Die Fasteners-Werkzeugleisten werden erst nach diesem Import aufgebaut, daher
erscheinen die Befehle dort ganz normal.
"""

import importlib.abc
import importlib.machinery
import sys
import traceback

TARGET = "FastenersCmd"


def _registrars():
    from . import FstRivets

    regs = [FstRivets.register]
    try:
        import FreeCAD

        if FreeCAD.GuiUp:
            from . import AetLazy

            regs.append(AetLazy.registerInFasteners)
    except Exception:
        _error("Garnitur-Befehl")
    return regs


def _error(what):
    msg = "Advanced Engineering Tools ({}): {}\n".format(what, traceback.format_exc())
    try:
        import FreeCAD

        FreeCAD.Console.PrintError(msg)
    except Exception:
        sys.stderr.write(msg)


def inject(fc):
    if getattr(fc, "_aet_injected", False):
        return
    fc._aet_injected = True
    for reg in _registrars():
        try:
            reg(fc)
        except Exception:
            _error(getattr(reg, "__module__", "Fasteners"))


class _Loader(importlib.abc.Loader):
    def __init__(self, inner):
        self._inner = inner

    def create_module(self, spec):
        return self._inner.create_module(spec)

    def exec_module(self, module):
        self._inner.exec_module(module)
        inject(module)

    def __getattr__(self, name):
        return getattr(self._inner, name)


class _Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname != TARGET:
            return None
        spec = importlib.machinery.PathFinder.find_spec(fullname, path)
        if spec is None or spec.loader is None:
            return None
        spec.loader = _Loader(spec.loader)
        return spec


def install():
    if TARGET in sys.modules:
        inject(sys.modules[TARGET])
        return
    if not any(type(f).__name__ == "_Finder" and type(f).__module__ == __name__ for f in sys.meta_path):
        sys.meta_path.insert(0, _Finder())


def fastenersAvailable():
    return importlib.machinery.PathFinder.find_spec(TARGET) is not None
