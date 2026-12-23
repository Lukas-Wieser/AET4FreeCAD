# SPDX-License-Identifier: MIT
"""Startprüfung: lädt das Add-on so, wie FreeCAD es beim Programmstart tut.

Aufruf (Add-on im Mod-Ordner von FreeCAD, auch per Verknüpfung):

    AET_STARTUP_OUT=startup.log freecadcmd tests/test_startup.py

FreeCAD importiert das Paket freecad.aet und danach freecad.aet.init_gui. Die anderen
Tests importieren die Module direkt und würden einen Fehler dort nicht bemerken.
Die Ergebnisse stehen in der Datei aus AET_STARTUP_OUT, weil FreeCAD nach
showMainWindow() die Standardausgabe nicht mehr zuverlässig weitergibt.
Mit AET_EXPECT_FASTENERS=1 wird zusätzlich AET_Garnitur erwartet.
"""

import os
import sys

import FreeCAD as App

OUT = os.environ.get("AET_STARTUP_OUT", "startup.log")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = []
open(OUT, "w").close()


def log(msg):
    with open(OUT, "a", encoding="utf-8") as f:
        f.write(msg + "\n")
    print(msg)


def check(name, cond, info=""):
    log("{:7} {} {}".format("OK" if cond else "FEHLER", name, info))
    if not cond:
        fails.append(name)


try:
    mods = [m for m in App.__ModCache__ if m.kind == "Dir" and os.path.realpath(str(m.path)) == os.path.realpath(HERE)]
    check("Add-on im Mod-Ordner gefunden", len(mods) == 1, str(len(App.__ModCache__)) + " Mods")
    ext = [m for m in App.__ModCache__ if m.name == "freecad.aet"]
    check("freecad.aet geladen", len(ext) == 1 and ext[0].state.name == "Loaded", str([m.state.name for m in ext]))

    import FreeCADGui as Gui

    Gui.showMainWindow()  # fuehrt FreeCADGuiInit.py und damit freecad.aet.init_gui aus

    expected = ["AET_NcExport", "AET_NcNumber", "AET_Drawings", "AET_DofJoint", "AET_ShowDof", "AET_PatternRect",
                "AET_PatternRadial", "AET_Mirror", "AET_SelectWholeParts"]
    if os.environ.get("AET_EXPECT_FASTENERS") == "1":
        expected.append("AET_Garnitur")
    cmds = Gui.listCommands()
    for c in expected:
        check("Befehl " + c, c in cmds)

    # Verknuepfung erkennen (Mod-Ordner enthaelt Link auf HERE?)
    from freecad.aet import AetLazy

    mod_links = []
    for d in AetLazy._modDirs():
        for n in os.listdir(d):
            p = os.path.join(d, n)
            if os.path.realpath(p) == os.path.realpath(HERE) and os.path.abspath(p) != os.path.realpath(p):
                mod_links.append(p)
    check("isLinked() passt zum Mod-Ordner", AetLazy.isLinked() == bool(mod_links), str(mod_links))

    # Fehlgeschlagener Ladeschritt wird wiederholt, ein erledigter nicht
    calls = []

    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("Test: erster Versuch scheitert absichtlich")

    res = [AetLazy._step("test", flaky, "Test") for _i in range(3)]
    check("Ladefehler wird wiederholt", res == [False, True, True] and len(calls) == 2, str(res))
except Exception:
    import traceback

    check("Start ohne Ausnahme", False, traceback.format_exc())

log("{} Fehler".format(len(fails)))
sys.stdout.flush()
os._exit(1 if fails else 0)
