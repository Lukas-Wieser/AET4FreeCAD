# SPDX-License-Identifier: MIT
"""Schalter "Ganze Teile auswaehlen".

Ist er aktiv, wird aus einem Klick auf eine Flaeche, Kante oder Ecke in der
3D-Ansicht die Auswahl des ganzen Bauteils. Das gilt nur im Assembly-Arbeitsbereich
und nicht, solange ein Aufgabenfenster offen ist oder eine Skizze o. ae.
bearbeitet wird (dort werden die Elemente gebraucht).
"""

import os
import re

import FreeCAD as App
import FreeCADGui as Gui

from AetI18n import tr

COMMAND = "AET_SelectWholeParts"
PARAM = "User parameter:BaseApp/Preferences/Mod/AET4FreeCAD"
KEY = "SelectWholeParts"
ICON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons", "SelectPart.svg")

_ELEMENT = re.compile(r"(Face|Edge|Vertex)\d+$")


def enabled():
    return App.ParamGet(PARAM).GetBool(KEY, False)


def partPath(top, sub):
    """Pfad des ganzen Bauteils zu einem angeklickten Element.

    top ist das oberste Objekt der Auswahl, sub der Pfad darunter, z. B.
    "Teil.Body.Pad.Face1". Ergebnis: "Teil." (Bauteil der Baugruppe), "" (top selbst,
    ausserhalb einer Baugruppe) oder None, wenn sub kein Element eines Bauteils ist.
    """
    names = sub.split(".")
    if not _ELEMENT.search(names[-1]):
        return None
    names = names[:-1]
    objs = [top]
    for i in range(len(names)):
        o = top.getSubObject(".".join(names[: i + 1]) + ".", retType=1)
        if o is None:
            return None
        objs.append(o)
    if objs[-1].isDerivedFrom("App::DatumElement"):
        return None
    start = None
    for i, o in enumerate(objs):
        if o.isDerivedFrom("Assembly::AssemblyObject"):
            start = i + 1
    if start is None:
        return ""
    for i in range(start, len(objs)):
        o = objs[i]
        last = i == len(objs) - 1
        if not last:
            # Ordner, flexible Unterbaugruppen und Verknuepfungs-Felder sind nur
            # Behaelter: das Bauteil liegt eine Ebene tiefer.
            if o.isDerivedFrom("App::DocumentObjectGroup"):
                continue
            if o.isDerivedFrom("Assembly::AssemblyLink") and not o.Rigid:
                continue
            if o.isDerivedFrom("App::Link") and getattr(o, "ElementList", None):
                continue
        return "".join(n + "." for n in names[:i])
    return None


def _active():
    """Darf die Auswahl gerade umgesetzt werden?"""
    try:
        if Gui.activeWorkbench().name() != "AssemblyWorkbench" or Gui.Control.activeDialog():
            return False
        # Der View-Provider der Baugruppe hat kein "Object", deshalb InEditInfo
        info = Gui.ActiveDocument.InEditInfo if Gui.ActiveDocument else None
        return info is None or info[0].isDerivedFrom("Assembly::AssemblyObject")
    except Exception:
        return False


def _selected(docName, objName):
    """Ausgewaehlte Pfade unter einem obersten Objekt ("" = das Objekt selbst)."""
    # getSelectionEx fasst je Objekt zusammen und laesst dabei "" weg
    subs = []
    for sel in Gui.Selection.getCompleteSelection(0):
        if sel.DocumentName == docName and sel.ObjectName == objName:
            subs += list(sel.SubElementNames) or [""]
    return subs


def _addPart(docName, objName, part, pnt):
    """Bauteil auswaehlen, ohne dass die Baugruppe ihren Verschiebe-Anfasser zeigt.

    FreeCAD blendet ihn bei ganz ausgewaehlten Teilen ein. Er verdeckt Nachbarteile und
    sperrt das freie Ziehen, das bei angeklickten Flaechen moeglich ist."""
    info = Gui.ActiveDocument.InEditInfo
    vp = info[0].ViewObject if info else None
    movable = getattr(vp, "EnableMovement", False)
    if movable:
        vp.EnableMovement = False
    try:
        Gui.Selection.addSelection(docName, objName, part, pnt[0], pnt[1], pnt[2])
    finally:
        if movable:
            vp.EnableMovement = True


def _toPart(docName, objName, sub, part, pnt):
    try:
        if docName not in App.listDocuments() or not _active():
            return
        subs = _selected(docName, objName)
        if sub not in subs:
            return  # inzwischen anders ausgewaehlt
        if part in subs:
            # Strg+Klick auf ein schon ausgewaehltes Teil: Teil abwaehlen
            Gui.Selection.removeSelection(docName, objName, part)
            if part:
                Gui.Selection.removeSelection(docName, objName, sub)
        else:
            Gui.Selection.removeSelection(docName, objName, sub)
            _addPart(docName, objName, part, pnt)
    except Exception as e:
        App.Console.PrintLog("Advanced Engineering Tools (Teileauswahl): {}\n".format(e))


class _Observer:
    def addSelection(self, docName, objName, sub, pnt):
        # Nur Klicks in der 3D-Ansicht haben einen Punkt; per Skript oder Befehl
        # gesetzte Auswahlen bleiben unveraendert.
        if not sub or not any(pnt) or not _active():
            return
        try:
            part = partPath(App.getDocument(docName).getObject(objName), sub)
        except Exception as e:
            App.Console.PrintLog("Advanced Engineering Tools (Teileauswahl): {}\n".format(e))
            return
        if part is None:
            return
        from PySide import QtCore

        # Erst nach der laufenden Auswahlmeldung aendern
        QtCore.QTimer.singleShot(0, lambda: _toPart(docName, objName, sub, part, pnt))


_observer = None


def apply():
    """Beobachter passend zur Einstellung an- oder abmelden."""
    global _observer
    if enabled() and _observer is None:
        _observer = _Observer()
        Gui.Selection.addObserver(_observer, 0)  # 0: voller Pfad statt aufgeloestem Objekt
    elif not enabled() and _observer is not None:
        Gui.Selection.removeObserver(_observer)
        _observer = None


def setEnabled(on):
    App.ParamGet(PARAM).SetBool(KEY, bool(on))
    apply()


class CommandSelectPart:
    def GetResources(self):
        return {
            "Pixmap": ICON,
            "MenuText": tr("Ganze Teile auswählen"),
            "ToolTip": tr("Ein/Aus: ein Klick auf eine Fläche, Kante oder Ecke wählt das ganze Teil aus.\n"
                          "Bei offenem Aufgabenfenster bleiben die einzelnen Elemente wählbar."),
            "Checkable": enabled(),
        }

    def IsActive(self):
        return True

    def Activated(self, index=0):
        setEnabled(index)


def register():
    if COMMAND not in Gui.listCommands():
        Gui.addCommand(COMMAND, CommandSelectPart())
    apply()
