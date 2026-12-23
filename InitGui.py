# SPDX-License-Identifier: MIT
# Advanced Engineering Tools: haengt die Befehle in die Werkzeugleisten, das Menue und den
# Aufgaben-Dialog des Assembly-Arbeitsbereichs.
#
# Hinweis: FreeCAD fuehrt diese Datei mit getrennten globalen/lokalen
# Namensraeumen aus. Funktionen hier sehen daher keine Namen, die hier oben
# definiert werden. Alles Noetige steckt deshalb in importierten Modulen.

import os
import sys

import FreeCAD

# Module liegen in aet/ (normalerweise schon von Init.py in sys.path eingetragen)
for _p in list(sys.path):
    _d = os.path.join(_p, "aet")
    if os.path.isfile(os.path.join(_d, "AetLazy.py")):
        if _d not in sys.path:
            sys.path.insert(0, _d)
        break

# Beim Start nur leichte Befehle und Ausloeser einhaengen; die schweren Module
# werden erst beim ersten Befehl, beim Aktivieren des Assembly-Arbeitsbereichs
# oder beim Oeffnen eines Dokuments mit Objekten des Add-ons geladen (AetLazy).
try:
    import AetLazy

    AetLazy.install()
except Exception as _e:
    FreeCAD.Console.PrintError("Advanced Engineering Tools: {}\n".format(_e))

try:
    import DofSetup

    DofSetup.registerManipulator()
except Exception as _e:
    FreeCAD.Console.PrintError("Advanced Engineering Tools (Werkzeugleiste): {}\n".format(_e))

try:
    import AetPrefs

    AetPrefs.register()
except Exception as _e:
    FreeCAD.Console.PrintError("Advanced Engineering Tools (Einstellungen): {}\n".format(_e))

# Nach einer Aktualisierung des Add-ons (Addon Manager, git pull) einen Neustart anbieten.
try:
    import AetUpdate

    AetUpdate.install()
except Exception as _e:
    FreeCAD.Console.PrintWarning("Advanced Engineering Tools (Aktualisierung): {}\n".format(_e))
