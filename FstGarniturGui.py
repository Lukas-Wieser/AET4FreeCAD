# SPDX-License-Identifier: MIT
"""Garnitur: Befehl, Aufgaben-Dialog, View-Provider, direkte Platzierung."""

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets
from pivy import coin

import DofGlyphs
import FstGarnitur as G
from DofGui import icon

CMD = "AET_Garnitur"
MARK = (0.95, 0.55, 0.05)
DIM = (0.15, 0.45, 0.95)
TEXT = (1.0, 0.85, 0.15)  # gut lesbar auf grauen und blauen Flaechen
TEXT_SIZE = 18


# ---------------------------------------------------------------------------
# View-Provider
# ---------------------------------------------------------------------------


def startEdit(data):
    if Gui.Control.activeDialog():
        App.Console.PrintWarning("Garnitur: Erst den offenen Aufgabendialog schliessen.\n")
        return True
    part = G.partOf(data)
    if part is not None:
        Gui.Control.showDialog(TaskGarnitur(part))
    return True


def _rebuildCmd(data, refresh):
    part = G.partOf(data)
    if part is None:
        return
    doc = part.Document
    doc.openTransaction("Garnitur aktualisieren")
    try:
        G.rebuild(part, refresh=refresh)
        doc.commitTransaction()
    except Exception as e:
        doc.abortTransaction()
        App.Console.PrintError("Garnitur: {}\n".format(e))


class ViewProviderGarniturData:
    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object
        vobj.addDisplayMode(coin.SoGroup(), "Standard")

    def getDisplayModes(self, vobj):
        return ["Standard"]

    def getDefaultDisplayMode(self):
        return "Standard"

    def getIcon(self):
        return icon("Garnitur.svg")

    def doubleClicked(self, vobj):
        return startEdit(vobj.Object)

    def setupContextMenu(self, vobj, menu):
        data = vobj.Object
        menu.addAction("Garnitur bearbeiten").triggered.connect(lambda: startEdit(data))
        menu.addAction("Länge neu ermitteln").triggered.connect(lambda: _rebuildCmd(data, False))
        menu.addAction("Bezug neu einlesen").triggered.connect(lambda: _rebuildCmd(data, True))

    def onDelete(self, vobj, subelements):
        # Bohrungen und Bindung gehoeren zur Garnitur und gehen mit
        part = G.partOf(vobj.Object)
        if part is not None:
            import FstHole

            FstHole.removeAll(part)
            data = vobj.Object
            if data.HoldJoint:
                dj = part.Document.getObject(data.HoldJoint)
                if dj is not None:
                    import DofCore

                    DofCore.deleteDofJoint(dj)
                data.HoldJoint = ""
        return True

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProviderHole:
    """Bohrungs-Feature im Body; Darstellung wie ein normales PartDesign-Feature."""

    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    def getIcon(self):
        return icon("Hole.svg")

    def doubleClicked(self, vobj):
        g = getattr(vobj.Object, "Garnitur", None)
        data = G.dataOf(g) if g is not None else None
        return startEdit(data) if data is not None else False

    def dumps(self):
        return None

    def loads(self, state):
        return None


# ---------------------------------------------------------------------------
# Auswahl
# ---------------------------------------------------------------------------


def _element(sub):
    return sub.rstrip(".").split(".")[-1] if sub else ""


def plainSub(sub):
    """Auswahlpfad ohne Element-Hash: 'Body.;Face6;:H12,F.Face6' -> 'Body.Face6'."""
    if not sub or ";" not in sub:
        return sub
    return sub[: sub.index(";")] + sub.rsplit(".", 1)[-1]


def selectionRefs():
    """(Wurzel, Flaeche, Ecke, Kante) aus der aktuellen Auswahl."""
    root = face = point = edge = ""
    for sel in Gui.Selection.getSelectionEx("", 0):
        for sub in sel.SubElementNames:
            sub = plainSub(sub)
            el = _element(sub)
            if el.startswith("Face") and not face:
                root, face = sel.Object.Name, sub
            elif el.startswith("Vertex") and not point:
                point = (sel.Object.Name, sub)
            elif el.startswith("Edge") and not edge:
                edge = (sel.Object.Name, sub)
    # Ecke/Kante nur, wenn sie zur selben Wurzel gehoeren
    point = point[1] if point and point[0] == root else ""
    edge = edge[1] if edge and edge[0] == root else ""
    return root, face, point, edge


# ---------------------------------------------------------------------------
# Direkte Platzierung (Overlay)
# ---------------------------------------------------------------------------


def _fmt(v):
    return "{:.1f}".format(v).replace(".", ",")


class Placer:
    """Zeigt Position und Randabstaende; im Platziermodus folgt sie der Maus."""

    def __init__(self, data, onPlaced):
        self.data = data
        self.onPlaced = onPlaced
        self.view = Gui.ActiveDocument.ActiveView
        self.overlay = DofGlyphs.Overlay(self.view)
        self.cbMove = None
        self.cbClick = None
        self.cbKey = None
        self.active = False
        self.last = None

    # -- Anzeige ----------------------------------------------------------

    def show(self, point, live=False):
        self.overlay.clear()
        if point is None:
            return
        face = G.faceAt(self.data, point)
        f = G.baseFrame(self.data)
        x = f.Rotation.multVec(App.Vector(1, 0, 0))
        y = f.Rotation.multVec(App.Vector(0, 1, 0))
        size = max(3.0, self.data.HoleDiameter.Value)
        color = MARK if live else DIM
        self.overlay.add(DofGlyphs.line(point - x * size, point + x * size, color))
        self.overlay.add(DofGlyphs.line(point - y * size, point + y * size, color))
        self.overlay.add(DofGlyphs.sphere(point, size * 0.12, color))
        if face is None:
            return
        for name, q, d in G.edgeDistances(self.data, point, face):
            self.overlay.add(DofGlyphs.line(point, q, DIM))
            mid = (point + q) * 0.5
            self.overlay.add(DofGlyphs._label(_fmt(d), mid, TEXT, TEXT_SIZE))

    def showCurrent(self):
        try:
            self.show(G.garniturFrame(self.data).Base)
        except Exception:
            self.overlay.clear()

    # -- Platziermodus ------------------------------------------------------

    def start(self):
        if self.active:
            return
        self.active = True
        self.cbMove = self.view.addEventCallbackPivy(coin.SoLocation2Event.getClassTypeId(), self._move)
        self.cbClick = self.view.addEventCallbackPivy(coin.SoMouseButtonEvent.getClassTypeId(), self._click)
        self.cbKey = self.view.addEventCallbackPivy(coin.SoKeyboardEvent.getClassTypeId(), self._key)

    def stop(self):
        for typ, cb in (
            (coin.SoLocation2Event, self.cbMove),
            (coin.SoMouseButtonEvent, self.cbClick),
            (coin.SoKeyboardEvent, self.cbKey),
        ):
            if cb is not None:
                try:
                    self.view.removeEventCallbackPivy(typ.getClassTypeId(), cb)
                except Exception:
                    pass
        self.cbMove = self.cbClick = self.cbKey = None
        self.active = False

    def remove(self):
        self.stop()
        self.overlay.remove()

    def _planePoint(self, pos):
        """Schnitt des Sichtstrahls am Mauspunkt mit der Flaechenebene."""
        viewer = self.view.getViewer()
        rm = viewer.getSoRenderManager()
        cam = rm.getCamera()
        vp = rm.getViewportRegion()
        size = vp.getViewportSizePixels()
        w, h = size[0], size[1]
        if w <= 0 or h <= 0:
            return None
        vv = cam.getViewVolume(float(w) / float(h))
        res = vv.projectPointToLine(coin.SbVec2f(pos[0] / float(w), pos[1] / float(h)))
        if isinstance(res, (tuple, list)):  # pivy: (Punkt nah, Punkt fern)
            p0 = App.Vector(*res[0].getValue())
            d = App.Vector(*res[1].getValue()) - p0
        else:  # SbLine
            p0 = App.Vector(*res.getPosition().getValue())
            d = App.Vector(*res.getDirection().getValue())
        f = G.baseFrame(self.data)
        n = f.Rotation.multVec(App.Vector(0, 0, 1))
        den = d.dot(n)
        if abs(den) < 1e-9:
            return None
        t = (f.Base - p0).dot(n) / den
        return p0 + d * t

    def _move(self, cb):
        ev = cb.getEvent()
        p = self._planePoint(ev.getPosition().getValue())
        if p is not None and G.faceAt(self.data, p) is not None:
            self.last = p
            self.show(p, live=True)
        else:
            self.last = None
            self.overlay.clear()

    def _click(self, cb):
        ev = cb.getEvent()
        if not coin.SoMouseButtonEvent.isButtonPressEvent(ev, coin.SoMouseButtonEvent.BUTTON1):
            return
        p = self._planePoint(ev.getPosition().getValue())
        if p is None or G.faceAt(self.data, p) is None:
            return
        cb.setHandled()
        self.stop()
        QtCore.QTimer.singleShot(0, lambda: self.onPlaced(p))

    def _key(self, cb):
        ev = cb.getEvent()
        if ev.getKey() == coin.SoKeyboardEvent.ESCAPE and coin.SoKeyboardEvent.isKeyPressEvent(ev, ev.getKey()):
            cb.setHandled()
            self.stop()
            QtCore.QTimer.singleShot(0, lambda: self.onPlaced(None))


# ---------------------------------------------------------------------------
# Aufgaben-Dialog
# ---------------------------------------------------------------------------


def _spin(value, lo, hi, suffix=" mm", decimals=1, step=1.0):
    s = QtWidgets.QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(decimals)
    s.setSingleStep(step)
    s.setSuffix(suffix)
    s.setValue(value)
    s.setKeyboardTracking(False)
    return s


class StackEditor(QtWidgets.QWidget):
    """Liste von Scheiben-/Muttertypen mit Hinzufuegen, Entfernen, Verschieben."""

    changed = QtCore.Signal()

    def __init__(self, types, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.list = QtWidgets.QListWidget()
        self.list.setMaximumHeight(90)
        lay.addWidget(self.list)
        row = QtWidgets.QHBoxLayout()
        self.combo = QtWidgets.QComboBox()
        for t in types:
            self.combo.addItem(G.describe(t), t)
        self.combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setMinimumContentsLength(14)
        row.addWidget(self.combo, 1)
        for text, tip, fn in (
            ("+", "Hinzufügen", self._add),
            ("−", "Entfernen", self._remove),
            ("↑", "Nach oben (näher zur Fläche)", lambda: self._move(-1)),
            ("↓", "Nach unten", lambda: self._move(1)),
        ):
            b = QtWidgets.QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)

    def setTypes(self, types):
        self.list.clear()
        for t in types:
            it = QtWidgets.QListWidgetItem(G.describe(t))
            it.setData(QtCore.Qt.UserRole, t)
            self.list.addItem(it)

    def types(self):
        return [self.list.item(i).data(QtCore.Qt.UserRole) for i in range(self.list.count())]

    def _add(self):
        t = self.combo.currentData()
        if t:
            it = QtWidgets.QListWidgetItem(G.describe(t))
            it.setData(QtCore.Qt.UserRole, t)
            row = self.list.currentRow()
            self.list.insertItem(row + 1 if row >= 0 else self.list.count(), it)
            self.changed.emit()

    def _remove(self):
        row = self.list.currentRow()
        if row >= 0:
            self.list.takeItem(row)
            self.changed.emit()

    def _move(self, step):
        row = self.list.currentRow()
        new = row + step
        if row < 0 or new < 0 or new >= self.list.count():
            return
        it = self.list.takeItem(row)
        self.list.insertItem(new, it)
        self.list.setCurrentRow(new)
        self.changed.emit()


class TaskGarnitur:
    def __init__(self, part, created=False):
        self.part = part
        self.data = G.dataOf(part)
        self.doc = part.Document
        self.created = created
        self.busy = False
        if not created:
            self.doc.openTransaction("Garnitur bearbeiten")

        d = self.data
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle("Garnitur")
        self.form.setWindowIcon(QtGui.QIcon(icon("Garnitur.svg")))
        lay = QtWidgets.QVBoxLayout(self.form)

        # Bezug
        box = QtWidgets.QGroupBox("Bezug")
        bl = QtWidgets.QVBoxLayout(box)
        self.lblRef = QtWidgets.QLabel()
        self.lblRef.setWordWrap(True)
        bl.addWidget(self.lblRef)
        b = QtWidgets.QPushButton("Aus Auswahl übernehmen (Fläche, opt. Ecke + Kante)")
        b.clicked.connect(self.takeSelection)
        bl.addWidget(b)
        lay.addWidget(box)

        # Position
        box = QtWidgets.QGroupBox("Position")
        g = QtWidgets.QGridLayout(box)
        self.offX = _spin(d.OffsetX.Value, -1e5, 1e5)
        self.offY = _spin(d.OffsetY.Value, -1e5, 1e5)
        self.angle = _spin(d.Angle.Value, -360, 360, " °", 1, 15)
        g.addWidget(QtWidgets.QLabel("Versatz X:"), 0, 0)
        g.addWidget(self.offX, 0, 1)
        g.addWidget(QtWidgets.QLabel("Versatz Y:"), 1, 0)
        g.addWidget(self.offY, 1, 1)
        g.addWidget(QtWidgets.QLabel("Drehung:"), 2, 0)
        g.addWidget(self.angle, 2, 1)
        self.btnPlace = QtWidgets.QPushButton("In 3D-Ansicht platzieren")
        self.btnPlace.setCheckable(True)
        self.btnPlace.setToolTip(
            "Maus über die Fläche bewegen: Abstände zu den Kanten werden angezeigt.\n"
            "Klick übernimmt die Position, Esc bricht ab."
        )
        self.btnPlace.toggled.connect(self.togglePlace)
        g.addWidget(self.btnPlace, 3, 0, 1, 2)
        lay.addWidget(box)

        # Schraube
        box = QtWidgets.QGroupBox("Schraube")
        g = QtWidgets.QGridLayout(box)
        self.cbType = QtWidgets.QComboBox()
        for t in sorted(G.screwTypes(), key=G.describe):
            self.cbType.addItem(G.describe(t), t)
        self.cbType.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cbType.setMinimumContentsLength(16)
        self.cbDia = QtWidgets.QComboBox()
        self.protrusion = _spin(d.Protrusion.Value, 0, 100)
        g.addWidget(QtWidgets.QLabel("Typ:"), 0, 0)
        g.addWidget(self.cbType, 0, 1)
        g.addWidget(QtWidgets.QLabel("Durchmesser:"), 1, 0)
        g.addWidget(self.cbDia, 1, 1)
        g.addWidget(QtWidgets.QLabel("Mindest-Überstand:"), 2, 0)
        g.addWidget(self.protrusion, 2, 1)
        self.lblResult = QtWidgets.QLabel()
        self.lblResult.setWordWrap(True)
        g.addWidget(self.lblResult, 3, 0, 1, 2)
        lay.addWidget(box)

        # Pruefung
        box = QtWidgets.QGroupBox("Prüfung")
        g = QtWidgets.QGridLayout(box)
        self.dist = _spin(d.CheckingDistance.Value, 0.1, 1e5)
        self.reverse = QtWidgets.QCheckBox("Richtung umkehren (Kopf auf der Gegenseite)")
        self.reverse.setChecked(d.Reverse)
        g.addWidget(QtWidgets.QLabel("Prüfabstand:"), 0, 0)
        g.addWidget(self.dist, 0, 1)
        g.addWidget(self.reverse, 1, 0, 1, 2)
        lay.addWidget(box)

        # Stapel
        box = QtWidgets.QGroupBox("Unter dem Kopf (von der Fläche aus)")
        bl = QtWidgets.QVBoxLayout(box)
        self.head = StackEditor(G.washerTypes() + G.nutTypes())
        self.head.setTypes(d.HeadSide)
        bl.addWidget(self.head)
        lay.addWidget(box)
        box = QtWidgets.QGroupBox("Mutterseite (von der Fläche aus)")
        bl = QtWidgets.QVBoxLayout(box)
        self.nut = StackEditor(G.washerTypes() + G.nutTypes())
        self.nut.setTypes(d.NutSide)
        bl.addWidget(self.nut)
        lay.addWidget(box)

        # Bohrung
        box = QtWidgets.QGroupBox("Bohrung")
        g = QtWidgets.QGridLayout(box)
        self.holes = QtWidgets.QCheckBox("Bohrungen in die Teile schneiden")
        self.holes.setChecked(d.MakeHoles)
        self.clearance = QtWidgets.QComboBox()
        self.clearance.addItems(G.CLEARANCES)
        self.clearance.setCurrentText(d.HoleClearance)
        g.addWidget(self.holes, 0, 0, 1, 2)
        g.addWidget(QtWidgets.QLabel("Durchgangsloch ISO 273:"), 1, 0)
        g.addWidget(self.clearance, 1, 1)
        lay.addWidget(box)

        self.lblStatus = QtWidgets.QLabel()
        self.lblStatus.setWordWrap(True)
        lay.addWidget(self.lblStatus)
        lay.addStretch(1)

        self._setType(d.ScrewType, d.Diameter)
        self.timer = QtCore.QTimer()
        self.timer.setSingleShot(True)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.apply)

        for w in (self.offX, self.offY, self.angle, self.protrusion, self.dist):
            w.valueChanged.connect(self.schedule)
        self.cbType.currentIndexChanged.connect(self.typeChanged)
        self.cbDia.currentIndexChanged.connect(self.schedule)
        self.reverse.toggled.connect(self.schedule)
        self.holes.toggled.connect(self.schedule)
        self.clearance.currentIndexChanged.connect(self.schedule)
        self.head.changed.connect(self.schedule)
        self.nut.changed.connect(self.schedule)

        self.placer = Placer(self.data, self.placed)
        self.refresh()

    # -- Werte --------------------------------------------------------------

    def _setType(self, ftype, diam):
        self.busy = True
        i = self.cbType.findData(ftype)
        self.cbType.setCurrentIndex(max(i, 0))
        self.cbDia.clear()
        ftype = self.cbType.currentData()
        for dd in G.diameters(ftype):
            self.cbDia.addItem(dd)
        dd = G.closestDiameter(ftype, diam) or ""
        self.cbDia.setCurrentText(dd)
        self.busy = False

    def typeChanged(self):
        if self.busy:
            return
        self._setType(self.cbType.currentData(), self.cbDia.currentText())
        self.schedule()

    def schedule(self, *args):
        if not self.busy:
            self.timer.start()

    def apply(self, refresh=False):
        d = self.data
        G.setScrewType(d, self.cbType.currentData(), self.cbDia.currentText())
        d.OffsetX = self.offX.value()
        d.OffsetY = self.offY.value()
        d.Angle = self.angle.value()
        d.Protrusion = self.protrusion.value()
        d.CheckingDistance = self.dist.value()
        d.Reverse = self.reverse.isChecked()
        d.HeadSide = self.head.types()
        d.NutSide = self.nut.types()
        d.MakeHoles = self.holes.isChecked()
        d.HoleClearance = self.clearance.currentText()
        try:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            G.rebuild(self.part, refresh=refresh)
        except Exception as e:
            App.Console.PrintError("Garnitur: {}\n".format(e))
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.refresh()

    def refresh(self):
        d = self.data
        txt = "Fläche: {}".format(d.FaceSub or "–")
        if d.PointSub:
            txt += "\nStartpunkt: " + d.PointSub
        if d.DirectionSub:
            txt += "\nRichtung: " + d.DirectionSub
        self.lblRef.setText(txt)
        self.lblResult.setText(
            "Klemmlänge {} mm  →  Länge {} mm\nGeklemmt: {}".format(
                _fmt(d.ClampLength.Value), d.ScrewLength or "?", ", ".join(d.ClampedParts) or "–"
            )
        )
        self.lblStatus.setText(d.Status)
        if not self.placer.active:
            self.placer.showCurrent()

    def takeSelection(self):
        root, face, point, edge = selectionRefs()
        if not face:
            QtWidgets.QMessageBox.information(self.form, "Garnitur", "Bitte eine ebene Fläche wählen.")
            return
        d = self.data
        d.FaceRoot, d.FaceSub, d.PointSub, d.DirectionSub = root, face, point, edge
        self.busy = True
        self.offX.setValue(0)
        self.offY.setValue(0)
        self.busy = False
        self.apply(refresh=True)

    # -- direkte Platzierung --------------------------------------------------

    def togglePlace(self, on):
        if on:
            self.placer.start()
        else:
            self.placer.stop()
            self.placer.showCurrent()

    def placed(self, point):
        self.btnPlace.blockSignals(True)
        self.btnPlace.setChecked(False)
        self.btnPlace.blockSignals(False)
        if point is not None:
            x, y = G.offsetsFromPoint(self.data, point)
            self.busy = True
            self.offX.setValue(x)
            self.offY.setValue(y)
            self.busy = False
            self.apply()
        else:
            self.placer.showCurrent()

    # -- Dialog ----------------------------------------------------------------

    def getStandardButtons(self):
        return QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel

    def _close(self):
        self.timer.stop()
        self.placer.remove()
        Gui.Control.closeDialog()

    def accept(self):
        if self.timer.isActive():
            self.timer.stop()
            self.apply()
        self._close()
        self.doc.commitTransaction()
        return True

    def reject(self):
        self._close()
        self.doc.abortTransaction()
        self.doc.recompute()
        return True


# ---------------------------------------------------------------------------
# Befehl
# ---------------------------------------------------------------------------


class CommandGarnitur:
    def GetResources(self):
        return {
            "Pixmap": icon("Garnitur.svg"),
            "MenuText": "Garnitur einfügen",
            "ToolTip": (
                "Schraubengarnitur auf einer Fläche: Schraube, Scheiben, Mutter(n).\n"
                "Länge und Bohrungen werden automatisch ermittelt.\n"
                "Auswahl: ebene Fläche, optional eine Ecke (Startpunkt) und eine Kante (Richtung)."
            ),
        }

    def IsActive(self):
        return App.ActiveDocument is not None and not Gui.Control.activeDialog()

    def Activated(self):
        root, face, point, edge = selectionRefs()
        if not face:
            QtWidgets.QMessageBox.information(
                Gui.getMainWindow(),
                "Garnitur",
                "Bitte zuerst eine ebene Fläche wählen.\n"
                "Optional zusätzlich eine Ecke (Startpunkt) und eine Kante (Richtung).",
            )
            return
        doc = App.ActiveDocument
        doc.openTransaction("Garnitur einfügen")
        try:
            part = G.create(doc, root, face, point, edge)
        except Exception as e:
            doc.abortTransaction()
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(), "Garnitur", str(e))
            return
        Gui.Selection.clearSelection()
        Gui.Control.showDialog(TaskGarnitur(part, created=True))


def register():
    if CMD not in Gui.listCommands():
        Gui.addCommand(CMD, CommandGarnitur())


def registerInFasteners(fc):
    """Von FstHook aufgerufen: Befehl in die Fasteners-Werkzeugleiste 'FS Commands'."""
    register()
    import FastenerBase

    FastenerBase.FSCommands.append(CMD, "command")
