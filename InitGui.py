# SPDX-License-Identifier: MIT
# AET4FreeCAD: haengt die Befehle in die Werkzeugleisten, das Menue und den
# Aufgaben-Dialog des Assembly-Arbeitsbereichs.
#
# Hinweis: FreeCAD fuehrt diese Datei mit getrennten globalen/lokalen
# Namensraeumen aus. Funktionen hier sehen daher keine Namen, die hier oben
# definiert werden. Alles Noetige steckt deshalb in importierten Modulen.

import FreeCAD

for _what, _fn in (
    ("Befehle", "registerCommands"),
    ("Werkzeugleiste", "registerManipulator"),
    ("Aufgaben-Dialog", "registerTaskDialog"),
):
    # Jeder Schritt einzeln: ein Fehler darf die anderen nicht verhindern.
    try:
        import DofSetup

        getattr(DofSetup, _fn)()
    except Exception as _e:
        FreeCAD.Console.PrintError("AET4FreeCAD ({}): {}\n".format(_what, _e))

# View-Provider-Module vorab laden (siehe Init.py: sonst blockiert FreeCAD den
# Import beim Oeffnen eines Dokuments, wenn das Add-on per Verknuepfung eingebunden ist).
for _m in ("DofCore", "DofPattern", "DofGui", "DofPatternGui", "FstGarniturGui"):
    try:
        __import__(_m)
    except Exception as _e:
        FreeCAD.Console.PrintWarning("AET4FreeCAD: {} nicht geladen: {}\n".format(_m, _e))

# Garnitur-Reste aufraeumen (nach Loeschen und beim Oeffnen), unabhaengig von Fasteners.
try:
    import FstGarniturGui

    FstGarniturGui.registerCleanup()
except Exception as _e:
    FreeCAD.Console.PrintWarning("AET4FreeCAD (Garnitur aufräumen): {}\n".format(_e))

# Rubrik "Cost" im Dialog Masseeigenschaften (Std_MassProperties), in allen Arbeitsbereichen.
try:
    import MassCost

    MassCost.install()
except Exception as _e:
    FreeCAD.Console.PrintError("AET4FreeCAD (Kosten): {}\n".format(_e))

# Nach einer Aktualisierung des Add-ons (Addon Manager, git pull) einen Neustart anbieten.
try:
    import AetUpdate

    AetUpdate.install()
except Exception as _e:
    FreeCAD.Console.PrintWarning("AET4FreeCAD (Aktualisierung): {}\n".format(_e))
