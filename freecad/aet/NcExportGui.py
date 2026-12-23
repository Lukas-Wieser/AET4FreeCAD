# SPDX-License-Identifier: MIT
"""Befehl DSTV-NC-Export: ausgewaehlte ebene Bleche als .nc1 speichern."""

import json
import os

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from . import NcAssembly as A
from . import NcExport as N
from . import NcUnfold as U
from .AetI18n import tr, trf
from .DofGui import icon

CMD = "AET_NcExport"
CMD_NUMBER = "AET_NcNumber"
PARAMS = "User parameter:BaseApp/Preferences/Mod/AET4FreeCAD"


def _selection():
    return A.selectedParts([(s.Object, s.SubElementNames) for s in Gui.Selection.getSelectionEx("", 0)])


def _startDir(obj):
    last = App.ParamGet(PARAMS).GetString("NcExportDir", "")
    if last and os.path.isdir(last):
        return last
    fn = obj.Document.FileName
    if fn and os.path.isdir(os.path.dirname(fn)):
        return os.path.dirname(fn)
    return os.path.expanduser("~")


def _remember(folder):
    App.ParamGet(PARAMS).SetString("NcExportDir", folder)


def _log(msg):
    App.Console.PrintMessage("DSTV: {}\n".format(msg))


def _targets(groups):
    """[(obj, Anzahl, Pfad)] nach Dateidialog(en); None bei Abbruch."""
    mw = Gui.getMainWindow()
    first = groups[0][0]
    if len(groups) == 1:
        pos = N.fileStem(first)
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            mw, tr("DSTV-NC-Datei speichern"), os.path.join(_startDir(first), pos + ".nc1"),
            tr("DSTV-NC-Dateien (*.nc1 *.nc);;Alle Dateien (*)"),
        )
        if not path:
            return None
        if os.path.splitext(path)[1].lower() not in (".nc1", ".nc"):
            path += ".nc1"
        _remember(os.path.dirname(path))
        return [(first, groups[0][1], path)]
    folder = QtWidgets.QFileDialog.getExistingDirectory(mw, tr("Ordner für die DSTV-NC-Dateien"), _startDir(first))
    if not folder:
        return None
    _remember(folder)
    stems = N.fileStems([o for o, _q in groups])
    out = [(o, q, os.path.join(folder, s + ".nc1")) for (o, q), s in zip(groups, stems)]
    existing = [p for _o, _q, p in out if os.path.exists(p)]
    if existing:
        btn = QtWidgets.QMessageBox.StandardButton
        ans = QtWidgets.QMessageBox.question(
            mw, tr("DSTV-NC-Export"),
            trf("{} Datei(en) gibt es schon, z. B. {}. Überschreiben?", len(existing), os.path.basename(existing[0])),
            btn.Yes | btn.No,
        )
        if ans != btn.Yes:
            return None
    return out


def _list(lines):
    return "\n".join("- " + x for x in lines)


def _confirm(text):
    """Warnung vor dem Schreiben; True = trotzdem exportieren."""
    return _ask(text, [tr("Trotzdem exportieren")]) == 0


def _ask(text, options, default=None, title=None):
    """Rueckfrage mit eigenen Knoepfen und "Abbrechen"; Index der Wahl oder None."""
    box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Warning, title or tr("DSTV-NC-Export"), text,
                                parent=Gui.getMainWindow())
    buttons = [box.addButton(t, QtWidgets.QMessageBox.ButtonRole.AcceptRole) for t in options]
    stop = box.addButton(tr("Abbrechen"), QtWidgets.QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(stop if default is None else buttons[default])
    box.setEscapeButton(stop)
    box.exec()
    return next((i for i, b in enumerate(buttons) if b == box.clickedButton()), None)


def _createBlanks(missing, title=None, skip=None):
    """Fragt, ob fehlende Abwicklungen erstellt werden sollen. (weiter, Meldungen, erstellte)
    title, skip: Fenstertitel und Text des Knopfs zum Weitermachen ohne Abwicklung."""
    names = _list(N.describe(missing))
    choice = _ask(trf("Kantbleche ohne Abwicklung:\n{}", names) + "\n\n"
                  + trf("Abwicklungen jetzt mit SheetMetal erstellen?\n({})", U.kFactorInfo(missing[0][0])),
                  [tr("Erstellen"), skip or tr("Ohne diese Teile weiter")], default=0, title=title)
    if choice is None:
        return False, [], []
    if choice == 1:
        return True, [], []
    problems, created, done = [], [], set()
    doc = App.ActiveDocument
    doc.openTransaction(tr("Abwicklungen erstellen"))
    QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
    try:
        for obj, qty in missing:
            src = N.bentSource(obj)
            if (src.Document.Name, src.Name) in done:
                continue  # z. B. links und rechts: eine Abwicklung
            done.add((src.Document.Name, src.Name))
            try:
                new = U.create(obj)
                created.append(trf("{} (K-Faktor {:.2f} {})", new.Label, float(new.KFactor),
                                   str(new.KFactorStandard).upper()))
                _log(trf("Abwicklung '{}' erstellt", created[-1]))
            except N.NcError as e:
                problems.append("{}: {}".format(N.describe([(obj, qty)])[0], e))
    finally:
        QtWidgets.QApplication.restoreOverrideCursor()
        doc.commitTransaction()
    return True, problems, created


def export(objs):
    """Bleche exportieren; gleiche Bauteile (Links auf dasselbe Original, oder dieselbe
    Positionsnummer aus der Nummerierung) werden zu einer Datei mit Stückzahl zusammengefasst.
    Von Baugruppen werden nur die Teile ausgegeben. Für Kantbleche wird die Abwicklung
    ausgegeben; fehlt sie, wird das gemeldet."""
    parts = A.expand(objs)
    jobs, missing, errors = N.exportJobs(parts)
    problems, created, asked = [], [], False
    if missing and U.available():
        go, problems, created = _createBlanks(missing)
        if not go:
            return
        asked = True
        jobs, missing, errors = N.exportJobs(parts)
    flat = N.describe([(o, q) for o, q, e in errors if isinstance(e, N.NotFlatError)])
    if flat:
        problems.append(tr("Kein ebenes Blech, nicht exportiert:") + "\n" + _list(flat))
    problems += ["{}: {}".format(N.describe([(o, q)])[0], e) for o, q, e in errors
                 if not isinstance(e, N.NotFlatError)]
    mw = Gui.getMainWindow()
    warnings = []
    unnumbered = N.describe([(o, q) for o, q, _d in jobs if N.positionOf(o) is None])
    if unnumbered:
        warnings.append(tr("Teile ohne Positionsnummer (vorher „Nummerierung“ ausführen, damit gleiche Teile "
                           "eine gemeinsame Datei bekommen):") + "\n" + _list(unnumbered))
    same = N.sameNames([o for o, _q, _d in jobs])
    if same:
        warnings.append(tr("Gleicher Name, aber eigene Teile. Ob sie verschieden sind, wird nicht geprüft. "
                           "Sie bekommen getrennte Dateien:") + "\n" + _list(same))
    shared = N.sharedNumbers(parts)
    if shared:
        warnings.append(tr("Dieselbe Positionsnummer in mehreren FreeCAD-Dateien. Sie ergibt eine gemeinsame NC-Datei; "
                           "wurden die Dateien getrennt nummeriert, bitte zuerst alle zusammen neu nummerieren:")
                        + "\n" + _list(shared))
    if missing:
        names = _list(N.describe(missing))
        if not asked:
            warnings.append(trf("Kantbleche ohne Abwicklung, werden nicht exportiert:\n{}", names))
        problems.insert(0, trf("Keine Abwicklung, nicht exportiert (bitte mit SheetMetal abwickeln):\n{}", names))
    if jobs and warnings and not _confirm("\n\n".join(warnings)):
        return
    if not jobs:
        if problems:
            QtWidgets.QMessageBox.warning(mw, tr("DSTV-NC-Export"), "\n\n".join(problems))
        return
    targets = _targets([(o, q) for o, q, _d in jobs])
    if not targets:
        return
    written = []
    for (obj, qty, path), (_o, _q, blank) in zip(targets, jobs):
        name = N.describe([(obj, 1)])[0]
        try:
            data, g = N.writeNc1(obj, path, qty, log=_log, data=blank, pos=N.positionOf(obj))
        except N.NcError as e:
            problems.append("{}: {}".format(name, e))
            continue
        except Exception as e:
            problems.append("{}: {}".format(name, e))
            App.Console.PrintError("DSTV {}: {}\n".format(obj.Label, e))
            continue
        written.append(path)
        _log(trf("{} geschrieben ({}, {} Stk., {:.1f} x {:.1f} x {:.1f}, {} Innenkontur(en), {} Bohrung(en))",
                 path, g, qty, data["length"], data["width"], data["thickness"], len(data["ik"]), len(data["holes"])))
        st = N.storedData(obj)
        if st is not None and "points" not in st[1] and not N.samePart(data, g, st[1], st[2], st[3]):
            problems.append(trf("{}: Das Teil hat sich seit der Nummerierung geändert. Bitte neu nummerieren.", name))
        if data["blind"]:
            problems.append(trf("{}: {} Sackloch/Sacklöcher nicht ausgegeben (DSTV-Bohrungen gehen durch)",
                                name, len(data["blind"])))
    text = trf("{} Datei(en) geschrieben.", len(written))
    if written:
        text += "\n" + os.path.dirname(written[0])
    if created:
        text += "\n\n" + tr("Abwicklungen erstellt:") + "\n" + _list(created)
    if problems:
        text += "\n\n" + "\n\n".join(problems)
        for p in problems:
            App.Console.PrintWarning("DSTV: {}\n".format(p))
        QtWidgets.QMessageBox.warning(mw, tr("DSTV-NC-Export"), text)
    else:
        QtWidgets.QMessageBox.information(mw, tr("DSTV-NC-Export"), text)


def _savedOptions():
    try:
        return N.loadOptions(json.loads(App.ParamGet(PARAMS).GetString("NcNumberOptions", "") or "{}"))
    except Exception:
        return N.options()


def _split(objs):
    """(Baugruppen, Teile) aus der Auswahl; ohne Garnituren und Schrauben."""
    asms = [o for o in objs if A.isAssembly(o)]
    parts = [o for o in objs if o not in asms and not A.isExcluded(o)
             and getattr(o, "Shape", None) is not None and o.Shape.Solids]
    return asms, parts


def _summary(res):
    count = {}
    for r in res:
        count[r["status"]] = count.get(r["status"], 0) + 1
    return trf("{} Position(en) für {} Objekt(e): {} unverändert, {} einer vorhandenen gleich, {} neu, "
               "{} geändert (neue Nummer).", len({r["pos"] for r in res if r["pos"]}), len(res),
               count.get("unchanged", 0), count.get("assigned", 0), count.get("added", 0), count.get("renumbered", 0))


class _Cancelled(Exception):
    pass


class _Progress:
    """Ladebalken (Vorgabe: Nummerierung); Abbrechen loest _Cancelled aus."""

    def __init__(self, total, title=None, text=None):
        self.text = text or tr("Vergleiche '{}' ({} von {})")
        self.total, self.done = max(1, total), 0
        self.bar = QtWidgets.QProgressDialog(title or tr("Nummerierung läuft …"), tr("Abbrechen"), 0, self.total,
                                             Gui.getMainWindow())
        self.bar.setWindowTitle(title or tr("Nummerierung"))
        self.bar.setWindowModality(QtCore.Qt.WindowModal)
        self.bar.setMinimumWidth(360)
        self.bar.setMinimumDuration(0)
        self.bar.setAutoClose(False)
        self.bar.setAutoReset(False)
        self.bar.show()
        QtWidgets.QApplication.processEvents()

    def step(self, label):
        """Vor jedem Teil bzw. jeder Baugruppe."""
        self.bar.setLabelText(self.text.format(label, min(self.done + 1, self.total), self.total))
        self.bar.setValue(min(self.done, self.total))
        self.done += 1
        QtWidgets.QApplication.processEvents()
        if self.bar.wasCanceled():
            raise _Cancelled()

    def close(self):
        self.bar.close()
        self.bar.deleteLater()


class TaskNcNumber:
    """Aufgabenfenster der Nummerierung: Modus und Vergleichskriterien wählen."""

    MODES = (
        ("compare", tr("Mit vorhandenen Nummern vergleichen"),
         tr("Unveränderte Teile behalten ihre Nummer, neue Teile gleich einem nummerierten Teil bekommen "
            "dessen Nummer, geänderte Teile werden angepasst.")),
        ("renew", tr("Alles neu nummerieren"),
         tr("Die Teile bekommen neue Nummern, ihre vorhandenen gehen verloren. Nummern nicht ausgewählter "
            "Teile bleiben; gleiche Teile übernehmen sie.")),
        ("keep", tr("Vorhandene Nummern belassen"),
         tr("Teile mit Nummer bleiben, wie sie sind. Teile ohne Nummer bekommen neue Nummern (untereinander "
            "gleiche dieselbe), auch wenn sie einem nummerierten Teil gleichen.")),
    )

    def __init__(self, objs):
        self.doc = App.ActiveDocument
        self.sets = {"selection": _split(objs), "all": A.allObjects(self.doc)}
        scope = "selection" if any(self.sets["selection"]) else "all"
        self.asms, self.objs = self.sets[scope]
        o = _savedOptions()
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle(tr("Nummerierung"))
        self.form.setWindowIcon(QtGui.QIcon(icon("NcNumber.svg")))
        lay = QtWidgets.QVBoxLayout(self.form)
        info = QtWidgets.QLabel(tr("Gleiche Teile und gleiche Baugruppen bekommen dieselbe Positionsnummer, "
                                   "die im Dokument gespeichert wird."))
        info.setWordWrap(True)
        lay.addWidget(info)

        box = QtWidgets.QGroupBox(tr("Nummerieren"))
        bl = QtWidgets.QVBoxLayout(box)
        self.onlySel = QtWidgets.QRadioButton(tr("Nur ausgewählte Teile"))
        self.onlySel.setToolTip(tr("Nur die Auswahl bekommt Nummern; verglichen wird mit dem ganzen Modell."))
        self.all = QtWidgets.QRadioButton(tr("Alles (ganzes Modell)"))
        self.onlySel.setEnabled(any(self.sets["selection"]))
        self.onlySel.setChecked(scope == "selection")
        self.all.setChecked(scope == "all")
        bl.addWidget(self.onlySel)
        bl.addWidget(self.all)
        self.count = QtWidgets.QLabel()
        self.count.setWordWrap(True)
        bl.addWidget(self.count)
        lay.addWidget(box)

        box = QtWidgets.QGroupBox(tr("Vorgehen"))
        bl = QtWidgets.QVBoxLayout(box)
        self.modes = {}
        for key, text, tip in self.MODES:
            r = QtWidgets.QRadioButton(text)
            r.setToolTip(tip)
            r.setChecked(o["mode"] == key)
            bl.addWidget(r)
            self.modes[key] = r
        self.modeInfo = QtWidgets.QLabel()
        self.modeInfo.setWordWrap(True)
        bl.addWidget(self.modeInfo)
        lay.addWidget(box)
        for r in self.modes.values():
            r.toggled.connect(self._modeText)
        self._modeText()

        box = QtWidgets.QGroupBox(tr("Gleich, wenn übereinstimmen"))
        bl = QtWidgets.QVBoxLayout(box)
        self.checks = {}
        for key, text in (("size", tr("Abmessungen (Länge, Breite, Dicke)")), ("contour", tr("Außen- und Innenkonturen")),
                          ("holes", tr("Bohrungen und Sacklöcher")), ("grade", tr("Werkstoff"))):
            c = QtWidgets.QCheckBox(text)
            c.setChecked(bool(o[key]))
            bl.addWidget(c)
            self.checks[key] = c
        note = QtWidgets.QLabel(tr("Gekantete Teile und Profile werden immer über den ganzen Körper verglichen "
                                   "(dazu Werkstoff und Toleranz)."))
        note.setWordWrap(True)
        bl.addWidget(note)
        g = QtWidgets.QGridLayout()
        self.tol = QtWidgets.QDoubleSpinBox()
        self.tol.setRange(0.001, 5.0)
        self.tol.setDecimals(3)
        self.tol.setSingleStep(0.01)
        self.tol.setSuffix(" mm")
        self.tol.setValue(o["tol"])
        g.addWidget(QtWidgets.QLabel(tr("Toleranz:")), 0, 0)
        g.addWidget(self.tol, 0, 1)
        bl.addLayout(g)
        lay.addWidget(box)

        box = QtWidgets.QGroupBox(tr("Nummern"))
        g = QtWidgets.QGridLayout(box)
        self.prefix = QtWidgets.QLineEdit(o["prefix"])
        self.prefix.setMaxLength(8)
        self.start = QtWidgets.QSpinBox()
        self.start.setRange(1, 99999)
        self.start.setValue(int(o["start"]))
        g.addWidget(QtWidgets.QLabel(tr("Vorsatz (z. B. P):")), 0, 0)
        g.addWidget(self.prefix, 0, 1)
        g.addWidget(QtWidgets.QLabel(tr("Erste Nummer:")), 1, 0)
        g.addWidget(self.start, 1, 1)
        self.reuse = QtWidgets.QCheckBox(tr("Frei gewordene Nummern wieder vergeben"))
        self.reuse.setToolTip(tr("Neue Nummern füllen zuerst Lücken (gelöschte oder geänderte Teile). "
                                 "Alte NC-Dateien und Zeichnungen können dann dieselbe Nummer für ein anderes Teil zeigen."))
        self.reuse.setChecked(bool(o["reuse"]))
        g.addWidget(self.reuse, 2, 0, 1, 2)
        self.label = QtWidgets.QCheckBox(tr("Nummer im Modellbaum an die Bezeichnung anfügen"))
        self.label.setToolTip(tr("Zum Beispiel 'Blech [5]'. Ohne Haken werden angefügte Nummern wieder entfernt; "
                                 "die Nummer steht immer in der Eigenschaft 'Aet Position'."))
        self.label.setChecked(bool(o["label"]))
        g.addWidget(self.label, 3, 0, 1, 2)
        lay.addWidget(box)
        box = QtWidgets.QGroupBox(tr("Baugruppen"))
        g = QtWidgets.QGridLayout(box)
        self.asmPrefix = QtWidgets.QLineEdit(o["asm_prefix"])
        self.asmPrefix.setMaxLength(8)
        self.asmParts = QtWidgets.QCheckBox(tr("Teile in den Baugruppen mit nummerieren"))
        self.asmParts.setChecked(bool(o["asm_parts"]))
        g.addWidget(QtWidgets.QLabel(tr("Vorsatz:")), 0, 0)
        g.addWidget(self.asmPrefix, 0, 1)
        self.asmStart = QtWidgets.QSpinBox()
        self.asmStart.setRange(1, 99999)
        self.asmStart.setValue(int(o["asm_start"]))
        g.addWidget(QtWidgets.QLabel(tr("Erste Nummer:")), 1, 0)
        g.addWidget(self.asmStart, 1, 1)
        g.addWidget(self.asmParts, 2, 0, 1, 2)
        note = QtWidgets.QLabel(tr("Garnituren und Schrauben bekommen keine Nummer und zählen beim Vergleich nicht."))
        note.setWordWrap(True)
        g.addWidget(note, 3, 0, 1, 2)
        self.asmBox = box
        lay.addWidget(box)
        lay.addStretch(1)
        self.all.toggled.connect(self._scopeChanged)
        self._scopeChanged()

    def _scope(self):
        return "all" if self.all.isChecked() else "selection"

    def _scopeChanged(self, *_a):
        self.asms, self.objs = self.sets[self._scope()]
        self.count.setText("<span style='color:gray'>{}</span>".format(
            trf("{} Baugruppe(n) und {} Bauteil(e)", len(self.asms), len(N.groupSelection(self.objs)))))
        self.asmBox.setEnabled(bool(self.asms))
        self._modeText()

    def _mode(self):
        return next((k for k, r in self.modes.items() if r.isChecked()), "compare")

    def _modeText(self, *_a):
        k = self._mode()
        tip = next(t for key, _x, t in self.MODES if key == k)
        warn = k == "renew"
        if hasattr(self, "all"):
            warn = warn and self.all.isChecked()
        if hasattr(self, "reuse"):
            self.reuse.setEnabled(not warn)  # "alles neu" beginnt ohnehin bei der ersten Nummer
        self.modeInfo.setText("<span style='color:{}'>{}</span>".format("#e33" if warn else "gray", tip))

    def options(self):
        o = {k: c.isChecked() for k, c in self.checks.items()}
        o.update(scope=self._scope(), mode=self._mode(), tol=self.tol.value(), prefix=N.cleanText(self.prefix.text(), 8, False),
                 start=self.start.value(), reuse=self.reuse.isChecked(), label=self.label.isChecked(),
                 asm_prefix=N.cleanText(self.asmPrefix.text(), 8, False), asm_start=self.asmStart.value(), asm_parts=self.asmParts.isChecked())
        return N.options(o)

    def getStandardButtons(self):
        return QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel

    def accept(self):
        o = self.options()
        App.ParamGet(PARAMS).SetString("NcNumberOptions", json.dumps(dict(o, version=N.OPTIONS_VERSION)))
        Gui.Control.closeDialog()
        doc = self.doc
        doc.openTransaction(tr("Nummerierung"))
        progress = None
        try:
            asmRes, res = [], []
            inner = A.collect(self.asms)[1] if self.asms and o["asm_parts"] else []
            total = len(N.groupSelection(self.objs + inner))
            if self.asms:
                total += len(A.collect(self.asms)[0])
            progress = _Progress(total)
            if self.objs or inner:
                res = N.numberParts(self.objs + inner, o, log=_log, progress=progress.step)
            if self.asms:
                asmRes = A.numberAssemblies(self.asms, o, log=_log, progress=progress.step)
            doc.commitTransaction()
            progress.close()
        except _Cancelled:
            doc.abortTransaction()
            progress.close()
            return True
        except Exception as e:
            if progress:
                progress.close()
            doc.abortTransaction()
            App.Console.PrintError("DSTV: {}\n".format(e))
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(), tr("Nummerierung"), str(e))
            return True
        lines = []
        if res:
            lines.append(trf("Teile: {}", _summary(res)))
        if asmRes:
            lines.append(trf("Baugruppen: {}", _summary(asmRes)))
        errors = ["{}: {}".format(r["obj"].Label, r["error"]) for r in res + asmRes if r["status"] == "error"]
        if errors:
            lines.append("\n" + "\n".join(errors))
        for r in res + asmRes:
            _log("{} → {}".format(r["obj"].Label, r["pos"] or "-"))
        QtWidgets.QMessageBox.information(Gui.getMainWindow(), tr("Nummerierung"), "\n".join(lines))
        return True

    def reject(self):
        Gui.Control.closeDialog()
        return True


class CommandNcNumber:
    def GetResources(self):
        return {
            "Pixmap": icon("NcNumber.svg"),
            "MenuText": tr("Nummerierung"),
            "ToolTip": tr("Gleiche Teile und Baugruppen (nach Geometrievergleich) mit derselben Positionsnummer "
                          "versehen; der DSTV-NC-Export verwendet die Nummern."),
        }

    def IsActive(self):
        return App.ActiveDocument is not None and not Gui.Control.activeDialog()

    def Activated(self):
        objs = _selection()
        if not any(_split(objs)) and not any(A.allObjects(App.ActiveDocument)):
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(), tr("Nummerierung"),
                                          tr("Keine Teile oder Baugruppen gefunden."))
            return
        Gui.Control.showDialog(TaskNcNumber(objs))


class CommandNcExport:
    def GetResources(self):
        return {
            "Pixmap": icon("NcExport.svg"),
            "MenuText": tr("DSTV-NC-Export"),
            "ToolTip": tr("Ausgewählte ebene Bleche als DSTV-NC-Datei (.nc1) speichern: Außen- und "
                          "Innenkonturen, Bohrungen, Werkstoff und Stückzahl."),
        }

    def IsActive(self):
        return App.ActiveDocument is not None and bool(Gui.Selection.getSelection())

    def Activated(self):
        objs = _selection()
        if not A.expand(objs):
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(), tr("DSTV-NC-Export"),
                                          tr("Bitte ein oder mehrere Bleche auswählen."))
            return
        export(objs)


def register():
    if CMD not in Gui.listCommands():
        Gui.addCommand(CMD, CommandNcExport())
    if CMD_NUMBER not in Gui.listCommands():
        Gui.addCommand(CMD_NUMBER, CommandNcNumber())
