# SPDX-License-Identifier: MIT
"""Muster fuer Baugruppen: Rechteck-Anordnung, Radial-Anordnung, Spiegeln.

Jede Kopie ist ein eigenes Bauteil (App::Link) und wird mit einer voll
gesperrten DOF-Bindung relativ zum Original gehalten. Bewegt sich das Original,
folgen die Kopien beim Loesen.

Richtungen, Achse und Spiegelebene werden in Baugruppen-Koordinaten gespeichert
und bei jeder Aktualisierung in das Koordinatensystem des Originals umgerechnet.
"""

import math

import FreeCAD as App
import Part

import UtilsAssembly
import DofCore

PATTERN_TYPES = ["Rechteck", "Radial", "Spiegeln"]
TYPE_LABEL = {"Rechteck": "Rechteck-Anordnung", "Radial": "Radial-Anordnung", "Spiegeln": "Spiegelung"}


def wholeRef(part):
    return [part, ["", ""]]


def elementAxis(ref):
    """Globale Lage eines Elements: (Punkt, z-Richtung)."""
    g = UtilsAssembly.getGlobalPlacement(ref) * UtilsAssembly.findPlacement(ref)
    return g.Base, g.Rotation.multVec(App.Vector(0, 0, 1))


def sourceLinked(source):
    """(Objekt, auf das Kopien verlinken; LinkTransform)."""
    if UtilsAssembly.isLink(source):
        return source.LinkedObject, bool(getattr(source, "LinkTransform", False))
    return source, False


def displayTransform(source):
    """X mit: angezeigte Geometrie des Originals = X * Shape des verlinkten Objekts."""
    linked, lt = sourceLinked(source)
    ps = source.Placement
    if linked is source:
        return App.Placement()
    if lt:
        return ps
    return ps * linked.Placement.inverse()


# ---------------------------------------------------------------------------
# Relative Lagen der Kopien (im Koordinatensystem des Originals)
# ---------------------------------------------------------------------------


def instanceTransforms(pat):
    """Liste der relativen Lagen rel_k: Kopie = Original * rel_k (ohne das Original)."""
    src = pat.Source
    ps = UtilsAssembly.getGlobalPlacement(wholeRef(src))
    rinv = ps.Rotation.inverted()
    res = []
    if pat.PatternType == "Rechteck":
        d1 = App.Vector(pat.Dir1)
        d2 = App.Vector(pat.Dir2)
        d1 = d1.normalize() if d1.Length > 1e-12 else App.Vector(1, 0, 0)
        d2 = d2.normalize() if d2.Length > 1e-12 else App.Vector(0, 1, 0)
        for j in range(max(1, pat.Count2)):
            for i in range(max(1, pat.Count1)):
                if i == 0 and j == 0:
                    continue
                g = d1 * (i * pat.Spacing1.Value) + d2 * (j * pat.Spacing2.Value)
                res.append(App.Placement(rinv.multVec(g), App.Rotation()))
    elif pat.PatternType == "Radial":
        n = max(1, pat.RadialCount)
        total = pat.RadialAngle.Value
        if abs(abs(total) - 360.0) < 1e-9:
            step = total / n
        else:
            step = total / max(1, n - 1)
        axis = App.Vector(pat.AxisDir)
        axis = axis.normalize() if axis.Length > 1e-12 else App.Vector(0, 0, 1)
        c = App.Vector(pat.AxisBase)
        for k in range(1, n):
            rg = App.Placement(c, App.Rotation()) * App.Placement(
                App.Vector(), App.Rotation(axis, step * k)
            ) * App.Placement(-c, App.Rotation())
            # Kopie global = rg * ps  ->  rel = ps^-1 * rg * ps
            res.append(ps.inverse() * rg * ps)
    return res


# ---------------------------------------------------------------------------
# Spiegeln
# ---------------------------------------------------------------------------


class MirrorShape:
    """Gespiegelter Koerper eines Bauteils (Part::FeaturePython).

    Ersetzt Part::Mirroring: dessen Ansicht nimmt das Original im Baum als
    Unterelement auf. Dadurch fehlte es in der Dokumentwurzel und erschien
    beim Aufklappen der Kopie in der Baugruppe noch einmal. Dieses Objekt
    nimmt nichts auf und ist selbst im Baum ausgeblendet; im Baum steht nur
    die Kopie (Link) in der Baugruppe.

    Base/Normal liegen im Koordinatensystem der Form des Originals. Die
    Form wird ohne eigene Platzierung abgelegt (Lage ist in die Geometrie
    eingerechnet), wie es die Kopie ohne LinkTransform erwartet.
    """

    def __init__(self, obj):
        obj.Proxy = self
        self.setProperties(obj)

    def setProperties(self, obj):
        if not hasattr(obj, "Source"):
            obj.addProperty("App::PropertyLink", "Source", "Spiegeln", "Original-Bauteil")
        if not hasattr(obj, "Base"):
            obj.addProperty("App::PropertyVector", "Base", "Spiegeln", "Punkt auf der Spiegelebene")
        if not hasattr(obj, "Normal"):
            obj.addProperty("App::PropertyVector", "Normal", "Spiegeln", "Normale der Spiegelebene")
            obj.Normal = App.Vector(1, 0, 0)

    def onDocumentRestored(self, obj):
        self.setProperties(obj)

    def execute(self, obj):
        import Part

        src = obj.Source
        if src is None:
            return
        shape = Part.getShape(src).copy()
        placement = shape.Placement
        shape.Placement = App.Placement()
        shape.transformShape(placement.toMatrix(), True)
        normal = App.Vector(obj.Normal)
        if normal.Length < 1e-12:
            normal = App.Vector(1, 0, 0)
        result = shape.mirror(App.Vector(obj.Base), normal)
        result.Placement = App.Placement()
        obj.Shape = result
        obj.Placement = App.Placement()
        # Material vom Original, damit z. B. Masse und Kosten stimmen
        mat = getattr(src, "ShapeMaterial", None)
        if mat is not None and hasattr(obj, "ShapeMaterial"):
            try:
                if obj.ShapeMaterial.UUID != mat.UUID:
                    obj.ShapeMaterial = mat
            except Exception:
                pass

    def dumps(self):
        return None

    def loads(self, state):
        return None


def _newMirrorShape(doc, linked):
    m = doc.addObject("Part::FeaturePython", "DofMirror")
    MirrorShape(m)
    m.Label = "{} (gespiegelt)".format(linked.Label)
    m.Source = linked
    if App.GuiUp and m.ViewObject is not None:
        m.ViewObject.Proxy = 0  # Standard-Ansicht von Part, nimmt keine Kinder auf
        m.ViewObject.Visibility = False
        try:
            m.ViewObject.ShapeAppearance = linked.ViewObject.ShapeAppearance
        except Exception:
            pass
        DofCore.hideInTree(m)
    return m


def _isOldMirror(m):
    return m is not None and m.TypeId == "Part::Mirroring"


def syncMirrorShape(pat):
    """Legt den gespiegelten Koerper an / aktualisiert ihn. Rueckgabe: (Objekt, rel)."""
    src = pat.Source
    doc = pat.Document
    linked, _lt = sourceLinked(src)
    if linked.Document != doc:
        raise RuntimeError(
            "Spiegeln geht im Prototyp nur mit Bauteilen aus demselben Dokument."
        )
    X = displayTransform(src)
    # Ebene (global) -> Koordinaten des verlinkten Objekts
    base = X.inverse().multVec(App.Vector(pat.PlaneBase))
    normal = X.Rotation.inverted().multVec(App.Vector(pat.PlaneNormal))
    if _isOldMirror(pat.MirrorShape):
        migrateMirror(pat)
    m = pat.MirrorShape
    if m is None:
        m = _newMirrorShape(doc, linked)
        pat.MirrorShape = m
    if m.Source != linked:
        m.Source = linked
    m.Base = base
    m.Normal = normal
    m.recompute()  # Form sofort, die Hilfsbindungen der Kopie brauchen ihre Ecken
    # Kopie: Link (ohne LinkTransform) auf m mit Platzierung X
    ps = UtilsAssembly.getGlobalPlacement(wholeRef(src))
    rel = ps.inverse() * X
    return m, rel


def migrateMirror(pat):
    """Altes Part::Mirroring (bis 0.1) durch MirrorShape ersetzen.

    Gibt das Original im Baum wieder frei. Die Kopien zeigen danach auf das
    neue Objekt; Lage und Bindungen bleiben unveraendert.
    """
    old = pat.MirrorShape
    if not _isOldMirror(old):
        return False
    doc = pat.Document
    linked = old.Source
    m = _newMirrorShape(doc, linked)
    m.Base = old.Base
    m.Normal = old.Normal
    m.recompute()
    pat.MirrorShape = m
    for c in pat.Copies:
        if c is not None and c.LinkedObject == old:
            c.LinkedObject = m
    doc.removeObject(old.Name)
    return True


# ---------------------------------------------------------------------------
# Kopien und Bindungen
# ---------------------------------------------------------------------------


def _newCopy(pat, assembly, linkTarget, linkTransform, k):
    src = pat.Source
    link = assembly.newObject("App::Link", "DofCopy")
    link.LinkedObject = linkTarget
    if hasattr(link, "LinkTransform"):
        link.LinkTransform = linkTransform
    link.Label = "{} ({} {})".format(src.Label, TYPE_LABEL[pat.PatternType], k)
    return link


def syncPattern(pat):
    """Kopien und Bindungen passend zu den Musterwerten anlegen/aktualisieren.

    Nicht waehrend eines Recompute aufrufen.
    """
    doc = pat.Document
    assembly = DofCore.getAssembly(pat)
    src = pat.Source
    if src is None or assembly is None:
        return
    ps = UtilsAssembly.getGlobalPlacement(wholeRef(src))

    if pat.PatternType == "Spiegeln":
        m, rel = syncMirrorShape(pat)
        rels = [rel]
        target, lt = m, False
    else:
        if pat.MirrorShape is not None:
            name = pat.MirrorShape.Name
            pat.MirrorShape = None
            doc.removeObject(name)
        rels = instanceTransforms(pat)
        target, lt = sourceLinked(src)

    copies = [c for c in pat.Copies if c is not None]
    joints = [j for j in pat.Joints if j is not None]

    # ueberzaehlige entfernen
    while len(copies) > len(rels):
        c = copies.pop()
        j = joints.pop() if len(joints) > len(copies) else None
        if j is not None:
            DofCore.deleteDofJoint(j)
        doc.removeObject(c.Name)

    for k, rel in enumerate(rels):
        if k < len(copies):
            c = copies[k]
            if c.LinkedObject != target:
                c.LinkedObject = target
                if hasattr(c, "LinkTransform"):
                    c.LinkTransform = lt
            j = joints[k] if k < len(joints) else None
        else:
            c = _newCopy(pat, assembly, target, lt, k + 1)
            copies.append(c)
            j = None
        c.Label = "{} ({} {})".format(src.Label, TYPE_LABEL[pat.PatternType], k + 1)
        c.Placement = ps * rel  # schon passend legen, Solver muss nichts tun
        if j is None:
            j = DofCore.createDofJoint(assembly, wholeRef(src), wholeRef(c))
            DofCore.hideInTree(j)  # das Muster ist der Eintrag im Baum
            if k < len(joints):
                joints[k] = j
            else:
                joints.append(j)
        j.Label = "{} → Kopie {}".format(pat.Label, k + 1)
        for a in DofCore.AXES:
            setattr(j, DofCore.tProp(a), True)
            setattr(j, DofCore.rProp(a), True)
            setattr(j, DofCore.vProp(a), getattr(rel.Base, a))
        j.AxisMode = "Bauteil"
        j.LockedRotation = App.Placement(App.Vector(), rel.Rotation)
        DofCore.syncHelpers(j)

    pat.Copies = copies
    pat.Joints = joints
    pat.Status = "{} Kopie(n)".format(len(copies))
    _notifyCopiesChanged(src)


def _notifyCopiesChanged(src):
    """Abhaengige Objekte (z. B. Garnitur-Bohrungen) neu berechnen lassen."""
    try:
        import FstHole

        FstHole.touchForSource(src)
    except Exception as e:
        App.Console.PrintWarning("AET4FreeCAD: Bohrungen der Kopien: {}\n".format(e))


class DofPattern:
    def __init__(self, obj):
        obj.Proxy = self
        self.setProperties(obj)

    def setProperties(self, obj):
        def add(typ, name, group, doc):
            if not hasattr(obj, name):
                obj.addProperty(typ, name, group, doc)
                return True
            return False

        if add("App::PropertyEnumeration", "PatternType", "Muster", "Art des Musters"):
            obj.PatternType = PATTERN_TYPES
        add("App::PropertyLink", "Source", "Muster", "Original-Bauteil")
        if add("App::PropertyVector", "Dir1", "Rechteck", "Richtung 1 (Baugruppe)"):
            obj.Dir1 = App.Vector(1, 0, 0)
        if add("App::PropertyInteger", "Count1", "Rechteck", "Anzahl in Richtung 1"):
            obj.Count1 = 3
        if add("App::PropertyDistance", "Spacing1", "Rechteck", "Abstand in Richtung 1"):
            obj.Spacing1 = 100
        if add("App::PropertyVector", "Dir2", "Rechteck", "Richtung 2 (Baugruppe)"):
            obj.Dir2 = App.Vector(0, 1, 0)
        if add("App::PropertyInteger", "Count2", "Rechteck", "Anzahl in Richtung 2"):
            obj.Count2 = 1
        if add("App::PropertyDistance", "Spacing2", "Rechteck", "Abstand in Richtung 2"):
            obj.Spacing2 = 100
        add("App::PropertyVector", "AxisBase", "Radial", "Punkt auf der Drehachse (Baugruppe)")
        if add("App::PropertyVector", "AxisDir", "Radial", "Richtung der Drehachse (Baugruppe)"):
            obj.AxisDir = App.Vector(0, 0, 1)
        if add("App::PropertyInteger", "RadialCount", "Radial", "Anzahl inkl. Original"):
            obj.RadialCount = 4
        if add("App::PropertyAngle", "RadialAngle", "Radial", "Gesamtwinkel (360 = gleichmaessig rundum)"):
            obj.RadialAngle = 360
        add("App::PropertyVector", "PlaneBase", "Spiegeln", "Punkt auf der Spiegelebene (Baugruppe)")
        if add("App::PropertyVector", "PlaneNormal", "Spiegeln", "Normale der Spiegelebene (Baugruppe)"):
            obj.PlaneNormal = App.Vector(1, 0, 0)
        add("App::PropertyLinkGlobal", "MirrorShape", "Spiegeln", "Gespiegelter Koerper")
        add("App::PropertyLinkListHidden", "Copies", "Muster", "Kopien")
        add("App::PropertyLinkListHidden", "Joints", "Muster", "Bindungen der Kopien")
        add("App::PropertyString", "Status", "Muster", "Zustand")
        obj.setEditorMode("Status", 1)
        obj.setEditorMode("MirrorShape", 1)

    def onDocumentRestored(self, obj):
        self.setProperties(obj)
        if App.GuiUp and _isOldMirror(getattr(obj, "MirrorShape", None)):
            # Nicht waehrend des Ladens am Dokument aendern: danach umstellen.
            from PySide import QtCore

            name, docname = obj.Name, obj.Document.Name
            QtCore.QTimer.singleShot(0, lambda: _migrateLater(docname, name))

    def execute(self, obj):
        pass

    def dumps(self):
        return None

    def loads(self, state):
        return None


def _migrateLater(docname, name):
    try:
        doc = App.getDocument(docname)
        pat = doc.getObject(name)
        if pat is not None and migrateMirror(pat):
            doc.recompute()
            App.Console.PrintMessage(
                "AET4FreeCAD: Spiegelung '{}' auf neues Spiegel-Objekt umgestellt.\n".format(
                    pat.Label
                )
            )
    except Exception as e:
        App.Console.PrintWarning("AET4FreeCAD: Spiegelung umstellen: {}\n".format(e))


def isPattern(obj):
    return getattr(obj, "Proxy", None).__class__.__name__ == "DofPattern"


def createPattern(assembly, source, ptype):
    group = UtilsAssembly.getJointGroup(assembly)
    pat = group.newObject("App::FeaturePython", "DofPattern")
    DofPattern(pat)
    pat.PatternType = ptype
    pat.Label = "{} {}".format(TYPE_LABEL[ptype], source.Label)
    pat.Source = source
    # Part.getShape statt source.Shape: auch App::Part (z. B. Garnituren) hat dann eine Form
    c = Part.getShape(source).BoundBox.Center
    pat.AxisBase = c
    pat.PlaneBase = c
    if App.GuiUp:
        import DofPatternGui

        DofPatternGui.ViewProviderDofPattern(pat.ViewObject)
    return pat


def deletePattern(pat, keepCopies=False):
    doc = pat.Document
    for j in list(pat.Joints):
        if j is not None:
            DofCore.deleteDofJoint(j)
    if not keepCopies:
        for c in list(pat.Copies):
            if c is not None:
                doc.removeObject(c.Name)
        if pat.MirrorShape is not None:
            doc.removeObject(pat.MirrorShape.Name)
    doc.removeObject(pat.Name)
