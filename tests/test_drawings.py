# SPDX-License-Identifier: MIT
"""Headless-Tests fuer die Zeichnungsableitung.

Aufruf (FreeCAD 26.3, Add-on im Mod-Ordner eingebunden):

    freecadcmd tests/test_drawings.py

PDF und Schriftbild brauchen die Oberflaeche und werden hier nicht geprueft. Kantteile mit
Abwicklung brauchen das Add-on SheetMetal und fehlen deshalb ebenfalls.
"""

import os
import sys
import traceback

os.environ.setdefault("AET_LANG", "de")  # Pruefungen vergleichen deutsche Texte

import FreeCAD as App
import Part

from freecad.aet import AetLazy, DrwAssembly, DrwData, DrwLayout, DrwMake, DrwRules, DrwSheet, DrwWeld

V = App.Vector
RESULTS = []
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def check(name, cond, info=""):
    RESULTS.append((name, bool(cond)))
    print("{:7} {} {}".format("OK" if cond else "FEHLER", name, info))


def feature(doc, name, shape, parent=None):
    o = doc.addObject("Part::Feature", name)
    o.Shape = shape
    if parent is not None:
        parent.addObject(o)
    return o


def plate(l, b, t, holes=(), d=18.0):
    s = Part.makeBox(l, b, t)
    for x, y in holes:
        s = s.cut(Part.makeCylinder(d / 2.0, t, V(x, y, 0)))
    return s


def ibeam(h, b, tw, tf, r, length):
    """I-Profil mit Ausrundungen, Laenge in X, Steg senkrecht."""
    pts = [(-b / 2, -h / 2), (b / 2, -h / 2), (b / 2, -h / 2 + tf), (tw / 2, -h / 2 + tf), (tw / 2, h / 2 - tf),
           (b / 2, h / 2 - tf), (b / 2, h / 2), (-b / 2, h / 2), (-b / 2, h / 2 - tf), (-tw / 2, h / 2 - tf),
           (-tw / 2, -h / 2 + tf), (-b / 2, -h / 2 + tf)]
    s = Part.Face(Part.makePolygon([V(0, y, z) for y, z in pts + pts[:1]])).extrude(V(length, 0, 0))
    inner = [e for e in s.Edges if len(e.Vertexes) == 2 and abs(e.Length - length) < 1e-6
             and abs(abs(e.CenterOfMass.y) - tw / 2) < 1e-6 and abs(abs(e.CenterOfMass.z) - (h / 2 - tf)) < 1e-6]
    return s.makeFillet(r, inner)


def testRules():
    r = DrwRules.rules({})
    check("Vorgabe ist Projektionsmethode 3", r["projection"] == 3)
    check("Farbe der Biegelinien", DrwRules.rgb(r["bend_color"]) == (0, 0, 0) and DrwRules.rgb("#FF0033") == (1, 0, 0.2))
    p = "Pos. {pos} | {stk}x {bez} | {werkstoff}"
    check("Bezeichnung vollstaendig", DrwRules.fill(p, pos="1001", stk=2, bez="BL 10x200x300", werkstoff="S235JR")
          == "Pos. 1001 – 2x BL 10x200x300 – S235JR")
    check("Leerer Abschnitt entfaellt", DrwRules.fill(p, pos="", stk=2, bez="BL 5x5x5", werkstoff="") == "2x BL 5x5x5")
    check("Biegewinkel", "90°" in DrwRules.bendText(r, 90, 2) and "120°" in DrwRules.bendText(r, 60, 2))
    r = DrwRules.rules({"bend_angle": "open"})
    check("Oeffnungswinkel", "60°" in DrwRules.bendText(r, -60, 2) and "ab" in DrwRules.bendText(r, -60, 2))
    DrwRules.POINT = ","
    check("Dezimalkomma wie in den Massen", DrwRules.num(35.88) == "35,9" and DrwRules.num(100) == "100")
    DrwRules.POINT = "."
    wide = DrwLayout.dimWidth("35,9", 3.5, {"metrics": lambda t, size: (3.0 * size, size)})
    check("Gemessene Schriftbreite gilt fuer Masse", wide == 10.5 and DrwLayout.dimWidth("35,9", 3.5, {}) < 10.5)
    check("Dateinamen eindeutig", DrwMake.fileNames(["a", "A", "b"]) == ["a", "A_2", "b"])


def testParts(doc, r):
    p = feature(doc, "Kopfplatte", plate(300, 200, 10, [(40, 40), (260, 40), (40, 160), (260, 160)]))
    d = DrwData.partDrawing(p, 2, r)
    check("Blech erkannt", d.designation == "BL 10x200x300", d.designation)
    texts = [lab.text for v in d.views for lab in v.labels]
    check("Bohrungen zusammengefasst", any("4x" in t and "18" in t for t in texts), str(texts))
    s = DrwLayout.arrange(d, r)
    check("Blatt gefunden", s is not None and s.size == "A4", getattr(s, "size", None))
    # gedreht und verschoben im Raum bleibt es dasselbe Blech
    q = p.Shape.copy()
    q.Placement = App.Placement(V(10, 20, 30), App.Rotation(V(1, 2, 3), 37))
    check("Lage im Raum egal", DrwData.partDrawing(feature(doc, "Gedreht", q), 1, r).designation == "BL 10x200x300")
    d = DrwData.partDrawing(feature(doc, "Traeger", ibeam(190, 200, 6.5, 10, 18, 2400)), 1, r)
    check("Profil erkannt", d.designation == "HEA 200-2400", d.designation)
    d = DrwData.partDrawing(feature(doc, "Rohr", Part.makeBox(1000, 100, 60).cut(
        Part.makeBox(1000, 90, 50, V(0, 5, 5)))), 1, r)
    check("Rechteckrohr erkannt", "100x60x5" in d.designation, d.designation)


def testPages(doc, r):
    asm = doc.addObject("App::Part", "Konsole")
    base = feature(doc, "Grundplatte", plate(300, 200, 20), asm)
    rib = feature(doc, "Rippe", Part.makeBox(200, 10, 150, V(50, 95, 20)), asm)
    doc.recompute()
    d = DrwAssembly.assemblyDrawing(asm, 1, r)
    check("Schweissteil erkannt", any("Schwei" in w for w in d.warnings), str(d.warnings))
    check("Stueckliste", len(d.bom) == 3, str(d.bom))  # Kopfzeile und zwei Teile
    welds = DrwWeld.find([base.Shape, rib.Shape], r)
    check("Kehlnaht a7 an der Rippe", len(welds) >= 1 and {(w.kind, w.a) for w in welds} == {("fillet", 7.0)},
          str([(w.kind, w.a, w.length) for w in welds]))
    r2 = dict(r, weld_factor=0.5, weld_min=4.0)
    check("Nahtdicke folgt den Einstellungen", DrwWeld.throat(10, r2) == 5 and DrwWeld.throat(5, r2) == 4)
    far = Part.makeBox(200, 10, 150, V(50, 95, 25))
    check("Ohne Beruehrung keine Naht", not DrwWeld.find([base.Shape, far], r))
    for obj in (asm, base):
        job = next(j for j in DrwMake.jobs(doc, [asm, base]) if j.obj is obj)
        page, drawing = DrwMake.make(doc, job, r)
        n, pages = len(doc.Objects), len(DrwSheet.pages(doc))
        dims = [v for v in page.Views if v.TypeId == "TechDraw::DrawViewDimension"]
        check("{}: Seite mit Massen".format(job.name), drawing is not None and len(dims) >= 3, str(len(dims)))
        page, _d = DrwMake.make(doc, job, r)
        check("{}: erneut erzeugt, nichts bleibt uebrig".format(job.name),
              len(doc.Objects) == n and len(DrwSheet.pages(doc)) == pages, "{} / {}".format(n, len(doc.Objects)))
        setattr(page, DrwSheet.LOCK, True)
        same, none = DrwMake.make(doc, job, r)
        check("{}: gesperrte Seite bleibt".format(job.name), same is page and none is None)
    testClouds(doc, r)
    testFolder(doc, r, base)
    testDelete(doc)


def testClouds(doc, r):
    """Aenderungswolken nur bei geaendertem Bauteil; veraltete Seiten werden erkannt."""
    def shape(length, radius):
        s = Part.makeBox(length, 200, 10)
        for x in (50, 250):
            s = s.cut(Part.makeCylinder(radius, 30, V(x, 100, -5)))
        return s

    def clouds(p):
        return sum(v.Name.startswith("Aenderungswolke") for v in p.Views)

    obj = feature(doc, "Aenderung", shape(300, 9))
    page = DrwMake.make(doc, DrwMake.jobs(doc, [obj])[0], r)[0]
    page = DrwMake.make(doc, DrwMake.jobs(doc, [obj])[0], r)[0]
    check("Ohne Aenderung keine Wolke", clouds(page) == 0 and DrwMake.outdated(page) == (None, None))
    obj.Placement.Base = V(500, 0, 0)
    check("Verschobenes Teil ist nicht veraltet", DrwMake.outdated(page) == (None, None))
    obj.Shape = shape(400, 9)
    check("Geaendertes Teil wird erkannt", DrwMake.outdated(page)[0] is not None)
    page = DrwMake.make(doc, DrwMake.jobs(doc, [obj])[0], r)[0]
    n = clouds(page)  # Gesamtlaenge, Randabstand rechts, Bezeichnung
    check("Laenge geaendert: drei Wolken", n == 3, str(n))
    page = DrwMake.make(doc, DrwMake.jobs(doc, [obj])[0], dict(r, decimals=2))[0]
    check("Erneut ohne Aenderung bleiben sie", clouds(page) == n, str(clouds(page)))
    page = DrwMake.make(doc, DrwMake.jobs(doc, [obj])[0], dict(r, clouds=False))[0]
    check("Wolken abschaltbar", clouds(page) == 0)
    doc.removeObject(obj.Name)


def testFolder(doc, r, obj):
    """Ein Ordner "Zeichnungen" des Nutzers wird verwendet und bleibt beim Loeschen."""
    own = doc.addObject("App::DocumentObjectGroup", "Ordner")
    own.Label = "Zeichnungen"
    for page in DrwSheet.pages(doc):
        setattr(page, DrwSheet.LOCK, False)
    todo = DrwMake.jobs(doc, [o for o in doc.Objects if o.Name in {j.obj.Name for j in DrwMake.jobs(doc, [obj])}])
    page, _d = DrwMake.make(doc, todo[0], r)
    check("Seite liegt im Ordner des Nutzers", page in own.Group, own.Label)


def testLabels():
    """Durchmesser: Bezugslinie steil genug, Text frei von Kontur und Massen."""
    for y in (0.0, 285.0):  # Bohrungen mitten im Blech und dicht am oberen Rand
        v = DrwData.View("front", None, V(0, 0, 1), V(1, 0, 0), [V(-900, -300, 0), V(900, 300, 0)])
        v.overall()
        spots = [((x, y), None) for x in (-600.0, 0.0, 600.0)]
        v.labels.append(DrwData.Label("dia", spots[0][0], "3x ⌀9", 4.5, spots=spots))
        v.openings = [(x, y, 4.5, 4.5) for (x, y), _d in spots]
        lay = DrwLayout.ViewLayout(v, 0.1, DrwRules.rules({}))
        lab = lay.labels[0]
        dx, dy = lab.kink[0] - lab.label.at[0] * 0.1, lab.kink[1] - lab.label.at[1] * 0.1
        check("Bezugslinie nicht flach (y={:g})".format(y), abs(dy) >= 0.55 * abs(dx), "{:.1f} {:.1f}".format(dx, dy))
        edge = abs(abs(lab.y) - 30.0)
        check("Text frei von der Kante (y={:g})".format(y), edge > 2.5, "{:.1f}".format(edge))


def testBalloons():
    """Positionsnummern: keine Kreuzungen, keine Linie durch fremde Nummern, Abstand, Reihenfolge."""
    pts = [V(x, y, 0) for x in (-1500, 1500) for y in (-200, 200)]
    ats = [(-900, 100), (-450, 190), (-430, 150), (-60, 100), (0, 180), (40, 185), (450, 190), (900, 100)]
    for place in ("around", "top", "side"):
        r = DrwRules.rules({"balloon_place": place})
        v = DrwData.View("front", [], V(0, 0, 1), V(1, 0, 0), pts)
        for i in (4, 1, 6, 0, 7, 3, 2, 5):
            v.labels.append(DrwData.Label("pos", ats[i], str(1001 + i)))
        lay = DrwLayout.ViewLayout(v, 0.1, r)
        out = [(p, lay._pt(p.label.at)) for p in lay.labels if p.label.kind == "pos"]
        bad = 0
        for i, (p, a) in enumerate(out):
            for q, b in out[i + 1:]:
                bad += DrwLayout._crossing(a, p.kink, b, q.kink) or p.box.overlap(q.box, 2.0) > 0
                bad += p.box.hitsLine(b, q.kink) or q.box.hitsLine(a, p.kink)
        check("Positionsnummern {}: frei und ohne Kreuzung".format(place), len(out) == len(ats) and not bad, str(bad))
        if place == "top":
            rows = {}
            for p, a in out:
                rows.setdefault(round(p.y, 3), []).append((p.x, a[0]))
            order = all([a for _x, a in sorted(row)] == sorted(a for _x, a in row) for row in rows.values())
            check("Positionsnummern in der Reihenfolge der Teile", order, str(rows))


def testDelete(doc):
    """Seiten von Hand geloescht: nichts bleibt uebrig, ein Schritt zurueck stellt alles her."""
    observer = AetLazy._PageCleanup()
    App.addDocumentObserver(observer)
    try:
        doc.UndoMode = 1
        own = doc.addObject("TechDraw::DrawPage", "EigeneSeite")
        own.Template = doc.addObject("TechDraw::DrawSVGTemplate", "EigeneVorlage")
        own.addView(doc.addObject("TechDraw::DrawViewAnnotation", "EigenerText"))
        page = DrwSheet.pages(doc)[0]
        view = next(v for v in page.Views if v.TypeId == "TechDraw::DrawViewPart")
        cut = doc.addObject("TechDraw::DrawViewSection", "Schnitt")  # vom Nutzer ergaenzt
        page.addView(cut)
        cut.BaseView, cut.Source, cut.SectionNormal = view, view.Source, V(1, 0, 0)
        page.Views = [view] + [v for v in page.Views if v != view]  # Reihenfolge aelterer Versionen
        parts = {o.Name for o in doc.Objects if not o.TypeId.startswith("TechDraw::")}
        n = len(doc.Objects)
        doc.openTransaction("Delete")
        for p in DrwSheet.pages(doc):
            doc.removeObject(p.Name)
        doc.commitTransaction()
        left = {o.Name for o in doc.Objects}
        mine = parts | {"EigeneSeite", "EigeneVorlage", "EigenerText"}
        check("Seiten geloescht: nur Eigenes und Teile bleiben", left == mine, str(sorted(left ^ mine)))
        doc.undo()
        check("Ein Schritt zurueck stellt alles her", len(doc.Objects) == n, "{} / {}".format(n, len(doc.Objects)))
        doc.redo()
        check("Wiederholen loescht wieder alles", {o.Name for o in doc.Objects} == left)
        lost = doc.addObject("TechDraw::DrawViewAnnotation", "Rest")
        check("Reste werden gefunden", DrwSheet.leftovers(doc) == [lost.Name], str(DrwSheet.leftovers(doc)))
    finally:
        App.removeDocumentObserver(observer)


try:
    testRules()
    testLabels()
    testBalloons()
    document = App.newDocument("Zeichnungen")
    rules = DrwRules.rules({})
    testParts(document, rules)
    testPages(document, rules)
except Exception:
    check("Ablauf ohne Ausnahme", False, traceback.format_exc())

good = sum(1 for _n, ok in RESULTS if ok)
print("{} von {} Prüfungen bestanden".format(good, len(RESULTS)))
