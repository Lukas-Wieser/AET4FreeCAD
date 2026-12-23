# SPDX-License-Identifier: MIT
"""Vergleich beliebiger Koerper: deckungsgleich nach Verschieben und Drehen?

Verglichen werden je Koerper die Schwerpunkte aller Flaechen (mit Flaecheninhalt,
Volumen und Werkstoff des Koerpers) in Koordinaten um den Gesamtschwerpunkt.
"""

import bisect
import math

import FreeCAD as App


def signature(solids):
    """solids: [(Koerper, Werkstoff)] -> {"points": [[x, y, z, Volumen, Flaeche, Werkstoff]]}
    um den Gesamtschwerpunkt; None ohne Volumen."""
    # Volumen je Koerper nur einmal abfragen: OpenCascade rechnet es bei jedem Zugriff neu
    vols = [s.Volume for s, _g in solids]
    total = sum(vols)
    if not solids or total <= 0:
        return None
    c = App.Vector()
    centers = [s.CenterOfMass for s, _g in solids]
    for v, cm in zip(vols, centers):
        c += cm * (v / total)
    pts = []
    for (s, g), v, cm in zip(solids, vols, centers):
        for p, area in [(cm, 0.0)] + [(f.CenterOfMass, f.Area) for f in s.Faces]:
            d = p - c
            pts.append([round(d.x, 3), round(d.y, 3), round(d.z, 3), round(v, 2), round(area, 2), g])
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


def congruent(s1, s2, tol=0.05, grade=True):
    """Deckungsgleich nach Drehung um den Schwerpunkt (ohne Spiegelung)?"""
    tol = max(2 * tol, 0.1)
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
