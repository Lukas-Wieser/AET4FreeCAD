# SPDX-License-Identifier: MIT
"""Hinweis auf Neustart nach einer Aktualisierung von Advanced Engineering Tools.

FreeCAD laedt die Module des Add-ons nur beim Start. Nach einer Aktualisierung
(Addon Manager, git pull, neues Zip) laeuft bis zum Neustart die alte Version.
Hier wird beim Wechsel des aktiven Fensters (z. B. Rueckkehr zu FreeCAD) das
Aenderungsdatum von package.xml geprueft; steht dort eine andere Version als beim
Start, wird einmal gefragt, ob FreeCAD neu gestartet werden soll.

Der Addon Manager fragt beim Schliessen selbst nach einem Neustart. Solange sein
Fenster offen ist, wird deshalb gewartet; hat er seine Neustart-Frage gezeigt,
fragt Advanced Engineering Tools nicht noch einmal.
"""

import os
import re

import FreeCAD as App

from .AetI18n import ROOT

PACKAGE = os.path.join(ROOT, "package.xml")
SETTLE_MS = 3000
RETRIES = 10
AM_WINDOW = "AddonManager_Main_Window"
AM_RESTART = "AddonManager_RestartRequired"

_state = {
    "installed": False,
    "start": None,  # Version beim Start
    "mtime": None,  # zuletzt gesehenes Aenderungsdatum von package.xml
    "waiting": False,  # Aenderung gesehen, _settled steht aus
    "asked": set(),  # Versionen, nach denen schon gefragt wurde (von uns oder vom Addon Manager)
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


def _managerOpen():
    """Fenster des Addon Managers offen? Zeigt er seine Neustart-Frage, gilt die neue
    Version als erfragt."""
    if _visible(AM_RESTART):
        _state["asked"].add(readVersion())
        return True
    return _visible(AM_WINDOW)


def check():
    """Beim Wechsel des aktiven Fensters: wurde package.xml geaendert?"""
    s = _state
    if s["box"] is None and not _managerOpen() and not s["waiting"] and _mtime() != s["mtime"]:
        _wait(RETRIES)


def _wait(retries):
    """Kurz warten: die Aktualisierung kann noch laufen, und der Addon Manager zeigt seine
    Neustart-Frage erst nach dem Schliessen."""
    from PySide import QtCore

    _state["waiting"] = True
    QtCore.QTimer.singleShot(SETTLE_MS, lambda: _guard(lambda: _settled(retries)))


def _settled(retries):
    s = _state
    s["waiting"] = False
    if s["box"] is not None or _managerOpen():
        return  # nach dem Schliessen wechselt das aktive Fenster, dann erneut pruefen
    m, v = _mtime(), readVersion()
    if v is None:  # Datei wird gerade geschrieben
        if retries > 0:
            _wait(retries - 1)
        return
    s["mtime"] = m
    if v != s["start"] and v not in s["asked"]:
        s["asked"].add(v)
        _ask(v)


def _guard(func):
    try:
        func()
    except Exception as e:
        App.Console.PrintLog("Advanced Engineering Tools (Aktualisierung): {}\n".format(e))


def _ask(version):
    from PySide import QtCore, QtWidgets
    import FreeCADGui as Gui

    from .AetI18n import tr, trf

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
    """Pruefung anmelden (aus init_gui.py, nur mit GUI)."""
    if _state["installed"]:
        return
    from PySide import QtCore, QtWidgets

    _state["installed"] = True
    _state["start"] = readVersion()
    _state["mtime"] = _mtime()
    QtWidgets.QApplication.instance().focusWindowChanged.connect(
        lambda _window: QtCore.QTimer.singleShot(0, lambda: _guard(check)))
