# SPDX-License-Identifier: MIT
"""Hinweis auf Neustart nach einer Aktualisierung von Advanced Engineering Tools.

FreeCAD laedt die Module des Add-ons nur beim Start. Nach einer Aktualisierung
(Addon Manager, git pull, neues Zip) laeuft bis zum Neustart die alte Version.
Hier wird alle paar Sekunden das Aenderungsdatum von package.xml geprueft (ein
stat-Aufruf); steht dort eine andere Version als beim Start, wird einmal
gefragt, ob FreeCAD neu gestartet werden soll.

Der Addon Manager fragt beim Schliessen selbst nach einem Neustart. Solange sein
Fenster offen ist, wird deshalb gewartet; hat er seine Neustart-Frage gezeigt,
fragt Advanced Engineering Tools nicht noch einmal.
"""

import os
import re

import FreeCAD as App

HERE = os.path.dirname(os.path.abspath(__file__))
PACKAGE = os.path.join(HERE, "package.xml")
POLL_MS = 30000  # nur ein Datei-Zeitstempel; 30 s genuegen fuer die Neustart-Frage
# Nach dem Schliessen des Addon Managers so viele Pruefungen abwarten, bis seine
# eigene Neustart-Frage sicher erschienen waere
GRACE = 2
AM_WINDOW = "AddonManager_Main_Window"
AM_RESTART = "AddonManager_RestartRequired"

_state = {
    "start": None,  # Version beim Start
    "mtime": None,  # zuletzt gesehenes Aenderungsdatum von package.xml
    "pending": None,  # neue Version, nach der noch gefragt werden muss
    "asked": set(),  # Versionen, nach denen schon gefragt wurde (von uns oder vom Addon Manager)
    "amAsked": False,  # Neustart-Frage des Addon Managers gesehen
    "wait": 0,  # verbleibende Pruefungen nach dem Schliessen des Addon Managers
    "timer": None,
    "box": None,
}


def readVersion(path=None):
    """Version aus package.xml oder None (Datei fehlt/wird gerade geschrieben)."""
    try:
        with open(path or PACKAGE, encoding="utf-8") as f:
            m = re.search(r"<version>\s*([^<\s]+)\s*</version>", f.read())
        return m.group(1) if m else None
    except Exception:
        return None


def _mtime():
    try:
        return os.stat(PACKAGE).st_mtime
    except Exception:
        return None


def _visible(name):
    from PySide import QtWidgets

    for w in QtWidgets.QApplication.topLevelWidgets():
        try:
            if w.objectName() == name and w.isVisible():
                return True
        except Exception:
            pass
    return False


def check():
    """Eine Pruefung; liefert True, wenn die Frage gezeigt wurde."""
    s = _state
    if s["box"] is not None:
        return False
    m = _mtime()
    if m is not None and m != s["mtime"]:
        v = readVersion()
        if v is None:
            # Datei wird gerade geschrieben (oder ist noch leer): beim naechsten Mal erneut lesen,
            # das Aenderungsdatum also nicht als gesehen merken
            return False
        s["mtime"] = m
        if v != s["start"] and v not in s["asked"]:
            s["pending"] = v
            s["wait"] = 1  # eine Pruefung warten: Aktualisierung kann noch laufen
            return False
    if not s["pending"]:
        return False
    if _visible(AM_RESTART):
        s["amAsked"] = True
        return False
    if _visible(AM_WINDOW):
        s["wait"] = GRACE
        return False
    if s["wait"] > 0:
        s["wait"] -= 1
        return False
    v, s["pending"] = s["pending"], None
    s["asked"].add(v)
    if s["amAsked"]:
        s["amAsked"] = False
        return False
    _ask(v)
    return True


def _ask(version):
    from PySide import QtCore, QtWidgets
    import FreeCADGui as Gui

    from AetI18n import tr, trf

    box = QtWidgets.QMessageBox(Gui.getMainWindow())
    box.setObjectName("Advanced Engineering Tools_RestartRequired")
    box.setWindowTitle("Advanced Engineering Tools")
    box.setIcon(QtWidgets.QMessageBox.Icon.Information)
    box.setText(
        trf(
            "Advanced Engineering Tools wurde auf Version {new} aktualisiert (laufend: {old}). "
            "Die neue Version ist erst nach einem Neustart von FreeCAD aktiv.",
            new=version,
            old=_state["start"] or "?",
        )
    )
    box.setStandardButtons(QtWidgets.QMessageBox.StandardButton.Ok | QtWidgets.QMessageBox.StandardButton.Cancel)
    box.button(QtWidgets.QMessageBox.StandardButton.Ok).setText(tr("Jetzt neu starten"))
    box.button(QtWidgets.QMessageBox.StandardButton.Cancel).setText(tr("Später"))
    box.setDefaultButton(QtWidgets.QMessageBox.StandardButton.Cancel)
    box.setModal(False)

    def done(result):
        _state["box"] = None
        if result == QtWidgets.QMessageBox.StandardButton.Ok:
            # kurz warten, damit sich die Frage schliesst (wie im Addon Manager)
            QtCore.QTimer.singleShot(500, restart)

    box.finished.connect(done)
    _state["box"] = box
    box.show()


def restart():
    """FreeCAD beenden (fragt nach ungespeicherten Dokumenten) und neu starten."""
    try:
        from addonmanager_utilities import restart_freecad

        restart_freecad()
        return
    except Exception:
        pass
    from PySide import QtCore, QtWidgets
    import FreeCADGui as Gui

    args = QtWidgets.QApplication.arguments()[1:]
    if Gui.getMainWindow().close():
        QtCore.QProcess.startDetached(QtWidgets.QApplication.applicationFilePath(), args)


def install():
    """Ueberwachung starten (aus InitGui.py, nur mit GUI)."""
    if _state["timer"] is not None:
        return
    from PySide import QtCore

    _state["start"] = readVersion()
    _state["mtime"] = _mtime()
    t = QtCore.QTimer()
    t.setInterval(POLL_MS)

    def tick():
        try:
            check()
        except Exception as e:
            App.Console.PrintLog("Advanced Engineering Tools (Aktualisierung): {}\n".format(e))

    t.timeout.connect(tick)
    t.start()
    _state["timer"] = t
