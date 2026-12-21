# SPDX-License-Identifier: MIT
# AET4FreeCAD: haengt die Befehle in die Werkzeugleisten, das Menue und den
# Aufgaben-Dialog des Assembly-Arbeitsbereichs.
#
# Hinweis: FreeCAD fuehrt diese Datei mit getrennten globalen/lokalen
# Namensraeumen aus. Funktionen hier sehen daher keine Namen, die hier oben
# definiert werden. Alles Noetige steckt deshalb in importierten Modulen.

import FreeCAD

# Beim Start nur leichte Befehle und Ausloeser einhaengen; die schweren Module
# werden erst beim ersten Befehl, beim Aktivieren des Assembly-Arbeitsbereichs
# oder beim Oeffnen eines Dokuments mit Objekten des Add-ons geladen (AetLazy).
try:
    import AetLazy

    AetLazy.install()
except Exception as _e:
    FreeCAD.Console.PrintError("AET4FreeCAD: {}\n".format(_e))

try:
    import DofSetup

    DofSetup.registerManipulator()
except Exception as _e:
    FreeCAD.Console.PrintError("AET4FreeCAD (Werkzeugleiste): {}\n".format(_e))

# Nach einer Aktualisierung des Add-ons (Addon Manager, git pull) einen Neustart anbieten.
try:
    import AetUpdate

    AetUpdate.install()
except Exception as _e:
    FreeCAD.Console.PrintWarning("AET4FreeCAD (Aktualisierung): {}\n".format(_e))
