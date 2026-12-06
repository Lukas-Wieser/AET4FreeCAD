# SPDX-License-Identifier: MIT
"""Muster (Rechteck, Radial, Spiegeln): Panel, View-Provider, Befehle."""

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets
from pivy import coin

import JointObject
import UtilsAssembly

import DofCore
import DofPattern as P
from DofGui import icon, refText

ICON = {"Rechteck": "PatternRect.svg", "Radial": "PatternRadial.svg", "Spiegeln": "Mirror.svg"}

AXIS_CHOICES = [
    ("+X", App.Vector(1, 0, 0)),
    ("−X", App.Vector(-1, 0, 0)),
    ("+Y", App.Vector(0, 1, 0)),
    ("−Y", App.Vector(0, -1, 0)),
    ("+Z", App.Vector(0, 0, 1)),
    ("−Z", App.Vector(0, 0, -1)),
]
FROM_SEL = "aus Auswahl …"


def startEditPattern(pat):
    if Gui.Control.activeDialog():
        App.Console.PrintWarning("Muster: Erst den offenen Aufgabendialog schliessen.\n")
        return True
    assembly = DofCore.getAssembly(pat)
    if assembly is not None:
        Gui.Control.showDialog(TaskPattern(assembly, pat.PatternType, pat))
    return True


class ViewProviderDofPattern:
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
        return icon(ICON.get(getattr(self.Object, "PatternType", "Rechteck"), "PatternRect.svg"))

    def doubleClicked(self, vobj):
        return startEditPattern(vobj.Object)

    def setupContextMenu(self, vobj, menu):
        a = menu.addAction("Muster bearbeiten")
        a.triggered.connect(lambda: startEditPattern(vobj.Object))

    def updateData(self, obj, prop):
        if prop == "Joints":
            for j in obj.Joints:
                if j is not None:
                    DofCore.hideInTree(j)

    def onDelete(self, vobj, subelements):
        pat = vobj.Object
        doc = pat.Document
        for j in list(pat.Joints):
            if j is not None:
                DofCore.deleteDofJoint(j)
        for c in list(pat.Copies):
            if c is not None:
                doc.removeObject(c.Name)
        if pat.MirrorShape is not None:
            doc.removeObject(pat.MirrorShape.Name)
        return True

    def dumps(self):
        return None

    def loads(self, state):
        return None


def firstComponent(assembly):
    for sel in Gui.Selection.getSelectionEx("*", 0):
        subs = sel.SubElementNames or [""]
        for sub in subs:
            part, _ = UtilsAssembly.getComponentReference(assembly, sel.Object, sub)
            if part is not None:
                return part
    return None


def lastSelectedRef(assembly):
    last = None
    for sel in Gui.Selection.getSelectionEx("*", 0):
        for sub in sel.SubElementNames:
            part, new_sub = UtilsAssembly.getComponentReference(assembly, sel.Object, sub)
            if part is not None:
                last = [part, [new_sub, new_sub]]
    return last


class TaskPattern:
    def __init__(self, assembly, ptype, pat=None):
        self.assembly = assembly
        self.doc = assembly.Document
        self.ptype = ptype
        self.pat = pat
        self.busy = False
        self.waitFor = None  # 'dir1' | 'dir2' | 'axis' | 'plane'
        self.doc.openTransaction(
            ("Muster bearbeiten" if pat else P.TYPE_LABEL[ptype] + " erstellen")
        )

        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle(P.TYPE_LABEL[ptype])
        self.form.setWindowIcon(QtGui.QIcon(icon(ICON[ptype])))
        lay = QtWidgets.QVBoxLayout(self.form)

        srcBox = QtWidgets.QGroupBox("Bauteil")
        sl = QtWidgets.QVBoxLayout(srcBox)
        self.lblSrc = QtWidgets.QLabel()
        self.lblSrc.setWordWrap(True)
        sl.addWidget(self.lblSrc)
        lay.addWidget(srcBox)

        self.paramBox = QtWidgets.QGroupBox("Einstellungen")
        g = QtWidgets.QGridLayout(self.paramBox)
        loader = Gui.UiLoader()

        def qspin(unit, minimum, maximum):
            sp = loader.createWidget("Gui::QuantitySpinBox")
            sp.setProperty("unit", unit)
            sp.setProperty("minimum", minimum)
            sp.setProperty("maximum", maximum)
            return sp

        def axisCombo():
            cb = QtWidgets.QComboBox()
            for t, _v in AXIS_CHOICES:
                cb.addItem(t)
            cb.addItem(FROM_SEL)
            return cb

        self.widgets = {}
        row = 0
        if ptype == "Rechteck":
            for i in (1, 2):
                g.addWidget(QtWidgets.QLabel("<b>Richtung {}</b>".format(i)), row, 0, 1, 2)
                row += 1
                cb = axisCombo()
                cb.activated.connect(lambda idx, i=i: self.onAxisCombo("dir%d" % i, idx))
                g.addWidget(QtWidgets.QLabel("Richtung:"), row, 0)
                g.addWidget(cb, row, 1)
                row += 1
                n = QtWidgets.QSpinBox()
                n.setRange(1, 999)
                n.valueChanged.connect(lambda v, i=i: self.onInt("Count%d" % i, v))
                g.addWidget(QtWidgets.QLabel("Anzahl (inkl. Original):"), row, 0)
                g.addWidget(n, row, 1)
                row += 1
                sp = qspin("mm", -1.0e7, 1.0e7)
                sp.valueChanged.connect(lambda _q, i=i: self.onQty("Spacing%d" % i))
                g.addWidget(QtWidgets.QLabel("Abstand:"), row, 0)
                g.addWidget(sp, row, 1)
                row += 1
                self.widgets["dir%d" % i] = cb
                self.widgets["Count%d" % i] = n
                self.widgets["Spacing%d" % i] = sp
        elif ptype == "Radial":
            cb = QtWidgets.QComboBox()
            cb.addItems(
                [
                    "Z durch Bauteilmitte",
                    "X durch Bauteilmitte",
                    "Y durch Bauteilmitte",
                    FROM_SEL,
                ]
            )
            cb.activated.connect(self.onRadialAxis)
            g.addWidget(QtWidgets.QLabel("Drehachse:"), row, 0)
            g.addWidget(cb, row, 1)
            row += 1
            self.lblAxis = QtWidgets.QLabel()
            g.addWidget(self.lblAxis, row, 0, 1, 2)
            row += 1
            n = QtWidgets.QSpinBox()
            n.setRange(1, 999)
            n.valueChanged.connect(lambda v: self.onInt("RadialCount", v))
            g.addWidget(QtWidgets.QLabel("Anzahl (inkl. Original):"), row, 0)
            g.addWidget(n, row, 1)
            row += 1
            sp = qspin("deg", -360.0, 360.0)
            sp.valueChanged.connect(lambda _q: self.onQty("RadialAngle"))
            g.addWidget(QtWidgets.QLabel("Gesamtwinkel:"), row, 0)
            g.addWidget(sp, row, 1)
            row += 1
            self.widgets["axis"] = cb
            self.widgets["RadialCount"] = n
            self.widgets["RadialAngle"] = sp
        else:
            cb = QtWidgets.QComboBox()
            cb.addItems(
                [
                    "YZ-Ebene durch Bauteilmitte",
                    "XZ-Ebene durch Bauteilmitte",
                    "XY-Ebene durch Bauteilmitte",
                    FROM_SEL,
                ]
            )
            cb.activated.connect(self.onMirrorPlane)
            g.addWidget(QtWidgets.QLabel("Spiegelebene:"), row, 0)
            g.addWidget(cb, row, 1)
            row += 1
            self.lblPlane = QtWidgets.QLabel()
            self.lblPlane.setWordWrap(True)
            g.addWidget(self.lblPlane, row, 0, 1, 2)
            row += 1
            hint = QtWidgets.QLabel(
                "Die Spiegelung entsteht als eigenes, gespiegeltes Bauteil. Bewegt sich "
                "das Original, wird nach dem Neuberechnen automatisch neu gespiegelt."
            )
            hint.setWordWrap(True)
            g.addWidget(hint, row, 0, 1, 2)
            row += 1
            self.widgets["plane"] = cb
        lay.addWidget(self.paramBox)

        self.chkGarn = QtWidgets.QCheckBox("Garnituren mitkopieren")
        self.chkGarn.setToolTip(
            "Garnituren auf dem Original (auch später hinzugefügte) bekommen auf jeder\n"
            "Kopie eine passende Garnitur. Bohrungen entstehen dabei nur einmal."
        )
        self.chkGarn.setChecked(bool(getattr(self.pat, "IncludeGarnituren", True)))
        self.chkGarn.toggled.connect(self.onIncludeGarn)
        lay.addWidget(self.chkGarn)

        self.lblWait = QtWidgets.QLabel()
        self.lblWait.setWordWrap(True)
        self.lblWait.setStyleSheet("color:#c80")
        lay.addWidget(self.lblWait)
        self.info = QtWidgets.QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        lay.addStretch(1)

        UtilsAssembly.setJointsPickableState(self.doc, False)
        if self.pat is None:
            src = firstComponent(self.assembly)
            if src is not None:
                self.createPattern(src)
        Gui.Selection.clearSelection()
        Gui.Selection.addSelectionGate(
            JointObject.MakeJointSelGate(self, self.assembly), Gui.Selection.ResolveMode.NoResolve
        )
        Gui.Selection.addObserver(self, Gui.Selection.ResolveMode.NoResolve)
        self.refreshUi()

    # -- Auswahl ----------------------------------------------------------------

    def addSelection(self, doc, obj, sub, pnt):
        QtCore.QTimer.singleShot(0, self.onSelection)

    def onSelection(self):
        if self.busy or self.form is None:
            return
        if self.pat is None:
            src = firstComponent(self.assembly)
            if src is not None:
                self.createPattern(src)
                self.busy = True
                Gui.Selection.clearSelection()
                self.busy = False
                self.update()
            return
        if self.waitFor is None:
            return
        ref = lastSelectedRef(self.assembly)
        if ref is None:
            return
        try:
            base, z = P.elementAxis(ref)
        except Exception as e:
            App.Console.PrintWarning("Muster: Element nicht nutzbar: {}\n".format(e))
            return
        w = self.waitFor
        self.waitFor = None
        if w in ("dir1", "dir2"):
            setattr(self.pat, "Dir" + w[-1], z)
        elif w == "axis":
            self.pat.AxisBase = base
            self.pat.AxisDir = z
            self.axisText = refText(ref)
        elif w == "plane":
            self.pat.PlaneBase = base
            self.pat.PlaneNormal = z
            self.planeText = refText(ref)
        self.busy = True
        Gui.Selection.clearSelection()
        self.busy = False
        self.update()

    def createPattern(self, src):
        self.pat = P.createPattern(self.assembly, src, self.ptype)
        if hasattr(self.pat, "IncludeGarnituren"):
            self.pat.IncludeGarnituren = self.chkGarn.isChecked()
        if self.ptype == "Spiegeln":
            self.setMirrorPlane(0)

    # -- Einstellungen ----------------------------------------------------------

    def onAxisCombo(self, key, idx):
        if self.busy or self.pat is None:
            return
        if idx >= len(AXIS_CHOICES):
            self.waitFor = key
            self.refreshUi()
            return
        setattr(self.pat, "Dir" + key[-1], AXIS_CHOICES[idx][1])
        self.update()

    def _center(self):
        return self.pat.Source.Shape.BoundBox.Center

    def onRadialAxis(self, idx):
        if self.busy or self.pat is None:
            return
        if idx == 3:
            self.waitFor = "axis"
            self.refreshUi()
            return
        self.pat.AxisBase = self._center()
        self.pat.AxisDir = [App.Vector(0, 0, 1), App.Vector(1, 0, 0), App.Vector(0, 1, 0)][idx]
        self.axisText = None
        self.update()

    def setMirrorPlane(self, idx):
        self.pat.PlaneBase = self._center()
        self.pat.PlaneNormal = [App.Vector(1, 0, 0), App.Vector(0, 1, 0), App.Vector(0, 0, 1)][idx]
        self.planeText = None

    def onMirrorPlane(self, idx):
        if self.busy or self.pat is None:
            return
        if idx == 3:
            self.waitFor = "plane"
            self.refreshUi()
            return
        self.setMirrorPlane(idx)
        self.update()

    def onIncludeGarn(self, on):
        if self.busy or self.pat is None or not hasattr(self.pat, "IncludeGarnituren"):
            return
        self.pat.IncludeGarnituren = bool(on)
        self.update()

    def onInt(self, prop, v):
        if self.busy or self.pat is None:
            return
        setattr(self.pat, prop, v)
        self.update()

    def onQty(self, prop):
        if self.busy or self.pat is None:
            return
        setattr(self.pat, prop, self.widgets[prop].property("rawValue"))
        self.update()

    # -- Ablauf -----------------------------------------------------------------

    def update(self):
        if self.pat is None:
            return
        try:
            P.syncPattern(self.pat)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self.form, "Muster", str(e))
        self.doc.recompute()
        try:
            self.assembly.solve()
        except Exception as e:
            App.Console.PrintWarning("Muster: Solver: {}\n".format(e))
        self.refreshUi()

    def refreshUi(self):
        if self.form is None:
            return
        self.busy = True
        try:
            pat = self.pat
            if pat is None:
                self.lblSrc.setText("Bauteil auswählen, das kopiert werden soll (3D-Ansicht oder Baum).")
                self.paramBox.setEnabled(False)
                self.info.setText("")
            else:
                self.lblSrc.setText("<b>{}</b>".format(pat.Source.Label))
                self.paramBox.setEnabled(True)
                if self.ptype == "Rechteck":
                    for i in (1, 2):
                        d = getattr(pat, "Dir%d" % i)
                        cb = self.widgets["dir%d" % i]
                        idx = len(AXIS_CHOICES)
                        for k, (_t, v) in enumerate(AXIS_CHOICES):
                            if (v - d).Length < 1e-6:
                                idx = k
                        if self.waitFor != "dir%d" % i:
                            cb.setCurrentIndex(idx)
                        self.widgets["Count%d" % i].setValue(getattr(pat, "Count%d" % i))
                        self.widgets["Spacing%d" % i].setProperty(
                            "rawValue", getattr(pat, "Spacing%d" % i).Value
                        )
                elif self.ptype == "Radial":
                    self.widgets["RadialCount"].setValue(pat.RadialCount)
                    self.widgets["RadialAngle"].setProperty("rawValue", pat.RadialAngle.Value)
                    t = getattr(self, "axisText", None)
                    self.lblAxis.setText("Achse: " + t if t else "")
                else:
                    t = getattr(self, "planeText", None)
                    self.lblPlane.setText("Ebene: " + t if t else "")
                self.info.setText("{} Kopie(n) als eigene Bauteile, fest an <b>{}</b> gebunden.".format(
                    len(pat.Copies), pat.Source.Label))
            what = {
                "dir1": "eine Kante oder Fläche für Richtung 1",
                "dir2": "eine Kante oder Fläche für Richtung 2",
                "axis": "eine Kante, Zylinderfläche oder Achse als Drehachse",
                "plane": "eine ebene Fläche oder Ebene als Spiegelebene",
            }.get(self.waitFor)
            self.lblWait.setText("Jetzt {} auswählen …".format(what) if what else "")
        finally:
            self.busy = False

    def getStandardButtons(self):
        return QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel

    def _cleanup(self):
        try:
            Gui.Selection.removeObserver(self)
        except Exception:
            pass
        Gui.Selection.removeSelectionGate()
        self.busy = True
        Gui.Selection.clearSelection()
        UtilsAssembly.setJointsPickableState(self.doc, True)
        self.form = None

    def accept(self):
        if self.pat is None:
            QtWidgets.QMessageBox.information(self.form, "Muster", "Bitte zuerst ein Bauteil auswählen.")
            return False
        self._cleanup()
        try:
            P.syncPattern(self.pat)  # Spiegeln: neu spiegeln
        except Exception as e:
            App.Console.PrintError("Muster: {}\n".format(e))
        self.doc.recompute()
        try:
            self.assembly.solve()
        except Exception:
            pass
        self.doc.commitTransaction()
        Gui.Control.closeDialog()
        return True

    def reject(self):
        self._cleanup()
        self.doc.abortTransaction()
        self.doc.recompute()
        try:
            self.assembly.solve()
        except Exception:
            pass
        Gui.Control.closeDialog()
        return True


class _PatternCommand:
    def __init__(self, ptype, text, tip):
        self.ptype, self.text, self.tip = ptype, text, tip

    def GetResources(self):
        return {"Pixmap": icon(ICON[self.ptype]), "MenuText": self.text, "ToolTip": self.tip}

    def IsActive(self):
        return UtilsAssembly.activeAssembly() is not None and not Gui.Control.activeDialog()

    def Activated(self):
        assembly = UtilsAssembly.activeAssembly()
        if assembly is not None:
            Gui.Control.showDialog(TaskPattern(assembly, self.ptype))


def register():
    Gui.addCommand(
        "DofJoint_PatternRect",
        _PatternCommand(
            "Rechteck",
            "Rechteck-Anordnung",
            "Bauteil in einer oder zwei Richtungen vervielfältigen (einzelne, gebundene Kopien).",
        ),
    )
    Gui.addCommand(
        "DofJoint_PatternRadial",
        _PatternCommand(
            "Radial",
            "Radial-Anordnung",
            "Bauteil um eine Achse vervielfältigen (einzelne, gebundene Kopien).",
        ),
    )
    Gui.addCommand(
        "DofJoint_Mirror",
        _PatternCommand(
            "Spiegeln",
            "Spiegeln",
            "Gespiegeltes Bauteil an einer Ebene erzeugen (eigenes, gebundenes Bauteil).",
        ),
    )
