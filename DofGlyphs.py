# SPDX-License-Identifier: MIT
"""Freiheitsgrad-Symbole (Pfeile, Ringe) in der 3D-Ansicht, anklickbar."""

import math

import FreeCAD as App
import FreeCADGui as Gui
from pivy import coin

GREEN = (0.10, 0.75, 0.15)
RED = (0.90, 0.15, 0.10)
GREY = (0.55, 0.55, 0.55)
BLUE = (0.15, 0.45, 0.95)
ORANGE = (0.95, 0.55, 0.05)
YELLOW = (0.95, 0.85, 0.10)


def _mat(color, transparency=0.0):
    m = coin.SoMaterial()
    m.diffuseColor.setValue(*color)
    m.emissiveColor.setValue(*[c * 0.5 for c in color])
    m.transparency.setValue(transparency)
    return m


def _rotY(direction):
    """SbRotation, die +Y auf direction dreht."""
    r = App.Rotation(App.Vector(0, 1, 0), direction)
    q = r.Q
    return coin.SbRotation(q[0], q[1], q[2], q[3])


def _label(text, pos, color, size=14):
    sep = coin.SoSeparator()
    t = coin.SoTranslation()
    t.translation.setValue(pos.x, pos.y, pos.z)
    c = coin.SoBaseColor()
    c.rgb.setValue(*color)
    f = coin.SoFont()
    f.size = size
    txt = coin.SoText2()
    txt.string = text
    sep.addChild(t)
    sep.addChild(c)
    sep.addChild(f)
    sep.addChild(txt)
    return sep


def arrow(name, origin, direction, length, color, label=None, transparency=0.0):
    """Doppelpfeil (Verschiebung in beide Richtungen)."""
    sep = coin.SoSeparator()
    sep.setName(name)
    tr = coin.SoTransform()
    tr.translation.setValue(origin.x, origin.y, origin.z)
    tr.rotation.setValue(_rotY(direction))
    sep.addChild(tr)
    sep.addChild(_mat(color, transparency))
    r = length * 0.035
    cyl = coin.SoCylinder()
    cyl.radius = r
    cyl.height = length * 1.6
    sep.addChild(cyl)
    for sign in (1, -1):
        s = coin.SoSeparator()
        t = coin.SoTransform()
        t.translation.setValue(0, sign * length * 0.9, 0)
        if sign < 0:
            t.rotation.setValue(coin.SbVec3f(1, 0, 0), math.pi)
        cone = coin.SoCone()
        cone.bottomRadius = r * 3.0
        cone.height = length * 0.25
        s.addChild(t)
        s.addChild(cone)
        sep.addChild(s)
    if label:
        sep.addChild(_label(label, App.Vector(0, length * 1.15, 0), color))
    return sep


def ring(name, center, axis, radius, color, label=None, transparency=0.0):
    """Ring mit Pfeilspitze (Drehung um axis)."""
    sep = coin.SoSeparator()
    sep.setName(name)
    tr = coin.SoTransform()
    tr.translation.setValue(center.x, center.y, center.z)
    tr.rotation.setValue(_rotY(axis))
    sep.addChild(tr)
    sep.addChild(_mat(color, transparency))
    n = 48
    pts = []
    for i in range(n + 1):
        phi = 2 * math.pi * i / n * 0.85  # offener Ring
        pts.append((radius * math.cos(phi), 0.0, radius * math.sin(phi)))
    ds = coin.SoDrawStyle()
    ds.lineWidth = 4
    co = coin.SoCoordinate3()
    co.point.setValues(0, len(pts), pts)
    ls = coin.SoLineSet()
    ls.numVertices.setValue(len(pts))
    sep.addChild(ds)
    sep.addChild(co)
    sep.addChild(ls)
    # Pfeilspitze am Ende, tangential
    phi = 2 * math.pi * 0.85
    end = App.Vector(radius * math.cos(phi), 0, radius * math.sin(phi))
    tang = App.Vector(-math.sin(phi), 0, math.cos(phi))
    s = coin.SoSeparator()
    t = coin.SoTransform()
    t.translation.setValue(end.x, end.y, end.z)
    t.rotation.setValue(_rotY(tang))
    cone = coin.SoCone()
    cone.bottomRadius = radius * 0.12
    cone.height = radius * 0.3
    s.addChild(t)
    s.addChild(cone)
    sep.addChild(s)
    if label:
        sep.addChild(_label(label, App.Vector(radius * 1.1, 0, 0), color))
    return sep


def sphere(origin, radius, color):
    sep = coin.SoSeparator()
    t = coin.SoTranslation()
    t.translation.setValue(origin.x, origin.y, origin.z)
    s = coin.SoSphere()
    s.radius = radius
    sep.addChild(t)
    sep.addChild(_mat(color))
    sep.addChild(s)
    return sep


def line(p1, p2, color):
    sep = coin.SoSeparator()
    ds = coin.SoDrawStyle()
    ds.lineWidth = 2
    ds.linePattern = 0xF0F0
    co = coin.SoCoordinate3()
    co.point.setValues(0, 2, [(p1.x, p1.y, p1.z), (p2.x, p2.y, p2.z)])
    ls = coin.SoLineSet()
    ls.numVertices.setValue(2)
    c = coin.SoBaseColor()
    c.rgb.setValue(*color)
    sep.addChild(ds)
    sep.addChild(c)
    sep.addChild(co)
    sep.addChild(ls)
    return sep


class Overlay:
    """Eigener Szenengraph-Knoten ueber allem, mit Klick-Erkennung."""

    def __init__(self, view=None, onPick=None):
        self.view = view or Gui.ActiveDocument.ActiveView
        self.root = coin.SoAnnotation()
        self.content = coin.SoSeparator()
        self.root.addChild(self.content)
        self.view.getSceneGraph().addChild(self.root)
        self.onPick = onPick
        self.cb = None
        if onPick:
            self.cb = self.view.addEventCallbackPivy(
                coin.SoMouseButtonEvent.getClassTypeId(), self._mouse
            )

    def clear(self):
        self.content.removeAllChildren()

    def add(self, node):
        self.content.addChild(node)

    def remove(self):
        try:
            if self.cb is not None:
                self.view.removeEventCallbackPivy(
                    coin.SoMouseButtonEvent.getClassTypeId(), self.cb
                )
        except Exception:
            pass
        self.cb = None
        try:
            self.view.getSceneGraph().removeChild(self.root)
        except Exception:
            pass

    def _pickName(self, pos):
        viewer = self.view.getViewer()
        rm = viewer.getSoRenderManager()
        rp = coin.SoRayPickAction(rm.getViewportRegion())
        rp.setPoint(pos)
        rp.setRadius(8)
        rp.setPickAll(True)
        rp.apply(rm.getSceneGraph())
        pl = rp.getPickedPointList()
        for i in range(pl.getLength()):
            path = pl[i].getPath()
            for k in range(path.getLength()):
                nm = path.getNode(k).getName().getString()
                if nm.startswith("DOF_"):
                    return nm[4:]
        return None

    def _mouse(self, event_cb):
        ev = event_cb.getEvent()
        if not coin.SoMouseButtonEvent.isButtonPressEvent(ev, coin.SoMouseButtonEvent.BUTTON1):
            return
        name = self._pickName(ev.getPosition())
        if name and self.onPick:
            event_cb.setHandled()
            # nach dem Event ausfuehren (Szene darf im Callback nicht umgebaut werden)
            from PySide import QtCore

            QtCore.QTimer.singleShot(0, lambda: self.onPick(name))


def glyphSize(parts):
    bb = App.BoundBox()
    for p in parts:
        try:
            bb.add(p.Shape.BoundBox)
        except Exception:
            pass
    if not bb.isValid():
        return 50.0
    return max(15.0, min(150.0, bb.DiagonalLength * 0.08))
