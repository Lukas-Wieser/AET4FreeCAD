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


PLANE_COLOR = (0.95, 0.55, 0.05)


def mirrorPlaneNode(base, normal, half):
    """Spiegelebene als halbdurchsichtiges Quadrat mit Rand und Normalenpfeil."""
    n = App.Vector(normal)
    n = n.normalize() if n.Length > 1e-12 else App.Vector(1, 0, 0)
    rot = App.Rotation(App.Vector(0, 0, 1), n)
    u = rot.multVec(App.Vector(1, 0, 0)) * half
    v = rot.multVec(App.Vector(0, 1, 0)) * half
    corners = [base + u + v, base - u + v, base - u - v, base + u - v]
    pts = [(p.x, p.y, p.z) for p in corners]

    sep = coin.SoSeparator()
    # Flaeche (beidseitig, halbdurchsichtig)
    face = coin.SoSeparator()
    hints = coin.SoShapeHints()
    hints.vertexOrdering = coin.SoShapeHints.UNKNOWN_ORDERING
    mat = coin.SoMaterial()
    mat.diffuseColor.setValue(*PLANE_COLOR)
    mat.emissiveColor.setValue(*[c * 0.4 for c in PLANE_COLOR])
    mat.transparency.setValue(0.75)
    co = coin.SoCoordinate3()
    co.point.setValues(0, 4, pts)
    fs = coin.SoFaceSet()
    fs.numVertices.setValue(4)
    for node in (hints, mat, co, fs):
        face.addChild(node)
    sep.addChild(face)
    # Rand
    edge = coin.SoSeparator()
    ds = coin.SoDrawStyle()
    ds.lineWidth = 2
    col = coin.SoBaseColor()
    col.rgb.setValue(*PLANE_COLOR)
    co2 = coin.SoCoordinate3()
    co2.point.setValues(0, 5, pts + [pts[0]])
    ls = coin.SoLineSet()
    ls.numVertices.setValue(5)
    for node in (ds, col, co2, ls):
        edge.addChild(node)
    sep.addChild(edge)
    # Normale
    import DofGlyphs

    sep.addChild(DofGlyphs.line(base, base + n * half * 0.5, PLANE_COLOR))
    return sep


def _solidLine(pts, color, width=2):
    sep = coin.SoSeparator()
    ds = coin.SoDrawStyle()
    ds.lineWidth = width
    col = coin.SoBaseColor()
    col.rgb.setValue(*color)
    co = coin.SoCoordinate3()
    co.point.setValues(0, len(pts), [(p.x, p.y, p.z) for p in pts])
    ls = coin.SoLineSet()
    ls.numVertices.setValue(len(pts))
    for node in (ds, col, co, ls):
        sep.addChild(node)
    return sep


def _arrowHead(tip, direction, size, color):
    """Pfeilspitze (Kegel) an tip in Richtung direction."""
    sep = coin.SoSeparator()
    tr = coin.SoTransform()
    d = App.Vector(direction)
    d = d.normalize() if d.Length > 1e-12 else App.Vector(1, 0, 0)
    base = tip - d * (size * 0.5)
    tr.translation.setValue(base.x, base.y, base.z)
    q = App.Rotation(App.Vector(0, 1, 0), d).Q
    tr.rotation.setValue(coin.SbRotation(q[0], q[1], q[2], q[3]))
    mat = coin.SoMaterial()
    mat.diffuseColor.setValue(*color)
    mat.emissiveColor.setValue(*[c * 0.5 for c in color])
    cone = coin.SoCone()
    cone.bottomRadius = size * 0.3
    cone.height = size
    for node in (tr, mat, cone):
        sep.addChild(node)
    return sep


def patternNode(pat, c, size):
    """Anordnen: Richtungen/Achse und die Lagen der Kopien (Mittelpunkte).

    c: Mitte des Originals (System der Baugruppe), size: Groesse der Symbole."""
    import math

    import DofGlyphs

    sep = coin.SoSeparator()
    pts = [c]
    head = size * 0.25
    dot = size * 0.05
    if pat.PatternType == "Rechteck":
        dirs = []
        for d, n, s in ((pat.Dir1, pat.Count1, pat.Spacing1.Value), (pat.Dir2, pat.Count2, pat.Spacing2.Value)):
            d = App.Vector(d)
            d = d.normalize() if d.Length > 1e-12 else App.Vector(1, 0, 0)
            dirs.append((d, max(1, n), s))
        (d1, n1, s1), (d2, n2, s2) = dirs
        pts = [c + d1 * (i * s1) + d2 * (j * s2) for j in range(n2) for i in range(n1)]
        for d, n, s in dirs:
            if n > 1 and abs(s) > 1e-9:
                end = c + d * ((n - 1) * s)
                sep.addChild(_solidLine([c, end], PLANE_COLOR, 3))
                sep.addChild(_arrowHead(end, d * (1 if s > 0 else -1), head, PLANE_COLOR))
    elif pat.PatternType == "Radial":
        axis = App.Vector(pat.AxisDir)
        axis = axis.normalize() if axis.Length > 1e-12 else App.Vector(0, 0, 1)
        a0 = App.Vector(pat.AxisBase)
        foot = a0 + axis * (c - a0).dot(axis)  # Achspunkt auf Hoehe des Originals
        sep.addChild(_solidLine([foot - axis * size, foot + axis * size], PLANE_COLOR, 3))
        sep.addChild(_arrowHead(foot + axis * size, axis, head, PLANE_COLOR))
        n = max(1, pat.RadialCount)
        total = pat.RadialAngle.Value
        step = total / n if abs(abs(total) - 360.0) < 1e-9 else total / max(1, n - 1)
        span = step * (n - 1)

        def rot(p, ang):
            return foot + App.Rotation(axis, ang).multVec(p - foot)

        pts = [rot(c, step * k) for k in range(n)]
        if (c - foot).Length > 1e-6 and abs(span) > 1e-9:
            seg = max(8, int(abs(span) / 5))
            arc = [rot(c, span * t / seg) for t in range(seg + 1)]
            sep.addChild(_solidLine(arc, PLANE_COLOR, 2))
            tang = axis.cross(arc[-1] - foot) * (1 if span > 0 else -1)
            sep.addChild(_arrowHead(arc[-1], tang, head, PLANE_COLOR))
            sep.addChild(DofGlyphs.line(foot, c, PLANE_COLOR))
    for k, p in enumerate(pts):
        sep.addChild(DofGlyphs.sphere(p, dot * (1.6 if k == 0 else 1.0), PLANE_COLOR))
    return sep


class ViewProviderDofPattern:
    """Sichtbar: Spiegelebene bzw. Richtungen/Drehachse und Lagen der Kopien.
    Standardmaessig ausgeblendet."""

    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object
        self.root = coin.SoSeparator()
        vobj.addDisplayMode(self.root, "Standard")

    def redraw(self):
        root = getattr(self, "root", None)
        pat = getattr(self, "Object", None)
        if root is None or pat is None:
            return
        root.removeAllChildren()
        try:
            if not pat.ViewObject.Visibility:
                return
            src = pat.Source
            if src is None:
                return
            import Part

            bb = Part.getShape(src).BoundBox
            asm = DofCore.getAssembly(pat)
            if asm is not None:  # Bauteilform global, Ebene im System der Baugruppe
                c = asm.getGlobalPlacement().inverse().multVec(bb.Center)
            else:
                c = bb.Center
            if pat.PatternType != "Spiegeln":
                top = coin.SoAnnotation()  # vor den Bauteilen, sonst in ihnen verdeckt
                top.addChild(patternNode(pat, c, max(10.0, bb.DiagonalLength * 0.6)))
                root.addChild(top)
                return
            n = App.Vector(pat.PlaneNormal)
            n = n.normalize() if n.Length > 1e-12 else App.Vector(1, 0, 0)
            base = App.Vector(pat.PlaneBase)
            # Ebene dort zeigen, wo Original und Spiegelbild sind (Lotfusspunkt)
            foot = c - n * (c - base).dot(n)
            half = max(10.0, bb.DiagonalLength * 0.6)
            root.addChild(mirrorPlaneNode(foot, n, half))
        except Exception:
            root.removeAllChildren()

    def onChanged(self, vobj, prop):
        if prop == "Visibility":
            self.redraw()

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
        if prop in ("PlaneBase", "PlaneNormal", "Source", "PatternType", "Copies", "SourceKey",
                    "Dir1", "Dir2", "Count1", "Count2", "Spacing1", "Spacing2",
                    "AxisBase", "AxisDir", "RadialCount", "RadialAngle"):
            self.redraw()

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
