# SPDX-License-Identifier: MIT
"""Blattaufteilung der Zeichnungen (reines Python, ohne FreeCAD).

Eingabe sind die Ansichten aus DrwData, Ergebnis ist ein Sheet: Blattgroesse, Massstab,
Lage der Ansichten und je Ansicht die Lage aller Masse und Beschriftungen. Blattmasse in
mm, Ursprung unten links, y nach oben. Grundregel: Texte ueberdecken sich nicht; passt es
nicht, wird der Massstab kleiner oder das Blatt groesser."""

import math

from .DrwRules import SHEETS, num, scales, sheets

FRAME = (20.0, 10.0, 10.0, 10.0)  # Rand links, unten, rechts, oben (ISO 5457)
TITLE = (180.0, 46.0)  # Schriftfeld unten rechts
GAP = 8.0  # erste Masslinie bis Ansicht
ISO_MIN = 28.0


def textWidth(text, size):
    return 0.66 * size * max(len(text or ""), 1)


def dimWidth(text, size, r):
    """Breite eines Masstextes. Die Schrift der Masse stammt aus den TechDraw-Einstellungen;
    mit Oberflaeche ist sie ausgemessen (r["metrics"], siehe DrwSheet.prepare)."""
    metrics = r.get("metrics")
    return metrics(text, size)[0] if metrics else textWidth(text, size)


def grouped(coords, group=True):
    """Abschnitte einer Kette [(a, b, Anzahl)]; ab drei gleiche Abstaende zusammen."""
    segs = [[a, b, 1] for a, b in zip(coords, coords[1:])]
    if not group:
        return [tuple(s) for s in segs]
    out, i = [], 0
    while i < len(segs):
        j, step = i, segs[i][1] - segs[i][0]
        while j + 1 < len(segs) and abs((segs[j + 1][1] - segs[j + 1][0]) - step) < 0.05:
            j += 1
        if j - i >= 2:
            out.append((segs[i][0], segs[j][1], j - i + 1))
            i = j + 1
        else:
            out.append(tuple(segs[i]))
            i += 1
    return out


class Box:
    """Rechteck x0, y0, x1, y1."""

    __slots__ = ("x0", "y0", "x1", "y1")

    def __init__(self, x0, y0, x1, y1):
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1

    @classmethod
    def around(cls, x, y, w, h):
        return cls(x - w / 2, y - h / 2, x + w / 2, y + h / 2)

    def overlap(self, o, gap=0.0):
        w = min(self.x1, o.x1) - max(self.x0, o.x0) + gap
        h = min(self.y1, o.y1) - max(self.y0, o.y0) + gap
        return w * h if w > 0 and h > 0 else 0.0

    def hitsLine(self, p, q):
        """Schneidet die Strecke p-q das Rechteck?"""
        t0, t1 = 0.0, 1.0
        dx, dy = q[0] - p[0], q[1] - p[1]
        for d, a, b in ((dx, self.x0 - p[0], self.x1 - p[0]), (dy, self.y0 - p[1], self.y1 - p[1])):
            if abs(d) < 1e-12:
                if a > 0 or b < 0:
                    return False
                continue
            lo, hi = sorted((a / d, b / d))
            t0, t1 = max(t0, lo), min(t1, hi)
        return t0 <= t1


class PlacedDim:
    def __init__(self, kind, a, b, x, y, text=None):
        self.kind, self.a, self.b, self.x, self.y, self.text = kind, a, b, x, y, text
        self.box = None  # Flaeche des Texts, wie bei den anderen Placed-Klassen


class PlacedLabel:
    def __init__(self, label, x, y, kink=None):
        self.label, self.x, self.y, self.kink = label, x, y, kink
        self.box = None


class PlacedText:
    def __init__(self, text, x, y, angle=0.0, size=3.5, color=None):
        self.text, self.x, self.y, self.angle, self.size, self.color = text, x, y, angle, size, color
        self.box = None


class ViewLayout:
    """Eine Ansicht im Massstab mit Massen und Beschriftungen; Lage relativ zur Ansichtsmitte."""

    def __init__(self, view, scale, r):
        self.view, self.scale, self.r = view, scale, r
        self.w, self.h = view.w * scale, view.h * scale
        self.dims, self.labels, self.texts = [], [], []
        self.boxes = []  # belegte Flaechen (Texte)
        self.segs = []  # Masslinien
        self.thin = []  # Masshilfslinien, Mittellinien
        self.ext = {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0}
        self.lanes = 0  # groesste Zahl gestaffelter Masslinien einer Kette
        self.x = self.y = 0.0  # Lage auf dem Blatt
        for p, q in view.lines:
            p, q = self._pt(p), self._pt(q)
            length = math.dist(p, q) or 1.0
            ex, ey = 1.5 * (q[0] - p[0]) / length, 1.5 * (q[1] - p[1]) / length
            self.thin.append(((p[0] - ex, p[1] - ey), (q[0] + ex, q[1] + ey)))
        self._aligned()
        self._chains()
        self._bends()
        self._near()
        self._ring()
        if view.caption:
            size = r["text_size"] + 0.5
            y = self.h / 2 + self.ext["top"] + size + 1
            self.texts.append(PlacedText(view.caption, 0.0, y, 0.0, size, r["caption_color"]))
            self._claim(Box.around(0.0, y, textWidth(view.caption, size), size * 1.4))

    # Rand um die Ansicht vergroessern, bis die Flaeche hineinpasst
    def _claim(self, box, gap=1.0):
        self.boxes.append(box)
        self.ext["left"] = max(self.ext["left"], -self.w / 2 - box.x0 + gap)
        self.ext["right"] = max(self.ext["right"], box.x1 - self.w / 2 + gap)
        self.ext["bottom"] = max(self.ext["bottom"], -self.h / 2 - box.y0 + gap)
        self.ext["top"] = max(self.ext["top"], box.y1 - self.h / 2 + gap)

    def _pt(self, p):
        return p[0] * self.scale, p[1] * self.scale

    def _aligned(self):
        size = self.r["text_size"]
        for d in self.view.aligned:
            a, b = self._pt(d.a), self._pt(d.b)
            length = math.dist(d.a, d.b)
            u = ((d.b[0] - d.a[0]) / length, (d.b[1] - d.a[1]) / length)
            tw = dimWidth(num(length, self.r["decimals"]), size, self.r)
            box = None
            along = 0.0
            if length * self.scale < tw + 1.5:  # zu schmal: Text neben dem Mass
                along = (length * self.scale + tw) / 2 + 3.5
                if u[1] < -1e-4 or (abs(u[1]) < 1e-4 and u[0] < 0):
                    along = -along
            for step in range(5):
                off = GAP + step * (size + 3.5)
                x = (a[0] + b[0]) / 2 + d.out[0] * off + u[0] * along
                y = (a[1] + b[1]) / 2 + d.out[1] * off + u[1] * along
                box = Box.around(x, y, abs(u[0]) * tw + abs(u[1]) * size * 1.3, abs(u[1]) * tw + abs(u[0]) * size * 1.3)
                if not any(box.overlap(o, 0.5) for o in self.boxes):
                    break
            kind = "DistanceX" if abs(u[1]) < 1e-4 else "DistanceY" if abs(u[0]) < 1e-4 else "Distance"
            self.dims.append(PlacedDim(kind, d.a, d.b, x, y))
            self.dims[-1].box = box
            self._claim(box)

    def _chains(self):
        r, size = self.r, self.r["text_size"]
        step = size + 3.5
        for side in ("bottom", "top", "left", "right"):
            chains = [c for c in self.view.chains if c.side == side]
            if not chains:
                continue
            axis = 0 if side in ("bottom", "top") else 1
            sign = -1 if side in ("bottom", "left") else 1
            half = (self.h if axis == 0 else self.w) / 2
            # hinter die Masse, die schon dort stehen
            off = half + max(GAP, self.ext[side] + (size + 2.5 if self.ext[side] else 0.0))
            for c in sorted(chains, key=lambda c: c.total):
                base = r["dim_mode"] == "base" and not c.total
                pts = {round(p[axis], 4): p for p in c.points}
                coords = sorted(pts)
                if base:
                    segs = [(coords[0], b, 1) for b in coords[1:]]
                else:
                    segs = grouped(coords, r["dim_group"])
                lanes = []
                for i, (a, b, n) in enumerate(segs):
                    text = num(b - a, r["decimals"])
                    if n > 1:
                        text = "{}x{} ({})".format(n, num((b - a) / n, r["decimals"]), text)
                    width = dimWidth(text, size, r) + 1.5
                    mid = (a + b) / 2 * self.scale
                    room = (b - a) * self.scale
                    if not base and room < width:
                        # zu schmal: am Anfang und Ende der Kette steht der Text daneben
                        if i == len(segs) - 1:
                            mid = b * self.scale + width / 2 + 3.0
                        elif i == 0:
                            mid = a * self.scale - width / 2 - 3.0
                    span = (mid - width / 2, mid + width / 2)
                    if base:
                        span = (a * self.scale - 2, b * self.scale + 2)
                    for k, used in enumerate(lanes):
                        if all(span[1] <= s[0] or span[0] >= s[1] for s in used):
                            break
                    else:
                        k = len(lanes)
                        lanes.append([])
                    lanes[k].append(span)
                    pos = sign * (off + k * step)
                    textpos = pos + (size / 2 + 0.8 if axis == 0 else -(size / 2 + 0.8))
                    xy = (mid, textpos) if axis == 0 else (textpos, mid)
                    self.dims.append(PlacedDim("DistanceX" if axis == 0 else "DistanceY", pts[a], pts[b],
                                               xy[0], xy[1], text if n > 1 else None))
                    box = Box.around(xy[0], xy[1], width if axis == 0 else size * 1.3, size * 1.3 if axis == 0 else width)
                    self.dims[-1].box = box
                    self._claim(box, 1.5)
                    lo, hi = a * self.scale, b * self.scale
                    self.segs.append(((lo, pos), (hi, pos)) if axis == 0 else ((pos, lo), (pos, hi)))
                    for q in (pts[a], pts[b]):
                        q = self._pt(q)
                        line = (q, (q[0], pos) if axis == 0 else (pos, q[1]))
                        if line not in self.thin:
                            self.thin.append(line)
                if not base:
                    self.lanes = max(self.lanes, len(lanes))
                off += max(len(lanes), 1) * step + 1.0
                self.ext[side] = max(self.ext[side], off - step - half + 2.0)

    def _bends(self):
        """Text laengs der Biegelinie, dort wo keine Bohrung und kein anderer Text steht."""
        size = max(2.5, self.r["text_size"] - 0.5)
        for p, q, text in self.view.bends:
            a, b = self._pt(p), self._pt(q)
            length = math.dist(a, b)
            if length < 1e-6:
                continue
            if b[0] < a[0] - 1e-6 or (abs(b[0] - a[0]) < 1e-6 and b[1] < a[1]):
                a, b = b, a
            u = ((b[0] - a[0]) / length, (b[1] - a[1]) / length)
            nrm = (-u[1], u[0])
            tw = textWidth(text, size)
            best = None
            for t in (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8, 0.1, 0.9):
                for s, more in ((1, 0.0), (-1, 0.0), (1, 2.5), (-1, 2.5), (1, 5.0), (-1, 5.0)):
                    o = size / 2 + 1.0 + more
                    x = a[0] + u[0] * length * t + nrm[0] * o * s
                    y = a[1] + u[1] * length * t + nrm[1] * o * s
                    box = Box.around(x, y, abs(u[0]) * tw + abs(u[1]) * size * 1.3, abs(u[1]) * tw + abs(u[0]) * size * 1.3)
                    cost = self._cost(box) + abs(t - 0.5) + (0.2 if s < 0 else 0) + more
                    if tw > length:
                        cost += 5
                    if abs(x) > self.w / 2 or abs(y) > self.h / 2:
                        cost += 10
                    if best is None or cost < best[0]:
                        best = (cost, x, y, box)
            _c, x, y, box = best
            self.texts.append(PlacedText(text, x, y, math.degrees(math.atan2(u[1], u[0])), size,
                                         self.r["bend_text_color"]))
            self.texts[-1].box = box
            self._claim(box)

    def _cost(self, box, own=None):
        c = 0.0
        for b in self.boxes:
            if box.overlap(b, 0.8):
                c += 200 + box.overlap(b)
        for p, q in self.segs:
            if box.hitsLine(p, q):
                c += 40
        for p, q in self.thin:
            if box.hitsLine(p, q):
                c += 15
        for x, y, a, b in self.view.openings:
            x, y, a, b = x * self.scale, y * self.scale, a * self.scale, b * self.scale
            if own is None or math.dist(own, (x, y)) > 1e-6:
                part = box.overlap(Box(x - a, y - b, x + a, y + b))
                if part:
                    c += 60 + part
        for p, q, _t in self.view.bends:
            if box.hitsLine(self._pt(p), self._pt(q)):
                c += 25
        w, h = self.view.w / 2, self.view.h / 2
        frame = [((-w, -h), (w, -h)), ((w, -h), (w, h)), ((w, h), (-w, h)), ((-w, h), (-w, -h))]
        for p, q in self.view.contour or frame:
            if box.hitsLine(self._pt(p), self._pt(q)):
                c += 30
        return c

    def _near(self):
        """Durchmesser, Radien und Hinweise in der Naehe ihres Ortes."""
        size = self.r["text_size"]
        for lab in self.view.labels:
            if lab.kind in ("pos", "weld"):
                continue
            ax, ay = self._pt(lab.at)
            rad = lab.r * self.scale
            if lab.kind == "nr":
                s, best = 2.5, None
                w = textWidth(lab.text, s)
                for dist in (0.6, 2.0, 4.0):
                    for i, (cx, cy) in enumerate(((1, 1), (-1, 1), (1, -1), (-1, -1), (0, 1), (0, -1), (1, 0), (-1, 0))):
                        x, y = ax + cx * (rad + w / 2 + dist), ay + cy * (rad + s / 2 + dist)
                        box = Box.around(x, y, w, s)
                        cost = self._cost(Box.around(x, y, w + 0.8, s + 0.8), (ax, ay)) + dist + 0.1 * i
                        if best is None or cost < best[0]:
                            best = (cost, x, y, box)
                self.labels.append(PlacedLabel(lab, best[1], best[2]))
                self._claim(best[3])
                continue
            tw = dimWidth(lab.text, size, self.r)
            dim = lab.kind in ("dia", "rad")
            # TechDraw zeichnet den Masstext auf einer waagrechten Linie, die der Pfeil an ihrem
            # Ende trifft; bei Hinweisen trifft er den Text auf halber Hoehe
            up, gap = (size / 2 + 1.05, 0.9) if dim else (0.0, 2.0)
            best = None
            for i, spot in enumerate(_spread(lab.spots)):
                ax, ay = self._pt(spot[0])
                own = (ax, ay) if lab.kind == "dia" else None
                for deg, bad in _ANGLES:
                    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
                    start = rad if lab.kind == "dia" else 0.0
                    if lab.kind == "rad" and spot[1]:  # Pfeil von aussen auf den Bogen
                        out = (spot[0][0] - spot[1][0], spot[0][1] - spot[1][1])
                        if out[0] * c + out[1] * s < 0.5 * math.hypot(*out):
                            bad += 40.0
                    tail = (ax - c * (rad + 5.5), ay - s * (rad + 5.5)) if lab.kind == "dia" else (ax, ay)
                    for dist in (6.0, 9.0, 13.0, 18.0, 25.0, 34.0, 45.0):
                        cost = dist + bad + 0.3 * i
                        if best is not None and cost >= best[0]:
                            break
                        kx, ky = ax + c * (start + dist), ay + s * (start + dist)
                        x, y = kx + (tw / 2 + gap) * (1 if c > 0 else -1), ky + up
                        box = Box.around(x, y, tw + 2 * gap, size * 1.4)
                        if dim and self._between(box):
                            cost += 25.0
                        elif dim and (box.x0 < -self.w / 2 or box.x1 > self.w / 2):
                            cost += 10.0  # lieber im Teil als zwischen seinen seitlichen Massen
                        cost += self._leader(tail, (kx, ky), (ax, ay))
                        if best is not None and cost >= best[0]:
                            continue
                        cost += self._cost(Box(box.x0 - 0.8, box.y0 - (1.8 if dim else 0.8), box.x1 + 0.8, box.y1 + 0.8), own)
                        if best is None or cost < best[0]:
                            best = (cost, x, y, box, (kx, ky), spot, tail)
            _c, x, y, box, kink, spot, tail = best
            self.labels.append(PlacedLabel(lab.on(spot), x, y, kink))
            self.labels[-1].box = box
            self.segs.append((tail, kink))
            self._claim(box)

    def _between(self, box):
        """Liegt der Text im schmalen Streifen zwischen Ober-/Unterkante und den Massen?"""
        w, h = self.w / 2, self.h / 2
        return box.x1 > -w and box.x0 < w and (
            h < box.y1 < h + self.ext["top"] or -h - self.ext["bottom"] < box.y0 < -h)

    def _leader(self, p, q, at):
        """Kosten einer Bezugslinie p-q: gekreuzte Texte, Masse und Kanten, flache Schnitte teuer.
        at: beschrifteter Punkt, Linien durch ihn zaehlen nicht."""
        cost = 80.0 * sum(b.hitsLine(p, q) for b in self.boxes)
        cost += 30.0 * sum(_crossing(p, q, a, b) for a, b in self.segs)
        cost += 6.0 * sum(_crossing(p, q, a, b) for a, b in self.thin if _off(at, a, b) > 0.05)
        for x, y, a, b in self.view.openings:
            x, y, a, b = x * self.scale, y * self.scale, a * self.scale, b * self.scale
            if abs(at[0] - x) > a + 0.05 or abs(at[1] - y) > b + 0.05:
                cost += 25.0 * Box(x - a, y - b, x + a, y + b).hitsLine(p, q)
        for edge in self.view.contour + [(a, b) for a, b, _t in self.view.bends]:
            a, b = self._pt(edge[0]), self._pt(edge[1])
            if _off(at, a, b) > 0.05 and _crossing(p, q, a, b):
                u, v = (q[0] - p[0], q[1] - p[1]), (b[0] - a[0], b[1] - a[1])
                sine = abs(u[0] * v[1] - u[1] * v[0]) / (math.hypot(*u) * math.hypot(*v))
                cost += 8.0 if sine > 0.6 else 40.0
        return cost

    def _ring(self):
        """Positionsnummern und Schweisssymbole ausserhalb der Ansicht: erst einzeln den besten
        Platz, dann reihum nachbessern und paarweise tauschen, bis sich keine Linien kreuzen."""
        labs = [lab for lab in self.view.labels if lab.kind in ("pos", "weld")]
        if not labs:
            return
        ext = dict(self.ext)
        labs.sort(key=lambda lab: (lab.kind != "pos", lab.at[0], -lab.at[1]))
        plans = [_Plan(self, lab, ext) for lab in labs]
        for plan in plans:
            plan.foreign = [self._pt(at) for o in labs if o is not plan.lab for at, _d in o.spots]
        best = None
        orders = (lambda p: 0, lambda p: -p.lab.at[1], lambda p: p.lab.at[1], lambda p: -p.lab.at[0])
        for order in orders:  # bleibt etwas haengen, hilft oft eine andere Reihenfolge beim Setzen
            conflicts = _settle(sorted(plans, key=lambda p: (p.weld, order(p))))
            if best is None or conflicts < best[0]:
                best = (conflicts, [p.at for p in plans])
            if not conflicts:
                break
        for plan, at in zip(plans, best[1]):
            plan.at = at
        for plan in plans:
            _c, x, y, end, spot = plan.at
            self.labels.append(PlacedLabel(plan.lab.on(spot), x, y, end))
            self.labels[-1].box = plan.box
            self._claim(plan.box)

    def margins(self):
        e = self.ext
        return e["left"], e["bottom"], e["right"], e["top"]


# Richtungen der Bezugslinien mit Aufschlag: 45 bis 60 Grad liest sich am besten
_ANGLES = [(d if c > 0 else 180 - d, bad + (0.0 if c > 0 else 0.3) + (0.0 if d > 0 else 0.2))
           for a, bad in ((45, 0.0), (60, 0.0), (30, 8.0), (75, 8.0)) for d in (a, -a) for c in (1, -1)]


def _spread(spots, most=12):
    """Hoechstens so viele Stellen, gleichmaessig ueber die Liste verteilt."""
    if len(spots) <= most:
        return spots
    return [spots[round(i * (len(spots) - 1) / (most - 1))] for i in range(most)]


def _off(p, a, b):
    """Abstand eines Punkts von der Strecke a-b."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy or 1.0)
    t = min(1.0, max(0.0, t))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


KINK = 3.0  # waagrechtes Stueck der Bezugslinie an einer Positionsnummer


class _Plan:
    """Eine Beschriftung ausserhalb der Ansicht mit ihren moeglichen Plaetzen."""

    def __init__(self, view, lab, ext):
        self.view, self.lab, self.weld = view, lab, lab.kind == "weld"
        size, place = view.r["text_size"], view.r["balloon_place"]
        if self.weld:
            self.w, self.h = lab.data["width"] + lab.data["tailwidth"], 14.0
        else:
            self.w = self.h = max(9.0, textWidth(lab.text, size) + 4.0)
        w, h = self.w, self.h
        top, bottom = view.h / 2 + ext["top"] + h / 2 + 5, -view.h / 2 - ext["bottom"] - h / 2 - 5
        right, left = view.w / 2 + ext["right"] + w / 2 + 6, -view.w / 2 - ext["left"] - w / 2 - 6
        sides = ("top", "right", "bottom", "left")
        if not self.weld:
            sides = {"top": ("top",), "side": ("right",)}.get(place, sides)
        grid = []
        for ring in range(4):
            o = ring * (h + 4)
            for side in sides:
                if side in ("top", "bottom"):
                    y = top + o if side == "top" else bottom - o
                    grid += [(left + 3 * i, y, ring) for i in range(int((right - left) / 3) + 1)]
                else:
                    x = right + o if side == "right" else left - o
                    grid += [(x, bottom + 3 * i, ring) for i in range(int((top - bottom) / 3) + 1)]
        cand = []
        for i, spot in enumerate(lab.spots):
            a = view._pt(spot[0])
            for x, y, ring in grid:
                end = self._end(a, x, y)
                cand.append((math.dist(a, end) + 25 * ring + 2 * i + self._shape(a, x, y, end), x, y, end, spot))
        cand.sort(key=lambda c: c[0])
        self.cand, self.fixed, self.at, self.foreign = cand, {}, None, []

    def _end(self, a, x, y):
        """Ende der Bezugslinie am Symbol; sie geht von der Seite aus, die dem Teil naeher liegt."""
        if self.weld:
            return (x - self.w / 2, y) if a[0] < x else (x + self.w / 2, y)
        return x + (self.w / 2 + KINK) * (1 if x < a[0] else -1), y

    def _shape(self, a, x, y, end):
        """Aufschlag fuer unschoene Bezugslinien."""
        dx, dy = abs(a[0] - end[0]), abs(a[1] - end[1])
        if self.weld:  # laeuft sie nach innen, streicht sie die eigene Nahtdicke durch
            return 60.0 if abs(a[0] - x) < self.w / 2 and dx * self.h / 2 > 2.0 * dy else 0.0
        back = max(0.0, self.w / 2 + KINK - abs(a[0] - x))  # knickt unter die Nummer zurueck
        flat = 15.0 if dx > 3.0 * dy and abs(y) > self.view.h / 2 else 0.0
        return (10.0 + 2.0 * back if back > 0.5 else 0.0) + flat

    def boxAt(self, x, y):
        return Box.around(x, y, self.w, self.h)

    @property
    def box(self):
        return self.boxAt(self.at[1], self.at[2])

    @property
    def line(self):
        return self.view._pt(self.at[4][0]), self.at[3]

    def cost(self, c, others):
        """Kosten eines Platzes c neben den schon gesetzten Beschriftungen."""
        _base, x, y, end, spot = c
        box, a = self.boxAt(x, y), self.view._pt(spot[0])
        key = (x, y, spot[0])
        if key not in self.fixed:
            v = self.view
            f = 400.0 * sum(box.overlap(b, 1.0) > 0 for b in v.boxes)
            f += 80.0 * sum(b.hitsLine(a, end) for b in v.boxes)
            if not self.weld and any(math.dist(a, q) < 6.0 for q in self.foreign):
                f += 20.0  # neben einem anderen Teil waere die Zuordnung unklar
            self.fixed[key] = c[0] + f + 8.0 * sum(_crossing(a, end, p, q) for p, q in v.segs)
        cost = self.fixed[key]
        for o in others:
            ob, (oa, oe) = o.box, o.line
            if box.overlap(ob, 2.0):
                cost += 5000.0
            elif box.overlap(ob, 6.0):
                cost += 8.0
            if _crossing(a, end, oa, oe):
                cost += 300.0
            if ob.hitsLine(a, end):
                cost += 300.0
            if box.hitsLine(oa, oe):
                cost += 300.0
            if abs(y - o.at[2]) < 1.0 and abs(a[0] - oa[0]) > 1.0 and (a[0] < oa[0]) != (x < o.at[1]):
                cost += 60.0  # in einer Reihe anders geordnet als die Teile
            if math.dist(a, oa) < 5.0:  # zwei Pfeile auf fast demselben Punkt
                cost += 25.0
        return cost

    def conflict(self, o):
        """Stoeren sich zwei gesetzte Beschriftungen?"""
        return (self.box.overlap(o.box, 2.0) > 0 or _crossing(*self.line, *o.line)
                or o.box.hitsLine(*self.line) or self.box.hitsLine(*o.line))

    def choose(self, others):
        """Besten Platz waehlen; True, wenn er sich verbessert hat."""
        best = (self.cost(self.at, others) - 0.5, self.at) if self.at else None
        old = self.at
        for c in self.cand:
            if best is not None and c[0] >= best[0]:
                break
            cost = self.cost(c, others)
            if best is None or cost < best[0]:
                best = (cost, c)
        self.at = best[1]
        return self.at is not old


def _settle(plans):
    """Alle Plaetze bestimmen und nachbessern. Liefert die Zahl der verbliebenen Konflikte."""
    done = []
    for plan in plans:
        plan.at = None
        plan.choose(done)
        done.append(plan)
    for _round in range(4):
        changed = False
        for plan in plans:
            changed = plan.choose([o for o in plans if o is not plan]) or changed
        for i, one in enumerate(plans):
            for two in plans[i + 1:]:
                changed = _swap(one, two, plans) or changed
        if not changed:
            break
    return sum(one.conflict(two) for i, one in enumerate(plans) for two in plans[i + 1:])


def _swap(one, two, plans):
    """Zwei gleich grosse Beschriftungen tauschen ihre Plaetze, wenn es dadurch besser wird."""
    if one.weld or two.weld or one.w != two.w:
        return False
    a, b = one.at, two.at
    rest = [p for p in plans if p is not one and p is not two]
    before = one.cost(a, rest + [two]) + two.cost(b, rest)
    na = min((c for c in one.cand if c[1] == b[1] and c[2] == b[2]), key=lambda c: c[0], default=None)
    nb = min((c for c in two.cand if c[1] == a[1] and c[2] == a[2]), key=lambda c: c[0], default=None)
    if na is None or nb is None:
        return False
    one.at, two.at = na, nb
    if one.cost(na, rest + [two]) + two.cost(nb, rest) < before - 0.5:
        return True
    one.at, two.at = a, b
    return False


def _crossing(p1, p2, q1, q2):
    def side(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    return side(p1, p2, q1) * side(p1, p2, q2) < 0 and side(q1, q2, p1) * side(q1, q2, p2) < 0


class Block:
    """Zusammengehoerige Ansichten (oder eine Tabelle), auf dem Blatt als Ganzes verschoben."""

    def __init__(self, w, h, items):
        self.w, self.h, self.items = w, h, items  # items: [(Objekt, dx, dy)] ab der unteren linken Ecke
        self.x = self.y = 0.0

    def box(self, gap=0.0):
        return Box(self.x - gap / 2, self.y - gap / 2, self.x + self.w + gap / 2, self.y + self.h + gap / 2)


GAP_VIEWS = 6.0


def orthoBlock(layouts, third, header=None):
    """Vorderansicht mit ihren Projektionen: Methode 3 zeigt die Draufsicht oben, Methode 1
    unten. header: (Text, Groesse, "top"/"bottom") fuer die Bezeichnung des Teils."""
    by = {v.view.key: v for v in layouts}
    above, below = ("top", "bottom") if third else ("bottom", "top")
    grid = {}
    main = by.get("front") or layouts[0]
    grid[(0, 0)] = main
    for key, cell in ((above, (0, 1)), (below, (0, -1)), ("right", (1, 0)), ("back", (2, 0))):
        if key in by and by[key] is not main:
            grid[cell] = by[key]
    cols, rows = sorted({c for c, _r in grid}), sorted({r for _c, r in grid})
    x, xs = 0.0, {}
    for c in cols:
        vs = [v for (cc, _r), v in grid.items() if cc == c]
        lm = max(v.margins()[0] + v.w / 2 for v in vs)
        rm = max(v.margins()[2] + v.w / 2 for v in vs)
        xs[c] = x + lm
        x += lm + rm + GAP_VIEWS
    y, ys = 0.0, {}
    for q in rows:
        vs = [v for (_c, rr), v in grid.items() if rr == q]
        bm = max(v.margins()[1] + v.h / 2 for v in vs)
        tm = max(v.margins()[3] + v.h / 2 for v in vs)
        ys[q] = y + bm
        y += bm + tm + GAP_VIEWS
    w, h = x - GAP_VIEWS, y - GAP_VIEWS
    items = [(v, xs[c], ys[q]) for (c, q), v in grid.items()]
    if header:
        text, size, place = header
        tw = textWidth(text, size)
        shift = max(0.0, (tw - w) / 2)
        w = max(w, tw)
        up = size + 4 if place == "bottom" else 0.0
        items = [(v, a + shift, b + up) for v, a, b in items]
        h += size + 4
        items.append((PlacedText(text, 0, 0, 0.0, size), w / 2, size / 2 if place == "bottom" else h - size / 2))
    return Block(w, h, items)


class Sheet:
    def __init__(self, size, scale, scale_text):
        self.size, self.scale, self.scale_text = size, scale, scale_text
        self.width, self.height = SHEETS[size]
        self.blocks = []
        self.views = []  # [ViewLayout] mit x, y auf dem Blatt
        self.texts = []  # [PlacedText]
        self.tables = []  # [(Table, x, y)] linke untere Ecke
        self.dropped = False


class Table:
    """Tabelle; Spaltenbreiten aus dem laengsten Text."""

    def __init__(self, rows, size=2.8, title=""):
        self.rows, self.size, self.title = rows, size, title
        n = max(len(row) for row in rows)
        self.cols = [max(textWidth(str(row[i]), size) for row in rows if i < len(row)) + 3.0 for i in range(n)]
        self.rowh = size * 1.75
        self.w = sum(self.cols)
        self.h = self.rowh * len(rows) + (self.rowh if title else 0.0)


def _place(blocks, free, gap):
    """Bloecke in die freien Rechtecke legen (oben links zuerst); False, wenn einer nicht passt."""
    free = list(free)
    for b in blocks:
        w, h = b.w + gap, b.h + gap
        fits = [f for f in free if f.x1 - f.x0 >= w - 1e-6 and f.y1 - f.y0 >= h - 1e-6]
        if not fits:
            return False
        f = max(fits, key=lambda f: (round(f.y1, 1), -f.x0))
        b.x, b.y = f.x0 + gap / 2, f.y1 - h + gap / 2
        used = Box(f.x0, f.y1 - h, f.x0 + w, f.y1)
        nxt = []
        for f in free:
            if not f.overlap(used):
                nxt.append(f)
                continue
            for cut in (Box(f.x0, f.y0, used.x0, f.y1), Box(used.x1, f.y0, f.x1, f.y1),
                        Box(f.x0, f.y0, f.x1, used.y0), Box(f.x0, used.y1, f.x1, f.y1)):
                if cut.x1 - cut.x0 > 5 and cut.y1 - cut.y0 > 5:
                    nxt.append(cut)
        free = [a for i, a in enumerate(nxt) if not any(
            j != i and b.x0 <= a.x0 and b.y0 <= a.y0 and b.x1 >= a.x1 and b.y1 >= a.y1
            and (j < i or (b.x0, b.y0, b.x1, b.y1) != (a.x0, a.y0, a.x1, a.y1)) for j, b in enumerate(nxt))]
    return free if free else [Box(0, 0, 0, 0)]


def _centre(blocks, free):
    """Alle Bloecke gemeinsam mittig in den freien Platz schieben."""
    def room(dx, dy):
        for k in range(1, 800):
            for b in blocks:
                m = (b.x + dx * k, b.y + dy * k, b.x + b.w + dx * k, b.y + b.h + dy * k)
                if not any(f.x0 <= m[0] and f.y0 <= m[1] and f.x1 >= m[2] and f.y1 >= m[3] for f in free):
                    return k - 1
        return 0

    for dx, dy in ((1, 0), (0, -1)):
        k = room(dx, dy) / 2
        for b in blocks:
            b.x += dx * k
            b.y += dy * k


def arrange(drawing, r, title_block=TITLE):
    """Blatt fuer eine Zeichnung: groesster Massstab auf dem kleinsten Blatt, auf dem alles
    lesbar Platz hat. Findet sich keiner, kommt das groesste Blatt mit dem kleinsten Massstab."""
    third = r["projection"] == 3
    views = [v for v in drawing.views if v.key != "iso"]
    iso = drawing.view("iso")
    sizes, ladder = sheets(r), scales(r["scales"])
    minimum = {"A4": 0.2, "A3": 0.1, "A2": 0.05, "A1": 0.02, "A0": 0.0}
    cache = {}

    def layouts(s):
        if s not in cache:
            cache[s] = [ViewLayout(v, s, r) for v in views]
        return cache[s]

    fallback = None
    for size in sizes:
        W, H = SHEETS[size]
        inner = Box(FRAME[0] + 3, FRAME[1] + 3, W - FRAME[2] - 3, H - FRAME[3] - 3)
        tw, th = title_block
        bom = Table(drawing.bom) if drawing.bom else None
        stack = th + (bom.h + 1 if bom else 0.0)
        side = max(tw, bom.w if bom else 0.0)
        if stack > inner.y1 - inner.y0 or side > inner.x1 - inner.x0:
            continue
        free = [Box(inner.x0, inner.y0 + stack, inner.x1, inner.y1), Box(inner.x0, inner.y0, inner.x1 - side - 3, inner.y1)]
        last = size == sizes[-1]
        for scale, text in ladder:
            if max(v.w for v in views) * scale > inner.x1 - inner.x0 or max(v.h for v in views) * scale > inner.y1 - inner.y0:
                continue
            ls = layouts(scale)
            header = None
            if drawing.header and r["label_place"] != "off":
                header = (drawing.header, r["text_size"] + 1.0, r["label_place"])
            flat = [v for v in ls if v.view.key == "flat"]
            rest = [v for v in ls if v.view.key != "flat"]
            blocks = []
            if flat:
                blocks.append(orthoBlock(flat, third, header))
                header = None
            if rest:
                blocks.append(orthoBlock(rest, third, header))
            if drawing.table:
                t = Table(drawing.table, title=drawing.table_title)
                blocks.append(Block(t.w, t.h, [(t, 0.0, 0.0)]))
            done = None
            for gap in (20.0, 14.0, 9.0, 5.0):
                for order in (blocks, blocks[::-1]):
                    left = _place(order, free, gap)
                    if left:
                        done = (gap, order, left)
                        break
                if done:
                    break
            if not done:
                continue
            gap, order, left = done
            isoBlock = _isoBlock(iso, scale, ladder, left, r) if iso is not None else None
            sheet = Sheet(size, scale, text)
            sheet.dropped = iso is not None and isoBlock is None
            sheet.blocks = list(order) + ([isoBlock] if isoBlock else [])
            crowded = max(v.lanes for v in ls) > 2
            good = (scale >= minimum[size] or last) and not crowded and not sheet.dropped
            if good or fallback is None or _rank(sheet, crowded) > fallback[0]:
                fallback = (_rank(sheet, crowded), sheet, free, bom, inner)
            if good:
                return _finish(sheet, free, bom, inner)
            if scale < minimum[size] and not last:
                break
    if fallback is None:
        return None
    return _finish(*fallback[1:])


def _rank(sheet, crowded):
    return (not crowded, not sheet.dropped, sheet.scale)


def _isoBlock(iso, scale, ladder, free, r):
    """Raumbild im groessten Massstab, der noch frei ist (hoechstens der des Blatts)."""
    for s, _text in ladder:
        w, h = iso.w * s, iso.h * s
        if s > scale + 1e-9 or max(w, h) > 130:
            continue
        if max(w, h) < ISO_MIN and s < scale:
            return None
        v = ViewLayout(iso, s, r)
        b = orthoBlock([v], True)
        if _place([b], free, 6.0):
            return b
    return None


def _finish(sheet, free, bom, inner):
    _centre(sheet.blocks, free)
    for b in sheet.blocks:
        for item, dx, dy in b.items:
            x, y = b.x + dx, b.y + dy
            if isinstance(item, ViewLayout):
                item.x, item.y = x, y
                sheet.views.append(item)
            elif isinstance(item, Table):
                sheet.tables.append((item, x, y))
            else:
                item.x, item.y = x, y
                sheet.texts.append(item)
    if bom:
        sheet.tables.append((bom, inner.x1 + 3 - bom.w, FRAME[1] + TITLE[1]))
    return sheet
