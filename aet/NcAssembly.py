# SPDX-License-Identifier: MIT
"""Positionsnummern fuer Baugruppen (eigener Nummernkreis, Vorgabe B1, B2, ...).

Baugruppe = Assembly oder App::Part (keine Garnitur). Gleich sind zwei Baugruppen, wenn
ihre Koerper nach einer Verschiebung und Drehung deckungsgleich liegen: gleiche Teile in
gleicher Anzahl und gleicher Lage zueinander, gleicher Werkstoff. Garnituren, Schrauben
(Fasteners) und unsichtbare Objekte zaehlen nicht und bekommen keine Nummer.
Spiegelbildliche Baugruppen sind verschieden. Unterbaugruppen (Assembly in Assembly)
bekommen eigene Nummern; im Vergleich der Oberbaugruppe zaehlen ihre Koerper.

Verglichen werden je Koerper die Schwerpunkte aller Flaechen (mit Flaecheninhalt,
Volumen und Werkstoff des Koerpers) in Koordinaten um den Gesamtschwerpunkt.
"""

import bisect
import json
import math

import FreeCAD as App
import Part

import FstGarnitur as G
import NcExport as N
from AetI18n import tr, trf

POS_PROP = "AetAssemblyPosition"
POS_DATA_PROP = "AetAssemblyData"
META_MAX = "AetAssemblyMax"


def _linked(obj):
    """Original hinter App::Link / Assembly::AssemblyLink."""
    if obj.TypeId == "Assembly::AssemblyLink":
        return getattr(obj, "LinkedObject", None) or obj
    return N.target(obj)


def isAssembly(obj):
    t = _linked(obj)
    return (t.isDerivedFrom("Assembly::AssemblyObject") or t.TypeId == "App::Part") and not G.isGarniturPart(t)


def _skip(obj):
    if obj is None or obj.TypeId in G.SKIP_TYPES or not G._visible(obj):
        return True
    t = _linked(obj)
    return (G.isGarniturPart(t) or G.isFastener(t) or hasattr(t, "DofRole")
            or type(getattr(t, "Proxy", None)).__name__ == G.DATA_TYPE)


def walk(assembly):
    """Inhalt einer Baugruppe: ([(Objekt, Koerper im System der Baugruppe)], [Unterbaugruppen])."""
    leaves, subs = [], []

    def children(cont, frame):
        for c in G.directChildren(getattr(cont, "Group", [])):
            visit(c, frame)

    def visit(obj, frame):
        if _skip(obj):
            return
        t = _linked(obj)
        if t.isDerivedFrom("Assembly::AssemblyObject"):
            subs.append(obj)
        if t.isDerivedFrom("App::DocumentObjectGroup"):
            children(t, frame)
        elif t.isDerivedFrom("Assembly::AssemblyObject") or t.TypeId == "App::Part":
            placed = frame * obj.Placement
            if t is not obj and getattr(obj, "LinkTransform", False):
                placed = placed * t.Placement
            children(t, placed)
        else:
            if G.isLink(obj) or obj.TypeId == "App::Link":
                if getattr(obj, "ElementCount", 0):  # Link-Array: alle Elemente zusammen
                    shape = Part.getShape(obj)
                    place = frame
                else:
                    shape, place = G.localShape(obj), G.childFrame(frame, obj)
            else:
                shape, place = G.localShape(obj), G.childFrame(frame, obj)
            if shape is None or shape.isNull() or not shape.Solids:
                return
            shape = shape.copy()
            shape.Placement = place.multiply(shape.Placement)
            leaves.append((obj, shape.Solids))

    children(_linked(assembly), App.Placement())
    return leaves, subs


def signature(assembly):
    """Fingerabdruck: {"points": [[x, y, z, Volumen, Flaeche, Werkstoff]]} um den Gesamtschwerpunkt."""
    leaves, _subs = walk(assembly)
    solids = [(s, N.grade(o)) for o, ss in leaves for s in ss]
    total = sum(s.Volume for s, _g in solids)
    if not solids or total <= 0:
        raise N.NcError(trf("'{}' enthält keine Volumenkörper.", assembly.Label))
    c = App.Vector()
    for s, _g in solids:
        c += s.CenterOfMass * (s.Volume / total)
    pts = []
    for s, g in solids:
        for p, area in [(s.CenterOfMass, 0.0)] + [(f.CenterOfMass, f.Area) for f in s.Faces]:
            d = p - c
            pts.append([round(d.x, 3), round(d.y, 3), round(d.z, 3), round(s.Volume, 2), round(area, 2), g])
    return {"points": pts}


def _near(a, b, abs_tol):
    return abs(a - b) <= max(abs_tol, 1e-4 * max(abs(a), abs(b)))


def _label(p, q, grade):
    return _near(p[3], q[3], 1.0) and _near(p[4], q[4], 0.5) and (not grade or p[5] == q[5])


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _len(a):
    return math.sqrt(_dot(a, a))


def _unit(a):
    n = _len(a)
    return (a[0] / n, a[1] / n, a[2] / n)


def _coords(points, p1, p2):
    """Punkte im System (p1, p2); p2 = None: nur eine Achse (alles auf einer Geraden)."""
    e1 = _unit(p1)
    if p2 is None:
        out = []
        for p in points:
            u = _dot(p, e1)
            out.append((u, _len((p[0] - u * e1[0], p[1] - u * e1[1], p[2] - u * e1[2])), 0.0))
        return out
    e3 = _unit(_cross(e1, p2))
    e2 = _cross(e3, e1)
    return [(_dot(p, e1), _dot(p, e2), _dot(p, e3)) for p in points]


def _match(a, ca, b, cb, tol, grade):
    order = sorted(range(len(b)), key=lambda i: cb[i][0])
    xs = [cb[i][0] for i in order]
    free = [True] * len(b)
    for i, p in enumerate(a):
        x, y, z = ca[i]
        for k in range(bisect.bisect_left(xs, x - tol), bisect.bisect_right(xs, x + tol)):
            j = order[k]
            if free[j] and abs(cb[j][1] - y) <= tol and abs(cb[j][2] - z) <= tol and _label(p, b[j], grade):
                free[j] = False
                break
        else:
            return False
    return True


def sameAssembly(s1, s2, opts=None):
    """Deckungsgleich nach Drehung um den Gesamtschwerpunkt (ohne Spiegelung)?"""
    o = N.options(opts)
    tol, grade = max(2 * o["tol"], 0.1), o["grade"]
    a, b = s1["points"], s2["points"]
    if len(a) != len(b):
        return False
    r1 = max(range(len(a)), key=lambda i: _len(a[i]))
    p1 = a[r1]
    if _len(p1) <= tol:
        return _match(a, [(0.0, 0.0, 0.0)] * len(a), b, [(q[0], q[1], q[2]) for q in b], tol, grade)
    p2 = max(a, key=lambda p: _len(_cross(p1, p)))
    if _len(_cross(p1, p2)) / _len(p1) <= tol:
        p2 = None
    ca = _coords(a, p1, p2)
    for q1 in b:
        if not (_label(p1, q1, grade) and abs(_len(q1) - _len(p1)) <= tol):
            continue
        if p2 is None:
            if _match(a, ca, b, _coords(b, q1, None), tol, grade):
                return True
            continue
        dist = _len((p1[0] - p2[0], p1[1] - p2[1], p1[2] - p2[2]))
        for q2 in b:
            if (_label(p2, q2, grade) and abs(_len(q2) - _len(p2)) <= tol
                    and abs(_len((q1[0] - q2[0], q1[1] - q2[1], q1[2] - q2[2])) - dist) <= 2 * tol
                    and _len(_cross(q1, q2)) > 0
                    and _match(a, ca, b, _coords(b, q1, q2), tol, grade)):
                return True
    return False


def positionOf(obj):
    t = _linked(obj)
    return getattr(t, POS_PROP, "") or None


class _Assemblies:
    prop = POS_PROP
    meta = META_MAX

    def target(self, obj):
        return _linked(obj)

    def data(self, obj):
        return signature(obj)

    def stored(self, obj):
        t = _linked(obj)
        try:
            j = json.loads(getattr(t, POS_DATA_PROP))
            return (getattr(t, POS_PROP), j["data"], N.options(j["options"])) if getattr(t, POS_PROP) else None
        except Exception:
            return None

    def position(self, obj):
        return positionOf(obj)

    def same(self, a, b, opts):
        return sameAssembly(a, b, opts)

    def prefix(self, o):
        return o["asm_prefix"]

    def store(self, obj, pos, data, o):
        t = _linked(obj)
        for name, doc in ((POS_PROP, tr("Positionsnummer der Baugruppe (von der Nummerierung vergeben)")),
                          (POS_DATA_PROP, tr("Geometriestand bei der Vergabe (JSON)"))):
            if name not in t.PropertiesList:
                t.addProperty("App::PropertyString", name, N.POS_GROUP, doc)
        t.setPropertyStatus(POS_DATA_PROP, ["Hidden", "ReadOnly"])
        setattr(t, POS_PROP, pos)
        opt = {k: o[k] for k in ("tol", "grade")}
        setattr(t, POS_DATA_PROP, json.dumps({"data": data, "options": opt}, separators=(",", ":")))


def collect(assemblies):
    """(alle Baugruppen samt Unterbaugruppen, alle Teile darin); je Original einmal."""
    asms, parts, seen = [], [], set()

    def add(asm):
        t = _linked(asm)
        key = (t.Document.Name, t.Name)
        if key in seen:
            return
        seen.add(key)
        leaves, subs = walk(asm)
        for s in subs:
            add(s)
        asms.append(asm)  # Unterbaugruppen zuerst
        parts.extend(o for o, _s in leaves)

    for a in assemblies:
        add(a)
    return asms, parts


def numberAssemblies(assemblies, opts=None, log=None):
    """Baugruppen (samt Unterbaugruppen) nummerieren; Ergebnis wie NcExport.number()."""
    say = log or (lambda _m: None)
    return N.number(_Assemblies(), collect(assemblies)[0], N.options(opts), say)
