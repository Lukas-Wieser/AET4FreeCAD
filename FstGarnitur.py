# SPDX-License-Identifier: MIT
"""Schraubengarnitur: Schraube, Scheiben und Mutter(n) auf einer Flaeche.

Aufbau im Baum::

    Garnitur M12x60        App::Part (Baugruppen-Bauteil, anordnungsfaehig)
     |- Garnitur-Daten     App::FeaturePython (GarniturData), Parameter
     |- Schraube, Scheiben, Muttern   normale Fasteners-Objekte
     '- Bohrungskoerper    nur fuer Teile, die kein PartDesign-Body sind

Lokales Koordinatensystem der Garnitur (= Placement des App::Part):
Ursprung auf der gewaehlten Flaeche, z = Flaechennormale (aus dem Material
heraus), x = Richtung. Das Material liegt also bei z < 0.

Laenge, Klemmteile und Bohrungen werden in ``rebuild`` ermittelt (Erstellen,
Dialog, Kontextmenue), nie im Recompute. So entsteht keine Abhaengigkeits-
schleife zwischen der Garnitur und den Bohrungs-Features in den Bodies.

Lochbild (spaeter, Tekla-Stil): ``boltPositions`` liefert die Lagen der
Schrauben im Garnitur-System. Vorerst genau eine Schraube bei (0, 0).
"""

import math

import FreeCAD as App
import Part

DATA_TYPE = "GarniturData"

DEFAULT_SCREW = "ISO4017"
DEFAULT_DIAMETER = "M12"
DEFAULT_HEAD_SIDE = ["ISO7089"]
DEFAULT_NUT_SIDE = ["ISO7089", "ISO4032"]
CLEARANCES = ["fein", "mittel", "grob"]

# Durchgangsloecher nach ISO 273 (fein, mittel, grob) in mm
ISO273 = {
    1.6: (1.7, 1.8, 2.0), 2: (2.2, 2.4, 2.6), 2.5: (2.7, 2.9, 3.1), 3: (3.2, 3.4, 3.6),
    4: (4.3, 4.5, 4.8), 5: (5.3, 5.5, 5.8), 6: (6.4, 6.6, 7.0), 8: (8.4, 9.0, 10.0),
    10: (10.5, 11.0, 12.0), 12: (13.0, 13.5, 14.5), 14: (15.0, 15.5, 16.5),
    16: (17.0, 17.5, 18.5), 18: (19.0, 20.0, 21.0), 20: (21.0, 22.0, 24.0),
    22: (23.0, 24.0, 26.0), 24: (25.0, 26.0, 28.0), 27: (28.0, 30.0, 32.0),
    30: (31.0, 33.0, 35.0), 33: (34.0, 36.0, 38.0), 36: (37.0, 39.0, 42.0),
    39: (40.0, 42.0, 45.0), 42: (43.0, 45.0, 48.0), 45: (46.0, 48.0, 52.0),
    48: (50.0, 52.0, 56.0),
}

EPS = 1e-6


# ---------------------------------------------------------------------------
# Fasteners-Zugriff
# ---------------------------------------------------------------------------


def fasteners():
    """(FastenersCmd, ScrewMaker.Instance); loest bei Bedarf den Import aus."""
    import FastenersCmd
    import ScrewMaker

    return FastenersCmd, ScrewMaker.Instance


def _group(ftype):
    fc, _ = fasteners()
    entry = fc.FSScrewCommandTable.get(ftype)
    return entry[1] if entry else None


def _isMetric(ftype):
    _, sm = fasteners()
    try:
        return any(d.startswith("M") for d in sm.GetAllDiams(ftype))
    except Exception:
        return False


def screwTypes():
    """Metrische Fasteners-Schrauben mit waehlbarer Laenge."""
    fc, sm = fasteners()
    res = []
    for t, entry in fc.FSScrewCommandTable.items():
        params = entry[2]
        if "Length" in params and sm.GetTypeName(t) == "Screw" and _isMetric(t):
            res.append(t)
    return sorted(res)


def nutTypes():
    fc, sm = fasteners()
    return sorted(t for t in fc.FSScrewCommandTable if sm.GetTypeName(t) == "Nut" and _isMetric(t))


def washerTypes():
    fc, sm = fasteners()
    return sorted(t for t in fc.FSScrewCommandTable if sm.GetTypeName(t) == "Washer" and _isMetric(t))


def describe(ftype):
    fc, _ = fasteners()
    try:
        return fc.FSGetDescription(ftype)
    except Exception:
        return ftype


def diameters(ftype):
    _, sm = fasteners()
    return [d for d in sm.GetAllDiams(ftype) if d.startswith("M")]


def nominal(diam):
    """'M12' -> 12.0"""
    try:
        return float(diam.strip("()").lstrip("M").split("x")[0])
    except ValueError:
        return 0.0


def closestDiameter(ftype, diam):
    ds = diameters(ftype)
    if not ds:
        return None
    if diam in ds:
        return diam
    n = nominal(diam)
    return min(ds, key=lambda d: abs(nominal(d) - n))


def holeDiameter(diam, clearance="mittel"):
    n = nominal(diam)
    idx = CLEARANCES.index(clearance) if clearance in CLEARANCES else 1
    if n in ISO273:
        return ISO273[n][idx]
    return n * (1.06, 1.1, 1.2)[idx]


# ---------------------------------------------------------------------------
# Lagen und Koordinatensysteme
# ---------------------------------------------------------------------------


def getAssembly(obj):
    for o in obj.InListRecursive:
        if o.isDerivedFrom("Assembly::AssemblyObject"):
            return o
    return None


def assemblyFor(doc, rootName, sub=""):
    """Baugruppe, in der die Auswahl (Wurzel + Pfad) liegt, oder None."""
    root = doc.getObject(rootName) if rootName else None
    if root is None:
        return None
    if root.isDerivedFrom("Assembly::AssemblyObject"):
        return root
    for name in (sub or "").split(".")[:-1]:
        o = doc.getObject(name)
        if o is not None and o.isDerivedFrom("Assembly::AssemblyObject"):
            return o
    return getAssembly(root)


def isLink(obj):
    return obj.TypeId in ("App::Link", "App::LinkElement") and getattr(obj, "ElementCount", 0) == 0


def linkTarget(obj):
    """(Zielobjekt, LinkTransform) eines Links, sonst (obj, False)."""
    if isLink(obj) and obj.LinkedObject is not None:
        return obj.LinkedObject, bool(getattr(obj, "LinkTransform", False))
    return obj, False


def childFrame(parentFrame, obj):
    """Lage des lokalen Systems der *Geometrie* von obj (ohne eigene Placement der Zielform)."""
    tgt, lt = linkTarget(obj)
    plc = getattr(obj, "Placement", None)
    frame = parentFrame * plc if plc is not None else parentFrame
    if tgt is not obj and lt:
        frame = frame * tgt.Placement
    return frame


def parentGroup(obj):
    """Uebergeordnete Gruppe mit eigenem Koordinatensystem (App::Part, Assembly ...)."""
    par = None
    try:
        par = obj.getParentGeoFeatureGroup()
    except Exception:
        pass
    if par is None:
        # Links erkennt getParentGeoFeatureGroup nicht immer
        for o in obj.InList:
            if o.hasExtension("App::GeoFeatureGroupExtension") and obj in getattr(o, "Group", []):
                return o
    return par


def parentFrameOf(obj):
    """Globale Lage des Systems, in dem obj.Placement gilt.

    (obj.getGlobalPlacement() taugt dafuer nicht: fuer Links in einer
    Baugruppe liefert es keine brauchbare Lage.)
    """
    par = parentGroup(obj)
    if par is None:
        return App.Placement()
    return childFrame(parentFrameOf(par), par)


def frameByPath(doc, path):
    """Globale Lage der Geometrie des letzten Objekts eines Pfads [Name, Name, ...]."""
    objs = [doc.getObject(n) for n in path]
    if not objs or any(o is None for o in objs):
        return None
    frame = parentFrameOf(objs[0])
    for o in objs:
        frame = childFrame(frame, o)
    return frame


def localShape(obj):
    tgt, _ = linkTarget(obj)
    try:
        s = Part.getShape(tgt, "", needSubElement=False, transform=False, noElementMap=True)
    except Exception:
        return None
    return s if (s is not None and not s.isNull()) else None


def _visible(obj):
    try:
        return bool(obj.Visibility)
    except Exception:
        return True


def isFastener(obj):
    proxy = getattr(obj, "Proxy", None)
    return proxy is not None and type(proxy).__module__ in ("FastenersCmd", "PEMInserts", "FastenerBase")


def isGarniturPart(obj):
    return obj is not None and obj.TypeId == "App::Part" and dataOf(obj) is not None


def dataOf(part):
    for o in getattr(part, "Group", []):
        if type(getattr(o, "Proxy", None)).__name__ == DATA_TYPE:
            return o
    return None


def partOf(data):
    for o in data.InList:
        if o.TypeId == "App::Part" and data in o.Group:
            return o
    return None


CONTAINERS = ("App::Part", "App::DocumentObjectGroup", "Assembly::AssemblyObject")
SKIP_TYPES = ("Assembly::JointGroup", "Assembly::ViewGroup", "Assembly::BomGroup", "Spreadsheet::Sheet")


def candidates(root):
    """Sichtbare Volumenkoerper unter root (Assembly) bzw. im Dokument.

    Liefert Eintraege (Pfad [Namen], Objekt, Ziel, globale Lage der Geometrie).
    Garnituren, ihre Kopien und Fasteners-Objekte werden uebergangen.
    """
    res = []

    def walk(obj, parentFrame, path):
        if obj is None or obj.TypeId in SKIP_TYPES or not _visible(obj):
            return
        tgt, _ = linkTarget(obj)
        if isFastener(tgt) or isGarniturPart(tgt):
            return
        frame = childFrame(parentFrame, obj)
        p = path + [obj.Name]
        if tgt.TypeId in CONTAINERS:
            inner = frame if tgt.TypeId != "App::DocumentObjectGroup" else parentFrame
            for child in tgt.Group:
                walk(child, inner, p)
            return
        if tgt.isDerivedFrom("Part::Feature") or tgt.TypeId == "PartDesign::Body":
            res.append((p, obj, tgt, frame))

    if root is not None:
        rf = childFrame(parentFrameOf(root), root)
        for child in root.Group:
            walk(child, rf, [root.Name])
    else:
        doc = App.ActiveDocument
        for o in doc.RootObjects:
            walk(o, App.Placement(), [])
    return res


# ---------------------------------------------------------------------------
# Flaeche, Bezug
# ---------------------------------------------------------------------------


def subShape(doc, rootName, sub):
    root = doc.getObject(rootName) if rootName else None
    if root is None or not sub:
        return None
    try:
        s = Part.getShape(root, sub, needSubElement=True, noElementMap=True)
    except Exception:
        return None
    return s if (s is not None and not s.isNull()) else None


def _ownerSolid(doc, rootName, sub):
    """Volumenkoerper (global) des Objekts, zu dem das Element gehoert."""
    if "." in sub:
        return subShape(doc, rootName, sub.rsplit(".", 1)[0] + ".")
    root = doc.getObject(rootName)
    try:
        return Part.getShape(root, noElementMap=True) if root is not None else None
    except Exception:
        return None


def faceFrame(doc, rootName, faceSub, pointSub="", dirSub=""):
    """Globales System auf der Flaeche: Ursprung, z nach aussen, x = Richtung."""
    face = subShape(doc, rootName, faceSub)
    if face is None or not face.Faces:
        raise RuntimeError("Fläche nicht gefunden.")
    face = face.Faces[0]
    if face.Surface.TypeId != "Part::GeomPlane":
        raise RuntimeError("Vorerst werden nur ebene Flächen unterstützt.")

    p = None
    if pointSub:
        v = subShape(doc, rootName, pointSub)
        if v is not None and v.Vertexes:
            p = v.Vertexes[0].Point
    if p is None:
        p = face.CenterOfMass
    u, v = face.Surface.parameter(p)
    p = face.Surface.value(u, v)
    n = face.normalAt(u, v)
    solid = _ownerSolid(doc, rootName, faceSub)
    if solid is not None and solid.Solids:
        if solid.isInside(p + n * 0.05, 1e-4, True) and not solid.isInside(p - n * 0.05, 1e-4, True):
            n = -n

    x = None
    if dirSub:
        e = subShape(doc, rootName, dirSub)
        if e is not None and e.Edges and e.Edges[0].Curve.TypeId == "Part::GeomLine":
            x = e.Edges[0].Curve.Direction
    if x is None:
        lines = [e for e in face.Edges if e.Curve.TypeId == "Part::GeomLine"]
        if lines:
            x = max(lines, key=lambda e: e.Length).Curve.Direction
    if x is not None:
        x = x - n * x.dot(n)
    if x is None or x.Length < EPS:
        x = App.Vector(1, 0, 0) if abs(n.x) < 0.9 else App.Vector(0, 1, 0)
        x = x - n * x.dot(n)
    x.normalize()
    y = n.cross(x)
    m = App.Matrix(x.x, y.x, n.x, 0, x.y, y.y, n.y, 0, x.z, y.z, n.z, 0, 0, 0, 0, 1)
    return App.Placement(p, App.Rotation(m)), face


def boltPositions(data):
    """Lagen der Schrauben im Garnitur-System (x, y). Vorerst eine Schraube."""
    return [(0.0, 0.0)]


# ---------------------------------------------------------------------------
# Klemmlaenge
# ---------------------------------------------------------------------------


def _intervals(shape, origin, d, dist):
    line = Part.LineSegment(origin, origin + d * dist).toShape()
    bb = line.BoundBox
    bb.enlarge(0.01)
    if not bb.intersect(shape.BoundBox):
        return []
    res = []
    for solid in shape.Solids:
        if not bb.intersect(solid.BoundBox):
            continue
        try:
            common = line.common(solid)
        except Exception:
            continue
        for e in common.Edges:
            ts = sorted((pt.Point - origin).dot(d) for pt in e.Vertexes)
            if ts and ts[-1] - ts[0] > 1e-4:
                res.append((ts[0], ts[-1]))
    return res


def measureClamp(frame, dist, probeRadius, exclude=(), root=None):
    """Klemmlaenge entlang -z von frame.

    Prueft die Achse und einen Ring mit probeRadius (so stoeren Bohrungen
    nicht). Ergebnis: (Klemmlaenge, [(Pfad, Objekt, Ziel, Lage), ...]).
    """
    z = frame.Rotation.multVec(App.Vector(0, 0, 1))
    x = frame.Rotation.multVec(App.Vector(1, 0, 0))
    y = frame.Rotation.multVec(App.Vector(0, 1, 0))
    d = -z
    start = frame.Base + z * 0.05
    origins = [start]
    for k in range(8):
        a = 2 * math.pi * k / 8
        origins.append(start + (x * math.cos(a) + y * math.sin(a)) * probeRadius)

    # Gezaehlt wird ein Materialabschnitt nur, wenn seine Austrittsflaeche
    # innerhalb des Pruefabstands liegt; Teile, die darueber hinausreichen,
    # bleiben aussen vor. Der Strahl ist laenger, damit abgeschnittene
    # Abschnitte als solche erkennbar sind.
    over = 1.0
    clamp = 0.0
    hits = []
    for cand in candidates(root):
        path, obj, tgt, cframe = cand
        if obj.Name in exclude or tgt.Name in exclude:
            continue
        shape = localShape(obj)
        if shape is None or not shape.Solids:
            continue
        shape = shape.copy()
        shape.Placement = cframe
        found = False
        for o in origins:
            for a, b in _intervals(shape, o, d, dist + 0.05 + over):
                a -= 0.05
                b -= 0.05
                if b > 1e-3 and b <= dist + 1e-3:
                    found = True
                    clamp = max(clamp, b)
        if found:
            hits.append(cand)
    return clamp, hits


# ---------------------------------------------------------------------------
# Datenobjekt
# ---------------------------------------------------------------------------


class GarniturData:
    def __init__(self, obj):
        obj.Proxy = self
        self.setProperties(obj)

    def setProperties(self, obj):
        def add(typ, name, group, doc, mode=0):
            if not hasattr(obj, name):
                obj.addProperty(typ, name, group, doc)
                if mode:
                    obj.setEditorMode(name, mode)
                return True
            return False

        add("App::PropertyString", "FaceRoot", "Bezug", "Wurzelobjekt der Auswahl", 1)
        add("App::PropertyString", "FaceSub", "Bezug", "Flaeche (Pfad)", 1)
        add("App::PropertyString", "PointSub", "Bezug", "Startpunkt (optional)", 1)
        add("App::PropertyString", "DirectionSub", "Bezug", "Richtungskante (optional)", 1)
        add("App::PropertyString", "Component", "Bezug", "Bauteil der Flaeche in der Baugruppe", 1)
        add("App::PropertyPlacement", "FrameInPart", "Bezug", "Flaechensystem relativ zum Bauteil", 2)
        add("App::PropertyDistance", "OffsetX", "Position", "Versatz in x (Flaechenrichtung)")
        add("App::PropertyDistance", "OffsetY", "Position", "Versatz in y")
        add("App::PropertyAngle", "Angle", "Position", "Drehung um die Schraubenachse")
        if add("App::PropertyEnumeration", "ScrewType", "Schraube", "Fasteners-Schraubentyp"):
            obj.ScrewType = [DEFAULT_SCREW]
        if add("App::PropertyEnumeration", "Diameter", "Schraube", "Nenndurchmesser"):
            obj.Diameter = [DEFAULT_DIAMETER]
        if add("App::PropertyLength", "Protrusion", "Schraube", "Mindest-Ueberstand ueber die letzte Mutter"):
            obj.Protrusion = 2.0
        add("App::PropertyString", "ScrewLength", "Schraube", "Ermittelte Schraubenlaenge", 1)
        if add("App::PropertyLength", "CheckingDistance", "Pruefung", "Wie weit nach Teilen gesucht wird"):
            obj.CheckingDistance = 100.0
        add("App::PropertyBool", "Reverse", "Pruefung", "Schraubenrichtung umkehren (Kopf auf der Gegenseite)")
        add("App::PropertyLength", "ClampLength", "Pruefung", "Ermittelte Klemmlaenge", 1)
        add("App::PropertyStringList", "ClampedParts", "Pruefung", "Geklemmte Teile", 1)
        if add("App::PropertyStringList", "HeadSide", "Stapel", "Unter dem Kopf, von der Flaeche aus"):
            obj.HeadSide = list(DEFAULT_HEAD_SIDE)
        if add("App::PropertyStringList", "NutSide", "Stapel", "Mutterseite, von der Flaeche aus"):
            obj.NutSide = list(DEFAULT_NUT_SIDE)
        if add("App::PropertyBool", "MakeHoles", "Bohrung", "Bohrungen in die Teile schneiden"):
            obj.MakeHoles = True
        if add("App::PropertyEnumeration", "HoleClearance", "Bohrung", "Durchgangsloch nach ISO 273"):
            obj.HoleClearance = CLEARANCES
            obj.HoleClearance = "mittel"
        add("App::PropertyLength", "HoleDiameter", "Bohrung", "Bohrungsdurchmesser", 1)
        add("App::PropertyString", "PatternX", "Lochbild", "Abstaende in x (Tekla-Stil, spaeter)", 2)
        add("App::PropertyString", "PatternY", "Lochbild", "Abstaende in y (Tekla-Stil, spaeter)", 2)
        add("App::PropertyLinkListHidden", "Items", "Intern", "Schraube, Scheiben, Muttern")
        add("App::PropertyStringList", "ItemRoles", "Intern", "Rolle je Teil", 2)
        add("App::PropertyLinkHidden", "HoleTool", "Intern", "Bohrungskoerper")
        add("App::PropertyStringList", "HoleFeatures", "Intern", "Bohrungs-Features (Namen)", 2)
        add("App::PropertyString", "HoldJoint", "Intern", "DOF-Bindung zum Bauteil", 2)
        add("App::PropertyString", "Status", "Garnitur", "Zustand", 1)

    def onDocumentRestored(self, obj):
        self.setProperties(obj)

    def execute(self, obj):
        pass

    def dumps(self):
        return None

    def loads(self, state):
        return None


def isData(obj):
    return type(getattr(obj, "Proxy", None)).__name__ == DATA_TYPE


def setScrewType(data, ftype, diam=None):
    types = screwTypes()
    if ftype not in types:
        ftype = DEFAULT_SCREW
    data.ScrewType = types
    data.ScrewType = ftype
    ds = diameters(ftype)
    data.Diameter = ds
    data.Diameter = closestDiameter(ftype, diam or DEFAULT_DIAMETER) or ds[0]


# ---------------------------------------------------------------------------
# Erstellen / Aktualisieren
# ---------------------------------------------------------------------------


def create(doc, rootName, faceSub, pointSub="", dirSub=""):
    """Neue Garnitur an einer Flaeche. Gibt das App::Part zurueck."""
    assembly = assemblyFor(doc, rootName, faceSub)
    part = doc.addObject("App::Part", "Garnitur")
    if assembly is not None:
        assembly.addObject(part)
    data = doc.addObject("App::FeaturePython", "GarniturDaten")
    GarniturData(data)
    data.Label = "Garnitur-Daten"
    part.addObject(data)
    data.FaceRoot = rootName
    data.FaceSub = faceSub
    data.PointSub = pointSub or ""
    data.DirectionSub = dirSub or ""
    setScrewType(data, DEFAULT_SCREW, DEFAULT_DIAMETER)
    if App.GuiUp:
        import FstGarniturGui

        FstGarniturGui.ViewProviderGarniturData(data.ViewObject)
    rebuild(part, refresh=True)
    return part


def componentOf(data):
    doc = data.Document
    return doc.getObject(data.Component) if data.Component else None


def _componentFrame(comp):
    if comp is None:
        return App.Placement()
    return childFrame(parentFrameOf(comp), comp)


def refreshFrame(data):
    """Flaechensystem aus der aktuellen Geometrie neu bestimmen."""
    doc = data.Document
    frame, _ = faceFrame(doc, data.FaceRoot, data.FaceSub, data.PointSub, data.DirectionSub)
    root = doc.getObject(data.FaceRoot)
    comp = None
    asm = assemblyFor(doc, data.FaceRoot, data.FaceSub)
    if asm is not None and root is not None:
        import UtilsAssembly

        comp, _ = UtilsAssembly.getComponentReference(asm, root, data.FaceSub)
    data.Component = comp.Name if comp is not None else ""
    data.FrameInPart = _componentFrame(comp).inverse() * frame
    return frame


def garniturFrame(data):
    """Globales System der Garnitur aus Bauteil-Lage, Flaechensystem und Versatz."""
    base = _componentFrame(componentOf(data)) * data.FrameInPart
    off = App.Placement(
        App.Vector(data.OffsetX.Value, data.OffsetY.Value, 0),
        App.Rotation(App.Vector(0, 0, 1), data.Angle.Value),
    )
    return base * off


def baseFrame(data):
    """Flaechensystem ohne Versatz (global)."""
    return _componentFrame(componentOf(data)) * data.FrameInPart


def offsetsFromPoint(data, point):
    """Versatz (x, y) fuer einen globalen Punkt auf der Flaechenebene."""
    loc = baseFrame(data).inverse().multVec(point)
    return loc.x, loc.y


def planeFaces(data):
    """Flaechen des Bauteils in der Ebene der Garnitur (aktuelle Geometrie, global).

    Nicht ueber den gespeicherten Flaechennamen, weil sich die Nummerierung
    durch die Bohrungen aendern kann.
    """
    doc = data.Document
    solid = _ownerSolid(doc, data.FaceRoot, data.FaceSub)
    if solid is None:
        return []
    f = baseFrame(data)
    z = f.Rotation.multVec(App.Vector(0, 0, 1))
    res = []
    for face in solid.Faces:
        if face.Surface.TypeId != "Part::GeomPlane":
            continue
        n = face.Surface.Axis
        if abs(abs(n.dot(z)) - 1) > 1e-6:
            continue
        if abs((face.Surface.Position - f.Base).dot(z)) > 1e-4:
            continue
        res.append(face)
    return res


def faceAt(data, point):
    """Flaeche, in deren Aussenrand der Punkt liegt (Bohrungen zaehlen als innen)."""
    for face in planeFaces(data):
        outer = Part.Face(face.OuterWire) if face.OuterWire else face
        if outer.isInside(point, 1e-4, True):
            return face
    return None


def edgeDistances(data, point, face=None):
    """Abstaende vom Punkt zum Flaechenrand in +x, -x, +y, -y des Flaechensystems.

    Ergebnis: Liste (Name, Randpunkt, Abstand); Richtungen ohne Rand fehlen.
    """
    face = face or faceAt(data, point)
    if face is None:
        return []
    f = baseFrame(data)
    x = f.Rotation.multVec(App.Vector(1, 0, 0))
    y = f.Rotation.multVec(App.Vector(0, 1, 0))
    outer = Part.Face(face.OuterWire) if face.OuterWire else face
    reach = face.BoundBox.DiagonalLength + 1.0
    res = []
    for name, d in (("+x", x), ("-x", -x), ("+y", y), ("-y", -y)):
        seg = Part.LineSegment(point, point + d * reach).toShape()
        try:
            common = seg.common(outer)
        except Exception:
            continue
        best = None
        for e in common.Edges:
            ts = [(v.Point - point).dot(d) for v in e.Vertexes]
            if ts and min(ts) < 1e-4:  # der Abschnitt, der am Punkt beginnt
                t = max(ts)
                if best is None or t < best:
                    best = t
        if best is not None:
            res.append((name, point + d * best, best))
    return res


def _setPartPlacement(part, globalFrame):
    pf = parentFrameOf(part)
    part.Placement = pf.inverse() * globalFrame


def _newItem(doc, part, ftype):
    fc, sm = fasteners()
    a = doc.addObject("Part::FeaturePython", sm.GetTypeName(ftype))
    fc.FSScrewObject(a, ftype, None)
    if App.GuiUp:
        fc.FSViewProviderTree(a.ViewObject)
    part.addObject(a)
    a.recompute()
    return a


def _ensureItem(doc, part, current, ftype):
    if current is not None:
        try:
            if current.Type == ftype:
                return current
            if ftype in current.getEnumerationsOfProperty("Type"):
                current.Type = ftype
                current.recompute()
                return current
        except Exception:
            pass
        doc.removeObject(current.Name)
    return _newItem(doc, part, ftype)


def _setDiameter(item, diam):
    d = closestDiameter(item.Type, diam)
    if d and item.Diameter != d:
        item.Diameter = d
        item.recompute()


def _height(item):
    item.recompute()
    bb = item.Shape.optimalBoundingBox() if not item.Shape.isNull() else None
    return (bb.ZMax - bb.ZMin) if bb else 0.0


def _stackSpec(data):
    return (
        [("head", t) for t in data.HeadSide]
        + [("screw", data.ScrewType)]
        + [("nut", t) for t in data.NutSide]
    )


def rebuild(part, refresh=False, measure=True):
    """Garnitur vollstaendig aktualisieren. Nicht waehrend eines Recompute aufrufen.

    refresh: Flaechensystem aus der aktuellen Geometrie neu bestimmen.
    measure: Klemmlaenge und Klemmteile neu ermitteln.
    """
    data = dataOf(part)
    doc = part.Document
    msgs = []
    if refresh:
        try:
            refreshFrame(data)
        except Exception as e:
            msgs.append(str(e))
    frame = garniturFrame(data)
    _setPartPlacement(part, frame)

    diam = data.Diameter
    holeD = holeDiameter(diam, data.HoleClearance)
    data.HoleDiameter = holeD

    # Klemmlaenge
    clamp = data.ClampLength.Value
    if measure:
        asm = assemblyFor(doc, data.FaceRoot, data.FaceSub)
        exclude = {part.Name}
        clamp, hits = measureClamp(frame, data.CheckingDistance.Value, holeD / 2 + 0.3, exclude, asm)
        data.ClampLength = clamp
        data.ClampedParts = ["/".join(h[0]) for h in hits]
        if clamp < EPS:
            msgs.append("Kein Material im Prüfabstand gefunden.")
    else:
        hits = None

    # Teile anlegen / anpassen
    spec = _stackSpec(data)
    old = [o for o in data.Items]
    roles = list(data.ItemRoles)
    items = []
    for i, (role, ftype) in enumerate(spec):
        cur = old[i] if i < len(old) and i < len(roles) and roles[i] == role else None
        if cur is None and i < len(old) and old[i] is not None:
            doc.removeObject(old[i].Name)
        items.append(_ensureItem(doc, part, cur, ftype))
    for o in old[len(spec):]:
        if o is not None:
            doc.removeObject(o.Name)
    data.Items = items
    data.ItemRoles = [r for r, _ in spec]

    heights = []
    for (role, _), it in zip(spec, items):
        _setDiameter(it, diam)
        heights.append(0.0 if role == "screw" else _height(it))
    headSum = sum(h for (r, _), h in zip(spec, heights) if r == "head")
    nutSum = sum(h for (r, _), h in zip(spec, heights) if r == "nut")

    # Laenge waehlen
    _, sm = fasteners()
    screw = items[len(data.HeadSide)]
    need = headSum + clamp + nutSum + data.Protrusion.Value
    lens = sm.GetAllLengths(screw.Type, screw.Diameter, False)
    nums = [(float(l), l) for l in lens if _isNumber(l)]
    ok = [l for v, l in nums if v >= need - 1e-6]
    if ok:
        length = ok[0]
    elif nums:
        length = nums[-1][1]
        msgs.append("Keine Normlänge ≥ {:.1f} mm, längste gewählt.".format(need))
    else:
        length = None
    if length is not None and screw.Length != length:
        screw.Length = length
    screw.recompute()
    data.ScrewLength = str(length) if length else ""

    # Lagen (im Garnitur-System; Material bei z < 0)
    flip = App.Placement(App.Vector(0, 0, -clamp), App.Rotation(App.Vector(1, 0, 0), 180))
    s_head = 0.0
    s_nut = 0.0
    for (role, _), it, h in zip(spec, items, heights):
        if role == "head":
            local = App.Placement(App.Vector(0, 0, s_head), App.Rotation())
            s_head += h
        elif role == "screw":
            local = App.Placement(App.Vector(0, 0, headSum), App.Rotation())
        else:
            local = App.Placement(
                App.Vector(0, 0, -clamp - s_nut), App.Rotation(App.Vector(1, 0, 0), 180)
            )
            s_nut += h
        it.Placement = flip * local if data.Reverse else local

    # Bohrungen
    import FstHole

    FstHole.sync(part, hits if measure else None, msgs)

    # in der Baugruppe am Bauteil halten
    _syncHoldJoint(part, data)

    part.Label = "Garnitur {}x{}".format(diam, data.ScrewLength or "?")
    data.Status = "; ".join(msgs) if msgs else "Klemmlänge {:.1f} mm, {} Teil(e)".format(
        clamp, len(data.ClampedParts)
    )
    doc.recompute()
    return data


def _isNumber(s):
    try:
        float(s)
        return True
    except (TypeError, ValueError):
        return False


def _syncHoldJoint(part, data):
    comp = componentOf(data)
    asm = getAssembly(part)
    if comp is None or asm is None:
        return
    import DofCore
    import UtilsAssembly

    doc = part.Document
    dj = doc.getObject(data.HoldJoint) if data.HoldJoint else None
    if dj is None:
        try:
            dj = DofCore.createDofJoint(asm, [comp, ["", ""]], [part, ["", ""]])
        except Exception as e:
            App.Console.PrintWarning("Garnitur: Bindung nicht erstellt: {}\n".format(e))
            return
        dj.Label = "{} → {}".format(part.Label, comp.Label)
        data.HoldJoint = dj.Name
        for a in DofCore.AXES:
            setattr(dj, DofCore.tProp(a), True)
            setattr(dj, DofCore.rProp(a), True)
    DofCore.captureCurrent(dj)
    DofCore.syncHelpers(dj)


def instances(part):
    """Globale Lagen der Garnitur und aller Links darauf (z. B. Anordnungs-Kopien)."""
    res = [childFrame(parentFrameOf(part), part)]
    for o in part.InList:
        if isLink(o) and o.LinkedObject == part:
            res.append(childFrame(parentFrameOf(o), o))
    return res


def holeTool(part, toLocal=None):
    """Bohrungszylinder aller Exemplare (global oder mit toLocal umgerechnet)."""
    data = dataOf(part)
    if data is None:
        return None
    r = data.HoleDiameter.Value / 2
    clamp = data.ClampLength.Value
    if r < EPS or clamp < EPS:
        return None
    solids = []
    for inst in instances(part):
        for x, y in boltPositions(data):
            cyl = Part.makeCylinder(r, clamp + 0.2, App.Vector(x, y, -clamp - 0.1))
            plc = inst if toLocal is None else toLocal * inst
            cyl.Placement = plc * cyl.Placement
            solids.append(cyl)
    if not solids:
        return None
    return Part.makeCompound(solids) if len(solids) > 1 else solids[0]


def remove(part):
    """Garnitur mit Bohrungen und Bindung loeschen."""
    import FstHole

    doc = part.Document
    data = dataOf(part)
    if data is not None:
        FstHole.removeAll(part)
        if data.HoldJoint:
            dj = doc.getObject(data.HoldJoint)
            if dj is not None:
                import DofCore

                DofCore.deleteDofJoint(dj)
    for o in list(part.Group):
        doc.removeObject(o.Name)
    doc.removeObject(part.Name)
