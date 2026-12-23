# SPDX-License-Identifier: MIT
"""Nacharbeiten nach einem Recompute, gesammelt und verzoegert (nur GUI).

Manches kann erst nach dem Recompute erledigt werden, weil der Assembly-Solver
die Teile am Ende des Recompute bewegt:

- Hilfsbindungen der DoF-Bindungen mit verlorenen Bezuegen neu setzen,
- Spiegelungen neu spiegeln, wenn sich das Original bewegt hat,
- Bohrungen nachbohren, wenn sich Garnituren oder gebohrte Teile bewegt haben.

Alle Aufgaben laufen gesammelt in einem Durchgang mit hoechstens einem
abschliessenden Recompute, und nie waehrend eines laufenden Recompute
(sonst meldet FreeCAD "Recursive calling of recompute"). Aufgaben mit
waitForDialog warten, bis kein Bearbeitungsdialog mehr offen ist: beim
Aendern einer Bindung bewegt sich zunaechst nur das Teil, Bohrungen und
Spiegelungen ziehen nach dem Schliessen des Dialogs einmal nach.
"""

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore

MAX_ROUNDS = 3  # Durchgaenge in Folge (falls der Solver immer wieder nachzieht)
RETRY_MS = 150  # erneut versuchen, solange ein Recompute laeuft
DIALOG_MS = 400  # erneut pruefen, solange ein Dialog offen ist


class Task:
    """check(doc) -> bool: etwas zu tun?  run(doc) -> bool: Recompute noetig?"""

    def __init__(self, name, check, run, waitForDialog=False):
        self.name = name
        self.check = check
        self.run = run
        self.waitForDialog = waitForDialog


_tasks = []


def register(task):
    for i, t in enumerate(_tasks):
        if t.name == task.name:
            _tasks[i] = task
            return
    _tasks.append(task)


class _Observer:
    def __init__(self):
        self.running = set()  # Dokumente mit laufendem Recompute
        self.scheduled = set()
        self.flushing = False
        self.rounds = {}
        self.logged = set()  # schon protokollierte Fehler

    def _log(self, what, e):
        """Fehler einmal ins Protokoll (Ausgabefenster, Stufe "Log") schreiben."""
        text = "Advanced Engineering Tools ({}): {}: {}\n".format(what, type(e).__name__, e)
        if text not in self.logged:
            self.logged.add(text)
            App.Console.PrintLog(text)

    # -- Signale --------------------------------------------------------------

    def slotBeforeRecomputeDocument(self, doc):
        try:
            self.running.add(doc.Name)
        except Exception:
            pass

    def slotRecomputedObject(self, obj):
        """Der Assembly-Solver verschiebt Garnituren und ihre Folge-Kopien (Links).
        Dabei markiert FreeCAD die Links auf eine verschobene Garnitur noch einmal
        als geaendert, nachdem der Solver sie schon gesetzt hat. Sie blieben
        beruehrt und FreeCAD meldete nach jedem Recompute "still touched after
        recompute". Der Solver loescht das Flag fuer die eigenen Teile selbst;
        hier fuer die Folge-Garnituren, noch vor der Pruefung in FreeCAD."""
        try:
            if obj.TypeId != "Assembly::AssemblyObject":
                return
            from . import FstGarnitur as G

            for o in obj.Document.Objects:
                if o.TypeId == "App::Link" and "Touched" in o.State and G.isFollower(o):
                    o.purgeTouched()
        except Exception as e:
            self._log("Folge-Garnituren", e)

    def slotCreatedDocument(self, doc):
        # nach dem Oeffnen einmal pruefen (z. B. Bezuege merken); wartet, bis geladen
        try:
            self._schedule(doc.Name, RETRY_MS)
        except Exception:
            pass

    def slotRecomputedDocument(self, doc):
        try:
            name = doc.Name
        except Exception:
            return
        self.running.discard(name)
        self._schedule(name, 0)

    def slotDeletedDocument(self, doc):
        try:
            name = doc.Name
        except Exception:
            return
        self.running.discard(name)
        self.rounds.pop(name, None)

    # -- Ablauf ---------------------------------------------------------------

    def _schedule(self, name, ms):
        if name in self.scheduled:
            return
        self.scheduled.add(name)
        QtCore.QTimer.singleShot(ms, lambda: self._flush(name))

    def _due(self, doc, dialogOpen):
        due = []
        for t in _tasks:
            if t.waitForDialog and dialogOpen:
                continue
            try:
                if t.check(doc):
                    due.append(t)
            except Exception as e:
                self._log(t.name, e)
        return due

    def _pending(self, doc):
        """Aufgaben, die nur wegen eines offenen Dialogs warten."""
        for t in _tasks:
            if t.waitForDialog:
                try:
                    if t.check(doc):
                        return True
                except Exception as e:
                    self._log(t.name, e)
        return False

    def _flush(self, name):
        self.scheduled.discard(name)
        if name not in App.listDocuments():
            return
        doc = App.getDocument(name)
        if self.flushing or name in self.running or getattr(doc, "Restoring", False):
            self._schedule(name, RETRY_MS)
            return
        dialogOpen = Gui.Control.activeDialog()
        due = self._due(doc, dialogOpen)
        if not due:
            self.rounds.pop(name, None)
            if dialogOpen and self._pending(doc):
                self._schedule(name, DIALOG_MS)  # nach dem Schliessen nachziehen
            return
        n = self.rounds.get(name, 0)
        if n >= MAX_ROUNDS:
            self.rounds.pop(name, None)
            return
        self.rounds[name] = n + 1
        self.flushing = True
        need = False
        try:
            for t in due:
                try:
                    need = bool(t.run(doc)) or need
                except Exception as e:
                    App.Console.PrintWarning("Advanced Engineering Tools ({}): {}\n".format(t.name, e))
        finally:
            self.flushing = False
        if need and name in App.listDocuments():
            doc.recompute()  # loest slotRecomputedDocument aus: naechste Runde pruefen
        elif dialogOpen and self._pending(doc):
            self._schedule(name, DIALOG_MS)


_observer = None


def install():
    global _observer
    if _observer is None:
        _observer = _Observer()
        App.addDocumentObserver(_observer)
