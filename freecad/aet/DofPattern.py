# SPDX-License-Identifier: MIT
"""Muster fuer Baugruppen: Rechteck-Anordnung, Radial-Anordnung, Spiegeln.

Jede Kopie ist ein eigenes Bauteil (App::Link) und wird mit einer voll
gesperrten DoF-Bindung relativ zum Original gehalten. Bewegt sich das Original,
folgen die Kopien beim Loesen.

Richtungen, Achse und Spiegelebene werden in Baugruppen-Koordinaten gespeichert
und bei jeder Aktualisierung in das Koordinatensystem des Originals umgerechnet.
"""


import re

import FreeCAD as App
import Part

import UtilsAssembly
from . import DofCore
from . import AetLabel
from .AetI18n import enumKey, localizeEnum, setEnumKey, tr, trf

PATTERN_TYPES = ["Rechteck", "Radial", "Spiegeln"]
TYPE_LABEL = {"Rechteck": tr("Rechteck-Anordnung"), "Radial": tr("Radial-Anordnung"), "Spiegeln": tr("Spiegelung")}


def patternType(pat):
    """Eintrag aus PATTERN_TYPES (im Muster steht er in der Oberflaechensprache)."""
    return enumKey(pat, "PatternType", PATTERN_TYPES)


def _oldCopyLabel(label):
    """Automatische Bezeichnung bis 0.2, z. B. 'Lasche (Spiegelung 1)'."""
    return label.endswith(")")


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
    if patternType(pat) == "Rechteck":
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
    elif patternType(pat) == "Radial":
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
            obj.addProperty("App::PropertyLink", "Source", tr("Spiegeln"), tr("Original-Bauteil"))
        if not hasattr(obj, "Base"):
            obj.addProperty("App::PropertyVector", "Base", tr("Spiegeln"), tr("Punkt auf der Spiegelebene"))
        if not hasattr(obj, "Normal"):
            obj.addProperty("App::PropertyVector", "Normal", tr("Spiegeln"), tr("Normale der Spiegelebene"))
            obj.Normal = App.Vector(1, 0, 0)
        # Bohrungen von Garnituren (FstHole); global, weil die Garnitur in
        # einer Baugruppe liegt und dieses Objekt in der Dokumentwurzel
        if not hasattr(obj, "HoleSources"):
            obj.addProperty("App::PropertyLinkListGlobal", "HoleSources", tr("Bohrungen"), tr("Garnituren mit Bohrung"))
            obj.setEditorMode("HoleSources", 2)
        if not hasattr(obj, "HolePaths"):
            obj.addProperty("App::PropertyStringList", "HolePaths", tr("Bohrungen"), tr("Pfad der Kopie je Garnitur"))
            obj.setEditorMode("HolePaths", 2)
        if not hasattr(obj, "HoleKey"):
            obj.addProperty("App::PropertyString", "HoleKey", tr("Bohrungen"), tr("Lage der zuletzt geschnittenen Bohrungen"))
            obj.setEditorMode("HoleKey", 2)

    def onDocumentRestored(self, obj):
        self.setProperties(obj)
        _blankLater(obj)  # aeltere Dateien: Ansicht war ausgeblendet

    def execute(self, obj):
        import Part

        src = obj.Source
        if src is None:
            return
        shape = _sourceShape(src)
        placement = shape.Placement
        shape.Placement = App.Placement()
        shape.transformShape(placement.toMatrix(), True)
        normal = App.Vector(obj.Normal)
        if normal.Length < 1e-12:
            normal = App.Vector(1, 0, 0)
        result = shape.mirror(App.Vector(obj.Base), normal)
        if hasattr(obj, "HoleKey") and not getattr(obj, "HoleSources", None):
            obj.HoleKey = ""
        if getattr(obj, "HoleSources", None):
            try:
                from . import FstHole

                result = FstHole.cutMirror(obj, result)
            except Exception as e:
                App.Console.PrintWarning("Advanced Engineering Tools (Spiegeln): Bohrung: {}\n".format(e))
        result.Placement = App.Placement()
        obj.Placement = App.Placement()
        body = mirrorResult(obj)
        if body is not None:
            # Form im Spiegelkoerper (Part::Feature, ohne AET ladbar); dieses
            # Objekt selbst bleibt leer und zeichnet ohne AET nichts
            body.Shape = result
            body.Placement = App.Placement()
            obj.Shape = Part.Shape()
        else:
            obj.Shape = result  # aeltere Dateien bis zur Umstellung
        # Material vom Original, damit z. B. Masse und Kosten stimmen
        mat = getattr(src, "ShapeMaterial", None)
        for o in (obj, body):
            if o is None or mat is None or not hasattr(o, "ShapeMaterial"):
                continue
            try:
                if o.ShapeMaterial.UUID != mat.UUID:
                    o.ShapeMaterial = mat
            except Exception:
                pass

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProviderMirrorShape:
    """Ansicht des gespiegelten Koerpers.

    Std_MassProperties uebergeht Links auf ausgeblendete Objekte. Der Koerper
    bleibt daher eingeblendet, zeichnet sich aber nicht selbst (Schalter der
    Ansicht aus); sichtbar ist nur die Kopie (Link) in der Baugruppe. Im
    Baum steht er nicht und nimmt keine Kinder auf.
    """

    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        _blankLater(vobj.Object)

    def claimChildren(self):
        return []

    def onChanged(self, vobj, prop):
        if prop in ("Visibility", "DisplayMode", "ShowInTree"):
            _blankLater(vobj.Object)

    def onDelete(self, vobj, _subelements):
        # Spiegelkoerper (traegt die Form) mit entfernen
        body = mirrorResult(vobj.Object)
        if body is not None:
            vobj.Object.Document.removeObject(body.Name)
        return True

    def dumps(self):
        return None

    def loads(self, state):
        return None


def _blankLater(obj):
    if not App.GuiUp or obj is None:
        return
    from PySide import QtCore

    names = (obj.Document.Name, obj.Name)
    QtCore.QTimer.singleShot(0, lambda: blankMirrorShape(*names))


def blankMirrorShape(docname, name):
    """Gespiegelten Koerper messbar halten, ohne ihn doppelt zu zeichnen."""
    try:
        obj = App.getDocument(docname).getObject(name)
        vo = obj.ViewObject if obj is not None else None
    except Exception:
        return
    if vo is None:
        return
    if isMirrorShape(obj):
        body = mirrorResult(obj)
        if body is not None:
            blankMirrorShape(docname, body.Name)
        if not isinstance(getattr(vo, "Proxy", None), ViewProviderMirrorShape):
            ViewProviderMirrorShape(vo)
    elif not isMirrorBody(obj):
        return
    if getattr(vo, "ShowInTree", False):
        vo.ShowInTree = False
    if not vo.Visibility:
        vo.Visibility = True
    try:
        if vo.SwitchNode.whichChild.getValue() != -1:
            vo.SwitchNode.whichChild = -1
    except Exception:
        pass


def isMirrorShape(obj):
    return type(getattr(obj, "Proxy", None)).__name__ == "MirrorShape"


# Spiegelkoerper: Part::Feature mit der Form eines MirrorShape. Ohne AET bleibt
# er (anders als ein Part::FeaturePython) ausgeblendet gespeichert; die Kopien
# (Links) zeigen ihn. Die Verweis-Eigenschaft macht ihn abhaengig vom
# MirrorShape, so wird er nach diesem neu berechnet.
MIRROR_OF = "AetMirror"


def isMirrorBody(obj):
    try:
        return obj is not None and obj.TypeId == "Part::Feature" and isMirrorShape(getattr(obj, MIRROR_OF, None))
    except Exception:
        return False


def mirrorResult(m):
    """Spiegelkoerper eines MirrorShape (oder None)."""
    if m is None:
        return None
    for o in m.InList:
        if o.TypeId == "Part::Feature" and getattr(o, MIRROR_OF, None) is m:
            return o
    return None


def mirrorOf(obj):
    """MirrorShape zu einem MirrorShape oder seinem Spiegelkoerper (sonst None)."""
    if isMirrorShape(obj):
        return obj
    return getattr(obj, MIRROR_OF, None) if isMirrorBody(obj) else None


def _sourceShape(src):
    """Form der Quelle. Ist die Quelle selbst gespiegelt, liegt die Form im
    Spiegelkoerper; sie bekommt die Kennung der Spiegelform, damit die
    Elementnamen (und damit die Bezuege der Bindungen) gleich bleiben."""
    import Part

    m = mirrorOf(src)
    body = mirrorResult(m) if m is not None else None
    if body is None:
        return Part.getShape(src).copy()
    shape = Part.getShape(body).copy()
    shape.Tag = m.ID
    return shape


def ensureMirrorBody(m):
    """Spiegelkoerper zu m anlegen (oder vorhandenen liefern)."""
    body = mirrorResult(m)
    if body is not None:
        return body
    doc = m.Document
    body = doc.addObject("Part::Feature", "DofMirrorBody")
    body.addProperty("App::PropertyLink", MIRROR_OF, "AET", tr("Spiegel-Objekt, das diese Form berechnet"))
    body.setEditorMode(MIRROR_OF, 1)
    setattr(body, MIRROR_OF, m)
    AetLabel.setName(body, AetLabel.strip(m))
    if not m.Shape.isNull():
        body.Shape = m.Shape.copy()
    if App.GuiUp and body.ViewObject is not None:
        try:
            body.ViewObject.ShapeAppearance = m.ViewObject.ShapeAppearance
        except Exception:
            pass
        body.ViewObject.ShowInTree = False
        blankMirrorShape(doc.Name, body.Name)
    return body


def removeMirror(m):
    if m is None:
        return
    doc = m.Document
    body = mirrorResult(m)
    if body is not None:
        doc.removeObject(body.Name)
    doc.removeObject(m.Name)


def _retargetOverrides(doc, old, new):
    """Bohrungs-Abweichungen und geklemmte Teile sind nach Zielnamen gespeichert."""
    for o in doc.Objects:
        ov = list(getattr(o, "HoleOverrides", []) or [])
        if any(e.split("=", 1)[0] == old for e in ov):
            o.HoleOverrides = [(new + "=" + e.split("=", 1)[1]) if e.split("=", 1)[0] == old else e for e in ov]
        ct = list(getattr(o, "ClampedTargets", []) or [])
        if old in ct:
            o.ClampedTargets = [new if n == old else n for n in ct]


def mirrorsToConvert(doc):
    """MirrorShape ohne Spiegelkoerper oder mit Kopien, die noch direkt auf sie verlinken."""
    res = []
    for m in doc.Objects:
        if not isMirrorShape(m):
            continue
        if mirrorResult(m) is None or any(o.TypeId == "App::Link" and o.LinkedObject == m for o in m.InList):
            res.append(m)
    return res


def convertMirrors(doc):
    """Aeltere Dateien: Form in einen Spiegelkoerper legen, Kopien darauf verlinken.
    Nicht waehrend eines Recompute aufrufen. Ergebnis: Anzahl umgestellter Spiegelungen."""
    todo = mirrorsToConvert(doc)
    for m in todo:
        body = ensureMirrorBody(m)
        for o in list(m.InList):
            if o.TypeId == "App::Link" and o.LinkedObject == m:
                o.LinkedObject = body
        _retargetOverrides(doc, m.Name, body.Name)
    # Spiegelung einer gespiegelten Kopie behaelt die Spiegelform als Quelle
    # (Form aus deren Spiegelkoerper, siehe _sourceShape)
    for m in todo:
        m.touch()  # Form in den Spiegelkoerper, MirrorShape selbst leer
    if todo:
        doc.recompute()
    return len(todo)


class _MirrorSaveObserver:
    """Spiegelkoerper ausgeblendet speichern.

    Mit AET bleibt der Koerper eingeblendet (Masseeigenschaften), zeichnet sich
    aber nicht selbst (blankMirrorShape). Ohne AET fehlt diese Ansicht; er waere
    dann doppelt zur Kopie zu sehen. Daher steht er in der Datei ausgeblendet;
    die Kopie (Link) zeigt ihn trotzdem. Sichtbarkeit aendert das Dokument
    nicht (NoModify), es gilt nach dem Speichern weiter als gespeichert.
    """

    def __init__(self):
        self.shown = {}

    def slotStartSaveDocument(self, doc, _filename):
        names = []
        for o in doc.Objects:
            if (isMirrorShape(o) or isMirrorBody(o)) and o.Visibility:
                o.Visibility = False
                names.append(o.Name)
        self.shown[doc.Name] = names

    def slotFinishSaveDocument(self, doc, _filename):
        for name in self.shown.pop(doc.Name, []):
            o = doc.getObject(name)
            if o is not None:
                o.Visibility = True
                if App.GuiUp:
                    blankMirrorShape(doc.Name, name)

    def slotChangedObject(self, obj, prop):
        # Spiegelkoerper wieder eingeblendet (z. B. "Alles einblenden"): nicht selbst zeichnen
        if prop == "Visibility" and App.GuiUp and isMirrorBody(obj) and not App.isRestoring():
            try:
                _blankLater(obj)
            except Exception:
                pass


_mirrorSaveObserver = None


def installMirrorObserver():
    global _mirrorSaveObserver
    if _mirrorSaveObserver is None:
        _mirrorSaveObserver = _MirrorSaveObserver()
        App.addDocumentObserver(_mirrorSaveObserver)


installMirrorObserver()


def _mirrorName(linked):
    if AetLabel.suffixes():
        return trf("{} (gespiegelt)", AetLabel.strip(linked))
    return DofCore.baseName(linked)


def _patternName(ptype, source):
    if AetLabel.suffixes():
        return "{} {}".format(TYPE_LABEL[ptype], AetLabel.strip(source))
    return DofCore.baseName(source)


def _isAutoPatternName(pat):
    """Name aus createPattern (mit oder ohne Zusatz), evtl. mit Nummer von FreeCAD."""
    src = AetLabel.strip(pat.Source)
    label = re.sub(r"(?<=\D)\d{3}$", "", pat.Label)
    names = {src, DofCore.baseName(src)}
    names |= {"{} {}".format(TYPE_LABEL[patternType(pat)], n) for n in names}
    return pat.Label in names or label in names


def relabel(doc):
    """Automatische Bezeichnungen an die Einstellung 'Zusaetze an Kopien' anpassen.
    Selbst vergebene Namen bleiben."""
    prop = DofCore.AUTO_LABEL
    items = []
    for o in doc.Objects:
        if prop not in o.PropertiesList or isPartGroup(o):
            continue
        name, stored = AetLabel.strip(o), o.getPropertyByName(prop)
        if name in (stored, DofCore.baseName(stored)):
            items.append((o, DofCore.baseName(stored)))
    # erst neutrale Namen, damit die Nummern wieder in Anlagereihenfolge vergeben werden
    for o, _base in items:
        tmp = o.Name + "__aet"
        AetLabel.setName(o, tmp + AetLabel.suffix(o))
        setattr(o, prop, tmp)
    for o, base in items:
        DofCore.autoLabel(o, base)
    for pat in [x for x in doc.Objects if isPattern(x) and x.Source is not None]:
        if _isAutoPatternName(pat):
            AetLabel.setName(pat, _patternName(patternType(pat), pat.Source))
    for m in [x for x in doc.Objects if isMirrorShape(x) and x.Source is not None]:
        AetLabel.setName(m, _mirrorName(m.Source))
        body = mirrorResult(m)
        if body is not None:
            AetLabel.setName(body, m.Label + AetLabel.suffix(body))


def _newMirrorShape(doc, linked):
    m = doc.addObject("Part::FeaturePython", "DofMirror")
    MirrorShape(m)
    AetLabel.setName(m, _mirrorName(linked))
    m.Source = linked
    if App.GuiUp and m.ViewObject is not None:
        try:
            m.ViewObject.ShapeAppearance = linked.ViewObject.ShapeAppearance
        except Exception:
            pass
        ViewProviderMirrorShape(m.ViewObject)
    ensureMirrorBody(m)
    if App.GuiUp:
        blankMirrorShape(doc.Name, m.Name)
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
            tr("Spiegeln geht nur mit Bauteilen aus demselben Dokument.")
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
    ensureMirrorBody(m)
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


PART_GROUP = "AetPartGroup"


def _plainGroup(obj):
    """Einfache Gruppe (App::DocumentObjectGroup), in der obj liegt, oder None."""
    try:
        g = obj.getParentGroup()
    except Exception:
        return None
    if g is not None and g.TypeId == "App::DocumentObjectGroup":
        return g
    return None


def isPartGroup(obj):
    return obj is not None and obj.TypeId == "App::DocumentObjectGroup" and PART_GROUP in obj.PropertiesList


def _move(obj, frm, to):
    if frm is not None:
        frm.removeObject(obj)
    to.addObject(obj)


def copyContainer(pat, assembly):
    """Ort der Kopien: neben dem Original.

    Liegt das Original direkt in der Baugruppe, entsteht eine Gruppe
    'Name (n×)' fuer Original und Kopien (Garnituren: 'Verbindungsmittel').
    Liegt es schon in einer einfachen Gruppe, kommen die Kopien dorthin.
    Sonst (z. B. Unterbaugruppe) bleiben sie direkt in der Baugruppe.
    """
    src = pat.Source
    g = _plainGroup(src)
    if g is not None:
        return g
    try:
        par = src.getParentGroup()
    except Exception:
        par = None
    if par not in (None, assembly) or src not in assembly.Group:
        return assembly
    try:
        from . import FstGarnitur as G

        if G.isGarniturPart(src) or (G.isLink(src) and G.isFollower(src)):
            g = G.connectorGroup(assembly)
            _move(src, assembly, g)
            return g
    except ImportError:
        pass
    g = assembly.newObject("App::DocumentObjectGroup", "Bauteilgruppe")
    g.addProperty("App::PropertyString", PART_GROUP, "AET", "intern")
    g.setEditorMode(PART_GROUP, 2)
    setattr(g, PART_GROUP, DofCore.baseName(src))
    _move(src, assembly, g)
    syncGroupLabel(g)
    return g


def syncGroupLabel(g):
    """'Fußwinkel (4×)'; ein selbst vergebener Name bleibt."""
    if not isPartGroup(g):
        return
    own = DofCore.AUTO_LABEL in g.PropertiesList
    if own and g.Label != g.getPropertyByName(DofCore.AUTO_LABEL):
        return
    label = "{} ({}×)".format(getattr(g, PART_GROUP) or g.Name, len(g.Group))
    if g.Label != label:
        g.Label = label
    if not own:
        g.addProperty("App::PropertyString", DofCore.AUTO_LABEL, "AET", "intern")
        g.setEditorMode(DofCore.AUTO_LABEL, 2)
    setattr(g, DofCore.AUTO_LABEL, g.Label)


def updateCounts(obj, prop):
    """Anzahl nachfuehren, wenn sich eine Bauteilgruppe oder ein Muster aendert,
    z. B. weil eine Kopie von Hand geloescht wird. Laeuft in derselben
    Transaktion, Rueckgaengig nimmt also beides zurueck."""
    if prop == "Group" and isPartGroup(obj):
        syncGroupLabel(obj)
    elif prop == "Copies" and isPattern(obj) and getattr(obj, "Status", ""):
        status = trf("{} Kopie(n)", len([c for c in obj.Copies if c is not None]))
        if obj.Status != status:
            obj.Status = status


def dissolveGroupIfSingle(g):
    """Bauteilgruppe mit nur noch einem Teil aufloesen (letztes Muster geloescht)."""
    if not isPartGroup(g):
        return
    assembly = DofCore.getAssembly(g)
    if len(g.Group) > 1 or assembly is None:
        syncGroupLabel(g)
        return
    for o in list(g.Group):
        _move(o, g, assembly)
    g.Document.removeObject(g.Name)


def groupPattern(pat):
    """Original und Kopien eines Musters zusammenfassen (auch fuer alte Dateien).

    Bindungen verweisen direkt auf die Objekte; Pfade der FreeCAD-Bindungen
    ('Teil.Face1' ab der Baugruppe) loesen mit und ohne Gruppe auf.
    Rueckgabe: Anzahl verschobener Objekte.
    """
    assembly = DofCore.getAssembly(pat)
    if assembly is None or pat.Source is None:
        return 0
    before = _plainGroup(pat.Source)
    g = copyContainer(pat, assembly)
    n = 0 if before is not None or g is assembly else 1
    if g is assembly:
        return 0
    for c in pat.Copies:
        if c is not None and _plainGroup(c) is not g:
            _move(c, _plainGroup(c) or assembly, g)
            n += 1
    syncGroupLabel(g)
    return n


def _newCopy(pat, assembly, linkTarget, linkTransform, k):
    src = pat.Source
    link = copyContainer(pat, assembly).newObject("App::Link", "DofCopy")
    link.LinkedObject = linkTarget
    if hasattr(link, "LinkTransform"):
        link.LinkTransform = linkTransform
    DofCore.autoLabel(link, DofCore.baseName(src), new=True)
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

    if patternType(pat) == "Spiegeln":
        m, rel = syncMirrorShape(pat)
        rels = [rel]
        target, lt = ensureMirrorBody(m), False
        _retargetOverrides(doc, m.Name, target.Name)
    else:
        if pat.MirrorShape is not None:
            m = pat.MirrorShape
            pat.MirrorShape = None
            removeMirror(m)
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
        DofCore.autoLabel(c, DofCore.baseName(src), legacy=_oldCopyLabel)
        c.Placement = ps * rel  # schon passend legen, Solver muss nichts tun
        if j is None:
            j = DofCore.createDofJoint(assembly, wholeRef(src), wholeRef(c))
            DofCore.hideInTree(j)  # das Muster ist der Eintrag im Baum
            if k < len(joints):
                joints[k] = j
            else:
                joints.append(j)
        AetLabel.setName(j, trf("{} → Kopie {}", pat.Label, k + 1))
        for a in DofCore.AXES:
            setattr(j, DofCore.tProp(a), True)
            setattr(j, DofCore.rProp(a), True)
            setattr(j, DofCore.vProp(a), getattr(rel.Base, a))
        DofCore.setAxisMode(j, "Bauteil")
        j.LockedRotation = App.Placement(App.Vector(), rel.Rotation)
        DofCore.syncHelpers(j)

    pat.Copies = copies
    pat.Joints = joints
    pat.Status = trf("{} Kopie(n)", len(copies))
    syncGroupLabel(_plainGroup(src))
    if hasattr(pat, "SourceKey"):
        pat.SourceKey = sourceKey(pat)
    _notifyCopiesChanged(src)
    # Garnituren auf dem Original mitkopieren und ihre Bohrungen anpassen
    # (auch die Garnituren hinter Folge-Garnituren, wenn src selbst eine Kopie ist)
    garns = []
    for _s, g in garniturSourcesOn(src):
        if g not in garns:
            garns.append(g)
    for g in garns:
        try:
            from . import FstGarnitur

            FstGarnitur.rebuild(g)
        except Exception as e:
            App.Console.PrintWarning("Advanced Engineering Tools: Garnitur {}: {}\n".format(g.Label, e))


def _notifyCopiesChanged(src):
    """Abhaengige Objekte (z. B. Garnitur-Bohrungen) neu berechnen lassen."""
    try:
        from . import FstHole

        FstHole.touchForSource(src)
    except Exception as e:
        App.Console.PrintWarning("Advanced Engineering Tools: Bohrungen der Kopien: {}\n".format(e))


# ---------------------------------------------------------------------------
# Garnituren auf Kopien (Folge-Garnituren)
# ---------------------------------------------------------------------------


def garniturenOn(src):
    """Garnituren, die auf dem Bauteil src sitzen."""
    try:
        from . import FstGarnitur as G
    except ImportError:
        return []
    res = []
    for o in src.Document.Objects:
        if G.isGarniturPart(o):
            d = G.dataOf(o)
            if d is not None and d.Component == src.Name:
                res.append(o)
    return res


def garniturSourcesOn(src):
    """Was beim Mitkopieren auf src zu kopieren ist: [(Quelle, Garnitur)].

    Quelle ist die Garnitur selbst oder eine Folge-Garnitur (Link), die auf src
    sitzt, z. B. wenn src schon eine Spiegel- oder Anordnungskopie ist.
    Garnitur ist das eigentliche Garnitur-Bauteil dahinter.
    """
    try:
        from . import FstGarnitur as G
    except ImportError:
        return []
    res = [(g, g) for g in garniturenOn(src)]
    for o in src.Document.Objects:
        if G.isFollower(o) and getattr(o, G.FOLLOW_HOST, "") == src.Name:
            base = o.LinkedObject
            seen = 0
            while base is not None and not G.isGarniturPart(base) and G.isLink(base) and seen < 10:
                base = base.LinkedObject
                seen += 1
            if base is not None and G.isGarniturPart(base):
                res.append((o, base))
    return res


def _mirrorPoint(p, base, n):
    return p - n * (2.0 * (p - base).dot(n))


def copyMap(pat, copy):
    """Funktion: globale Lage auf dem Original -> globale Lage auf der Kopie.

    Anordnen: starre Verschiebung/Drehung. Spiegeln: Punkt und Richtungen
    werden gespiegelt, y wird aus z und x neu gebildet (rechtshaendig), damit
    eine Garnitur als normales Bauteil (Link) gesetzt werden kann.
    """
    from . import FstGarnitur as G

    src = pat.Source
    fsrc = G.childFrame(G.parentFrameOf(src), src)
    fcopy = G.childFrame(G.parentFrameOf(copy), copy)
    if patternType(pat) != "Spiegeln" or pat.MirrorShape is None:
        t = fcopy * fsrc.inverse()
        return lambda plc: t * plc

    m = pat.MirrorShape
    a = (G.parentFrameOf(src) * displayTransform(src)).inverse()
    base = App.Vector(m.Base)
    n = App.Vector(m.Normal)
    n = n.normalize() if n.Length > 1e-12 else App.Vector(1, 0, 0)

    def pmap(p):
        return fcopy.multVec(_mirrorPoint(a.multVec(p), base, n))

    def dmap(d):
        dl = a.Rotation.multVec(d)
        return fcopy.Rotation.multVec(dl - n * (2.0 * dl.dot(n)))

    def f(plc):
        o = pmap(plc.Base)
        x = dmap(plc.Rotation.multVec(App.Vector(1, 0, 0)))
        z = dmap(plc.Rotation.multVec(App.Vector(0, 0, 1)))
        y = z.cross(x)
        mat = App.Matrix(x.x, y.x, z.x, 0, x.y, y.y, z.y, 0, x.z, y.z, z.z, 0, 0, 0, 0, 1)
        return App.Placement(o, App.Rotation(mat))

    return f


def sourceKey(pat):
    """Lage des Originals und Bezug des Musters (Ebene, Achse, Richtungen), gerundet.

    Die Bindungen halten eine Kopie starr zum Original. Bewegt es sich (z. B.
    durch eine geaenderte Bindung), muss neu gespiegelt bzw. neu angeordnet
    werden: Ebene, Achse und Richtungen gehoeren zur Baugruppe."""
    ptype = patternType(pat) if hasattr(pat, "PatternType") else ""
    if not ptype or pat.Source is None:
        return ""

    def f(v, n=3):
        return "{:.{}f}".format(round(v, n) or 0.0, n)

    try:
        ps = UtilsAssembly.getGlobalPlacement(wholeRef(pat.Source))
    except Exception:
        return ""
    q = ps.Rotation.Q
    if q[3] < 0:  # q und -q sind dieselbe Drehung
        q = tuple(-c for c in q)
    vals = [f(c) for c in ps.Base] + [f(c, 6) for c in q]
    if ptype == "Spiegeln":
        vals += [f(c) for c in pat.PlaneBase] + [f(c, 6) for c in pat.PlaneNormal]
    elif ptype == "Radial":
        vals += [f(c) for c in pat.AxisBase] + [f(c, 6) for c in pat.AxisDir]
    else:
        vals += [f(c, 6) for c in pat.Dir1] + [f(c, 6) for c in pat.Dir2]
    return ",".join(vals)


def _copiesOff(pat):
    """Liegt eine Kopie der Anordnung nicht mehr dort, wo sie hingehoert?"""
    ps = UtilsAssembly.getGlobalPlacement(wholeRef(pat.Source))
    copies = [c for c in pat.Copies if c is not None]
    for c, rel in zip(copies, instanceTransforms(pat)):
        have, want = c.Placement, ps * rel
        if (have.Base - want.Base).Length > 0.01:
            return True
        for v in (App.Vector(1, 0, 0), App.Vector(0, 1, 0)):
            if (have.Rotation.multVec(v) - want.Rotation.multVec(v)).Length > 1e-4:
                return True
    return False


def stalePatterns(doc):
    """Muster, deren Original sich seit dem letzten Aktualisieren bewegt hat:
    Spiegelungen immer, Anordnungen nur, wenn ihre Kopien nicht mehr passen
    (z. B. reicht beim Verschieben einer Rechteck-Anordnung die Bindung)."""
    res = []
    for o in doc.Objects:
        try:
            if isPatternObj(o) and hasattr(o, "SourceKey") and o.Copies and sourceKey(o) != o.SourceKey:
                if patternType(o) == "Spiegeln" or _copiesOff(o):
                    res.append(o)
        except Exception:
            continue
    return res


def isPatternObj(obj):
    return isPattern(obj) or (hasattr(obj, "PatternType") and hasattr(obj, "Copies") and hasattr(obj, "Joints"))


def _followers(pat):
    from . import FstGarnitur as G

    return [
        o for o in pat.Document.Objects
        if G.isFollower(o) and getattr(o, G.FOLLOW_PATTERN, "") == pat.Name
    ]


def syncFollowers(pat, helpers=True):
    """Folge-Garnituren: je Garnitur auf dem Original und je Kopie ein Link auf
    die Garnitur, an der Kopie fest gebunden. Ihre Bohrungen in der Kopie
    entstehen nicht doppelt (die Kopie zeigt die Geometrie des Originals).

    Nicht waehrend eines Recompute aufrufen.
    """
    try:
        from . import FstGarnitur as G
    except ImportError:
        return
    doc = pat.Document
    src = pat.Source
    assembly = DofCore.getAssembly(pat)
    existing = _followers(pat)
    if src is None or assembly is None:
        for f in existing:
            G.removeFollower(f)
        return
    # auch Folge-Garnituren, wenn src selbst eine Kopie ist (Spiegelung einer Spiegelung)
    sources = garniturSourcesOn(src) if getattr(pat, "IncludeGarnituren", True) else []
    copies = [c for c in pat.Copies if c is not None]

    def sourceName(f):
        return getattr(f, G.FOLLOW_SOURCE, "") or (f.LinkedObject.Name if f.LinkedObject is not None else "")

    have = {}
    for f in existing:
        key = (sourceName(f), getattr(f, G.FOLLOW_HOST))
        if key in have:
            G.removeFollower(f)
        else:
            have[key] = f
    wanted = [(s, g, c) for s, g in sources for c in copies]
    keys = {(s.Name, c.Name) for s, g, c in wanted}
    for key, f in list(have.items()):
        if key not in keys or f.LinkedObject is None:
            G.removeFollower(f)
            del have[key]

    for s, g, c in wanted:
        f = have.get((s.Name, c.Name))
        created = None
        if f is None:
            f = created = G.connectorGroup(assembly).newObject("App::Link", "GarniturKopie")
            # immer auf die eigentliche Garnitur: so bohrt sie auch die
            # anderen geklemmten Teile an der Lage der Kopie
            f.LinkedObject = g
            G._mark(f, G.FOLLOW_HOST, c.Name)
            G._mark(f, G.FOLLOW_PATTERN, pat.Name)
            if s is not g:
                G._mark(f, G.FOLLOW_SOURCE, s.Name)
        DofCore.autoLabel(f, DofCore.baseName(g), new=f is created,
                          legacy=lambda l: _oldCopyLabel(l) or G.isAutoGarniturLabel(l))
        gplc = G.childFrame(G.parentFrameOf(s), s)
        target = copyMap(pat, c)(gplc)
        f.Placement = G.parentFrameOf(f).inverse() * target
        jn = getattr(f, G.FOLLOW_JOINT, "")
        dj = doc.getObject(jn) if jn else None
        if dj is None:
            dj = DofCore.createDofJoint(assembly, wholeRef(c), wholeRef(f))
            DofCore.hideInTree(dj)
            for a in DofCore.AXES:
                setattr(dj, DofCore.tProp(a), True)
                setattr(dj, DofCore.rProp(a), True)
            G._mark(f, G.FOLLOW_JOINT, dj.Name)
        AetLabel.setName(dj, "{} → {}".format(f.Label, c.Label))
        DofCore.captureCurrent(dj)
        if helpers:  # braucht die fertige Form der Garnitur (Ecken)
            DofCore.syncHelpers(dj)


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

        if add("App::PropertyEnumeration", "PatternType", tr("Muster"), tr("Art des Musters")):
            obj.PatternType = PATTERN_TYPES
        localizeEnum(obj, "PatternType", PATTERN_TYPES)
        add("App::PropertyLink", "Source", tr("Muster"), tr("Original-Bauteil"))
        if add("App::PropertyVector", "Dir1", tr("Rechteck"), tr("Richtung 1 (Baugruppe)")):
            obj.Dir1 = App.Vector(1, 0, 0)
        if add("App::PropertyInteger", "Count1", tr("Rechteck"), tr("Anzahl in Richtung 1")):
            obj.Count1 = 3
        if add("App::PropertyDistance", "Spacing1", tr("Rechteck"), tr("Abstand in Richtung 1")):
            obj.Spacing1 = 100
        if add("App::PropertyVector", "Dir2", tr("Rechteck"), tr("Richtung 2 (Baugruppe)")):
            obj.Dir2 = App.Vector(0, 1, 0)
        if add("App::PropertyInteger", "Count2", tr("Rechteck"), tr("Anzahl in Richtung 2")):
            obj.Count2 = 1
        if add("App::PropertyDistance", "Spacing2", tr("Rechteck"), tr("Abstand in Richtung 2")):
            obj.Spacing2 = 100
        add("App::PropertyVector", "AxisBase", tr("Radial"), tr("Punkt auf der Drehachse (Baugruppe)"))
        if add("App::PropertyVector", "AxisDir", tr("Radial"), tr("Richtung der Drehachse (Baugruppe)")):
            obj.AxisDir = App.Vector(0, 0, 1)
        if add("App::PropertyInteger", "RadialCount", tr("Radial"), tr("Anzahl inkl. Original")):
            obj.RadialCount = 4
        if add("App::PropertyAngle", "RadialAngle", tr("Radial"), tr("Gesamtwinkel (360 = gleichmäßig rundum)")):
            obj.RadialAngle = 360
        add("App::PropertyVector", "PlaneBase", tr("Spiegeln"), tr("Punkt auf der Spiegelebene (Baugruppe)"))
        if add("App::PropertyVector", "PlaneNormal", tr("Spiegeln"), tr("Normale der Spiegelebene (Baugruppe)")):
            obj.PlaneNormal = App.Vector(1, 0, 0)
        add("App::PropertyLinkGlobal", "MirrorShape", tr("Spiegeln"), tr("Gespiegelter Körper"))
        if add("App::PropertyBool", "IncludeGarnituren", tr("Muster"), tr("Garnituren auf dem Original mitkopieren")):
            obj.IncludeGarnituren = True
        add("App::PropertyLinkListHidden", "Copies", tr("Muster"), tr("Kopien"))
        add("App::PropertyLinkListHidden", "Joints", tr("Muster"), tr("Bindungen der Kopien"))
        add("App::PropertyString", "Status", tr("Muster"), tr("Zustand"))
        if add("App::PropertyString", "SourceKey", tr("Muster"), tr("Lage des Originals beim letzten Aktualisieren")):
            obj.setEditorMode("SourceKey", 2)
        if add("App::PropertyString", "Batch", tr("Muster"), tr("Gemeinsam angelegte Muster (mehrere Bauteile)")):
            obj.setEditorMode("Batch", 2)
        obj.setEditorMode("Status", 1)
        obj.setEditorMode("MirrorShape", 1)

    def onDocumentRestored(self, obj):
        self.setProperties(obj)
        if App.GuiUp:
            # nach dem Laden: Original und Kopien in eine Gruppe (Dateien bis 0.2)
            from PySide import QtCore

            dn = obj.Document.Name
            QtCore.QTimer.singleShot(0, lambda: _groupLater(dn))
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


def _groupLater(docname):
    try:
        doc = App.getDocument(docname)
    except Exception:
        return
    n = 0
    for pat in [o for o in doc.Objects if isPattern(o)]:
        try:
            n += groupPattern(pat)
        except Exception as e:
            App.Console.PrintWarning("Advanced Engineering Tools: {}\n".format(e))
    if n:
        App.Console.PrintMessage(
            trf("Advanced Engineering Tools: {} Bauteil(e) mit ihren Kopien gruppiert.\n", n))


def _migrateLater(docname, name):
    try:
        doc = App.getDocument(docname)
        pat = doc.getObject(name)
        if pat is not None and migrateMirror(pat):
            doc.recompute()
            App.Console.PrintMessage(
                trf("Advanced Engineering Tools: Spiegelung '{}' auf neues Spiegel-Objekt umgestellt.\n", pat.Label)
            )
    except Exception as e:
        App.Console.PrintWarning("Advanced Engineering Tools: Spiegelung umstellen: {}\n".format(e))


def isPattern(obj):
    return getattr(obj, "Proxy", None).__class__.__name__ == "DofPattern"


# Einstellungen, die alle Muster einer gemeinsamen Anlage (mehrere Bauteile) teilen
SHARED = ("Dir1", "Count1", "Spacing1", "Dir2", "Count2", "Spacing2", "AxisBase", "AxisDir",
          "RadialCount", "RadialAngle", "PlaneBase", "PlaneNormal", "IncludeGarnituren")


def batchOf(pat):
    """Alle Muster, die mit pat zusammen angelegt wurden (gleiche Art), pat zuerst."""
    b = getattr(pat, "Batch", "")
    if not b:
        return [pat]
    others = [o for o in pat.Document.Objects
              if o is not pat and isPattern(o) and getattr(o, "Batch", "") == b
              and patternType(o) == patternType(pat) and o.Source is not None]
    return [pat] + others


def copySettings(dst, src):
    for prop in SHARED:
        if hasattr(src, prop) and hasattr(dst, prop):
            setattr(dst, prop, getattr(src, prop))


def patternOutputs(doc):
    """Namen aller Kopien und Spiegelkoerper von Mustern (keine moeglichen Originale)."""
    names = set()
    for o in doc.Objects:
        if isPattern(o):
            names.update(c.Name for c in o.Copies if c is not None)
            if getattr(o, "MirrorShape", None) is not None:
                names.add(o.MirrorShape.Name)
                body = mirrorResult(o.MirrorShape)
                if body is not None:
                    names.add(body.Name)
    return names


def createPattern(assembly, source, ptype):
    group = UtilsAssembly.getJointGroup(assembly)
    pat = group.newObject("App::FeaturePython", "DofPattern")
    DofPattern(pat)
    setEnumKey(pat, "PatternType", PATTERN_TYPES, ptype)
    AetLabel.setName(pat, _patternName(ptype, source))
    pat.Source = source
    # Part.getShape statt source.Shape: auch App::Part (z. B. Garnituren) hat dann eine Form
    c = Part.getShape(source).BoundBox.Center
    pat.AxisBase = c
    pat.PlaneBase = c
    if App.GuiUp:
        from . import DofPatternGui

        DofPatternGui.ViewProviderDofPattern(pat.ViewObject)
        pat.ViewObject.Visibility = False  # neue Muster ausgeblendet
    return pat


def deletePattern(pat, keepCopies=False):
    doc = pat.Document
    group = _plainGroup(pat.Source) if pat.Source is not None else None
    try:
        from . import FstGarnitur as G

        for f in _followers(pat):
            G.removeFollower(f)
    except ImportError:
        pass
    for j in list(pat.Joints):
        if j is not None:
            DofCore.deleteDofJoint(j)
    if not keepCopies:
        for c in list(pat.Copies):
            if c is not None:
                doc.removeObject(c.Name)
        if pat.MirrorShape is not None:
            removeMirror(pat.MirrorShape)
    doc.removeObject(pat.Name)
    if group is not None:
        dissolveGroupIfSingle(group)
