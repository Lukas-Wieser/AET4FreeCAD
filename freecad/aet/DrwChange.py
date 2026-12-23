# SPDX-License-Identifier: MIT
"""Aenderungen an Zeichnungen (reines Python bis auf fingerprint).

Jede Seite merkt sich ihren Inhalt (Masse, Bohrungen, Texte) und einen Abdruck der Form. Beim
erneuten Erzeugen ergibt der Vergleich die Stellen fuer die Aenderungswolken; der Abdruck
zeigt beim Oeffnen einer Seite, ob das Bauteil inzwischen geaendert wurde."""

import math
from collections import Counter

from .DrwLayout import Box

TOL = 0.05  # mm, kleinere Unterschiede sind keine Aenderung


def fingerprint(shape):
    """Kennzahlen der Form; billig zu rechnen und unabhaengig von der Reihenfolge der Kanten."""
    pts = [v.Point for v in shape.Vertexes]
    out = [len(shape.Faces), len(shape.Edges), len(pts), sum(e.Length for e in shape.Edges)]
    for axis in range(3):
        out += [sum(p[axis] for p in pts), math.sqrt(sum(p[axis] ** 2 for p in pts))]
    return [round(x, 3) for x in out]


def differs(a, b):
    return len(a) != len(b) or any(abs(x - y) > 0.02 for x, y in zip(a, b))


# ---------- Inhalt ----------

def _dims(lay):
    """[(Schluessel, Lage, Flaeche)] der Masse einer Ansicht; Schluessel ohne Zahlenformat, Lage als
    Abstand der Mitte zu beiden Raendern."""
    out, w, h = [], lay.view.w / 2, lay.view.h / 2
    for d in lay.dims:
        k = {"DistanceX": 0, "DistanceY": 1}.get(d.kind)
        length = math.dist(d.a, d.b) if k is None else abs(d.b[k] - d.a[k])
        x, y = (d.a[0] + d.b[0]) / 2, (d.a[1] + d.b[1]) / 2
        at = [round(v, 2) for v in ((y + h, h - y) if k == 1 else (x + w, w - x))]
        out.append(("{} {:.1f} {}".format(d.kind, length, (d.text or "").split("x")[0]), at, d.box))
    return out


def _labels(lay):
    out = []
    for p in lay.labels:
        lab = p.label
        if lab.kind == "nr":  # Lochnummern verschieben sich schon durch eine neue Bohrung
            continue
        text = lab.text
        if lab.kind == "weld":
            w = lab.data
            text = "{type} {size} {length} {tail} {sides} {around}".format(**w)
        out.append(("{} {}".format(lab.kind, text), p.box))
    return out + [("bend " + t.text, t.box) for t in lay.texts if t.box is not None]


def _holes(lay):
    """Bohrungen mit ihren Abstaenden zu allen vier Seiten der Ansicht."""
    w, h = lay.view.w / 2, lay.view.h / 2
    return [[round(v, 3) for v in (x + w, w - x, y + h, h - y, a, b)] for x, y, a, b in lay.view.openings]


def _rows(table, skip):
    """[(Schluessel, Zeile)] einer Tabelle ohne die laufende Nummer in Spalte skip."""
    return [(" | ".join(str(c) for k, c in enumerate(row) if k != skip), i) for i, row in enumerate(table.rows) if i]


def content(sheet):
    """Inhalt eines Blatts zum Vergleichen, als JSON speicherbar."""
    views = {}
    for lay in sheet.views:
        views[lay.view.key] = {"dims": [[k, at] for k, at, _b in _dims(lay)], "labels": [k for k, _b in _labels(lay)],
                               "holes": _holes(lay)}
    return {"views": views, "texts": [t.text for t in sheet.texts],
            "tables": [k for t, _x, _y in sheet.tables for k, _i in _rows(t, 0)]}


def _new(items, old):
    """Eintraege, die es im alten Stand nicht (oder seltener) gab."""
    rest = Counter(old)
    for key, box in items:
        if rest[key] > 0:
            rest[key] -= 1
        elif box is not None:
            yield box


def _newDims(items, old):
    """Wie _new, gleiche Masse werden aber zuerst an gleicher Stelle gesucht."""
    old, rest = list(old), []
    for key, at, box in items:
        hit = next((o for o in old if o[0] == key and (abs(o[1][0] - at[0]) < TOL or abs(o[1][1] - at[1]) < TOL)), None)
        if hit is not None:
            old.remove(hit)
        else:
            rest.append((key, box))
    return _new(rest, [o[0] for o in old])


def _sameHole(a, b):
    return ((abs(a[0] - b[0]) < TOL or abs(a[1] - b[1]) < TOL) and (abs(a[2] - b[2]) < TOL or abs(a[3] - b[3]) < TOL)
            and abs(a[4] - b[4]) < TOL and abs(a[5] - b[5]) < TOL)


def changes(sheet, old):
    """Flaechen auf dem Blatt, die sich gegenueber dem alten Inhalt geaendert haben."""
    out = []
    for lay in sheet.views:
        was = old["views"].get(lay.view.key)
        if was is None:
            if lay.view.key != "iso":  # neue Ansicht
                out.append(Box.around(lay.x, lay.y, lay.w, lay.h))
            continue
        boxes = list(_newDims(_dims(lay), was["dims"])) + list(_new(_labels(lay), was["labels"]))
        now, before = _holes(lay), was["holes"]
        s = lay.scale
        marks = [h for h in now if not any(_sameHole(h, o) for o in before)]
        gone = [o for o in before if not any(_sameHole(h, o) for h in now)]
        # entfallene Bohrung an ihrer alten Stelle zeigen, eine verschobene nur am neuen Platz
        for h in marks:
            for o in gone:
                if abs(h[4] - o[4]) < TOL and abs(h[5] - o[5]) < TOL:
                    gone.remove(o)
                    break
        marks += [o for o in gone if o[0] < lay.view.w and o[2] < lay.view.h]
        for h in marks:
            boxes.append(Box.around(h[0] * s - lay.w / 2, h[2] * s - lay.h / 2, 2 * h[4] * s, 2 * h[5] * s))
        out += [Box(b.x0 + lay.x, b.y0 + lay.y, b.x1 + lay.x, b.y1 + lay.y) for b in boxes]
    for t in sheet.texts:
        if t.text not in old["texts"]:
            out.append(Box.around(t.x, t.y, 0.7 * t.size * len(t.text), t.size * 1.4))
    was = list(old["tables"])
    for t, x, y in sheet.tables:
        head = t.rowh if t.title else 0.0
        # etwas kleiner als die Zeile, sonst deckt die Wolke die Nachbarzeilen zu
        rows = [(k, Box.around(x + t.w / 2, y + t.h - head - (i + 0.5) * t.rowh, t.w - 5.0, 0.2)) for k, i in _rows(t, 0)]
        out += _new(rows, was)
    return merge(out)


def merge(boxes, gap=4.0):
    """Benachbarte Flaechen zusammenfassen, damit sich die Wolken nicht schneiden."""
    out = []
    for b in boxes:
        b = Box(b.x0, b.y0, b.x1, b.y1)
        while True:
            hit = next((o for o in out if o.overlap(b, gap)), None)
            if hit is None:
                break
            out.remove(hit)
            b = Box(min(b.x0, hit.x0), min(b.y0, hit.y0), max(b.x1, hit.x1), max(b.y1, hit.y1))
        out.append(b)
    return out


# ---------- Wolke ----------

PAD, BULGE = 1.2, 1.3  # Abstand zum Inhalt, Hoehe der Boegen


def cloudSvg(box, color):
    """(svg, Breite, Hoehe) einer Wolke um die Flaeche."""
    w, h = box.x1 - box.x0 + 2 * PAD, box.y1 - box.y0 + 2 * PAD
    off = BULGE + 0.4
    corners = [(off, off), (off + w, off), (off + w, off + h), (off, off + h), (off, off)]
    path = ["M{:.2f},{:.2f}".format(*corners[0])]
    for (ax, ay), (bx, by) in zip(corners, corners[1:]):
        length = math.dist((ax, ay), (bx, by))
        n = max(1, round(length / 4.0))
        step = length / n
        sag = min(BULGE, step / 2)
        r = (step * step / 4 + sag * sag) / (2 * sag)
        for i in range(1, n + 1):
            path.append("A{0:.2f},{0:.2f} 0 0 1 {1:.2f},{2:.2f}".format(r, ax + (bx - ax) * i / n, ay + (by - ay) * i / n))
    w, h = w + 2 * off, h + 2 * off
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="{0:.2f}mm" height="{1:.2f}mm" viewBox="0 0 {0:.2f} {1:.2f}">'
           '<path d="{2}Z" fill="none" stroke="{3}" stroke-width="0.35"/></svg>').format(w, h, " ".join(path), color)
    return svg, w, h
