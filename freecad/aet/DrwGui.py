# SPDX-License-Identifier: MIT
"""Befehl "Zeichnungen erzeugen" und Einstellungen der Zeichnungen."""

import os

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from . import DrwAssembly as DA
from . import DrwMake as M
from . import DrwRules as R
from . import DrwSheet as S
from . import NcExportGui as NG
from . import NcUnfold as U
from .AetI18n import tr, trf
from .DofGui import icon

CMD = "AET_Drawings"

# Beispielwerte der Vorschau
SAMPLE = dict(pos="1001", name="Kopfplatte", stk=2, bez="BL 10x200x300", werkstoff="S235JR", nr="1001",
              t=10, b=200, l=300, n=4, d=18, profil="HEA 200", winkel=90, r=2)


def _choices():
    return {
        "projection": [(3, tr("Methode 3 (Draufsicht oben)")), (1, tr("Methode 1 (Draufsicht unten)"))],
        "sheet_min": [(s, s) for s in R.SHEET_ORDER],
        "sheet_max": [(s, s) for s in R.SHEET_ORDER],
        "dim_mode": [("chain", tr("Kettenmaße")), ("base", tr("Bezugsmaße ab einer Ecke"))],
        "bend_side": [("outer", tr("außen")), ("inner", tr("innen"))],
        "bend_angle": [("bend", tr("Biegewinkel (90° = rechtwinklig, 0° = eben)")),
                       ("open", tr("Öffnungswinkel (180° = eben)"))],
        "label_place": [("top", tr("über der Hauptansicht")), ("bottom", tr("unter der Hauptansicht")),
                        ("off", tr("nicht anzeigen"))],
        "balloon_shape": [("Circular", tr("Kreis")), ("Hexagon", tr("Sechseck")), ("Square", tr("Quadrat")),
                          ("None", tr("nur Text"))],
        "balloon_place": [("around", tr("rundum, kürzester Weg")), ("top", tr("nur oben")), ("side", tr("nur rechts"))],
        "weld_system": [("A", tr("System A (mit Strichlinie, Europa)")), ("B", tr("System B (ohne Strichlinie)"))],
    }


def _pages():
    """[(Reiter, [(Schluessel oder None, Text, Platzhalter/Hinweis)])]"""
    return [
        (tr("Blatt"), [
            ("projection", tr("Projektionsmethode"), ""),
            ("sheet_min", tr("Kleinstes Blatt"), ""),
            ("sheet_max", tr("Größtes Blatt"), ""),
            ("scales", tr("Erlaubte Maßstäbe"), ""),
            ("iso", tr("Raumbild zeichnen"), ""),
            ("hidden", tr("Verdeckte Kanten zeichnen"), ""),
            ("company", tr("Firma"), ""),
            ("project", tr("Projekt"), ""),
            ("author", tr("Erstellt von"), ""),
            ("tolerance", tr("Allgemeintoleranzen"), ""),
            ("clouds", tr("Änderungen beim erneuten Erzeugen mit Wolken markieren"), ""),
            ("pdf", tr("PDF speichern"), ""),
            ("dxf", tr("DXF speichern (nur Ansichten und Maße)"), ""),
        ]),
        (tr("Bemaßung"), [
            ("dim_mode", tr("Lochabstände und Absätze"), ""),
            ("dim_close", tr("Kettenmaße bis zum Rand schließen"), ""),
            ("dim_group", tr("Gleiche Abstände zusammenfassen: 3x60 (180)"), ""),
            ("decimals", tr("Nachkommastellen"), ""),
            ("text_size", tr("Schrifthöhe [mm]"), ""),
            ("table_from", tr("Lochtabelle ab so vielen Bohrungen"), ""),
            ("centerlines", tr("Mittellinien an Bohrungen"), ""),
        ]),
        (tr("Kantteile"), [
            ("bend_flat", tr("Abwicklung mit Biegelinien zeichnen"), ""),
            ("bend_folded", tr("Gekantete Ansichten zeichnen"), ""),
            ("bend_side", tr("Schenkelmaße"), ""),
            ("bend_angle", tr("Winkelangabe"), ""),
            ("bend", tr("Text an der Biegelinie"), "{richtung} {winkel} {r}"),
        ]),
        (tr("Bezeichnungen"), [
            ("number", tr("Zeichnungsnummer"), "{pos} {name}"),
            ("title", tr("Benennung"), "{name} {pos} {bez}"),
            ("file", tr("Dateiname"), "{nr} {pos} {name} {bez}"),
            ("label", tr("Bezeichnung am Teil"), "{pos} {stk} {bez} {werkstoff} {name}"),
            ("label_place", tr("Platz der Bezeichnung"), ""),
            ("plate", tr("Bleche"), "{t} {b} {l} {name}"),
            ("profile", tr("Profile"), "{profil} {l} {name}"),
            ("hole", tr("Bohrungen"), "{n} {d}"),
            ("slot", tr("Langlöcher"), "{n} {d} {l}"),
            ("balloon", tr("Positionsnummer in Baugruppen"), "{pos} {stk} {name} {bez}"),
            ("balloon_shape", tr("Form der Positionsnummer"), ""),
            ("balloon_place", tr("Platz der Positionsnummern"), ""),
        ]),
        (tr("Schweißen"), [
            ("weld", tr("Nahtsymbole an Schweißteilen"), ""),
            ("weld_factor", tr("Nahtdicke a = Faktor × kleinste Dicke"), ""),
            ("weld_min", tr("Kleinste Nahtdicke a [mm]"), ""),
            ("weld_step", tr("Nahtdicke abrunden auf [mm]"), ""),
            ("weld_system", tr("Darstellung nach ISO 2553"), ""),
            ("weld_tail", tr("Zusatz am Symbol, z. B. 135"), ""),
        ]),
        (tr("Farben"), [
            ("bend_color", tr("Biegelinien"), ""),
            ("bend_text_color", tr("Text an der Biegelinie"), ""),
            ("number_color", tr("Lochnummern"), ""),
            ("center_color", tr("Mittellinien"), ""),
            ("label_color", tr("Bezeichnung am Teil"), ""),
            ("caption_color", tr("Titel der Ansichten"), ""),
            ("table_color", tr("Tabellen"), ""),
            ("cloud_color", tr("Änderungswolken"), ""),
        ]),
    ]


class SettingsForm(QtWidgets.QWidget):
    """Alle Regeln in Reitern; auch als Seite in Bearbeiten > Einstellungen > AET."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Zeichnungen"))
        self.fields, self.previews = {}, []
        choices = _choices()
        layout = QtWidgets.QVBoxLayout(self)
        tabs = QtWidgets.QTabWidget()
        layout.addWidget(tabs)
        for title, rows in _pages():
            page = QtWidgets.QWidget()
            form = QtWidgets.QFormLayout(page)
            for key, text, holders in rows:
                w = self._editor(key, choices)
                self.fields[key] = w
                if isinstance(w, QtWidgets.QCheckBox):
                    w.setText(text)
                    form.addRow(w)
                elif holders:
                    box = QtWidgets.QVBoxLayout()
                    box.setSpacing(1)
                    preview = QtWidgets.QLabel()
                    preview.setEnabled(False)
                    w.setToolTip(trf("Platzhalter: {}", holders))
                    w.textChanged.connect(lambda _t, k=key, p=preview: self._preview(k, p))
                    self.previews.append((key, preview))
                    box.addWidget(w)
                    box.addWidget(preview)
                    form.addRow(text, box)
                else:
                    form.addRow(text, w)
            if title == tr("Schweißen"):
                form.addRow(self._hint(tr(
                    "Die Nähte werden aus den Berührflächen der Teile vorgeschlagen. Die Nahtdicke folgt nur "
                    "dieser Regel und ist kein Festigkeitsnachweis.")))
            if title == tr("Bezeichnungen"):
                form.addRow(self._hint(tr(
                    "Platzhalter in geschweiften Klammern stehen im Tooltip. Mit | getrennte Abschnitte "
                    "entfallen, wenn ihr Wert fehlt.")))
            if title == tr("Farben"):
                form.addRow(self._hint(tr(
                    "Maße, Positionsnummern und Bezugslinien nehmen die Farben aus TechDraw > Farben.")))
            tabs.addTab(page, title)
        reset = QtWidgets.QPushButton(tr("Vorgaben wiederherstellen"))
        reset.clicked.connect(lambda: self.setValues(R.DEFAULTS))
        layout.addWidget(reset, 0, QtCore.Qt.AlignLeft)
        self.setValues(R.load())

    def _hint(self, text):
        w = QtWidgets.QLabel(text)
        w.setWordWrap(True)
        return w

    def _editor(self, key, choices):
        default = R.DEFAULTS[key]
        if key in choices:
            w = QtWidgets.QComboBox()
            for value, text in choices[key]:
                w.addItem(text, value)
        elif R.isColor(key):  # Farbfeld wie in den Einstellungen von FreeCAD
            w = Gui.UiLoader().createWidget("Gui::ColorButton")
        elif isinstance(default, bool):
            w = QtWidgets.QCheckBox()
        elif isinstance(default, int):
            w = QtWidgets.QSpinBox()
            w.setRange(*{"decimals": (0, 3), "table_from": (2, 999)}.get(key, (0, 9999)))
        elif isinstance(default, float):
            w = QtWidgets.QDoubleSpinBox()
            lo, hi, step = {"text_size": (1.8, 10.0, 0.5), "weld_factor": (0.1, 1.0, 0.05),
                            "weld_min": (1.0, 20.0, 0.5), "weld_step": (0.1, 5.0, 0.5)}[key]
            w.setRange(lo, hi)
            w.setSingleStep(step)
        else:
            w = QtWidgets.QLineEdit()
        return w

    def _preview(self, key, label):
        sample = dict(SAMPLE, richtung=tr("auf"))
        label.setText(trf("Vorschau: {}", R.fill(self.fields[key].text(), **sample)))

    def setValues(self, values):
        for key, w in self.fields.items():
            v = values[key]
            if isinstance(w, QtWidgets.QComboBox):
                w.setCurrentIndex(max(0, w.findData(v)))
            elif isinstance(w, QtWidgets.QCheckBox):
                w.setChecked(bool(v))
            elif isinstance(w, QtWidgets.QLineEdit):
                w.setText(str(v))
            elif R.isColor(key):
                w.setProperty("color", QtGui.QColor(v))
            else:
                w.setValue(v)
        for key, label in self.previews:
            self._preview(key, label)

    def values(self):
        out = {}
        for key, w in self.fields.items():
            if isinstance(w, QtWidgets.QComboBox):
                out[key] = w.currentData()
            elif isinstance(w, QtWidgets.QCheckBox):
                out[key] = w.isChecked()
            elif isinstance(w, QtWidgets.QLineEdit):
                out[key] = w.text().strip()
            elif R.isColor(key):
                out[key] = w.property("color").name()
            else:
                out[key] = w.value()
        return out

    def save(self):
        R.save(self.values())


class SettingsDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Einstellungen der Zeichnungen"))
        self.setMinimumWidth(520)
        layout = QtWidgets.QVBoxLayout(self)
        self.form = SettingsForm(self)
        layout.addWidget(self.form)
        b = QtWidgets.QDialogButtonBox
        buttons = b(b.Ok | b.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def accept(self):
        self.form.save()
        super().accept()


class DrawingsDialog(QtWidgets.QDialog):
    """Liste der moeglichen Zeichnungen, Ordner und Zugang zu den Einstellungen."""

    def __init__(self, doc, jobs, parent=None):
        super().__init__(parent)
        self.doc, self.jobs = doc, jobs
        self.setWindowTitle(tr("Zeichnungen erzeugen"))
        self.resize(680, 520)
        layout = QtWidgets.QVBoxLayout(self)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels([tr("Pos."), tr("Benennung"), tr("Stk."), tr("Art"), tr("Hinweis")])
        self.tree.setRootIsDecorated(False)
        layout.addWidget(self.tree)
        self.kinds = {}
        for job in jobs:
            item = QtWidgets.QTreeWidgetItem([job.pos or "–", job.name, str(job.qty), "", ""])
            page = S.pageFor(doc, job.key())
            locked = page is not None and getattr(page, S.LOCK, False)
            item.setCheckState(0, QtCore.Qt.Unchecked if job.bought or locked else QtCore.Qt.Checked)
            if job.bought:
                item.setText(4, tr("Mehrere Körper, vermutlich Kaufteil"))
            elif locked:
                item.setText(4, tr("Von Hand bearbeitet (gesperrt)"))
            elif page is not None:
                item.setText(4, tr("Vorhandene Zeichnung wird ersetzt"))
            self.tree.addTopLevelItem(item)
            if job.kind == "asm":
                box = QtWidgets.QComboBox()
                for value, text in (("", tr("Automatisch")), ("assembly", tr("Zusammenbau")), ("weld", tr("Schweißteil"))):
                    box.addItem(text, value)
                box.setCurrentIndex(max(0, box.findData(getattr(M.A._linked(job.obj), DA.KIND_PROP, ""))))
                self.tree.setItemWidget(item, 3, box)
                self.kinds[job.key()] = box
            else:
                item.setText(3, tr("Teil"))
        for i in range(4):
            self.tree.resizeColumnToContents(i)
        row = QtWidgets.QHBoxLayout()
        for text, state in ((tr("Alle"), QtCore.Qt.Checked), (tr("Keine"), QtCore.Qt.Unchecked)):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(lambda _c=False, s=state: self._setAll(s))
            row.addWidget(b)
        row.addStretch()
        settings = QtWidgets.QPushButton(tr("Einstellungen …"))
        settings.clicked.connect(self._settings)
        row.addWidget(settings)
        layout.addLayout(row)
        self.folderRow = QtWidgets.QWidget()
        row = QtWidgets.QHBoxLayout(self.folderRow)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(QtWidgets.QLabel(tr("PDF-Ordner")))
        self.folder = QtWidgets.QLineEdit(M.defaultFolder(doc))
        row.addWidget(self.folder)
        browse = QtWidgets.QPushButton("…")
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        layout.addWidget(self.folderRow)
        if any(not j.pos for j in jobs):
            hint = QtWidgets.QLabel(tr("Objekte ohne Positionsnummer bekommen ihren Namen als Zeichnungsnummer. "
                                       "Mit „Nummerierung“ lassen sich vorher Nummern vergeben."))
            hint.setWordWrap(True)
            layout.addWidget(hint)
        b = QtWidgets.QDialogButtonBox
        buttons = b(b.Cancel)
        self.start = buttons.addButton(tr("Erzeugen"), b.AcceptRole)
        self.start.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._update()

    def _update(self):
        r = R.load()
        self.folderRow.setVisible(r["pdf"] or r["dxf"])

    def _setAll(self, state):
        for i in range(self.tree.topLevelItemCount()):
            self.tree.topLevelItem(i).setCheckState(0, state)

    def _settings(self):
        if SettingsDialog(self).exec():
            self._update()

    def _browse(self):
        path = QtWidgets.QFileDialog.getExistingDirectory(self, tr("Ordner für die Zeichnungen"), self.folder.text())
        if path:
            self.folder.setText(path)

    def chosen(self):
        return [j for i, j in enumerate(self.jobs) if self.tree.topLevelItem(i).checkState(0) == QtCore.Qt.Checked]

    def saveKinds(self):
        for job in self.jobs:
            box = self.kinds.get(job.key())
            if box is not None and box.currentData() != getattr(M.A._linked(job.obj), DA.KIND_PROP, ""):
                DA.setKind(job.obj, box.currentData())


def generate(doc, todo, folder, r=None, progress=None):
    """Zeichnungen erzeugen und speichern: (Seiten, Dateien, Hinweise). progress(Text) darf
    zum Abbrechen NcExportGui._Cancelled ausloesen; fertige Zeichnungen bleiben."""
    r = r or R.load()
    say = progress or (lambda _t: None)
    pages, files, notes = [], [], []
    ready = []
    try:
        for job in todo:
            title = "{} {}".format(job.pos, job.name).strip()
            say(title)
            try:
                page, d = M.make(doc, job, r)
            except NG._Cancelled:
                raise
            except Exception as e:
                notes.append("{}: {}".format(title, e))
                App.Console.PrintError("AET: {}: {}\n".format(title, e))
                continue
            if d is None:
                notes.append(trf("{}: gesperrt, nicht ersetzt", title))
                continue
            notes += ["{}: {}".format(title, w) for w in d.warnings]
            ready.append((page, d))
            pages.append(page)
    except NG._Cancelled:
        notes.append(tr("Abgebrochen; die fertigen Zeichnungen bleiben erhalten."))
    if (r["pdf"] or r["dxf"]) and ready:
        os.makedirs(folder, exist_ok=True)
        bench = Gui.activeWorkbench().name()  # das Oeffnen der Seiten wechselt nach TechDraw
        for (page, d), stem in zip(ready, M.fileNames([d.file for _p, d in ready])):
            path = os.path.join(folder, stem)
            try:
                if r["pdf"]:
                    S.exportPdf(page, path + ".pdf")
                    files.append(path + ".pdf")
                if r["dxf"]:
                    import TechDraw

                    TechDraw.writeDXFPage(page, path + ".dxf")
                    files.append(path + ".dxf")
            except Exception as e:
                notes.append("{}: {}".format(page.Label, e))
        if Gui.activeWorkbench().name() != bench:
            Gui.activateWorkbench(bench)
    return pages, files, notes


def _missingBlanks(todo):
    """Fehlende Abwicklungen auf Wunsch erstellen. (weiter, Meldungen)"""
    missing = M.missingBlanks(todo)
    if not missing or not U.available():
        return True, []
    go, problems, _created = NG._createBlanks(missing, tr("Zeichnungen erzeugen"), tr("Ohne Abwicklung zeichnen"))
    return go, problems


_asked = set()  # (Dokument, Seite, Abdruck), schon beantwortet


def askOutdated(page):
    """Seite geoeffnet, deren Bauteil sich seit dem Erzeugen geaendert hat: neu erzeugen? Die Masse
    haengen an festen Punkten und wuerden zur neuen Form nicht passen. True, wenn ersetzt."""
    job, now = M.outdated(page)
    if job is None:
        return False
    doc, mark = page.Document, (page.Document.Name, page.Name, str(now))
    if mark in _asked:
        return False
    _asked.add(mark)
    title = tr("Zeichnung veraltet")
    text = trf("Das Bauteil von '{}' wurde seit dem Erzeugen der Zeichnung geändert. Maße und Texte zeigen "
               "noch den alten Stand.", page.Label)
    App.Console.PrintWarning("AET: {}\n".format(text))
    box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Warning, title, text, parent=Gui.getMainWindow())
    if getattr(page, S.LOCK, False):
        box.setInformativeText(tr("Die Seite ist gesperrt (AetLocked) und wird nicht ersetzt."))
        box.exec()
        return False
    box.setInformativeText(tr("Beim Neu-Erzeugen gehen Änderungen von Hand auf dieser Seite verloren."))
    renew = box.addButton(tr("Neu erzeugen"), QtWidgets.QMessageBox.ButtonRole.AcceptRole)
    later = box.addButton(tr("Später"), QtWidgets.QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(later)
    box.exec()
    if box.clickedButton() != renew:
        return False
    doc.openTransaction(tr("Zeichnung neu erzeugen"))
    try:
        new, _d = M.make(doc, job, R.load())
    except Exception as e:
        doc.abortTransaction()
        QtWidgets.QMessageBox.critical(Gui.getMainWindow(), title, str(e))
        return False
    doc.commitTransaction()
    new.ViewObject.doubleClicked()
    return True


_kept = {}  # Dokument -> Reste, die der Nutzer behalten will


def _askLeftovers(doc, title):
    """Reste von Seiten, die ohne ihren Inhalt geloescht wurden, nach Rueckfrage entfernen."""
    names = [n for n in S.leftovers(doc) if n not in _kept.get(doc.Name, ())]
    if not names:
        return
    box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Question, title, trf(
        "{} Zeichnungsobjekte liegen auf keiner Seite mehr, vermutlich Reste gelöschter Zeichnungen. Entfernen?",
        len(names)), parent=Gui.getMainWindow())
    box.setDetailedText("\n".join("{} ({})".format(doc.getObject(n).Label, n) for n in names))
    remove = box.addButton(tr("Entfernen"), QtWidgets.QMessageBox.ButtonRole.AcceptRole)
    keep = box.addButton(tr("Behalten"), QtWidgets.QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(keep)
    box.exec()
    if box.clickedButton() != remove:
        _kept[doc.Name] = _kept.get(doc.Name, set()) | set(names)
        return
    doc.openTransaction(tr("Reste gelöschter Zeichnungen entfernen"))
    try:
        S.removeAll(doc, names)
    finally:
        doc.commitTransaction()


def run(doc, objs):
    mw = Gui.getMainWindow()
    title = tr("Zeichnungen erzeugen")
    _askLeftovers(doc, title)
    todo = M.jobs(doc, objs)
    if not todo:
        QtWidgets.QMessageBox.warning(mw, title, tr("Keine Teile oder Baugruppen gefunden."))
        return
    dialog = DrawingsDialog(doc, todo, mw)
    if not dialog.exec():
        return
    todo, folder = dialog.chosen(), dialog.folder.text().strip()
    if not todo:
        return
    go, problems = _missingBlanks(todo)
    if not go:
        return
    r = R.load()
    bar = NG._Progress(len(todo), title, tr("Zeichnung '{}' ({} von {})"))
    doc.openTransaction(title)
    try:
        dialog.saveKinds()
        pages, files, notes = generate(doc, todo, folder, r, bar.step)
    finally:
        bar.close()
        doc.commitTransaction()
    notes = problems + notes
    text = trf("{} Zeichnung(en) erzeugt.", len(pages))
    if files:
        text += "\n" + trf("{} Datei(en) in {}", len(files), folder)
    box = QtWidgets.QMessageBox(QtWidgets.QMessageBox.Icon.Information if pages else QtWidgets.QMessageBox.Icon.Warning,
                                title, text, parent=mw)
    if notes:
        box.setInformativeText("\n".join("- " + n for n in notes[:12]) + ("\n…" if len(notes) > 12 else ""))
        box.setDetailedText("\n".join(notes))
    show = box.addButton(tr("Ordner öffnen"), QtWidgets.QMessageBox.ButtonRole.ActionRole) if files else None
    box.addButton(QtWidgets.QMessageBox.StandardButton.Ok)
    box.exec()
    if show is not None and box.clickedButton() == show:
        QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(folder))


class CommandDrawings:
    def GetResources(self):
        return {
            "Pixmap": icon("Drawings.svg"),
            "MenuText": tr("Zeichnungen erzeugen"),
            "ToolTip": tr("Bemaßte TechDraw-Zeichnungen für Teile, Baugruppen und Schweißteile erzeugen, "
                          "ohne Auswahl für das ganze Modell."),
        }

    def IsActive(self):
        return App.ActiveDocument is not None and not Gui.Control.activeDialog()

    def Activated(self):
        run(App.ActiveDocument, NG._selection())


def register():
    if CMD not in Gui.listCommands():
        Gui.addCommand(CMD, CommandDrawings())
