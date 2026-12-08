# SPDX-License-Identifier: MIT
"""Bohrungen fuer Garnituren.

- In PartDesign-Bodies (gleiches Dokument) ein parametrisches Feature
  (PartDesign::FeaturePython) an der Spitze des Bodies. Es zieht die
  Bohrungszylinder der Garnitur und aller ihrer Kopien (Links, z. B. aus der
  Rechteck-Anordnung) von der Form ab.
- Fuer alle anderen Teile wird nichts veraendert: die Garnitur bekommt einen
  ausgeblendeten Bohrungskoerper, den man selbst abziehen kann.

Die Lage des Bodies wird bei jeder Berechnung ueber den gespeicherten Pfad
(Baugruppe/Bauteil/...) bestimmt; so folgt die Bohrung, wenn Blech oder
Garnitur bewegt werden.
"""

import FreeCAD as App
import Part

from AetI18n import tr, trf

import FstGarnitur as G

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
    f.Label = trf("Bohrung ({})", part.Label)
    if App.GuiUp:
        import FstGarniturGui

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


def removeAll(part):
    data = G.dataOf(part)
    for f in _features(data):
        removeFeature(f)
    data.HoleFeatures = []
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
        if data.HoleTool is not None:
            _updateTool(part, data)
        return

    wanted = {}
    mirrors = {}
    others = []
    for path, obj, tgt, frame in hits:
        if tgt.TypeId == "PartDesign::Body" and tgt.Document == doc:
            wanted[tgt.Name] = path
        elif mirrorFor(tgt) is not None and tgt.Document == doc:
            mirrors[mirrorFor(tgt).Name] = path
        else:
            others.append(obj.Label)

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
