# SPDX-License-Identifier: MIT
"""DSTV-NC-Export (.nc1) fuer ebene Bleche.

Aus dem Bauteil werden die groesste ebene Flaeche (Ansicht "v"), die
Aussenkontur (AK), Innenkonturen (IK) und runde Durchgangsbohrungen (BO)
gelesen. Die Lage des Blechs im Raum spielt keine Rolle: X liegt entlang der
laengeren Seite des kleinsten umschliessenden Rechtecks, Z ist die Dicke.

Kreisboegen stehen nach DSTV als Radius auf dem Anfangspunkt des Bogens
(positiv = mathematisch positiv, gegen den Uhrzeigersinn; hoechstens 180 Grad
je Bogen). Andere Kurven werden als Polygon geschrieben.

Ohne GUI nutzbar (Tests, Skripte): plateData(obj) und nc1Text(...).
"""

import math
import os
import re

import FreeCAD as App
import Part

from AetI18n import tr, trf

DEFAULT_GRADE = "S235JR"
DEFAULT_DENSITY = 7.85  # kg/dm3 (Stahl), wenn das Material keine Dichte hat
MAX_IDENT_LEN = 32
INCLUDE_ARC_RADIUS = True  # False: Boegen als Polygon (fuer Leser ohne Radien)
ARC_DEFLECTION = 0.05  # mm, Sehnenfehler beim Zerlegen von Kurven
USE_CRLF = False  # True: Windows-Zeilenenden (\r\n)
TOL = 1e-6

# Material ohne Angabe (FreeCAD-Vorgabe fuer neue Teile)
_DEFAULT_MATERIAL_UUID = "7f9fd73b-50c9-41d8-b7b2-575a030c1eeb"
_GRADE_RE = re.compile(r"(?<![A-Za-z0-9])(S\d{3}[A-Z0-9+]*|DC\d{2}[A-Z0-9+]*|AL[A-Z0-9+]*|1\.\d{4})(?![A-Za-z0-9])", re.IGNORECASE)


class NcError(Exception):
    """Bauteil laesst sich nicht als ebenes Blech ausgeben (Text fuer den Benutzer)."""


# ---------------------------------------------------------------------------
# Texte
# ---------------------------------------------------------------------------

_UMLAUTE = {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "AE", "Ö": "OE", "Ü": "UE", "ß": "ss"}


def cleanText(text, max_len=MAX_IDENT_LEN, allow_spaces=True):
    """ASCII-Text fuer DSTV (Umlaute umschreiben, Sonderzeichen -> '_')."""
    if text is None:
        return ""
    s = str(text).strip()
    if not s or s.lower() == "none":
        return ""
    for k, v in _UMLAUTE.items():
        s = s.replace(k, v)
    s = re.sub(r"[^A-Za-z0-9_ .-]" if allow_spaces else r"[^A-Za-z0-9_.-]", "_", s)
    s = re.sub(r"[_-]+", lambda m: m.group(0)[0], s)
    s = re.sub(r" {2,}", " ", s).strip(" _-")
    if max_len and len(s) > max_len:
        s = s[:max_len].rstrip(" _-")
    return s


def cleanProfile(text, max_len=24):
    """Profilname; '*' bleibt erhalten (z. B. BL12*200)."""
    if text is None:
        return ""
    s = re.sub(r"[^A-Za-z0-9_.*+-]", "_", str(text).strip())
    return re.sub(r"_+", "_", s).strip("_")[:max_len]


# ---------------------------------------------------------------------------
# Bauteil-Angaben
# ---------------------------------------------------------------------------


def baseObject(obj):
    """Eigentliches Bauteil hinter Links und SheetMetal-Abwicklungen."""
    base = getattr(obj, "baseObject", None)
    if isinstance(base, (list, tuple)) and base and base[0] is not None:
        return base[0]
    linked = getattr(obj, "LinkedObject", None)
    if linked is not None and linked is not obj:
        return linked
    return obj


def _related(obj):
    out = []
    for o in [obj, getattr(obj, "LinkedObject", None), baseObject(obj)] + list(getattr(obj, "InList", []) or []):
        if o is not None and all(o is not x for x in out):
            out.append(o)
    return out


def _realMaterial(o):
    mat = getattr(o, "ShapeMaterial", None)
    if mat is None or getattr(mat, "UUID", "") == _DEFAULT_MATERIAL_UUID:
        return None
    return mat


def grade(obj, log=None):
    """Werkstoff: Eigenschaft (Werkstoff, SteelGrade, ...), sonst gesetztes Material,
    sonst Werkstoff-Kuerzel im Namen (z. B. 'Lasche S355'), sonst S235JR."""
    say = log or (lambda _m: None)
    names = ("Werkstoff", "SteelGrade", "Grade", "MaterialGrade", "Werkstoffnummer")
    for o in _related(obj):
        for n in names:
            v = getattr(o, n, None)
            if isinstance(v, str) and cleanText(v, 20, False):
                say(trf("Werkstoff aus {}.{}: {}", o.Label, n, v))
                return cleanText(v, 20, False)
    for o in _related(obj):
        mat = _realMaterial(o)
        if mat is not None and cleanText(mat.Name, 20, False):
            say(trf("Werkstoff aus dem Material von {}: {}", o.Label, mat.Name))
            return cleanText(mat.Name, 20, False)
    for o in (obj, baseObject(obj)):
        m = _GRADE_RE.search(getattr(o, "Label", "") or "")
        if m:
            say(trf("Werkstoff aus dem Namen '{}': {}", o.Label, m.group(1).upper()))
            return cleanText(m.group(1).upper(), 20, False)
    say(trf("Kein Werkstoff an '{}' gefunden, {} angenommen", obj.Label, DEFAULT_GRADE))
    return DEFAULT_GRADE


def density(obj, grade_name=""):
    """Dichte [kg/dm3] aus dem Material, sonst nach Werkstoff (Aluminium 2,70, Stahl 7,85)."""
    for o in _related(obj):
        mat = _realMaterial(o)
        try:
            if mat is not None and mat.hasPhysicalProperty("Density"):
                return App.Units.Quantity(mat.getPhysicalValue("Density")).getValueAs("kg/dm^3").Value
        except Exception:
            pass
    return 2.70 if (grade_name or "").upper().startswith("AL") else DEFAULT_DENSITY


def identifiers(obj):
    """(Auftrag/Zeichnung, Position) aus Dateiname des Dokuments und Name des Bauteils."""
    doc = obj.Document
    raw = os.path.splitext(os.path.basename(doc.FileName))[0] if doc.FileName else doc.Label
    pos = baseObject(obj).Label or obj.Label
    return cleanText(raw, MAX_IDENT_LEN, False) or "PROJEKT", cleanText(pos, MAX_IDENT_LEN, False) or "POS1"


# ---------------------------------------------------------------------------
# Geometrie
# ---------------------------------------------------------------------------


def _isPlane(face):
    return isinstance(face.Surface, Part.Plane)


def _normal(face):
    u0, u1, v0, v1 = face.ParameterRange
    n = face.normalAt(0.5 * (u0 + u1), 0.5 * (v0 + v1))
    n.normalize()
    return n


def _frame(shape, rot=None):
    """Placement des Blechs: Z = Normale der groessten ebenen Flaeche (nach aussen),
    X = laengere Seite des kleinsten umschliessenden Rechtecks dieser Flaeche.
    rot: Drehung des Bauteils; Ober-/Unterseite und Richtungen werden moeglichst
    so gewaehlt, dass sie zu seinen eigenen Achsen passen (Datei wie modelliert)."""
    rot = rot or App.Rotation()
    ax, ay, az = (rot.multVec(App.Vector(*v)) for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1)))
    planes = [f for f in shape.Faces if _isPlane(f)]
    if not planes:
        raise NcError(tr("Keine ebene Fläche gefunden."))
    amax = max(f.Area for f in planes)
    # Ober- und Unterseite sind fast gleich gross (Bohrungen nur auf einer Seite)
    big = [f for f in planes if f.Area > 0.5 * amax]
    n0 = _normal(max(big, key=lambda f: f.Area))
    big = [f for f in big if abs(abs(_normal(f).dot(n0)) - 1) < 1e-4]
    face = max(big, key=lambda f: (_normal(f).dot(az) > 1e-6, f.Area))
    n = _normal(face)
    origin = face.CenterOfMass
    # Kandidaten fuer X: Richtungen der geraden Kanten der Aussenkontur (kleinstes Rechteck)
    dirs = []
    for e in face.OuterWire.Edges:
        if isinstance(e.Curve, Part.Line) and e.Length > TOL:
            d = e.Vertexes[-1].Point - e.Vertexes[0].Point
            d = d - n * d.dot(n)
            if d.Length > TOL:
                d.normalize()
                dirs.append(d)
    if not dirs:
        ref = App.Vector(1, 0, 0) if abs(n.x) < 0.9 else App.Vector(0, 1, 0)
        d = ref - n * ref.dot(n)
        d.normalize()
        dirs = [d]
    best = None
    pts = face.OuterWire.discretize(Deflection=0.5)
    for d in dirs:
        y = n.cross(d)
        xs = [(p - origin).dot(d) for p in pts]
        ys = [(p - origin).dot(y) for p in pts]
        lx, ly = max(xs) - min(xs), max(ys) - min(ys)
        area = lx * ly
        if ly > lx + 1e-6:
            d, lx, ly = y, ly, lx  # X entlang der laengeren Seite
        # gleich grosse Rechtecke: das zu den Achsen des Bauteils passende
        align = max(abs(d.dot(ax)), abs(d.dot(ay)))
        if best is None or area < best[0] - 1e-6 or (abs(area - best[0]) <= 1e-6 and align > best[2] + 1e-6):
            best = (area, d, align)
    x = best[1]
    # Richtung wie die Achse des Bauteils, zu der X am besten passt
    ref = ax if abs(x.dot(ax)) >= abs(x.dot(ay)) else ay
    if x.dot(ref) < 0:
        x = -x
    y = n.cross(x)
    m = App.Matrix(x.x, y.x, n.x, origin.x, x.y, y.y, n.y, origin.y, x.z, y.z, n.z, origin.z, 0, 0, 0, 1)
    return App.Placement(m), face


def _checkFlat(local):
    """Nur ebene Bleche: Flaechen senkrecht zur Blechebene oder ganz oben/unten
    (keine Stufen, Biegungen, Fasen oder Schraegen)."""
    bb = local.BoundBox
    for f in local.Faces:
        s = f.Surface
        if isinstance(s, Part.Plane):
            nz = abs(_normal(f).z)
            if nz < 1e-4:
                continue
            if nz > 1 - 1e-4 and (abs(f.BoundBox.ZMin - bb.ZMax) < 1e-4 or abs(f.BoundBox.ZMax - bb.ZMin) < 1e-4):
                continue
            w = f.OuterWire
            if nz > 1 - 1e-4 and len(w.Edges) == 1 and _isCircle(w.Edges[0]):
                continue  # Grund eines Sacklochs (wird gemeldet, nicht ausgegeben)
        elif isinstance(s, Part.Cylinder) and abs(abs(s.Axis.z) - 1) < 1e-4:
            continue
        raise NcError(tr("Das Bauteil ist kein ebenes Blech (Stufe, Biegung, Fase oder Schräge). Bitte abwickeln oder ein ebenes Teil wählen."))


def _isCircle(edge):
    return isinstance(edge.Curve, Part.Circle)


def _wirePoints(wire, ccw):
    """Konturpunkte [(x, y, r)] in Durchlaufrichtung ccw (True = gegen den Uhrzeigersinn).
    r != 0: Kreisbogen von diesem Punkt zum naechsten (Vorzeichen = Drehsinn)."""
    edges = wire.OrderedEdges
    # Folge von (Start, Ende, Kante) in Durchlaufrichtung
    chain = []
    if len(edges) == 1:
        e = edges[0]
        chain.append((e.Vertexes[0].Point, e.Vertexes[-1].Point, e, False))
    else:
        start = edges[0].Vertexes[0].Point
        if any((start - v.Point).Length < 1e-4 for v in edges[1].Vertexes):
            start = edges[0].Vertexes[-1].Point
        p = start
        for e in edges:
            a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
            rev = (a - p).Length > (b - p).Length
            if rev:
                a, b = b, a
            chain.append((a, b, e, rev))
            p = b
    pts = []
    for a, b, e, rev in chain:
        f0, f1 = e.FirstParameter, e.LastParameter
        # laeuft die Kante gegen ihre Parameterrichtung? (an den Endpunkten pruefen)
        back = (e.valueAt(f0) - a).Length > (e.valueAt(f1) - a).Length
        if _isCircle(e) and INCLUDE_ARC_RADIUS:
            r = e.Curve.Radius
            n = max(1, int(math.ceil((f1 - f0) / math.pi - 1e-9)))  # hoechstens 180 Grad je Bogen
            params = [f0 + (f1 - f0) * i / n for i in range(n + 1)]
            if back:
                params.reverse()
            for i in range(n):
                p0 = e.valueAt(params[i])
                pm = e.valueAt(0.5 * (params[i] + params[i + 1]))
                p1 = e.valueAt(params[i + 1])
                turn = (pm - p0).cross(p1 - pm).z  # > 0: gegen den Uhrzeigersinn
                pts.append((p0.x, p0.y, r if turn > 0 else -r))
        elif isinstance(e.Curve, Part.Line):
            pts.append((a.x, a.y, 0.0))
        else:
            ds = e.discretize(Deflection=ARC_DEFLECTION)
            if (ds[0] - a).Length > (ds[-1] - a).Length:
                ds.reverse()
            pts.extend((p.x, p.y, 0.0) for p in ds[:-1])
    if (_area(pts) > 0) != ccw:
        pts = _reverse(pts)
    if pts:
        pts.append((pts[0][0], pts[0][1], 0.0))  # geschlossen: Startpunkt am Ende
    return pts


def _area(pts):
    a = 0.0
    for i, (x0, y0, _r) in enumerate(pts):
        x1, y1, _ = pts[(i + 1) % len(pts)]
        a += x0 * y1 - x1 * y0
    return 0.5 * a


def _reverse(pts):
    """Durchlaufrichtung umkehren: Radien wandern auf den neuen Anfangspunkt, Vorzeichen kehrt."""
    n = len(pts)
    out = []
    for i in range(n):
        j = (n - i) % n  # Punkt j, rueckwaerts
        prev = pts[j - 1]  # Bogen prev -> j wird zu j -> prev
        out.append((pts[j][0], pts[j][1], -prev[2]))
    return out


def plateData(obj):
    """Geometrie und Angaben eines ebenen Blechs fuer den DSTV-Export (dict)."""
    shape = getattr(obj, "Shape", None)
    if shape is None or shape.isNull() or not shape.Solids:
        raise NcError(trf("'{}' hat keinen Volumenkörper.", obj.Label))
    shape = shape.copy()
    pl, _face = _frame(shape, obj.getGlobalPlacement().Rotation if hasattr(obj, "getGlobalPlacement") else None)
    local = shape.transformed(pl.inverse().toMatrix())
    _checkFlat(local)
    bb = local.BoundBox
    # Ansicht "v": die Flaeche oben (z = ZMax), Koordinaten ab der Ecke links unten
    tops = [f for f in local.Faces if _isPlane(f) and abs(f.BoundBox.ZMin - bb.ZMax) < 1e-4]
    face = max(tops, key=lambda f: f.Area)
    move = App.Matrix()
    move.move(App.Vector(-bb.XMin, -bb.YMin, -bb.ZMax))
    face = face.transformed(move)
    outer = face.OuterWire
    ak = _wirePoints(outer, ccw=True)
    ik, holes, blind = [], [], []
    seen = []
    for w in face.Wires:
        if w.isSame(outer):
            continue
        if len(w.Edges) == 1 and _isCircle(w.Edges[0]) and w.Edges[0].isClosed():
            c = w.Edges[0].Curve
            hole = (round(c.Center.x, 2), round(c.Center.y, 2), round(2 * c.Radius, 2))
            seen.append(hole)
            if _throughHole(local, c, move, bb.ZLength):
                holes.append(hole)
            else:
                blind.append(hole)  # Sackloch: nicht ausgeben (wuerde durchgebohrt)
            continue
        ik.append(_wirePoints(w, ccw=False))
    # Sacklöcher von unten: Kreise der Unterseite, die oben fehlen
    for f in local.Faces:
        if _isPlane(f) and abs(f.BoundBox.ZMax - bb.ZMin) < 1e-4:
            for w in f.Wires[1:]:
                if len(w.Edges) == 1 and _isCircle(w.Edges[0]) and w.Edges[0].isClosed():
                    c = w.Edges[0].Curve
                    h = (round(c.Center.x - bb.XMin, 2), round(c.Center.y - bb.YMin, 2), round(2 * c.Radius, 2))
                    if h not in seen and h not in blind:
                        blind.append(h)
    return {
        "length": bb.XLength,
        "width": bb.YLength,
        "thickness": bb.ZLength,
        "ak": ak,
        "ik": ik,
        "holes": sorted(set(holes)),
        "blind": sorted(set(blind)),
        "volume": shape.Volume,
    }


def _throughHole(local, circle, move, thick):
    """Bohrung geht durch die ganze Dicke (sonst als Innenkontur ausgeben)."""
    c = move.inverse().multVec(circle.Center)
    try:
        return not any(local.isInside(App.Vector(c.x, c.y, c.z - f * thick), 1e-6, True) for f in (0.1, 0.5, 0.9))
    except Exception:
        return True


# ---------------------------------------------------------------------------
# Datei
# ---------------------------------------------------------------------------


def _pointLine(x, y, r=0.0):
    x, y, r = round(x, 2) + 0.0, round(y, 2) + 0.0, round(r, 2) + 0.0  # kein "-0.00"
    if r:
        return "  v{:10.2f} {:9.2f} {:9.2f}".format(x, y, r)
    return "  v{:10.2f} {:9.2f}".format(x, y)


def _contour(tag, pts):
    if not pts:
        return []
    return [tag] + [_pointLine(x, y, r) for x, y, r in pts]


def header(stem, data, grade_name, dens, qty=1, order="1", drawing="1", phase="1", pos="", infos=None):
    """ST-Block wie im Tekla-Format fuer Bleche (Profilkennung B)."""
    l, w, t = data["length"], data["width"], data["thickness"]
    weight_m = t * w * dens / 1000.0  # mm2 * kg/dm3 / 1000 = kg/m
    surface_m = 2.0 * (w + t) / 1000.0  # m2/m
    lines = [
        "ST",
        "** {}.nc1".format(cleanText(stem, 40, False) or "BLECH"),
        "  " + (cleanText(order, 20, False) or "1"),
        "  " + (cleanText(drawing, 20, False) or "1"),
        "  " + (cleanText(phase, 20, False) or "1"),
        "  " + (cleanText(pos, 20, False) or "POS1"),
        "  " + (cleanText(grade_name, 20, False) or DEFAULT_GRADE),
        "  {}".format(max(1, int(qty))),
        "  " + (cleanProfile("BL{}*{}".format(_num(t), _num(w))) or "B"),
        "  B",
    ]
    lines += ["{:10.2f}".format(v) for v in (l, w, t, t, t, 0.0)]
    lines += ["{:10.3f}".format(v) for v in (weight_m, surface_m, 0.0, 0.0, 0.0, 0.0)]
    texts = [cleanText(s) for s in (infos or [])]
    texts = [s for s in texts if s][:4]
    lines += ["  " + s for s in texts + [""] * (4 - len(texts))]
    return lines


def _num(v):
    """Masszahl ohne unnoetige Nachkommastellen (12, 12.5)."""
    return ("{:.1f}".format(v)).rstrip("0").rstrip(".")


def nc1Text(obj, stem=None, qty=1, log=None):
    """Inhalt der .nc1-Datei fuer obj (str). stem: Dateiname ohne Endung."""
    data = plateData(obj)
    order, pos = identifiers(obj)
    g = grade(obj, log)
    infos = [obj.Label] if cleanText(obj.Label, MAX_IDENT_LEN, False) != pos else []
    lines = header(stem or pos, data, g, density(obj, g), qty, order, order, "1", pos, infos)
    lines += _contour("AK", data["ak"])
    for pts in data["ik"]:
        lines += _contour("IK", pts)
    if data["holes"]:
        lines.append("BO")
        lines += ["  v{:10.2f} {:9.2f} {:9.2f} {:9.2f}".format(x, y, d, 0.0) for x, y, d in data["holes"]]
    lines.append("EN")
    eol = "\r\n" if USE_CRLF else "\n"
    return eol.join(lines) + eol, data, g


def writeNc1(obj, path, qty=1, log=None):
    """Schreibt die Datei; Ergebnis: (data, Werkstoff)."""
    text, data, g = nc1Text(obj, os.path.splitext(os.path.basename(path))[0], qty, log)
    with open(path, "w", encoding="ascii", errors="replace", newline="") as f:
        f.write(text)
    return data, g


def groupSelection(objs):
    """Gleiche Bauteile (Links auf dasselbe Original) zusammenfassen: [(obj, Anzahl)].
    Eine Abwicklung zaehlt nicht als gleiches Teil wie ihr gebogenes Original."""
    groups = {}
    order = []
    for o in objs:
        # Name allein ist nur im Dokument eindeutig: gleiche Namen aus verschiedenen
        # Dokumenten sind verschiedene Teile.
        try:
            t = o.getLinkedObject(True)
            key = (t.Document.Name, t.Name)
        except Exception:
            key = (getattr(getattr(o, "Document", None), "Name", ""), o.Name)
        if key not in groups:
            groups[key] = [o, 0]
            order.append(key)
        groups[key][1] += 1
    return [tuple(groups[k]) for k in order]
