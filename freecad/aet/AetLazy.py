# SPDX-License-Identifier: MIT
"""Verzoegertes Laden: beim Start nur leichte Befehle und Ausloeser einhaengen.

Die schweren Module (DofGui, DofPatternGui, NcExportGui, FstGarniturGui,
Assembly-Importe, Beobachter, Nacharbeiten) werden erst geladen, wenn

- ein Befehl des Add-ons ausgefuehrt wird,
- der Assembly-Arbeitsbereich aktiviert wird,
- ein Dokument mit Objekten des Add-ons geoeffnet wird oder
- der Masse-Dialog geoeffnet wird (Rubrik "Cost").

Liegt das Add-on per Verknuepfung (Junction/Symlink) im Mod-Ordner, laedt
FreeCAD beim Oeffnen eines Dokuments keine Module nachtraeglich (siehe
__init__.py). Dann wird wie frueher alles sofort geladen (eager()).
"""

import importlib
import os

import FreeCAD as App

from . import AetLabel

from .AetI18n import ROOT, tr, trf

ICONS = os.path.join(ROOT, "icons")

# Module mit Objekt-Proxies: ein Dokument mit solchen Objekten loest ensure() aus
PROXY_MODULES = tuple(__package__ + "." + m for m in ("DofCore", "DofPattern", "FstGarnitur", "FstHole"))

_ready = False  # alles geladen
_loading = False
_done = set()  # erledigte Ladeschritte
_failed = {}  # Ladeschritt -> zuletzt gemeldeter Fehler
_triggers = []


def icon(name):
    return os.path.join(ICONS, name)


def _modDirs():
    dirs = []
    for getter in (lambda: App.getUserAppDataDir(), lambda: App.getResourceDir(), lambda: App.getHomePath()):
        try:
            d = os.path.join(getter(), "Mod")
            if os.path.isdir(d) and d not in dirs:
                dirs.append(d)
        except Exception:
            pass
    return dirs


def isLinked():
    """True, wenn das Add-on ueber eine Verknuepfung (Junction/Symlink) eingebunden ist.

    FreeCAD nimmt den aufgeloesten Pfad in sys.path auf; ein Vergleich von __file__
    mit seinem realpath erkennt die Verknuepfung daher nicht. Stattdessen werden die
    Eintraege der Mod-Ordner geprueft."""
    try:
        real = os.path.normcase(os.path.realpath(ROOT))
        if real != os.path.normcase(os.path.abspath(ROOT)):
            return True
        for d in _modDirs():
            for name in os.listdir(d):
                p = os.path.join(d, name)
                if os.path.normcase(os.path.realpath(p)) == real and os.path.normcase(os.path.abspath(p)) != real:
                    return True
    except Exception:
        pass
    return False


# ---------------------------------------------------------------------------
# Schwere Teile (einmalig)
# ---------------------------------------------------------------------------


def _step(key, func, text):
    """Einen Ladeschritt ausfuehren. Schlaegt er fehl, wird er beim naechsten Anlass
    wiederholt; gemeldet wird derselbe Fehler nur einmal. Ergebnis: erledigt?"""
    if key in _done:
        return True
    try:
        func()
    except Exception as e:
        if _failed.get(key) != str(e):
            _failed[key] = str(e)
            App.Console.PrintError("Advanced Engineering Tools ({}): {}\n".format(text, e))
        return False
    _done.add(key)
    return True


def _registerTaskDialog():
    from . import DofSetup

    DofSetup.registerTaskDialog()


def _registerCleanup():
    from . import FstGarniturGui

    FstGarniturGui.registerCleanup()


def ensure():
    """Laedt Beobachter, Nacharbeiten und Oberflaeche des Add-ons. Was geladen ist, bleibt;
    nur fehlgeschlagene Schritte werden beim naechsten Aufruf wiederholt."""
    global _ready, _loading
    if _ready or _loading:
        return
    _loading = True
    try:
        ok = [_step("dialog", _registerTaskDialog, "Aufgaben-Dialog")]
        # View-Provider-Module laden (sonst blockiert FreeCAD den Import beim Oeffnen
        # eines Dokuments, wenn das Add-on per Verknuepfung eingebunden ist).
        for m in ("DofCore", "DofPattern", "DofGui", "DofPatternGui", "FstGarniturGui"):
            ok.append(_step(m, lambda m=m: importlib.import_module("." + m, __package__), m))
        ok.append(_step("cleanup", _registerCleanup, "Garnitur aufräumen"))
        _ready = all(ok)
    finally:
        _loading = False


def eager():
    """Frueheres Verhalten: alles beim Start laden."""
    ensure()
    installCost()


def _installMassCost():
    from . import MassCost  # noqa: F401


def installCost():
    return _step("cost", _installMassCost, "Kosten")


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
        from . import DofGui

        return getattr(DofGui, name)()

    return make


def _pattern(ptype):
    def make():
        from . import DofPatternGui

        return DofPatternGui.patternCommand(ptype)

    return make


def _nc():
    from . import NcExportGui

    return NcExportGui.CommandNcExport()


def _ncNumber():
    from . import NcExportGui

    return NcExportGui.CommandNcNumber()


def _drawings():
    from . import DrwGui

    return DrwGui.CommandDrawings()


def _garnitur():
    from . import FstGarniturGui

    return FstGarniturGui.CommandGarnitur()


def _add(name, cmd):
    import FreeCADGui as Gui

    if name not in Gui.listCommands():
        Gui.addCommand(name, cmd)


def registerCommands():
    """Befehle als leichte Huellen anmelden (Texte wie in den schweren Modulen)."""
    _add(
        "AET_DofJoint",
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
        "AET_ShowDof",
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
            "AET_PatternRect",
            "Rechteck",
            "PatternRect.svg",
            tr("Rechteck-Anordnung"),
            tr("Ein oder mehrere Bauteile in einer oder zwei Richtungen vervielfältigen (einzelne, gebundene Kopien)."),
        ),
        (
            "AET_PatternRadial",
            "Radial",
            "PatternRadial.svg",
            tr("Radial-Anordnung"),
            tr("Ein oder mehrere Bauteile um eine Achse vervielfältigen (einzelne, gebundene Kopien)."),
        ),
        (
            "AET_Mirror",
            "Spiegeln",
            "Mirror.svg",
            tr("Spiegeln"),
            tr("Ein oder mehrere Bauteile an einer Ebene spiegeln (eigene, gebundene Bauteile)."),
        ),
    ):
        _add(name, LazyCommand(pix, text, tip, _pattern(ptype)))
    registerNcExport()
    try:
        from . import AetSelectPart

        AetSelectPart.register()
    except Exception as e:
        App.Console.PrintWarning("Advanced Engineering Tools (Teileauswahl): {}\n".format(e))
    try:
        from . import FstHook

        if FstHook.fastenersAvailable():
            registerGarnitur()
    except Exception as e:
        App.Console.PrintWarning("Advanced Engineering Tools (Garnitur): {}\n".format(e))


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
        _add(
            "AET_NcNumber",
            LazyCommand(
                "NcNumber.svg",
                tr("Nummerierung"),
                tr("Gleiche Teile und Baugruppen (nach Geometrievergleich) mit derselben Positionsnummer "
                   "versehen; der DSTV-NC-Export verwendet die Nummern."),
                _ncNumber,
                active="document",
            ),
        )
        _add(
            "AET_Drawings",
            LazyCommand(
                "Drawings.svg",
                tr("Zeichnungen erzeugen"),
                tr("Bemaßte TechDraw-Zeichnungen für Teile, Baugruppen und Schweißteile erzeugen, "
                   "ohne Auswahl für das ganze Modell."),
                _drawings,
                active="document",
            ),
        )
    except Exception as e:
        App.Console.PrintWarning("Advanced Engineering Tools (DSTV-NC-Export): {}\n".format(e))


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


# Rubriken in der Eigenschaften-Ansicht, die frueher verwendet wurden (jetzt "AET")
OLD_GROUPS = ("AET4FreeCAD", "Advanced Engineering Tools")


def unifyGroups(doc):
    """Eigenschaften aus alten Dokumenten in die Rubrik "AET" verschieben."""
    for o in doc.Objects:
        for name in o.PropertiesList:
            try:
                if o.getGroupOfProperty(name) in OLD_GROUPS:
                    o.setGroupOfProperty(name, "AET")
            except Exception:
                pass  # Links reichen die Eigenschaften ihres Ziels durch (dort umgestellt)


def withoutProxy(doc):
    """Objekte des Add-ons, deren Code nicht geladen wurde (Datei aus Version bis 0.8.2)."""
    marks = (("LockTX", "Helpers"), ("PatternType", "Copies"), ("HoleClearance", "HoleTool"))
    return [o for o in doc.Objects
            if getattr(o, "Proxy", True) is None and any(all(hasattr(o, p) for p in m) for m in marks)]


class _GroupFix:
    """Stellt beim Oeffnen alte Rubriken um (auch bei Verknuepfung ohne _DocTrigger)."""

    def slotCreatedDocument(self, doc):
        # slotFinishRestoreDocument erreicht Python nicht: _run wartet, bis geladen ist
        self._later(doc.Name, 0)

    def _later(self, name, ms):
        from PySide import QtCore

        QtCore.QTimer.singleShot(ms, lambda: self._run(name))

    def _run(self, name):
        try:
            if name not in App.listDocuments():
                return
            doc = App.getDocument(name)
            if getattr(doc, "Restoring", False):
                self._later(name, 200)
                return
            lost = withoutProxy(doc)
            if lost:
                App.Console.PrintError(trf(
                    "Advanced Engineering Tools: „{}“ stammt aus Version 0.8.2 oder älter, {} Objekte sind ohne "
                    "Funktion. Nicht speichern, sondern die Datei schließen und mit {} umstellen.",
                    doc.Label, len(lost), os.path.join(ROOT, "tools", "migrate_document.py")) + "\n")
                return
            unifyGroups(doc)
            AetLabel.updateOld(doc)
        except Exception as e:
            App.Console.PrintLog("Advanced Engineering Tools (Rubrik): {}\n".format(e))


class _PageCleanup:
    """Zeichnungsseite des Add-ons geloescht: Ansichten, Masse und Symbole mit entfernen."""

    dropGroup = False

    def slotOpenTransaction(self, doc, name):
        self.dropGroup = False
        if name != "Delete":  # Std_Delete, noch vor dem Loeschen
            return
        try:
            found = [o for o in doc.Objects if o.TypeId == "TechDraw::DrawPage" and "AetDrawingKey" in o.PropertiesList]
            if not found:
                return
            from . import DrwSheet

            for page in found:
                DrwSheet.orderViews(page)  # Seiten aus aelteren Versionen
            if App.GuiUp:
                import FreeCADGui as Gui

                # Ist der Ordner selbst ausgewaehlt, loescht ihn FreeCAD
                self.dropGroup = not any(o.Name == DrwSheet.GROUP for o in Gui.Selection.getSelection(doc.Name))
        except Exception as e:
            App.Console.PrintWarning("Advanced Engineering Tools (Zeichnungen): {}\n".format(e))

    def slotDeletedObject(self, obj):
        try:
            # Rueckgaengig/Wiederholen stellt selbst alles her
            if not obj.TypeId.startswith("TechDraw::") or obj.Document.Transacting:
                return
            from . import DrwSheet

            DrwSheet.onChildDeleted(obj, self.dropGroup)
        except Exception as e:
            App.Console.PrintWarning("Advanced Engineering Tools (Zeichnungen): {}\n".format(e))


class _DocTrigger:
    """Laedt das Add-on ganz, sobald ein Dokument mit seinen Objekten geoeffnet wird."""

    def slotFinishRestoreDocument(self, doc):
        try:
            for o in doc.Objects:
                if type(getattr(o, "Proxy", None)).__module__ in PROXY_MODULES:
                    ensure()
                    return
        except Exception as e:
            App.Console.PrintLog("Advanced Engineering Tools (Ausloeser): {}\n".format(e))


def _onWorkbench(name):
    watchTaskDialogs()  # beim Start gibt es die Aufgabenansicht noch nicht
    if name == "AssemblyWorkbench":
        ensure()


def _onTaskDialog():
    """Nach dem Oeffnen eines Aufgaben-Dialogs: Rubrik "Cost" im Masse-Dialog einfuegen."""
    import FreeCADGui as Gui
    from PySide import QtWidgets

    try:
        page = Gui.getMainWindow().findChild(QtWidgets.QWidget, "physicalPropertiesPage")
        if page is None and "cost" not in _done:
            return
        if installCost():
            from . import MassCost

            MassCost.update()
    except Exception as e:
        App.Console.PrintWarning("Advanced Engineering Tools (Cost): {}\n".format(e))


_taskFilter = None


def watchTaskDialogs():
    """Aufgaben-Dialoge per Ereignis erkennen. FreeCAD legt fuer jeden Dialog zuerst eine
    neue Knopfleiste als Kind der Aufgabenansicht an (TaskView::showDialog)."""
    global _taskFilter
    import FreeCADGui as Gui
    from PySide import QtCore, QtWidgets

    if _taskFilter is None:

        class TaskFilter(QtCore.QObject):
            def eventFilter(self, obj, event):
                if event.type() == QtCore.QEvent.Type.ChildAdded:
                    QtCore.QTimer.singleShot(0, _onTaskDialog)  # erst, wenn der Dialog aufgebaut ist
                return False

        _taskFilter = TaskFilter(Gui.getMainWindow())
    for w in Gui.getMainWindow().findChildren(QtWidgets.QStackedWidget):
        if w.metaObject().className() == "Gui::TaskView::TaskView":
            w.installEventFilter(_taskFilter)  # ein schon eingehaengter Filter wird nicht doppelt aufgerufen


def _onWindow(sub):
    """Zeichnungsseite geoeffnet: nach dem Laden der Datei sind ihre Ansichten noch leer."""
    from PySide import QtCore

    try:
        if sub is not None and sub.widget().metaObject().className() == "TechDrawGui::MDIViewPage":
            QtCore.QTimer.singleShot(0, _onPage)  # erst, wenn das Fenster die aktive Ansicht ist
    except Exception as e:
        App.Console.PrintLog("Advanced Engineering Tools (Zeichnungen): {}\n".format(e))


def _onPage():
    import FreeCADGui as Gui

    try:
        page = Gui.activeView().getPage()
        if "AetDrawingKey" in page.PropertiesList:
            from . import DrwGui, DrwSheet

            if not DrwGui.askOutdated(page):
                DrwSheet.refresh(page)
    except Exception as e:
        App.Console.PrintLog("Advanced Engineering Tools (Zeichnungen): {}\n".format(e))


def watchWindows():
    import FreeCADGui as Gui
    from PySide import QtWidgets

    area = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
    if area is not None:
        area.subWindowActivated.connect(_onWindow)


def install():
    """Leichte Ausloeser anmelden (aus init_gui.py, nur mit GUI)."""
    import FreeCADGui as Gui

    registerCommands()
    fix = _GroupFix()
    _triggers.append(fix)
    App.addDocumentObserver(fix)
    pages = _PageCleanup()
    _triggers.append(pages)
    App.addDocumentObserver(pages)
    watchTaskDialogs()
    watchWindows()
    Gui.getMainWindow().workbenchActivated.connect(_onWorkbench)
    if isLinked():
        eager()
        return
    trig = _DocTrigger()
    _triggers.append(trig)
    App.addDocumentObserver(trig)
    try:
        # Beim Start ist meist noch kein Arbeitsbereich aktiv.
        active = Gui.activeWorkbench()
    except Exception:
        active = None
    if active is not None and active.__class__.__name__ == "AssemblyWorkbench":
        ensure()
