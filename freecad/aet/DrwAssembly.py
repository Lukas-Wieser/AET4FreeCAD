# SPDX-License-Identifier: MIT
"""Zeichnungen von Baugruppen und Schweissteilen: Ansichten, Positionsnummern,
Stueckliste und bei Schweissteilen die Nahtsymbole."""

import math
import re

import FreeCAD as App
import Part

from . import AetLabel
from . import DrwData as D
from . import DrwWeld as W
from . import FstGarnitur as G
from . import NcAssembly as A
from . import NcExport as N
from .AetI18n import tr
from .DrwLayout import textWidth
from .DrwRules import fill, num

KIND_PROP = "AetDrawingKind"  # an der Baugruppe: "", "weld" oder "assembly"


class Item:
    """Ein Vorkommen in der Baugruppe. kind: part, asm (Unterbaugruppe), fast (Normteil)."""

    def __init__(self, obj, kind, shape):
        self.obj, self.kind, self.shape = obj, kind, shape

    def key(self):
        if self.kind == "fast":
            return "fast", fastenerName(self.obj)
        pos = A.positionOf(self.obj) if self.kind == "asm" else N.positionOf(self.obj)
        if pos:
            return self.kind, pos
        t = N._mirrorSources(self.obj)[0] if self.kind == "part" else A._linked(self.obj)
        return self.kind, t.Document.Name, t.Name

    def pos(self):
        if self.kind == "fast":
            return ""
        return (A.positionOf(self.obj) if self.kind == "asm" else N.positionOf(self.obj)) or ""


def partName(obj):
    """Name ohne Nummer und ohne Zaehler der Kopien ('Leiter001' -> 'Leiter')."""
    t = A._linked(obj) if A.isAssembly(obj) else N._mirrorSources(obj)[-1]
    return re.sub(r"[ _]?0\d\d$", "", AetLabel.strip(t)) or t.Label


def fastenerName(obj):
    """'ISO4017 M8x20' aus den Eigenschaften des Fasteners-Objekts, sonst sein Name."""
    t = N.target(obj)
    kind = getattr(t, "Type", "")
    dia = str(getattr(t, "Diameter", "") or "")
    length = str(getattr(t, "Length", "") or "")
    if not kind or not dia:
        return AetLabel.strip(obj)
    has = length and "Length" in t.PropertiesList and "Hidden" not in t.getEditorMode("Length")
    return "{} {}{}".format(kind, dia, "x" + num(_mm(length), 1) if has and _mm(length) else "")


def _mm(text):
    try:
        return float(str(text).split()[0].replace(",", "."))
    except (ValueError, IndexError):
        return 0.0


def contents(asm):
    """[Item] der obersten Ebene, Koerper in Weltkoordinaten; Garnituren sind in ihre
    Normteile aufgeloest, Unterbaugruppen bleiben ein Eintrag."""
    out = []

    def shapeOf(obj, frame):
        shape = G.localShape(obj)
        if shape is None or shape.isNull() or not shape.Solids:
            return None
        shape = shape.copy(False)
        shape.Placement = G.childFrame(frame, obj).multiply(shape.Placement)
        return shape

    def visit(obj, frame, into, fastener=False):
        if obj is None or obj.TypeId in G.SKIP_TYPES or not G._visible(obj):
            return
        t = A._linked(obj)
        if hasattr(t, "DofRole") or type(getattr(t, "Proxy", None)).__name__ == G.DATA_TYPE:
            return
        if t.isDerivedFrom("App::DocumentObjectGroup"):
            for c in G.directChildren(t.Group):
                visit(c, frame, into, fastener)
            return
        garnitur = G.isGarniturPart(t)
        if garnitur or A.isAssembly(obj):
            placed = frame * obj.Placement
            if t is not obj and getattr(obj, "LinkTransform", False):
                placed = placed * t.Placement
            if garnitur or into is not out:
                inner = into
            else:
                inner = []
            for c in G.directChildren(t.Group):
                visit(c, placed, inner, garnitur)  # auch vereinfachte Schrauben sind Normteile
            if inner is not into:
                solids = [i.shape for i in inner if i.kind != "fast"]
                if solids:
                    out.append(Item(obj, "asm", Part.makeCompound(solids)))
            return
        shape = shapeOf(obj, frame)
        if shape is not None:
            into.append(Item(obj, "fast" if fastener or G.isFastener(t) else "part", shape))

    t = A._linked(asm)
    top = asm.getGlobalPlacement() if hasattr(asm, "getGlobalPlacement") else App.Placement()
    for c in G.directChildren(t.Group):
        visit(c, top, out)
    return out


def isWelded(asm, items=None, r=None):
    """Schweissteil? Vorgabe an der Baugruppe, sonst: keine Schrauben und alle Teile
    beruehren sich."""
    kind = getattr(A._linked(asm), KIND_PROP, "")
    if kind in ("weld", "assembly"):
        return kind == "weld"
    items = contents(asm) if items is None else items
    parts = [i for i in items if i.kind == "part"]
    if len(parts) < 2 or any(i.kind == "fast" for i in items):
        return False
    from .DrwRules import rules

    joined, todo = {0}, W.find([i.shape for i in items], r or rules())
    for _round in items:
        for w in todo:
            a, b = w.parts
            if a in joined or b in joined:
                joined |= {a, b}
    return len(joined) == len(items)


def setKind(asm, kind):
    """Art der Zeichnung an der Baugruppe merken ("weld", "assembly" oder "" = automatisch)."""
    t = A._linked(asm)
    if KIND_PROP not in t.PropertiesList:
        t.addProperty("App::PropertyString", KIND_PROP, N.POS_GROUP, tr("Art der Zeichnung (leer = automatisch)"))
    setattr(t, KIND_PROP, kind)


def _designation(item, r, cache):
    """(Bezeichnung, Werkstoff, Gewicht je Stueck)."""
    if item.kind == "fast":
        return "", "", None
    if item.kind == "asm":
        weight = 0.0
        for obj, solids in A.walk(item.obj)[0]:
            weight += sum(s.Volume for s in solids) * 1e-6 * N.density(obj, N.grade(obj))
        return "", "", weight
    src = N.target(item.obj)
    key = (src.Document.Name, src.Name)
    if key not in cache:
        shape = D.globalShape(src)
        kind, info = D.classify(src, shape)
        dr = D.Drawing(src, kind)
        n = r["decimals"]
        if kind == "bent":
            blank = N.blankOf(item.obj)
            info = N.plateData(blank) if blank is not None else None
        if kind in ("plate", "bent") and info:
            D._designation(dr, r, info["thickness"], info["width"], info["length"])
        elif kind == "profile":
            dr.designation = fill(r["profile"], profil=info["name"], l=num(info["length"], n), name=dr.name)
        grade = N.grade(item.obj)
        cache[key] = (dr.designation, grade, sum(s.Volume for s in shape.Solids) * 1e-6 * N.density(item.obj, grade))
    return cache[key]


def _frame(asm, items, welded):
    """(X, Y) der Vorderansicht: bei Schweissteilen die Laengsachse des schwersten Teils
    waagrecht, sonst die Achsen der Baugruppe mit Z nach oben."""
    rot = asm.getGlobalPlacement().Rotation if hasattr(asm, "getGlobalPlacement") else App.Rotation()
    ex, ey, ez = (rot.multVec(App.Vector(*v)) for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1)))
    if welded:
        main = max((i for i in items if i.kind == "part"), key=lambda i: i.shape.Volume)
        prof = D.profileOf(main.shape)
        if prof:
            X, Y = prof["X"], prof["Y"]
        else:
            place, _face = N._frame(main.shape, rot)
            X = place.Rotation.multVec(App.Vector(1, 0, 0))
            Z = place.Rotation.multVec(App.Vector(0, 0, 1))
            # Grundplatte liegt: von der Seite ansehen, damit die Anbauteile nach oben stehen
            c = main.shape.Solids[0].CenterOfMass
            rest = App.Vector()
            for i in items:
                if i is not main:
                    rest += (i.shape.Solids[0].CenterOfMass - c) * i.shape.Volume
            Y = Z if rest.dot(Z) >= 0 else -Z
            return X, Y
        for v in (X, Y):
            if max((v.x, v.y, v.z), key=abs) < 0:
                v.multiply(-1)
        return X, Y

    def size(v):
        vals = [i.shape.BoundBox.getPoint(k).dot(v) for i in items for k in range(8)]
        return max(vals) - min(vals)

    if size(ey) > 1.05 * size(ex):
        return ey, ez
    return ex, ez


def _anchors(item, view, shapes, size, most=5):
    """Gut sichtbare Punkte des Teils in der Ansicht (3D), der beste zuerst; leer, wenn verdeckt."""
    best = None

    def points(f):
        u0, u1, v0, v1 = f.ParameterRange
        for a, b in ((0.5, 0.5), (0.25, 0.25), (0.75, 0.75), (0.25, 0.75), (0.75, 0.25), (0.08, 0.5), (0.92, 0.5),
                     (0.35, 0.5), (0.65, 0.5), (0.5, 0.35), (0.5, 0.65)):
            p = f.valueAt(u0 + (u1 - u0) * a, v0 + (v1 - v0) * b)
            if f.isInside(p, 1e-3, True):
                facing = f.normalAt(*f.Surface.parameter(p)).dot(view.direction)
                if facing >= 0.2:
                    yield facing * math.sqrt(f.Area), p

    for f in sorted(item.shape.Faces, key=lambda f: -f.Area)[:12]:
        try:
            for score, p in points(f):
                if (best is None or score > best[0]) and visible(p, view.direction, shapes, size):
                    best = (score, p, f)
        except Exception:
            continue
    if best is None:
        return []
    out = [best[1]]
    for _score, p in points(best[2]):  # weitere Stellen derselben Flaeche
        if len(out) >= most:
            break
        if all(p.distanceToPoint(q) > 1e-6 for q in out) and visible(p, view.direction, shapes, size):
            out.append(p)
    return out


def visible(p, d, shapes, size):
    ray = Part.makeLine(p + d * 0.2, p + d * size)
    rb = ray.BoundBox
    for s in shapes:
        if W._near(s.BoundBox, rb, 0.0) and s.distToShape(ray)[0] < 1e-3:
            return False
    return True


def assemblyDrawing(asm, qty, r, progress=None):
    """Zeichnungsinhalt einer Baugruppe oder eines Schweissteils."""
    say = progress or (lambda _t: None)
    items = contents(asm)
    if not items:
        raise N.NcError(tr("Die Baugruppe enthält keine Volumenkörper."))
    welded = isWelded(asm, items, r)
    d = D.Drawing(asm, "weld" if welded else "assembly", qty)
    d.pos = A.positionOf(asm) or ""

    # Stueckliste: gleiche Positionen in einer Zeile
    groups, order = {}, []
    for i in items:
        k = i.key()
        if k not in groups:
            groups[k] = []
            order.append(k)
        groups[k].append(i)
    cache, rows, total, missing = {}, [], 0.0, 0
    for k in order:
        i = groups[k][0]
        say(i.obj.Label)
        text, grade, weight = _designation(i, r, cache)
        name = fastenerName(i.obj) if i.kind == "fast" else partName(i.obj)
        n = len(groups[k])
        if weight is not None:
            total += weight * n
        if i.kind != "fast" and not i.pos():
            missing += 1
        rows.append((i, [i.pos() or ("" if i.kind == "fast" else "–"), str(n), name, text, grade,
                         "" if weight is None else num(weight * n, 1 if weight * n >= 10 else 2)]))
    rank = {"asm": 0, "part": 1, "fast": 2}
    rows.sort(key=lambda row: (rank[row[0].kind], N._numberOf(row[1][0]) or 10 ** 9, row[1][2]))
    head = [tr("Pos."), tr("Stk."), tr("Benennung"), tr("Bezeichnung"), tr("Werkstoff"), "kg"]
    d.bom = [head] + [row for _i, row in rows]
    d.weight = total
    if missing:
        d.warnings.append(tr("Teile ohne Positionsnummer stehen mit „–“ in der Stückliste."))

    X, Y = _frame(asm, items, welded)
    shapes = [i.shape for i in items]
    pts = [p for s in shapes for p in D.cloud(s, 2.0)]
    src = [asm]
    third = r["projection"] == 3
    Z = X.cross(Y)
    front = D.View("front", src, Z, X, pts)
    top = D.View("top", src, Y, X, pts)
    side = D.View("right", src, X if third else -X, -Z if third else Z, pts)
    front.overall()
    top.overall(x=None)
    d.views = [front, side, top]
    if welded:
        main = max((i for i in items if i.kind == "part"), key=lambda i: i.shape.Volume)
        _positions(front, items, main, r)
        _positions(top, items, main, r, vertical=True)
    diag = Part.makeCompound(shapes).BoundBox.DiagonalLength + 10
    _balloons(d.views, rows, groups, shapes, diag, r)
    if welded and r["weld"]:
        _welds(d, items, shapes, diag, r)
    if r["iso"]:
        d.views.append(D.isoView(src, X, Y, pts))
    for v in d.views:
        v.many, v.faces = len(items) > 1, sum(len(s.Faces) for s in shapes)
    return d


def _positions(view, items, main, r, vertical=False):
    """Lage der Anbauteile: Abstand ihrer linken bzw. unteren Kante vom Rand. Quer zum
    Hauptteil zaehlen nur Teile, die ueber es hinausstehen (keine Rippen zwischen Flanschen)."""
    parts = [i for i in items if i.kind != "fast"]
    boxes = []
    outside = [i is main or not main.shape.BoundBox.isInside(i.shape.BoundBox) for i in parts]
    for i in parts:
        pts = [view.to2d(v.Point) for v in i.shape.Vertexes]
        boxes.append((min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)))
    for axis, side in ((1, "right"),) if vertical else ((0, "top"), (1, "right")):
        full = view.w if axis == 0 else view.h
        points = []
        for b, out in zip(boxes, outside):
            if axis == 1 and not out:
                continue
            if b[axis + 2] - b[axis] < 0.9 * full:
                points.append((b[0], b[3]) if axis == 0 else (b[2], b[1]))
        if len(D.distinct(points, axis)) <= 12:
            D.positionChain(view, side, points, r)


def _balloons(views, rows, groups, shapes, size, r):
    """Je Position eine Nummer, in der Ansicht, in der das Teil am besten zu sehen ist."""
    for item, row in rows:
        if item.kind == "fast":
            continue
        text = fill(r["balloon"], pos=item.pos() or row[2], stk=row[1], name=row[2], bez=row[3])
        for view in views:
            spots = []
            for i in groups[item.key()][:8]:  # gleiche Teile: die Aufteilung sucht das guenstigste aus
                spots += [(view.to2d(p), None) for p in _anchors(i, view, shapes, size)]
                if len(spots) >= 10:
                    break
            if spots:
                view.labels.append(D.Label("pos", spots[0][0], text, spots=spots))
                break


def _welds(d, items, shapes, size, r):
    found = W.merge(W.find(shapes, r), lambda i: items[i].key())
    for w in found:
        for one in [w] + w.others:
            spot = _weldView(d.views, one, shapes, size)
            if spot:
                break
        else:
            spot = d.views[0], w  # verdeckt: trotzdem an der Vorderansicht zeigen
        view, one = spot
        left, right, tail = W.texts(w, r)
        width = (22.0 if w.around else 14.0) + textWidth(left, r["text_size"]) + textWidth(right, r["text_size"]) + 4.0
        view.labels.append(D.Label("weld", view.to2d(one.point), left, data=dict(
            type=w.kind, size=left, length=right, tail=tail, sides=w.sides, around=w.around,
            width=width, tailwidth=textWidth(tail, r["text_size"]) + 3.0 if tail else 0.0)))
    if found:
        d.warnings.append(tr("Schweißnähte sind nach den Einstellungen vorgeschlagen, bitte prüfen."))


def _weldView(views, w, shapes, size):
    for view in views:
        if w.normal.dot(view.direction) < -0.2:
            continue
        p = w.point + w.normal * 0.3
        if visible(p, view.direction, shapes, size):
            return view, w
    return None
