# SPDX-License-Identifier: MIT
"""Start mit GUI: haengt die Befehle in die Werkzeugleisten, das Menue und den
Aufgaben-Dialog des Assembly-Arbeitsbereichs.

Beim Start nur leichte Befehle und Ausloeser einhaengen; die schweren Module werden
erst beim ersten Befehl, beim Aktivieren des Assembly-Arbeitsbereichs oder beim
Oeffnen eines Dokuments mit Objekten des Add-ons geladen (AetLazy).
"""

import FreeCAD as App

try:
    from . import AetLazy

    AetLazy.install()
except Exception as e:
    App.Console.PrintError("Advanced Engineering Tools: {}\n".format(e))

try:
    from . import DofSetup

    DofSetup.registerManipulator()
except Exception as e:
    App.Console.PrintError("Advanced Engineering Tools (Werkzeugleiste): {}\n".format(e))

try:
    from . import AetPrefs

    AetPrefs.register()
except Exception as e:
    App.Console.PrintError("Advanced Engineering Tools (Einstellungen): {}\n".format(e))

# Nach einer Aktualisierung des Add-ons (Addon Manager, git pull) einen Neustart anbieten.
try:
    from . import AetUpdate

    AetUpdate.install()
except Exception as e:
    App.Console.PrintWarning("Advanced Engineering Tools (Aktualisierung): {}\n".format(e))
