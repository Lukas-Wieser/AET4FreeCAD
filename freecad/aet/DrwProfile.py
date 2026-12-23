# SPDX-License-Identifier: MIT
"""Walzprofile und Rohre am Querschnitt erkennen (reine Zahlen, ohne FreeCAD).

section() bekommt die Kontur des Querschnitts als Punktlisten und liefert Art, Masse und
Bezeichnung. Eine Normbezeichnung (z. B. HEA 200) gibt es nur, wenn Hoehe, Breite, Steg und
Flansch zur Tabelle passen; sonst stehen die gemessenen Masse in der Bezeichnung."""

import math

from .DrwRules import num

# Nennmasse in mm: Name -> (h, b, Steg, Flansch); IPE und HE nach EN 10365
_IPE = {80: (46, 3.8, 5.2), 100: (55, 4.1, 5.7), 120: (64, 4.4, 6.3), 140: (73, 4.7, 6.9),
        160: (82, 5, 7.4), 180: (91, 5.3, 8), 200: (100, 5.6, 8.5), 220: (110, 5.9, 9.2),
        240: (120, 6.2, 9.8), 270: (135, 6.6, 10.2), 300: (150, 7.1, 10.7), 330: (160, 7.5, 11.5),
        360: (170, 8, 12.7), 400: (180, 8.6, 13.5), 450: (190, 9.4, 14.6), 500: (200, 10.2, 16),
        550: (210, 11.1, 17.2), 600: (220, 12, 19)}
_HEA = {100: (96, 100, 5, 8), 120: (114, 120, 5, 8), 140: (133, 140, 5.5, 8.5), 160: (152, 160, 6, 9),
        180: (171, 180, 6, 9.5), 200: (190, 200, 6.5, 10), 220: (210, 220, 7, 11), 240: (230, 240, 7.5, 12),
        260: (250, 260, 7.5, 12.5), 280: (270, 280, 8, 13), 300: (290, 300, 8.5, 14), 320: (310, 300, 9, 15.5),
        340: (330, 300, 9.5, 16.5), 360: (350, 300, 10, 17.5), 400: (390, 300, 11, 19),
        450: (440, 300, 11.5, 21), 500: (490, 300, 12, 23), 550: (540, 300, 12.5, 24), 600: (590, 300, 13, 25),
        650: (640, 300, 13.5, 26), 700: (690, 300, 14.5, 27), 800: (790, 300, 15, 28), 900: (890, 300, 16, 30),
        1000: (990, 300, 16.5, 31)}
_HEB = {100: (6, 10), 120: (6.5, 11), 140: (7, 12), 160: (8, 13), 180: (8.5, 14), 200: (9, 15), 220: (9.5, 16),
        240: (10, 17), 260: (10, 17.5), 280: (10.5, 18), 300: (11, 19), 320: (11.5, 20.5), 340: (12, 21.5),
        360: (12.5, 22.5), 400: (13.5, 24), 450: (14, 26), 500: (14.5, 28), 550: (15, 29), 600: (15.5, 30),
        650: (16, 31), 700: (17, 32), 800: (17.5, 33), 900: (18.5, 35), 1000: (19, 36)}
_HEM = {100: (120, 106, 12, 20), 120: (140, 126, 12.5, 21), 140: (160, 146, 13, 22), 160: (180, 166, 14, 23),
        180: (200, 186, 14.5, 24), 200: (220, 206, 15, 25), 220: (240, 226, 15.5, 26), 240: (270, 248, 18, 32),
        260: (290, 268, 18, 32.5), 280: (310, 288, 18.5, 33), 300: (340, 310, 21, 39), 320: (359, 309, 21, 40),
        340: (377, 309, 21, 40), 360: (395, 308, 21, 40), 400: (432, 307, 21, 40), 450: (478, 307, 21, 40),
        500: (524, 306, 21, 40), 550: (572, 306, 21, 40), 600: (620, 305, 21, 40)}
_UPE = {80: (50, 4, 7), 100: (55, 4.5, 7.5), 120: (60, 5, 8), 140: (65, 5, 9), 160: (70, 5.5, 9.5),
        180: (75, 5.5, 10.5), 200: (80, 6, 11), 220: (85, 6.5, 12), 240: (90, 7, 12.5), 270: (95, 7.5, 13.5),
        300: (100, 9.5, 15), 330: (105, 11, 16), 360: (110, 12, 17), 400: (115, 13.5, 18)}
_UPN = {80: (45, 6), 100: (50, 6), 120: (55, 7), 140: (60, 7), 160: (65, 7.5), 180: (70, 8), 200: (75, 8.5),
        220: (80, 9), 240: (85, 9.5), 260: (90, 10), 280: (95, 10), 300: (100, 10)}

I_TABLE = [("IPE {}".format(k), (k,) + v) for k, v in _IPE.items()]
I_TABLE += [("HEA {}".format(k), v) for k, v in _HEA.items()]
I_TABLE += [("HEB {}".format(k), (k, min(k, 300)) + v) for k, v in _HEB.items()]
I_TABLE += [("HEM {}".format(k), v) for k, v in _HEM.items()]
U_TABLE = [("UPE {}".format(k), (k,) + v) for k, v in _UPE.items()]

TOL = 0.15


def _scan(loops, axis, value):
    """Laengen des Materials auf der Geraden x=value (axis 0) bzw. y=value (axis 1)."""
    hits = []
    for pts in loops:
        n = len(pts)
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            if (a[axis] <= value) != (b[axis] <= value):
                t = (value - a[axis]) / (b[axis] - a[axis])
                hits.append(a[1 - axis] + t * (b[1 - axis] - a[1 - axis]))
    hits.sort()
    return [(hits[i], hits[i + 1]) for i in range(0, len(hits) - 1, 2)]


def _box(pts):
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _area(pts):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))) / 2.0


def _round(pts):
    """Durchmesser, wenn die Punkte auf einem Kreis liegen, sonst None."""
    if len(pts) < 12:
        return None
    x0, y0, x1, y1 = _box(pts)
    c, r = ((x0 + x1) / 2, (y0 + y1) / 2), (x1 - x0) / 2
    ok = all(abs(math.hypot(p[0] - c[0], p[1] - c[1]) - r) < max(0.02 * r, 0.05) for p in pts)
    return 2 * r if ok else None


def _len(iv):
    return iv[1] - iv[0]


def _find(table, dims):
    for name, ref in table:
        if len(ref) == len(dims) and all(abs(a - b) <= TOL for a, b in zip(ref, dims)):
            return name
    return None


def _text(prefix, *dims):
    return "{} {}".format(prefix, "x".join(num(d, 1) for d in dims))


def section(loops):
    """loops: [Aussenkontur, Innenkonturen...] in mm, je Liste von (x, y).
    Ergebnis: dict(kind, name, h, b, turn); turn: Querschnitt um 90 Grad drehen, damit der
    Steg senkrecht steht (h ist dann die Hoehe). kind: I, U, L, T, RHS, CHS, bar, round, other."""
    outer = loops[0]
    x0, y0, x1, y1 = _box(outer)
    w, h = x1 - x0, y1 - y0
    d = _round(outer)
    if len(loops) == 2:
        inner = loops[1]
        di = _round(inner)
        if d and di:
            return dict(kind="CHS", name=_text("RO", d, (d - di) / 2), h=d, b=d, turn=False)
        ix0, iy0, ix1, iy1 = _box(inner)
        ts = (ix0 - x0, x1 - ix1, iy0 - y0, y1 - iy1)
        if max(ts) - min(ts) < 0.3 and _area(outer) > 0.9 * w * h:
            hi, lo = max(w, h), min(w, h)
            name = _text("QRO", hi, ts[0]) if hi - lo < TOL else _text("RRO", hi, lo, ts[0])
            return dict(kind="RHS", name=name, h=hi, b=lo, turn=w > h + TOL)
    elif len(loops) == 1:
        if d:
            return dict(kind="round", name=_text("RD", d), h=d, b=d, turn=False)
        if _area(outer) > 0.985 * w * h:
            hi, lo = max(w, h), min(w, h)
            name = _text("VKT", hi) if hi - lo < TOL else _text("FL", hi, lo)
            return dict(kind="bar", name=name, h=hi, b=lo, turn=w > h + TOL)
        for turn in (False, True):
            pts = [(p[1], p[0]) for p in outer] if turn else outer
            found = _open([pts])
            if found:
                found["turn"] = turn
                return found
    return dict(kind="other", name="", h=max(w, h), b=min(w, h), turn=w > h + TOL)


def _open(loops):
    x0, y0, x1, y1 = _box(loops[0])
    b, h = x1 - x0, y1 - y0
    mid = _scan(loops, 1, y0 + h / 2)
    left = _scan(loops, 0, x0 + 0.12 * b)
    right = _scan(loops, 0, x1 - 0.12 * b)
    # Flanschdicke bei schraegen Flanschen (UPN, INP) auf halber Breite
    quarter = _scan(loops, 0, x0 + 0.25 * b)
    if len(mid) == 1 and _len(mid[0]) < 0.5 * b:
        tw, centre = _len(mid[0]), abs((mid[0][0] + mid[0][1]) / 2 - (x0 + x1) / 2) < 0.02 * b + 0.05
        if centre and len(left) == 2 and len(right) == 2:
            tf = _len(left[0])
            if abs(tf - _len(left[1])) < 0.1:
                name = _find(I_TABLE, (h, b, tw, tf)) if abs(_len(quarter[0]) - tf) < 0.3 else None
                return dict(kind="I", name=name or _text("I", h, b, tw, tf), h=h, b=b)
        if centre and (len(left), len(right)) == (1, 1) and max(_len(left[0]), _len(right[0])) < 0.5 * h:
            return dict(kind="T", name=_text("T", h, b, tw, _len(left[0])), h=h, b=b)
        for side, far in ((left, right), (right, left)):
            at_edge = abs(mid[0][0] - x0) < 0.05 if side is left else abs(mid[0][1] - x1) < 0.05
            if not at_edge:
                continue
            if len(far) == 2 and abs(_len(far[0]) - _len(far[1])) < 0.1:
                half = _scan(loops, 0, (x0 + x1) / 2)
                name = _find(U_TABLE, (h, b, tw, _len(far[0]))) if len(half) == 2 else None
                if name is None and len(half) == 2 and _len(half[0]) - _len(far[0]) > 0.3:
                    for k, (ub, us) in _UPN.items():  # Flansche mit Neigung
                        if abs(h - k) <= TOL and abs(b - ub) <= TOL and abs(tw - us) <= TOL:
                            name = "UPN {}".format(k)
                return dict(kind="U", name=name or _text("U", h, b, tw, _len(half[0] if len(half) == 2 else far[0])),
                            h=h, b=b)
            if len(far) == 1 and _len(far[0]) < 0.5 * h:
                return dict(kind="L", name=_text("L", max(h, b), min(h, b), tw), h=h, b=b)
    return None
