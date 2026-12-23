# SPDX-License-Identifier: MIT
"""Was auf eine Zeichnung gehoert: Ansichten, Masse und Beschriftungen eines Bauteils.

Alles kommt aus der 3D-Geometrie, nicht aus den projizierten Kanten. describe() liefert
je Bauteil ein Drawing mit Ansichten (View). Masse und Beschriftungen stehen darin in
Ansichtskoordinaten [mm am Bauteil], Ursprung ist die Mitte der Ansicht; das Blatt teilt
erst DrwLayout ein.

Bauteilarten: plate (ebenes Blech), bent (Kantteil), profile (Traeger, Rohr, Stab), other.
Baugruppen und Schweissteile: DrwAssembly."""

import math

import FreeCAD as App
import Part

from . import AetLabel
from . import DrwProfile as P
from . import NcExport as N
from .AetI18n import tr
from .DrwRules import bendText, fill, num

EPS = 1e-4
VIEW_DIRS = {"front": (0, 0, 1), "back": (0, 0, -1), "top": (0, 1, 0), "bottom": (0, -1, 0),
             "right": (1, 0, 0), "left": (-1, 0, 0)}


class Chain:
    """Masskette. points: Ansichtspunkte, von denen gemessen wird, in Reihenfolge."""

    def __init__(self, side, points, total=False, texts=None):
        self.side = side  # bottom, top (waagrechte Masse), left, right (senkrechte)
        self.points = points
        self.total = total  # Gesamtmass: ganz aussen
        self.texts = texts


class Aligned:
    """Mass parallel zur Strecke a-b (z. B. schraeger Schenkel); out: Richtung nach aussen."""

    def __init__(self, a, b, out):
        self.a, self.b, self.out = a, b, out


class Label:
    """Beschriftung mit Pfeil. kind: dia (Bohrung), rad (Radius), text, pos (Position), weld."""

    def __init__(self, kind, at, text, r=0.0, data=None, spots=None):
        self.kind, self.at, self.text, self.r, self.data = kind, at, text, r, data
        self.spots = spots or [(at, data)]  # gleichwertige Stellen (at, data), die Aufteilung waehlt eine

    def on(self, spot):
        """Dieselbe Beschriftung an einer anderen Stelle."""
        return Label(self.kind, spot[0], self.text, self.r, spot[1])


class View:
    def __init__(self, key, source, direction, xdir, points):
        self.key = key
        self.source = source  # [Objekte]
        self.direction = direction
        self.xdir = xdir
        self.ydir = direction.cross(xdir)
        xs = [p.dot(xdir) for p in points]
        ys = [p.dot(self.ydir) for p in points]
        self.cx, self.cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        self.w, self.h = max(xs) - min(xs), max(ys) - min(ys)
        self.chains, self.aligned, self.labels = [], [], []
        self.lines = []  # (p, q) Mittellinien, auf dem Blatt an beiden Enden etwas verlaengert
        self.bends = []  # (p, q, Text) Biegelinien
        self.contour = []  # Strecken der Kontur, darauf soll kein Text stehen
        self.openings = []  # (x, y, halbe Breite, halbe Hoehe), dort soll kein Text stehen
        self.caption = ""
        self.hidden = False
        self.faces = 100  # ungefaehre Zahl der Flaechen (Rechenzeit)
        self.many = False  # viele Teile: gleich mit gekippter Blickrichtung rechnen

    def to2d(self, p):
        return p.dot(self.xdir) - self.cx, p.dot(self.ydir) - self.cy

    def overall(self, x="bottom", y="left"):
        """Gesamtmasse der Ansicht."""
        w, h = self.w / 2, self.h / 2
        if x:
            s = -1 if x == "bottom" else 1
            self.chains.append(Chain(x, [(-w, s * h), (w, s * h)], total=True))
        if y:
            s = -1 if y == "left" else 1
            self.chains.append(Chain(y, [(s * w, -h), (s * w, h)], total=True))


class Drawing:
    def __init__(self, obj, kind, qty=1):
        self.obj, self.kind, self.qty = obj, kind, qty
        self.views = []
        self.name = AetLabel.strip(obj)
        self.pos = ""
        self.grade = ""
        self.weight = None  # kg je Stueck
        self.designation = ""  # BL 10x200x300, HEA 200-1500
        self.notes = []  # Zeilen neben dem Schriftfeld
        self.table = None  # Lochtabelle: [Kopfzeile, Zeilen ...]
        self.bom = None  # Stueckliste: [Kopfzeile, Zeilen ...]
        self.warnings = []
        self.header = ""  # Bezeichnung am Teil
        self.table_title = ""
        self.file = ""  # Dateiname ohne Endung

    def view(self, key):
        return next((v for v in self.views if v.key == key), None)


# ---------- Geometrie ----------

def globalShape(obj):
    """Koerper in Weltkoordinaten, so wie TechDraw ihn als Quelle sieht."""
    shape = Part.getShape(obj)
    placement = obj.getGlobalPlacement() if hasattr(obj, "getGlobalPlacement") else None
    if placement is not None and not placement.isSame(obj.Placement, 1e-9):
        shape = shape.copy(False)
        shape.Placement = placement * obj.Placement.inverse() * shape.Placement
    return shape


def cloud(shape, tol=0.5):
    """Punkte auf dem Koerper fuer die Ausdehnung der Ansichten."""
    pts = [v.Point for v in shape.Vertexes]
    curved = [f for f in shape.Faces if not isinstance(f.Surface, Part.Plane)]
    for f in curved:
        pts += f.tessellate(tol)[0]
        for e in f.Edges:
            pts += e.discretize(24) if e.Length > 0 and _curve(e) is not None else []
    for e in shape.Edges:
        if e.Length > 0 and not _straight(e) and _curve(e) is not None:
            pts += e.discretize(24)
    return pts


def isoView(source, X, Y, points):
    Z = X.cross(Y)
    d = (X + Y + Z).normalize()
    v = View("iso", source, d, Y.cross(d).normalize(), points)
    return v


def _curve(edge):
    try:
        return edge.Curve
    except TypeError:  # entartete Kante, z. B. Kegelspitze
        return None


def _circle(edge):
    return isinstance(_curve(edge), Part.Circle)


def _straight(edge):
    return isinstance(_curve(edge), (Part.Line, Part.LineSegment))


def _closed(edge):
    return abs(edge.LastParameter - edge.FirstParameter) > 2 * math.pi - 1e-3


class Hole:
    """Oeffnung in einer Ebene (Ansichtskoordinaten): round, slot, cut (rechteckig, r:
    Eckenradius) oder free (andere Form, corners: Ecken)."""

    def __init__(self, kind, x, y, w, h, angle=0.0, r=0.0, corners=()):
        self.kind, self.x, self.y, self.w, self.h, self.angle = kind, x, y, w, h, angle
        self.r, self.corners = r, corners

    def key(self):
        if self.kind == "round":
            return ("round", round(self.w, 2))
        return (self.kind, round(self.w, 2), round(self.h, 2))


def _wireHole(wire, to2d):
    """Innenkontur einer Flaeche einordnen."""
    edges = wire.Edges
    arcs = [e for e in edges if _circle(e)]
    if len(arcs) == len(edges):
        c = arcs[0].Curve
        if all((e.Curve.Center - c.Center).Length < 1e-3 and abs(e.Curve.Radius - c.Radius) < 1e-3 for e in arcs):
            x, y = to2d(c.Center)
            return Hole("round", x, y, 2 * c.Radius, 2 * c.Radius)
    lines = [e for e in edges if _straight(e)]
    if len(arcs) in (2, 3, 4) and len(lines) == 2 and len(arcs) + len(lines) == len(edges):
        centres = []
        for e in arcs:
            if not any((e.Curve.Center - c).Length < 1e-3 for c in centres):
                centres.append(e.Curve.Center)
        r = arcs[0].Curve.Radius
        if len(centres) == 2 and all(abs(e.Curve.Radius - r) < 1e-3 for e in arcs):
            a, b = to2d(centres[0]), to2d(centres[1])
            return Hole("slot", (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, 2 * r,
                        math.hypot(b[0] - a[0], b[1] - a[1]) + 2 * r, math.atan2(b[1] - a[1], b[0] - a[0]))
    pts = [to2d(p) for e in edges for p in e.discretize(12)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    box = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(xs) - min(xs), max(ys) - min(ys))
    corners, radii = _outline(wire, to2d)
    rads = {round(q[1], 2) for q in radii}
    if len(corners) >= 4 and len(rads) <= 1 and all(
            abs(abs(x - box[0]) - box[2] / 2) < 0.05 and abs(abs(y - box[1]) - box[3] / 2) < 0.05 for x, y in corners):
        return Hole("cut", *box, r=rads.pop() if rads else 0.0)
    return Hole("free", *box, corners=corners if len(corners) <= 12 else [])


def _chainEdges(wire):
    """Kanten eines Drahts der Reihe nach: [(Kante, Anfang, Ende)], Ende = Anfang der naechsten."""
    edges = Part.__sortEdges__(list(wire.Edges))
    ends = [(e.firstVertex().Point, e.lastVertex().Point) for e in edges]
    if len(edges) == 1:
        return [(edges[0],) + ends[0]]
    a, b = ends[0]
    if min((b - p).Length for p in ends[1]) > min((a - p).Length for p in ends[1]):
        a, b = b, a
    out = [(edges[0], a, b)]
    for e, (p, q) in zip(edges[1:], ends[1:]):
        if (q - b).Length < (p - b).Length:
            p, q = q, p
        out.append((e, p, q))
        b = q
    return out


def _outline(wire, to2d):
    """Aussenkontur: (Eckpunkte, Radien). Verrundete Ecken zaehlen als scharfe Ecke im
    Schnittpunkt der Nachbarkanten; radii: [(Mitte, r, Bogenmitte)]."""
    chain = _chainEdges(wire)
    edges = [c[0] for c in chain]
    ends = [(to2d(a), to2d(b)) for _e, a, b in chain]
    n, corners, radii = len(edges), [], []
    if n == 1:
        return [], []
    for i, e in enumerate(edges):
        a, b = ends[i]
        if not _circle(e):
            corners += [a, b]
            continue
        mid = to2d(e.valueAt((e.FirstParameter + e.LastParameter) / 2))
        radii.append((to2d(e.Curve.Center), e.Curve.Radius, mid))
        p, q = edges[i - 1], edges[(i + 1) % n]
        if _straight(p) and _straight(q):
            s = _cross(ends[i - 1], ends[(i + 1) % n])
            tangent = s and abs(math.dist(s, a) - math.dist(s, b)) < 0.01 * e.Curve.Radius + 0.01
            if tangent and math.dist(s, mid) < 1.5 * e.Curve.Radius:
                corners.append(("round", s, a, b))
                continue
        corners += [a, b]
    # Tangentenpunkte der Verrundungen sind keine Ecken
    skip = [p for c in corners if c[0] == "round" for p in (c[2], c[3])]
    out = [c[1] if c[0] == "round" else c for c in corners]
    return [c for c in out if not any(math.dist(c, s) < 1e-3 for s in skip)], radii


def _cross(l1, l2):
    (x1, y1), (x2, y2) = l1
    (x3, y3), (x4, y4) = l2
    d = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(d) < 1e-9:
        return None
    a, b = x1 * y2 - y1 * x2, x3 * y4 - y3 * x4
    return (a * (x3 - x4) - (x1 - x2) * b) / d, (a * (y3 - y4) - (y1 - y2) * b) / d


# ---------- Masse ----------

def distinct(points, axis, low=True, tol=0.05):
    """Punkte mit verschiedener Koordinate auf der Achse, sortiert; je Wert der Punkt, der
    am naechsten an der Masslinie liegt (low: unten bzw. links)."""
    out = []
    for p in sorted(points, key=lambda p: (p[axis], p[1 - axis] if low else -p[1 - axis])):
        if not out or p[axis] - out[-1][axis] > tol:
            out.append(p)
        elif (p[1 - axis] < out[-1][1 - axis]) == low:
            out[-1] = (p[0], p[1])
    return out


def positionChain(view, side, points, r):
    """Kette vom Rand ueber die Punkte (bis zum anderen Rand); None, wenn nichts zu messen ist."""
    axis = 0 if side in ("bottom", "top") else 1
    half = (view.w if axis == 0 else view.h) / 2
    other = (view.h if axis == 0 else view.w) / 2
    low = side in ("bottom", "left")
    pts = [p for p in distinct(points, axis, low) if -half + 0.05 < p[axis] < half - 0.05]
    if not pts:
        return None

    def edge(v):
        o = -other if low else other
        return (v, o) if axis == 0 else (o, v)

    chain = [edge(-half)] + pts
    if r["dim_close"] and r["dim_mode"] == "chain":
        chain.append(edge(half))
    c = Chain(side, chain)
    view.chains.append(c)
    return c


def holeLabels(view, holes, r):
    """Gleiche Loecher einmal beschriften: 4x ⌀13."""
    groups = {}
    for h in holes:
        groups.setdefault(h.key(), []).append(h)
    for key, hs in groups.items():
        hs = sorted(hs, key=lambda h: (round(h.y, 1), round(h.x, 1)), reverse=True)
        h = hs[0]
        if h.kind == "round":
            view.labels.append(Label("dia", (h.x, h.y), fill(r["hole"], n=len(hs), d=num(h.w, r["decimals"])), h.w / 2,
                                     spots=[((q.x, q.y), None) for q in hs]))
        elif h.kind == "slot":
            tips = [((q.x + math.cos(q.angle) * k, q.y + math.sin(q.angle) * k), None)
                    for q in hs for k in (q.h / 2, -q.h / 2)]
            view.labels.append(Label("text", tips[0][0], fill(
                r["slot"], n=len(hs), d=num(h.w, r["decimals"]), b=num(h.w, r["decimals"]), l=num(h.h, r["decimals"])),
                spots=tips))
        elif h.kind == "cut":
            text = fill("{n}x {b}x{l}", n=len(hs), b=num(h.w, r["decimals"]), l=num(h.h, r["decimals"]))
            if h.r:
                text += " R" + num(h.r, r["decimals"])
            sides = [((q.x + i * q.w / 2, q.y + k * q.h / 4), None) for q in hs for i in (1, -1) for k in (1, -1)]
            view.labels.append(Label("text", sides[0][0], text, spots=sides))
    for h in holes:
        a = h.angle
        c, s = abs(math.cos(a)), abs(math.sin(a))
        half = (h.w / 2, h.h / 2) if h.kind != "slot" else ((c * h.h + s * h.w) / 2, (s * h.h + c * h.w) / 2)
        view.openings.append((h.x, h.y) + half)
        if r["centerlines"] and h.kind in ("round", "slot"):
            u, v = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
            for (dx, dy), s in ((u, (h.h if h.kind == "slot" else h.w) / 2), (v, h.w / 2)):
                view.lines.append(((h.x - dx * s, h.y - dy * s), (h.x + dx * s, h.y + dy * s)))


def holeChains(view, holes, r, drawing):
    """Lochlagen: Ketten unten und links oder ab vielen Loechern eine Tabelle."""
    pts = []
    for h in holes:
        if h.kind == "free":
            pts += h.corners
        else:
            pts.append((h.x, h.y))
    if not pts:
        return
    if len(holes) >= r["table_from"]:
        from .DrwLayout import grouped

        count = sum(len(grouped([p[a] for p in distinct(pts, a)], r["dim_group"])) for a in (0, 1))
        if count > 12 and drawing.table is None:
            _holeTable(view, holes, r, drawing)
            return
    positionChain(view, "bottom", pts, r)
    positionChain(view, "left", pts, r)


def _holeTable(view, holes, r, drawing):
    rows = [[tr("Nr."), "X", "Y", tr("Maß")]]
    for i, h in enumerate(sorted(holes, key=lambda h: (h.kind, h.w, round(h.x, 1), h.y)), 1):
        size = "⌀" + num(h.w, r["decimals"]) if h.kind == "round" else "{}x{}".format(
            num(h.w, r["decimals"]), num(h.h, r["decimals"]))
        rows.append([str(i), num(h.x + view.w / 2, r["decimals"]), num(h.y + view.h / 2, r["decimals"]), size])
        view.labels.append(Label("nr", (h.x, h.y), str(i), h.w / 2))
    drawing.table = rows


def contourDims(view, steps, radii, r):
    """Abstufungen der Aussenkontur oben und rechts, Radien einmal je Groesse.
    steps: {Achse: Eckpunkte}."""
    for side, axis in (("top", 0), ("right", 1)):
        if len(steps[axis]) <= 40:
            positionChain(view, side, steps[axis], r)
    groups = {}
    for centre, rad, mid in radii:
        groups.setdefault(round(rad, 2), []).append((centre, mid))
    for rad, items in list(groups.items())[:6]:
        centre, mid = max(items, key=lambda i: (i[1][1], i[1][0]))
        view.labels.append(Label("rad", mid, fill("{n}x R{d}", n=len(items), d=num(rad, r["decimals"])), rad, centre,
                                 spots=[(m, c) for c, m in items]))


# ---------- Bauteile ----------

def flatView(obj, shape, r, drawing, key="front", flip=False, bends=None):
    """Draufsicht eines ebenen Blechs (auch einer Abwicklung) mit allen Massen.
    flip: von hinten gesehen (gespiegeltes Teil). bends(view): liefert [(p, q, Text,
    Breite der Biegezone)]; Freischnitte an den Biegungen werden nicht extra bemasst."""
    place, face = N._frame(shape, obj.getGlobalPlacement().Rotation if obj else None)
    X, Z = place.Rotation.multVec(App.Vector(1, 0, 0)), place.Rotation.multVec(App.Vector(0, 0, 1))
    if flip:
        X, Z = -X, -Z
    view = View(key, [obj], Z, X, cloud(shape))
    holes, top = [], None
    for f in shape.Faces:
        if isinstance(f.Surface, Part.Plane) and N._normal(f).dot(Z) > 1 - 1e-6:
            if top is None or f.Area > top.Area:
                top = f
    top = top or face
    for w in top.Wires:
        if not w.isSame(top.OuterWire):
            holes.append(_wireHole(w, view.to2d))
    corners, radii = _outline(top.OuterWire, view.to2d)
    view.contour = list(zip(corners, corners[1:] + corners[:1]))
    zones = bends(view) if bends else []
    view.bends = [z[:3] for z in zones]
    steps = {0: corners, 1: corners}
    for p, q, _text, width in zones:
        for axis in (0, 1):
            if abs(p[axis] - q[axis]) < 0.01:  # Biegelinie quer zu dieser Achse
                steps[axis] = [c for c in steps[axis] if abs(c[axis] - p[axis]) > width]
    disc = [e for e in top.OuterWire.Edges if _circle(e)]
    if len(top.OuterWire.Edges) == len(disc) and view.w - view.h < 0.01:
        d = view.w
        view.labels.append(Label("dia", (0.0, 0.0), "⌀" + num(d, r["decimals"]), d / 2))
    else:
        view.overall()
        contourDims(view, steps, radii, r)
    holeLabels(view, holes, r)
    holeChains(view, holes, r, drawing)
    return view


def _plate(d, obj, shape, data, r):
    view = flatView(obj, shape, r, d)
    d.views.append(view)
    t, b, l = data["thickness"], data["width"], data["length"]
    side = View("right", [obj], view.xdir if r["projection"] == 3 else -view.xdir,
                -view.direction if r["projection"] == 3 else view.direction, cloud(shape))
    side.overall(x="bottom", y=None)
    d.views.append(side)
    _designation(d, r, t, b, l)
    for b in data["blind"] + data["blind_bottom"]:
        d.warnings.append(tr("Sacklöcher sind nicht bemaßt."))
        break


def _designation(d, r, t, b, l):
    n = r["decimals"]
    d.designation = fill(r["plate"], t=num(t, n), b=num(b, n), l=num(l, n), name=d.name)


def bendsOf(blank):
    """Biegungen einer SheetMetal-Abwicklung: [(p, q, Winkel, Innenradius)] in den
    Koordinaten von blank.Shape; Winkel: Oeffnungswinkel, + = zur Seite der Normalen n.
    Ergebnis: (Biegungen, n)."""
    import SheetMetalNewUnfolder as SM

    base, subs = blank.baseObject
    name = subs[0].split(".")[-1].lstrip("?")
    if getattr(blank, "MaterialSheet", "_manual") in ("_manual", "_none"):
        bac = SM.BendAllowanceCalculator.from_single_value(float(blank.KFactor), str(blank.KFactorStandard))
    else:
        sheet = blank.Document.getObject(blank.MaterialSheet)
        if sheet is not None:
            bac = SM.BendAllowanceCalculator.from_spreadsheet(sheet)
        else:  # csv-Tabelle; fuer Lage der Linien reicht der K-Faktor der Abwicklung
            bac = SM.BendAllowanceCalculator.from_single_value(float(blank.KFactor), str(blank.KFactorStandard))
    root, solid, lines, n, infos = SM.getUnfold(bac, base, name)
    # Die Angaben je Biegung liegen im ausgerichteten System; zurueck in die Lage des Koerpers
    o = root.valueAt(0, 0)
    align = App.Placement(o, App.Rotation(root.valueAt(1, 0) - o, App.Vector(), root.normalAt(0, 0), "ZXY")).toMatrix().inverse()
    bb = solid.transformed(align).BoundBox
    back = App.Matrix()
    back.move(App.Vector(-bb.XMin, -bb.YMin, 0))
    back = (back * align).inverse()
    t = _thickness(solid, n)
    known = []
    for i in infos:
        a, b = (back.multVec(v.Point) for v in (i.line.Vertexes[0], i.line.Vertexes[-1]))
        inner = i.radius if i.angle > 0 else i.radius - t
        known.append((a, b, i.angle, max(inner, 0.0)))
    out = []
    for e in lines.Edges:
        a, b = e.Vertexes[0].Point, e.Vertexes[-1].Point
        m = (a + b) * 0.5
        near = min(known, key=lambda k: m.distanceToLine(k[0], k[1] - k[0]) + 1e3 * (
            1 - abs((b - a).normalize().dot((k[1] - k[0]).normalize()))))
        out.append((a, b, near[2], near[3]))
    return out, n


def _thickness(solid, n):
    zs = [v.Point.dot(n) for v in solid.Vertexes]
    return max(zs) - min(zs)


def _bent(d, obj, shape, r):
    """Kantteil: Abwicklung mit Biegelinien, gekantete Ansichten."""
    blank = N.blankOf(obj)
    t = None
    if blank is not None:
        bshape = globalShape(blank)
        data = N.plateData(blank)
        t = data["thickness"]
        _designation(d, r, t, data["width"], data["length"])
    if blank is not None and r["bend_flat"]:
        mirrored = len(N._mirrorSources(obj)) % 2 == 0

        def zones(view):
            try:
                found, n = bendsOf(blank)
            except Exception as e:
                App.Console.PrintLog("AET: {}: {}\n".format(blank.Label, e))
                d.warnings.append(tr("Biegelinien konnten nicht ermittelt werden."))
                return []
            m = blank.getGlobalPlacement() * blank.Placement.inverse()
            up = 1 if m.Rotation.multVec(n).dot(view.direction) > 0 else -1
            if mirrored:
                up = -up  # Spiegelbild: dieselbe Kantrichtung, von der anderen Seite gesehen
            return [(view.to2d(m.multVec(a)), view.to2d(m.multVec(b)), bendText(r, angle * up, rad), 2 * t + rad + 3)
                    for a, b, angle, rad in found]

        flat = flatView(blank, bshape, r, d, key="flat", flip=mirrored, bends=zones)
        flat.caption = tr("Abwicklung")
        vert = [max(p, q, key=lambda s: s[1]) for p, q, _t in flat.bends if abs(p[0] - q[0]) < 0.01]
        hori = [max(p, q, key=lambda s: s[0]) for p, q, _t in flat.bends if abs(p[1] - q[1]) < 0.01]
        positionChain(flat, "top", vert, r)
        positionChain(flat, "right", hori, r)
        d.views.append(flat)
    elif blank is None:
        d.warnings.append(tr("Keine Abwicklung gefunden."))
    if r["bend_folded"] or not d.views:
        _folded(d, obj, shape, t, r)


def _axisClusters(shape):
    """Biegeachsen: [(Richtung, Gewicht)], die laengsten zuerst."""
    out = []
    for f in shape.Faces:
        s = f.Surface
        if isinstance(s, Part.Cylinder) and not any(_circle(e) and _closed(e) for e in f.Edges):
            ax = App.Vector(s.Axis).normalize()
            us = f.ParameterRange
            weight = us[3] - us[2]
            for c in out:
                if abs(abs(c[0].dot(ax)) - 1) < 1e-4:
                    c[1] += weight
                    break
            else:
                out.append([ax, weight])
    return sorted(out, key=lambda c: -c[1])


def _folded(d, obj, shape, t, r):
    axes = _axisClusters(shape)
    if not axes:
        _prism(d, obj, shape, None, r)
        return
    Z = axes[0][0]
    # groesste Flaeche laengs der Biegeachse waagrecht, Schenkel nach oben
    planes = [f for f in shape.Faces if isinstance(f.Surface, Part.Plane) and abs(N._normal(f).dot(Z)) < 1e-3]
    if not planes:
        _prism(d, obj, shape, None, r)
        return
    base = max(planes, key=lambda f: f.Area)
    Y = N._normal(base)
    mid = shape.BoundBox.Center if not shape.Solids else shape.Solids[0].CenterOfMass
    if (mid - base.CenterOfMass).dot(Y) < 0:
        Y = -Y
    X = Y.cross(Z).normalize()
    pts = cloud(shape)
    third = r["projection"] == 3
    front = View("front", [obj], Z, X, pts)
    front.overall()
    _legs(front, shape, Z, r)
    side = View("right", [obj], X if third else -X, (-Z) if third else Z, pts)
    side.overall(y=None)
    if len(axes) > 1 and abs(axes[1][0].dot(X)) > 1 - 1e-4:
        side.chains.append(Chain("right", [(side.w / 2, -side.h / 2), (side.w / 2, side.h / 2)], total=True))
        _legs(side, shape, side.direction, r)
    d.views += [front, side]
    if not d.view("flat"):  # die Abwicklung zeigt schon die Draufsicht
        d.views.append(View("top", [obj], Y, X, pts))
    if r["iso"]:
        d.views.append(isoView([obj], X, Y, pts))


def _legs(view, shape, Z, r):
    """Schenkelmasse am Schnitt quer zur Biegeachse: je Schenkel die Laenge zwischen den
    gedachten Ecken, aussen (oder innen) gemessen."""
    bb = [v.Point.dot(Z) for v in shape.Vertexes]
    lo, hi = min(bb), max(bb)
    best = None
    for f in (0.5, 0.33, 0.67, 0.2, 0.8):
        for w in shape.slice(Z, lo + (hi - lo) * f):
            arcs = sum(1 for e in w.Edges if _circle(e))
            if w.isClosed() and (best is None or arcs > best[0]):
                best = (arcs, w)
    if best is None or best[0] < 2:
        return
    segs = []
    for e, a, b in _chainEdges(best[1]):
        a, b = view.to2d(a), view.to2d(b)
        segs.append(("arc" if _circle(e) else "line", a, b, e.Curve.Radius if _circle(e) else 0.0))
    n = len(segs)
    cen = (0.0, 0.0)
    legs = []
    for i, (kind, a, b, _rad) in enumerate(segs):
        if kind != "line":
            continue
        prev, nxt = segs[i - 1], segs[(i + 1) % n]
        if prev[0] == "line" and nxt[0] == "line":
            continue  # Stirnseite
        ends = [a, b]
        for j, nb, step in ((0, prev, -1), (1, nxt, 1)):
            if nb[0] != "arc":
                continue
            far = segs[(i + 2 * step) % n]
            s = _cross((a, b), (far[1], far[2])) if far[0] == "line" else None
            if s is not None and math.dist(s, ends[j]) < 20 * (nb[3] + 1):
                ends[j] = s
        legs.append((ends[0], ends[1]))
    # Innen- und Aussenseite desselben Schenkels liegen parallel nebeneinander
    pairs = []
    for a, b in legs:
        length = math.dist(a, b)
        if length < 0.5:
            continue
        u = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
        m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        for p in pairs:
            pu, pm, plen = p[0][2], p[0][3], p[0][4]
            if abs(abs(u[0] * pu[0] + u[1] * pu[1]) - 1) < 1e-3:
                off = abs((m[0] - pm[0]) * -pu[1] + (m[1] - pm[1]) * pu[0])
                along = abs((m[0] - pm[0]) * pu[0] + (m[1] - pm[1]) * pu[1])
                if off < 30 and along < (plen + length) / 4 and len(p) == 1:
                    p.append((a, b, u, m, length))
                    break
        else:
            pairs.append([(a, b, u, m, length)])
    if len(pairs) > 14:
        return
    for p in pairs:
        pick = max if r["bend_side"] == "outer" else min
        a, b, u, m, length = pick(p, key=lambda s: s[4])
        out = (-u[1], u[0])
        if len(p) == 2:  # weg von der anderen Seite des Blechs
            o = p[0][3] if p[1][3] is m else p[1][3]
            ref = (m[0] - o[0], m[1] - o[1]) if r["bend_side"] == "outer" else (o[0] - m[0], o[1] - m[1])
        else:
            ref = (m[0] - cen[0], m[1] - cen[1])
        if out[0] * ref[0] + out[1] * ref[1] < 0:
            out = (-out[0], -out[1])
        # ein Schenkel ueber die ganze Ansicht ist schon das Gesamtmass
        if abs(u[1]) < 1e-3 and abs(length - view.w) < 0.05 or abs(u[0]) < 1e-3 and abs(length - view.h) < 0.05:
            continue
        view.aligned.append(Aligned(a, b, out))


# ---------- Profile und sonstige Teile ----------

def _lengthAxis(shape):
    """Richtung, in der das Teil am laengsten gerade Kanten hat."""
    dirs = []
    for e in shape.Edges:
        if _straight(e) and e.Length > 1:
            v = (e.lastVertex().Point - e.firstVertex().Point).normalize()
        elif _circle(e) and _closed(e):
            continue
        else:
            continue
        for c in dirs:
            if abs(abs(c[0].dot(v)) - 1) < 1e-4:
                c[1] = max(c[1], e.Length)
                c[2] += e.Length
                break
        else:
            dirs.append([v, e.Length, e.Length])
    for f in shape.Faces:  # runde Staebe und Rohre: nur die Naht ist gerade
        if isinstance(f.Surface, Part.Cylinder):
            ax = App.Vector(f.Surface.Axis).normalize()
            ln = f.ParameterRange[3] - f.ParameterRange[2]
            for c in dirs:
                if abs(abs(c[0].dot(ax)) - 1) < 1e-4:
                    c[1] = max(c[1], ln)
                    break
            else:
                dirs.append([ax, ln, ln])
    return max(dirs, key=lambda c: (round(c[1], 1), c[2]))[0] if dirs else None


def profileOf(shape):
    """Walzprofil, Rohr oder Stab? dict wie DrwProfile.section() plus X (Laenge), Y (Hoehe),
    length; None, wenn der Querschnitt nicht ueber die Laenge gleich ist."""
    X = _lengthAxis(shape)
    if X is None:
        return None
    vals = [v.Point.dot(X) for v in shape.Vertexes]
    lo, hi = min(vals), max(vals)
    ref = App.Vector(0, 0, 1) if abs(X.z) < 0.9 else App.Vector(1, 0, 0)
    # gerade Kanten im Querschnitt geben die Hauptrichtung
    sections = []
    for f in (0.5, 0.35, 0.65, 0.2, 0.8, 0.43):
        wires = [w for w in shape.slice(X, lo + (hi - lo) * f) if w.isClosed()]
        if wires:
            try:
                face = Part.makeFace(wires, "Part::FaceMakerBullseye")
            except Exception:
                continue
            if len(face.Faces) == 1:
                sections.append(face.Faces[0])
    if not sections:
        return None
    face = max(sections, key=lambda f: f.Area)
    if sum(1 for s in sections if s.Area > 0.6 * face.Area) < 2:
        return None
    lines = [e for e in face.Edges if _straight(e)]
    if lines:
        e = max(lines, key=lambda e: e.Length)
        ref = (e.lastVertex().Point - e.firstVertex().Point).normalize()
    U = (ref - X * ref.dot(X)).normalize()
    V = X.cross(U)
    loops = []
    for w in [face.OuterWire] + [w for w in face.Wires if not w.isSame(face.OuterWire)]:
        pts = []
        for e, a, _b in _chainEdges(w):
            q = e.discretize(2 if _straight(e) else 25)
            if (q[0] - a).Length > (q[-1] - a).Length:
                q = q[::-1]
            pts += q[:-1]
        loops.append([(p.dot(U), p.dot(V)) for p in pts])
    s = P.section(loops)
    if s["kind"] == "other":
        return None
    length = hi - lo
    if length < 1.2 * s["h"] and s["kind"] != "round":
        return None
    if shape.Volume > 1.02 * face.Area * length or shape.Volume < 0.5 * face.Area * length:
        return None
    Y = U if s["turn"] else V
    s.update(X=X, Y=Y, length=length)
    # Hoehen im Querschnitt (Flansche, Ausrundungen): gehoeren zum Profil, nicht zur Bearbeitung
    ys = [v.Point.dot(Y) for v in face.Vertexes]
    lo, hi = min(ys), max(ys)
    s["levels"] = [y for y in ys if lo + 0.05 < y < hi - 0.05]
    return s


def _rims(shape, D):
    """Oeffnungen in den Flaechen mit Normale D: [(Flaeche, Innenkontur)]."""
    for f in shape.Faces:
        if isinstance(f.Surface, Part.Plane) and N._normal(f).dot(D) > 1 - 1e-5:
            for w in f.Wires:
                if not w.isSame(f.OuterWire):
                    yield f, w


def _visible(shape, point, D, far):
    """Ist der Punkt auf dem Koerper aus Richtung D zu sehen?"""
    ray = Part.makeLine(point + D * 0.05, point + D * (far + 1))
    return shape.distToShape(ray)[0] > 1e-3


def _viewHoles(shape, view, size):
    """In der Ansicht sichtbare Oeffnungen, deckungsgleiche einmal."""
    out, seen = [], set()
    for f, w in _rims(shape, view.direction):
        h = _wireHole(w, view.to2d)
        if h.kind in ("cut", "free") and h.w * h.h > 0.8 * view.w * view.h:
            continue  # Rohrende
        key = (h.key(), round(h.x, 1), round(h.y, 1))
        if key in seen:
            continue
        e = w.Edges[0]
        p = e.valueAt((e.FirstParameter + e.LastParameter) / 2)
        c = w.BoundBox.Center
        rim = p + (p - c).normalize() * 0.05 if (p - c).Length > 1e-6 else p
        if _visible(shape, rim, view.direction, size):
            seen.add(key)
            out.append(h)
    return out


def _frameViews(obj, X, Y, pts, r):
    """Moegliche Ansichten zu einem Achsenkreuz; Seitenansichten je nach Projektionsmethode."""
    Z = X.cross(Y)
    out = {"front": View("front", [obj], Z, X, pts), "top": View("top", [obj], Y, X, pts),
           "bottom": View("bottom", [obj], -Y, X, pts), "back": View("back", [obj], -Z, -X, pts)}
    third = r["projection"] == 3
    out["right"] = View("right", [obj], X if third else -X, -Z if third else Z, pts)
    return out


def _prism(d, obj, shape, prof, r):
    """Profil oder allgemeines Teil: Vorderansicht, Seitenansicht und die Ansichten, in
    denen weitere Bohrungen zu sehen sind."""
    pts = cloud(shape)
    if prof:
        X, Y = prof["X"], prof["Y"]
        size = prof["length"] + prof["h"]
    else:
        place, _face = N._frame(shape, obj.getGlobalPlacement().Rotation)
        X = place.Rotation.multVec(App.Vector(1, 0, 0))
        Y = place.Rotation.multVec(App.Vector(0, 1, 0))
        size = shape.BoundBox.DiagonalLength
    # Achsen moeglichst wie im Modell: nach rechts, nach oben
    if max((X.x, X.y, X.z), key=abs) < 0:
        X = -X
    if max((Y.x, Y.y, Y.z), key=abs) < 0:
        Y = -Y
    views = _frameViews(obj, X, Y, pts, r)
    if prof and prof["kind"] in ("U", "L"):  # von der geschlossenen Seite gesehen
        c = views["front"].to2d(shape.Solids[0].CenterOfMass if shape.Solids else shape.CenterOfMass)
        depth = (shape.Solids[0].CenterOfMass if shape.Solids else shape.CenterOfMass).dot(views["front"].direction)
        zs = [p.dot(views["front"].direction) for p in pts]
        if depth < (min(zs) + max(zs)) / 2 and c is not None:
            views = _frameViews(obj, -X, Y, pts, r)
            X = -X
    found = {k: _viewHoles(shape, v, size) for k, v in views.items()}
    keep = ["front", "right"]
    walls = {}
    for k in ("front", "back"):
        walls[k] = {(h.key(), round(h.x if k == "front" else -h.x, 1), round(h.y, 1)) for h in found[k]}
    if walls["back"] - walls["front"]:
        keep.append("back")
        found["back"] = [h for h in found["back"] if (h.key(), round(-h.x, 1), round(h.y, 1)) not in walls["front"]]
    for k in ("top", "bottom"):
        walls[k] = {(h.key(), round(h.x, 1), round(h.y if k == "top" else -h.y, 1)) for h in found[k]}
    if walls["top"] or not prof:
        keep.append("top")
    if walls["bottom"] - walls["top"]:
        keep.append("bottom")
        found["bottom"] = [h for h in found["bottom"]
                           if (h.key(), round(h.x, 1), round(-h.y, 1)) not in walls["top"]]
    for k in keep:
        v = views[k]
        v.hidden = r["hidden"]
        if k == "front":
            v.overall()
            _steps(v, shape, prof, r)
        elif k == "right":
            v.overall()
            if prof and prof["kind"] in ("round", "CHS"):
                v.chains = []
                v.labels.append(Label("dia", (0.0, 0.0), "⌀" + num(prof["h"], r["decimals"]), prof["h"] / 2))
        elif not prof:
            v.overall(x=None)
        else:
            v.overall(x=None if k == "bottom" and not found[k] else "bottom")
        holes = found[k]
        if k == "right" and prof:
            holes = []
        holeLabels(v, holes, r)
        holeChains(v, holes, r, d)
        d.views.append(v)
    if prof:
        n = r["decimals"]
        d.designation = fill(r["profile"], profil=prof["name"], l=num(prof["length"], n), name=d.name)
        _mitre(views["front"], shape, X, r)
        if "top" in keep:
            _mitre(views["top"], shape, X, r)
        v = views["front"]
        if prof["kind"] in ("round", "CHS"):
            v.chains = [c for c in v.chains if not (c.total and c.side == "left")]
        if r["centerlines"] and prof["kind"] in ("round", "CHS"):
            v.lines.append(((-v.w / 2, 0.0), (v.w / 2, 0.0)))
    if r["iso"]:
        d.views.append(isoView([obj], X, Y, pts))


def _steps(view, shape, prof, r):
    """Ausklinkungen, Schraegen und Absaetze der Vorderansicht."""
    corners = []
    for f in shape.Faces:
        if isinstance(f.Surface, Part.Plane) and abs(N._normal(f).dot(view.direction)) > 1 - 1e-5:
            pts = [view.to2d(a) for _e, a, _b in _chainEdges(f.OuterWire)]
            corners += pts
            view.contour += list(zip(pts, pts[1:] + pts[:1]))
    if not corners:
        return
    if prof:
        up = view.ydir.dot(prof["Y"])
        levels = [y * up - view.cy for y in prof["levels"]]
        corners = [p for p in corners if not any(abs(p[1] - y) < 0.05 for y in levels)]
        positionChain(view, "top", corners, r)
        if len(distinct(corners, 1)) <= 8:
            positionChain(view, "right", corners, r)
    elif len(corners) <= 60:
        positionChain(view, "top", corners, r)
        positionChain(view, "right", corners, r)


def _mitre(view, shape, X, r):
    """Gehrungswinkel an schraegen Enden, in der Ansicht, in der sie als Linie erscheinen."""
    done = set()
    for f in sorted(shape.Faces, key=lambda f: -f.Area):
        if not isinstance(f.Surface, Part.Plane):
            continue
        n = N._normal(f)
        along = abs(n.dot(X))
        if 0.05 < along < 0.9999 and abs(n.dot(view.direction)) < 1e-4:
            x, y = view.to2d(f.CenterOfMass)
            end = x > 0
            if abs(x) < 0.25 * view.w or end in done:
                continue
            done.add(end)
            angle = 90.0 - math.degrees(math.acos(min(1.0, along)))
            view.labels.append(Label("text", (x, y), num(angle, 1) + "°"))


def classify(obj, shape):
    """(Art, Angaben): plate mit plateData, bent, profile mit profileOf, other."""
    try:
        data = N.plateData(obj)
        if data["thickness"] < 0.7 * data["width"]:
            return "plate", data
    except Exception:
        data = None
    if N.isSheetMetal(obj):
        return "bent", None
    prof = profileOf(shape)
    if prof:
        return "profile", prof
    if data:
        return "plate", data
    return "other", None


def partDrawing(obj, qty, r):
    """Zeichnungsinhalt eines Bauteils."""
    src = N.target(obj)
    shape = globalShape(src)
    kind, info = classify(src, shape)
    d = Drawing(obj, kind, qty)
    d.pos = N.positionOf(obj) or ""
    d.grade = N.grade(obj)
    d.weight = sum(s.Volume for s in shape.Solids) * 1e-6 * N.density(obj, d.grade)
    if kind == "plate":
        _plate(d, src, shape, info, r)
    elif kind == "bent":
        _bent(d, src, shape, r)
    else:
        _prism(d, src, shape, info, r)
    return d
