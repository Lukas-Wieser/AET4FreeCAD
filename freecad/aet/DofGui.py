# SPDX-License-Identifier: MIT
"""DoF-Bindung: Oberflaeche (Befehle, Aufgabenpanel, View-Provider)."""

import math
import os

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets
from pivy import coin

import JointObject
import UtilsAssembly

from . import DofCore
from . import DofAnalysis
from . import DofGlyphs
from .AetI18n import ROOT, tr, trf

ICONS = os.path.join(ROOT, "icons")


def icon(name):
    return os.path.join(ICONS, name)


def padSpin(spin, left=4):
    """Innenabstand links wie bei Textfeldern und Gui::QuantitySpinBox
    (QSpinBox/QDoubleSpinBox haben in manchen Themes keinen)."""
    edit = spin.findChild(QtWidgets.QLineEdit)
    if edit is not None:
        edit.setTextMargins(left, 0, 0, 0)
    return spin


def quantitySpin(unit, minimum, maximum):
    """Gui::QuantitySpinBox anlegen.

    Aenderungen ueber textChanged verfolgen und den Wert aus "rawValue" lesen:
    das Signal valueChanged(Base::Quantity) laesst sich in PySide nach einem
    zuvor geschlossenen Dialog zeitweise nicht verbinden
    ("Signal source has been deleted").
    """
    sp = Gui.UiLoader().createWidget("Gui::QuantitySpinBox")
    sp.setProperty("unit", unit)
    sp.setProperty("minimum", minimum)
    sp.setProperty("maximum", maximum)
    return sp


AXIS_TEXT = {"x": "X", "y": "Y", "z": "Z"}
STATUS_TEXT = {
    "frei": tr("frei"),
    "gesperrt": tr("gesperrt"),
    "anderweitig": tr("schon durch andere Bindung gesperrt"),
}


def startEditDofJoint(dj):
    if Gui.Control.activeDialog():
        App.Console.PrintWarning(tr("DoF-Bindung: Erst den offenen Aufgabendialog schliessen.\n"))
        return True
    assembly = DofCore.getAssembly(dj)
    if assembly is None:
        return True
    Gui.Control.showDialog(TaskDofJoint(assembly, dj))
    return True


# ---------------------------------------------------------------------------
# View-Provider
# ---------------------------------------------------------------------------


AXIS_COLORS = ((0.90, 0.15, 0.10), (0.10, 0.70, 0.15), (0.15, 0.45, 0.95))  # x, y, z


def _axes(frame, size, width=3):
    """Koordinatensystem (x rot, y gruen, z blau) wie bei FreeCAD-Bindungen."""
    sep = coin.SoSeparator()
    ds = coin.SoDrawStyle()
    ds.lineWidth = width
    sep.addChild(ds)
    o = frame.Base
    for k, color in enumerate(AXIS_COLORS):
        e = App.Vector(0, 0, 0)
        e[k] = 1.0
        p = o + frame.Rotation.multVec(e) * size
        s = coin.SoSeparator()
        c = coin.SoBaseColor()
        c.rgb.setValue(*color)
        co = coin.SoCoordinate3()
        co.point.setValues(0, 2, [(o.x, o.y, o.z), (p.x, p.y, p.z)])
        ls = coin.SoLineSet()
        ls.numVertices.setValue(2)
        s.addChild(c)
        s.addChild(co)
        s.addChild(ls)
        sep.addChild(s)
    sep.addChild(DofGlyphs.sphere(o, size * 0.08, DofGlyphs.ORANGE))
    return sep


def markerSize(dj):
    parts = []
    for ref in (dj.Reference1, dj.Reference2):
        try:
            parts.append(UtilsAssembly.getMovingPart(ref))
        except Exception:
            pass
    bb = App.BoundBox()
    for p in parts:
        try:
            import Part

            sh = Part.getShape(p)
            if not sh.isNull():
                bb.add(sh.BoundBox)
        except Exception:
            pass
    if not bb.isValid():
        return 20.0
    return max(8.0, min(60.0, bb.DiagonalLength * 0.04))


def _circle(center, normal, radius, color, width=2):
    n = App.Vector(normal)
    n = n.normalize() if n.Length > 1e-12 else App.Vector(0, 0, 1)
    rot = App.Rotation(App.Vector(0, 0, 1), n)
    pts = []
    for k in range(41):
        a = 2 * math.pi * k / 40
        pts.append(center + rot.multVec(App.Vector(radius * math.cos(a), radius * math.sin(a), 0)))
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


def garniturNode(dj):
    """Haltebindung einer Garnitur: je Schraube die Achse durch das Klemmpaket
    und Ringe an Ober- und Unterseite (im Vordergrund). None, wenn keine Garnitur."""
    try:
        from . import FstGarnitur as G
    except ImportError:
        return None
    part = dj.Document.getObject(getattr(dj, G.HOLD_MARK, "") or "-")
    data = G.dataOf(part) if part is not None else None
    if data is None:
        return None
    frame = G.garniturFrame(data)
    asm = DofCore.getAssembly(dj)
    if asm is not None:
        frame = asm.getGlobalPlacement().inverse() * frame
    positions = G.boltPositions(data)
    clamps = list(getattr(data, "BoltClamps", []) or [])
    if len(clamps) != len(positions):
        clamps = [data.ClampLength.Value] * len(positions)
    r = max(1.0, data.HoleDiameter.Value / 2)
    z = frame.Rotation.multVec(App.Vector(0, 0, 1))
    top = coin.SoAnnotation()  # vor den Bauteilen, sonst im Blech verdeckt
    for (x, y), clamp in zip(positions, clamps):
        o = frame.multVec(App.Vector(x, y, 0))
        ext = max(clamp, 4 * r) * 0.35
        top.addChild(_solidAxis(o + z * ext, o - z * (clamp + ext)))
        top.addChild(_circle(o, z, r * 1.6, DofGlyphs.ORANGE))
        if clamp > 1e-6:
            top.addChild(_circle(o - z * clamp, z, r * 1.6, DofGlyphs.ORANGE))
    return top


def _solidAxis(p1, p2):
    sep = coin.SoSeparator()
    ds = coin.SoDrawStyle()
    ds.lineWidth = 3
    col = coin.SoBaseColor()
    col.rgb.setValue(*DofGlyphs.ORANGE)
    co = coin.SoCoordinate3()
    co.point.setValues(0, 2, [(p1.x, p1.y, p1.z), (p2.x, p2.y, p2.z)])
    ls = coin.SoLineSet()
    ls.numVertices.setValue(2)
    for node in (ds, col, co, ls):
        sep.addChild(node)
    return sep


class ViewProviderDofJoint:
    """Sichtbar: die beiden Koordinatensysteme der Bindung (wie FreeCAD-Bindungen).
    Standardmaessig ausgeblendet."""

    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object
        self.root = coin.SoSeparator()
        vobj.addDisplayMode(self.root, "Standard")

    def redraw(self):
        root = getattr(self, "root", None)
        obj = getattr(self, "Object", None)
        if root is None or obj is None:
            return
        root.removeAllChildren()
        try:
            vo = obj.ViewObject
            if not vo.Visibility:
                return
            # interne Bindungen (Muster, Garnitur-Kopien) stehen nicht im Baum und
            # lassen sich dort nicht ausblenden: nie zeichnen
            if hasattr(vo, "ShowInTree") and not vo.ShowInTree:
                return
            if DofCore.refLost(obj.Reference1) or DofCore.refLost(obj.Reference2):
                return
            g = garniturNode(obj)
            if g is not None:  # Haltebindung einer Garnitur: Schraubenachsen
                root.addChild(g)
                return
            f1, f2 = DofCore.frames(obj)
            asm = DofCore.getAssembly(obj)
            if asm is not None:  # Bindungen liegen im System der Baugruppe
                inv = asm.getGlobalPlacement().inverse()
                f1, f2 = inv * f1, inv * f2
            size = markerSize(obj)
            root.addChild(_axes(f1, size))
            root.addChild(_axes(f2, size * 0.7, width=2))
            if (f1.Base - f2.Base).Length > 1e-6:
                root.addChild(DofGlyphs.line(f1.Base, f2.Base, DofGlyphs.GREY))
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
        return icon("DofJoint.svg")

    def claimChildren(self):
        # Hilfsbindungen sind im Baum ausgeblendet (siehe DofCore.hideInTree)
        return []

    def updateData(self, obj, prop):
        if prop == "Helpers":
            for h in obj.Helpers:
                if h is not None:
                    DofCore.hideInTree(h)
        self.redraw()

    def doubleClicked(self, vobj):
        return startEditDofJoint(vobj.Object)

    def setupContextMenu(self, vobj, menu):
        action = menu.addAction(tr("DoF-Bindung bearbeiten"))
        action.triggered.connect(lambda: startEditDofJoint(vobj.Object))

    def startEdit(self, obj):
        return startEditDofJoint(obj)

    def onDelete(self, vobj, subelements):
        doc = vobj.Object.Document
        for h in list(vobj.Object.Helpers):
            if h is not None:
                doc.removeObject(h.Name)
        return True

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProviderDofHelper(JointObject.ViewProviderJoint):
    """Ansicht der Hilfsbindung; gespeichert als FreeCAD-Ansicht (ohne AET ladbar)."""

    def getIcon(self):
        return icon("DofHelper.svg")

    def doubleClicked(self, vobj):
        parent = getattr(vobj.Object, "DofParent", None)
        if parent is not None:
            return startEditDofJoint(parent)
        return True

    def setupContextMenu(self, vobj, menu):
        return

    def canDelete(self, _obj):
        return True


ViewProviderDofHelper.__module__ = "JointObject"
ViewProviderDofHelper.__name__ = ViewProviderDofHelper.__qualname__ = "ViewProviderJoint"


def _hookJointViewAttach():
    """Beim Oeffnen geladene FreeCAD-Ansicht einer Hilfsbindung zu ViewProviderDofHelper."""
    orig = JointObject.ViewProviderJoint.attach
    if getattr(orig, "_aetHook", False):
        return

    def attach(self, vobj):
        orig(self, vobj)
        try:
            if DofCore.isHelper(vobj.Object) and not isinstance(self, ViewProviderDofHelper):
                self.__class__ = ViewProviderDofHelper
        except Exception:
            pass

    attach._aetHook = True
    JointObject.ViewProviderJoint.attach = attach


_hookJointViewAttach()


# ---------------------------------------------------------------------------
# Auswahl
# ---------------------------------------------------------------------------


def refText(ref):
    if not ref:
        return "–"
    part = UtilsAssembly.getMovingPart(ref)
    sub = ref[1][0] if ref[1] else ""
    el = sub.rstrip(".").split(".")[-1] if sub else ""
    obj = None
    try:
        obj = UtilsAssembly.getObject(ref)
    except Exception:
        pass
    if sub.endswith(".") and obj is not None:
        el = obj.Label
    return "{}  ›  {}".format(part.Label if part else "?", el or tr("ganzes Bauteil"))


def selectedRefs(assembly):
    """Elemente der aktuellen Auswahl, je Bauteil das zuletzt gewaehlte, in Auswahlreihenfolge."""
    refs = []
    for sel in Gui.Selection.getSelectionEx("*", 0):
        for sub in sel.SubElementNames:
            part, new_sub = UtilsAssembly.getComponentReference(assembly, sel.Object, sub)
            if part is None:
                continue
            ref = [part, [new_sub, new_sub]]
            for i, r in enumerate(refs):
                if r[0] == part:
                    refs[i] = ref
                    break
            else:
                refs.append(ref)
    return refs


def sameRef(r1, r2):
    if not r1 or not r2:
        return False
    return r1[0] == r2[0] and list(r1[1])[:1] == list(r2[1])[:1]


def selectRef(assembly, ref):
    """Bezug in der 3D-Ansicht / im Baum auswaehlen."""
    if not ref or ref[0] is None:  # Bezug fehlt (z. B. Bauteil geloescht)
        return
    part, subs = ref[0], ref[1]
    sub = "{}.{}".format(part.Name, subs[0] if subs else "")
    try:
        Gui.Selection.addSelection(assembly.Document.Name, assembly.Name, sub)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Aufgabenpanel
# ---------------------------------------------------------------------------


class TaskDofJoint:
    """Erstellen und Bearbeiten einer DoF-Bindung.

    Die Elemente werden wie bei den FreeCAD-Bindungen per Auswahl bestimmt:
    das zuerst gewaehlte Element ist Element 1 (Bezugssystem).
    """

    def __init__(self, assembly, dj=None):
        self.assembly = assembly
        self.doc = assembly.Document
        self.dj = dj
        self.creating = dj is None
        self.busy = False
        self.status = {}
        self.selRefs = []
        self.doc.openTransaction(
            tr("DoF-Bindung erstellen") if self.creating else tr("DoF-Bindung bearbeiten")
        )

        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle(tr("DoF-Bindung"))
        self.form.setWindowIcon(QtGui.QIcon(icon("DofJoint.svg")))
        lay = QtWidgets.QVBoxLayout(self.form)

        # --- Bezug -----------------------------------------------------------
        refBox = QtWidgets.QGroupBox(tr("Ausgewählte Elemente"))
        rl = QtWidgets.QGridLayout(refBox)
        self.lblHint = QtWidgets.QLabel()
        self.lblHint.setWordWrap(True)
        rl.addWidget(self.lblHint, 0, 0, 1, 3)
        rl.addWidget(QtWidgets.QLabel(tr("<b>1</b> Bezug:")), 1, 0)
        self.lblRef1 = QtWidgets.QLabel()
        rl.addWidget(self.lblRef1, 1, 1)
        rl.addWidget(QtWidgets.QLabel("<b>2</b>"), 2, 0)
        self.lblRef2 = QtWidgets.QLabel()
        rl.addWidget(self.lblRef2, 2, 1)
        self.btnSwap = QtWidgets.QPushButton("⇅")
        self.btnSwap.setToolTip(tr("Element 1 und 2 tauschen"))
        self.btnSwap.setFixedWidth(32)
        self.btnSwap.clicked.connect(self.onSwap)
        rl.addWidget(self.btnSwap, 1, 2, 2, 1)
        self.axisCombo = QtWidgets.QComboBox()
        self.axisCombo.addItems([tr("Achsen von Bauteil 1"), tr("Achsen von Element 1")])
        self.axisCombo.currentIndexChanged.connect(self.onAxisMode)
        rl.addWidget(QtWidgets.QLabel(tr("Richtungen:")), 3, 0)
        rl.addWidget(self.axisCombo, 3, 1, 1, 2)
        lay.addWidget(refBox)

        # --- Freiheitsgrade ----------------------------------------------------
        self.dofBox = QtWidgets.QGroupBox(tr("Freiheitsgrade sperren"))
        g = QtWidgets.QGridLayout(self.dofBox)
        g.addWidget(QtWidgets.QLabel(tr("<b>Verschiebung</b>")), 0, 0)
        g.addWidget(QtWidgets.QLabel(tr("<b>Abstand</b>")), 0, 1)
        g.addWidget(QtWidgets.QLabel(tr("<b>Drehung</b>")), 0, 2)
        self.cbT, self.cbR, self.spin = {}, {}, {}
        for row, a in enumerate(DofCore.AXES, 1):
            cb = QtWidgets.QCheckBox(AXIS_TEXT[a])
            cb.toggled.connect(lambda on, a=a: self.onLockT(a, on))
            self.cbT[a] = cb
            sp = quantitySpin("mm", -1.0e7, 1.0e7)
            sp.textChanged.connect(lambda _t, a=a: self.onValue(a))
            self.spin[a] = sp
            cr = QtWidgets.QCheckBox(tr("um ") + AXIS_TEXT[a])
            cr.toggled.connect(lambda on, a=a: self.onLockR(a, on))
            self.cbR[a] = cr
            g.addWidget(cb, row, 0)
            g.addWidget(sp, row, 1)
            g.addWidget(cr, row, 2)
        btns = QtWidgets.QHBoxLayout()
        b1 = QtWidgets.QPushButton(tr("Aktuelle Lage übernehmen"))
        b1.setToolTip(tr("Abstände und Ausrichtung aus der momentanen Lage übernehmen"))
        b1.clicked.connect(self.onCapture)
        b2 = QtWidgets.QPushButton(tr("Ausrichtung auf 90° runden"))
        b2.clicked.connect(self.onSnap)
        btns.addWidget(b1)
        btns.addWidget(b2)
        g.addLayout(btns, 4, 0, 1, 3)
        hint = QtWidgets.QLabel(
            tr("In der 3D-Ansicht: <span style='color:#2b2'>grün</span> anklicken = sperren, "
            "<span style='color:#e33'>rot</span> anklicken = freigeben, "
            "<span style='color:#999'>grau</span> = schon durch andere Bindung gesperrt.")
        )
        hint.setWordWrap(True)
        g.addWidget(hint, 5, 0, 1, 3)
        lay.addWidget(self.dofBox)

        self.info = QtWidgets.QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        lay.addStretch(1)

        self.bindings = []
        self.overlay = DofGlyphs.Overlay(onPick=self.onGlyphPicked)

        # --- Auswahl wie bei den FreeCAD-Bindungen ---------------------------
        UtilsAssembly.setJointsPickableState(self.doc, False)
        Gui.Selection.clearSelection()
        if self.dj is not None:
            self.bindValues()
            self.busy = True
            selectRef(self.assembly, self.dj.Reference1)
            selectRef(self.assembly, self.dj.Reference2)
            self.busy = False
        self.selRefs = []
        Gui.Selection.addSelectionGate(
            JointObject.MakeJointSelGate(self, self.assembly), Gui.Selection.ResolveMode.NoResolve
        )
        Gui.Selection.addObserver(self, Gui.Selection.ResolveMode.NoResolve)
        Gui.Selection.setSelectionStyle(Gui.Selection.SelectionStyle.GreedySelection)

        if self.dj is None:
            # Vorauswahl uebernehmen (wurde vor dem Start getroffen)
            self.onSelectionChanged(initial=True)
        self.selRefs = selectedRefs(self.assembly)
        self.refreshUi()

    # -- Auswahl-Beobachter -------------------------------------------------

    def addSelection(self, doc, obj, sub, pnt):
        QtCore.QTimer.singleShot(0, self.onSelectionChanged)

    def removeSelection(self, doc, obj, sub):
        QtCore.QTimer.singleShot(0, self.onSelectionChanged)

    def setSelection(self, doc):
        QtCore.QTimer.singleShot(0, self.onSelectionChanged)

    def clearSelection(self, doc):
        QtCore.QTimer.singleShot(0, self.onSelectionChanged)

    def onSelectionChanged(self, initial=False):
        if self.busy or self.form is None:
            return
        refs = selectedRefs(self.assembly)
        self.selRefs = refs
        if len(refs) > 2:
            # wie bei FreeCAD: nur zwei Elemente
            refs = refs[:2]
        if len(refs) == 2:
            if self.dj is None:
                self.dj = DofCore.createDofJoint(self.assembly, refs[0], refs[1])
                self.doc.recompute()
                self.bindValues()
                self.apply()
                return
            if not (sameRef(refs[0], self.dj.Reference1) and sameRef(refs[1], self.dj.Reference2)):
                self.setRefs(refs[0], refs[1])
                return
        self.refreshUi()

    def setRefs(self, r1, r2):
        self.dj.Reference1 = r1
        self.dj.Reference2 = r2
        DofCore.captureCurrent(self.dj)  # nichts springt
        self.apply()

    def onSwap(self):
        if self.dj is None:
            return
        r1, r2 = self.dj.Reference1, self.dj.Reference2
        self.setRefs([r2[0], list(r2[1])], [r1[0], list(r1[1])])

    # -- Werte ----------------------------------------------------------------

    def bindValues(self):
        # Felder nur fuellen: textChanged darf hier kein apply() ausloesen.
        was_busy, self.busy = self.busy, True
        try:
            for a in DofCore.AXES:
                sp = self.spin[a]
                sp.setProperty("rawValue", getattr(self.dj, DofCore.vProp(a)).Value)
                b = Gui.ExpressionBinding(sp).bind(self.dj, DofCore.vProp(a))
                self.bindings.append(b)
        finally:
            self.busy = was_busy

    def onAxisMode(self, idx):
        if self.busy or self.dj is None:
            return
        DofCore.setAxisMode(self.dj, DofCore.AXIS_MODES[idx])
        DofCore.captureCurrent(self.dj)
        self.apply()

    def _hasExpression(self, prop):
        return any(p == prop for p, _e in self.dj.ExpressionEngine)

    def onLockT(self, a, on):
        if self.busy or self.dj is None:
            return
        if on and not self._hasExpression(DofCore.vProp(a)):
            DofCore.captureCurrent(self.dj, translations=True, rotation=False, axes=(a,))
        setattr(self.dj, DofCore.tProp(a), on)
        self.apply()

    def onLockR(self, a, on):
        if self.busy or self.dj is None:
            return
        anyR = any(getattr(self.dj, DofCore.rProp(b)) for b in DofCore.AXES)
        if on and not anyR:
            DofCore.captureCurrent(self.dj, translations=False, rotation=True)
        setattr(self.dj, DofCore.rProp(a), on)
        self.apply()

    def onValue(self, a):
        if self.busy or self.dj is None:
            return
        v = self.spin[a].property("rawValue")
        setattr(self.dj, DofCore.vProp(a), v)
        if getattr(self.dj, DofCore.tProp(a)):
            self.apply()

    def onCapture(self):
        if self.dj is None:
            return
        DofCore.captureCurrent(self.dj)
        self.apply()

    def onSnap(self):
        if self.dj is None:
            return
        rot = self.dj.LockedRotation.Rotation
        self.dj.LockedRotation = App.Placement(App.Vector(), DofCore.snapRotation(rot))
        self.apply()

    def onGlyphPicked(self, name):
        if self.dj is None:
            return
        kind, a = name[0], name[1]
        if self.status.get(name) == "anderweitig":
            return
        cb = self.cbT[a] if kind == "T" else self.cbR[a]
        cb.setChecked(not cb.isChecked())

    # -- Ablauf ---------------------------------------------------------------

    def apply(self):
        if self.dj is None:
            return
        try:
            DofCore.syncHelpers(self.dj)
        except Exception as e:
            QtWidgets.QMessageBox.warning(self.form, tr("DoF-Bindung"), str(e))
        self.doc.recompute()
        try:
            self.assembly.solve()
        except Exception as e:
            App.Console.PrintWarning(tr("DoF-Bindung: Solver: {}\n").format(e))
        self.refreshUi()

    def refreshUi(self):
        if self.form is None:
            return
        self.busy = True
        try:
            self._refreshRefs()
            if self.dj is None:
                self.dofBox.setEnabled(False)
                self.info.setText("")
                self.overlay.clear()
                return
            self.dofBox.setEnabled(True)
            self._refreshDofs()
        finally:
            self.busy = False
        self.drawGlyphs()

    def _refreshRefs(self):
        if self.dj is not None:
            r1, r2 = self.dj.Reference1, self.dj.Reference2
        else:
            r1 = self.selRefs[0] if len(self.selRefs) > 0 else None
            r2 = self.selRefs[1] if len(self.selRefs) > 1 else None
        self.lblRef1.setText(refText(r1))
        self.lblRef2.setText(refText(r2))
        self.btnSwap.setEnabled(self.dj is not None)
        n = len(self.selRefs)
        if self.dj is None:
            if n == 0:
                self.lblHint.setText(
                    tr("Zwei Elemente aus zwei Bauteilen auswählen (3D-Ansicht oder Baum): "
                    "Flächen, Kanten, Ecken, Ursprungsebenen, Ursprungspunkte, LCS. "
                    "Das erste ist das Bezugssystem.")
                )
            else:
                self.lblHint.setText(tr("Noch ein Element aus einem anderen Bauteil auswählen."))
        else:
            self.lblHint.setText(
                tr("Andere Elemente auswählen, um die Bindung umzuhängen "
                "(Auswahl leeren, dann zwei neue wählen).")
            )
        self.axisCombo.setEnabled(self.dj is not None)
        if self.dj is not None:
            self.axisCombo.setCurrentIndex(DofCore.AXIS_MODES.index(DofCore.axisMode(self.dj)))

    def _refreshDofs(self):
        try:
            self.status, doubled, unknown, _ = DofAnalysis.dofStatus(self.dj)
        except Exception as e:
            App.Console.PrintWarning(tr("DoF-Bindung: Analyse fehlgeschlagen: {}\n").format(e))
            self.status, doubled, unknown = {}, [], []
        for a in DofCore.AXES:
            for kind, cb, prop in (
                ("T", self.cbT[a], DofCore.tProp(a)),
                ("R", self.cbR[a], DofCore.rProp(a)),
            ):
                key = kind + a
                st = self.status.get(key, "frei")
                cb.setChecked(getattr(self.dj, prop))
                cb.setEnabled(st != "anderweitig" or getattr(self.dj, prop))
                tip = STATUS_TEXT.get(st, st)
                if key in doubled:
                    tip = tr("doppelt gesperrt – überbestimmt!")
                    cb.setStyleSheet("color:#e33; font-weight:bold")
                elif st == "anderweitig":
                    cb.setStyleSheet("color:#999")
                else:
                    cb.setStyleSheet("")
                cb.setToolTip(tip)
            self.spin[a].setProperty("rawValue", getattr(self.dj, DofCore.vProp(a)).Value)

        lines = []
        part2 = UtilsAssembly.getMovingPart(self.dj.Reference2)
        try:
            fr = DofAnalysis.partFreedom(self.assembly, part2)
            if fr["grounded"]:
                lines.append(tr("{} ist fixiert.").format(part2.Label))
            else:
                lines.append(
                    tr("Verbleibende Freiheitsgrade von <b>{}</b>: <b>{}</b> "
                    "({} Verschiebung(en), {} Drehung(en))").format(
                        part2.Label,
                        fr["count"],
                        len(fr["translations"]),
                        len(fr["rotations"]),
                    )
                )
        except Exception as e:
            lines.append(tr("Analyse nicht möglich: {}").format(e))
        if doubled:
            lines.append(
                tr("<span style='color:#e33'><b>Überbestimmt:</b> {} ist schon durch "
                "eine andere Bindung gesperrt.</span>").format(", ".join(doubled))
            )
        if unknown:
            lines.append(
                tr("<span style='color:#c80'>Nicht ausgewertet: {}</span>").format(
                    ", ".join(j.Label for j in unknown)
                )
            )
        self.info.setText("<br>".join(lines))

    def drawGlyphs(self):
        ov = self.overlay
        ov.clear()
        if self.dj is None:
            return
        try:
            f1, f2 = DofCore.frames(self.dj)
        except Exception:
            return
        part2 = UtilsAssembly.getMovingPart(self.dj.Reference2)
        size = DofGlyphs.glyphSize([part2])
        rot = f1.Rotation
        o = f1.Base
        for a in DofCore.AXES:
            d = rot.multVec(DofCore.UNIT[a])
            for kind in ("T", "R"):
                key = kind + a
                st = self.status.get(key, "frei")
                color = {
                    "frei": DofGlyphs.GREEN,
                    "gesperrt": DofGlyphs.RED,
                    "anderweitig": DofGlyphs.GREY,
                }[st]
                transp = 0.6 if st == "anderweitig" else 0.0
                label = kind + AXIS_TEXT[a]
                if kind == "T":
                    node = DofGlyphs.arrow("DOF_" + key, o, d, size, color, label, transp)
                else:
                    c = o + d * (size * 1.25)
                    node = DofGlyphs.ring("DOF_" + key, c, d, size * 0.35, color, label, transp)
                ov.add(node)
        ov.add(DofGlyphs.sphere(o, size * 0.08, DofGlyphs.YELLOW))
        ov.add(DofGlyphs.sphere(f2.Base, size * 0.06, DofGlyphs.BLUE))
        ov.add(DofGlyphs.line(o, f2.Base, DofGlyphs.BLUE))

    # -- Abschluss ------------------------------------------------------------

    def getStandardButtons(self):
        return QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel

    def _cleanup(self):
        try:
            Gui.Selection.removeObserver(self)
        except Exception:
            pass
        Gui.Selection.removeSelectionGate()
        Gui.Selection.setSelectionStyle(Gui.Selection.SelectionStyle.NormalSelection)
        self.busy = True
        Gui.Selection.clearSelection()
        UtilsAssembly.setJointsPickableState(self.doc, True)
        self.overlay.remove()
        self.form = None

    def accept(self):
        if self.dj is None:
            QtWidgets.QMessageBox.information(
                self.form, tr("DoF-Bindung"), tr("Bitte zwei Elemente aus zwei Bauteilen auswählen.")
            )
            return False
        self._cleanup()
        try:
            DofCore.syncHelpers(self.dj)
        except Exception as e:
            App.Console.PrintError("DoF-Bindung: {}\n".format(e))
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


# ---------------------------------------------------------------------------
# Befehle
# ---------------------------------------------------------------------------


class CommandCreateDofJoint:
    def GetResources(self):
        return {
            "Pixmap": icon("DofJoint.svg"),
            "MenuText": tr("DoF-Bindung"),
            "ToolTip": (
                tr("Zwei Elemente aus zwei Bauteilen binden und die Freiheitsgrade "
                "einzeln sperren (Flächen, Kanten, Ecken, Ursprungsebenen, "
                "Ursprungspunkte, Koordinatensysteme).")
            ),
        }

    def IsActive(self):
        return UtilsAssembly.activeAssembly() is not None and not Gui.Control.activeDialog()

    def Activated(self):
        assembly = UtilsAssembly.activeAssembly()
        if assembly is None:
            return
        Gui.Control.showDialog(TaskDofJoint(assembly))


class PartDofViewer:
    """Zeigt die verbleibenden Freiheitsgrade des gewaehlten Bauteils an."""

    instance = None

    def __init__(self):
        self.overlay = DofGlyphs.Overlay()
        Gui.Selection.addObserver(self, Gui.Selection.ResolveMode.NoResolve)
        self.update()

    def stop(self):
        Gui.Selection.removeObserver(self)
        self.overlay.remove()

    def addSelection(self, doc, obj, sub, pnt):
        QtCore.QTimer.singleShot(0, self.update)

    def clearSelection(self, doc):
        QtCore.QTimer.singleShot(0, self.update)

    def update(self):
        ov = self.overlay
        ov.clear()
        assembly = UtilsAssembly.activeAssembly()
        if assembly is None:
            return
        parts = []
        for sel in Gui.Selection.getSelectionEx("*", 0):
            subs = sel.SubElementNames or [""]
            for sub in subs:
                part, _ = UtilsAssembly.getComponentReference(assembly, sel.Object, sub)
                if part is not None and part not in parts:
                    parts.append(part)
        for part in parts:
            try:
                fr = DofAnalysis.partFreedom(assembly, part)
            except Exception as e:
                App.Console.PrintWarning(tr("DoF-Anzeige: {}\n").format(e))
                continue
            c = part.Shape.BoundBox.Center
            size = DofGlyphs.glyphSize([part])
            for i, v in enumerate(fr["translations"]):
                ov.add(DofGlyphs.arrow("FREE_T%d" % i, c, v, size, DofGlyphs.BLUE))
            for i, (axis, point) in enumerate(fr["rotations"]):
                p = point + axis * axis.dot(c - point)
                ov.add(DofGlyphs.ring("FREE_R%d" % i, p, axis, size * 0.45, DofGlyphs.ORANGE))
            if fr["grounded"]:
                txt = tr("{}: fixiert").format(part.Label)
            else:
                txt = tr("{}: {} FG").format(part.Label, fr["count"])
            ov.add(DofGlyphs._label(txt, c + App.Vector(0, 0, size * 1.3), (1, 1, 1)))
            App.Console.PrintMessage(
                tr("DoF-Anzeige {}: {} Freiheitsgrad(e) ({} Verschiebung, {} Drehung){}\n").format(
                    part.Label,
                    fr["count"],
                    len(fr["translations"]),
                    len(fr["rotations"]),
                    tr("; nicht ausgewertet: ") + ", ".join(j.Label for j in fr["unknown"])
                    if fr["unknown"]
                    else "",
                )
            )


class CommandShowDof:
    def GetResources(self):
        return {
            "Pixmap": icon("ShowDof.svg"),
            "MenuText": tr("Freiheitsgrade anzeigen"),
            "ToolTip": (
                tr("Ein/Aus: zeigt die verbleibenden Freiheitsgrade der ausgewählten "
                "Bauteile an (blau = Verschiebung, orange = Drehung).")
            ),
            "Checkable": False,
        }

    def IsActive(self):
        return UtilsAssembly.activeAssembly() is not None

    # Wegen "Checkable" ist das ein Ein/Aus-Knopf: FreeCAD uebergibt den Zustand.
    def Activated(self, checked=None):
        on = (PartDofViewer.instance is None) if checked is None else bool(checked)
        if not on and PartDofViewer.instance is not None:
            PartDofViewer.instance.stop()
            PartDofViewer.instance = None
            App.Console.PrintMessage(tr("DoF-Anzeige aus\n"))
        elif on and PartDofViewer.instance is None:
            PartDofViewer.instance = PartDofViewer()
            App.Console.PrintMessage(tr("DoF-Anzeige an: Bauteil auswählen\n"))


# ---------------------------------------------------------------------------
# Aufgaben-Dialog des Assembly-Arbeitsbereichs (Liste "Randbedingungen")
# ---------------------------------------------------------------------------

DOF_TASK_COMMANDS = ["Separator", "AET_DofJoint", "AET_ShowDof"]
PATTERN_TASK_COMMANDS = [
    "Separator",
    "AET_PatternRect",
    "AET_PatternRadial",
    "AET_Mirror",
]


class _ControlProxy:
    """Leitet alles an Gui.Control weiter, ergaenzt aber die Befehlsliste
    des Assembly-Watchers 'Randbedingungen' um die DoF-Befehle."""

    def __init__(self, real):
        self._real = real

    def __getattr__(self, name):
        return getattr(self._real, name)

    def addTaskWatcher(self, watchers):
        for w in watchers:
            cmds = getattr(w, "commands", None)
            if cmds and "Assembly_CreateJointAngle" in cmds and "AET_DofJoint" not in cmds:
                w.commands = list(cmds) + DOF_TASK_COMMANDS
            elif cmds and "Assembly_Insert" in cmds and "AET_PatternRect" not in cmds:
                w.commands = list(cmds) + PATTERN_TASK_COMMANDS
        return self._real.addTaskWatcher(watchers)


def _patchAssemblyWorkbench():
    try:
        wb = Gui.getWorkbench("AssemblyWorkbench")
    except Exception:
        return False
    if getattr(wb, "_dofPatched", False):
        return True
    original = wb.setWatchers

    def setWatchers():
        real = Gui.Control
        Gui.Control = _ControlProxy(real)
        try:
            original()
        finally:
            Gui.Control = real

    wb.setWatchers = setWatchers
    wb._dofPatched = True
    return True


def _onWorkbenchActivated(name):
    if name != "AssemblyWorkbench":
        return
    if _patchAssemblyWorkbench():
        # Watcher wurden gerade schon ohne DoF-Befehle gesetzt: neu setzen
        Gui.Control.clearTaskWatcher()
        Gui.getWorkbench("AssemblyWorkbench").setWatchers()


def register():
    Gui.addCommand("AET_DofJoint", CommandCreateDofJoint())
    Gui.addCommand("AET_ShowDof", CommandShowDof())


def _repairCheck(doc):
    return any(hasattr(o, "Helpers") and DofCore.helpersBroken(o) for o in doc.Objects)


def _repairRun(doc):
    """Hilfsbindungen mit verlorenen Bezuegen neu setzen (z. B. nach dem Neuberechnen
    von SheetMetal-Teilen oder wenn eine Bohrung dazukommt)."""
    if DofCore.repairHelpers(doc):
        App.Console.PrintMessage(tr("DoF-Bindungen: Bezüge der Hilfsbindungen erneuert.\n"))
        return True
    return False


def _mirrorBodyCheck(doc):
    from . import DofPattern

    return bool(DofPattern.mirrorsToConvert(doc))


def _mirrorBodyRun(doc):
    """Aeltere Dateien: gespiegelte Formen in Spiegelkoerper legen (ohne AET ladbar)."""
    from . import DofPattern

    n = DofPattern.convertMirrors(doc)
    if n:
        App.Console.PrintMessage(trf("Advanced Engineering Tools: {} Spiegelung(en) auf Spiegelkörper umgestellt.\n", n))
        return True
    return False


def _patternCheck(doc):
    from . import DofPattern

    return bool(DofPattern.stalePatterns(doc))


def _patternRun(doc):
    """Muster, deren Original sich bewegt hat, neu spiegeln bzw. anordnen. Die feste
    Bindung allein wuerde die Kopie nur mit dem Original mitfuehren."""
    from . import DofPattern

    pats = DofPattern.stalePatterns(doc)
    if not pats:
        return False
    try:
        from . import FstGarnitur
        ctx = FstGarnitur.batch(doc)  # ein Recompute fuer alle Garnituren statt je Garnitur eines
    except ImportError:
        import contextlib

        ctx = contextlib.nullcontext()
    with ctx:
        for p in pats:
            DofPattern.syncPattern(p)
    return True


def _refObj(ref):
    try:
        return ref[0] if ref else None
    except Exception:
        return None


class _DeleteObserver:
    """DoF-Bindungen verweisen ueber versteckte Links auf ihre Bauteile; FreeCAD
    sieht sie deshalb nicht als abhaengig an und laesst sie beim Loeschen eines
    Bauteils stehen. Hier: Bindungen merken, deren Bauteil geloescht wird, und
    danach (ausserhalb des Loeschens, als eigener Rueckgaengig-Schritt) entfernen."""

    def __init__(self):
        self.pending = {}  # Dokument -> Namen der Bindungen

    def slotChangedObject(self, obj, prop):
        if prop not in ("Group", "Copies"):
            return
        try:
            if getattr(obj.Document, "Restoring", False):
                return
            from . import DofPattern

            DofPattern.updateCounts(obj, prop)
        except Exception as e:
            App.Console.PrintWarning("Advanced Engineering Tools: {}\n".format(e))

    def slotDeletedObject(self, obj):
        try:
            doc = obj.Document
            if DofCore.isDofJoint(obj) or DofCore.isHelper(obj):
                return
            hits = [
                o.Name for o in doc.Objects
                if o is not obj and DofCore.isDofJoint(o)
                and (_refObj(o.Reference1) == obj or _refObj(o.Reference2) == obj)
            ]
        except Exception:
            return
        if not hits:
            return
        names = self.pending.setdefault(doc.Name, set())
        first = not names
        names.update(hits)
        if first:
            QtCore.QTimer.singleShot(0, lambda: self._run(doc.Name))

    def _run(self, name):
        names = self.pending.pop(name, set())
        if name not in App.listDocuments():
            return
        doc = App.getDocument(name)
        from . import AetRecompute

        busy = AetRecompute._observer is not None and name in AetRecompute._observer.running
        if busy or getattr(doc, "Restoring", False):
            self.pending.setdefault(name, set()).update(names)
            QtCore.QTimer.singleShot(150, lambda: self._run(name))
            return
        # nur Bindungen, deren Bauteil jetzt wirklich fehlt (nicht z. B. nach Rueckgaengig)
        dead = []
        for n in names:
            dj = doc.getObject(n)
            if dj is None:
                continue
            r1, r2 = _refObj(dj.Reference1), _refObj(dj.Reference2)
            if r1 is None or r2 is None or doc.getObject(r1.Name) is None or doc.getObject(r2.Name) is None:
                dead.append(dj)
        if not dead:
            return
        doc.openTransaction(tr("DoF-Bindung entfernen"))
        try:
            for dj in dead:
                label = dj.Label
                DofCore.deleteDofJoint(dj)
                App.Console.PrintMessage(tr("DoF-Bindung „{}“ entfernt (Bauteil gelöscht).\n").format(label))
        finally:
            doc.commitTransaction()
        doc.recompute()


_deleteObserver = None


_lostReported = set()


def _refsCheck(doc):
    """Geometrie gueltiger Bezuege merken; faellig, wenn ein verlorener Bezug
    wiedergefunden werden kann. Nicht wiederzufindende einmal melden."""
    from . import AetRefs

    AetRefs.record(doc)
    for o, prop in AetRefs.lost(doc):
        key = (doc.Name, o.Name, prop, tuple(getattr(o, prop)[1]))
        if key not in _lostReported:
            _lostReported.add(key)
            App.Console.PrintWarning(
                tr("Bindung „{}“: Bezug {} ({}) verloren und nicht wiederzufinden – bitte neu wählen.\n").format(
                    o.Label, prop, ", ".join(getattr(o, prop)[1])
                )
            )
    return bool(AetRefs.repairable(doc))


def _refsRun(doc):
    from . import AetRefs

    done = AetRefs.repair(doc)
    for o, prop, old, new in done:
        App.Console.PrintMessage(
            tr("Bindung „{}“: Bezug {} wiederhergestellt ({} → {}).\n").format(
                o.Label, prop, ", ".join(old), ", ".join(new)
            )
        )
    return bool(done)


def _markersCheck(doc):
    """Nach dem Loesen (Bauteile bewegt) die sichtbaren DoF-Bindungen und
    Spiegelebenen neu zeichnen. Nie faellig, nur Anzeige."""
    for o in doc.Objects:
        vp = getattr(getattr(o, "ViewObject", None), "Proxy", None)
        if type(vp).__name__ in ("ViewProviderDofJoint", "ViewProviderDofPattern") and o.ViewObject.Visibility:
            vp.redraw()
    return False


def registerFollowUps():
    from . import AetRecompute

    AetRecompute.register(AetRecompute.Task("DoF-Anzeige", _markersCheck, lambda doc: False))
    AetRecompute.register(AetRecompute.Task("Bezüge", _refsCheck, _refsRun, waitForDialog=True))
    AetRecompute.register(AetRecompute.Task("DoF-Hilfsbindungen", _repairCheck, _repairRun))
    AetRecompute.register(AetRecompute.Task("Spiegelkörper", _mirrorBodyCheck, _mirrorBodyRun, waitForDialog=True))
    AetRecompute.register(AetRecompute.Task("Muster", _patternCheck, _patternRun, waitForDialog=True))
    AetRecompute.install()
    global _deleteObserver
    if _deleteObserver is None:
        _deleteObserver = _DeleteObserver()
        App.addDocumentObserver(_deleteObserver)


def registerTaskDialog():
    registerFollowUps()
    Gui.getMainWindow().workbenchActivated.connect(_onWorkbenchActivated)
    try:
        # Beim Start ist meist noch kein Arbeitsbereich aktiv.
        active = Gui.activeWorkbench()
    except Exception:
        active = None
    if active is not None and active.__class__.__name__ == "AssemblyWorkbench":
        _onWorkbenchActivated("AssemblyWorkbench")
