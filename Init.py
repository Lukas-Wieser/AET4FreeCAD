# SPDX-License-Identifier: MIT
# AET4FreeCAD: laeuft auch ohne GUI. Haengt Nieten und Garnituren in die
# Fasteners Workbench ein, damit Dokumente mit diesen Objekten auch beim
# Oeffnen ohne aktivierte Workbench funktionieren.

try:
    import FstHook

    FstHook.install()
except Exception as _e:
    import FreeCAD

    FreeCAD.Console.PrintError("AET4FreeCAD (Fasteners): {}\n".format(_e))

# Module mit Objekt-Proxies schon beim Start laden. FreeCAD laesst beim Oeffnen
# eines Dokuments nur Module aus dem Mod-Ordner nachladen; liegt das Add-on per
# Verknuepfung (Junction/Symlink) woanders, wird der Import sonst blockiert
# ("blocked import of module ... during document restore").
# DofCore/DofPattern importieren Assembly-Module (JointObject, UtilsAssembly), die
# beim Import pruefen, ob die GUI laeuft. Mit GUI deshalb erst in InitGui.py laden,
# sonst fehlt diesen Modulen dauerhaft "Gui".
import FreeCAD as _App

_mods = ["FstGarnitur", "FstHole"]
if _App.ConfigGet("RunMode") != "Gui":
    _mods = ["DofCore", "DofPattern"] + _mods
for _m in _mods:
    try:
        __import__(_m)
    except Exception as _e:
        import FreeCAD

        FreeCAD.Console.PrintWarning("AET4FreeCAD: {} nicht geladen: {}\n".format(_m, _e))
