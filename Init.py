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

# Module mit Objekt-Proxies immer beim Start laden. FreeCAD blockiert beim Oeffnen
# eines Dokuments den Import von Modulen, die es nicht als Teil eines Add-ons
# erkennt ("blocked import of module ... during document restore"), z. B. bei
# Verknuepfung (Junction/Symlink) oder abweichendem Installationsort. Bereits
# importierte Module sind davon nicht betroffen.
# DofCore/DofPattern importieren Assembly-Module (JointObject, UtilsAssembly), die
# beim Import pruefen, ob die GUI laeuft. Mit GUI deshalb erst in AetLazy laden,
# sonst fehlt diesen Modulen dauerhaft "Gui".
import FreeCAD as _App

_mods = ["FstGarnitur", "FstHole", "FstSimple"]
if _App.ConfigGet("RunMode") != "Gui":
    _mods = ["DofCore", "DofPattern"] + _mods
for _m in _mods:
    try:
        __import__(_m)
    except Exception as _e:
        _App.Console.PrintWarning("AET4FreeCAD: {} nicht geladen: {}\n".format(_m, _e))
