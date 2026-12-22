# SPDX-License-Identifier: MIT
"""Verzoegertes Laden: beim Start nur leichte Befehle und Ausloeser einhaengen.

Die schweren Module (DofGui, DofPatternGui, NcExportGui, FstGarniturGui,
Assembly-Importe, Beobachter, Nacharbeiten) werden erst geladen, wenn

- ein Befehl des Add-ons ausgefuehrt wird,
- der Assembly-Arbeitsbereich aktiviert wird,
- ein Aufgaben-Dialog offen ist (Rubrik "Cost" im Masse-Dialog).

Die Module mit Objekt-Proxies (DofCore, DofPattern, DofGui, DofPatternGui,
FstGarniturGui) werden dagegen immer beim Start importiert (ensure()):
FreeCAD laedt sie beim Oeffnen eines Dokuments nicht in jedem Fall selbst nach.
"""

import os

import FreeCAD as App

from AetI18n import tr

HERE = os.path.dirname(os.path.abspath(__file__))
ICONS = os.path.join(HERE, "icons")

_ready = False


def icon(name):
    return os.path.join(ICONS, name)


def isLinked():
    """True, wenn das Add-on ueber eine Verknuepfung eingebunden ist."""
    try:
        return os.path.normcase(os.path.realpath(HERE)) != os.path.normcase(os.path.abspath(HERE))
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Schwere Teile (einmalig)
# ---------------------------------------------------------------------------


def ensure():
    """Laedt Beobachter, Nacharbeiten und Oberflaeche des Add-ons (einmalig)."""
    global _ready
    if _ready:
        return
    _ready = True
    import DofSetup

    try:
        DofSetup.registerTaskDialog()
    except Exception as e:
        App.Console.PrintError("AET4FreeCAD (Aufgaben-Dialog): {}\n".format(e))
    # View-Provider-Module laden (sonst blockiert FreeCAD den Import beim Oeffnen
    # eines Dokuments, wenn das Add-on per Verknuepfung eingebunden ist).
    for m in ("DofCore", "DofPattern", "DofGui", "DofPatternGui", "FstGarniturGui"):
        try:
            __import__(m)
        except Exception as e:
            App.Console.PrintWarning("AET4FreeCAD: {} nicht geladen: {}\n".format(m, e))
    try:
        import FstGarniturGui

        FstGarniturGui.registerCleanup()
    except Exception as e:
        App.Console.PrintWarning("AET4FreeCAD (Garnitur aufräumen): {}\n".format(e))


def eager():
    """Frueheres Verhalten: alles beim Start laden."""
    ensure()
    installCost()


_costDone = False


def installCost():
    global _costDone
    if _costDone:
        return
    _costDone = True
    try:
        import MassCost

        MassCost.install()
    except Exception as e:
        App.Console.PrintError("AET4FreeCAD (Kosten): {}\n".format(e))


# ---------------------------------------------------------------------------
# Befehle: statische Beschreibung, Umsetzung wird erst beim Ausfuehren geladen
# ---------------------------------------------------------------------------


class LazyCommand:
    def __init__(self, pixmap, text, tip, factory, checkable=None, active="assembly"):
        self.pixmap, self.text, self.tip = pixmap, text, tip
        self.factory = factory
        self.checkable = checkable
        self.active = active
        self._real = None

    def GetResources(self):
        res = {"Pixmap": icon(self.pixmap), "MenuText": self.text, "ToolTip": self.tip}
        if self.checkable is not None:
            res["Checkable"] = self.checkable
        return res

    def real(self):
        if self._real is None:
            ensure()
            self._real = self.factory()
        return self._real

    def IsActive(self):
        if self._real is not None:
            return self._real.IsActive()
        # Vor dem ersten Ausfuehren ohne die schweren Module des Add-ons pruefen
        import FreeCADGui as Gui

        if self.active == "assembly":
            import UtilsAssembly

            return UtilsAssembly.activeAssembly() is not None and not Gui.Control.activeDialog()
        if self.active == "assembly-any":
            import UtilsAssembly

            return UtilsAssembly.activeAssembly() is not None
        if self.active == "selection":
            return App.ActiveDocument is not None and bool(Gui.Selection.getSelection())
        return App.ActiveDocument is not None and not Gui.Control.activeDialog()

    def Activated(self, *args):
        return self.real().Activated(*args)


def _dof(name):
    def make():
        import DofGui

        return getattr(DofGui, name)()

    return make


def _pattern(ptype):
    def make():
        import DofPatternGui

        return DofPatternGui.patternCommand(ptype)

    return make


def _nc():
    import NcExportGui

    return NcExportGui.CommandNcExport()


def _garnitur():
    import FstGarniturGui

    return FstGarniturGui.CommandGarnitur()


def _add(name, cmd):
    import FreeCADGui as Gui

    if name not in Gui.listCommands():
        Gui.addCommand(name, cmd)


def registerCommands():
    """Befehle als leichte Huellen anmelden (Texte wie in den schweren Modulen)."""
    _add(
        "DofJoint_Create",
        LazyCommand(
            "DofJoint.svg",
            tr("DoF-Bindung"),
            tr("Zwei Elemente aus zwei Bauteilen binden und die Freiheitsgrade "
               "einzeln sperren (Flächen, Kanten, Ecken, Ursprungsebenen, "
               "Ursprungspunkte, Koordinatensysteme)."),
            _dof("CommandCreateDofJoint"),
        ),
    )
    _add(
        "DofJoint_ShowDof",
        LazyCommand(
            "ShowDof.svg",
            tr("Freiheitsgrade anzeigen"),
            tr("Ein/Aus: zeigt die verbleibenden Freiheitsgrade der ausgewählten "
               "Bauteile an (blau = Verschiebung, orange = Drehung)."),
            _dof("CommandShowDof"),
            checkable=False,
            active="assembly-any",
        ),
    )
    for name, ptype, pix, text, tip in (
        (
            "DofJoint_PatternRect",
            "Rechteck",
            "PatternRect.svg",
            tr("Rechteck-Anordnung"),
            tr("Ein oder mehrere Bauteile in einer oder zwei Richtungen vervielfältigen (einzelne, gebundene Kopien)."),
        ),
        (
            "DofJoint_PatternRadial",
            "Radial",
            "PatternRadial.svg",
            tr("Radial-Anordnung"),
            tr("Ein oder mehrere Bauteile um eine Achse vervielfältigen (einzelne, gebundene Kopien)."),
        ),
        (
            "DofJoint_Mirror",
            "Spiegeln",
            "Mirror.svg",
            tr("Spiegeln"),
            tr("Ein oder mehrere Bauteile an einer Ebene spiegeln (eigene, gebundene Bauteile)."),
        ),
    ):
        _add(name, LazyCommand(pix, text, tip, _pattern(ptype)))
    registerNcExport()
    try:
        import FstHook

        if FstHook.fastenersAvailable():
            registerGarnitur()
    except Exception as e:
        App.Console.PrintWarning("AET4FreeCAD (Garnitur): {}\n".format(e))


def registerNcExport():
    try:
        _add(
            "AET_NcExport",
            LazyCommand(
                "NcExport.svg",
                tr("DSTV-NC-Export"),
                tr("Ausgewählte ebene Bleche als DSTV-NC-Datei (.nc1) speichern: Außen- und "
                   "Innenkonturen, Bohrungen, Werkstoff und Stückzahl."),
                _nc,
                active="selection",
            ),
        )
    except Exception as e:
        App.Console.PrintWarning("AET4FreeCAD (DSTV-NC-Export): {}\n".format(e))


def registerGarnitur():
    _add(
        "AET_Garnitur",
        LazyCommand(
            "Garnitur.svg",
            tr("Garnitur einfügen"),
            tr("Schraubengarnitur auf einer Fläche: Schraube, Scheiben, Mutter(n).\n"
               "Länge und Bohrungen werden automatisch ermittelt.\n"
               "Auswahl: ebene Fläche, optional eine Ecke (Startpunkt) und eine Kante (Richtung)."),
            _garnitur,
            active="document",
        ),
    )


def registerInFasteners(fc):
    """Von FstHook aufgerufen: Befehl in die Fasteners-Werkzeugleiste 'FS Commands'."""
    registerGarnitur()
    import FastenerBase

    FastenerBase.FSCommands.append("AET_Garnitur", "command")


# ---------------------------------------------------------------------------
# Ausloeser
# ---------------------------------------------------------------------------


def _costTick():
    import FreeCADGui as Gui

    try:
        if Gui.Control.activeDialog():
            _costTimer.stop()
            installCost()
    except Exception as e:
        App.Console.PrintLog("AET4FreeCAD (Cost): {}\n".format(e))


_costTimer = None


def install():
    """Leichte Ausloeser anmelden (aus InitGui.py, nur mit GUI)."""
    global _costTimer
    import FreeCADGui as Gui
    from PySide import QtCore

    registerCommands()
    # Module mit Objekt-Proxies muessen vor dem Oeffnen eines Dokuments importiert
    # sein: FreeCAD blockiert sonst den Import waehrend des Wiederherstellens
    # ("blocked import of module ... during document restore"), sobald der
    # Installationsort nicht als Add-on erkannt wird. Ein Ausloeser beim Oeffnen
    # kommt dafuer zu spaet.
    ensure()
    # Rubrik "Cost" im Masse-Dialog: MassCost erst laden, wenn ein Aufgaben-Dialog offen ist
    _costTimer = QtCore.QTimer(Gui.getMainWindow())
    _costTimer.setInterval(500)
    _costTimer.timeout.connect(_costTick)
    _costTimer.start()
