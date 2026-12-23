# SPDX-License-Identifier: MIT
"""Zeichnungsblaetter in TechDraw anlegen: Rahmen und Schriftfeld, Ansichten, Masse,
Beschriftungen, Schweisssymbole, Tabellen, PDF.

Die Lage von allem kommt fertig aus DrwLayout. Die Ansichten zeigen auf das Bauteil im
Modell, die Masse haengen an Hilfspunkten. Darum steht KeepUpdated der Seite nach dem
Erzeugen auf aus: eine Seite zeigt den Stand, zu dem sie erzeugt wurde, und wird nach
Aenderungen neu erzeugt statt halb nachgefuehrt."""

import datetime
import json
import math
import os
import re
import time
from xml.sax.saxutils import escape

import FreeCAD as App
import TechDraw

from . import AetLabel
from .AetI18n import ROOT, tr, trf
from .DrwLayout import FRAME, KINK, TITLE, PlacedText
from . import DrwChange, DrwRules
from .DrwRules import SHEETS, num, rgb

GROUP = "AetDrawings"
KEY = "AetDrawingKey"
LOCK = "AetLocked"
STATE = "AetDrawingState"
LINE = 0.25
# Die genaue Verdeckungsrechnung von OpenCASCADE liefert bei manchen Teilen gar nichts, wenn
# Flaechen exakt in Blickrichtung liegen (Kantbleche, Schrauben; FreeCAD 26.3). Eine kaum
# messbar gekippte Blickrichtung (0,1 mm auf 1 m) hilft; Masse kommen nicht aus der Ansicht.
TILTS = (1e-4, 1e-3)
FONT = "osifont"

FIELDS = ("company", "project", "title", "number", "material", "weight", "quantity", "scale",
          "tolerance", "author", "date", "designation", "sheet")


# ---------- Rahmen und Schriftfeld ----------

def _text(x, y, size, text, extra=""):
    return '<text x="{:.2f}" y="{:.2f}" font-family="{}" font-size="{}" {}>{}</text>'.format(
        x, y, FONT, size, extra, escape(text))


def _field(x, y, size, name, value):
    return ('<text x="{:.2f}" y="{:.2f}" font-family="{}" font-size="{}" freecad:editable="{}">'
            "<tspan>{}</tspan></text>").format(x, y, FONT, size, name, escape(value) or " ")


def projectionSymbol(x, y, third, s=1.0):
    """Sinnbild der Projektionsmethode (ISO 5456-2), Mitte bei x, y."""
    cone = [(-4, -1.6), (4, -3.2), (4, 3.2), (-4, 1.6)]
    cx, kx = (-6.0, 5.0) if third else (6.0, -5.0)
    if not third:  # Kegel links, Kreise rechts; bei Methode 3 umgekehrt
        cone = [(-px, py) for px, py in cone]
        cone = [(-px, py) for px, py in cone]
    pts = " ".join("{:.2f},{:.2f}".format(x + s * (px + kx), y + s * py) for px, py in cone)
    line = 'fill="none" stroke="#000" stroke-width="0.35"'
    thin = 'fill="none" stroke="#000" stroke-width="0.18" stroke-dasharray="2.4,0.6,0.4,0.6"'
    out = ['<polygon points="{}" {}/>'.format(pts, line)]
    for rad in (1.6, 3.2):
        out.append('<circle cx="{:.2f}" cy="{:.2f}" r="{:.2f}" {}/>'.format(x + s * cx, y, s * rad, line))
    for a, b, c, d in ((kx - 5, 0, kx + 5, 0), (cx - 4.2, 0, cx + 4.2, 0), (cx, -4.2, cx, 4.2)):
        out.append('<line x1="{:.2f}" y1="{:.2f}" x2="{:.2f}" y2="{:.2f}" {}/>'.format(
            x + s * a, y + s * b, x + s * c, y + s * d, thin))
    return "".join(out)


def templateSvg(size, third, values=None):
    """Zeichnungsrahmen mit Schriftfeld; die Felder bleiben in TechDraw aenderbar."""
    values = values or {}
    W, H = SHEETS[size]
    left, bottom, right, top = FRAME
    tw, th = TITLE
    x0, y0 = W - right - tw, H - bottom - th
    out = ['<svg xmlns="http://www.w3.org/2000/svg" '
           'xmlns:freecad="https://www.freecad.org/wiki/index.php?title=Svg_Namespace" version="1.1" '
           'width="{0}mm" height="{1}mm" viewBox="0 0 {0} {1}">'.format(W, H)]
    thick, thin = 'stroke="#000" stroke-width="0.7" fill="none"', 'stroke="#000" stroke-width="0.25" fill="none"'
    out.append('<rect x="{}" y="{}" width="{}" height="{}" {}/>'.format(left, top, W - left - right, H - top - bottom, thick))
    # Feldeinteilung am Rand
    for n, length, horizontal in ((max(2, round(W / 52.5)), W - left - right, True), (max(2, round(H / 52.5)), H - top - bottom, False)):
        for i in range(n):
            a = (left if horizontal else top) + length * i / n
            m = a + length / n / 2
            name = str(i + 1) if horizontal else "ABCDEFGHJKLMNPQRSTUVWXYZ"[i]
            for edge, sign in (((top, -1), (H - bottom, 1)) if horizontal else ((left, -1), (W - right, 1))):
                far, t = edge + sign * 4, edge + sign * 2.2
                if horizontal:
                    if i:
                        out.append('<line x1="{0:.2f}" y1="{1}" x2="{0:.2f}" y2="{2}" {3}/>'.format(a, edge, far, thin))
                    out.append(_text(m, t + 0.9, 2.5, name, 'text-anchor="middle"'))
                else:
                    if i:
                        out.append('<line x1="{1}" y1="{0:.2f}" x2="{2}" y2="{0:.2f}" {3}/>'.format(a, edge, far, thin))
                    out.append(_text(t, m + 0.9, 2.5, name, 'text-anchor="middle"'))
    out.append('<rect x="{}" y="{}" width="{}" height="{}" {}/>'.format(x0, y0, tw, th, thick))
    # Zeilen: (Hoehe, [(Breite, Beschriftung, Feld, Schrift)])
    rows = [
        (10, [(70, tr("Firma"), "company", 3.5), (80, tr("Projekt"), "project", 3.5), (30, None, None, 0)]),
        (12, [(120, tr("Benennung"), "title", 5), (60, tr("Zeichnungsnummer"), "number", 5)]),
        (8, [(70, tr("Bezeichnung"), "designation", 2.8), (50, tr("Werkstoff"), "material", 2.8),
             (30, tr("Gewicht je Stück"), "weight", 2.8), (30, tr("Stückzahl"), "quantity", 2.8)]),
        (8, [(70, tr("Allgemeintoleranzen"), "tolerance", 2.8), (50, tr("Erstellt"), "author", 2.8),
             (30, tr("Datum"), "date", 2.8), (30, tr("Maßstab"), "scale", 2.8)]),
        (8, [(70, tr("Geprüft"), "checked", 2.8), (50, tr("Datum"), "checked_date", 2.8),
             (30, tr("Format"), "format", 2.8), (30, tr("Blatt"), "sheet", 2.8)]),
    ]
    y = y0
    for i, (h, cells) in enumerate(rows):
        if i:
            out.append('<line x1="{}" y1="{}" x2="{}" y2="{}" {}/>'.format(x0, y, x0 + tw, y, thin))
        x = x0
        for j, (w, name, field, fs) in enumerate(cells):
            if j:
                out.append('<line x1="{0}" y1="{1}" x2="{0}" y2="{2}" {3}/>'.format(x, y, y + h, thin))
            if name is None:
                out.append(projectionSymbol(x + w / 2, y + h / 2, third))
            else:
                out.append(_text(x + 1, y + 2.4, 1.8, name))
                out.append(_field(x + 1.5, y + h - 1.6, fs, field, str(values.get(field, ""))))
            x += w
        y += h
    out.append("</svg>")
    return "\n".join(out)


def _templateFile(size, third):
    folder = os.path.join(App.getUserCachePath(), "AET", "Drawings")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "{}_M{}.svg".format(size, 3 if third else 1))
    with open(path, "w", encoding="utf-8") as f:
        f.write(templateSvg(size, third))
    return path


def tableSvg(table, color="#000000"):
    line = 'stroke="' + color + '" stroke-width="{}" fill="none"'
    fill = 'fill="{}"'.format(color)
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="{0:.2f}mm" height="{1:.2f}mm" '
           'viewBox="0 0 {0:.2f} {1:.2f}">'.format(table.w + 0.6, table.h + 0.6)]
    y = 0.3
    if table.title:
        out.append(_text(0.3, y + table.rowh * 0.7, table.size, table.title, fill))
        y += table.rowh
    top = y
    for i, row in enumerate(table.rows):
        x = 0.3
        for w, cell in zip(table.cols, row):
            out.append(_text(x + 1.5, y + table.rowh * 0.7, table.size, str(cell), fill))
            x += w
        y += table.rowh
        out.append('<line x1="0.3" y1="{0:.2f}" x2="{1:.2f}" y2="{0:.2f}" {2}/>'.format(
            y, table.w + 0.3, line.format(0.35 if i == 0 else 0.18)))
    x = 0.3
    for w in table.cols[:-1]:
        x += w
        out.append('<line x1="{0:.2f}" y1="{1:.2f}" x2="{0:.2f}" y2="{2:.2f}" {3}/>'.format(x, top, y, line.format(0.18)))
    out.append('<rect x="0.3" y="{:.2f}" width="{:.2f}" height="{:.2f}" {}/>'.format(top, table.w, y - top, line.format(0.35)))
    out.append("</svg>")
    return "".join(out)


# ---------- Seite ----------

def group(doc):
    """Ordner "Zeichnungen" im Baum; ein vom Nutzer angelegter gleichen Namens geht vor."""
    names = "|".join(re.escape(n) for n in sorted({"Zeichnungen", "Drawings", tr("Zeichnungen")}))
    own = [o for o in doc.Objects if o.Name != GROUP and o.isDerivedFrom("App::DocumentObjectGroup")
           and re.fullmatch("({})( ?[0-9]{{3}})?".format(names), o.Label.strip(), re.IGNORECASE)]
    if own:
        return next((o for o in own if not o.InList), own[0])
    g = doc.getObject(GROUP)
    if g is None or not g.isDerivedFrom("App::DocumentObjectGroup"):
        g = doc.addObject("App::DocumentObjectGroup", GROUP)
        g.Label = tr("Zeichnungen")
    return g


def dropEmptyGroup(doc):
    """Eigenen Ordner entfernen, wenn die Seiten jetzt im Ordner des Nutzers liegen."""
    g = doc.getObject(GROUP)
    if g is not None and not g.Group:
        doc.removeObject(g.Name)


def pages(doc):
    return [o for o in doc.Objects if o.TypeId == "TechDraw::DrawPage" and KEY in o.PropertiesList]


def pageFor(doc, key):
    return next((p for p in pages(doc) if getattr(p, KEY) == key), None)


def _pageOf(obj):
    """Seite einer Ansicht, None ohne Seite (findParentPage stuerzt dann in FreeCAD 26.3 ab)."""
    seen, stack = set(), [obj]
    while stack:
        for x in stack.pop().InList:
            if x.TypeId == "TechDraw::DrawPage":
                return x
            if x.isDerivedFrom("TechDraw::DrawViewCollection") and x.Name not in seen:
                seen.add(x.Name)
                stack.append(x)
    return None


def _withChildren(objs):
    """Namen der Zeichnungsobjekte samt allem, was an ihnen haengt, in der Reihenfolge zum Loeschen."""
    doc = objs[0].Document
    home = [o for o in objs if o.TypeId == "TechDraw::DrawPage"] + [None]
    names, stack = [], list(objs)
    while stack:
        o = stack.pop()
        if o is None or o.Name in names or not o.TypeId.startswith("TechDraw::"):
            continue
        names.append(o.Name)
        if o.TypeId == "TechDraw::DrawPage":
            stack += list(o.Views) + [o.Template]
        # nichts mitnehmen, was auf einer anderen Seite liegt
        stack += [x for x in o.InList if x.TypeId.startswith("TechDraw::") and x.TypeId != "TechDraw::DrawPage"
                  and _pageOf(x) in home]

    def order(name):
        """Masse und Texte vor ihren Ansichten: TechDraw will sie sonst selbst loeschen und
        scheitert daran ("Unknown document '{}'"); die Seite zuletzt."""
        o = doc.getObject(name)
        late = ("TechDraw::DrawViewPart", "TechDraw::DrawViewCollection", "TechDraw::DrawTemplate", "TechDraw::DrawPage")
        return next((i for i, t in enumerate(late, 1) if o.isDerivedFrom(t)), 0)

    return sorted(names, key=order)


def removeAll(doc, names):
    """Objekte in der Reihenfolge von _withChildren entfernen."""
    for n in names:
        if doc.getObject(n) is not None:
            doc.removeObject(n)


def removePage(page):
    """Seite samt Ansichten, Vorlage und Hilfsobjekten entfernen."""
    removeAll(page.Document, _withChildren([page]))


def orderViews(page):
    """Ein Objekt ohne Bezug zu anderen (Text, Tabelle, Raumbild) an den Anfang der Liste der Seite
    stellen. FreeCAD 26.3 loescht eine Seite der Reihe nach und bricht an der ersten Ansicht mit
    Massen ab (DrawViewPart::unsetupObject), alles Weitere bliebe im Dokument. Mit einem freien
    Objekt am Anfang kommt vorher onChildDeleted zum Zug."""
    views = list(page.Views)
    free = next((v for v in views if not any(
        x != page and x.TypeId.startswith("TechDraw::") for x in v.InList + v.OutList)), None)
    if free is not None and free != views[0]:
        page.Views = [free] + [v for v in views if v != free]


_emptying = False


def onChildDeleted(obj, dropGroup=False):
    """Erstes Objekt einer Seite, die gerade geloescht wird: den Rest in der richtigen Reihenfolge
    entfernen, noch im selben Rueckgaengig-Schritt. Danach findet FreeCAD die Seite leer vor.
    dropGroup: mit der letzten Seite auch den Ordner "Zeichnungen" entfernen."""
    global _emptying
    if _emptying:
        return
    page = next((p for p in obj.InList if p.TypeId == "TechDraw::DrawPage" and KEY in p.PropertiesList
                 and p.Removing), None)
    if page is None:
        return
    # Ansichten, an denen obj noch haengt, gingen hier nur mit Fehler weg
    keep = [page.Name, obj.Name] + [x.Name for x in obj.OutList]
    doc = page.Document
    _emptying = True
    try:
        removeAll(doc, [n for n in _withChildren([page]) if n not in keep])
        g = doc.getObject(GROUP)
        if dropGroup and g is not None and list(g.Group) == [page]:
            doc.removeObject(g.Name)
    finally:
        _emptying = False


def leftovers(doc):
    """Namen der Zeichnungsobjekte, die auf keiner Seite mehr liegen (Seite frueher geloescht)."""
    kinds = ("TechDraw::DrawViewPart", "TechDraw::DrawViewDimension", "TechDraw::DrawViewBalloon",
             "TechDraw::DrawLeaderLine", "TechDraw::DrawWeldSymbol", "TechDraw::DrawViewAnnotation",
             "TechDraw::DrawViewSymbol")
    rest = [o for o in doc.Objects if o.TypeId in kinds and _pageOf(o) is None]
    return _withChildren(rest) if rest else []


def _pump(seconds, done=None):
    """Ereignisse verarbeiten, bis done() zutrifft (TechDraw rechnet die Ansichten im Hintergrund)."""
    end = time.time() + seconds
    if not App.GuiUp:
        return done is None or done()
    from PySide import QtWidgets

    while time.time() < end:
        QtWidgets.QApplication.processEvents()
        if done is not None and done():
            return True
        time.sleep(0.005)
    return done is None


def prepare(r):
    """Einstellungen um das ergaenzen, was TechDraw vorgibt: Dezimalzeichen und Schrift der Masse."""
    if not App.GuiUp:
        return r
    from PySide import QtCore, QtGui

    DrwRules.POINT = str(QtCore.QLocale().decimalPoint())
    font = QtGui.QFont(App.ParamGet("User parameter:BaseApp/Preferences/Mod/TechDraw/Labels").GetString(
        "LabelFont", FONT) or FONT)
    font.setPixelSize(1000)
    fm = QtGui.QFontMetricsF(font)
    cap = fm.tightBoundingRect("M").height() or 700.0  # TechDraw: Schrifthoehe = Hoehe der Grossbuchstaben
    known = {}

    def metrics(text, size):
        """(Breite, Hoehe) der sichtbaren Zeichen in mm."""
        if text not in known:
            box = fm.tightBoundingRect(text)
            known[text] = box.width() / cap, box.height() / cap
        w, h = known[text]
        return w * size, h * size

    return dict(r, metrics=metrics)


class _Writer:
    def __init__(self, doc, page, r):
        self.doc, self.page, self.r = doc, page, r

    def add(self, typ, name):
        o = self.doc.addObject("TechDraw::" + typ, name)
        self.page.addView(o)
        return o

    def view(self, lay):
        """Ansicht anlegen (noch ohne Masse)."""
        v = lay.view
        o = self.add("DrawViewPart", "Ansicht")
        o.Label = {"front": tr("Vorderansicht"), "top": tr("Draufsicht"), "right": tr("Seitenansicht"),
                   "flat": tr("Abwicklung"), "iso": tr("Raumbild"), "back": tr("Rückansicht"),
                   "bottom": tr("Untersicht")}.get(v.key, v.key)
        o.Source = v.source
        o.Direction, o.XDirection = v.direction, v.xdir
        if v.many:
            self.tilt(o, v, TILTS[0])
        o.ScaleType = "Custom"
        o.Scale = lay.scale
        o.X, o.Y = lay.x, lay.y
        o.HardHidden = bool(v.hidden)
        for p in ("SmoothVisible", "SeamVisible", "IsoVisible"):
            setattr(o, p, False)
        if App.GuiUp:
            vp = o.ViewObject
            vp.LineWidth = 0.5 if v.key != "iso" else 0.35
            vp.HiddenWidth = LINE
            for p, val in (("ArcCenterMarks", False), ("FaceTransparency", 100)):
                if p in vp.PropertiesList:
                    setattr(vp, p, val)
        return o

    @staticmethod
    def tilt(o, v, amount):
        """Blickrichtung minimal kippen (siehe TILTS)."""
        o.Direction = (v.direction + (v.xdir + v.ydir) * amount).normalize()

    def calculate(self, made):
        """Auf die im Hintergrund gerechneten Ansichten warten; leere mit leicht gekippter
        Blickrichtung, zuletzt vereinfacht (CoarseView) neu rechnen."""
        def empty():
            return [(o, lay) for o, lay in made if not o.getVisibleEdges()]

        for attempt in range(len(TILTS) + 2):
            todo = empty()
            if not todo:
                return
            if attempt:
                for o, lay in todo:
                    if attempt <= len(TILTS):
                        self.tilt(o, lay.view, TILTS[attempt - 1])
                    else:
                        o.CoarseView = True
            self.doc.recompute([o for o, _l in todo] + [self.page])
            _pump(4.0 + 0.03 * sum(lay.view.faces for _o, lay in todo), lambda: not empty())
        if empty():
            raise RuntimeError(tr("TechDraw hat eine Ansicht nicht berechnet."))

    def fillView(self, o, lay):
        """Masse und Beschriftungen einer fertig gerechneten Ansicht."""
        s, v = lay.scale, lay.view
        # Versatz zwischen unserer und TechDraws Ansichtsmitte
        ref = v.direction * 0 + v.xdir * v.cx + v.ydir * v.cy
        tag = o.makeCosmeticVertex3d(ref)
        p = o.getCosmeticVertex(tag).Point
        o.removeCosmeticVertex(tag)
        dx, dy = p.x, -p.y
        if abs(dx) < 1e-3:
            dx = 0.0
        if abs(dy) < 1e-3:
            dy = 0.0

        def at(q):
            return App.Vector(q[0] + dx, q[1] + dy, 0)

        for a, b in v.lines:
            a, b = at(a), at(b)
            more = (b - a).normalize() * (1.5 / s)
            self.line(o, a - more, b + more, 4, rgb(self.r["center_color"]))
        for a, b, _t in v.bends:
            self.line(o, at(a), at(b), 4, rgb(self.r["bend_color"]))
        for d in lay.dims:
            dim = TechDraw.makeDistanceDim(o, d.kind, at(d.a) * s, at(d.b) * s)
            nx, ny = self._raise(dim, d)
            self.dim(dim, d.x + dx * s + nx, d.y + dy * s + ny, d.text)
        for lab in lay.labels:
            self.label(o, lay, lab, at, dx * s, dy * s)
        for t in lay.texts:
            self.text(PlacedText(t.text, lay.x + t.x, lay.y + t.y, t.angle, t.size, t.color))

    def _raise(self, dim, d):
        """TechDraw legt die Masslinie unter die Unterkante der Zeichen. Bei Komma oder Klammer
        liegt sie tiefer als bei reinen Ziffern; der Text wird darum so weit angehoben, dass
        die Masslinien einer Kette fluchten."""
        metrics = self.r.get("metrics")
        if not metrics or dim.ViewObject.StandardAndStyle != "ISO Oriented":
            return 0.0, 0.0
        length = math.dist(d.a, d.b)
        k = {"DistanceX": 0, "DistanceY": 1}.get(d.kind)
        text = d.text or num(length if k is None else abs(d.b[k] - d.a[k]), self.r["decimals"])
        size = self.r["text_size"]
        more = (metrics(text, size)[1] - metrics("0", size)[1]) / 2
        if k == 0:
            return 0.0, more
        if k == 1:
            return -more, 0.0
        u = ((d.b[0] - d.a[0]) / length, (d.b[1] - d.a[1]) / length)
        if u[0] < 0:
            u = (-u[0], -u[1])
        return -u[1] * more, u[0] * more

    def line(self, o, a, b, number, color=(0.0, 0.0, 0.0)):
        tag = o.makeCosmeticLine(a, b)
        e = o.getCosmeticEdge(tag)
        if e is not None:
            f = dict(e.Format)
            f.update(weight=LINE, color=(*color, 1.0), style=1, lineNumber=number)
            e.Format = f

    def dim(self, dim, x, y, text=None, level=False):
        if text is not None:
            dim.Arbitrary = True
            dim.FormatSpec = text
        else:
            dim.FormatSpec = "%.{}w".format(self.r["decimals"])
        if App.GuiUp:
            vp = dim.ViewObject
            vp.AllowSnap = False  # sonst rueckt TechDraw den Text auf die Hoehe der Nachbarn
            vp.Fontsize = self.r["text_size"]
            vp.LineWidth = LINE
            vp.Arrowsize = 2.5
            if level:  # Text waagrecht statt laengs der Masslinie
                vp.StandardAndStyle = "ISO Referencing"
        dim.X, dim.Y = x, y

    def text(self, t):
        a = self.add("DrawViewAnnotation", "Text")
        a.Text = [t.text]
        a.Font = FONT
        a.TextSize = t.size
        a.MaxWidth = -1
        a.X, a.Y = t.x, t.y
        a.Rotation = t.angle
        if t.color:
            a.TextColor = rgb(t.color)
        return a

    def _edge(self, o, at, lab, s):
        """Name der Kreiskante zu einer Bohrung oder einem Radius."""
        c = at(lab.data if lab.kind == "rad" else lab.at)
        best = None
        for i in range(2000):
            try:
                e = o.getEdgeByIndex(i)
            except Exception:
                break
            if e is None:
                break
            curve = getattr(e, "Curve", None)
            if type(curve).__name__ != "Circle":
                continue
            m = curve.Center
            for f in (1.0, 1.0 / s):  # je nach Version im Massstab oder in Bauteilmassen
                d = math.hypot(m.x * f - c.x, m.y * f - c.y) + abs(curve.Radius * f - lab.r)
                if d < 0.02 and (best is None or d < best[0]):
                    if lab.kind == "rad":
                        q = e.valueAt((e.FirstParameter + e.LastParameter) / 2)
                        d += 1e-3 * math.dist((q.x * f, q.y * f), (at(lab.at).x, at(lab.at).y))
                    best = (d, "Edge{}".format(i))
        return best[1] if best else None

    def label(self, o, lay, placed, at, ox, oy):
        lab, s = placed.label, lay.scale
        if lab.kind in ("dia", "rad"):
            name = self._edge(o, at, lab, s)
            if name:
                d = self.add("DrawViewDimension", "Mass")
                d.Type = "Diameter" if lab.kind == "dia" else "Radius"
                d.References2D = [(o, name)]
                self.dim(d, placed.x + ox, placed.y + oy, lab.text, True)
                return
        if lab.kind == "nr":
            self.text(PlacedText(lab.text, lay.x + placed.x, lay.y + placed.y, 0.0, 2.5, self.r["number_color"]))
            return
        if lab.kind == "weld":
            self.weld(o, lay, placed, at)
            return
        q = at(lab.at)
        b = self.add("DrawViewBalloon", "Position" if lab.kind == "pos" else "Hinweis")
        b.SourceView = o
        b.Text = lab.text
        b.OriginX, b.OriginY = q.x, q.y
        if lab.kind == "dia":  # Pfeil an den Rand der Bohrung
            k = placed.kink
            dist = math.dist(k, (q.x * s, q.y * s)) or 1.0
            b.OriginX = q.x + (k[0] - q.x * s) / dist * lab.r
            b.OriginY = q.y + (k[1] - q.y * s) / dist * lab.r
        b.X, b.Y = (placed.x + ox) / s, (placed.y + oy) / s
        b.BubbleShape = self.r["balloon_shape"] if lab.kind == "pos" else "None"
        b.EndType = "Dot" if lab.kind == "pos" else "Filled arrow"
        if lab.kind == "pos":
            b.EndTypeScale = 0.6
        b.KinkLength = KINK
        if App.GuiUp:
            b.ViewObject.Fontsize = self.r["text_size"] + (0.5 if lab.kind == "pos" else 0.0)
            b.ViewObject.LineWidth = LINE

    def weld(self, o, lay, placed, at):
        """Schweisssymbol nach ISO 2553 aus Bezugslinie, Nahtsymbol, Dicke und Laenge."""
        w, s = placed.label.data, lay.scale
        q = at(placed.label.at)
        near = placed.kink[0] < placed.x  # Pfeil geht vom linken Ende der Bezugslinie aus
        end = placed.kink[0]
        far = end + w["width"] if near else end - w["width"]  # dahinter steht noch der Zusatztext
        lead = self.add("DrawLeaderLine", "Bezugslinie")
        lead.LeaderParent = o
        lead.X, lead.Y = q.x, q.y
        x0, y0 = q.x * s, q.y * s
        lead.WayPoints = [App.Vector(0, 0, 0), App.Vector(end - x0, -(placed.y - y0), 0),
                          App.Vector(far - x0, -(placed.y - y0), 0)]
        lead.StartSymbol = "Filled arrow"
        lead.AutoHorizontal = True
        if App.GuiUp:
            lead.ViewObject.LineWidth = LINE
        self.doc.recompute([lead])
        sym = self.add("DrawWeldSymbol", "Schweissnaht")
        sym.Leader = lead
        sym.AllAround = bool(w["around"])
        sym.TailText = w["tail"]
        if App.GuiUp:
            sym.ViewObject.FontSize = self.r["text_size"]
        folder = os.path.join(ROOT, "icons", "weld")
        both = w["sides"] == 2
        for t in [x for x in sym.InList if x.isDerivedFrom("TechDraw::DrawTileWeld")]:
            up = t.TileRow == 0
            # Pfeilseite: System A auf der durchgezogenen Linie (hier oben), System B unten
            arrow = up if self.r["weld_system"] == "A" else not up
            if both or arrow:
                t.LeftText, t.RightText = w["size"], w["length"]
                t.SymbolFile = os.path.join(folder, "{}_{}.svg".format(w["type"], "up" if up else "down"))
            elif self.r["weld_system"] == "A":
                t.SymbolFile = os.path.join(folder, "dashed_down.svg")
            else:
                continue
            if os.path.exists(t.SymbolFile):
                t.SymbolIncluded = t.SymbolFile

    def cloud(self, box):
        svg, _w, _h = DrwChange.cloudSvg(box, self.r["cloud_color"])
        sy = self.add("DrawViewSymbol", "Aenderungswolke")
        sy.Label = tr("Änderungswolke")
        sy.Symbol = svg
        sy.ScaleType = "Custom"
        sy.Scale = 1.0
        sy.X, sy.Y = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2

    def table(self, table, x, y):
        sy = self.add("DrawViewSymbol", "Tabelle")
        sy.Symbol = tableSvg(table, self.r["table_color"])
        sy.ScaleType = "Custom"
        sy.Scale = 1.0
        sy.X, sy.Y = x + table.w / 2, y + table.h / 2
        return sy


def state(page):
    """Gemerkter Stand einer Seite (siehe DrwMake._remember), {} bei Seiten aelterer Versionen."""
    try:
        return json.loads(getattr(page, STATE, "") or "{}")
    except ValueError:
        return {}


def setState(page, data):
    page.addProperty("App::PropertyString", STATE, "AET", tr("Inhalt der Zeichnung für den Vergleich beim erneuten Erzeugen"))
    page.setPropertyStatus(STATE, "Hidden")
    setattr(page, STATE, json.dumps(data, separators=(",", ":")))


def build(doc, sheet, r, values, key, label, clouds=()):
    """Seite anlegen. sheet: DrwLayout.Sheet; values: Felder des Schriftfelds; clouds: Flaechen
    fuer Aenderungswolken."""
    page = doc.addObject("TechDraw::DrawPage", "AetZeichnung")
    try:
        _fill(doc, page, sheet, r, values, key, label, clouds)
        orderViews(page)
    except Exception:
        removePage(page)  # keine halbe Seite zuruecklassen
        raise
    return page


def _fill(doc, page, sheet, r, values, key, label, clouds=()):
    AetLabel.setName(page, label)
    page.addProperty("App::PropertyString", KEY, "AET", tr("Bauteil, zu dem diese Zeichnung gehört"))
    page.addProperty("App::PropertyBool", LOCK, "AET", tr(
        "Von Hand bearbeitet: beim erneuten Erzeugen nicht ersetzen"))
    setattr(page, KEY, key)
    page.setPropertyStatus(KEY, "ReadOnly")
    template = doc.addObject("TechDraw::DrawSVGTemplate", "AetVorlage")
    third = r["projection"] == 3
    template.Template = _templateFile(sheet.size, third)
    page.Template = template
    for name in page.getEnumerationsOfProperty("ProjectionType"):
        if name.lower().startswith("third" if third else "first"):
            page.ProjectionType = name
    page.Scale = sheet.scale
    group(doc).addObject(page)
    texts = dict(template.EditableTexts)
    values = dict(values, scale=sheet.scale_text, format=sheet.size)
    for k in texts:
        texts[k] = str(values.get(k, "")) or " "
    template.EditableTexts = texts
    w = _Writer(doc, page, r)
    made = [(w.view(v), v) for v in sheet.views]
    doc.recompute([template])
    w.calculate(made)
    for o, v in made:
        w.fillView(o, v)
    for t in sheet.texts:
        t.color = r["label_color"]
        w.text(t)
    for t, x, y in sheet.tables:
        w.table(t, x, y)
    for box in clouds:
        w.cloud(box)
    doc.recompute()
    page.KeepUpdated = False
    page.purgeTouched()


def refresh(page):
    """Ansichten einer Seite aus einer geladenen Datei berechnen. TechDraw speichert die Linien
    nicht und rechnet sie beim Laden nur bei KeepUpdated; das wuerde aber bei jeder Aenderung am
    Modell alle Seiten neu rechnen."""
    if page.KeepUpdated:
        return False
    parts = [v for v in page.Views if v.TypeId == "TechDraw::DrawViewPart"]
    if not parts or any(v.getVisibleEdges() for v in parts):
        return False
    page.KeepUpdated = True  # rechnet alle Ansichten der Seite
    _pump(60.0, lambda: all(v.getVisibleEdges() for v in parts))
    page.KeepUpdated = False
    page.purgeTouched()
    return True


def exportPdf(page, path):
    """Seite als PDF (nur mit Oberflaeche moeglich)."""
    import FreeCADGui as Gui
    import TechDrawGui
    from PySide import QtWidgets

    area = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
    before = list(area.subWindowList()) if area else []
    active = area.activeSubWindow() if area else None
    refresh(page)
    page.ViewObject.doubleClicked()
    _pump(0.6)
    TechDrawGui.exportPageAsPdf(page, path)
    # nur dafuer geoeffnete Fenster wieder schliessen
    for w in (area.subWindowList() if area else []):
        if w not in before:
            w.close()
    if active is not None:
        area.setActiveSubWindow(active)
    _pump(0.05)


def today():
    return datetime.date.today().strftime("%d.%m.%Y")


def values(drawing, r, number, title):
    return {
        "company": r["company"], "project": r["project"], "author": r["author"], "tolerance": r["tolerance"],
        "title": title, "number": number, "designation": drawing.designation, "material": drawing.grade,
        "weight": "" if drawing.weight is None else trf("{} kg", num(drawing.weight, 1 if drawing.weight >= 10 else 2)),
        "quantity": str(drawing.qty), "date": today(), "sheet": "1/1",
    }
