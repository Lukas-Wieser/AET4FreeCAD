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

import json
import math
import os
import re

import FreeCAD as App
import Part

from . import AetLabel
from . import NcShape
from .AetI18n import tr, trf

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


class NotFlatError(NcError):
    """Kein ebenes Blech (gekantet, Profil, Kaufteil ...)."""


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
    pos = AetLabel.strip(baseObject(obj)) or AetLabel.strip(obj)
    return cleanText(raw, MAX_IDENT_LEN, False) or "PROJEKT", cleanText(pos, MAX_IDENT_LEN, False) or "POS1"


def fileStem(obj):
    """Dateiname ohne Endung: Positionsnummer (z. B. 1006), sonst Name des Bauteils."""
    return cleanText(positionOf(obj), MAX_IDENT_LEN, False) or identifiers(obj)[1]


def fileStems(objs):
    """Dateinamen ohne Endung, je Objekt einer; gleiche bekommen _2, _3 ..."""
    out, used = [], set()
    for obj in objs:
        stem = name = fileStem(obj)
        i = 2
        while name.lower() in used:
            name, i = "{}_{}".format(stem, i), i + 1
        used.add(name.lower())
        out.append(name)
    return out


def sameNames(objs):
    """Zeilen fuer Teile ohne Nummer, die sich nur einen Namen teilen: die Dateinamen je Name.
    Ob sie sich in der Geometrie unterscheiden, wird nicht geprueft (dafuer gibt es die Nummerierung)."""
    rows = {}
    for obj, name in zip(objs, fileStems(objs)):
        rows.setdefault(fileStem(obj).lower(), []).append((obj, name))
    return [", ".join(n + ".nc1" for _o, n in r) for r in rows.values()
            if len(r) > 1 and any(positionOf(o) is None for o, _n in r)]


def sharedNumbers(objs):
    """Zeilen "1001: A, B" fuer Nummern aus mehreren FreeCAD-Dateien. Getrennt nummerierte
    Dateien koennen dieselbe Nummer fuer verschiedene Teile vergeben haben."""
    docs = {}
    for obj in objs:
        h = _holder(obj)
        if h is not None and getattr(h, POS_PROP, ""):
            docs.setdefault(getattr(h, POS_PROP), {})[h.Document.Name] = h.Document.Label
    return ["{}: {}".format(pos, ", ".join(d.values())) for pos, d in docs.items() if len(d) > 1]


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
        raise NotFlatError(tr("Das Bauteil ist kein ebenes Blech (Stufe, Biegung, Fase oder Schräge). Bitte abwickeln oder ein ebenes Teil wählen."))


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
    bottom = []
    for f in local.Faces:
        if _isPlane(f) and abs(f.BoundBox.ZMax - bb.ZMin) < 1e-4:
            for w in f.Wires[1:]:
                if len(w.Edges) == 1 and _isCircle(w.Edges[0]) and w.Edges[0].isClosed():
                    c = w.Edges[0].Curve
                    h = (round(c.Center.x - bb.XMin, 2), round(c.Center.y - bb.YMin, 2), round(2 * c.Radius, 2))
                    if h not in seen and h not in blind:
                        blind.append(h)
                        bottom.append(h)
    return {
        "length": bb.XLength,
        "width": bb.YLength,
        "thickness": bb.ZLength,
        "ak": ak,
        "ik": ik,
        "holes": sorted(set(holes)),
        "blind": sorted(set(blind)),
        "blind_bottom": sorted(set(bottom)),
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


def nc1Text(obj, stem=None, qty=1, log=None, data=None, pos=None):
    """Inhalt der .nc1-Datei fuer obj (str). stem: Dateiname ohne Endung.
    data: schon berechnete plateData(obj); pos: Positionsnummer (sonst Name des Bauteils)."""
    data = data or plateData(obj)
    order, label = identifiers(obj)
    pos = cleanText(pos, MAX_IDENT_LEN, False) if pos else label
    g = grade(obj, log)
    name = AetLabel.strip(obj)
    infos = [name] if cleanText(name, MAX_IDENT_LEN, False) != pos else []
    lines = header(stem or label, data, g, density(obj, g), qty, order, order, "1", pos, infos)
    lines += _contour("AK", data["ak"])
    for pts in data["ik"]:
        lines += _contour("IK", pts)
    if data["holes"]:
        lines.append("BO")
        lines += ["  v{:10.2f} {:9.2f} {:9.2f} {:9.2f}".format(x, y, d, 0.0) for x, y, d in data["holes"]]
    lines.append("EN")
    eol = "\r\n" if USE_CRLF else "\n"
    return eol.join(lines) + eol, data, g


def writeNc1(obj, path, qty=1, log=None, data=None, pos=None):
    """Schreibt die Datei; Ergebnis: (data, Werkstoff)."""
    text, data, g = nc1Text(obj, os.path.splitext(os.path.basename(path))[0], qty, log, data, pos)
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


# ---------------------------------------------------------------------------
# Positionsnummern: gleiche Teile (gleiche Geometrie) = gleiche Nummer
# ---------------------------------------------------------------------------
# Die Nummer steht als Eigenschaft "AetPosition" am Bauteil (bei Links am Original),
# dazu in "AetPositionData" der Stand der Geometrie bei der Vergabe (JSON). So bleibt
# eine Nummer erhalten, solange das Teil unveraendert ist; neue Teile bekommen die Nummer
# eines gleichen, schon nummerierten Teils; sonst die naechste freie (hoechste + 1,
# frei gewordene Nummern werden nicht wieder vergeben).

POS_PROP = "AetPosition"
POS_DATA_PROP = "AetPositionData"
POS_GROUP = "AET"

DEFAULT_OPTIONS = {
    "size": True,  # Abmessungen (Laenge, Breite, Dicke)
    "contour": True,  # Aussen- und Innenkonturen
    "holes": True,  # Bohrungen und Sacklöcher
    "grade": True,  # Werkstoff
    "tol": 0.05,  # mm
    "prefix": "",  # Vorsatz, z. B. "P" -> P1, P2, ...
    "start": 1001,  # erste Nummer der Teile
    "asm_prefix": "B",  # Vorsatz der Baugruppen-Nummern (eigener Nummernkreis)
    "asm_start": 1,  # erste Baugruppen-Nummer
    "asm_parts": True,  # Teile in den Baugruppen mit nummerieren
    "reuse": False,  # True: frei gewordene Nummern wieder vergeben (kleinste freie ab start)
    # "renew": alles neu nummerieren; "compare": mit vorhandenen Nummern vergleichen und anpassen;
    # "keep": Nummern vorhandener Teile nie aendern, nur neue Teile nummerieren
    "mode": "compare",
    "label": True,  # Nummer ans Ende der Bezeichnung (Modellbaum) anfuegen
    # "selection": nur die ausgewaehlten Objekte nummerieren; "all": das ganze Modell
    "scope": "selection",
}


def options(opts=None):
    out = dict(DEFAULT_OPTIONS)
    out.update(opts or {})
    return out


OPTIONS_VERSION = 2  # 2: Teile beginnen bei 1001 statt 1


def loadOptions(saved):
    """Optionen aus den gespeicherten Einstellungen. Bis Version 1 war 1 die Vorgabe und
    wurde immer mitgespeichert: dann gilt die neue Vorgabe; andere Werte bleiben."""
    saved = dict(saved)
    if saved.pop("version", 1) < 2 and saved.get("start") == 1:
        del saved["start"]
    return options(saved)


def _contourKey(pts, flip, f):
    """Konturpunkte [(x, y, r)] unter f, ohne den doppelten Schlusspunkt. flip (Spiegelung)
    kehrt Umlaufsinn und Radien um."""
    out = []
    for x, y, r in pts[:-1]:
        x, y = f(x, y)
        out.append((x, y, -r if flip else r))
    return _reverse(out) if flip else out


def _sameContour(a, b, tol):
    n = len(a)
    if n != len(b):
        return False
    for s in range(n):
        if all(all(abs(u - v) <= tol for u, v in zip(a[(i + s) % n], b[i])) for i in range(n)):
            return True
    return False


def _sameSet(a, b, same):
    """Gleiche Elemente in beliebiger Reihenfolge (je Element einmal)."""
    if len(a) != len(b):
        return False
    rest = list(b)
    for x in a:
        for i, y in enumerate(rest):
            if same(x, y):
                del rest[i]
                break
        else:
            return False
    return True


def _ident(x, y):
    return x, y


def _isDisc(d, tol):
    """Aussenkontur ist ein voller Kreis."""
    c = (0.5 * d["length"], 0.5 * d["width"])
    r = 0.5 * d["length"]
    return abs(d["length"] - d["width"]) <= tol and all(
        abs(abs(pr) - r) <= tol and abs(math.hypot(x - c[0], y - c[1]) - r) <= tol for x, y, pr in d["ak"][:-1])


def _rigid(a0, b0, angle):
    """Drehung um angle, die den Punkt a0 auf b0 legt."""
    co, si = math.cos(angle), math.sin(angle)
    return lambda x, y: (b0[0] + co * (x - a0[0]) - si * (y - a0[1]), b0[1] + si * (x - a0[0]) + co * (y - a0[1]))


def _moves(d1, d2, tol):
    """Abbildungen, die die Aussenkontur von d1 auf die von d2 legen: Drehung in der Blechebene,
    auch nach dem Wenden des Blechs (flip = gespiegelte Ansicht). Unabhaengig davon, wie die
    Ansichten ausgerichtet wurden. Liefert (Funktion, flip)."""
    for flip in (False, True):
        turn = (lambda x, y: (-x, y)) if flip else _ident
        a, b = _contourKey(d1["ak"], flip, turn), _contourKey(d2["ak"], False, _ident)
        if _isDisc(d1, tol):
            # Kreisscheibe: Anfangspunkt des Kreises ist beliebig, Drehung aus den Ausschnitten
            c1 = turn(0.5 * d1["length"], 0.5 * d1["width"])
            c2 = (0.5 * d2["length"], 0.5 * d2["width"])
            feats = lambda d, t: [t(h[0], h[1]) for h in d["holes"] + d["blind"]] + [  # noqa: E731
                t(q[0], q[1]) for c in d["ik"] for q in c[:-1]]
            f1, f2 = feats(d1, turn), feats(d2, _ident)
            angles = [0.0]
            if f1:
                p = max(f1, key=lambda q: math.hypot(q[0] - c1[0], q[1] - c1[1]))
                rad = math.hypot(p[0] - c1[0], p[1] - c1[1])
                angles += [math.atan2(q[1] - c2[1], q[0] - c2[0]) - math.atan2(p[1] - c1[1], p[0] - c1[0])
                           for q in f2 if abs(math.hypot(q[0] - c2[0], q[1] - c2[1]) - rad) <= 2 * tol]
            for angle in angles:
                move = _rigid(c1, c2, angle)
                yield (lambda x, y, m=move, t=turn: m(*t(x, y))), flip
            continue
        n = len(a)
        if n != len(b) or n < 2:
            continue
        length = lambda pts, i: math.hypot(pts[(i + 1) % n][0] - pts[i][0], pts[(i + 1) % n][1] - pts[i][1])  # noqa: E731
        k = max(range(n), key=lambda i: length(a, i))  # laengste Kante als Bezug
        la = length(a, k)
        a0, a1 = a[k], a[(k + 1) % n]
        for j in range(n):
            if abs(length(b, j) - la) > 2 * tol or abs(a0[2] - b[j][2]) > tol:
                continue
            b0, b1 = b[j], b[(j + 1) % n]
            angle = math.atan2(b1[1] - b0[1], b1[0] - b0[0]) - math.atan2(a1[1] - a0[1], a1[0] - a0[0])
            move = _rigid(a0, b0, angle)
            if _sameContour([move(x, y) + (r,) for x, y, r in a], b, 2 * tol):
                yield (lambda x, y, m=move, t=turn: m(*t(x, y))), flip


def _blind(d, f, flip):
    """Sacklöcher als (x, y, Durchmesser, Seite); Wenden tauscht oben und unten."""
    bottom = [tuple(h) for h in d.get("blind_bottom", [])]
    return [tuple(f(h[0], h[1])) + (h[2], int((tuple(h) in bottom) != flip)) for h in d["blind"]]


def samePart(d1, g1, d2, g2, opts=None):
    """Gleiches Blech? Verglichen wird, was in opts gewaehlt ist (size, contour, holes, grade).
    Gleich ist, was sich durch Drehen (auch Wenden) zur Deckung bringen laesst."""
    o = options(opts)
    tol = o["tol"]
    if "points" in d1 or "points" in d2:  # gekantete Teile, Profile: ganzer Koerper
        return "points" in d1 and "points" in d2 and NcShape.congruent(d1, d2, tol, o["grade"])
    if o["grade"] and g1 != g2:
        return False
    dims = lambda d: sorted((d["length"], d["width"]))  # noqa: E731
    if o["size"] and abs(d1["thickness"] - d2["thickness"]) > tol:
        return False
    if o["size"] and not o["contour"] and any(abs(u - v) > tol for u, v in zip(dims(d1), dims(d2))):
        return False
    if not (o["contour"] or o["holes"]):
        return True
    if (o["contour"] and len(d1["ik"]) != len(d2["ik"])) or (
            o["holes"] and (len(d1["holes"]) != len(d2["holes"]) or len(d1["blind"]) != len(d2["blind"]))):
        return False
    close = lambda a, b: all(abs(u - v) <= 2 * tol for u, v in zip(a, b))  # noqa: E731
    if o["contour"]:
        moves = _moves(d1, d2, tol)
    else:  # nur Bohrungen: Ansichten wie ausgerichtet, gedreht oder gewendet
        L, W = d1["length"], d1["width"]
        moves = [(_ident, False), (lambda x, y: (L - x, W - y), False),
                 (lambda x, y: (L - x, y), True), (lambda x, y: (x, W - y), True)]
    for f, flip in moves:
        if o["contour"]:
            ik1 = [_contourKey(c, flip, f) for c in d1["ik"]]
            ik2 = [_contourKey(c, False, _ident) for c in d2["ik"]]
            if not _sameSet(ik1, ik2, lambda a, b: _sameContour(a, b, 2 * tol)):
                continue
        if o["holes"]:
            if not _sameSet([tuple(f(x, y)) + (d,) for x, y, d in d1["holes"]], d2["holes"], close):
                continue
            if not _sameSet(_blind(d1, f, flip), _blind(d2, _ident, False), close):
                continue
        return True
    return False


def target(obj):
    """Objekt, an dem die Positionsnummer steht: das Original hinter einem Link."""
    try:
        t = obj.getLinkedObject(True)
        return t if t is not None else obj
    except Exception:
        return obj


def isBlank(obj):
    """SheetMetal-Abwicklung (oder Link darauf). "baseObject" allein genuegt nicht: das
    haben auch die uebrigen SheetMetal-Objekte (Kantung usw.)."""
    t = target(obj)
    return "baseObject" in t.PropertiesList and (
        type(getattr(t, "Proxy", None)).__name__ == "SMUnfold" or "KFactorStandard" in t.PropertiesList)


def unfoldedPart(obj):
    """Gekantetes Teil hinter einer SheetMetal-Abwicklung bzw. Body eines
    PartDesign-Schritts, sonst obj selbst."""
    t = target(obj)
    if not isBlank(obj):
        if t.isDerivedFrom("PartDesign::Feature"):  # z. B. Bohrung, Tasche: der Body ist das Teil
            body = t.getParentGeoFeatureGroup()
            return body if body is not None and body.TypeId == "PartDesign::Body" else obj
        return obj  # z. B. Kantung ohne Body: ist selbst das Teil
    base = getattr(t, "baseObject", None)
    if isinstance(base, (list, tuple)) and base and base[0] is not None:
        f = base[0]
        if f.TypeId.startswith("SheetMetal") or f.isDerivedFrom("PartDesign::Feature"):
            body = f.getParentGeoFeatureGroup()
            return body if body is not None and body.TypeId == "PartDesign::Body" else f
        return f
    return obj


def isSheetMetal(obj):
    """Mit SheetMetal gekantetes Teil (auch gespiegelt)."""
    t = _mirrorSources(obj)[-1]
    for f in [t] + list(getattr(t, "Group", []) or []):
        if type(getattr(f, "Proxy", None)).__module__.startswith("SheetMetal"):
            return True
        if "BendType" in f.PropertiesList or "fillGaps" in f.PropertiesList:
            return True
    return False


def _mirrorSources(obj):
    """[Original hinter obj, dessen Spiegel-Quelle, deren Quelle, ...]."""
    out = [target(obj)]
    while True:
        t = out[-1]
        mirror = getattr(t, "AetMirror", None) or t  # Spiegelkoerper -> Spiegel-Objekt
        src = getattr(mirror, "Source", None) if "HoleSources" in mirror.PropertiesList else None
        if src is None or any(target(src) is x for x in out):
            return out
        out.append(target(src))


def bentSource(obj):
    """Original eines Kantblechs (auch hinter Links und Spiegelungen)."""
    return _mirrorSources(obj)[-1]


def blankOf(obj):
    """Abwicklung zu einem gekanteten Teil oder None. Gesucht wird am Teil selbst, dann am
    Original einer Spiegelung (der Zuschnitt ist derselbe, nur die Kantrichtung ist
    umgekehrt), dann an Teilen mit derselben Positionsnummer."""
    sources = _mirrorSources(obj)
    blanks = []
    docs = {d.Name: d for d in [obj.Document] + [s.Document for s in sources]}
    for doc in docs.values():
        for x in doc.Objects:
            if x.TypeId != "App::Link" and isBlank(x):
                shape = getattr(x, "Shape", None)
                if shape is not None and not shape.isNull() and shape.Solids:
                    blanks.append(x)
    for s in sources:
        for b in blanks:
            if target(unfoldedPart(b)) is s:
                return b
    pos = positionOf(obj)
    return next((b for b in blanks if pos and positionOf(b) == pos), None)


def describe(items):
    """Teile fuer Meldungen: [(obj, Anzahl)] -> ["Pos 4: Karabiner001 (4 Stk.)", ...].
    Gleiche Teile (Nummer, sonst Original auch hinter Spiegelungen) stehen in einer Zeile."""
    rows = {}
    for obj, qty in items:
        pos = positionOf(obj)
        t = _mirrorSources(obj)[-1]
        row = rows.setdefault(pos or (t.Document.Name, t.Name), [pos, AetLabel.strip(obj), 0])
        row[2] += qty
    out = []
    for pos, name, qty in rows.values():
        text = "Pos {}: {}".format(pos, name) if pos else name
        out.append(trf("{} ({} Stk.)", text, qty) if qty > 1 else text)
    return out


def exportJobs(objs):
    """Auswahl fuer den Export vorbereiten: (jobs, missing, errors).
    jobs: [(obj, Anzahl, plateData)]; gekantete Teile mit den Daten ihrer Abwicklung.
    missing: Kantbleche ohne Abwicklung; errors: [(obj, Anzahl, Ausnahme)].
    Ist ein Teil und seine Abwicklung ausgewaehlt, zaehlt nur das Teil."""
    objs = [o if isBlank(o) else unfoldedPart(o) for o in objs]
    parts = [o for o in objs if not isBlank(o)]
    keys = {id(target(o)) for o in parts}
    nums = {positionOf(o) for o in parts} - {None}
    objs = [o for o in objs if not isBlank(o)
            or not (id(target(unfoldedPart(o))) in keys or positionOf(o) in nums)]
    jobs, missing, errors = [], [], []
    for obj, qty in groupByPosition(groupSelection(objs)):
        try:
            try:
                data = plateData(obj)
            except NcError:
                blank = None if isBlank(obj) else blankOf(obj)
                if blank is None:
                    if isSheetMetal(obj) and not isBlank(obj):
                        missing.append((obj, qty))
                        continue
                    raise
                data = plateData(blank)
            jobs.append((obj, qty, data))
        except Exception as e:
            errors.append((obj, qty, e))
    return jobs, missing, errors


def _holder(obj):
    part = unfoldedPart(obj)
    for o in (part, target(part)):
        if POS_PROP in getattr(o, "PropertiesList", []):
            return o
    return None


def positionOf(obj):
    """Gespeicherte Positionsnummer (str) oder None."""
    h = _holder(obj)
    return (getattr(h, POS_PROP, "") or None) if h is not None else None


def storedData(obj):
    """(Nummer, data, Werkstoff, Optionen) aus dem Dokument oder None."""
    h = _holder(obj)
    if h is None or not getattr(h, POS_PROP, ""):
        return None
    try:
        j = json.loads(getattr(h, POS_DATA_PROP, "") or "")
        d = j["data"]
        if "points" in d:
            return getattr(h, POS_PROP), d, j["grade"], options(j.get("options"))
        d["ak"] = [tuple(p) for p in d["ak"]]
        d["ik"] = [[tuple(p) for p in c] for c in d["ik"]]
        d["holes"] = [tuple(p) for p in d["holes"]]
        d["blind"] = [tuple(p) for p in d["blind"]]
        d["blind_bottom"] = [tuple(p) for p in d.get("blind_bottom", [])]
        return getattr(h, POS_PROP), d, j["grade"], options(j.get("options"))
    except Exception:
        return None


def _store(obj, pos, data, g, opts):
    """Nummer und Geometriestand am Bauteil (bzw. Original) speichern."""
    h = _holder(obj) or target(unfoldedPart(obj))
    for name, doc in ((POS_PROP, tr("Positionsnummer (von der Nummerierung vergeben)")),
                      (POS_DATA_PROP, tr("Geometriestand bei der Vergabe (JSON)"))):
        if name not in h.PropertiesList:
            h.addProperty("App::PropertyString", name, POS_GROUP, doc)
    h.setPropertyStatus(POS_DATA_PROP, ["Hidden", "ReadOnly"])
    keys = ("points",) if "points" in data else (
        "length", "width", "thickness", "ak", "ik", "holes", "blind", "blind_bottom")
    keep = {k: data[k] for k in keys}
    setattr(h, POS_PROP, pos)
    setattr(h, POS_DATA_PROP, json.dumps({"data": keep, "grade": g, "options": opts}, separators=(",", ":")))


def _numberOf(pos):
    m = re.search(r"(\d+)$", pos or "")
    return int(m.group(1)) if m else 0


META_MAX = "AetPositionMax"


def _maxEver(doc, key=META_MAX):
    try:
        return int(doc.Meta.get(key, "0"))
    except Exception:
        return 0


def _setMaxEver(doc, n, key=META_MAX):
    if n > 0 and _maxEver(doc, key) != n:
        meta = dict(doc.Meta)
        meta[key] = str(n)
        doc.Meta = meta


class _Parts:
    """Was die Nummerierung ueber Teile wissen muss (Baugruppen: NcAssembly)."""

    prop = POS_PROP
    meta = META_MAX

    def __init__(self, say):
        self.say = say

    def target(self, obj):
        return target(obj)

    def data(self, obj):
        g = grade(obj, self.say)
        try:
            return plateData(obj), g
        except NcError:  # gekantet, Profil usw.: ganzen Koerper vergleichen
            shape = getattr(obj, "Shape", None)
            sig = None
            if shape is not None and not shape.isNull():
                sig = NcShape.signature([(s, g) for s in shape.Solids])
            if sig is None:
                raise
            return sig, g

    def stored(self, obj):
        st = storedData(obj)
        return None if st is None else (st[0], (st[1], st[2]), st[3])

    def position(self, obj):
        return positionOf(obj)

    def same(self, a, b, opts):
        return samePart(a[0], a[1], b[0], b[1], opts)

    def prefix(self, o):
        return o["prefix"]

    def store(self, obj, pos, data, o):
        _store(obj, pos, data[0], data[1], {k: o[k] for k in ("size", "contour", "holes", "grade", "tol")})


def numberParts(objs, opts=None, log=None, progress=None):
    """Positionsnummern an Teile vergeben und im Dokument speichern.
    objs: ausgewaehlte Teile (Links auf dasselbe Original zaehlen als ein Teil; eine
    Abwicklung zaehlt als ihr gekantetes Teil); siehe number()."""
    objs = [unfoldedPart(x) for x in objs]
    say = log or (lambda _m: None)
    return number(_Parts(say), objs, options(opts), say, progress)


def _labelPositions(doc, kind, names, show=True):
    """Nummer ans Ende der Bezeichnung: beim Original und bei allen Links darauf.
    names: {Name: Bezeichnung ohne die alte Nummer}; show=False nimmt angefuegte Nummern weg."""
    for x in doc.Objects:
        t = kind.target(x)
        if t is not x and x.TypeId not in ("App::Link", "App::LinkElement", "Assembly::AssemblyLink"):
            continue
        pos = getattr(t, kind.prop, "") if kind.prop in getattr(t, "PropertiesList", []) else ""
        if pos:
            label = AetLabel.withPos(names[x.Name], pos) if show else names[x.Name]
            AetLabel.setName(x, label)  # gleiche Namen sind moeglich


def number(kind, objs, o, say, progress=None):
    """Gemeinsamer Ablauf fuer Teile und Baugruppen.
    Modus (o["mode"]): "renew" vergibt alle Nummern der Auswahl neu (ab Startnummer);
    "keep" laesst Objekte mit Nummer unberuehrt und nummeriert nur die ohne Nummer, ohne sie
    mit alten zu vergleichen; "compare" (Vorgabe):
    - Unveraendert mit Nummer: Nummer bleibt.
    - Geaendert: Nummer eines gleichen, schon nummerierten, sonst eine neue.
    - Neu: Nummer eines gleichen, schon nummerierten, sonst eine neue
      (hoechste je vergebene + 1, mindestens Startnummer; im Dokument in Meta gemerkt).
    Mit o["reuse"] stattdessen die kleinste freie Nummer ab der Startnummer.
    Verglichen wird gegen alle nummerierten Objekte der Dokumente der Auswahl; nur die
    ausgewaehlten bekommen Nummern. "renew" verwirft die vorhandenen Nummern nur dann ganz,
    wenn das ganze Modell nummeriert wird (o["scope"] == "all"); sonst bleiben die Nummern
    der nicht ausgewaehlten belegt und gleiche Teile uebernehmen sie.
    Ergebnis: Liste von dict(obj, pos, status, error); status: unchanged, assigned (gleich wie ein
    nummeriertes), added (neu), renumbered (geaendert, neue Nummer), error."""
    # Auswahl nach Originalen zusammenfassen
    reps, seen = [], set()
    for ob in objs:
        t = kind.target(ob)
        key = (t.Document.Name, t.Name)
        if key not in seen:
            seen.add(key)
            reps.append(ob)
    docs = {ob.Document.Name: ob.Document for ob in reps}
    docs.update({kind.target(ob).Document.Name: kind.target(ob).Document for ob in reps})

    # vor der Vergabe: danach ist die alte Nummer nicht mehr bekannt
    names = {doc.Name: {x.Name: AetLabel.strip(x) for x in doc.Objects} for doc in docs.values()}

    result, todo = [], []
    for ob in reps:
        if progress:
            progress(ob.Label)  # darf zum Abbrechen eine Ausnahme ausloesen
        try:
            data = kind.data(ob)
        except NcError as e:
            result.append({"obj": ob, "pos": None, "status": "error", "error": str(e)})
            continue
        st = None if o["mode"] == "renew" else kind.stored(ob)
        if o["mode"] == "keep" and kind.position(ob):
            result.append({"obj": ob, "pos": kind.position(ob), "status": "unchanged", "error": None})
        elif st is not None and kind.same(data, st[1], st[2]):
            result.append({"obj": ob, "pos": st[0], "status": "unchanged", "error": None})
        else:
            todo.append((ob, data, "changed" if st is not None else "new"))

    # Vergleichsbestand: alle nummerierten Objekte, die nicht gerade neu bewertet werden
    pool, highest = [], o["start"] - 1
    fresh = o["mode"] == "renew" and o["scope"] == "all"  # ohne Altbestand
    if not fresh:  # hoechste je vergebene Nummer (auch von geloeschten)
        for doc in docs.values():
            highest = max(highest, _maxEver(doc, kind.meta))
    changedKeys = {(kind.target(ob).Document.Name, kind.target(ob).Name) for ob, _d, _s in todo}
    used = set()  # belegte Nummern (fuer reuse)
    for doc in ([] if fresh else docs.values()):
        for x in doc.Objects:
            if kind.prop not in getattr(x, "PropertiesList", []) or not getattr(x, kind.prop, ""):
                continue
            highest = max(highest, _numberOf(getattr(x, kind.prop)))
            changed = (doc.Name, x.Name) in changedKeys
            if not changed:
                used.add(_numberOf(getattr(x, kind.prop)))  # alte Nummer geaenderter ist frei
            if o["mode"] == "keep" or changed:
                continue  # keep: neue werden nicht mit alten verglichen
            st = kind.stored(x)
            if st is not None:
                pool.append((st[0], st[1]))
    for ob, data, was in todo:
        for pos, other in pool:
            if kind.same(data, other, o):
                status = "assigned"
                break
        else:
            if o["reuse"]:
                n = o["start"]
                while n in used:
                    n += 1
            else:
                n = highest + 1
            used.add(n)
            highest = max(highest, n)
            pos = "{}{}".format(kind.prefix(o), n)
            pool.append((pos, data))
            status = "added" if was == "new" else "renumbered"
        kind.store(ob, pos, data, o)
        say(trf("'{}': Position {}", ob.Label, pos))
        result.append({"obj": ob, "pos": pos, "status": status, "error": None})
    for doc in docs.values():
        _setMaxEver(doc, highest, kind.meta)
        _labelPositions(doc, kind, names[doc.Name], o["label"])
    return result


def groupByPosition(groups):
    """groupSelection-Ergebnis [(obj, Anzahl)]: Teile mit derselben gespeicherten Nummer
    zu einem Eintrag (Stueckzahl summiert). Teile ohne Nummer bleiben einzeln."""
    out, byPos = [], {}
    for obj, qty in groups:
        pos = positionOf(obj)
        if pos is None:
            out.append([obj, qty])
        elif pos in byPos:
            byPos[pos][1] += qty
        else:
            byPos[pos] = [obj, qty]
            out.append(byPos[pos])
    return [tuple(g) for g in out]
