# SPDX-License-Identifier: MIT
# Advanced Engineering Tools: laeuft auch ohne GUI. Haengt Nieten und Garnituren in die
# Fasteners Workbench ein, damit Dokumente mit diesen Objekten auch beim
# Oeffnen ohne aktivierte Workbench funktionieren.

try:
    import FstHook

    FstHook.install()
except Exception as _e:
    import FreeCAD

    FreeCAD.Console.PrintError("Advanced Engineering Tools (Fasteners): {}\n".format(_e))

# Module mit Objekt-Proxies nur laden, wenn das Add-on per Verknuepfung
# (Junction/Symlink) eingebunden ist. FreeCAD laesst beim Oeffnen eines Dokuments
# nur Module aus dem Mod-Ordner nachladen; liegt das Add-on per Verknuepfung
# woanders, wird der Import sonst blockiert ("blocked import of module ... during
# document restore"). Sonst importiert FreeCAD sie beim Oeffnen selbst.
# DofCore/DofPattern importieren Assembly-Module (JointObject, UtilsAssembly), die
# beim Import pruefen, ob die GUI laeuft. Mit GUI deshalb erst in AetLazy laden,
# sonst fehlt diesen Modulen dauerhaft "Gui".
# Hinweis: FreeCAD fuehrt Init.py per exec() aus; "__file__" ist dort nicht definiert.
# Der Pfad-Vergleich steckt deshalb in AetLazy (ein normal importiertes Modul).
try:
    import AetLazy as _Lazy

    _linked = _Lazy.isLinked()
except Exception as _e:
    import FreeCAD as _App0

    _App0.Console.PrintWarning("Advanced Engineering Tools: Verknuepfung nicht pruefbar: {}\n".format(_e))
    _linked = False

import FreeCAD as _App

if _linked:
    _mods = ["FstGarnitur", "FstHole"]
    if _App.ConfigGet("RunMode") != "Gui":
        _mods = ["DofCore", "DofPattern"] + _mods
    for _m in _mods:
        try:
            __import__(_m)
        except Exception as _e:
            _App.Console.PrintWarning("Advanced Engineering Tools: {} nicht geladen: {}\n".format(_m, _e))
