# SPDX-License-Identifier: MIT
"""Schweissnaehte zwischen den Teilen eines Schweissteils vorschlagen.

FreeCAD kennt keine Schweissnaehte. Gesucht werden darum ebene Beruehrflaechen zweier
Teile: Steht das eine Teil auf der Flaeche des anderen, ist es eine Kehlnaht; stossen
beide buendig aneinander, eine Stumpfnaht. Dicke und Darstellung kommen aus den
Einstellungen (a = Faktor * kleinste Dicke). Das ist eine Zeichenregel, kein
Festigkeitsnachweis."""

import math

import Part

from . import NcExport as N
from .DrwRules import num

GAP = 0.2  # groesster Spalt, der noch als Beruehrung gilt
MIN_AREA = 4.0


class Weld:
    def __init__(self, kind, point, a, length, sides, around, parts, normal):
        self.kind = kind  # fillet, square (I), vee (V)
        self.point = point  # auf der Naht (Koordinaten der Koerper)
        self.a, self.length = a, length
        self.sides, self.around = sides, around
        self.parts = parts  # (Index, Index) der beiden Teile
        self.normal = normal  # zeigt von der Naht nach aussen
        self.count = 1

    def key(self):
        return self.kind, self.a, round(self.length), self.sides, self.around


def thickness(solid, planes=None):
    """Kleinste Wanddicke: Abstand der groesseren ebenen Flaechen, zwischen denen Material
    liegt; bei runden Teilen Volumen durch halbe Oberflaeche."""
    planes = _planes(solid) if planes is None else planes
    mean = 2.0 * solid.Volume / solid.Area if solid.Area else 0.0
    big = [p for p in planes if p[0].Area > 0.1 * max(q[0].Area for q in planes)]
    best = None
    for i, (fa, na, da, ba) in enumerate(big):
        for fb, nb, db, bb in big[i + 1:]:
            t = da + db
            if na.dot(nb) < -1 + 1e-4 and 0.3 < t < 3 * mean and _near(ba, bb, t) and (best is None or t < best):
                best = t
    return best or mean


def throat(t, r):
    """Nahtdicke a nach den Einstellungen, auf Stufen gerundet."""
    step = max(r["weld_step"], 0.1)
    a = math.floor(r["weld_factor"] * t / step + 1e-6) * step
    return max(a, r["weld_min"])


def _planes(solid):
    out = []
    for f in solid.Faces:
        if isinstance(f.Surface, Part.Plane):
            n = N._normal(f)
            out.append((f, n, f.CenterOfMass.dot(n), f.BoundBox))
    return out


def _near(a, b, gap):
    return (a.XMin <= b.XMax + gap and b.XMin <= a.XMax + gap and a.YMin <= b.YMax + gap
            and b.YMin <= a.YMax + gap and a.ZMin <= b.ZMax + gap and b.ZMin <= a.ZMax + gap)


def _inside(face, p):
    return face.distToShape(Part.Vertex(p))[0] < 1e-3


def _outward(face, edge, n):
    """(Mitte der Kante, Richtung in der Ebene weg von der Beruehrflaeche)."""
    t = (edge.FirstParameter + edge.LastParameter) / 2
    p = edge.valueAt(t)
    d = edge.tangentAt(t).cross(n).normalize()
    if _inside(face, p + d * 0.05):
        d = -d
    return p, d


def _patchWeld(patch, fa, fb, n, ts, pair, r):
    """Naht an einer Beruehrflaeche. fa, fb: die beiden Flaechen (n: Normale von fa)."""
    free, flush = [], []
    for e in patch.OuterWire.Edges:
        if e.Length < 1.0:
            continue
        p, d = _outward(patch, e, n)
        q = p + d * 0.1
        on_a, on_b = _inside(fa, q), _inside(fb, q - n * (q - fb.CenterOfMass).dot(n))
        (free if on_a != on_b else flush).append((e, p, d, on_a))
    t = min(ts)
    if free:
        longest = max(free, key=lambda x: x[0].Length)
        length = longest[0].Length
        # gleich lange, parallele Kante gegenueber: beidseitige Kehlnaht
        across = [x for x in free if x[0] is not longest[0] and abs(x[0].Length - length) < 0.05 * length
                  and x[2].dot(longest[2]) < -0.99]
        circle = len(patch.OuterWire.Edges) == 1
        rest = sum(x[0].Length for x in free)
        depth = min(_extent(patch, longest[0], n))
        slim = any(abs(depth - x) < 0.2 * x for x in ts) or depth < 1.6 * t
        around = not flush and (circle or not slim)  # Profile und Rohre ringsum, Rippen beidseitig
        if around:
            length = rest
        return Weld("fillet", longest[1], throat(t, r), length, 2 if across and not around else 1, around, pair, longest[2])
    if not flush:
        return None
    longest = max(flush, key=lambda x: x[0].Length)
    depth = min(_extent(patch, longest[0], n))
    around = len(patch.OuterWire.Edges) == 1 or depth > 3 * t  # Profil- oder Rohrstoss
    length = sum(x[0].Length for x in flush) if around else longest[0].Length
    size = round(min(depth, t) if not around else t, 1)
    return Weld("square" if size <= 4 else "vee", longest[1], size, length, 1, around, pair, longest[2])


def _extent(face, edge, n):
    """Ausdehnung der Flaeche laengs und quer zur Kante."""
    t = edge.tangentAt((edge.FirstParameter + edge.LastParameter) / 2)
    q = t.cross(n)
    pts = [p for e in face.OuterWire.Edges for p in e.discretize(8)]
    out = []
    for d in (t, q):
        vals = [p.dot(d) for p in pts]
        out.append(max(vals) - min(vals))
    return out


def find(solids, r):
    """solids: [Koerper je Teil] -> [Weld]. Gleiche Naehte desselben Paars einmal."""
    planes = [[_planes(s) for s in part.Solids] for part in solids]
    out = []
    for i in range(len(solids)):
        for j in range(i + 1, len(solids)):
            if not _near(solids[i].BoundBox, solids[j].BoundBox, GAP):
                continue
            for si, pi in zip(solids[i].Solids, planes[i]):
                for sj, pj in zip(solids[j].Solids, planes[j]):
                    out += _pair(si, pi, sj, pj, (i, j), r)
    return out


def _pair(sa, pa, sb, pb, pair, r):
    out, t = [], None
    for fa, na, da, ba in pa:
        for fb, nb, db, bb in pb:
            if na.dot(nb) > -1 + 1e-4 or abs(da + db) > GAP or not _near(ba, bb, GAP):
                continue
            other = fb
            shift = da + db
            if abs(shift) > 1e-7:  # kleiner Spalt: Gegenflaeche auf die Ebene schieben
                other = fb.translated(na * shift)
            try:
                common = fa.common(other)
            except Exception:
                continue
            for patch in common.Faces:
                if patch.Area < MIN_AREA:
                    continue
                if t is None:
                    t = thickness(sa, pa), thickness(sb, pb)
                w = _patchWeld(patch, fa, fb, na, t, pair, r)
                if w is not None:
                    out.append(w)
    return out


def merge(welds, keyOf):
    """Gleiche Naehte an gleichen Teilen zusammenfassen; keyOf(Index) -> Position des Teils."""
    groups = {}
    for w in welds:
        k = (w.key(), tuple(sorted(str(keyOf(i)) for i in w.parts)))
        groups.setdefault(k, []).append(w)
    out = []
    for ws in groups.values():
        ws[0].count = len(ws)
        ws[0].others = ws[1:]
        out.append(ws[0])
    return out


def texts(w, r):
    """(links vom Symbol, rechts davon, Ende der Bezugslinie)."""
    left = "a" + num(w.a, 1) if w.kind == "fillet" else num(w.a, 1)
    right = "" if w.around else num(w.length, 0)
    tail = [t for t in (r["weld_tail"], "({}x)".format(w.count) if w.count > 1 else "") if t]
    return left, right, " ".join(tail)
