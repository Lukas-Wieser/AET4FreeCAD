# SPDX-License-Identifier: MIT
"""Vereinfachte Darstellung der Garnitur-Teile.

Statt der Fasteners-Objekte (Fasen, Gewinde, Antrieb) einfache Koerper:

- Schraube: Schaft als Zylinder mit Nenndurchmesser, Kopf als Sechskant-
  Prisma (Sechskantkoepfe), Zylinder (runde Koepfe) oder Kegel (Senkkopf),
- Mutter: Sechskant-Prisma mit Bohrung,
- Scheibe: Zwoelfeck-Prisma mit Bohrung (Bohrungen wie beim Fasteners-Teil,
  damit Masse und Kosten in beiden Darstellungen etwa gleich sind).

Die Masse stammen aus dem Fasteners-Teil selbst: es wird je Typ und
Durchmesser einmal in einem versteckten Dokument erzeugt und vermessen
(Hoehe, Kopfhoehe, Kopf- und Aussenradius). So passen Stapelhoehen und
Schraubenlaengen genau zur detaillierten Darstellung, auch bei Typen mit
Bund oder ungewoehnlichem Kopf.
"""

import math

import FreeCAD as App
import Part

from AetI18n import tr

PROBE_DOC = "AetFastenerProbe"
WASHER_SIDES = 12

_DIMS = {}  # (Typ, Durchmesser) -> Masse (siehe _measure)


def isSimple(obj):
    return obj is not None and type(getattr(obj, "Proxy", None)).__name__ == "SimpleFastener"


# ---------------------------------------------------------------------------
# Masse aus dem Fasteners-Teil
# ---------------------------------------------------------------------------


def _probeDoc():
    if PROBE_DOC in App.listDocuments():
        return App.getDocument(PROBE_DOC)
    active = App.ActiveDocument
    try:
        doc = App.newDocument(PROBE_DOC, hidden=True, temp=True)
    except TypeError:
        doc = App.newDocument(PROBE_DOC)
    if active is not None:
        App.setActiveDocument(active.Name)
    return doc


def _radius(shape, z):
    """Groesster Abstand von der z-Achse im Schnitt bei Hoehe z (0 = kein Schnitt)."""
    try:
        wires = shape.slice(App.Vector(0, 0, 1), z)
    except Exception:
        return 0.0
    r = 0.0
    for w in wires:
        for e in w.Edges:
            for p in e.discretize(24):
                r = max(r, math.hypot(p.x, p.y))
    return r


def _isHex(shape, z):
    """Sechskant im Schnitt bei Hoehe z? Aeussere Kontur: kleinster/groesster Abstand zur Achse
    ist beim Sechskant cos 30 = 0,87 (Kreis: 1). Unabhaengig von der Sprache der Fasteners-Gruppen."""
    try:
        wires = shape.slice(App.Vector(0, 0, 1), z)
    except Exception:
        return False
    best = None
    for w in wires:
        pts = [p for e in w.Edges for p in e.discretize(24)]
        if not pts:
            continue
        rs = [math.hypot(p.x, p.y) for p in pts]
        if best is None or max(rs) > best[1]:
            best = (min(rs), max(rs))
    return best is not None and best[1] > 0 and 0.8 < best[0] / best[1] < 0.93


def _bore(shape, z, d):
    """Radius der Bohrung im Schnitt bei Hoehe z: kleinste geschlossene Kontur um die Achse
    (wie beim Fasteners-Teil, damit die Masse in beiden Darstellungen gleich ist); ohne
    erkennbare Bohrung d/2."""
    r = d / 2.0
    try:
        wires = shape.slice(App.Vector(0, 0, 1), z)
    except Exception:
        return r
    if len(wires) < 2:
        return r
    radii = []
    for w in wires:
        pts = [p for e in w.Edges for p in e.discretize(24)]
        if pts:
            radii.append(max(math.hypot(p.x, p.y) for p in pts))
    inner = min(radii) if radii else 0.0
    return inner if 0.5 * r < inner < 3 * r else r


def _nominal(diam):
    try:
        return float(str(diam).strip("()").lstrip("M").split("x")[0])
    except ValueError:
        return 0.0


def dims(ftype, diam, length=None):
    """Masse fuer Typ und Durchmesser (einmal je Sitzung vermessen).

    length: mit dieser Laenge vermessen (nur fuer Schrauben mit ungewoehnlicher
    Lage, deren Huelle von der Laenge abhaengt); sonst eine mittlere Laenge.
    """
    key = (ftype, diam, length)
    hit = _DIMS.get(key)
    if hit is not None:
        return hit
    import FstGarnitur as G

    fc, sm = G.fasteners()
    kind = sm.GetTypeName(ftype)
    d = _nominal(diam)
    shape, probeLen = None, None
    doc = _probeDoc()
    obj = doc.addObject("Part::FeaturePython", "Probe")
    try:
        fc.FSScrewObject(obj, ftype, None)
        if diam in obj.getEnumerationsOfProperty("Diameter"):
            obj.Diameter = diam
        obj.recompute()
        if "Length" in obj.PropertiesList:
            lens = [l for l in obj.getEnumerationsOfProperty("Length") or [] if G._isNumber(l)]
            if lens:
                if length is not None and str(length) in lens:
                    probeLen = str(length)
                else:
                    probeLen = min(lens, key=lambda l: abs(float(l) - max(3 * d, 10.0)))
                obj.Length = probeLen
                obj.recompute()
                probeLen = float(probeLen)
        if not obj.Shape.isNull():
            shape = obj.Shape.copy()
    except Exception as e:
        App.Console.PrintLog("Advanced Engineering Tools (vereinfacht) {} {}: {}\n".format(ftype, diam, e))
    finally:
        try:
            doc.removeObject(obj.Name)
        except Exception:
            pass
    res = _measure(kind, G._group(ftype) or "", shape, d, probeLen)
    _DIMS[key] = res
    return res


def _measure(kind, group, shape, d, length):
    if shape is None or shape.isNull():
        # ohne Fasteners-Form: grobe Vorgabe nach dem Nenndurchmesser
        if kind == "Screw":
            return {"kind": "screw", "d": d, "head": ("cyl", 0.85 * d, 0.65 * d)}
        if kind == "Washer":
            return {"kind": "washer", "r": d, "z0": 0.0, "z1": 0.2 * d, "hole": 0.55 * d}
        return {"kind": "nut", "r": 0.95 * d, "z0": 0.0, "z1": 0.8 * d, "hole": d / 2.0}
    try:
        bb = shape.optimalBoundingBox()
    except Exception:
        bb = shape.BoundBox
    rmax = max(abs(bb.XMin), abs(bb.XMax), abs(bb.YMin), abs(bb.YMax))
    if kind == "Screw":
        top = bb.ZMax
        res = {"kind": "screw", "d": d}
        if length is None or bb.ZMin > -0.8 * length or rmax < 0.3 * d:
            # ungewoehnliche Lage (z. B. Passschraube): Huelle des Fasteners-Teils
            res["envelope"] = (rmax, bb.ZMin, bb.ZMax)
            return res
        if top > 0.05:
            fr = (0.1, 0.3, 0.5, 0.7, 0.9)
            # Gruppe nur unuebersetzt verlaesslich ('Hex head', im deutschen GUI 'Außensechskant'):
            # Sechskant an der Form erkennen
            if group == "Hex head" or _isHex(shape, 0.7 * top) or _isHex(shape, 0.5 * top):
                zh = 0.7 * top if _isHex(shape, 0.7 * top) else 0.5 * top
                r = _radius(shape, zh) or max(_radius(shape, f * top) for f in fr)
                res["head"] = ("hex", r, top)
            else:
                res["head"] = ("cyl", max(_radius(shape, f * top) for f in fr) or rmax, top)
        else:
            r0 = _radius(shape, -0.02)
            if r0 > 0.575 * d:  # Senkkopf (90 Grad)
                res["head"] = ("cone", r0, r0 - d / 2.0)
            else:
                res["head"] = None  # Gewindestift
        return res
    zm = 0.5 * (bb.ZMin + bb.ZMax)
    if kind == "Washer":
        return {"kind": "washer", "r": rmax, "z0": bb.ZMin, "z1": bb.ZMax, "hole": _bore(shape, zm, d)}
    r = _radius(shape, zm) or rmax
    return {"kind": "nut", "r": r, "z0": bb.ZMin, "z1": bb.ZMax, "hole": _bore(shape, zm, d)}


# ---------------------------------------------------------------------------
# Koerper
# ---------------------------------------------------------------------------


def _prism(r, z0, z1, n, hole=0.0):
    """Regelmaessiges n-Eck (Ecken auf der x-Achse wie bei Fasteners) von z0 bis z1,
    mit runder Bohrung (Radius hole) in der Mitte."""
    pts = [App.Vector(r * math.cos(2 * math.pi * k / n), r * math.sin(2 * math.pi * k / n), z0) for k in range(n)]
    outer = Part.makePolygon(pts + [pts[0]])
    inner_r = r * math.cos(math.pi / n)  # Inkreis: die Bohrung muss innerhalb bleiben
    if 0.0 < hole < 0.95 * inner_r:
        inner = Part.Wire(Part.makeCircle(hole, App.Vector(0, 0, z0)))
        face = Part.makeFace([outer, inner], "Part::FaceMakerBullseye")
    else:
        face = Part.Face(outer)
    return face.extrude(App.Vector(0, 0, z1 - z0))


_SHAPES = {}


def makeShape(ftype, diam, length=None):
    """Vereinfachte Form; gleiche Teile (Typ, Durchmesser, Laenge) teilen sich eine fertige Form (Kopie)."""
    key = (ftype, diam, str(length) if length else "")
    sh = _SHAPES.get(key)
    if sh is None:
        sh = _makeShape(ftype, diam, length)
        if len(_SHAPES) > 2000:
            _SHAPES.clear()
        _SHAPES[key] = sh
    return sh.copy()


def _makeShape(ftype, diam, length=None):
    m = dims(ftype, diam)
    if m["kind"] == "washer":
        return _prism(m["r"], m["z0"], m["z1"], WASHER_SIDES, m.get("hole", 0.0))
    if m["kind"] == "nut":
        return _prism(m["r"], m["z0"], m["z1"], 6, m.get("hole", 0.0))
    if "envelope" in m:
        if length:
            m = dims(ftype, diam, str(length))  # Huelle haengt von der Laenge ab
        r, z0, z1 = m.get("envelope") or (m["d"] / 2.0, -float(length), 0.0)
        return Part.makeCylinder(r, z1 - z0, App.Vector(0, 0, z0))
    d = m["d"]
    try:
        L = float(length)
    except (TypeError, ValueError):
        L = 3 * d
    shank = Part.makeCylinder(d / 2.0, L, App.Vector(0, 0, -L))
    head = m.get("head")
    if head is None:
        return shank
    form, r, h = head
    if form == "hex":
        body = _prism(r, 0.0, h, 6)
    elif form == "cyl":
        body = Part.makeCylinder(r, h, App.Vector(0, 0, 0))
    else:  # Senkkopf: Kegel von d/2 (unten) bis r (oben, z = 0)
        body = Part.makeCone(d / 2.0, r, h, App.Vector(0, 0, -h))
    try:
        return shank.fuse(body).removeSplitter()
    except Exception:
        return Part.makeCompound([shank, body])


# ---------------------------------------------------------------------------
# Dokumentobjekt
# ---------------------------------------------------------------------------

KIND_LABELS = {"Screw": "Schraube", "Nut": "Mutter", "Washer": "Scheibe"}


class SimpleFastener:
    """Vereinfachtes Garnitur-Teil: Type, Diameter, Length wie beim Fasteners-Objekt."""

    def __init__(self, obj):
        obj.Proxy = self
        self.setProperties(obj)

    def setProperties(self, obj):
        def add(typ, name, doc):
            if name not in obj.PropertiesList:
                obj.addProperty(typ, name, tr("Verbindungsmittel"), doc)
                obj.setEditorMode(name, 1)

        add("App::PropertyString", "Type", tr("Fasteners-Typ"))
        add("App::PropertyString", "Diameter", tr("Nenndurchmesser"))
        add("App::PropertyString", "Length", tr("Länge"))
        if "AutoLabel" not in obj.PropertiesList:
            obj.addProperty("App::PropertyString", "AutoLabel", tr("Verbindungsmittel"), tr("Zuletzt gesetzte Bezeichnung"))
            obj.setEditorMode("AutoLabel", 2)

    def onDocumentRestored(self, obj):
        self.setProperties(obj)

    def execute(self, obj):
        if not obj.Type or not obj.Diameter:
            return
        obj.Shape = makeShape(obj.Type, obj.Diameter, obj.Length or None)
        # Bezeichnung wie bei Fasteners ("M8x30-Schraube"), solange nicht von Hand umbenannt
        import FstGarnitur as G

        _, sm = G.fasteners()
        kind = tr(KIND_LABELS.get(sm.GetTypeName(obj.Type), "Teil"))
        label = "{}x{}-{}".format(obj.Diameter, obj.Length, kind) if obj.Length else "{}-{}".format(obj.Diameter, kind)
        if obj.Label != label and (obj.Label == obj.AutoLabel or obj.Label.startswith(("Screw", "Nut", "Washer"))):
            obj.Label = label
        if obj.AutoLabel != label:
            obj.AutoLabel = label

    def dumps(self):
        return None

    def loads(self, state):
        return None


class ViewProviderSimpleFastener:
    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    def getIcon(self):
        import os

        return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons", "Garnitur.svg")

    def dumps(self):
        return None

    def loads(self, state):
        return None


def newItem(doc, part, ftype, diam=None):
    import FstGarnitur as G

    _, sm = G.fasteners()
    obj = doc.addObject("Part::FeaturePython", sm.GetTypeName(ftype))
    SimpleFastener(obj)
    obj.Type = ftype
    if diam:
        obj.Diameter = G.closestDiameter(ftype, diam) or diam
    if App.GuiUp:
        ViewProviderSimpleFastener(obj.ViewObject)
    part.addObject(obj)
    return obj
