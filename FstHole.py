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
                "App::PropertyLinkGlobal", "Garnitur", "Bohrung", "Garnitur, deren Bohrungen geschnitten werden"
            )
        if not hasattr(obj, "BodyPath"):
            obj.addProperty("App::PropertyStringList", "BodyPath", "Bohrung", "Pfad zum Body in der Baugruppe")
            obj.setEditorMode("BodyPath", 1)

    def onDocumentRestored(self, obj):
        self.setProperties(obj)

    def execute(self, obj):
        base = obj.BaseFeature.Shape.copy() if obj.BaseFeature is not None else Part.Shape()
        if base.isNull() or obj.Garnitur is None:
            obj.Shape = base
            return
        frame = G.frameByPath(obj.Document, list(obj.BodyPath))
        if frame is None:
            obj.Shape = base
            return
        # Geometrie des Bodies liegt in Body-Koordinaten; Werkzeug dorthin umrechnen
        tool = G.holeTool(obj.Garnitur, toLocal=frame.inverse())
        if tool is None:
            obj.Shape = base
            return
        plc = base.Placement
        tool = tool.transformGeometry(plc.inverse().toMatrix()) if not plc.isIdentity() else tool
        base.Placement = App.Placement()
        res = base.cut(tool)
        res.Placement = plc
        obj.Shape = res

    def dumps(self):
        return None

    def loads(self, state):
        return None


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
    f.Label = "Bohrung ({})".format(part.Label)
    if App.GuiUp:
        import FstGarniturGui

        FstGarniturGui.ViewProviderHole(f.ViewObject)
    return f


def removeFeature(f):
    doc = f.Document
    body = bodyOf(f)
    if body is not None:
        try:
            body.removeObject(f)
        except Exception:
            pass
    doc.removeObject(f.Name)


def _features(data):
    doc = data.Document
    return [f for f in (doc.getObject(n) for n in data.HoleFeatures) if f is not None and isHole(f)]


def removeAll(part):
    data = G.dataOf(part)
    for f in _features(data):
        removeFeature(f)
    data.HoleFeatures = []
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
        if data.HoleTool is not None:
            _updateTool(part, data)
        return

    wanted = {}
    others = []
    for path, obj, tgt, frame in hits:
        if tgt.TypeId == "PartDesign::Body" and tgt.Document == doc:
            wanted[tgt.Name] = path
        else:
            others.append(obj.Label)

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
        msgs.append("Kein Body (Bohrungskörper erzeugt): " + ", ".join(others))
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
        tool.Label = "Bohrungskörper"
        part.addObject(tool)
        data.HoleTool = tool
        if App.GuiUp:
            tool.ViewObject.Visibility = False
    tool.Shape = Part.makeCompound(solids) if solids else Part.Shape()


def touchForSource(src):
    """Nach Aenderung einer Anordnung: Bohrungen der Garnitur src neu berechnen."""
    for o in getattr(src, "InList", []):
        if isHole(o):
            o.touch()
