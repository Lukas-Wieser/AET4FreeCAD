# SPDX-License-Identifier: MIT
"""Garnitur: Befehl, Aufgaben-Dialog, View-Provider, direkte Platzierung."""

import math
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets
from pivy import coin

from . import DofGlyphs
from . import FstGarnitur as G
from .AetI18n import tr
from .DofGui import icon, padSpin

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
        App.Console.PrintWarning(tr("Garnitur: Erst den offenen Aufgabendialog schliessen.\n"))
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
    doc.openTransaction(tr("Garnitur aktualisieren"))
    try:
        G.rebuild(part, refresh=refresh)
        doc.commitTransaction()
    except Exception as e:
        doc.abortTransaction()
        App.Console.PrintError(tr("Garnitur: {}\n").format(e))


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

    # Kein claimChildren() fuer die Teile (0.5.1): FreeCAD nimmt von einem Geschwister beanspruchte Kinder aus
    # den Unterobjekten des App::Part, Part.getShape(Garnitur) wird im GUI leer (Kopien ohne Form, Hilfs-
    # bindungen 'hat keine Ecke', Neuaufbau bricht ab).

    def doubleClicked(self, vobj):
        return startEdit(vobj.Object)

    def setupContextMenu(self, vobj, menu):
        data = vobj.Object
        menu.addAction(tr("Garnitur bearbeiten")).triggered.connect(lambda: startEdit(data))
        menu.addAction(tr("Länge neu ermitteln")).triggered.connect(lambda: _rebuildCmd(data, False))
        menu.addAction(tr("Bezug neu einlesen")).triggered.connect(lambda: _rebuildCmd(data, True))

    def onDelete(self, vobj, subelements):
        # Bohrungen, Bindung und Folge-Garnituren gehoeren zur Garnitur. Sie
        # werden *nach* dem Loeschen entfernt (_CleanupObserver): waehrend
        # Std_Delete selbst Objekte zu loeschen, bringt den Befehl durcheinander.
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


def _decimals(step):
    for n in range(0, 4):
        if abs(step * 10 ** n - round(step * 10 ** n)) < 1e-9:
            return max(1, n)
    return 2


def textWidth(text, size=TEXT_SIZE):
    """Geschaetzte Breite einer Overlay-Beschriftung in Bildschirmpunkten."""
    return len(text) * size * 0.62


def _fmt(v, decimals=1):
    return "{:.{}f}".format(v, decimals).replace(".", ",")


snapStep = G.snapStep
snapValue = G.snapValue

# Groessen des Overlays in Bildschirmpunkten (unabhaengig von der Zoomstufe)
CROSS_PX = 22       # halbe Laenge des Fadenkreuzes
SPHERE_PX = 4.5     # Radius der Positionierungskugel
INFO_PX = 26        # Abstand der Info-Zeile (X/Y/Raster) vom Fadenkreuz
LABEL_MAX_PX = 90   # Masszahl hoechstens so weit vom Fadenkreuz
LABEL_MIN_PX = 40   # kuerzere Masslinien: Zahl hinter dem Rand
LABEL_OUT_PX = 18   # Abstand hinter dem Rand
LABEL_SIDE_PX = 8   # seitlicher Abstand von der Masslinie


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
        self.step = None
        self.shown = None  # (Punkt, live) der aktuellen Anzeige
        self.fmap = None  # aufbereitete Flaechenraender (G.FaceMap)
        # Groessen haengen von der Zoomstufe ab: bei Kamera-Aenderung neu zeichnen
        self.camKey = None
        # (gemeldet von Coin; der Timer fasst mehrere Aenderungen beim Drehen/Zoomen zusammen)
        self.camTimer = QtCore.QTimer()
        self.camTimer.setSingleShot(True)
        self.camTimer.setInterval(100)
        self.camTimer.timeout.connect(self._checkCamera)
        self.camSensor = coin.SoNodeSensor(self._sceneChanged, None)
        self.camSensor.attach(self.view.getViewer().getSoRenderManager().getSceneGraph())

    # -- Anzeige ----------------------------------------------------------

    def faceMap(self, rebuild=False):
        """Flaechenraender einmal aufbereiten; neu, wenn sich das Bauteil bewegt hat."""
        if rebuild or self.fmap is None or not self.fmap.valid(self.data):
            self.fmap = G.FaceMap(self.data)
        return self.fmap

    def mmPerPixel(self, point):
        """Wie viele mm ein Bildschirmpunkt an diesem Punkt misst (quer zur
        Blickrichtung, also auch bei Sicht genau seitlich auf die Flaeche endlich)."""
        try:
            sp = self.view.getPointOnViewport(point)
            p0 = self._screenPoint((sp[0], sp[1]), point)
            p1 = self._screenPoint((sp[0] + 1, sp[1]), point)
            if p0 is not None and p1 is not None and (p1 - p0).Length > 1e-12:
                return (p1 - p0).Length
        except Exception:
            pass
        return max(0.01, self.data.HoleDiameter.Value / 25.0)

    def show(self, point, live=False, step=None, mmpp=None):
        """Overlay zeichnen. Alle Groessen in Bildschirmpunkten, also unabhaengig vom Zoom."""
        self.overlay.clear()
        self.shown = (point, live) if point is not None else None
        if point is None:
            return
        px = mmpp or self.mmPerPixel(point)
        fmap = self.faceMap()
        face = fmap.faceAt(point)
        f = G.baseFrame(self.data)
        x = f.Rotation.multVec(App.Vector(1, 0, 0))
        y = f.Rotation.multVec(App.Vector(0, 1, 0))
        size = CROSS_PX * px
        color = MARK if live else DIM
        dec = _decimals(step) if step else 1
        self.overlay.add(DofGlyphs.line(point - x * size, point + x * size, color))
        self.overlay.add(DofGlyphs.line(point - y * size, point + y * size, color))
        self.overlay.add(DofGlyphs.sphere(point, SPHERE_PX * px, color))
        # weitere Schrauben des Lochbilds
        rot = f.Rotation * App.Rotation(App.Vector(0, 0, 1), self.data.Angle.Value)
        bx = rot.multVec(App.Vector(1, 0, 0))
        by = rot.multVec(App.Vector(0, 1, 0))
        r = size * 0.5
        for bpx, bpy in G.boltPositions(self.data):
            if abs(bpx) < 1e-9 and abs(bpy) < 1e-9:
                continue
            c = point + bx * bpx + by * bpy
            self.overlay.add(DofGlyphs.line(c - bx * r, c + bx * r, color))
            self.overlay.add(DofGlyphs.line(c - by * r, c + by * r, color))
            self.overlay.add(DofGlyphs.sphere(c, SPHERE_PX * 0.8 * px, color))
        sp = self._screen(point)
        boxes = []  # belegte Textflaechen (Bildschirm), fuer die Info-Zeile
        if face is not None:
            for name, q, d in fmap.edgeDistances(point):
                self.overlay.add(DofGlyphs.line(point, q, DIM))
                txt = _fmt(d, dec)
                pos = None
                sq = self._screen(q)
                if sp is not None and sq is not None:
                    a = self.labelAnchor(sp, sq, textWidth(txt), TEXT_SIZE)
                    if a is not None:
                        boxes.append((a[0], a[1], textWidth(txt), TEXT_SIZE))
                        pos = self._screenPoint(a, point)
                if pos is None:  # Ersatz: Mitte der Masslinie
                    pos = (point + q) * 0.5
                self.overlay.add(DofGlyphs._label(txt, pos, TEXT, TEXT_SIZE))
        if live and step:
            ox, oy = G.offsetsFromPoint(self.data, point)
            txt = tr("X {}  Y {}  (Raster {})").format(_fmt(ox, dec), _fmt(oy, dec), _fmt(step, _decimals(step)))
            pos = None
            if sp is not None:
                a = self.infoAnchor(sp, textWidth(txt), TEXT_SIZE, boxes)
                pos = self._screenPoint(a, point)
            if pos is None:
                pos = point + (x - y) * (INFO_PX * px)
            self.overlay.add(DofGlyphs._label(txt, pos, MARK, TEXT_SIZE))

    @staticmethod
    def infoAnchor(s0, w, h, boxes):
        """Freier Platz fuer die Info-Zeile neben dem Fadenkreuz (Bildschirmpunkte).

        Probiert unten rechts, oben rechts, unten links, oben links und dann
        weiter entfernt; nimmt die erste Lage ohne Ueberlagerung mit den Masszahlen.
        """
        def free(a):
            for bx, by, bw, bh in boxes:
                if a[0] < bx + bw and bx < a[0] + w and a[1] < by + bh and by < a[1] + h:
                    return False
            return True

        x0, y0 = s0
        for k in (1, 2, 3):
            d = INFO_PX * k
            for a in ((x0 + d, y0 - d - h), (x0 + d, y0 + d),
                      (x0 - d - w, y0 - d - h), (x0 - d - w, y0 + d)):
                if free(a):
                    return a
        return (x0 + INFO_PX, y0 - INFO_PX - h)

    def _screen(self, point):
        try:
            s = self.view.getPointOnViewport(point)
            return (float(s[0]), float(s[1]))
        except Exception:
            return None

    @staticmethod
    def labelAnchor(s0, s1, w, h):
        """Ankerpunkt (links unten, Bildschirmpunkte) einer Masszahl.

        s0 = Fadenkreuz, s1 = Fusspunkt am Rand (Bildschirm, y nach oben),
        w/h = Textgroesse. Alles in Bildschirmpunkten, also zoomunabhaengig:
        - lange Linie: Zahl in der Mitte, hoechstens LABEL_MAX_PX vom Fadenkreuz
          (bleibt beim starken Hineinzoomen im Bild),
        - kurze Linie (weit herausgezoomt): Zahl hinter dem Rand, mindestens
          ausserhalb des Fadenkreuzes, damit sich die vier Werte nicht ueberlagern,
        - seitlich neben der Linie, auf der Seite weg von der Info-Zeile (unten rechts).
        """
        dx, dy = s1[0] - s0[0], s1[1] - s0[1]
        L = math.hypot(dx, dy)
        if L < 1e-9:
            return None
        ux, uy = dx / L, dy / L
        # halbe Ausdehnung des Textkastens in Linienrichtung
        ext = abs(ux) * w * 0.5 + abs(uy) * h * 0.5
        if L < 2 * LABEL_MIN_PX:
            t = max(L, CROSS_PX) + LABEL_OUT_PX + ext
            side = 0.0  # auf der Verlaengerung: kein Versatz noetig
        else:
            t = min(L * 0.5, LABEL_MAX_PX)
            side = LABEL_SIDE_PX
        # Normale zur Linie, nach oben bzw. links (weg von der Info-Zeile)
        nx, ny = -uy, ux
        if ny < 0 or (abs(ny) < 1e-9 and nx > 0):
            nx, ny = -nx, -ny
        sext = abs(nx) * w * 0.5 + abs(ny) * h * 0.5
        off = side + sext if side else 0.0
        cx = s0[0] + ux * t + nx * off
        cy = s0[1] + uy * t + ny * off
        return (cx - w * 0.5, cy - h * 0.5)

    def showCurrent(self):
        try:
            self.show(G.garniturFrame(self.data).Base)
        except Exception:
            self.overlay.clear()

    def _sceneChanged(self, *args):
        """Aenderung in der Szene (auch der Kamera, auch nach dem Wechsel der Projektion)."""
        if not self.camTimer.isActive():
            self.camTimer.start()

    def _checkCamera(self):
        try:
            key = self.view.getCamera()
        except Exception:
            return
        if key == self.camKey:
            return
        self.camKey = key
        if self.shown is None:
            return
        point, live = self.shown
        if live:
            px = self.mmPerPixel(point)
            self.step = G.snapStep(px)
            self.show(point, live=True, step=self.step, mmpp=px)
        else:
            self.showCurrent()

    # -- Platziermodus ------------------------------------------------------

    def start(self):
        if self.active:
            return
        self.active = True
        self.faceMap(rebuild=True)  # Geometrie kann sich seit dem letzten Mal geaendert haben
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
        self.camSensor.detach()
        self.camTimer.stop()
        self.stop()
        self.overlay.remove()

    def _screenPoint(self, pos, point):
        """Punkt am Bildschirmort pos in der Ebene quer zur Blickrichtung durch point.

        Fuer Groessen und Beschriftungen: bleibt endlich, auch wenn genau seitlich
        auf die Flaeche geschaut wird (dann schneidet der Sichtstrahl die
        Flaechenebene nicht mehr)."""
        return self._planePoint(pos, point, None)

    def _planePoint(self, pos, base=None, normal=None):
        """Schnitt des Sichtstrahls am Mauspunkt mit der Flaechenebene
        (oder mit der Ebene durch base mit normal; normal=None: quer zum Sichtstrahl)."""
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
        if base is None:
            f = G.baseFrame(self.data)
            base, n = f.Base, f.Rotation.multVec(App.Vector(0, 0, 1))
        else:
            n = normal if normal is not None else d
        den = d.dot(n)
        if abs(den) < 1e-9:
            return None
        t = (base - p0).dot(n) / den
        return p0 + d * t

    def snapped(self, pos):
        """Punkt auf der Flaechenebene am Mauspunkt; die Abstaende zu den naechsten
        Raendern rasten auf das Zoom-Raster ein.

        Ergebnis: (Punkt, Rasterweite) oder (None, None) neben der Flaeche.
        """
        p = self._planePoint(pos)
        fmap = self.faceMap()
        if p is None or fmap.faceAt(p) is None:
            return None, None
        # Massstab quer zur Blickrichtung: bei flachem Blick auf die Flaeche
        # wuerde der Abstand in der Flaechenebene beliebig gross
        mmpp = self.mmPerPixel(p)
        self.mmpp = mmpp
        step = snapStep(mmpp)
        sp = G.snapToEdges(self.data, p, step, fmap)
        if fmap.faceAt(sp) is None:  # am Rand: nicht ueber die Flaeche hinaus
            return p, None
        return sp, step

    def _move(self, cb):
        ev = cb.getEvent()
        p, step = self.snapped(ev.getPosition().getValue())
        if p is not None:
            if self.last is not None and step == self.step and (p - self.last).Length < 1e-9:
                return  # gleicher Rasterpunkt: nichts neu zeichnen
            self.last = p
            self.step = step
            self.show(p, live=True, step=step, mmpp=getattr(self, "mmpp", None))
        else:
            self.last = None
            self.overlay.clear()

    def _click(self, cb):
        ev = cb.getEvent()
        if not coin.SoMouseButtonEvent.isButtonPressEvent(ev, coin.SoMouseButtonEvent.BUTTON1):
            return
        p, _ = self.snapped(ev.getPosition().getValue())
        if p is None:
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
    return padSpin(s)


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
        i = self.combo.findData(G.DEFAULT_WASHER)  # Standard-Scheibe vorwaehlen
        if i >= 0:
            self.combo.setCurrentIndex(i)
        self.combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.combo.setMinimumContentsLength(14)
        row.addWidget(self.combo, 1)
        for text, tip, fn in (
            ("+", tr("Hinzufügen"), self._add),
            ("−", tr("Entfernen"), self._remove),
            ("↑", tr("Nach oben (näher zur Fläche)"), lambda: self._move(-1)),
            ("↓", tr("Nach unten"), lambda: self._move(1)),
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
            self.doc.openTransaction(tr("Garnitur bearbeiten"))

        d = self.data
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle(tr("Garnitur"))
        self.form.setWindowIcon(QtGui.QIcon(icon("Garnitur.svg")))
        lay = QtWidgets.QVBoxLayout(self.form)

        # Bezug
        box = QtWidgets.QGroupBox(tr("Bezug"))
        bl = QtWidgets.QVBoxLayout(box)
        self.lblRef = QtWidgets.QLabel()
        self.lblRef.setWordWrap(True)
        bl.addWidget(self.lblRef)
        b = QtWidgets.QPushButton(tr("Aus Auswahl übernehmen (Fläche, opt. Ecke + Kante)"))
        b.clicked.connect(self.takeSelection)
        bl.addWidget(b)
        lay.addWidget(box)

        # Position
        box = QtWidgets.QGroupBox(tr("Position"))
        g = QtWidgets.QGridLayout(box)
        self.offX = _spin(d.OffsetX.Value, -1e5, 1e5, decimals=2)
        self.offY = _spin(d.OffsetY.Value, -1e5, 1e5, decimals=2)
        self.angle = _spin(d.Angle.Value, -360, 360, " °", 1, 15)
        g.addWidget(QtWidgets.QLabel(tr("Versatz X:")), 0, 0)
        g.addWidget(self.offX, 0, 1)
        g.addWidget(QtWidgets.QLabel(tr("Versatz Y:")), 1, 0)
        g.addWidget(self.offY, 1, 1)
        g.addWidget(QtWidgets.QLabel(tr("Drehung:")), 2, 0)
        g.addWidget(self.angle, 2, 1)
        self.btnPlace = QtWidgets.QPushButton(tr("In 3D-Ansicht platzieren"))
        self.btnPlace.setCheckable(True)
        self.btnPlace.setToolTip(
            tr("Maus über die Fläche bewegen: Abstände zu den Kanten werden angezeigt.\n"
            "Die Abstände rasten je nach Zoomstufe ein (50 mm … 0,01 mm).\n"
            "Klick übernimmt die Position, Esc bricht ab.")
        )
        self.btnPlace.toggled.connect(self.togglePlace)
        g.addWidget(self.btnPlace, 3, 0, 1, 2)
        lay.addWidget(box)

        # Lochbild
        box = QtWidgets.QGroupBox(tr("Lochbild"))
        g = QtWidgets.QGridLayout(box)
        self.patX = QtWidgets.QLineEdit(d.PatternX)
        self.patY = QtWidgets.QLineEdit(d.PatternY)
        for w in (self.patX, self.patY):
            w.setPlaceholderText(tr("leer = eine Reihe, z. B. 70 70 oder 2*70"))
            w.setToolTip(
                tr("Abstände zwischen den Schrauben (mm), getrennt durch Leerzeichen.\n"
                "n*a = n-mal Abstand a, z. B. '50 2*70 50'. Leer = eine Schraube in dieser Richtung.")
            )
        self.patCentered = QtWidgets.QCheckBox(tr("Mittig zum Bezugspunkt"))
        self.patCentered.setChecked(d.PatternCentered)
        self.lblPattern = QtWidgets.QLabel()
        g.addWidget(QtWidgets.QLabel(tr("Abstände X:")), 0, 0)
        g.addWidget(self.patX, 0, 1)
        g.addWidget(QtWidgets.QLabel(tr("Abstände Y:")), 1, 0)
        g.addWidget(self.patY, 1, 1)
        g.addWidget(self.patCentered, 2, 0, 1, 2)
        g.addWidget(self.lblPattern, 3, 0, 1, 2)
        lay.addWidget(box)

        # Schraube
        box = QtWidgets.QGroupBox(tr("Schraube"))
        g = QtWidgets.QGridLayout(box)
        self.cbType = QtWidgets.QComboBox()
        # nach Fasteners-Gruppen; Gruppenkoepfe fett und nicht waehlbar
        bold = self.cbType.font()
        bold.setBold(True)
        for group, types in G.screwGroups():
            self.cbType.addItem(group)
            item = self.cbType.model().item(self.cbType.count() - 1)
            item.setFlags(item.flags() & ~(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable))
            item.setFont(bold)
            for t in types:
                self.cbType.addItem(G.describe(t), t)
        self.cbType.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cbType.setMinimumContentsLength(16)
        self.cbDia = QtWidgets.QComboBox()
        self.protrusion = _spin(d.Protrusion.Value, 0, 100)
        g.addWidget(QtWidgets.QLabel(tr("Typ:")), 0, 0)
        g.addWidget(self.cbType, 0, 1)
        g.addWidget(QtWidgets.QLabel(tr("Durchmesser:")), 1, 0)
        g.addWidget(self.cbDia, 1, 1)
        g.addWidget(QtWidgets.QLabel(tr("Mindest-Überstand:")), 2, 0)
        g.addWidget(self.protrusion, 2, 1)
        self.simplified = QtWidgets.QCheckBox(tr("Vereinfachte Darstellung"))
        self.simplified.setToolTip(
            tr("Einfache Körper statt Fasteners-Teilen: Kopf und Mutter als Sechskant, Scheibe als Vieleck,\n"
            "ohne Fasen und Gewinde. Schneller beim Aufbauen und Anzeigen.")
        )
        self.simplified.setChecked(bool(getattr(d, "Simplified", False)))
        g.addWidget(self.simplified, 3, 0, 1, 2)
        self.lblResult = QtWidgets.QLabel()
        self.lblResult.setWordWrap(True)
        g.addWidget(self.lblResult, 4, 0, 1, 2)
        lay.addWidget(box)

        # Pruefung
        box = QtWidgets.QGroupBox(tr("Prüfung"))
        g = QtWidgets.QGridLayout(box)
        self.dist = _spin(d.CheckingDistance.Value, 0.1, 1e5)
        self.reverse = QtWidgets.QCheckBox(tr("Richtung umkehren (Kopf auf der Gegenseite)"))
        self.reverse.setChecked(d.Reverse)
        g.addWidget(QtWidgets.QLabel(tr("Prüfabstand:")), 0, 0)
        g.addWidget(self.dist, 0, 1)
        g.addWidget(self.reverse, 1, 0, 1, 2)
        lay.addWidget(box)

        # Stapel
        box = QtWidgets.QGroupBox(tr("Unter dem Kopf (von der Fläche aus)"))
        bl = QtWidgets.QVBoxLayout(box)
        self.head = StackEditor(G.washerTypes() + G.nutTypes())
        self.head.setTypes(d.HeadSide)
        bl.addWidget(self.head)
        lay.addWidget(box)
        box = QtWidgets.QGroupBox(tr("Mutterseite (von der Fläche aus)"))
        bl = QtWidgets.QVBoxLayout(box)
        self.nut = StackEditor(G.washerTypes() + G.nutTypes())
        self.nut.setTypes(d.NutSide)
        bl.addWidget(self.nut)
        lay.addWidget(box)

        # Bohrung
        box = QtWidgets.QGroupBox(tr("Bohrung"))
        g = QtWidgets.QGridLayout(box)
        self.holes = QtWidgets.QCheckBox(tr("Bohrungen in die Teile schneiden"))
        self.holes.setChecked(d.MakeHoles)
        self.clearance = QtWidgets.QComboBox()
        for c in G.CLEARANCES:
            self.clearance.addItem(tr(c), c)
        self.clearance.setCurrentIndex(max(0, self.clearance.findData(G.clearance(d))))
        g.addWidget(self.holes, 0, 0, 1, 2)
        g.addWidget(QtWidgets.QLabel(tr("Standard (ISO 273):")), 1, 0)
        g.addWidget(self.clearance, 1, 1)
        self.holeTable = QtWidgets.QTableWidget(0, 3)
        self.holeTable.setHorizontalHeaderLabels([tr("Teil"), tr("Lochspiel"), "Ø"])
        self.holeTable.verticalHeader().setVisible(False)
        self.holeTable.horizontalHeader().setStretchLastSection(False)
        self.holeTable.horizontalHeader().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        self.holeTable.horizontalHeader().setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        self.holeTable.horizontalHeader().setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeToContents)
        self.holeTable.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.holeTable.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        self.holeTable.setToolTip(
            tr("Lochspiel je geklemmtem Teil.\n"
            "Standard: wie oben (ISO 273). Spiel: Bohrung = Nenndurchmesser + Spiel.")
        )
        self.holeTable.setMaximumHeight(130)
        g.addWidget(self.holeTable, 2, 0, 1, 2)
        self._tableTargets = None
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
        self.patX.editingFinished.connect(self.schedule)
        self.patY.editingFinished.connect(self.schedule)
        self.patCentered.toggled.connect(self.schedule)
        self.reverse.toggled.connect(self.schedule)
        self.simplified.toggled.connect(self.schedule)
        self.holes.toggled.connect(self.schedule)
        self.clearance.currentIndexChanged.connect(self.schedule)
        self.head.changed.connect(self.schedule)
        self.nut.changed.connect(self.schedule)

        self.placer = Placer(self.data, self.placed)
        self.refresh()
        if created:
            # neue Garnitur: gleich mit der Maus platzieren
            QtCore.QTimer.singleShot(0, lambda: self.btnPlace.setChecked(True))

    # -- Werte --------------------------------------------------------------

    def _setType(self, ftype, diam):
        self.busy = True
        i = self.cbType.findData(ftype)
        if i < 0:  # unbekannter Typ: erster waehlbarer Eintrag (kein Gruppenkopf)
            i = next((k for k in range(self.cbType.count()) if self.cbType.itemData(k)), 0)
        self.cbType.setCurrentIndex(i)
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
        if bool(getattr(d, "Simplified", False)) != self.simplified.isChecked():
            d.Simplified = self.simplified.isChecked()
        d.HeadSide = self.head.types()
        d.NutSide = self.nut.types()
        d.MakeHoles = self.holes.isChecked()
        G.setClearance(d, self.clearance.currentData())
        if d.PatternX != self.patX.text():
            d.PatternX = self.patX.text()
        if d.PatternY != self.patY.text():
            d.PatternY = self.patY.text()
        d.PatternCentered = self.patCentered.isChecked()
        try:
            QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
            G.rebuild(self.part, refresh=refresh)
        except Exception as e:
            App.Console.PrintError(tr("Garnitur: {}\n").format(e))
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()
        self.refresh()

    def refresh(self):
        d = self.data
        txt = tr("Fläche: {}").format(d.FaceSub or "–")
        if d.PointSub:
            txt += tr("\nStartpunkt: ") + d.PointSub
        if d.DirectionSub:
            txt += tr("\nRichtung: ") + d.DirectionSub
        self.lblRef.setText(txt)
        self.lblResult.setText(
            tr("Klemmlänge {} mm  →  Länge {} mm\nGeklemmt: {}").format(
                _fmt(d.ClampLength.Value), d.ScrewLength or "?", ", ".join(d.ClampedParts) or "–"
            )
        )
        self.lblStatus.setText(d.Status)
        n = len(G.boltPositions(d))
        nx = len(G.parseSpacing(d.PatternX)) + 1
        ny = len(G.parseSpacing(d.PatternY)) + 1
        self.lblPattern.setText(tr("{} Schraube(n) ({} × {})").format(n, nx, ny))
        self.fillHoleTable()
        if not self.placer.active:
            self.placer.showCurrent()

    # -- Lochspiel je Teil ------------------------------------------------------

    OPTIONS = [(tr("Standard"), ""), (tr("fein"), "fein"), (tr("mittel"), "mittel"), (tr("grob"), "grob"), (tr("Spiel …"), "spiel")]

    def _targets(self):
        d = self.data
        res = []
        for name, path in zip(d.ClampedTargets, d.ClampedParts):
            o = self.doc.getObject(path.split("/")[-1]) if path else None
            res.append((name, o.Label if o is not None else name))
        return res

    def fillHoleTable(self):
        d = self.data
        targets = self._targets()
        ov = G.holeOverrides(d)
        if targets != self._tableTargets:
            self._tableTargets = targets
            t = self.holeTable
            t.setRowCount(len(targets))
            for row, (name, label) in enumerate(targets):
                t.setItem(row, 0, QtWidgets.QTableWidgetItem(label))
                cell = QtWidgets.QWidget()
                hl = QtWidgets.QHBoxLayout(cell)
                hl.setContentsMargins(0, 0, 0, 0)
                combo = QtWidgets.QComboBox()
                for text, key in self.OPTIONS:
                    combo.addItem(text, key)
                spin = _spin(1.0, 0, 50, decimals=2, step=0.5)
                hl.addWidget(combo)
                hl.addWidget(spin)
                t.setCellWidget(row, 1, cell)
                t.setItem(row, 2, QtWidgets.QTableWidgetItem(""))
                v = ov.get(name, "")
                key = v if v in G.CLEARANCES or v == "" else "spiel"
                combo.setCurrentIndex(max(0, combo.findData(key)))
                if key == "spiel":
                    try:
                        spin.setValue(float(v))
                    except ValueError:
                        pass
                spin.setEnabled(key == "spiel")
                combo.currentIndexChanged.connect(lambda i, n=name, c=combo, s=spin: self._holeChanged(n, c, s))
                spin.valueChanged.connect(lambda v, n=name, c=combo, s=spin: self._holeChanged(n, c, s))
        for row, (name, label) in enumerate(targets):
            it = self.holeTable.item(row, 2)
            if it is not None:
                it.setText(_fmt(G.holeDiameterFor(d, name), 2))

    def _holeChanged(self, name, combo, spin):
        key = combo.currentData()
        spin.setEnabled(key == "spiel")
        value = "{:g}".format(spin.value()) if key == "spiel" else key
        G.setHoleOverride(self.data, name, value)
        self.schedule()

    def takeSelection(self):
        root, face, point, edge = selectionRefs()
        if not face:
            QtWidgets.QMessageBox.information(self.form, tr("Garnitur"), tr("Bitte eine ebene Fläche wählen."))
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
            "MenuText": tr("Garnitur einfügen"),
            "ToolTip": (
                tr("Schraubengarnitur auf einer Fläche: Schraube, Scheiben, Mutter(n).\n"
                "Länge und Bohrungen werden automatisch ermittelt.\n"
                "Auswahl: ebene Fläche, optional eine Ecke (Startpunkt) und eine Kante (Richtung).")
            ),
        }

    def IsActive(self):
        return App.ActiveDocument is not None and not Gui.Control.activeDialog()

    def Activated(self):
        if selectionRefs()[1]:
            createFromSelection()
        else:
            # erst Befehl, dann Flaeche waehlen
            Gui.Control.showDialog(TaskPickFace())


def createFromSelection():
    root, face, point, edge = selectionRefs()
    if not face:
        return False
    doc = App.ActiveDocument
    doc.openTransaction(tr("Garnitur einfügen"))
    try:
        part = G.create(doc, root, face, point, edge)
    except Exception as e:
        doc.abortTransaction()
        QtWidgets.QMessageBox.warning(Gui.getMainWindow(), tr("Garnitur"), str(e))
        return False
    Gui.Selection.clearSelection()
    Gui.Control.showDialog(TaskGarnitur(part, created=True))
    return True


class TaskPickFace:
    """Wartet auf die Auswahl einer Flaeche und legt dann die Garnitur an."""

    def __init__(self):
        self.form = QtWidgets.QWidget()
        self.form.setWindowTitle(tr("Garnitur einfügen"))
        self.form.setWindowIcon(QtGui.QIcon(icon("Garnitur.svg")))
        lay = QtWidgets.QVBoxLayout(self.form)
        lbl = QtWidgets.QLabel(
            tr("Ebene Fläche in der 3D-Ansicht wählen.\n\n"
            "Optional vorher mit Strg eine Ecke (Startpunkt) und eine Kante "
            "(Richtung) dazuwählen; die Fläche zuletzt.")
        )
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        lay.addStretch(1)
        self.done = False
        Gui.Selection.addObserver(self)

    # Auswahl-Beobachter
    def addSelection(self, doc, obj, sub, pnt):
        if self.done or not _element(plainSub(sub or "")).startswith("Face"):
            return
        self.done = True
        QtCore.QTimer.singleShot(0, self._proceed)

    def _proceed(self):
        self._close()
        if not createFromSelection():
            # z. B. keine ebene Flaeche: erneut warten
            Gui.Control.showDialog(TaskPickFace())

    def _close(self):
        try:
            Gui.Selection.removeObserver(self)
        except Exception:
            pass
        Gui.Control.closeDialog()

    def getStandardButtons(self):
        return QtWidgets.QDialogButtonBox.Cancel

    def reject(self):
        self._close()
        return True


class _CleanupObserver:
    """Wird eine Garnitur geloescht (egal wie: Baum, Bauteil samt Inhalt,
    nur das Bauteil ...), bleiben sonst Bohrungen in den Nachbarteilen,
    Bindungen oder Folge-Garnituren zurueck. Nach dem Loeschen aufraeumen."""

    TYPES = ("App::Part", "App::FeaturePython", "App::Link")

    def __init__(self):
        self.pending = set()

    def slotDeletedObject(self, obj):
        try:
            if obj.TypeId not in self.TYPES:
                return
            name = obj.Document.Name
        except Exception:
            return
        self._schedule(name)

    def slotCreatedDocument(self, doc):
        # Beim Oeffnen: Reste aus aelteren Versionen entfernen (z. B. Bindung einer
        # geloeschten Garnitur). slotFinishRestoreDocument erreicht Python nicht;
        # deshalb hier, und _run wartet, bis das Laden fertig ist.
        try:
            self._schedule(doc.Name, report=True)
        except Exception:
            pass

    def _schedule(self, name, report=False):
        if name in self.pending:
            return
        self.pending.add(name)
        QtCore.QTimer.singleShot(0, lambda: self._run(name, report))

    def _run(self, name, report=False):
        self.pending.discard(name)
        if name not in App.listDocuments():
            return
        doc = App.getDocument(name)
        from . import AetRecompute

        busy = AetRecompute._observer is not None and name in AetRecompute._observer.running
        # Stapel eines Skripts (z. B. Nodus): erst danach aufraeumen, sonst laeuft das zwischen jedem Skriptbefehl
        busy = busy or G.inBatch(doc)
        if getattr(doc, "Restoring", False) or busy:  # wird noch geladen / berechnet
            self.pending.add(name)
            QtCore.QTimer.singleShot(200, lambda: self._run(name, report))
            return
        try:
            # eigene Transaktion: sonst stellt Rueckgaengig Bindungen auf Objekte
            # wieder her, die hier entfernt wurden, und FreeCAD stuerzt ab. Laeuft
            # schon eine (offener Dialog), gehoert das Aufraeumen dort hinein.
            own = not doc.HasPendingTransaction
            if own:
                doc.openTransaction(tr("Garnitur aufräumen"))
            try:
                n = G.cleanupOrphans(doc)
            finally:
                if own:
                    doc.commitTransaction()
            if n:
                if report:
                    App.Console.PrintMessage(
                        tr("Garnitur: {} Rest(e) gelöschter Garnituren entfernt.\n").format(n)
                    )
                doc.recompute()
        except Exception as e:
            App.Console.PrintWarning(tr("Garnitur aufräumen: {}\n").format(e))


_cleanup = None


def registerCleanup():
    """Aufraeumen nach dem Loeschen und beim Oeffnen; schon beim GUI-Start (init_gui),
    nicht erst mit der Fasteners Workbench."""
    global _cleanup
    if _cleanup is None:
        _cleanup = _CleanupObserver()
        App.addDocumentObserver(_cleanup)
    # Nachbohren, wenn der Solver Teile bewegt hat (gesammelt, nach dem Dialog)
    from . import AetRecompute

    AetRecompute.register(AetRecompute.Task("Bohrungen", _holesCheck, _holesRun, waitForDialog=True))
    AetRecompute.install()


def _holesCheck(doc):
    from . import FstHole

    return bool(FstHole.staleHoles(doc))


def _holesRun(doc):
    """Der Assembly-Solver bewegt Teile am Ende des Recompute, also nachdem die
    Bohrungen geschnitten wurden: veraltete Bohrungen neu berechnen."""
    from . import FstHole

    stale = FstHole.staleHoles(doc)
    for o in stale:
        FstHole.refresh(o)
    return bool(stale)


def register():
    if CMD not in Gui.listCommands():
        Gui.addCommand(CMD, CommandGarnitur())
    registerCleanup()
