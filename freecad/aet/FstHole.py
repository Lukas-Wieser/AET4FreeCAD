# SPDX-License-Identifier: MIT
"""Bohrungen fuer Garnituren.

- In PartDesign-Bodies (gleiches Dokument) ein parametrisches Feature
  (PartDesign::FeaturePython) an der Spitze des Bodies. Es zieht die
  Bohrungszylinder der Garnitur und aller ihrer Kopien (Links, z. B. aus der
  Rechteck-Anordnung) von der Form ab.
- In BIM-Teilen (Arch/BIM-Bauteile mit Subtractions, z. B. Profile und Platten)
  ein ausgeblendeter Bohrungskoerper je Bauteil (Part::Feature) in dessen
  Subtractions: die Bohrungen aller Garnituren, die das Bauteil klemmen.
- Fuer alle anderen Teile wird nichts veraendert: die Garnitur bekommt einen
  ausgeblendeten Bohrungskoerper, den man selbst abziehen kann.

Die Lage des Bodies wird bei jeder Berechnung ueber den gespeicherten Pfad
(Baugruppe/Bauteil/...) bestimmt; so folgt die Bohrung, wenn Blech oder
Garnitur bewegt werden.
"""

import FreeCAD as App
import Part

from . import AetLabel
from .AetI18n import tr, trf

from . import FstGarnitur as G

HOLE_TYPE = "GarniturHole"


class GarniturHole:
    def __init__(self, obj):
        obj.Proxy = self
        self.setProperties(obj)

    def setProperties(self, obj):
        if not hasattr(obj, "Garnitur"):
            # LinkGlobal: die Garnitur liegt ausserhalb des Bodies
            obj.addProperty(
                "App::PropertyLinkGlobal", "Garnitur", tr("Bohrung"), tr("Garnitur, deren Bohrungen geschnitten werden")
            )
        if not hasattr(obj, "BodyPath"):
            obj.addProperty("App::PropertyStringList", "BodyPath", tr("Bohrung"), tr("Pfad zum Body in der Baugruppe"))
            obj.setEditorMode("BodyPath", 1)
        if not hasattr(obj, "ToolKey"):
            obj.addProperty("App::PropertyString", "ToolKey", tr("Bohrung"), tr("Lage der zuletzt geschnittenen Bohrungen"))
            obj.setEditorMode("ToolKey", 2)

    def onDocumentRestored(self, obj):
        self.setProperties(obj)

    def execute(self, obj):
        base = obj.BaseFeature.Shape.copy() if obj.BaseFeature is not None else Part.Shape()
        args = _toolArgs(obj)
        obj.ToolKey = G.holeKey(obj.Garnitur, *args) if args and not base.isNull() else ""
        if base.isNull() or args is None:
            obj.Shape = base
            return
        # Geometrie des Bodies liegt in Body-Koordinaten; Werkzeug dorthin umrechnen
        tool = G.holeTool(obj.Garnitur, *args)
        if tool is None:
            obj.Shape = base
            return
        # Die Basisform direkt schneiden (ihre Lage ist Teil der Geometrie).
        # Die Lage vorher auf Null zu setzen, zerstoert die Elementnamen;
        # dann verlieren Bindungen auf dieses Teil ihre Bezuege.
        obj.Shape = base.cut(tool)

    def dumps(self):
        return None

    def loads(self, state):
        return None


def _toolArgs(obj):
    """(toLocal, target) fuer das Bohrungswerkzeug eines Features, oder None."""
    if obj.Garnitur is None or G.dataOf(obj.Garnitur) is None:
        return None
    frame = G.frameByPath(obj.Document, list(obj.BodyPath))
    if frame is None:
        return None
    body = bodyOf(obj)
    return frame.inverse(), (body.Name if body else None)


def _mirrorKey(mirror):
    keys = []
    for part, path in zip(mirror.HoleSources, mirror.HolePaths):
        if part is None or G.dataOf(part) is None or not path:
            continue
        frame = G.frameByPath(mirror.Document, path.split("/"))
        if frame is None:
            continue
        keys.append(part.Name + ":" + G.holeKey(part, frame.inverse(), mirror.Name))
    return "|".join(keys)


def refresh(obj):
    """Veraltete Bohrung (aus staleHoles) neu berechnen lassen."""
    if isBim(obj):
        updateBim(obj)
    else:
        obj.touch()


def staleHoles(doc):
    """Bohrungs-Features und Spiegel, deren Bohrungen nicht mehr zur aktuellen Lage
    der Garnituren passen (z. B. nachdem der Assembly-Solver Teile bewegt hat).
    Der Solver laeuft am Ende des Recompute, also nach den Bohrungen."""
    stale = []
    for o in doc.Objects:
        try:
            if isHole(o):
                args = _toolArgs(o)
                key = G.holeKey(o.Garnitur, *args) if args else ""
                if key != o.ToolKey:
                    stale.append(o)
            elif isMirror(o) and hasattr(o, "HoleKey"):
                if _mirrorKey(o) != o.HoleKey:
                    stale.append(o)
            elif isBim(o):
                if _bimKey(o) != o.HoleKey:
                    stale.append(o)
        except Exception:
            continue
    return stale


def isHole(obj):
    return type(getattr(obj, "Proxy", None)).__name__ == HOLE_TYPE


def bodyOf(feature):
    for o in feature.InList:
        if o.TypeId == "PartDesign::Body":
            return o
    return None


def _newHole(body, part, path):
    f = body.newObject("PartDesign::FeaturePython", "Bohrung")
    GarniturHole(f)
    f.Garnitur = part
    f.BodyPath = path
    AetLabel.setName(f, trf("Bohrung ({})", part.Label))
    if App.GuiUp:
        from . import FstGarniturGui

        FstGarniturGui.ViewProviderHole(f.ViewObject)
    return f


def removeFeature(f):
    doc = f.Document
    body = bodyOf(f)
    wasTip = body is not None and body.Tip == f
    if body is not None:
        try:
            body.removeObject(f)
        except Exception:
            pass
    doc.removeObject(f.Name)
    # PartDesign blendet beim Anhaengen das bisherige Spitzen-Feature aus.
    # Beim Entfernen ueber die API wird es nicht wieder eingeblendet, dann
    # zeigt der Body (und jeder Link darauf) nichts mehr an.
    if wasTip and body.Tip is not None:
        try:
            body.Tip.Visibility = True
        except Exception:
            pass


def _features(data):
    doc = data.Document
    return [f for f in (doc.getObject(n) for n in data.HoleFeatures) if f is not None and isHole(f)]


# -- gespiegelte Teile (DofPattern.MirrorShape) -------------------------------


def isMirror(obj):
    return type(getattr(obj, "Proxy", None)).__name__ == "MirrorShape" and hasattr(obj, "HoleSources")


def mirrorFor(obj):
    """MirrorShape zu einem MirrorShape oder seinem Spiegelkoerper (DofPattern.MIRROR_OF)."""
    if isMirror(obj):
        return obj
    m = getattr(obj, "AetMirror", None)
    return m if m is not None and isMirror(m) else None


def _mirrorTarget(mirror):
    """Name, unter dem die Kopien den gespiegelten Koerper klemmen (Spiegelkoerper)."""
    for o in mirror.InList:
        if o.TypeId == "Part::Feature" and getattr(o, "AetMirror", None) is mirror:
            return o.Name
    return mirror.Name


def _mirrors(data):
    doc = data.Document
    return [m for m in (doc.getObject(n) for n in getattr(data, "HoleMirrors", [])) if m is not None and isMirror(m)]


def _setMirrorEntry(mirror, part, path):
    srcs = list(mirror.HoleSources)
    paths = list(mirror.HolePaths)
    paths += [""] * (len(srcs) - len(paths))
    entry = "/".join(path) if path is not None else None
    if part in srcs:
        i = srcs.index(part)
        if entry is None:
            del srcs[i]
            del paths[i]
        else:
            paths[i] = entry
    elif entry is not None:
        srcs.append(part)
        paths.append(entry)
    mirror.HoleSources = srcs
    mirror.HolePaths = paths[: len(srcs)]
    mirror.touch()


def cutMirror(mirror, shape):
    """Von MirrorShape.execute aufgerufen: Bohrungen der eingetragenen Garnituren abziehen."""
    if hasattr(mirror, "HoleKey"):
        mirror.HoleKey = _mirrorKey(mirror)
    tools = []
    for part, path in zip(mirror.HoleSources, mirror.HolePaths):
        if part is None or G.dataOf(part) is None or not path:
            continue
        frame = G.frameByPath(mirror.Document, path.split("/"))
        if frame is None:
            continue
        t = G.holeTool(part, toLocal=frame.inverse(), target=_mirrorTarget(mirror))
        if t is not None:
            tools.append(t)
    if not tools:
        return shape
    tool = tools[0] if len(tools) == 1 else Part.makeCompound(tools)
    return shape.cut(tool)


# -- BIM-Bauteile (Arch/BIM-Komponenten mit Subtractions) ------------------------
# Ein ausgeblendeter Koerper je gebohrtem Bauteil traegt die Bohrungen aller Garnituren, die es klemmen, und steht in
# den Subtractions des Bauteils (ein Boolean je Bauteil). Die Garnituren stehen nur als Namen darin (keine
# Abhaengigkeit): ein Recompute der Garnituren berechnet die Bauteile nicht neu. Der Koerper wird nur dann neu
# berechnet, wenn sich seine Bohrungen geaendert haben (Schluessel aus Lage, Richtung, Radius, Tiefe), beim Aufbau
# einer Garnitur (sync) oder wenn der Assembly-Solver Teile bewegt hat (staleHoles).

BIM_MARK = "AetBimHoles"  # Kennzeichen des Bohrungskoerpers (Part::Feature)
BIM_HOLES = True  # fuer Skripte (z. B. Nodus): AET bohrt BIM-Bauteile selbst

# Der Bohrungskoerper ist ein einfaches Part::Feature (kein Python-Objekt): ohne AET laedt FreeCAD ihn
# ausgeblendet, mit seiner gespeicherten Form, und das Bauteil zieht ihn weiter ab. AET schreibt die Form
# selbst (updateBim), sobald sich die Bohrungen geaendert haben.


def _bimProperties(obj):
    def add(typ, name, doc, mode=2):
        if name not in obj.PropertiesList:
            obj.addProperty(typ, name, tr("Bohrung"), doc)
            obj.setEditorMode(name, mode)

    add("App::PropertyBool", BIM_MARK, tr("Bohrungen einer Garnitur in einem BIM-Bauteil"))
    add("App::PropertyString", "HoleTarget", tr("BIM-Bauteil, von dem die Bohrungen abgezogen werden"), 1)
    add("App::PropertyStringList", "HoleSources", tr("Garnituren (Namen)"), 1)
    add("App::PropertyStringList", "HolePaths", tr("Pfad zum Bauteil je Garnitur"))
    add("App::PropertyString", "HoleKey", tr("Lage der zuletzt geschnittenen Bohrungen"))


def updateBim(obj):
    """Bohrungen neu in den Koerper schreiben (das Bauteil folgt beim naechsten Recompute)."""
    tools = _bimTools(obj)
    obj.HoleKey = _bimKey(obj)
    obj.Shape = Part.makeCompound(tools) if tools else Part.Shape()


def isBim(obj):
    try:
        return obj is not None and obj.TypeId == "Part::Feature" and BIM_MARK in obj.PropertiesList
    except Exception:
        return False


def isBimTarget(obj, tgt, doc):
    """BIM-Bauteil, das selbst (nicht ueber einen Link) geklemmt wird: Arch/BIM-Komponente mit Subtractions."""
    if obj is not tgt or tgt.Document != doc or tgt.TypeId != "Part::FeaturePython":
        return False
    if "Subtractions" not in tgt.PropertiesList:
        return False
    return hasattr(getattr(tgt, "Proxy", None), "processSubShapes")  # ArchComponent.Component und Ableitungen


def _bimToLocal(doc, target, path):
    """Global -> System, in dem das Bauteil seine Subtractions abzieht (das seines Containers)."""
    frame = G.frameByPath(doc, path.split("/")) if path else None
    if frame is None or target is None:
        return None
    return target.Placement.multiply(frame.inverse())


def _bimTools(obj):
    doc = obj.Document
    target = doc.getObject(obj.HoleTarget)
    paths = list(obj.HolePaths) + [""] * len(obj.HoleSources)
    tools = []
    for name, path in zip(obj.HoleSources, paths):
        part = doc.getObject(name)
        if part is None or G.dataOf(part) is None or not G.dataOf(part).MakeHoles:
            continue
        toLocal = _bimToLocal(doc, target, path)
        if toLocal is None:
            continue
        t = G.holeTool(part, toLocal=toLocal, target=obj.HoleTarget)
        if t is not None:
            tools.append(t)
    return tools


def _bimKey(obj):
    doc = obj.Document
    target = doc.getObject(obj.HoleTarget)
    paths = list(obj.HolePaths) + [""] * len(obj.HoleSources)
    keys = []
    for name, path in zip(obj.HoleSources, paths):
        part = doc.getObject(name)
        if part is None or G.dataOf(part) is None or not G.dataOf(part).MakeHoles:
            continue
        toLocal = _bimToLocal(doc, target, path)
        if toLocal is None:
            continue
        keys.append(name + ":" + G.holeKey(part, toLocal, obj.HoleTarget))
    return "|".join(keys)


def bimFor(target):
    """Bohrungskoerper eines BIM-Bauteils (aus seinen Subtractions) oder None."""
    for o in getattr(target, "Subtractions", []) or []:
        if isBim(o) and o.HoleTarget == target.Name:
            return o
    return None


def _newBim(target):
    doc = target.Document
    f = doc.addObject("Part::Feature", "BimBohrungen")
    _bimProperties(f)
    setattr(f, BIM_MARK, True)
    f.HoleTarget = target.Name
    AetLabel.setName(f, trf("Bohrungen ({})", target.Label))
    f.Visibility = False
    target.Subtractions = list(target.Subtractions or []) + [f]
    return f


def _removeBim(f):
    doc = f.Document
    target = doc.getObject(f.HoleTarget)
    if target is not None and f in (getattr(target, "Subtractions", []) or []):
        target.Subtractions = [x for x in target.Subtractions if x != f]
    doc.removeObject(f.Name)


def _setBimEntry(f, part, path):
    """Garnitur part (Pfad path zum Bauteil) eintragen, aendern oder mit path=None austragen.
    Ohne Eintraege wird der Koerper entfernt. Ergebnis: der Koerper oder None."""
    srcs = list(f.HoleSources)
    paths = list(f.HolePaths) + [""] * len(srcs)
    entry = "/".join(path) if path is not None else None
    if part.Name in srcs:
        i = srcs.index(part.Name)
        if entry is None:
            del srcs[i]
            del paths[i]
        else:
            paths[i] = entry
    elif entry is not None:
        srcs.append(part.Name)
        paths.append(entry)
    if not srcs:
        _removeBim(f)
        return None
    if list(f.HoleSources) != srcs:
        f.HoleSources = srcs
    if list(f.HolePaths) != paths[: len(srcs)]:
        f.HolePaths = paths[: len(srcs)]
    return f


def _bims(data):
    doc = data.Document
    return [b for b in (doc.getObject(n) for n in getattr(data, "HoleBims", [])) if b is not None and isBim(b)]


def _touchStaleBims(bims):
    """Nur Koerper neu berechnen, deren Bohrungen sich geaendert haben (sonst wuerde jedes Bauteil neu berechnet)."""
    for b in bims:
        if b is not None and _bimKey(b) != b.HoleKey:
            updateBim(b)


def refreshBim(part):
    """Nach Aenderungen an der Garnitur ausserhalb von sync (z. B. Lochspiel je Teil): Bohrungen nachfuehren."""
    data = G.dataOf(part)
    if data is not None:
        _touchStaleBims(_bims(data))


def dropDeadBimSources(f, alive):
    doc = f.Document
    keep = [(s, p) for s, p in zip(f.HoleSources, list(f.HolePaths) + [""] * len(f.HoleSources)) if alive(doc.getObject(s))]
    if not keep:
        _removeBim(f)
        return
    f.HoleSources = [s for s, _ in keep]
    f.HolePaths = [p for _, p in keep]
    updateBim(f)


def removeAll(part):
    data = G.dataOf(part)
    for f in _features(data):
        removeFeature(f)
    data.HoleFeatures = []
    for b in _bims(data):
        _setBimEntry(b, part, None)
    if hasattr(data, "HoleBims"):
        data.HoleBims = []
    for m in _mirrors(data):
        _setMirrorEntry(m, part, None)
    if hasattr(data, "HoleMirrors"):
        data.HoleMirrors = []
    if data.HoleTool is not None:
        name = data.HoleTool.Name
        data.HoleTool = None
        part.Document.removeObject(name)


def sync(part, hits, msgs):
    """Bohrungs-Features und Bohrungskoerper an die Klemmteile anpassen.

    hits: Ergebnis von FstGarnitur.measureClamp oder None (nur aktualisieren).
    """
    data = G.dataOf(part)
    doc = part.Document
    if not data.MakeHoles:
        removeAll(part)
        return
    feats = _features(data)
    if hits is None:
        for f in feats:
            f.touch()
        for m in _mirrors(data):
            m.touch()
        _touchStaleBims(_bims(data))
        if data.HoleTool is not None:
            _updateTool(part, data)
        return

    wanted = {}
    mirrors = {}
    bims = {}
    others = []
    for path, obj, tgt, frame in hits:
        if tgt.TypeId == "PartDesign::Body" and tgt.Document == doc:
            wanted[tgt.Name] = path
        elif mirrorFor(tgt) is not None and tgt.Document == doc:
            mirrors[mirrorFor(tgt).Name] = path
        elif isBimTarget(obj, tgt, doc):
            bims[tgt.Name] = path
        else:
            others.append(obj.Label)

    keepBims = []
    for b in _bims(data):
        if b.HoleTarget not in bims:
            _setBimEntry(b, part, None)
    for name, path in bims.items():
        target = doc.getObject(name)
        b = bimFor(target) or _newBim(target)
        keepBims.append(_setBimEntry(b, part, path))
    if hasattr(data, "HoleBims"):
        names = sorted(b.Name for b in keepBims if b is not None)
        if list(data.HoleBims) != names:
            data.HoleBims = names
    _touchStaleBims(keepBims)

    for m in _mirrors(data):
        if m.Name not in mirrors:
            _setMirrorEntry(m, part, None)
    for name, path in mirrors.items():
        _setMirrorEntry(doc.getObject(name), part, path)
    data.HoleMirrors = sorted(mirrors)

    keep = []
    for f in feats:
        body = bodyOf(f)
        if body is not None and body.Name in wanted:
            f.BodyPath = wanted.pop(body.Name)
            f.touch()
            keep.append(f)
        else:
            removeFeature(f)
    for bodyName, path in wanted.items():
        keep.append(_newHole(doc.getObject(bodyName), part, path))
    data.HoleFeatures = [f.Name for f in keep]

    if others:
        _updateTool(part, data)
        msgs.append(tr("Kein Body (Bohrungskörper erzeugt): ") + ", ".join(others))
    elif data.HoleTool is not None:
        name = data.HoleTool.Name
        data.HoleTool = None
        doc.removeObject(name)


def _updateTool(part, data):
    doc = part.Document
    r = data.HoleDiameter.Value / 2
    clamp = data.ClampLength.Value
    solids = [
        Part.makeCylinder(r, clamp + 0.2, App.Vector(x, y, -clamp - 0.1)) for x, y in G.boltPositions(data)
    ] if r > G.EPS and clamp > G.EPS else []
    tool = data.HoleTool
    if tool is None:
        tool = doc.addObject("Part::Feature", "Bohrungskoerper")
        tool.Label = tr("Bohrungskörper")
        part.addObject(tool)
        data.HoleTool = tool
        if App.GuiUp:
            tool.ViewObject.Visibility = False
    tool.Shape = Part.makeCompound(solids) if solids else Part.Shape()


def touchForSource(src):
    """Nach Aenderung einer Anordnung: Bohrungen der Garnitur src neu berechnen."""
    for o in getattr(src, "InList", []):
        if isHole(o) or isMirror(o):
            o.touch()
