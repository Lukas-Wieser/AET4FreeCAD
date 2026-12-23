# SPDX-License-Identifier: MIT
"""Advanced Engineering Tools.

FreeCAD importiert dieses Paket beim Start (auch ohne GUI) und danach, mit GUI,
``freecad.aet.init_gui``. Hier werden nur Nieten und Garnituren in die Fasteners
Workbench eingehaengt, damit Dokumente mit diesen Objekten auch beim Oeffnen ohne
aktivierte Workbench funktionieren.

Gespeicherte Dokumente enthalten die Modulnamen (z. B. ``freecad.aet.DofCore``).
Dateien aus Versionen bis 0.8.2 nennen noch ``DofCore`` usw. und werden mit
``tools/migrate_document.py`` umgestellt.
"""

import importlib

import FreeCAD as App


def _start():
    try:
        from . import FstHook

        FstHook.install()
    except Exception as e:
        App.Console.PrintError("Advanced Engineering Tools (Fasteners): {}\n".format(e))

    # Module mit Objekt-Proxies nur laden, wenn das Add-on per Verknuepfung
    # (Junction/Symlink) eingebunden ist. FreeCAD laesst beim Oeffnen eines Dokuments
    # nur Module aus dem Mod-Ordner nachladen; liegt das Add-on per Verknuepfung
    # woanders, kann der Import sonst blockiert werden ("blocked import of module ...
    # during document restore"). Sonst importiert FreeCAD sie beim Oeffnen selbst.
    # DofCore/DofPattern importieren Assembly-Module (JointObject, UtilsAssembly), die
    # beim Import pruefen, ob die GUI laeuft. Mit GUI deshalb erst in AetLazy laden,
    # sonst fehlt diesen Modulen dauerhaft "Gui".
    try:
        from . import AetLazy

        linked = AetLazy.isLinked()
    except Exception as e:
        App.Console.PrintWarning("Advanced Engineering Tools: Verknuepfung nicht pruefbar: {}\n".format(e))
        linked = False
    if not linked:
        return
    mods = ["FstGarnitur", "FstHole"]
    if App.ConfigGet("RunMode") != "Gui":
        mods = ["DofCore", "DofPattern"] + mods
    for m in mods:
        try:
            importlib.import_module("." + m, __name__)
        except Exception as e:
            App.Console.PrintWarning("Advanced Engineering Tools: {} nicht geladen: {}\n".format(m, e))


_start()
