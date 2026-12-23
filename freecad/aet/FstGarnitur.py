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

Lochbild: ``boltPositions`` liefert die Lagen der
Schrauben im Garnitur-System. Vorerst genau eine Schraube bei (0, 0).
"""

import contextlib
import math

import FreeCAD as App
import Part

from . import AetLabel
from .AetI18n import enumKey, keyOf, localizeEnum, setEnumKey, tr, trf

DATA_TYPE = "GarniturData"

DEFAULT_SCREW = "ISO4017"
DEFAULT_DIAMETER = "M12"
DEFAULT_WASHER = "ISO7089"  # Standard-Scheibe (auch Vorauswahl im Dialog)
DEFAULT_HEAD_SIDE = [DEFAULT_WASHER]
DEFAULT_NUT_SIDE = [DEFAULT_WASHER, "ISO4032"]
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


def screwGroups():
    """Schraubentypen nach Fasteners-Gruppe (Sechskant, Innensechskant, ...).

    Ergebnis: Liste (Gruppenname, [Typen nach Beschreibung]), in der
    Reihenfolge der Fasteners-Werkzeugleiste.
    """
    fc, _ = fasteners()
    types = set(screwTypes())
    groups = []
    index = {}
    for t, entry in fc.FSScrewCommandTable.items():
        if t not in types:
            continue
        name = str(entry[1])
        if name not in index:
            index[name] = len(groups)
            groups.append((name, []))
        groups[index[name]][1].append(t)
    return [(n, sorted(ts, key=describe)) for n, ts in groups]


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


# Lochspiel je Teil: Eintraege "Zielname=Wert" in data.HoleOverrides.
# Wert: "fein" | "mittel" | "grob" (ISO 273) oder eine Zahl = Spiel in mm
# (Bohrung = Nenndurchmesser + Spiel). Ohne Eintrag gilt HoleClearance.
# Im Dokument stehen die Woerter in der Oberflaechensprache, holeOverrides()
# liefert immer die deutschen Schluessel.


def clearance(data):
    """Lochspiel (HoleClearance) als Schluessel aus CLEARANCES."""
    return enumKey(data, "HoleClearance", CLEARANCES)


def setClearance(data, key):
    setEnumKey(data, "HoleClearance", CLEARANCES, key)


def holeOverrides(data):
    res = {}
    for entry in getattr(data, "HoleOverrides", []) or []:
        if "=" in entry:
            k, v = entry.split("=", 1)
            res[k] = keyOf(v.strip(), CLEARANCES) or v
    return res


def setHoleOverride(data, target, value):
    """value None oder "" entfernt den Eintrag (Standard)."""
    ov = holeOverrides(data)
    if value in (None, ""):
        ov.pop(target, None)
    else:
        ov[target] = str(value)
    data.HoleOverrides = ["{}={}".format(k, tr(v) if v in CLEARANCES else v) for k, v in sorted(ov.items())]


def _localizeOverrides(data):
    """Woerter in HoleOverrides in die Oberflaechensprache uebertragen."""
    entries = list(data.HoleOverrides)
    res = []
    for e in entries:
        name, sep, value = e.partition("=")
        key = keyOf(value.strip(), CLEARANCES)
        res.append(name + sep + tr(key) if key else e)
    if res != entries:
        data.HoleOverrides = res


def diameterForValue(diam, value, default):
    if value in CLEARANCES:
        return holeDiameter(diam, value)
    try:
        return nominal(diam) + max(0.0, float(str(value).replace(",", ".")))
    except (TypeError, ValueError):
        return default


def holeDiameterFor(data, target=None):
    """Bohrungsdurchmesser fuer ein Teil (Zielname) unter Beachtung der Abweichungen."""
    default = data.HoleDiameter.Value
    if target:
        v = holeOverrides(data).get(target)
        if v is not None:
            return diameterForValue(data.Diameter, v, default)
    return default


def maxHoleDiameter(data):
    ds = [data.HoleDiameter.Value]
    for v in holeOverrides(data).values():
        ds.append(diameterForValue(data.Diameter, v, ds[0]))
    return max(ds)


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


def directChildren(group):
    """Kinder ohne die, die in einer Untergruppe liegen.

    Assembly.Group listet ab FreeCAD 26 auch den Inhalt einfacher Gruppen
    (App::DocumentObjectGroup) mit auf; sie kommen ueber ihre Gruppe.
    """
    group = [o for o in group if o is not None]
    nested = set()
    stack = [o for o in group if o.isDerivedFrom("App::DocumentObjectGroup")]
    while stack:
        g = stack.pop()
        for o in getattr(g, "Group", None) or []:
            if o is None or o.Name in nested:
                continue
            nested.add(o.Name)
            if o.isDerivedFrom("App::DocumentObjectGroup"):
                stack.append(o)
    return [o for o in group if o.Name not in nested]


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
        if obj is tgt and (type(getattr(obj, "Proxy", None)).__name__ == "MirrorShape" or hasattr(obj, "AetMirror")):
            return  # nur ueber die Kopie (Link) in der Baugruppe sichtbar
        frame = childFrame(parentFrame, obj)
        p = path + [obj.Name]
        if tgt.TypeId in CONTAINERS:
            inner = frame if tgt.TypeId != "App::DocumentObjectGroup" else parentFrame
            for child in directChildren(tgt.Group):
                walk(child, inner, p)
            return
        if tgt.isDerivedFrom("Part::Feature") or tgt.TypeId == "PartDesign::Body":
            res.append((p, obj, tgt, frame))

    if root is not None:
        rf = childFrame(parentFrameOf(root), root)
        for child in directChildren(root.Group):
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


def interiorPoint(face):
    """Punkt auf der Flaeche: der Schwerpunkt, falls er auf ihr liegt (bei
    L- oder U-foermigen Flaechen liegt er daneben), sonst die Mitte des
    groessten Dreiecks der Vernetzung."""
    c = face.CenterOfMass
    try:
        u, v = face.Surface.parameter(c)
        if face.distToShape(Part.Vertex(face.Surface.value(u, v)))[0] < 1e-6:
            return c
        pts, tris = face.tessellate(max(0.1, face.BoundBox.DiagonalLength / 200))
    except Exception:
        return c
    best, area = c, -1.0
    for a, b, t in tris:
        pa, pb, pc = pts[a], pts[b], pts[t]
        ar = (pb - pa).cross(pc - pa).Length
        if ar > area:
            best, area = (pa + pb + pc) * (1.0 / 3.0), ar
    return best


def faceFrame(doc, rootName, faceSub, pointSub="", dirSub=""):
    """Globales System auf der Flaeche: Ursprung, z nach aussen, x = Richtung."""
    face = subShape(doc, rootName, faceSub)
    if face is None or not face.Faces:
        raise RuntimeError(tr("Fläche nicht gefunden."))
    face = face.Faces[0]
    if face.Surface.TypeId != "Part::GeomPlane":
        raise RuntimeError(tr("Vorerst werden nur ebene Flächen unterstützt."))

    p = None
    if pointSub:
        v = subShape(doc, rootName, pointSub)
        if v is not None and v.Vertexes:
            p = v.Vertexes[0].Point
    if p is None:
        p = interiorPoint(face)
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


# Rasterweiten fuer das Einrasten beim Platzieren (mm), passend zur Zoomstufe
SNAP_STEPS = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 25.0, 50.0)
SNAP_MIN_PIXELS = 12  # ein Rasterschritt soll mindestens so viele Bildpunkte haben


def snapStep(mmPerPixel):
    """Kleinste Rasterweite, die auf dem Bildschirm noch SNAP_MIN_PIXELS breit ist."""
    for s in SNAP_STEPS:
        if s >= mmPerPixel * SNAP_MIN_PIXELS - 1e-12:
            return s
    return SNAP_STEPS[-1]


def snapValue(v, step):
    return round(round(v / step) * step, 6)


def parseSpacing(text):
    """Abstandsliste: "70 70", "3*70", "50 2*70 50" (Komma als Dezimalzeichen erlaubt).

    Ergebnis: Liste der Abstaende (mm). Unlesbare Eintraege werden uebergangen.
    """
    res = []
    for tok in (text or "").replace(";", " ").split():
        tok = tok.replace(",", ".")
        n = 1
        if "*" in tok:
            a, b = tok.split("*", 1)
            try:
                n = max(0, int(float(a)))
            except ValueError:
                continue
            tok = b
        try:
            v = float(tok)
        except ValueError:
            continue
        if v > EPS:
            res.extend([v] * n)
    return res


def _axisPositions(text, centered):
    pos = [0.0]
    for d in parseSpacing(text):
        pos.append(pos[-1] + d)
    if centered:
        shift = pos[-1] / 2.0
        pos = [p - shift for p in pos]
    return pos


def boltPositions(data):
    """Lagen der Schrauben im Garnitur-System (x, y), zeilenweise.

    Lochbild: PatternX/PatternY sind Abstandslisten ab der ersten
    Schraube (am Bezugspunkt), mit PatternCentered liegt die Mitte des
    Lochbilds am Bezugspunkt.
    """
    centered = bool(getattr(data, "PatternCentered", False))
    xs = _axisPositions(getattr(data, "PatternX", ""), centered)
    ys = _axisPositions(getattr(data, "PatternY", ""), centered)
    return [(x, y) for y in ys for x in xs]


# ---------------------------------------------------------------------------
# Klemmlaenge
# ---------------------------------------------------------------------------


def _intervals(shape, rays, origin, d, bb):
    """Materialabschnitte (von, bis) entlang d, gemessen ab der Ebene durch origin.

    rays: Strahl oder Verbund paralleler Strahlen, die in dieser Ebene beginnen.
    bb: Huellquader der Strahlen.
    """
    if not bb.intersect(shape.BoundBox):
        return []
    res = []
    for solid in shape.Solids:
        if not bb.intersect(solid.BoundBox):
            continue
        try:
            common = rays.common(solid)
        except Exception:
            continue
        for e in common.Edges:
            ts = sorted((pt.Point - origin).dot(d) for pt in e.Vertexes)
            if ts and ts[-1] - ts[0] > 1e-4:
                res.append((ts[0], ts[-1]))
    return res


# Klemmlaenge an ebenen Flaechen ohne Boolesche Operation messen (False: immer common, zum Vergleich)
ANALYTIC_CLAMP = True

# Ebenen der planaren Flaechen je Form (Lage der Form eingerechnet): (Flaeche, Huellquader, Punkt, Normale)
# oder (Flaeche, Huellquader, None, None) fuer gekruemmte Flaechen. Schluessel: hashCode der Form, mit Verweis.
_FACE_PLANES = {}


def _facePlanes(solid):
    key = solid.hashCode()
    hit = _FACE_PLANES.get(key)
    if hit is not None and hit[0].isSame(solid):
        return hit[1]
    res = []
    for f in solid.Faces:
        p = n = None
        surf = f.Surface
        if isinstance(surf, Part.Plane):
            # Punkt und Normale ueber die Flaeche selbst: enthaelt die Lage der Form
            u0, u1, v0, v1 = f.ParameterRange
            uv = ((u0 + u1) / 2.0, (v0 + v1) / 2.0)
            p = f.valueAt(*uv)
            n = f.normalAt(*uv)
        res.append((f, f.BoundBox, p, n))
    if len(_FACE_PLANES) > 4000:
        _FACE_PLANES.clear()
    _FACE_PLANES[key] = (solid, res)
    return res


def _rayHits(planes, o, d, L, tol=1e-6):
    """Schnittparameter t der Geraden o + t*d mit den Flaechen (alle t, auch ausserhalb 0..L).

    None, wenn eine gekruemmte Flaeche den Strahlbereich beruehrt oder ein Fall
    nicht eindeutig ist (Strahl in einer Flaechenebene): dann misst common.
    """
    # gekruemmte Flaechen nur im Strahlbereich pruefen
    near = App.BoundBox()
    near.add(o)
    near.add(o + d * L)
    near.enlarge(0.01)
    ts = []
    for f, fb, p, n in planes:
        if p is None:
            if fb.intersect(near):
                return None
            continue
        den = n.dot(d)
        if abs(den) < 1e-9:
            if abs(n.dot(o - p)) < 1e-6:
                return None           # Strahl liegt in der Flaechenebene
            continue
        t = n.dot(p - o) / den
        q = o + d * t
        if not _nearBox(fb, q):
            continue
        if f.isInside(q, 1e-6, True):
            ts.append(t)
    ts.sort()
    # Treffer an Kanten (zwei Flaechen, gleicher Punkt) zusammenfassen
    out = []
    for t in ts:
        if out and t - out[-1] < 1e-5:
            continue
        out.append(t)
    if len(out) % 2:
        return None
    return out


def _nearBox(bb, q, tol=1e-4):
    return (bb.XMin - tol <= q.x <= bb.XMax + tol and bb.YMin - tol <= q.y <= bb.YMax + tol
            and bb.ZMin - tol <= q.z <= bb.ZMax + tol)


def _intervalsFast(shape, origins, d, L, origin, bb):
    """Wie _intervals, fuer ebene Flaechen ohne Boolesche Operation: Gerade mit den
    Flaechenebenen schneiden, Treffer mit face.isInside pruefen. Strahlen, die eine
    gekruemmte Flaeche beruehren (oder unklar sind), misst common."""
    if not bb.intersect(shape.BoundBox):
        return []
    res = []
    for solid in shape.Solids:
        if not bb.intersect(solid.BoundBox):
            continue
        planes = _facePlanes(solid)
        slow = []
        for o in origins:
            ts = _rayHits(planes, o, d, L)
            if ts is None:
                slow.append(o)
                continue
            for i in range(0, len(ts), 2):
                a, b = max(ts[i], 0.0), min(ts[i + 1], L)
                if b - a > 1e-4:
                    off = (o - origin).dot(d)
                    res.append((a + off, b + off))
        if slow:
            rays = Part.makeCompound([Part.LineSegment(o, o + d * L).toShape() for o in slow])
            res.extend(_intervals(solid, rays, origin, d, bb))
    return res


# Ergebnisse von measureClamp: Schluessel aus Lage, Pruefparametern und den
# beteiligten Teilen (Lage und Form). Aendert sich nichts, wird nicht neu geschnitten.
_CLAMP_CACHE = {}


def _placementKey(pl):
    b, q = pl.Base, pl.Rotation.Q
    return (round(b.x, 6), round(b.y, 6), round(b.z, 6)) + tuple(round(v, 9) for v in q)


def _shapeKey(tgt, shape):
    """Form-Kennung von shape (= localShape von tgt): gleich bei gleicher
    Geometrie, auch nach Neuberechnung."""
    # Solange tgt nicht neu berechnet wurde, ist seine Form dieselbe: dann
    # nicht erneut auswerten (derselbe Koerper kommt fuer jede Schraube vor).
    try:
        own = tgt.Shape
        memo = (tgt.Document.Name, tgt.Name, own.hashCode())
    except Exception:
        return _shapeKeyOf(shape)
    hit = _SHAPE_KEYS.get(memo)
    if hit is not None:
        return hit[0]
    if len(_SHAPE_KEYS) > 500:
        _SHAPE_KEYS.clear()
    key = _shapeKeyOf(shape)
    # die Form mit ablegen: solange sie lebt, kann ihre Kennung (hashCode)
    # nicht an eine andere Form vergeben werden
    _SHAPE_KEYS[memo] = (key, own)
    return key


_SHAPE_KEYS = {}


def _shapeKeyOf(shape):
    bb = shape.BoundBox
    vs = shape.Vertexes
    sx = sy = sz = 0.0
    for v in vs:
        p = v.Point
        sx += p.x
        sy += p.y
        sz += p.z
    return (tuple(round(v, 5) for v in (bb.XMin, bb.YMin, bb.ZMin, bb.XMax, bb.YMax, bb.ZMax)),
            len(shape.Faces), len(shape.Edges), len(vs), round(sx, 4), round(sy, 4), round(sz, 4))


def _boxHits(localBox, placement, box):
    """Huellquader localBox (lokal) in der Lage placement schneidet box (global)?"""
    if not localBox.isValid():
        return True
    gb = App.BoundBox()
    for i in range(8):
        gb.add(placement.multVec(localBox.getPoint(i)))
    return gb.intersect(box)


# ---------------------------------------------------------------------------
# Kandidaten-Cache im Batch: candidates() laeuft sonst fuer jede Messung den
# ganzen Baum ab und holt jede Form (Part.getShape) -- bei vielen Garnituren
# O(Garnituren x Teile). Im Batch werden Form und globaler Huellquader je Teil
# einmal bestimmt; ein Dokument-Beobachter meldet Aenderungen.
# ---------------------------------------------------------------------------

_CAND = {}  # Dokumentname -> Cache (siehe _startCandCache)
_OWN_MODULES = tuple(__package__ + "." + m for m in ("FstGarnitur", "FstSimple", "FstHole", "DofCore", "DofPattern")) + (
    "JointObject", "FastenersCmd", "PEMInserts", "FastenerBase")
_TREE_PROPS = ("Placement", "Visibility", "Group", "LinkedObject", "LinkPlacement", "ElementList")


def _ownObject(obj):
    """Objekt der Garnituren selbst (Teile, Daten, Bohrungen, Bindungen): aendert die Kandidaten nicht."""
    try:
        if obj.TypeId in SKIP_TYPES or obj.TypeId.startswith("Assembly::"):
            return True
        if type(getattr(obj, "Proxy", None)).__module__ in _OWN_MODULES:
            return True
        if isGarniturPart(obj):
            return True
        par = obj.getParentGeoFeatureGroup()
        return par is not None and isGarniturPart(par)
    except Exception:
        return False


class _CandObserver:
    def _cache(self, obj):
        try:
            return _CAND.get(obj.Document.Name)
        except Exception:
            return None

    def slotCreatedObject(self, obj):
        c = self._cache(obj)
        if c is not None:
            c["new"].add(obj.Name)  # Proxy fehlt noch: erst bei der naechsten Messung einordnen

    def slotDeletedObject(self, obj):
        c = self._cache(obj)
        if c is not None and not _ownObject(obj):
            c["walk"] = True

    def slotBeforeChangeObject(self, obj, prop):
        if prop != "Group":
            return
        c = self._cache(obj)
        if c is not None:
            try:
                c["before"][obj.Name] = {x.Name for x in obj.Group}
            except Exception:
                pass

    def slotChangedObject(self, obj, prop):
        if prop != "Shape" and prop not in _TREE_PROPS:
            return
        c = self._cache(obj)
        if c is None:
            return
        before = c["before"].pop(obj.Name, None) if prop == "Group" else None
        if obj.Name in c["new"] or _ownObject(obj):
            return
        if prop == "Shape":
            c["dirty"].add(obj.Name)
        elif before is not None and _onlyHiddenMembers(obj, before):
            return  # z. B. neue Garnitur in 'Verbindungsmittel', versteckte Hilfskoerper in Ordnern
        else:
            c["walk"] = True


def _onlyHiddenMembers(group, before):
    """Gruppe hat nur eigene oder ausgeblendete Objekte gewonnen oder verloren (aendert die Kandidaten nicht)."""
    try:
        now = {x.Name for x in group.Group}
    except Exception:
        return False
    doc = group.Document
    for n in now ^ before:
        o = doc.getObject(n)
        if o is not None and _visible(o) and not _ownObject(o):
            return False
    return True


_OBSERVER = None


def _startCandCache(doc):
    global _OBSERVER
    if _OBSERVER is None:
        _OBSERVER = _CandObserver()
        App.addDocumentObserver(_OBSERVER)
    # roots: Wurzel -> Eintraege; shapes: (Pfad, Name) -> (Lage, Eintrag); new/dirty: gemeldete Objekte;
    # walk: Baum neu ablaufen (die Formen unveraenderter Teile bleiben)
    _CAND[doc.Name] = {"roots": {}, "shapes": {}, "new": set(), "dirty": set(), "walk": False, "before": {}}


def _endCandCache(doc):
    _CAND.pop(doc.Name, None)


def _globalBox(localBox, placement):
    if not localBox.isValid():
        return None
    gb = App.BoundBox()
    for i in range(8):
        gb.add(placement.multVec(localBox.getPoint(i)))
    return gb


def _candEntry(cand):
    """[Kandidat, lokale Form, globaler Huellquader oder None, hat Volumen (None = noch nicht bestimmt)]."""
    shape = localShape(cand[1])
    if shape is None:
        return None
    return [cand, shape, _globalBox(shape.BoundBox, cand[3]), None]


def _walkEntries(c, root):
    """Kandidaten neu ablaufen; Form und Huellquader unveraenderter Teile (gleicher Pfad, gleiche Lage, keine
    gemeldete Formaenderung) aus dem Cache."""
    shapes = c["shapes"]
    dirty = c["dirty"]
    res = []
    for cand in candidates(root):
        k = (tuple(cand[0]), cand[1].Name)
        pk = _placementKey(cand[3])
        old = shapes.get(k)
        if old is not None and old[0] == pk and cand[1].Name not in dirty and cand[2].Name not in dirty:
            e = old[1]
            if e is not None:
                e = [cand] + e[1:]
        else:
            e = _candEntry(cand)
        shapes[k] = (pk, e)
        if e is not None:
            res.append(e)
    return res


def _candidateEntries(root):
    doc = root.Document if root is not None else App.ActiveDocument
    c = _CAND.get(doc.Name) if doc is not None else None
    if c is None:
        return [x for x in (_candEntry(cd) for cd in candidates(root)) if x is not None]
    if c["new"]:
        for n in c["new"]:
            o = doc.getObject(n)
            if o is not None and _visible(o) and not _ownObject(o):
                c["walk"] = True
                break
        c["new"].clear()
    if c["walk"] or c["dirty"]:
        # Formaenderungen: betroffene Eintraege neu bestimmen (beim Ablaufen); ein Teil ohne Form,
        # das jetzt eine hat, taucht dabei ebenfalls auf
        c["roots"].clear()
        c["walk"] = False
    key = root.Name if root is not None else ""
    entries = c["roots"].get(key)
    if entries is None:
        entries = _walkEntries(c, root)
        c["roots"][key] = entries
        c["dirty"].clear()
    return entries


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
    # Strahlenbereich (global): nur Teile, deren Huellquader ihn schneidet, werden kopiert und geschnitten
    rayBox = App.BoundBox()
    for o in origins:
        rayBox.add(o)
        rayBox.add(o + d * (dist + 0.05 + over))
    rayBox.enlarge(0.1)
    relevant = []
    for e in _candidateEntries(root):
        cand, shape, gbox = e[0], e[1], e[2]
        path, obj, tgt, cframe = cand
        if obj.Name in exclude or tgt.Name in exclude:
            continue
        if gbox is not None and not gbox.intersect(rayBox):
            continue
        if e[3] is None:
            e[3] = bool(shape.Solids)
        if not e[3]:
            continue
        relevant.append((cand, shape))

    # Unveraendert seit der letzten Messung (Lage, Pruefparameter, Teile)?
    key = (_placementKey(frame), round(dist, 6), round(probeRadius, 6), tuple(sorted(exclude)),
           tuple((tuple(c[0]), c[2].Name, _placementKey(c[3]), _shapeKey(c[2], sh)) for c, sh in relevant))
    cached = _CLAMP_CACHE.get(key)
    if cached is not None:
        clamp, paths = cached
        return clamp, [c for c, _ in relevant if tuple(c[0]) in paths]

    Lr = dist + 0.05 + over
    if not ANALYTIC_CLAMP:
        # alle Strahlen in einem Verbund: ein Schnitt je Koerper statt einer je Strahl
        rays = Part.makeCompound([Part.LineSegment(o, o + d * Lr).toShape() for o in origins])
    for cand, shape in relevant:
        cframe = cand[3]
        if ANALYTIC_CLAMP:
            # Strahlen ins System der Form (statt die Form zu kopieren und zu verschieben):
            # global = cframe * P0^-1 * lokal, P0 = Lage der Form
            T = shape.Placement.multiply(cframe.inverse())
            lo = [T.multVec(o) for o in origins]
            ld = T.Rotation.multVec(d)
            lbox = App.BoundBox()
            for o in lo:
                lbox.add(o)
                lbox.add(o + ld * Lr)
            lbox.enlarge(0.1)
            spans = _intervalsFast(shape, lo, ld, Lr, T.multVec(start), lbox)
        else:
            shape = shape.copy()
            shape.Placement = cframe
            spans = _intervals(shape, rays, start, d, rayBox)
        found = False
        # alle Strahlen beginnen in derselben Ebene quer zu d: der Abstand
        # entlang d ist fuer jeden Strahl (pt - start) . d
        for a, b in spans:
            a -= 0.05
            b -= 0.05
            if b > 1e-3 and b <= dist + 1e-3:
                found = True
                clamp = max(clamp, b)
        if found:
            hits.append(cand)
    if len(_CLAMP_CACHE) > 2000:
        _CLAMP_CACHE.clear()
    _CLAMP_CACHE[key] = (clamp, frozenset(tuple(c[0]) for c in hits))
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

        add("App::PropertyString", "FaceRoot", tr("Bezug"), tr("Wurzelobjekt der Auswahl"), 1)
        add("App::PropertyString", "FaceSub", tr("Bezug"), tr("Fläche (Pfad)"), 1)
        add("App::PropertyString", "PointSub", tr("Bezug"), tr("Startpunkt (optional)"), 1)
        add("App::PropertyString", "DirectionSub", tr("Bezug"), tr("Richtungskante (optional)"), 1)
        add("App::PropertyString", "Component", tr("Bezug"), tr("Bauteil der Fläche in der Baugruppe"), 1)
        add("App::PropertyPlacement", "FrameInPart", tr("Bezug"), tr("Flächensystem relativ zum Bauteil"), 2)
        add("App::PropertyDistance", "OffsetX", tr("Position"), tr("Versatz in x (Flächenrichtung)"))
        add("App::PropertyDistance", "OffsetY", tr("Position"), tr("Versatz in y"))
        add("App::PropertyAngle", "Angle", tr("Position"), tr("Drehung um die Schraubenachse"))
        if add("App::PropertyEnumeration", "ScrewType", tr("Schraube"), tr("Fasteners-Schraubentyp")):
            obj.ScrewType = [DEFAULT_SCREW]
        if add("App::PropertyEnumeration", "Diameter", tr("Schraube"), tr("Nenndurchmesser")):
            obj.Diameter = [DEFAULT_DIAMETER]
        if add("App::PropertyLength", "Protrusion", tr("Schraube"), tr("Mindest-Überstand über die letzte Mutter")):
            obj.Protrusion = 2.0
        add("App::PropertyString", "ScrewLength", tr("Schraube"), tr("Ermittelte Schraubenlänge"), 1)
        add("App::PropertyBool", "Simplified", tr("Schraube"),
            tr("Vereinfachte Darstellung: einfache Körper statt Fasteners-Teilen (ohne Fasen und Gewinde)"))
        if add("App::PropertyLength", "CheckingDistance", tr("Prüfung"), tr("Wie weit nach Teilen gesucht wird")):
            obj.CheckingDistance = 100.0
        add("App::PropertyBool", "Reverse", tr("Prüfung"), tr("Schraubenrichtung umkehren (Kopf auf der Gegenseite)"))
        add("App::PropertyLength", "ClampLength", tr("Prüfung"), tr("Ermittelte Klemmlänge"), 1)
        add("App::PropertyStringList", "ClampedParts", tr("Prüfung"), tr("Geklemmte Teile"), 1)
        if add("App::PropertyStringList", "HeadSide", tr("Stapel"), tr("Unter dem Kopf, von der Fläche aus")):
            obj.HeadSide = list(DEFAULT_HEAD_SIDE)
        if add("App::PropertyStringList", "NutSide", tr("Stapel"), tr("Mutterseite, von der Fläche aus")):
            obj.NutSide = list(DEFAULT_NUT_SIDE)
        if add("App::PropertyBool", "MakeHoles", tr("Bohrung"), tr("Bohrungen in die Teile schneiden")):
            obj.MakeHoles = True
        if add("App::PropertyEnumeration", "HoleClearance", tr("Bohrung"), tr("Durchgangsloch nach ISO 273")):
            obj.HoleClearance = CLEARANCES
            obj.HoleClearance = "mittel"
        localizeEnum(obj, "HoleClearance", CLEARANCES)
        add("App::PropertyLength", "HoleDiameter", tr("Bohrung"), tr("Bohrungsdurchmesser (Standard)"), 1)
        add("App::PropertyStringList", "HoleOverrides", tr("Bohrung"), tr("Lochspiel je Teil: Zielname=fein|mittel|grob oder Spiel in mm"),
        )
        _localizeOverrides(obj)
        add("App::PropertyStringList", "ClampedTargets", tr("Prüfung"), tr("Geklemmte Teile (Zielobjekte)"), 2)
        add("App::PropertyStringList", "HoleMirrors", tr("Intern"), tr("Gespiegelte Teile mit Bohrung (Namen)"), 2)
        add("App::PropertyStringList", "HoleBims", tr("Intern"), tr("Bohrungen in BIM-Teilen (Namen)"), 2)
        add("App::PropertyString", "PatternX", tr("Lochbild"), tr("Abstände in x, z. B. '70 70' oder '2*70' (leer = eine Reihe)"))
        add("App::PropertyString", "PatternY", tr("Lochbild"), tr("Abstände in y, z. B. '50' (leer = eine Reihe)"))
        add("App::PropertyBool", "PatternCentered", tr("Lochbild"), tr("Lochbild mittig zum Bezugspunkt"))
        add("App::PropertyFloatList", "BoltClamps", tr("Intern"), tr("Klemmlänge je Schraube"), 2)
        add("App::PropertyFloat", "CutDiameter", tr("Intern"), tr("Größter gebohrter Durchmesser"), 2)
        for p in ("PatternX", "PatternY"):
            if obj.getEditorMode(p):
                obj.setEditorMode(p, 0)  # aeltere Dateien: Lochbild war ausgeblendet
        add("App::PropertyLinkListHidden", "Items", tr("Intern"), tr("Schraube, Scheiben, Muttern"))
        add("App::PropertyStringList", "ItemRoles", tr("Intern"), tr("Rolle je Teil"), 2)
        add("App::PropertyLinkHidden", "HoleTool", tr("Intern"), tr("Bohrungskörper"))
        add("App::PropertyStringList", "HoleFeatures", tr("Intern"), tr("Bohrungs-Features (Namen)"), 2)
        add("App::PropertyString", "HoldJoint", tr("Intern"), tr("DoF-Bindung zum Bauteil"), 2)
        add("App::PropertyString", "Status", tr("Garnitur"), tr("Zustand"), 1)

    def onDocumentRestored(self, obj):
        self.setProperties(obj)
        if App.GuiUp:
            # nach dem Laden: Garnituren in die Gruppe "Verbindungsmittel"
            from PySide import QtCore

            docname = obj.Document.Name
            QtCore.QTimer.singleShot(0, lambda: _groupLater(docname))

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


CONNECTOR_GROUP = "AetConnectorGroup"


def connectorGroup(assembly):
    """Gruppe 'Verbindungsmittel' in der Baugruppe (wird bei Bedarf angelegt).

    Eine einfache Gruppe ohne eigenes Koordinatensystem: Lagen und Bindungen
    der Garnituren bleiben wie direkt in der Baugruppe, nur der Baum wird
    uebersichtlicher.
    """
    for o in assembly.Group:
        if o.TypeId == "App::DocumentObjectGroup" and hasattr(o, CONNECTOR_GROUP):
            ensureMaterial(o, GROUP_MATERIAL_DOC)
            ensureSimplified(o)
            return o
    g = assembly.newObject("App::DocumentObjectGroup", "Verbindungsmittel")
    g.Label = tr("Verbindungsmittel")
    _mark(g, CONNECTOR_GROUP, "1")
    ensureMaterial(g, GROUP_MATERIAL_DOC)
    ensureSimplified(g)
    return g


def ensureSimplified(group):
    """Schalter 'Simplified' an der Gruppe 'Verbindungsmittel' (gilt fuer alle ihre Garnituren)."""
    if "Simplified" not in group.PropertiesList:
        group.addProperty("App::PropertyBool", "Simplified", tr("Verbindungsmittel"),
                          tr("Vereinfachte Darstellung für alle Garnituren dieser Gruppe"))


def isAutoGarniturLabel(label):
    """Bezeichnung im Schema der Garnituren, alt oder neu, mit/ohne Nummer.

    'Garnitur M10x25', 'Garnitur 4× M6x16 001', 'Garnitur 1×M10x25 002'
    (auch englisch). So werden auch von Hand so benannte Garnituren beim
    Neuberechnen nachgefuehrt, frei gewaehlte Namen aber nicht.
    """
    import re

    words = {"Garnitur", tr("Garnitur {}{}x{}").split("{")[0].strip()}
    for w in words:
        if re.match(r"^{}\s+(\d+\s*[×x]\s*)?M[\d.,]+x[\d/?.,]+(\s+\d{{3}})?$".format(re.escape(w)), label):
            return True
        # Vorgabe beim Anlegen ('Garnitur', 'Garnitur006', 'Garnitur 002'): noch nie benannt
        if re.match(r"^{}\s*(\d{{3}})?$".format(re.escape(w)), label):
            return True
    return False


def renameOldGarniturLabel(obj):
    """'Garnitur 4× M6x16 001' -> 'Garnitur 4×M6x16 001', 'Garnitur M10x25' -> 'Garnitur 1×M10x25'.

    Nur fuer Namen im Schema; die Nummer bleibt. Danach gilt der Name als
    automatisch (wird beim Neuberechnen nachgefuehrt).
    """
    import re

    from . import DofCore

    label = obj.Label
    if not isAutoGarniturLabel(label):
        return False
    m = re.match(r"^(\S+(?: \S+)*?)\s+(?:(\d+)\s*[×x]\s*)?(M[\d.,]+x[\d/?.,]+)(\s+\d{3})?$", label)
    if not m:
        return False
    new = "{} {}×{}{}".format(m.group(1), m.group(2) or "1", m.group(3), m.group(4) or "")
    if new != label:
        obj.Label = new
    if DofCore.AUTO_LABEL not in obj.PropertiesList:
        _mark(obj, DofCore.AUTO_LABEL, obj.Label)
    return new != label


def groupConnectors(assembly):
    """Garnituren und ihre Kopien, die direkt in der Baugruppe liegen, in die
    Gruppe 'Verbindungsmittel' verschieben (Dateien bis 0.2).

    Die Bindungen verweisen direkt auf die Objekte, nicht ueber einen Pfad;
    sie bleiben daher gueltig. Rueckgabe: Anzahl verschobener Objekte.
    """
    # Group einer Baugruppe enthaelt auch die Objekte in Untergruppen
    todo = [o for o in assembly.Group
            if (isGarniturPart(o) or (isLink(o) and isFollower(o)))
            and o.getParentGroup() in (None, assembly)]
    if not todo and not any(isGarniturPart(o) for o in assembly.Group):
        return 0
    group = connectorGroup(assembly)  # legt auch die Material-Eigenschaft an
    for o in todo:
        assembly.removeObject(o)
        group.addObject(o)
    # aeltere Garnituren: Material-Eigenschaft, Namen im neuen Schema
    for o in group.Group:
        if isGarniturPart(o):
            ensureMaterial(o, PART_MATERIAL_DOC)
        if isGarniturPart(o) or (isLink(o) and isFollower(o)):
            renameOldGarniturLabel(o)
    return len(todo)


def _groupLater(docname):
    try:
        doc = App.getDocument(docname)
    except Exception:
        return
    n = 0
    for asm in [o for o in doc.Objects if o.isDerivedFrom("Assembly::AssemblyObject")]:
        try:
            n += groupConnectors(asm)
        except Exception as e:
            App.Console.PrintWarning("Advanced Engineering Tools: {}\n".format(e))
    if n:
        App.Console.PrintMessage(
            trf("Advanced Engineering Tools: {} Garnitur(en) in die Gruppe 'Verbindungsmittel' verschoben.\n", n))


# ---------------------------------------------------------------------------
# Material: Gruppe -> Garnituren -> Schrauben, Scheiben, Muttern
# ---------------------------------------------------------------------------

MATERIAL = "ShapeMaterial"  # Name wie bei Part-Objekten: so wirkt auch der Befehl "Material"
GROUP_MATERIAL_DOC = tr("Material für alle Garnituren der Gruppe")
PART_MATERIAL_DOC = tr("Material für Schraube, Scheiben und Muttern")


DEFAULT_MATERIAL = "7f9fd73b-50c9-41d8-b7b2-575a030c1eeb"  # "Default" wie bei Part-Objekten


def ensureMaterial(obj, doc):
    if MATERIAL in obj.PropertiesList:
        return
    obj.addProperty("Materials::PropertyMaterial", MATERIAL, tr("Material"), doc)
    try:  # neu angelegt ist sie leer (ohne Namen), nicht "Default"
        import Materials

        setattr(obj, MATERIAL, Materials.MaterialManager().getMaterial(DEFAULT_MATERIAL))
    except Exception:
        pass


def _isDefault(mat):
    try:
        return mat is None or not mat.UUID or not mat.Name or mat.Name == "Default"
    except Exception:
        return True


def _setMaterial(obj, mat):
    """Material setzen, wenn es sich unterscheidet. Rueckgabe: geaendert?"""
    if MATERIAL not in obj.PropertiesList and not obj.isDerivedFrom("Part::Feature"):
        return False
    try:
        cur = obj.getPropertyByName(MATERIAL)
        if cur is not None and cur.UUID == mat.UUID:
            return False
        setattr(obj, MATERIAL, mat)
        return True
    except Exception:
        return False


def applyMaterial(part):
    """Material der Garnitur an Schraube, Scheiben und Muttern weitergeben.

    Ohne eigenes Material (Standard) bleibt das der Einzelteile unberuehrt.
    """
    if MATERIAL not in part.PropertiesList:
        return
    mat = part.getPropertyByName(MATERIAL)
    if _isDefault(mat):
        return
    data = dataOf(part)
    for it in (getattr(data, "Items", None) or []) if data is not None else []:
        if it is not None:
            _setMaterial(it, mat)


def applyGroupMaterial(group):
    """Material der Gruppe 'Verbindungsmittel' an alle ihre Garnituren."""
    if MATERIAL not in group.PropertiesList:
        return
    mat = group.getPropertyByName(MATERIAL)
    if _isDefault(mat):
        return
    for o in group.Group:
        if isGarniturPart(o):
            ensureMaterial(o, PART_MATERIAL_DOC)
            _setMaterial(o, mat)
            applyMaterial(o)


class _MaterialObserver:
    """Reicht eine Materialaenderung an Gruppe oder Garnitur sofort weiter."""

    def __init__(self):
        self.busy = False

    def slotChangedObject(self, obj, prop):
        if prop == "Simplified" and not self.busy:
            _simplifiedChanged(obj)
            return
        if prop in _ITEM_PROPS and not self.busy:
            _itemPropChanged(obj)
            return
        if prop != MATERIAL or self.busy:
            return
        try:
            if obj.Document.Restoring:
                return
        except Exception:
            pass
        self.busy = True
        try:
            if isGarniturPart(obj):
                applyMaterial(obj)
            elif obj.TypeId == "App::DocumentObjectGroup" and CONNECTOR_GROUP in obj.PropertiesList:
                self.busy = False  # die Garnituren reichen selbst weiter
                applyGroupMaterial(obj)
        except Exception as e:
            App.Console.PrintWarning("Advanced Engineering Tools (Material): {}\n".format(e))
        finally:
            self.busy = False


_materialObserver = None


def _simplifiedChanged(obj):
    """Darstellung umgeschaltet: an der Gruppe -> alle Garnituren; an einer Garnitur -> neu aufbauen (GUI)."""
    try:
        doc = obj.Document
        if doc.Restoring or (hasattr(obj, "isRestoring") and obj.isRestoring()):
            return
    except Exception:
        return
    if obj.TypeId == "App::DocumentObjectGroup" and CONNECTOR_GROUP in obj.PropertiesList:
        for o in obj.Group:
            data = dataOf(o) if isGarniturPart(o) else None
            if data is not None and bool(getattr(data, "Simplified", False)) != obj.Simplified:
                data.Simplified = obj.Simplified  # meldet sich selbst (unten)
        return
    if type(getattr(obj, "Proxy", None)).__name__ != DATA_TYPE or not App.GuiUp:
        return
    part = partOf(obj)
    if part is None or inBatch(doc):
        return
    _pendingDisplay.setdefault(doc.Name, set()).add(part.Name)
    from PySide import QtCore

    QtCore.QTimer.singleShot(0, lambda n=doc.Name: _displayLater(n))


_pendingDisplay = {}

# Eigenschaften, die die Teile der Garnitur bestimmen: im Eigenschaften-Editor geaendert, baut die Garnitur
# danach neu auf (der Dialog baut selbst auf; dann passen die Teile schon und es passiert nichts doppelt)
_ITEM_PROPS = ("Diameter", "ScrewType", "HeadSide", "NutSide", "PatternX", "PatternY")


def _itemPropChanged(obj):
    if type(getattr(obj, "Proxy", None)).__name__ != DATA_TYPE or not App.GuiUp:
        return
    try:
        doc = obj.Document
        if doc.Restoring or (hasattr(obj, "isRestoring") and obj.isRestoring()) or inBatch(doc):
            return
    except Exception:
        return
    part = partOf(obj)
    if part is None:
        return
    _pendingDisplay.setdefault(doc.Name, set()).add(part.Name)
    from PySide import QtCore

    QtCore.QTimer.singleShot(0, lambda n=doc.Name: _displayLater(n))


def needsItemUpdate(part):
    """Passen Typ, Durchmesser und Anzahl der Teile nicht mehr zu den Einstellungen der Garnitur?"""
    data = dataOf(part)
    if data is None:
        return False
    try:
        full = _stackSpec(data) * len(boltPositions(data))
        items = list(data.Items)
        if len(items) != len(full) or list(data.ItemRoles) != [r for r, _ in full]:
            return True
        for (_, ftype), it in zip(full, items):
            if it is None or it.Type != ftype:
                return True
            want = closestDiameter(ftype, data.Diameter)
            if want and it.Diameter != want:
                return True
    except Exception:
        return False
    return False


def needsDisplayUpdate(part):
    """Passen die Teile der Garnitur nicht zur eingestellten Darstellung?"""
    from . import FstSimple

    data = dataOf(part)
    if data is None:
        return False
    simple = bool(getattr(data, "Simplified", False))
    return any(it is not None and FstSimple.isSimple(it) != simple for it in data.Items)


def _displayLater(docname):
    if _REBUILDING[0]:
        from PySide import QtCore

        QtCore.QTimer.singleShot(200, lambda: _displayLater(docname))  # nicht mitten in einem Neuaufbau
        return
    names = _pendingDisplay.pop(docname, set())
    if not names or docname not in App.listDocuments():
        return
    doc = App.getDocument(docname)
    parts = [p for p in (doc.getObject(n) for n in sorted(names)) if p is not None and isGarniturPart(p)]
    todo = [(p, needsItemUpdate(p)) for p in parts]
    todo = [(p, items) for p, items in todo if items or needsDisplayUpdate(p)]
    if not todo:
        return
    doc.openTransaction(tr("Garnitur aktualisieren") if any(i for _, i in todo) else tr("Darstellung umschalten"))
    try:
        with batch(doc):
            for p, items in todo:
                rebuild(p, measure=items)  # andere Groesse: Laenge neu ermitteln
        doc.commitTransaction()
    except Exception as e:
        doc.abortTransaction()
        App.Console.PrintError(tr("Garnitur: {}\n").format(e))


def installMaterialObserver():
    global _materialObserver
    if _materialObserver is None:
        _materialObserver = _MaterialObserver()
        App.addDocumentObserver(_materialObserver)


def create(doc, rootName, faceSub, pointSub="", dirSub="", build=True):
    """Neue Garnitur an einer Flaeche. Gibt das App::Part zurueck.

    build=False: noch nicht aufbauen (kein Messen, keine Teile) -- fuer Skripte, die danach Typ, Durchmesser und
    Raster setzen und dann einmal rebuild() aufrufen (sonst wird mit den Vorgaben gemessen und gebaut und gleich
    wieder umgebaut)."""
    assembly = assemblyFor(doc, rootName, faceSub)
    part = doc.addObject("App::Part", "Garnitur")
    from . import DofCore

    _mark(part, DofCore.AUTO_LABEL, part.Label)  # Bezeichnung automatisch: rebuild setzt 'Garnitur 1×M12x60 001'
    if assembly is not None:
        group = connectorGroup(assembly)
        group.addObject(part)
    ensureMaterial(part, PART_MATERIAL_DOC)
    if assembly is not None and not _isDefault(group.getPropertyByName(MATERIAL)):
        setattr(part, MATERIAL, group.getPropertyByName(MATERIAL))
    simple = assembly is not None and bool(getattr(group, "Simplified", False))
    data = doc.addObject("App::FeaturePython", "GarniturDaten")
    GarniturData(data)
    data.Label = tr("Garnitur-Daten")
    part.addObject(data)
    data.Simplified = simple  # Darstellung der Gruppe uebernehmen
    data.FaceRoot = rootName
    data.FaceSub = faceSub
    data.PointSub = pointSub or ""
    data.DirectionSub = dirSub or ""
    setScrewType(data, DEFAULT_SCREW, DEFAULT_DIAMETER)
    if App.GuiUp:
        from . import FstGarniturGui

        FstGarniturGui.ViewProviderGarniturData(data.ViewObject)
    if build:
        rebuild(part, refresh=True)
    else:
        refreshFrame(data)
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


EDGE_TOL = 1e-4


class FaceMap:
    """Aussenraender der Flaechen in der Garnitur-Ebene, einmal als 2D-Polygone
    im Flaechensystem aufbereitet.

    Fuer das Platzieren mit der Maus: Punkt-in-Flaeche und Randabstaende
    werden dann rein rechnerisch bestimmt, ohne bei jeder Mausbewegung die
    Form des Bauteils zu holen und Boolesche Operationen zu rechnen.
    """

    def __init__(self, data):
        self.frame = baseFrame(data)
        inv = self.frame.inverse()
        self.polys = []  # (Flaeche, [(x, y), ...], (xmin, xmax, ymin, ymax))
        for face in planeFaces(data):
            wire = face.OuterWire if face.OuterWire else face.Wires[0]
            defl = max(0.01, wire.BoundBox.DiagonalLength / 2000.0)
            try:
                pts = wire.discretize(Deflection=defl)
            except Exception:
                pts = [v.Point for v in wire.OrderedVertexes]
            poly = [(q.x, q.y) for q in (inv.multVec(p) for p in pts)]
            if len(poly) > 1 and abs(poly[0][0] - poly[-1][0]) < 1e-9 and abs(poly[0][1] - poly[-1][1]) < 1e-9:
                poly.pop()
            if len(poly) < 3:
                continue
            xs = [p[0] for p in poly]
            ys = [p[1] for p in poly]
            self.polys.append((face, poly, (min(xs), max(xs), min(ys), max(ys))))

    def valid(self, data):
        try:
            return self.frame.isSame(baseFrame(data), 1e-9)
        except Exception:
            return False

    def local(self, point):
        q = self.frame.inverse().multVec(point)
        return q.x, q.y

    def toGlobal(self, x, y):
        return self.frame.multVec(App.Vector(x, y, 0))

    @staticmethod
    def _segments(poly):
        n = len(poly)
        for i in range(n):
            yield poly[i], poly[(i + 1) % n]

    @classmethod
    def _inside(cls, poly, x, y):
        inside = False
        for (x1, y1), (x2, y2) in cls._segments(poly):
            # auf dem Rand zaehlt als innen
            dx, dy = x2 - x1, y2 - y1
            L2 = dx * dx + dy * dy
            if L2 > 0:
                t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / L2))
                if (x1 + t * dx - x) ** 2 + (y1 + t * dy - y) ** 2 < EDGE_TOL * EDGE_TOL:
                    return True
            if (y1 > y) != (y2 > y):
                xc = x1 + (y - y1) * dx / dy
                if xc > x:
                    inside = not inside
        return inside

    def polyAt(self, x, y):
        for entry in self.polys:
            x0, x1, y0, y1 = entry[2]
            if x0 - EDGE_TOL <= x <= x1 + EDGE_TOL and y0 - EDGE_TOL <= y <= y1 + EDGE_TOL:
                if self._inside(entry[1], x, y):
                    return entry
        return None

    def faceAt(self, point):
        e = self.polyAt(*self.local(point))
        return e[0] if e else None

    def distances(self, x, y, entry=None):
        """{Richtung: Abstand} zum ersten Rand in +x, -x, +y, -y (lokal)."""
        entry = entry or self.polyAt(x, y)
        if entry is None:
            return {}
        best = {}
        for (x1, y1), (x2, y2) in self._segments(entry[1]):
            # waagrechter Strahl (y fest)
            if (y1 - y) * (y2 - y) <= 0 and abs(y2 - y1) > 1e-12:
                xc = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                for k, t in (("+x", xc - x), ("-x", x - xc)):
                    if t > EDGE_TOL and t < best.get(k, 1e300):
                        best[k] = t
            # senkrechter Strahl (x fest)
            if (x1 - x) * (x2 - x) <= 0 and abs(x2 - x1) > 1e-12:
                yc = y1 + (x - x1) * (y2 - y1) / (x2 - x1)
                for k, t in (("+y", yc - y), ("-y", y - yc)):
                    if t > EDGE_TOL and t < best.get(k, 1e300):
                        best[k] = t
        return best

    def edgeDistances(self, point):
        x, y = self.local(point)
        d = self.distances(x, y)
        res = []
        for k, (ux, uy) in (("+x", (1, 0)), ("-x", (-1, 0)), ("+y", (0, 1)), ("-y", (0, -1))):
            if k in d:
                res.append((k, self.toGlobal(x + ux * d[k], y + uy * d[k]), d[k]))
        return res


def faceAt(data, point, fmap=None):
    """Flaeche, in deren Aussenrand der Punkt liegt (Bohrungen zaehlen als innen)."""
    return (fmap or FaceMap(data)).faceAt(point)


def edgeDistances(data, point, face=None, fmap=None):
    """Abstaende vom Punkt zum Flaechenrand in +x, -x, +y, -y des Flaechensystems.

    Ergebnis: Liste (Name, Randpunkt, Abstand); Richtungen ohne Rand fehlen.
    """
    return (fmap or FaceMap(data)).edgeDistances(point)


def snapToEdges(data, point, step, fmap=None):
    """Punkt so verschieben, dass die Abstaende zum naechsten Rand in x und in y
    glatte Vielfache von step sind (statt der x/y-Werte im Flaechensystem).

    Richtungen ohne Rand rasten wie bisher auf das x/y-Raster ein.
    Ergebnis: globaler Punkt (auf der Flaechenebene).
    """
    fmap = fmap or FaceMap(data)
    x, y = fmap.local(point)
    for _ in range(2):  # zweiter Durchgang fuer schraege Raender
        dist = fmap.distances(x, y)
        nx, ny = x, y
        for axis, plus, minus in (("x", "+x", "-x"), ("y", "+y", "-y")):
            v = x if axis == "x" else y
            cands = [(dist[k], s) for k, s in ((plus, 1), (minus, -1)) if k in dist]
            if cands:
                d, s = min(cands)
                # Rand bleibt, Abstand wird glatt (nie 0: nicht genau auf den Rand)
                v = v + s * (d - max(snapValue(d, step), step))
            else:
                v = snapValue(v, step)
            if axis == "x":
                nx = v
            else:
                ny = v
        if abs(nx - x) < 1e-9 and abs(ny - y) < 1e-9:
            break
        x, y = nx, ny
    return fmap.toGlobal(x, y)


def _setPartPlacement(part, globalFrame):
    pf = parentFrameOf(part)
    part.Placement = pf.inverse() * globalFrame


# Fasteners-Teile werden nur berechnet, wenn ihre Form gebraucht wird (_height) oder beim Dokument-Recompute:
# vorher lief execute() je Teil bis zu fuenfmal (Anlegen, Typ, Durchmesser, Hoehe, Laenge).


def _needsShape(item):
    return "Touched" in item.State or "Invalid" in item.State or item.Shape.isNull()


def _newItem(doc, part, ftype, diam=None, simple=False):
    if simple:
        from . import FstSimple

        return FstSimple.newItem(doc, part, ftype, diam)
    fc, sm = fasteners()
    a = doc.addObject("Part::FeaturePython", sm.GetTypeName(ftype))
    fc.FSScrewObject(a, ftype, None)
    if App.GuiUp:
        fc.FSViewProviderTree(a.ViewObject)
    part.addObject(a)
    if diam:
        _setDiameter(a, diam)
    return a


def _ensureItem(doc, part, current, ftype, diam=None, simple=False):
    from . import FstSimple

    if current is not None and FstSimple.isSimple(current) != simple:
        doc.removeObject(current.Name)  # Darstellung gewechselt
        current = None
    if current is not None and simple:
        if current.Type != ftype:
            current.Type = ftype
        return current
    if current is not None:
        try:
            if current.Type == ftype:
                return current
            if ftype in current.getEnumerationsOfProperty("Type"):
                current.Type = ftype
                return current
        except Exception:
            pass
        doc.removeObject(current.Name)
    return _newItem(doc, part, ftype, diam, simple)


def _setDiameter(item, diam):
    d = closestDiameter(item.Type, diam)
    if d and item.Diameter != d:
        item.Diameter = d


def _height(item):
    if _needsShape(item):
        item.recompute()
    bb = item.Shape.optimalBoundingBox() if not item.Shape.isNull() else None
    return (bb.ZMax - bb.ZMin) if bb else 0.0


def _stackSpec(data):
    return (
        [("head", t) for t in data.HeadSide]
        + [("screw", data.ScrewType)]
        + [("nut", t) for t in data.NutSide]
    )


_REBUILDING = [0]  # laufende rebuild()-Aufrufe: verzoegerte Aktualisierungen warten
_SHRUNK = set()  # Garnituren, deren Bohrung im letzten Aufbau kleiner wurde


def rebuild(part, refresh=False, measure=True):
    """Garnitur vollstaendig aktualisieren. Nicht waehrend eines Recompute aufrufen.

    refresh: Flaechensystem aus der aktuellen Geometrie neu bestimmen.
    measure: Klemmlaenge und Klemmteile neu ermitteln.
    """
    _REBUILDING[0] += 1
    try:
        _SHRUNK.discard(part.Name)
        res = _rebuild(part, refresh, measure)
        if part.Name in _SHRUNK and inBatch(part.Document):
            _BATCH[part.Document.Name][2].add(part.Name)  # nach endBatch noch einmal messen
        elif part.Name in _SHRUNK:
            # kleinere Bohrung: gemessen wurde mit dem Pruefring der alten, groesseren Bohrung (die
            # Strahlen duerfen nicht in die noch vorhandenen Loecher fallen); jetzt sind die Bohrungen
            # angepasst, also noch einmal mit dem richtigen Ring messen (an schraegen Teilen anders)
            res = _rebuild(part, False, True)
        return res
    finally:
        _SHRUNK.discard(part.Name)
        _REBUILDING[0] -= 1


def _rebuild(part, refresh, measure):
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
    # vorhandene (noch nicht angepasste) Bohrungen: die Pruefstrahlen muessen
    # ausserhalb davon laufen, auch wenn die neue Bohrung kleiner wird (M12 -> M10)
    cutD = max(float(getattr(data, "CutDiameter", 0.0) or 0.0), data.HoleDiameter.Value, maxHoleDiameter(data))
    holeD = holeDiameter(diam, clearance(data))
    data.HoleDiameter = holeD

    positions = boltPositions(data)
    nb = len(positions)

    # Garnituren auf Kopien des Bauteils (Anordnen/Spiegeln) nachziehen,
    # bevor gemessen wird: auch ihre Klemmteile bekommen Bohrungen
    syncFollowersFor(part, helpers=False)

    # Klemmlaenge je Schraube
    clamps = list(getattr(data, "BoltClamps", []) or [])
    if len(clamps) != nb:
        clamps = [data.ClampLength.Value] * nb
    if measure:
        asm = assemblyFor(doc, data.FaceRoot, data.FaceSub)
        probe = max(holeD, maxHoleDiameter(data), cutD) / 2 + 0.3
        dist = data.CheckingDistance.Value
        found = {}
        for obj, iframe in instanceList(part):
            exclude = {part.Name, obj.Name}
            host = followerHostTarget(obj)
            if host is not None:
                exclude.add(host)
            for b, (x, y) in enumerate(positions):
                bframe = iframe * App.Placement(App.Vector(x, y, 0), App.Rotation())
                c, hs = measureClamp(bframe, dist, probe, exclude, asm)
                if obj is part:
                    clamps[b] = c
                for h in hs:
                    found.setdefault(h[2].Name, h)
        hits = list(found.values())
        data.ClampedParts = ["/".join(h[0]) for h in hits]
        data.ClampedTargets = [h[2].Name for h in hits]
        if max(clamps) < EPS:
            msgs.append(tr("Kein Material im Prüfabstand gefunden."))
        elif min(clamps) < EPS:
            msgs.append(tr("{} von {} Schrauben ohne Material.").format(sum(1 for c in clamps if c < EPS), nb))
    else:
        hits = None
    data.BoltClamps = clamps
    clamp = max(clamps)
    data.ClampLength = clamp

    # Teile anlegen / anpassen: je Schraube ein vollstaendiger Satz
    simple = bool(getattr(data, "Simplified", False))
    spec = _stackSpec(data)
    full = spec * nb
    old = [o for o in data.Items]
    roles = list(data.ItemRoles)
    items = []
    for i, (role, ftype) in enumerate(full):
        cur = old[i] if i < len(old) and i < len(roles) and roles[i] == role else None
        if cur is None and i < len(old) and old[i] is not None:
            doc.removeObject(old[i].Name)
        items.append(_ensureItem(doc, part, cur, ftype, diam, simple))
    for o in old[len(full):]:
        if o is not None:
            doc.removeObject(o.Name)
    data.Items = items
    data.ItemRoles = [r for r, _ in full]
    ensureMaterial(part, PART_MATERIAL_DOC)
    applyMaterial(part)

    ns = len(spec)
    heights = []
    for k, ((role, _), it) in enumerate(zip(full, items)):
        _setDiameter(it, diam)
        if k < ns:
            heights.append(0.0 if role == "screw" else _height(it))
    headSum = sum(h for (r, _), h in zip(spec, heights) if r == "head")
    nutSum = sum(h for (r, _), h in zip(spec, heights) if r == "nut")

    lengths = []
    for b, (x, y) in enumerate(positions):
        bitems = items[b * ns:(b + 1) * ns]
        cb = clamps[b]
        screw = bitems[len(data.HeadSide)]
        length = _pickLength(screw, headSum + cb + nutSum + data.Protrusion.Value, msgs)
        if length is not None and screw.Length != length:
            try:
                ok = simple or length in screw.getEnumerationsOfProperty("Length")
            except Exception:
                ok = False
            if not ok:
                screw.recompute()  # die Laengenliste passt Fasteners erst in execute() an Typ und Durchmesser an
            screw.Length = length
        lengths.append(length or "?")

        # Lagen (im Garnitur-System; Material bei z < 0)
        at = App.Placement(App.Vector(x, y, 0), App.Rotation())
        flip = App.Placement(App.Vector(0, 0, -cb), App.Rotation(App.Vector(1, 0, 0), 180))
        s_head = 0.0
        s_nut = 0.0
        for (role, _), it, h in zip(spec, bitems, heights):
            if role == "head":
                local = App.Placement(App.Vector(0, 0, s_head), App.Rotation())
                s_head += h
            elif role == "screw":
                local = App.Placement(App.Vector(0, 0, headSum), App.Rotation())
            else:
                local = App.Placement(
                    App.Vector(0, 0, -cb - s_nut), App.Rotation(App.Vector(1, 0, 0), 180)
                )
                s_nut += h
            pl = at * (flip * local if data.Reverse else local)
            if not it.Placement.isSame(pl, 1e-9):
                it.Placement = pl
    uniq = sorted(set(lengths), key=lambda l: float(l) if _isNumber(l) else 1e9)
    data.ScrewLength = "/".join(str(l) for l in uniq)

    # Bohrungen
    from . import FstHole

    FstHole.sync(part, hits if measure else None, msgs)
    data.CutDiameter = maxHoleDiameter(data)
    if measure and cutD > data.CutDiameter + 1e-6:
        _SHRUNK.add(part.Name)

    # in der Baugruppe am Bauteil halten
    _syncHoldJoint(part, data)

    from . import DofCore

    count = "{}×".format(nb)  # "Garnitur 4×M6x16", "Garnitur 1×M10x25"
    DofCore.autoLabel(part, tr("Garnitur {}{}x{}").format(count, diam, data.ScrewLength or "?"),
                      legacy=lambda l: l == part.Name or isAutoGarniturLabel(l))
    hold = doc.getObject(data.HoldJoint) if data.HoldJoint else None
    comp = componentOf(data)
    if hold is not None and comp is not None:
        AetLabel.setName(hold, "{} → {}".format(part.Label, comp.Label))
    for f in FstHole._features(data):  # Bezeichnung der Bohrungen nachfuehren
        AetLabel.setName(f, tr("Bohrung ({})").format(part.Label))
    data.Status = "; ".join(msgs) if msgs else tr("Klemmlänge {:.1f} mm, {} Teil(e)").format(
        clamp, len(data.ClampedParts)
    )
    pending = _BATCH.get(doc.Name)
    if pending is not None:
        pending[1].add(part.Name)  # Neuberechnung erst in endBatch()
        return data
    _finish(doc, [part])
    return data


def _finish(doc, parts):
    """Dokument neu berechnen, dann Kopien und Hilfsbindungen nachziehen."""
    doc.recompute()
    synced = False
    for part in parts:
        if followersOf(part):
            syncFollowersFor(part)  # Hilfsbindungen brauchen die fertige Form
            synced = True
    if synced:
        doc.recompute()
    # Bohrungen aendern die Elementnamen der Teile; Hilfsbindungen neu setzen
    try:
        from . import DofCore

        if DofCore.repairHelpers(doc):
            doc.recompute()
    except ImportError:
        pass


# ---------------------------------------------------------------------------
# Skript-Schnittstelle: viele Garnituren ohne Neuberechnung je Garnitur
# ---------------------------------------------------------------------------

# Dokumentname -> [Schachtelungstiefe, Namen der geaenderten Garnituren]
_BATCH = {}


def beginBatch(doc):
    """Fuer Skripte (z. B. Nodus): create() und rebuild() berechnen das Dokument
    nicht mehr selbst neu, bis endBatch(doc) es einmal fuer alle tut.

    Gemessen wird weiter an der aktuellen Form der Teile; Bohrungen anderer
    Garnituren derselben Stapelung stoeren nicht (die Pruefstrahlen laufen
    ausserhalb der Bohrung). Aufrufe duerfen geschachtelt werden.
    """
    entry = _BATCH.setdefault(doc.Name, [0, set(), set()])
    entry[0] += 1
    if entry[0] == 1:
        _startCandCache(doc)


def endBatch(doc):
    """Beendet beginBatch(doc). Beim aeussersten Aufruf: einmal neu berechnen,
    Kopien (Anordnen/Spiegeln) und Hilfsbindungen aller geaenderten Garnituren
    nachziehen. Ergebnis: Anzahl der nachgezogenen Garnituren."""
    entry = _BATCH.get(doc.Name)
    if entry is None:
        return 0
    entry[0] -= 1
    if entry[0] > 0:
        return 0
    del _BATCH[doc.Name]
    _endCandCache(doc)
    parts = [p for p in (doc.getObject(n) for n in sorted(entry[1])) if p is not None and isGarniturPart(p)]
    _finish(doc, parts)
    # kleiner gewordene Bohrungen sind jetzt angepasst: mit dem richtigen Pruefring nachmessen
    for p in (doc.getObject(n) for n in sorted(entry[2])):
        if p is not None and isGarniturPart(p):
            rebuild(p)
    return len(parts)


def inBatch(doc):
    return doc.Name in _BATCH


@contextlib.contextmanager
def batch(doc):
    """with FstGarnitur.batch(doc): ... -- beginBatch/endBatch als Block."""
    beginBatch(doc)
    try:
        yield
    finally:
        endBatch(doc)


def _isNumber(s):
    try:
        float(s)
        return True
    except (TypeError, ValueError):
        return False


def _pickLength(screw, need, msgs):
    """Kuerzeste Normlaenge >= need (sonst die laengste, mit Hinweis)."""
    _, sm = fasteners()
    lens = sm.GetAllLengths(screw.Type, screw.Diameter, False)
    nums = [(float(l), l) for l in lens if _isNumber(l)]
    ok = [l for v, l in nums if v >= need - 1e-6]
    if ok:
        return ok[0]
    if nums:
        msg = tr("Keine Normlänge ≥ {:.1f} mm, längste gewählt.").format(need)
        if msg not in msgs:
            msgs.append(msg)
        return nums[-1][1]
    return None


def _syncHoldJoint(part, data):
    comp = componentOf(data)
    asm = getAssembly(part)
    if comp is None or asm is None:
        return
    from . import DofCore

    doc = part.Document
    dj = doc.getObject(data.HoldJoint) if data.HoldJoint else None
    if dj is None:
        try:
            dj = DofCore.createDofJoint(asm, [comp, ["", ""]], [part, ["", ""]])
        except Exception as e:
            App.Console.PrintWarning(tr("Garnitur: Bindung nicht erstellt: {}\n").format(e))
            return
        AetLabel.setName(dj, "{} → {}".format(part.Label, comp.Label))
        _mark(dj, HOLD_MARK, part.Name)
        data.HoldJoint = dj.Name
        for a in DofCore.AXES:
            setattr(dj, DofCore.tProp(a), True)
            setattr(dj, DofCore.rProp(a), True)
    DofCore.captureCurrent(dj)
    DofCore.syncHelpers(dj)


# Markierungen (versteckte Eigenschaften) an Objekten, die zur Garnitur gehoeren
HOLD_MARK = "AetGarniturHold"      # DoF-Bindung Garnitur -> Bauteil (Wert: Name der Garnitur)
FOLLOW_HOST = "AetFollowHost"      # Folge-Garnitur: Name der Kopie, auf der sie sitzt
FOLLOW_PATTERN = "AetFollowPattern"  # Folge-Garnitur: Name des Musters
FOLLOW_JOINT = "AetFollowJoint"    # Folge-Garnitur: Name ihrer Bindung zur Kopie
FOLLOW_SOURCE = "AetFollowSource"  # Folge-Garnitur einer Kopie: Folge-Garnitur, von der sie kopiert ist


def _mark(obj, name, value):
    if name not in obj.PropertiesList:  # Links reichen fremde Eigenschaften durch
        obj.addProperty("App::PropertyString", name, "AET", "intern")
        obj.setEditorMode(name, 2)
    setattr(obj, name, value)


def isFollower(obj):
    return bool(getattr(obj, FOLLOW_HOST, ""))


def followerHostTarget(obj):
    """Name des Objekts, dessen Geometrie die Kopie unter einer Folge-Garnitur zeigt.

    Diese Kopie hat die Bohrung schon, weil sie die Geometrie des Originals
    (mit dessen Bohrung) zeigt bzw. spiegelt. Sonst None.
    """
    if not isFollower(obj):
        return None
    host = obj.Document.getObject(getattr(obj, FOLLOW_HOST))
    if host is None:
        return None
    return linkTarget(host)[0].Name


def instanceList(part):
    """[(Objekt, globale Lage)] der Garnitur und aller Links darauf
    (Anordnungs-Kopien der Garnitur, Folge-Garnituren auf Bauteil-Kopien)."""
    res = [(part, childFrame(parentFrameOf(part), part))]
    for o in part.InList:
        if isLink(o) and o.LinkedObject == part:
            res.append((o, childFrame(parentFrameOf(o), o)))
    return res


def instances(part):
    """Globale Lagen der Garnitur und aller Links darauf."""
    return [f for _, f in instanceList(part)]


def _holeAxes(part, toLocal=None, target=None):
    """Bohrungsachsen aller Exemplare und Schrauben: (Radius, [(Lage, x, y, Klemmlaenge)]).

    target: Name des gebohrten Teils (Lochspiel; Folge-Garnituren bohren ihre
    eigene Kopie nicht noch einmal). Gleiche Bohrungen kommen nur einmal vor.
    """
    data = dataOf(part)
    if data is None:
        return 0.0, []
    r = holeDiameterFor(data, target) / 2
    positions = boltPositions(data)
    clamps = list(getattr(data, "BoltClamps", []) or [])
    if len(clamps) != len(positions):
        clamps = [data.ClampLength.Value] * len(positions)
    if r < EPS:
        return r, []
    axes = []
    seen = []
    for obj, inst in instanceList(part):
        if target is not None and followerHostTarget(obj) == target:
            continue
        plc = inst if toLocal is None else toLocal * inst
        for (x, y), clamp in zip(positions, clamps):
            if clamp < EPS:
                continue
            axis0 = plc.multVec(App.Vector(x, y, 0))
            axisd = plc.Rotation.multVec(App.Vector(0, 0, 1))
            if any((axis0 - a).Length < 1e-3 and abs(abs(axisd.dot(d)) - 1) < 1e-6 for a, d in seen):
                continue  # doppelte Bohrung
            seen.append((axis0, axisd))
            axes.append((plc, x, y, clamp))
    return r, axes


def holeTool(part, toLocal=None, target=None):
    """Bohrungszylinder aller Exemplare und Schrauben (global oder mit toLocal umgerechnet)."""
    r, axes = _holeAxes(part, toLocal, target)
    solids = []
    for plc, x, y, clamp in axes:
        cyl = Part.makeCylinder(r, clamp + 0.2, App.Vector(x, y, -clamp - 0.1))
        cyl.Placement = plc * cyl.Placement
        solids.append(cyl)
    if not solids:
        return None
    return Part.makeCompound(solids) if len(solids) > 1 else solids[0]


def holeKey(part, toLocal=None, target=None):
    """Kurzbeschreibung der Bohrungen (Lage, Richtung, Radius, Tiefe), gerundet.

    Aendert sie sich, muss neu gebohrt werden (z. B. wenn der Solver Teile bewegt)."""
    def f(v, n=3):
        return "{:.{}f}".format(round(v, n) or 0.0, n)  # ohne "-0.000"

    r, axes = _holeAxes(part, toLocal, target)
    parts = ["r" + f(r, 4)]
    for plc, x, y, clamp in axes:
        p = plc.multVec(App.Vector(x, y, 0))
        d = plc.Rotation.multVec(App.Vector(0, 0, 1))
        parts.append(",".join([f(p.x), f(p.y), f(p.z), f(d.x, 5), f(d.y, 5), f(d.z, 5), f(clamp)]))
    return ";".join(parts)


def followersOf(part):
    return [o for o in part.InList if isLink(o) and o.LinkedObject == part and isFollower(o)]


def removeFollower(link):
    doc = link.Document
    jn = getattr(link, FOLLOW_JOINT, "")
    dj = doc.getObject(jn) if jn else None
    if dj is not None:
        from . import DofCore

        DofCore.deleteDofJoint(dj)
    doc.removeObject(link.Name)


def syncFollowersFor(part, helpers=True):
    """Muster, deren Original das Bauteil der Garnitur ist, ziehen die Garnitur mit."""
    data = dataOf(part)
    if data is None or not data.Component:
        return
    try:
        from . import DofPattern
    except ImportError:
        return
    # auch Muster auf Kopien, die schon eine Folge-Garnitur tragen (Spiegelung
    # einer Spiegelung); in Runden, weil jede Runde neue Folge-Garnituren anlegt
    doc = part.Document
    hosts = {data.Component}
    done = set()
    for _ in range(6):
        todo = [o for o in doc.Objects
                if DofPattern.isPatternObj(o) and o.Source is not None
                and o.Source.Name in hosts and o.Name not in done]
        if not todo:
            break
        for o in todo:
            DofPattern.syncFollowers(o, helpers)
            done.add(o.Name)
        hosts |= {getattr(f, FOLLOW_HOST, "") for f in followersOf(part)}


def remove(part):
    """Garnitur mit Bohrungen, Bindung und Folge-Garnituren loeschen."""
    from . import FstHole

    doc = part.Document
    data = dataOf(part)
    for f in followersOf(part):
        removeFollower(f)
    if data is not None:
        FstHole.removeAll(part)
        if data.HoldJoint:
            dj = doc.getObject(data.HoldJoint)
            if dj is not None:
                from . import DofCore

                DofCore.deleteDofJoint(dj)
    for o in list(part.Group):
        doc.removeObject(o.Name)
    doc.removeObject(part.Name)


def _orphanGarniturJoint(o):
    """DoF-Bindung einer geloeschten Garnitur ohne Markierung (aeltere Dateien):
    Bezeichnung "Garnitur … → …" und ein Bezug fehlt."""
    try:
        if not (hasattr(o, "Helpers") and hasattr(o, "Reference2") and hasattr(o, "Reference1")):
            return False
        if not o.Label.startswith("Garnitur") or "→" not in o.Label:
            return False
        return any(not r or r[0] is None for r in (o.Reference1, o.Reference2))
    except ReferenceError:
        return False


def cleanupOrphans(doc):
    """Reste geloeschter Garnituren entfernen (Bohrungen, Spiegel-Eintraege,
    Bindungen, Folge-Garnituren, Teile ohne Garnitur). Nicht im Recompute aufrufen.
    Ergebnis: Anzahl entfernter/korrigierter Objekte."""
    from . import FstHole

    n = 0
    names = {o.Name for o in doc.Objects}
    rebuildParts = set()

    def alive(o):
        try:
            return o is not None and o.Name in names and isGarniturPart(o)
        except ReferenceError:
            return False

    for o in list(doc.Objects):
        try:
            if o.Name not in names:
                continue
        except ReferenceError:  # schon mit einem anderen Objekt geloescht
            continue
        before = n
        if FstHole.isHole(o) and not alive(o.Garnitur):
            FstHole.removeFeature(o)
            n += 1
        elif FstHole.isBim(o) and any(not alive(doc.getObject(s)) for s in o.HoleSources):
            FstHole.dropDeadBimSources(o, alive)
            n += 1
        elif FstHole.isMirror(o) and any(not alive(s) for s in o.HoleSources):
            keep = [(s, p) for s, p in zip(o.HoleSources, list(o.HolePaths) + [""] * len(o.HoleSources)) if alive(s)]
            o.HoleSources = [s for s, _ in keep]
            o.HolePaths = [p for _, p in keep]
            o.touch()
            n += 1
        elif isData(o) and partOf(o) is None:
            for it in list(o.Items):
                if it is not None:
                    doc.removeObject(it.Name)
            if o.HoleTool is not None:
                doc.removeObject(o.HoleTool.Name)
            doc.removeObject(o.Name)
            n += 1
        elif isFollower(o) and not alive(getattr(o, "LinkedObject", None)):
            removeFollower(o)
            n += 1
        elif isFollower(o) and (
            doc.getObject(getattr(o, FOLLOW_HOST, "") or "-") is None
            or doc.getObject(getattr(o, FOLLOW_PATTERN, "") or "-") is None
            or (getattr(o, FOLLOW_SOURCE, "") and doc.getObject(getattr(o, FOLLOW_SOURCE)) is None)
        ):
            # Kopie oder Muster geloescht (z. B. Spiegelung im Baum entfernt):
            # Folge-Garnitur weg, Original neu aufbauen (Bohrungen der Kopie entfernen)
            rebuildParts.add(o.LinkedObject.Name)
            removeFollower(o)
            n += 1
        elif getattr(o, HOLD_MARK, "") and not alive(doc.getObject(getattr(o, HOLD_MARK))):
            from . import DofCore

            DofCore.deleteDofJoint(o)
            n += 1
        elif _orphanGarniturJoint(o):
            from . import DofCore

            DofCore.deleteDofJoint(o)
            n += 1
        if n != before:  # nur nach einer Aenderung neu einlesen (sonst quadratisch in der Anzahl der Objekte)
            names = {x.Name for x in doc.Objects}
    for pn in rebuildParts:
        p = doc.getObject(pn)
        if p is not None and isGarniturPart(p):
            try:
                rebuild(p, measure=True)
            except Exception as e:
                App.Console.PrintWarning(tr("Garnitur {}: {}\n").format(p.Label, e))
    return n


installMaterialObserver()
