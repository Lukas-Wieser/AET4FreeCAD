# SPDX-License-Identifier: MIT
"""Headless-Tests fuer Nieten und Garnituren.

Aufruf (FreeCAD 26.3, AET4FreeCAD im Mod-Ordner eingebunden):

    "C:\\Program Files\\FreeCAD 26.3\\bin\\freecadcmd.exe" tests\\test_garnitur.py

Gibt je Pruefung OK/FEHLER aus und am Ende eine Zusammenfassung.
"""

import math
import os
import sys
import tempfile
import traceback

os.environ.setdefault("AET_LANG", "de")  # Pruefungen vergleichen deutsche Texte

import FreeCAD as App
import Part

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERE = os.path.join(ROOT, "freecad", "aet")
sys.path.insert(0, os.path.join(ROOT, "tools"))

from freecad.aet import FstHook  # noqa: E402

FstHook.install()
from freecad.aet import FstGarnitur as G  # noqa: E402
from freecad.aet import NcExport  # noqa: E402

DEFAULT_START = NcExport.DEFAULT_OPTIONS["start"]
NcExport.DEFAULT_OPTIONS["start"] = 1  # kurze Nummern in den Tests

RESULTS = []
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def check(name, cond, info=""):
    RESULTS.append((name, bool(cond)))
    print("{:7} {} {}".format("OK" if cond else "FEHLER", name, info))


def near(a, b, tol=0.05):
    return abs(a - b) <= tol


def plateBody(doc, name, z0, thick, size=(100, 60), parent=None):
    body = doc.addObject("PartDesign::Body", name)
    if parent is not None:
        parent.addObject(body)
    box = body.newObject("PartDesign::AdditiveBox", name + "Box")
    box.Length, box.Width, box.Height = size[0], size[1], thick
    body.Placement = App.Placement(App.Vector(0, 0, z0), App.Rotation())
    return body


def topFaceName(shape, z):
    for i, f in enumerate(shape.Faces, 1):
        if f.Surface.TypeId == "Part::GeomPlane" and near(f.CenterOfMass.z, z) and f.normalAt(0, 0).z > 0.5:
            return "Face%d" % i
    raise RuntimeError("Deckflaeche nicht gefunden")


def gz(obj):
    """globale z-Spanne eines Garnitur-Teils"""
    s = obj.Shape.copy()
    s.Placement = obj.getGlobalPlacement()
    bb = s.optimalBoundingBox()
    return bb.ZMin, bb.ZMax


def itemsByRole(data):
    res = {}
    for role, it in zip(data.ItemRoles, data.Items):
        res.setdefault(role, []).append(it)
    return res


def testRivets():
    import FastenersCmd
    import ScrewMaker
    from freecad.aet import FstRivets

    sm = ScrewMaker.Instance
    doc = App.newDocument("Rivets")
    n = bad = 0
    for t in FstRivets.TYPES:
        for dia in sm.GetAllDiams(t):
            lens = sm.GetAllLengths(t, dia, False)
            for L in (lens[0], lens[-1]):
                a = doc.addObject("Part::FeaturePython", sm.GetTypeName(t))
                FastenersCmd.FSScrewObject(a, t, None)
                a.Diameter = dia
                doc.recompute()
                a.Length = L
                doc.recompute()
                n += 1
                s = a.Shape
                if s.isNull() or not s.isValid() or len(s.Solids) != 1:
                    bad += 1
    check("Nieten: alle Varianten gültig", bad == 0, "({} Stück)".format(n))
    App.closeDocument(doc.Name)


def testPlates():
    doc = App.newDocument("Garnitur")
    top = plateBody(doc, "Oben", 0, 10)
    bot = plateBody(doc, "Unten", -15, 15)
    doc.recompute()
    vol_top, vol_bot = top.Shape.Volume, bot.Shape.Volume
    face = topFaceName(top.Shape, 10)

    part = G.create(doc, top.Name, face)
    data = G.dataOf(part)
    check("Klemmlänge 25 mm", near(data.ClampLength.Value, 25), "({:.3f})".format(data.ClampLength.Value))
    check("zwei Teile geklemmt", len(data.ClampedParts) == 2, str(list(data.ClampedParts)))
    roles = itemsByRole(data)
    screw = roles["screw"][0]
    need = 25 + 2.5 + 2.5 + 10.8 + 2.0
    check("Schraubenlänge = kürzeste Normlänge ≥ {:.1f}".format(need), screw.Length == "45", screw.Length)
    nut = roles["nut"][-1]
    nz = gz(nut)
    # Material von z=10 bis z=-15; darunter Scheibe 2.5 und Mutter 10.8
    check("Mutter bündig unter Scheibe", near(nz[1], -17.5) and near(nz[0], -28.3), "z={:.2f}..{:.2f}".format(*nz))
    wz = gz(roles["head"][0])
    check("Kopfscheibe auf der Oberseite", near(wz[0], 10) and near(wz[1], 12.5), "z={:.2f}..{:.2f}".format(*wz))
    sz = gz(screw)
    check("Schraubenkopf auf der Scheibe", near(sz[0], 12.5 - 45) and sz[1] > 12.5, "z={:.2f}..{:.2f}".format(*sz))

    doc.recompute()
    hd = data.HoleDiameter.Value
    check("Bohrungs-Ø ISO 273 mittel = 13.5", near(hd, 13.5))
    import math

    hole_vol = math.pi * (hd / 2) ** 2
    check("Bohrung im oberen Blech", near(vol_top - top.Shape.Volume, hole_vol * 10, 1.0),
          "ΔV={:.1f}".format(vol_top - top.Shape.Volume))
    check("Bohrung im unteren Blech", near(vol_bot - bot.Shape.Volume, hole_vol * 15, 1.0),
          "ΔV={:.1f}".format(vol_bot - bot.Shape.Volume))
    check("Formen gültig", top.Shape.isValid() and bot.Shape.isValid())

    G.rebuild(part)
    check("Neu ermitteln trotz eigener Bohrung", near(data.ClampLength.Value, 25),
          "({:.3f})".format(data.ClampLength.Value))

    data.Reverse = True
    G.rebuild(part)
    roles = itemsByRole(data)
    check("Umgekehrt: Kopf unten", gz(roles["head"][0])[1] <= -15 + 0.05, "z={:.2f}..{:.2f}".format(*gz(roles["head"][0])))
    check("Umgekehrt: Mutter oben", gz(roles["nut"][-1])[0] >= 12.5 - 0.05, "z={:.2f}..{:.2f}".format(*gz(roles["nut"][-1])))
    data.Reverse = False

    data.CheckingDistance = 12
    G.rebuild(part)
    check("Prüfabstand 12: nur oberes Blech", near(data.ClampLength.Value, 10) and len(data.ClampedParts) == 1,
          "({:.2f}, {})".format(data.ClampLength.Value, list(data.ClampedParts)))
    check("Bohrung nur noch oben", len(data.HoleFeatures) == 1 and near(bot.Shape.Volume, vol_bot, 0.01))
    data.CheckingDistance = 100

    data.NutSide = ["ISO7089", "ISO4032", "ISO4035"]
    G.rebuild(part)
    roles = itemsByRole(data)
    nuts = roles["nut"]
    z1, z2 = gz(nuts[1]), gz(nuts[2])
    check("Kontermutter unter der Mutter", len(nuts) == 3 and near(z2[1], z1[0]), "z={:.2f} / {:.2f}".format(z1[0], z2[1]))
    check("Länge mit Kontermutter", roles["screw"][0].Length == "50", roles["screw"][0].Length)

    data.OffsetX = 20
    data.OffsetY = -10
    G.rebuild(part)
    p = part.Placement.Base
    check("Versatz verschiebt Garnitur", near(abs(p.x - 50), 20) or near(abs(p.y - 30), 20), str(p))

    # Randabstaende fuer die direkte Platzierung (Blech 100 x 60, Mitte 50/30)
    pt = App.Vector(30, 20, 10)
    dists = {n: round(d, 2) for n, _, d in G.edgeDistances(data, pt)}
    check("Randabstände", sorted(dists.values()) == [20.0, 30.0, 40.0, 70.0], str(dists))
    ox, oy = G.offsetsFromPoint(data, pt)
    data.OffsetX, data.OffsetY = ox, oy
    G.rebuild(part, measure=False)
    check("Punkt → Versatz → Lage", (part.Placement.Base - pt).Length < 1e-6, str(part.Placement.Base))

    tmp = os.path.join(tempfile.gettempdir(), "aet_garnitur_test.FCStd")
    doc.saveAs(tmp)
    App.closeDocument(doc.Name)
    doc = App.openDocument(tmp)
    doc.recompute()
    bad = [o.Name for o in doc.Objects if hasattr(o, "Shape") and o.isDerivedFrom("Part::Feature") and not o.Shape.isNull() and not o.Shape.isValid()]
    errs = [o.Name for o in doc.Objects if "Invalid" in o.State or "Error" in o.State]
    check("Speichern und Wiederöffnen", not bad and not errs, str(bad + errs))
    part = [o for o in doc.Objects if G.isGarniturPart(o)][0]
    G.rebuild(part)
    check("Nach Wiederöffnen neu ermitteln", near(G.dataOf(part).ClampLength.Value, 25))
    App.closeDocument(doc.Name)


def testAssembly():
    import math

    import JointObject
    from freecad.aet import DofPattern

    doc = App.newDocument("GarniturAsm")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")
    top = plateBody(doc, "Oben", 0, 10, parent=asm)
    bot = plateBody(doc, "Unten", -15, 15, parent=asm)
    for b in (top, bot):
        g = jg.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(g, b)
    doc.recompute()
    vol_top, vol_bot = top.Shape.Volume, bot.Shape.Volume
    face = topFaceName(top.Shape, 10)

    part = G.create(doc, asm.Name, top.Name + "." + face)
    data = G.dataOf(part)
    check("Assembly: Garnitur ist Bauteil der Baugruppe", part in asm.Group)
    check("Assembly: Klemmlänge 25", near(data.ClampLength.Value, 25), "({:.3f})".format(data.ClampLength.Value))
    check("Assembly: DoF-Bindung zum Blech", bool(data.HoldJoint) and doc.getObject(data.HoldJoint) is not None,
          data.HoldJoint)
    check("Assembly: Bindung gehört zum Bauteil der Fläche", data.Component == top.Name, data.Component)

    pat = DofPattern.createPattern(asm, part, "Rechteck")
    pat.Count1, pat.Spacing1, pat.Dir1 = 3, 20, App.Vector(1, 0, 0)
    pat.Count2 = 1
    DofPattern.syncPattern(pat)
    doc.recompute()
    hole_vol = math.pi * (data.HoleDiameter.Value / 2) ** 2
    check("Anordnung: 3 Bohrungen oben", near(vol_top - top.Shape.Volume, 3 * hole_vol * 10, 2.0),
          "ΔV={:.1f} erwartet {:.1f}".format(vol_top - top.Shape.Volume, 3 * hole_vol * 10))
    check("Anordnung: 3 Bohrungen unten", near(vol_bot - bot.Shape.Volume, 3 * hole_vol * 15, 2.0),
          "ΔV={:.1f}".format(vol_bot - bot.Shape.Volume))

    try:
        asm.solve()
    except Exception as e:
        print("solve:", e)
    doc.recompute()
    insts = G.instances(part)
    xs = sorted(round(p.Base.x, 2) for p in insts)
    check("Nach Lösen: Garnitur + 2 Kopien an x, x+20, x+40", len(xs) == 3 and near(xs[1] - xs[0], 20) and near(xs[2] - xs[1], 20),
          str(xs))
    check("Nach Lösen: Bohrungen unverändert", near(vol_top - top.Shape.Volume, 3 * hole_vol * 10, 2.0))
    check("Assembly: Formen gültig", top.Shape.isValid() and bot.Shape.isValid())

    # Blech samt Garnitur verschieben: Erdung des oberen Blechs entfernen,
    # unteres bleibt; oberes wird verschoben -> nach dem Loesen folgt die Garnitur
    data.OffsetX = -10
    G.rebuild(part, measure=False)
    DofPattern.syncPattern(pat)
    doc.recompute()
    xs2 = sorted(round(p.Base.x, 2) for p in G.instances(part))
    check("Versatz wirkt auch auf Kopien", near(xs2[0] - xs[0], -10) and near(xs2[2] - xs[2], -10), str(xs2))
    check("Bohrungen folgen dem Versatz", near(vol_top - top.Shape.Volume, 3 * hole_vol * 10, 2.0))
    App.closeDocument(doc.Name)


class _RefHolder:
    def __init__(self, obj):
        obj.Proxy = self
        obj.addProperty("App::PropertyXLinkSub", "Ref")

    def execute(self, obj):
        pass


def _broken(value):
    return bool(value) and any(s.startswith("?") for s in value[1])


def testRefsMirror():
    """Bezuege bleiben nach dem Bohren gueltig; Spiegel-Teile; Lochspiel je Teil; Loeschen."""
    import math

    import JointObject
    from freecad.aet import DofCore
    from freecad.aet import DofPattern

    doc = App.newDocument("GarniturRefs")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")
    # Winkel: Feature mit eigener Lage (wie SheetMetal-Grundform): x -60..0, y 0..100
    winkel = doc.addObject("PartDesign::Body", "Winkel")
    asm.addObject(winkel)
    box = winkel.newObject("PartDesign::AdditiveBox", "WinkelBox")
    box.Length, box.Width, box.Height = 100, 60, 10
    box.Placement = App.Placement(App.Vector(), App.Rotation(App.Vector(0, 0, 1), 90))
    bot = plateBody(doc, "Unten", -15, 15, size=(200, 60), parent=asm)
    bot.Placement.Base.x = -160
    for b in (winkel, bot):
        g = jg.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(g, b)
    doc.recompute()
    side = [("Face%d" % i) for i, f in enumerate(winkel.Shape.Faces, 1)
            if f.Surface.TypeId == "Part::GeomPlane" and near(f.CenterOfMass.y, 100)][0]
    ref = doc.addObject("App::FeaturePython", "Bezug")
    _RefHolder(ref)
    ref.Ref = (winkel, [side])
    dj = DofCore.createDofJoint(asm, [winkel, ["", ""]], [bot, ["", ""]])
    DofCore.captureCurrent(dj)
    DofCore.syncHelpers(dj)
    doc.recompute()
    vol_w = winkel.Shape.Volume

    face = topFaceName(winkel.Shape, 10)
    part = G.create(doc, asm.Name, winkel.Name + "." + face)
    data = G.dataOf(part)
    doc.recompute()
    hole_vol = math.pi * (data.HoleDiameter.Value / 2) ** 2
    check("Gedrehtes Feature: Bohrung geschnitten", near(vol_w - winkel.Shape.Volume, hole_vol * 10, 1.0),
          "ΔV={:.1f}".format(vol_w - winkel.Shape.Volume))
    check("Bezug auf Seitenfläche bleibt gültig", not _broken(ref.Ref), str(ref.Ref[1]))
    helpers_ok = not any(_broken(h.Reference1) or _broken(h.Reference2) for h in dj.Helpers)
    check("DoF-Hilfsbindungen gültig", helpers_ok)
    G.remove(part)
    doc.recompute()
    check("Löschen: Body wieder sichtbar", winkel.Tip.Visibility and near(winkel.Shape.Volume, vol_w, 0.01),
          "{} {}".format(winkel.Tip.Name, winkel.Tip.Visibility))

    # Spiegelung des Winkels an x = -70 -> x -140..-80, ueber dem unteren Blech
    pat = DofPattern.createPattern(asm, winkel, "Spiegeln")
    pat.PlaneBase = App.Vector(-70, 0, 0)
    pat.PlaneNormal = App.Vector(1, 0, 0)
    DofPattern.syncPattern(pat)
    doc.recompute()
    copy = [c for c in pat.Copies if c is not None][0]
    mshape = pat.MirrorShape
    mirror = DofPattern.mirrorResult(mshape)  # Spiegelkoerper traegt die Form
    check("Spiegelkörper: Part::Feature, Kopie verlinkt darauf, Spiegelform leer",
          mirror is not None and mirror.TypeId == "Part::Feature" and copy.LinkedObject == mirror and mshape.Shape.isNull(),
          "{} / {}".format(mirror and mirror.TypeId, copy.LinkedObject.Name))
    vol_m, vol_b = mirror.Shape.Volume, bot.Shape.Volume
    face = topFaceName(Part.getShape(copy), 10)
    part = G.create(doc, asm.Name, copy.Name + "." + face)
    data = G.dataOf(part)
    doc.recompute()
    check("Spiegel: zwei Teile geklemmt", sorted(data.ClampedTargets) == sorted([mirror.Name, bot.Name]),
          str(list(data.ClampedTargets)))
    check("Spiegel: Bohrung im gespiegelten Teil", near(vol_m - mirror.Shape.Volume, hole_vol * 10, 1.0),
          "ΔV={:.1f}".format(vol_m - mirror.Shape.Volume))
    check("Spiegel: kein Bohrungskörper nötig", data.HoleTool is None)

    G.setHoleOverride(data, mirror.Name, "2")
    G.setHoleOverride(data, bot.Name, "grob")
    G.rebuild(part, measure=False)
    check("Lochspiel je Teil: Ø", near(G.holeDiameterFor(data, mirror.Name), 14) and near(G.holeDiameterFor(data, bot.Name), 14.5),
          "{} / {}".format(G.holeDiameterFor(data, mirror.Name), G.holeDiameterFor(data, bot.Name)))
    check("Lochspiel je Teil: Spiegel Ø 14", near(vol_m - mirror.Shape.Volume, math.pi * 49 * 10, 1.0),
          "ΔV={:.1f}".format(vol_m - mirror.Shape.Volume))
    check("Lochspiel je Teil: Blech Ø 14,5", near(vol_b - bot.Shape.Volume, math.pi * 7.25 ** 2 * 15, 1.0),
          "ΔV={:.1f}".format(vol_b - bot.Shape.Volume))
    G.setHoleOverride(data, bot.Name, "")
    check("Lochspiel zurück auf Standard", G.holeDiameterFor(data, bot.Name) == data.HoleDiameter.Value)

    G.remove(part)
    doc.recompute()
    check("Löschen: Spiegel ohne Bohrung", near(mirror.Shape.Volume, vol_m, 0.01) and not mshape.HoleSources)
    check("Löschen: Blech sichtbar", bot.Tip.Visibility and near(bot.Shape.Volume, vol_b, 0.01))

    # Original bewegt sich (z. B. geaenderte Bindung): Spiegelung erkennt das und folgt gespiegelt
    check("Spiegelung aktuell", not DofPattern.stalePatterns(doc))
    winkel.Placement.Base.x += 10
    doc.recompute()
    check("Original bewegt: Spiegelung veraltet", DofPattern.stalePatterns(doc) == [pat])
    for p in DofPattern.stalePatterns(doc):
        DofPattern.syncPattern(p)
    doc.recompute()
    wb, cb = winkel.Shape.BoundBox, Part.getShape(copy).BoundBox
    check("Spiegelung folgt gespiegelt", near(cb.XMin, -140 - wb.XMax, 0.01) and near(cb.XMax, -140 - wb.XMin, 0.01)
          and not DofPattern.stalePatterns(doc), "Kopie x={:.1f}..{:.1f}, Original x={:.1f}..{:.1f}".format(cb.XMin, cb.XMax, wb.XMin, wb.XMax))
    App.closeDocument(doc.Name)


def testPatternFollows():
    """Original bewegt/gedreht: Anordnungen passen ihre Kopien an."""
    import UtilsAssembly
    import JointObject
    from freecad.aet import DofPattern

    doc = App.newDocument("Nachziehen")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")
    teil = plateBody(doc, "Teil", 0, 10, parent=asm)
    g = jg.newObject("App::FeaturePython", "GroundedJoint")
    JointObject.GroundedJoint(g, teil)
    doc.recompute()
    pats = {}
    for typ in ("Radial", "Rechteck"):
        p = DofPattern.createPattern(asm, teil, typ)
        if typ == "Radial":
            p.AxisBase, p.AxisDir, p.RadialCount = App.Vector(0, -200, 0), App.Vector(0, 0, 1), 2
        else:
            p.Count1, p.Spacing1, p.Dir1, p.Count2 = 2, 150, App.Vector(1, 0, 0), 1
        DofPattern.syncPattern(p)
        pats[typ] = p
    doc.recompute()

    def fits(p):
        ps = UtilsAssembly.getGlobalPlacement(DofPattern.wholeRef(teil))
        want = ps * DofPattern.instanceTransforms(p)[0]
        have = p.Copies[0].Placement
        return have.Base.distanceToPoint(want.Base) < 0.01 and all(
            have.Rotation.multVec(v).distanceToPoint(want.Rotation.multVec(v)) < 1e-4
            for v in (App.Vector(1, 0, 0), App.Vector(0, 1, 0)))

    check("Anordnungen aktuell", not DofPattern.stalePatterns(doc))
    teil.Placement.Base.x += 25
    doc.recompute()
    check("Verschoben: nur Radial veraltet", DofPattern.stalePatterns(doc) == [pats["Radial"]])
    teil.Placement.Rotation = App.Rotation(App.Vector(0, 1, 0), 30)
    doc.recompute()
    check("Gedreht: beide Anordnungen veraltet", len(DofPattern.stalePatterns(doc)) == 2)
    for p in DofPattern.stalePatterns(doc):
        DofPattern.syncPattern(p)
    doc.recompute()
    for typ, p in pats.items():
        check("{}-Anordnung folgt dem Original".format(typ), fits(p), str(p.Copies[0].Placement))
    check("Anordnungen danach aktuell", not DofPattern.stalePatterns(doc))
    for p in pats.values():
        p.SourceKey = ""  # Datei aus aelterer Version
    check("Alte Datei, Kopien passen: nichts zu tun", not DofPattern.stalePatterns(doc))
    App.closeDocument(doc.Name)


def testBoltGroup():
    import math

    check("Abstände '2*40 30'", G.parseSpacing("2*40 30") == [40.0, 40.0, 30.0])
    check("Abstände mit Komma", G.parseSpacing("12,5; x 3*1") == [12.5, 1.0, 1.0, 1.0])
    doc = App.newDocument("Lochbild")
    top = plateBody(doc, "Oben", 0, 10)
    bot = plateBody(doc, "Unten", -15, 15)
    doc.recompute()
    vt, vb = top.Shape.Volume, bot.Shape.Volume
    part = G.create(doc, top.Name, topFaceName(top.Shape, 10))
    data = G.dataOf(part)
    data.PatternX, data.PatternY = "2*40", "30"
    data.OffsetX, data.OffsetY = -40, -15
    G.rebuild(part)
    pos = G.boltPositions(data)
    check("Lochbild 3 × 2", len(pos) == 6 and pos[-1] == (80.0, 30.0), str(pos))
    check("Lochbild: Teile je Schraube", len(data.Items) == 6 * 4, str(len(data.Items)))
    hv = math.pi * (data.HoleDiameter.Value / 2) ** 2
    check("Lochbild: 6 Bohrungen oben", near(vt - top.Shape.Volume, 6 * hv * 10, 2.0), "ΔV={:.1f}".format(vt - top.Shape.Volume))
    check("Lochbild: 6 Bohrungen unten", near(vb - bot.Shape.Volume, 6 * hv * 15, 2.0))
    screws = [it for r, it in zip(data.ItemRoles, data.Items) if r == "screw"]
    xs = sorted(round(gz(s)[0], 2) for s in screws)
    check("Lochbild: alle Schrauben gleich lang", len(set(s.Length for s in screws)) == 1 and xs[0] == xs[-1], str([s.Length for s in screws]))
    check("Lochbild: Bezeichnung", part.Label.startswith("Garnitur 6×M12x45"), part.Label)
    data.PatternCentered = True
    G.rebuild(part, measure=False)
    pos = G.boltPositions(data)
    check("Lochbild mittig", pos[0] == (-40.0, -15.0) and pos[-1] == (40.0, 15.0), str(pos))
    data.PatternX = data.PatternY = ""
    data.PatternCentered = False
    data.OffsetX = data.OffsetY = 0
    G.rebuild(part)
    check("Zurück auf eine Schraube", len(data.Items) == 4 and near(vt - top.Shape.Volume, hv * 10, 1.0))
    App.closeDocument(doc.Name)


def setSuffixes(on):
    from freecad.aet import AetLabel

    App.ParamGet(AetLabel.PARAM).SetBool(AetLabel.SUFFIXES, on)


def testNoSuffixes():
    """Vorgabe: Kopien heissen wie das Teil; Umschalten passt offene Dokumente an."""
    import re

    import JointObject
    from freecad.aet import DofPattern
    from freecad.aet import AetLabel
    from freecad.aet import FstHole

    App.ParamGet(AetLabel.PARAM).RemBool(AetLabel.SUFFIXES)
    dup = App.ParamGet("User parameter:BaseApp/Preferences/Document")
    before = dup.GetBool("DuplicateLabels", False)
    dup.SetBool("DuplicateLabels", False)
    doc = App.newDocument("Namen")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")
    lasche = plateBody(doc, "Lasche", 0, 10, parent=asm)
    g = jg.newObject("App::FeaturePython", "GroundedJoint")
    JointObject.GroundedJoint(g, lasche)
    doc.recompute()
    pat = DofPattern.createPattern(asm, lasche, "Rechteck")
    pat.Count1, pat.Spacing1, pat.Dir1, pat.Count2 = 3, 150, App.Vector(1, 0, 0), 1
    DofPattern.syncPattern(pat)
    mir = DofPattern.createPattern(asm, lasche, "Spiegeln")
    mir.PlaneBase, mir.PlaneNormal = App.Vector(-50, 0, 0), App.Vector(1, 0, 0)
    DofPattern.syncPattern(mir)
    doc.recompute()
    part = G.create(doc, asm.Name, lasche.Name + "." + topFaceName(lasche.Shape, 10))
    doc.recompute()
    copies = list(pat.Copies) + list(mir.Copies)
    bolts = [part] + G.followersOf(part)
    names = lambda objs: sorted(o.Label for o in objs)
    bolt = names(bolts)[0]
    check("Ohne Zusaetze: Kopien heissen wie das Teil", names(copies) == ["Lasche"] * 3, str(names(copies)))
    check("Ohne Zusaetze: Garnituren ohne Nummer",
          names(bolts) == [bolt] * 4 and bolt.startswith("Garnitur 1×M") and not bolt[-3:].isdigit(), str(names(bolts)))
    check("Ohne Zusaetze: Spiegelform ohne '(gespiegelt)'", mir.MirrorShape.Label == "Lasche", mir.MirrorShape.Label)
    check("Ohne Zusaetze: Muster heissen wie das Teil", names([pat, mir]) == ["Lasche"] * 2, str(names([pat, mir])))
    check("FreeCAD-Einstellung 'doppelte Bezeichnungen' bleibt unveraendert",
          not dup.GetBool("DuplicateLabels", False))
    from freecad.aet import AetPrefs

    doc.UndoMode = 1
    AetPrefs.apply(True)
    check("Zusaetze ein: offenes Dokument wird nummeriert",
          names(copies) == ["Lasche 002", "Lasche 003", "Lasche 004"]
          and names(bolts) == ["{} {:03d}".format(bolt, i) for i in range(1, 5)]
          and part.Label == bolt + " 001" and mir.MirrorShape.Label == "Lasche (gespiegelt)",
          str(names(copies) + names(bolts) + [mir.MirrorShape.Label]))
    check("Zusaetze ein: Muster mit Art im Namen",
          names([pat, mir]) == ["Rechteck-Anordnung Lasche", "Spiegelung Lasche"], str(names([pat, mir])))
    AetPrefs.apply(False)
    check("Zusaetze aus: Muster wieder ohne", names([pat, mir]) == ["Lasche"] * 2, str(names([pat, mir])))
    check("Zusaetze aus: offenes Dokument wieder ohne",
          names(copies) == ["Lasche"] * 3 and names(bolts) == [bolt] * 4, str(names(copies) + names(bolts)))
    doc.undo()
    check("Zusaetze umschalten: rueckgaengig", names(copies)[0] == "Lasche 002", str(names(copies)))
    doc.redo()
    # aeltere Datei bzw. von Hand entfernte Nummer: Name gilt weiter als automatisch
    c = pat.Copies[0]
    c.AetAutoLabel = "Lasche 002"
    DofPattern.syncPattern(pat)
    check("Von Hand entfernte Nummer gilt als automatisch", c.Label == "Lasche" and c.AetAutoLabel == "Lasche", c.Label)
    # Nummern von Hand entfernt, Merker noch mit Nummer: Name folgt weiter Durchmesser, Anzahl, Laenge
    dup.SetBool("DuplicateLabels", True)
    data = G.dataOf(part)
    for i, o in enumerate(bolts, 1):
        o.AetAutoLabel = "{} {:03d}".format(bolt, i)
    data.Diameter = "M8"
    G.rebuild(part)
    DofPattern.syncPattern(pat)
    DofPattern.syncPattern(mir)
    m8 = part.Label
    check("Garnitur ohne Nummer folgt dem Durchmesser (auch Kopien)",
          m8.startswith("Garnitur 1×M8x") and names(bolts) == [m8] * 4, str(names(bolts)))
    data.PatternX = "30"
    G.rebuild(part)
    check("Garnitur ohne Nummer folgt der Anzahl", part.Label.startswith("Garnitur 2×M8x"), part.Label)
    plateBody(doc, "Unten", -20, 20, size=(100, 60), parent=asm)
    doc.recompute()
    G.rebuild(part)
    long = part.Label
    check("Garnitur ohne Nummer folgt der Laenge",
          long.startswith("Garnitur 2×M8x") and long != m8.replace("1×", "2×"), "{} -> {}".format(m8, long))
    holds = [o.Label for o in doc.Objects if "→" in o.Label] + [f.Label for f in FstHole._features(data)]
    check("Bindungen und Bohrungen ohne Nummer von FreeCAD",
          not any(re.search(r"\d{3}( \[|\)?$)", l) for l in holds), str(holds))
    part.Label = "Tischbein"
    data.Diameter = "M10"
    G.rebuild(part)
    check("Garnitur mit eigenem Namen bleibt", part.Label == "Tischbein", part.Label)
    dup.SetBool("DuplicateLabels", before)
    App.closeDocument(doc.Name)


def testFollowers():
    """Garnitur nachtraeglich auf einem angeordneten/gespiegelten Bauteil."""
    import math

    import JointObject
    from freecad.aet import DofPattern
    from freecad.aet import DofCore

    doc = App.newDocument("Folge")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")
    lasche = plateBody(doc, "Lasche", 0, 10, parent=asm)
    bot = plateBody(doc, "Unten", -15, 15, size=(700, 60), parent=asm)
    bot.Placement.Base.x = -250
    for b in (lasche, bot):
        g = jg.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(g, b)
    doc.recompute()
    # Muster zuerst, Garnitur danach
    pat = DofPattern.createPattern(asm, lasche, "Rechteck")
    pat.Count1, pat.Spacing1, pat.Dir1, pat.Count2 = 2, 150, App.Vector(1, 0, 0), 1
    DofPattern.syncPattern(pat)
    mir = DofPattern.createPattern(asm, lasche, "Spiegeln")
    mir.PlaneBase, mir.PlaneNormal = App.Vector(-50, 0, 0), App.Vector(1, 0, 0)
    DofPattern.syncPattern(mir)
    doc.recompute()
    vl, vb = lasche.Shape.Volume, bot.Shape.Volume
    mshape = DofPattern.mirrorResult(mir.MirrorShape)

    part = G.create(doc, asm.Name, lasche.Name + "." + topFaceName(lasche.Shape, 10))
    data = G.dataOf(part)
    doc.recompute()
    hv = math.pi * (data.HoleDiameter.Value / 2) ** 2
    fol = G.followersOf(part)
    check("Folge-Garnituren: Anordnung + Spiegel", len(fol) == 2, str([f.Label for f in fol]))
    copies = [c for c in list(pat.Copies) + list(mir.Copies) if c is not None]
    check("Bezeichnung Kopien: Lasche 002/003 (Original = 001)",
          sorted(c.Label for c in copies) == ["Lasche 002", "Lasche 003"], str([c.Label for c in copies]))
    gl = sorted([part.Label] + [f.Label for f in fol])
    base = DofCore.baseName(part.Label)
    check("Bezeichnung Garnituren: 001/002/003",
          gl == [base + " 001", base + " 002", base + " 003"] and base.startswith("Garnitur 1×M"), str(gl))
    pg = DofPattern._plainGroup(lasche)
    check("Bauteilgruppe: Original + Kopien, 'Lasche (3×)'",
          DofPattern.isPartGroup(pg) and pg.Label == "Lasche (3×)"
          and all(DofPattern._plainGroup(c) is pg for c in copies),
          pg.Label if pg else "keine Gruppe")
    grp = G.connectorGroup(asm)
    check("Gruppe Verbindungsmittel: Garnitur + Kopien darin",
          part in grp.Group and all(f in grp.Group for f in fol) and grp in asm.Group,
          str([o.Label for o in grp.Group]))
    # Material: Garnitur -> Einzelteile, Gruppe -> Garnituren
    import Materials

    mats = {m.Name: m for m in Materials.MaterialManager().Materials.values()}
    steel, brass = mats["Steel-Generic"], mats["Brass-Generic"]
    items = lambda p: [i for i in G.dataOf(p).Items if i is not None]
    part.ShapeMaterial = steel
    check("Material der Garnitur an Schraube/Scheibe/Mutter",
          all(i.ShapeMaterial.UUID == steel.UUID for i in items(part)), str([i.ShapeMaterial.Name for i in items(part)]))
    grp.ShapeMaterial = brass
    check("Material der Gruppe an Garnitur und Einzelteile",
          part.ShapeMaterial.UUID == brass.UUID and all(i.ShapeMaterial.UUID == brass.UUID for i in items(part)),
          part.ShapeMaterial.Name)
    G.rebuild(part)
    check("Material bleibt nach Neuberechnen", all(i.ShapeMaterial.UUID == brass.UUID for i in items(part)))
    # aeltere Datei: Garnituren direkt in der Baugruppe -> werden verschoben
    for o in [part] + fol:
        grp.removeObject(o)
        asm.addObject(o)
    doc.recompute()
    moved = G.groupConnectors(asm)
    doc.recompute()
    check("Alte Datei: Garnituren in die Gruppe verschoben", moved == 3 and part in grp.Group, str(moved))
    names = {"Garnitur 4× M6x16 001": True, "Garnitur M10x25": True, "Garnitur 1×M10x25 003": True,
             "Garnitur 2×M10x25": True, "Schrauben Tischbein": False, "Garnitur links": False}
    check("Schema-Namen werden nachgefuehrt, eigene nicht",
          all(G.isAutoGarniturLabel(k) == v for k, v in names.items()),
          str({k: G.isAutoGarniturLabel(k) for k in names}))
    c0 = copies[0]
    c0.Label = "Mein Name"
    DofPattern.syncPattern(DofPattern.patternOf(c0) if hasattr(DofPattern, "patternOf") else pat)
    DofPattern.syncPattern(mir)
    check("Eigener Name bleibt nach Neuberechnen", c0.Label == "Mein Name", c0.Label)
    check("Lasche: nur eine Bohrung (keine doppelte)", near(vl - lasche.Shape.Volume, hv * 10, 1.0),
          "ΔV={:.1f}".format(vl - lasche.Shape.Volume))
    check("Spiegel: Bohrung einmal (vom Original)", near(mshape.Shape.Volume, lasche.Shape.Volume, 0.5),
          "{:.1f} / {:.1f}".format(mshape.Shape.Volume, lasche.Shape.Volume))
    check("Unterteil: 3 Bohrungen", near(vb - bot.Shape.Volume, 3 * hv * 15, 2.0), "ΔV={:.1f}".format(vb - bot.Shape.Volume))
    centers = sorted(round(f[1].Base.x, 2) for f in G.instanceList(part))
    check("Lagen: Original, Kopie +150, Spiegel", centers == [-150.0, 50.0, 200.0], str(centers))
    fm = [f for f in fol if mir.Name == getattr(f, G.FOLLOW_PATTERN)][0]
    zf = G.childFrame(G.parentFrameOf(fm), fm).Rotation.multVec(App.Vector(0, 0, 1))
    check("Gespiegelte Garnitur zeigt nach oben", near(zf.z, 1.0, 1e-6), str(zf))

    pat.Count1 = 3
    DofPattern.syncPattern(pat)
    doc.recompute()
    check("Mehr Kopien: Folge-Garnituren nachgezogen", len(G.followersOf(part)) == 3)
    check("Unterteil: 4 Bohrungen", near(vb - bot.Shape.Volume, 4 * hv * 15, 2.0), "ΔV={:.1f}".format(vb - bot.Shape.Volume))

    pat.IncludeGarnituren = False
    DofPattern.syncPattern(pat)
    doc.recompute()
    check("Mitkopieren aus: nur noch Spiegel-Garnitur", len(G.followersOf(part)) == 1, str(len(G.followersOf(part))))
    check("Mitkopieren aus: Unterteil 2 Bohrungen (Original + Spiegel)", near(vb - bot.Shape.Volume, 2 * hv * 15, 2.0), "ΔV={:.1f}".format(vb - bot.Shape.Volume))
    pat.IncludeGarnituren = True
    DofPattern.syncPattern(pat)
    doc.recompute()
    check("Mitkopieren wieder an", len(G.followersOf(part)) == 3 and near(vb - bot.Shape.Volume, 4 * hv * 15, 2.0))

    # Spiegelung einer Spiegelung: die Garnitur auf der ersten Spiegelkopie kommt mit
    copy1 = [c for c in mir.Copies if c is not None][0]
    mir2 = DofPattern.createPattern(asm, copy1, "Spiegeln")
    mir2.PlaneBase, mir2.PlaneNormal = App.Vector(-180, 0, 0), App.Vector(1, 0, 0)
    DofPattern.syncPattern(mir2)
    doc.recompute()
    f2 = [f for f in G.followersOf(part) if getattr(f, G.FOLLOW_PATTERN) == mir2.Name]
    xs = [round(G.childFrame(G.parentFrameOf(f), f).Base.x, 2) for f in f2]
    check("Spiegelung der Spiegelung: Garnitur mitkopiert", len(f2) == 1 and xs == [-210.0], str(xs))
    if f2:
        zf2 = G.childFrame(G.parentFrameOf(f2[0]), f2[0]).Rotation.multVec(App.Vector(0, 0, 1))
        check("… zeigt nach oben", near(zf2.z, 1.0, 1e-6), str(zf2))
    check("… Unterteil 5 Bohrungen", near(vb - bot.Shape.Volume, 5 * hv * 15, 2.0), "ΔV={:.1f}".format(vb - bot.Shape.Volume))
    m2 = mir2.MirrorShape
    b2 = DofPattern.mirrorResult(m2)
    check("… Spiegel der Spiegelung hat die Bohrung (über die Geometrie)", near(b2.Shape.Volume, lasche.Shape.Volume, 0.5),
          "{:.1f} / {:.1f}".format(b2.Shape.Volume, lasche.Shape.Volume))
    # zweite Spiegelung wieder loeschen
    for j in list(mir2.Joints):
        if j is not None:
            DofCore.deleteDofJoint(j)
    for c in list(mir2.Copies):
        doc.removeObject(c.Name)
    DofPattern.removeMirror(m2)
    doc.removeObject(mir2.Name)
    G.cleanupOrphans(doc)
    doc.recompute()
    check("… gelöscht: wieder 3 Folge-Garnituren, 4 Bohrungen",
          len(G.followersOf(part)) == 3 and near(vb - bot.Shape.Volume, 4 * hv * 15, 2.0),
          "{} / ΔV={:.1f}".format(len(G.followersOf(part)), vb - bot.Shape.Volume))

    # Teil bewegt sich (wie durch den Solver nach den Bohrungen): nachbohren
    from freecad.aet import DofCore
    from freecad.aet import FstHole

    axis = G.garniturFrame(G.dataOf(part)).Base
    probe = App.Vector(axis.x, axis.y, -7.5)  # Mitte des unteren Blechs
    check("Bohrungen aktuell", not FstHole.staleHoles(doc), str([o.Name for o in FstHole.staleHoles(doc)]))
    bot.Placement.Base.y += 20
    doc.recompute()
    stale = FstHole.staleHoles(doc)
    check("Bewegtes Teil: Bohrung erkannt als veraltet", any(FstHole.bodyOf(o) == bot for o in stale if FstHole.isHole(o)),
          str([o.Name for o in stale]))
    for o in stale:
        o.touch()
    doc.recompute()
    check("Nachgebohrt: Bohrung wieder an der Schraube", not bot.Shape.isInside(probe, 0.01, True)
          and not FstHole.staleHoles(doc))
    bot.Placement.Base.y -= 20
    for o in FstHole.staleHoles(doc):
        o.touch()
    doc.recompute()

    # Spiegelung wie im Baum loeschen (Kopie, Spiegelform, Muster; Folge-Garnitur bleibt
    # zunaechst stehen), dann aufraeumen: deren Bohrung im unteren Blech muss weg
    for j in list(mir.Joints):
        if j is not None:
            DofCore.deleteDofJoint(j)
    for c in list(mir.Copies):
        doc.removeObject(c.Name)
    DofPattern.removeMirror(mir.MirrorShape)
    doc.removeObject(mir.Name)
    G.cleanupOrphans(doc)
    doc.recompute()
    check("Spiegelung gelöscht: ihre Folge-Garnitur weg", len(G.followersOf(part)) == 2, str(len(G.followersOf(part))))
    check("Spiegelung gelöscht: Unterteil 3 Bohrungen", near(vb - bot.Shape.Volume, 3 * hv * 15, 2.0),
          "ΔV={:.1f}".format(vb - bot.Shape.Volume))

    # nur das Bauteil der Garnitur loeschen (wie im Baum), dann aufraeumen
    doc.removeObject(part.Name)
    n = G.cleanupOrphans(doc)
    doc.recompute()
    check("Löschen: aufgeräumt", n > 0 and not [o for o in doc.Objects if G.isFollower(o) or G.isData(o)], str(n))
    check("Löschen: Bohrungen im Unterteil weg", near(bot.Shape.Volume, vb, 0.01) and bot.Tip.Visibility,
          "ΔV={:.1f}".format(vb - bot.Shape.Volume))
    check("Löschen: Lasche ohne Bohrung", near(lasche.Shape.Volume, vl, 0.01))
    App.closeDocument(doc.Name)


def testDiameterChange():
    """M12 -> M10 -> M12 mit nur einem Blech: die vorhandene groessere Bohrung darf
    die Messung nicht stoeren (sonst 'kein Material', Scheiben im Blech)."""
    import math
    doc = App.newDocument("Durchmesser")
    top = plateBody(doc, "Blech", 0, 10)
    doc.recompute()
    v0 = top.Shape.Volume
    part = G.create(doc, top.Name, topFaceName(top.Shape, 10))
    data = G.dataOf(part)
    for d, hole in (("M10", 11.0), ("M12", 13.5)):
        data.Diameter = d
        G.rebuild(part)
        roles = itemsByRole(data)
        wz = gz(roles["nut"][0])
        check("{}: Klemmlänge 10".format(d), near(data.ClampLength.Value, 10), data.Status)
        check("{}: Scheibe unter dem Blech".format(d), near(wz[1], 0.0), "z={:.2f}..{:.2f}".format(*wz))
        dv = v0 - top.Shape.Volume
        check("{}: Bohrung Ø{}".format(d, hole), near(dv, math.pi * (hole / 2) ** 2 * 10, 1.0), "ΔV={:.1f}".format(dv))
    App.closeDocument(doc.Name)

    # zwei Schrauben, schraeges Teil darunter: beim Verkleinern misst schon der erste Aufbau wie ein zweiter
    # (der Pruefring der alten, groesseren Bohrung ergibt am schraegen Teil eine andere Klemmlaenge)
    doc = App.newDocument("Verkleinern")
    top = plateBody(doc, "Blech", 0, 10, size=(200, 60))
    slope = doc.addObject("Part::Feature", "Schraeg")
    box = Part.makeBox(200, 60, 8, App.Vector(0, 0, -8))
    box.rotate(App.Vector(0, 30, 0), App.Vector(1, 0, 0), 15)
    slope.Shape = box
    doc.recompute()
    part = G.create(doc, top.Name, topFaceName(top.Shape, 10))
    data = G.dataOf(part)
    data.OffsetX, data.OffsetY = G.offsetsFromPoint(data, App.Vector(100, 30, 10))
    data.PatternX = "60"
    data.PatternCentered = True
    for simple in (False, True):
        data.Simplified = simple
        data.Diameter = "M20"
        G.rebuild(part)
        data.Diameter = "M8"
        check("Verkleinern: Teile passen nicht mehr zur Größe (Eigenschaften-Editor)", G.needsItemUpdate(part))
        G.rebuild(part)
        check("Verkleinern: Teile passen zur Größe", not G.needsItemUpdate(part))
        first = (round(data.ClampLength.Value, 4), [round(c, 4) for c in data.BoltClamps])
        G.rebuild(part)
        second = (round(data.ClampLength.Value, 4), [round(c, 4) for c in data.BoltClamps])
        items = list(data.Items)
        check("Verkleinern (vereinfacht={}): 2 Schrauben, alle M8".format(simple),
              len(items) == 2 * len(G._stackSpec(data)) and all(it.Diameter == "M8" for it in items),
              str([it.Diameter for it in items]))
        check("Verkleinern (vereinfacht={}): erster Aufbau misst wie ein zweiter".format(simple), first == second,
              "{} / {}".format(first, second))
        check("Verkleinern (vereinfacht={}): schräges Teil geklemmt".format(simple), "Schraeg" in data.ClampedTargets,
              str(list(data.ClampedTargets)))
    App.closeDocument(doc.Name)


def testSimplified():
    """Vereinfachte Darstellung: gleiche Laengen und Lagen, einfache Koerper, Gruppe schaltet alle."""
    from freecad.aet import FstSimple

    doc = App.newDocument("Einfach")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    asm.newObject("Assembly::JointGroup", "Joints")
    top = plateBody(doc, "Oben", 0, 10, parent=asm)
    plateBody(doc, "Unten", -15, 15, parent=asm)
    doc.recompute()
    part = G.create(doc, top.Name, topFaceName(top.Shape, 10))
    data = G.dataOf(part)
    data.HeadSide = ["ISO7089"]
    data.NutSide = ["ISO7089", "ISO4032"]
    G.rebuild(part)

    def snap():
        res = []
        for it in data.Items:
            s = it.Shape.copy()
            s.Placement = it.getGlobalPlacement()
            bb = s.optimalBoundingBox()
            res.append((it.Type, it.Diameter, round(bb.ZMin, 3), round(bb.ZMax, 3)))
        return data.ScrewLength, round(data.ClampLength.Value, 3), res

    det = snap()
    faces_det = sum(len(it.Shape.Faces) for it in data.Items)
    data.Simplified = True
    G.rebuild(part, measure=False)
    sim = snap()
    check("Vereinfacht: nur einfache Körper", all(FstSimple.isSimple(it) for it in data.Items))
    check("Vereinfacht: gleiche Länge, Klemmlänge, Höhen", sim == det, "{} / {}".format(det, sim))
    check("Vereinfacht: weniger Flächen", sum(len(it.Shape.Faces) for it in data.Items) < faces_det)
    check("Vereinfacht: gültige Formen", all(it.Shape.isValid() and not it.Shape.isNull() for it in data.Items))
    grp = G.connectorGroup(asm)
    grp.Simplified = False  # Gruppe schaltet ihre Garnituren um
    check("Gruppe schaltet Darstellung", data.Simplified is False and G.needsDisplayUpdate(part))
    G.rebuild(part, measure=False)
    check("Zurück zu Fasteners-Teilen", not any(FstSimple.isSimple(it) for it in data.Items) and snap() == det)
    grp.Simplified = True
    part2 = G.create(doc, top.Name, topFaceName(top.Shape, 10))
    check("Neue Garnitur übernimmt die Darstellung der Gruppe",
          G.dataOf(part2).Simplified and all(FstSimple.isSimple(it) for it in G.dataOf(part2).Items))
    App.closeDocument(doc.Name)
    # Sechskantkopf an der Form erkannt, auch wenn die Fasteners-Gruppe uebersetzt ist (deutsches GUI)
    orig = G._group
    try:
        G._group = lambda t: "Außensechskant" if orig(t) == "Hex head" else orig(t)
        FstSimple._DIMS.clear()
        h17 = FstSimple.dims("ISO4017", "M16")["head"]
        h4762 = FstSimple.dims("ISO4762", "M16")["head"]
    finally:
        G._group = orig
        FstSimple._DIMS.clear()
    check("Vereinfacht: Sechskantkopf bei übersetzter Gruppe", h17[0] == "hex" and abs(h17[1] - 12 / math.cos(math.pi / 6)) < 0.3,
          str(h17))
    check("Vereinfacht: Zylinderkopf bleibt Zylinder", h4762[0] == "cyl", str(h4762))


def testBatch():
    """Skript-Schnittstelle: viele Garnituren, eine Neuberechnung am Ende."""
    doc = App.newDocument("Stapel")
    top = plateBody(doc, "Oben", 0, 10, size=(600, 60))
    plateBody(doc, "Unten", -15, 15, size=(600, 60))
    doc.recompute()
    vol_top = top.Shape.Volume
    G.beginBatch(doc)
    G.beginBatch(doc)  # geschachtelt
    parts = []
    with G.batch(doc):
        for k in range(3):
            part = G.create(doc, top.Name, topFaceName(top.Shape, 10))
            d = G.dataOf(part)
            d.OffsetX, d.OffsetY = G.offsetsFromPoint(d, App.Vector(100 + 150 * k, 30, 10))
            G.rebuild(part)
            parts.append(part)
    check("Stapel: Dokument bleibt bis zum Ende unberechnet", "Touched" in top.State and G.inBatch(doc))
    G.endBatch(doc)
    check("Stapel: geschachtelt erst beim äußersten Ende", G.inBatch(doc))
    n = G.endBatch(doc)
    check("Stapel: Ende berechnet alle", n == 3 and not G.inBatch(doc) and "Touched" not in top.State, str(n))
    clamps = [round(G.dataOf(p).ClampLength.Value, 3) for p in parts]
    check("Stapel: Klemmlängen", clamps == [25.0] * 3, str(clamps))
    hole = math.pi * (G.dataOf(parts[0]).HoleDiameter.Value / 2) ** 2 * 10
    check("Stapel: drei Bohrungen", near(vol_top - top.Shape.Volume, 3 * hole, 1.0),
          "{:.1f}".format(vol_top - top.Shape.Volume))
    xs = sorted(round(p.Placement.Base.x) for p in parts)
    check("Stapel: Lagen", xs == [100, 250, 400], str(xs))
    labels = sorted(p.Label for p in parts)
    check("Stapel: automatische Bezeichnung auch ab der zweiten Garnitur",
          all(G.isAutoGarniturLabel(l) and "×M" in l for l in labels), str(labels))
    # aeltere Garnitur mit der Vorgabe 'Garnitur' (ohne Merker) wird beim Neuberechnen benannt
    p = parts[1]
    p.removeProperty("AetAutoLabel")
    p.Label = "Garnitur"
    G.rebuild(p)
    check("Stapel: Vorgabe-Bezeichnung wird nachgeführt", "×M" in p.Label, p.Label)
    # Klemmlaenge analytisch = mit common, auch mit Bohrungen (gekruemmte Flaechen im Strahlbereich)
    res = {}
    for flag in (False, True):
        G.ANALYTIC_CLAMP = flag
        G._CLAMP_CACHE.clear()
        res[flag] = []
        for p in parts:
            G.rebuild(p)
            d = G.dataOf(p)
            res[flag].append((round(d.ClampLength.Value, 4), sorted(d.ClampedTargets)))
    G.ANALYTIC_CLAMP = True
    check("Stapel: Klemmlänge analytisch wie mit common", res[False] == res[True] and res[True][0][0] == 25.0,
          str(res))
    App.closeDocument(doc.Name)


def testClampCache():
    """Klemmlaenge aus dem Zwischenspeicher nur, solange sich nichts geaendert hat."""
    doc = App.newDocument("Cache")
    plateBody(doc, "Oben", 0, 10)
    bot = plateBody(doc, "Unten", -15, 15)
    doc.recompute()
    frame = App.Placement(App.Vector(50, 30, 10), App.Rotation())
    c1, h1 = G.measureClamp(frame, 100, 3)
    n = len(G._CLAMP_CACHE)
    c2, h2 = G.measureClamp(frame, 100, 3)
    check("Cache: gleiches Ergebnis ohne Neumessung", near(c1, 25) and near(c2, 25) and len(h2) == 2
          and len(G._CLAMP_CACHE) == n, "{:.3f} {:.3f} {}".format(c1, c2, len(h2)))
    bot.Placement.Base.z = -20
    doc.recompute()
    c3, _ = G.measureClamp(frame, 100, 3)
    check("Cache: Teil verschoben → neu gemessen", near(c3, 30), "{:.3f}".format(c3))
    box = doc.getObject("UntenBox")
    box.Placement = App.Placement(App.Vector(0, 0, -5), App.Rotation())
    doc.recompute()
    c4, _ = G.measureClamp(frame, 100, 3)
    check("Cache: Form geändert → neu gemessen", near(c4, 35), "{:.3f} (z min {:.1f})".format(c4, bot.Shape.BoundBox.ZMin))
    App.closeDocument(doc.Name)


def testSnap():
    check("Raster grob gezoomt", G.snapStep(5.0) == 50.0)
    check("Raster 5 mm", G.snapStep(0.3) == 5.0, str(G.snapStep(0.3)))
    check("Raster 0,01 mm", G.snapStep(0.0005) == 0.01)
    check("Raster 0,25 mm", G.snapStep(0.02) == 0.25, str(G.snapStep(0.02)))
    check("Runden auf 2,5", G.snapValue(23.9, 2.5) == 25.0 and G.snapValue(-1.2, 2.5) == 0.0)
    # Beschriftung (reine Bildschirm-Geometrie, ohne GUI pruefbar)
    try:
        from freecad.aet import FstGarniturGui as GG
    except Exception:
        return
    w, h = GG.textWidth("12,5"), GG.TEXT_SIZE
    near_ = GG.Placer.labelAnchor((0, 0), (5, 0), w, h)      # kurze Linie: hinter dem Rand
    far_ = GG.Placer.labelAnchor((0, 0), (2000, 0), w, h)    # lange Linie: hoechstens 90 px weit
    left = GG.Placer.labelAnchor((0, 0), (-5, 0), w, h)
    check("Kurze Masslinie: Zahl ausserhalb des Fadenkreuzes", near_[0] >= GG.CROSS_PX, str(near_))
    check("Lange Masslinie: Zahl nahe am Fadenkreuz", far_[0] + w / 2 <= GG.LABEL_MAX_PX + 1, str(far_))
    check("Kurze Masslinie links: Text endet vor dem Fadenkreuz", left[0] + w <= -GG.CROSS_PX, str(left))
    boxes = [(near_[0], near_[1], w, h), (left[0], left[1], w, h)]
    iw = GG.textWidth("X 0,0  Y 0,0  (Raster 25,0)")
    a = GG.Placer.infoAnchor((0, 0), iw, h, boxes)
    free = all(not (a[0] < bx + bw and bx < a[0] + iw and a[1] < by + bh and by < a[1] + h) for bx, by, bw, bh in boxes)
    check("Info-Zeile ueberlagert keine Masszahl", free, str(a))


def testEdgeSnap():
    """Einrasten auf glatte Randabstaende statt auf x/y-Werte."""
    doc = App.newDocument("EdgeSnap")
    plate = plateBody(doc, "Platte", 0, 10, size=(100.7, 60.3))
    doc.recompute()
    part = G.create(doc, plate.Name, topFaceName(plate.Shape, 10))
    data = G.dataOf(part)
    doc.recompute()
    f = G.baseFrame(data)
    ok = True
    info = []
    for lx, ly in ((13.3, 7.9), (-21.6, 18.2), (31.0, -4.4)):
        p = G.snapToEdges(data, f.multVec(App.Vector(lx, ly, 0)), 2.5)
        dist = dict((n, d) for n, _q, d in G.edgeDistances(data, p))
        dx, dy = min(dist["+x"], dist["-x"]), min(dist["+y"], dist["-y"])
        good = all(abs(d / 2.5 - round(d / 2.5)) < 1e-6 and d > 0 for d in (dx, dy))
        ok = ok and good
        info.append("{:.2f}/{:.2f}".format(dx, dy))
    check("Randabstände glatt (Raster 2,5)", ok, " ".join(info))
    groups = G.screwGroups()
    flat = [t for _n, ts in groups for t in ts]
    check("Schraubentypen gruppiert, keiner fehlt", sorted(flat) == G.screwTypes() and len(groups) > 3,
          "{} Gruppen".format(len(groups)))
    App.closeDocument(doc.Name)


def testRefRepair():
    """Verlorene Bezuege nach einem Ausschnitt ueber die Geometrie wiederfinden."""
    import JointObject
    from freecad.aet import DofCore
    from freecad.aet import AetRefs

    def setup(name):
        doc = App.newDocument(name)
        asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
        jg = asm.newObject("Assembly::JointGroup", "Joints")
        a = plateBody(doc, "A", 0, 10, parent=asm)
        b = plateBody(doc, "B", 0, 10, parent=asm)
        b.Placement = App.Placement(App.Vector(200, 0, 0), App.Rotation(App.Vector(0, 0, 1), 30))
        g = jg.newObject("App::FeaturePython", "GroundedJoint")
        JointObject.GroundedJoint(g, a)
        doc.recompute()

        def fname(body, cond):
            sh = Part.getShape(body, transform=False)
            return [("Face%d" % i) for i, f in enumerate(sh.Faces, 1)
                    if f.Surface.TypeId == "Part::GeomPlane" and cond(f.normalAt(0, 0))][0]
        fa = fname(a, lambda n: n.x > 0.5)
        dj = DofCore.createDofJoint(asm, [a, [fa, fa]], [b, [fname(b, lambda n: n.y > 0.5)] * 2])
        DofCore.captureCurrent(dj)
        DofCore.syncHelpers(dj)
        j = jg.newObject("App::FeaturePython", "Distance")
        JointObject.Joint(j, JointObject.JointTypes.index("Distance"))
        j.Reference1 = [a, [fa, fa]]
        j.Reference2 = [b, [fname(b, lambda n: n.z > 0.5)] * 2]
        doc.recompute()
        return doc, b, dj, j

    def cut(doc, b):
        # Nut quer ueber die Deckflaeche: teilt sie und kerbt die Seitenflaeche
        pk = b.newObject("PartDesign::SubtractiveBox", "Nut")
        pk.Length, pk.Width, pk.Height = 20, 80, 6
        pk.Placement.Base = App.Vector(40, -10, 6)
        doc.recompute()

    def normal(b, ref):
        sh = Part.getShape(b, transform=False, noElementMap=True)
        return sh.getElement(ref[1][0]).normalAt(0, 0)

    doc, b, dj, j = setup("RefRepair")
    AetRefs.record(doc)
    check("Signatur gemerkt, Bindung nicht berührt", hasattr(j, AetRefs.SIG_PROP) and "Touched" not in j.State,
          str(j.State))
    check("Erneutes Merken ändert nichts", AetRefs.record(doc) == 0)
    # OK im Bindungsdialog: FreeCAD erzeugt daraus Python-Code
    import UtilsAssembly

    def dialogCode():
        try:
            compile(UtilsAssembly.generatePropertySettings(j), "<Bindung>", "exec")
            return True
        except SyntaxError:
            return False

    check("Bindungsdialog: Eigenschaften ergeben gültigen Python-Code", dialogCode())
    # Datei von 0.8.0 oder älter: Signatur als Stringeigenschaft
    old = "".join(j.AetRefSignature)
    j.removeProperty(AetRefs.SIG_PROP)
    j.addProperty("App::PropertyString", AetRefs.SIG_PROP, "Base", "")
    j.AetRefSignature = old
    check("Alte Signatur wird umgestellt", AetRefs.migrate(doc) == 1 and list(j.AetRefSignature) == [old]
          and dialogCode() and AetRefs.record(doc) == 0)
    # gemerkte Geometrie uebersteht Speichern und Oeffnen
    path = os.path.join(tempfile.gettempdir(), "aet_refrepair.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    b, dj, j = doc.getObject("B"), doc.getObject("DofJoint"), doc.getObject("Distance")
    cut(doc, b)
    check("Ausschnitt: Bezüge verloren (Ausgangslage)", AetRefs.broken(dj.Reference2) and AetRefs.broken(j.Reference2),
          "{} {}".format(dj.Reference2[1], j.Reference2[1]))
    done = AetRefs.repair(doc)
    DofCore.repairHelpers(doc)
    doc.recompute()
    check("Bezüge wiederhergestellt", len(done) == 2 and not AetRefs.broken(dj.Reference2) and not AetRefs.broken(j.Reference2),
          "{} {}".format(dj.Reference2[1], j.Reference2[1]))
    check("Richtige Flächen (Seite +y, Deckfläche +z)", normal(b, dj.Reference2).y > 0.99 and normal(b, j.Reference2).z > 0.99)
    check("FreeCAD-Bindung wieder gültig", "Up-to-date" in j.State, str(j.State))
    App.closeDocument(doc.Name)

    doc, b, dj, j = setup("RefRepairPlc")
    # nichts gemerkt: z. B. Datei mit schon verlorenem Bezug geoeffnet
    cut(doc, b)
    AetRefs.repair(doc)
    doc.recompute()
    check("Ohne gemerkte Geometrie: FreeCAD-Bindung über ihre Lage repariert",
          not AetRefs.broken(j.Reference2) and normal(b, j.Reference2).z > 0.99, str(j.Reference2[1]))
    App.closeDocument(doc.Name)

    # DoF-Bindung (alles gesperrt) mit verlorenem, nicht wiederzufindendem Bezug:
    # Hilfsbindungen aussetzen, sonst zieht der Solver das Bauteil zum Ursprung
    doc, b, dj, j = setup("RefLost")
    doc.removeObject(j.Name)
    for a in DofCore.AXES:
        setattr(dj, DofCore.tProp(a), True)
        setattr(dj, DofCore.rProp(a), True)
    DofCore.captureCurrent(dj)
    DofCore.syncHelpers(dj)
    doc.recompute()
    b.Placement = App.Placement(App.Vector(150, 20, 5), b.Placement.Rotation)
    doc.recompute()
    before = App.Placement(b.Placement)
    cut(doc, b)
    DofCore.repairHelpers(doc)
    for o in doc.Objects:
        o.touch()
    doc.recompute()
    check("DoF-Bindung mit verlorenem Bezug: Hilfsbindungen ausgesetzt",
          AetRefs.broken(dj.Reference2) and len(dj.Helpers) > 0 and all(h.Suppressed for h in dj.Helpers),
          str([h.Suppressed for h in dj.Helpers]))
    check("DoF-Bindung mit verlorenem Bezug meldet Fehler (Symbol „!“)", "Invalid" in dj.State, str(dj.State))
    check("Bauteil springt nicht zum Ursprung", b.Placement.isSame(before, 1e-6),
          "{} -> {}".format(before.Base, b.Placement.Base))
    # Bezug neu gewaehlt: Hilfsbindungen wieder aktiv
    side = [("Face%d" % i) for i, f in enumerate(Part.getShape(b, transform=False).Faces, 1)
            if f.Surface.TypeId == "Part::GeomPlane" and f.normalAt(0, 0).y > 0.99][0]
    dj.Reference2 = [b, [side, side]]
    DofCore.repairHelpers(doc)
    for h in dj.Helpers:
        h.touch()
    doc.recompute()
    check("Bezug neu gewählt: Hilfsbindungen wieder aktiv", not any(h.Suppressed for h in dj.Helpers))
    App.closeDocument(doc.Name)


def testManualDelete(doc, pat, pg):
    """Kopie von Hand geloescht: Anzahl in Gruppe und Muster zieht nach, auch bei Rueckgaengig."""
    from freecad.aet import DofPattern

    class Observer:  # wie DofGui._DeleteObserver (dort nur mit GUI)
        def slotChangedObject(self, obj, prop):
            DofPattern.updateCounts(obj, prop)

    obs = Observer()
    App.addDocumentObserver(obs)
    undoMode = doc.UndoMode
    doc.UndoMode = 1
    try:
        doc.openTransaction("Kopie loeschen")
        doc.removeObject(pat.Copies[-1].Name)
        doc.commitTransaction()
        check("Kopie von Hand geloescht: Winkel (2×)", pg.Label == "Winkel (2×)", pg.Label)
        check("Kopie von Hand geloescht: Muster 1 Kopie(n)", pat.Status == "1 Kopie(n)", pat.Status)
        doc.undo()
        check("Rueckgaengig: Winkel (3×), 2 Kopie(n)", pg.Label == "Winkel (3×)" and pat.Status == "2 Kopie(n)",
              "{} / {}".format(pg.Label, pat.Status))
        pg.Label = "Eigener Name"
        doc.openTransaction("Kopie loeschen")
        doc.removeObject(pat.Copies[-1].Name)
        doc.commitTransaction()
        check("Eigener Gruppenname bleibt", pg.Label == "Eigener Name", pg.Label)
        doc.undo()
        pg.Label = "Winkel (3×)"
    finally:
        doc.UndoMode = undoMode
        App.removeDocumentObserver(obs)


def testPartGroup():
    """Original und Kopien in einer Gruppe; alte Dateien; Aufloesen."""
    import JointObject
    from freecad.aet import DofPattern

    doc = App.newDocument("Gruppe")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")
    winkel = plateBody(doc, "Winkel", 0, 10, parent=asm)
    g = jg.newObject("App::FeaturePython", "GroundedJoint")
    JointObject.GroundedJoint(g, winkel)
    doc.recompute()
    pat = DofPattern.createPattern(asm, winkel, "Rechteck")
    pat.Count1, pat.Spacing1, pat.Dir1, pat.Count2 = 3, 150, App.Vector(1, 0, 0), 1
    DofPattern.syncPattern(pat)
    doc.recompute()
    pg = DofPattern._plainGroup(winkel)
    check("Gruppe: Winkel (3×)", pg is not None and pg.Label == "Winkel (3×)", pg.Label if pg else "-")
    xs = sorted(round(c.Placement.Base.x) for c in pat.Copies)
    check("Gruppe: Kopien an der richtigen Stelle", xs == [150, 300], str(xs))
    from freecad.aet import MassCost
    names = sorted(p["name"] for p in MassCost.collect_parts([(asm, "a")]))
    check("Kosten: Gruppenteile nicht doppelt", len(names) == 3, str(names))
    # alte Datei: alles direkt in der Baugruppe
    for o in list(pg.Group):
        pg.removeObject(o)
        asm.addObject(o)
    doc.removeObject(pg.Name)
    doc.recompute()
    n = DofPattern.groupPattern(pat)
    pg = DofPattern._plainGroup(winkel)
    check("Alte Datei: gruppiert", n == 3 and pg is not None and len(pg.Group) == 3, str(n))
    testManualDelete(doc, pat, pg)
    pat.Count1 = 2
    DofPattern.syncPattern(pat)
    check("Weniger Kopien: Bezeichnung nachgefuehrt", pg.Label == "Winkel (2×)", pg.Label)
    try:
        asm.solve()
    except Exception as e:
        print("solve:", e)
    doc.recompute()
    check("Nach dem Loesen: Kopie bleibt", round(pat.Copies[0].Placement.Base.x) == 150, str(pat.Copies[0].Placement.Base.x))
    gname = pg.Name
    DofPattern.deletePattern(pat)
    doc.recompute()
    check("Muster geloescht: Gruppe aufgeloest", doc.getObject(gname) is None and DofPattern._plainGroup(winkel) is None
          and winkel in asm.Group, str([o.Label for o in asm.Group]))
    App.closeDocument(doc.Name)


def testBimParts():
    """Arch/BIM-Bauteile (Subtractions): ein Bohrungskoerper je Bauteil, ohne eigenen Bohrungskoerper der Garnitur."""
    import Arch
    from freecad.aet import FstHole

    doc = App.newDocument("GarniturBim")

    def slab(name, z0, thick):
        o = Arch.makeStructure(length=100, width=60, height=thick)
        o.Label = name
        o.Placement = App.Placement(App.Vector(0, 30, z0 + thick / 2.0), App.Rotation())  # Arch: Quader mittig in y und z
        return o

    top, bot = slab("Oben", 0, 10), slab("Unten", -15, 15)
    doc.recompute()
    vol_top, vol_bot = top.Shape.Volume, bot.Shape.Volume
    face = topFaceName(top.Shape, 10)
    part = G.create(doc, top.Name, face)
    doc.recompute()
    data = G.dataOf(part)
    hd = data.HoleDiameter.Value
    hole = math.pi * (hd / 2) ** 2
    check("BIM: zwei Teile geklemmt", len(data.ClampedTargets) == 2, str(list(data.ClampedTargets)))
    check("BIM: kein Bohrungskörper der Garnitur", data.HoleTool is None)
    bt, bb = FstHole.bimFor(top), FstHole.bimFor(bot)
    check("BIM: Bohrungskörper je Bauteil in Subtractions", bt is not None and bb is not None and bt is not bb)
    check("BIM: Bohrungskörper ist Part::Feature, ausgeblendet (ohne AET ladbar)",
          bt.TypeId == "Part::Feature" and not bt.Visibility and not bb.Visibility, bt.TypeId)
    check("BIM: Bohrung im oberen Teil", near(vol_top - top.Shape.Volume, hole * 10, 1.0), "ΔV={:.1f}".format(vol_top - top.Shape.Volume))
    check("BIM: Bohrung im unteren Teil", near(vol_bot - bot.Shape.Volume, hole * 15, 1.0), "ΔV={:.1f}".format(vol_bot - bot.Shape.Volume))

    # unveraendert neu aufbauen: die Bauteile werden nicht neu berechnet
    G.rebuild(part)
    check("BIM: unveränderte Bohrungen berühren die Bauteile nicht", "Touched" not in top.State and "Touched" not in bot.State,
          str(top.State))

    # zweite Garnitur im selben Bauteil: derselbe Koerper, zwei Bohrungen
    data.OffsetX = -20
    G.rebuild(part)
    doc.recompute()
    part2 = G.create(doc, top.Name, topFaceName(top.Shape, 10))   # Flaechennummern aendern sich mit den Bohrungen
    G.dataOf(part2).OffsetX = 20
    G.rebuild(part2)
    doc.recompute()
    check("BIM: zweite Garnitur im selben Körper", FstHole.bimFor(top) is bt and sorted(bt.HoleSources) == sorted([part.Name, part2.Name]),
          str(list(bt.HoleSources)))
    check("BIM: zwei Bohrungen", near(vol_top - top.Shape.Volume, 2 * hole * 10, 2.0), "ΔV={:.1f}".format(vol_top - top.Shape.Volume))

    # Lochbild geaendert: Bohrungen folgen
    G.dataOf(part2).PatternY = "30"
    G.dataOf(part2).PatternCentered = True
    G.rebuild(part2)
    doc.recompute()
    check("BIM: Lochbild geändert -> drei Bohrungen", near(vol_top - top.Shape.Volume, 3 * hole * 10, 3.0),
          "ΔV={:.1f}".format(vol_top - top.Shape.Volume))

    # Garnitur bewegt (wie durch den Solver): Bohrungen veraltet, werden nachgefuehrt
    # (ein bewegtes BIM-Bauteil allein braucht das nicht: Subtractions sind global)
    part.Placement.Base.y += 5
    doc.recompute()
    probe = G.garniturFrame(data).Base
    probe = App.Vector(probe.x, probe.y, -7.5)
    stale = FstHole.staleHoles(doc)
    check("BIM: bewegte Garnitur -> Bohrungen veraltet", bt in stale and bb in stale, str([o.Name for o in stale]))
    for o in stale:
        FstHole.refresh(o)
    doc.recompute()
    check("BIM: nachgebohrt, Bohrung wieder an der Schraube", not bot.Shape.isInside(probe, 0.01, True)
          and not FstHole.staleHoles(doc))

    # Garnituren entfernen: Bohrungen und Koerper weg
    G.remove(part2)
    G.remove(part)
    doc.recompute()
    check("BIM: Bohrungskörper entfernt", FstHole.bimFor(top) is None and FstHole.bimFor(bot) is None
          and not any(FstHole.isBim(o) for o in doc.Objects))
    check("BIM: Volumen wieder voll", near(top.Shape.Volume, vol_top, 0.5) and near(bot.Shape.Volume, vol_bot, 0.5))
    App.closeDocument(doc.Name)


def testFileWithoutAet():
    """Gespeicherte Datei ist ohne AET lesbar: Hilfsbindungen als FreeCAD-Bindungen,
    Spiegelform leer und ausgeblendet, Form im Spiegelkoerper (Part::Feature)."""
    import re
    import zipfile

    import JointObject
    from freecad.aet import DofCore
    from freecad.aet import DofPattern

    doc = App.newDocument("OhneAET")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")
    lasche = plateBody(doc, "Lasche", 0, 10, parent=asm)
    g = jg.newObject("App::FeaturePython", "GroundedJoint")
    JointObject.GroundedJoint(g, lasche)
    doc.recompute()
    mir = DofPattern.createPattern(asm, lasche, "Spiegeln")
    mir.PlaneBase, mir.PlaneNormal = App.Vector(-50, 0, 0), App.Vector(1, 0, 0)
    DofPattern.syncPattern(mir)
    doc.recompute()
    m = mir.MirrorShape
    body = DofPattern.mirrorResult(m)
    copy = [c for c in mir.Copies if c is not None][0]
    helpers = [o for o in doc.Objects if DofCore.isHelper(o)]
    check("Hilfsbindungen vorhanden, Koordinatensysteme fest",
          helpers and all(h.Detach1 and h.Detach2 for h in helpers), str(len(helpers)))
    path = os.path.join(tempfile.mkdtemp(), "ohne_aet.FCStd")
    doc.saveAs(path)
    x = zipfile.ZipFile(path).read("Document.xml").decode("utf-8")
    data = x[x.find("<ObjectData"):]

    def saved(name):
        i = data.find('<Object name="{}"'.format(name))
        return data[i:data.find("</Object>", i)]

    proxies = {re.search(r'module="([^"]+)"\s+class="([^"]+)"', saved(h.Name)).groups() for h in helpers}
    check("Gespeichert als FreeCAD-Bindung (JointObject.Joint)", proxies == {("JointObject", "Joint")}, str(proxies))
    vis = lambda name: re.findall(r'name="Visibility".*?<Bool value="(\w+)"', saved(name), re.S)[:1]
    check("Spiegelform und Spiegelkörper ausgeblendet gespeichert", vis(m.Name) == ["false"] and vis(body.Name) == ["false"],
          "{} {}".format(vis(m.Name), vis(body.Name)))
    check("Nach dem Speichern wieder eingeblendet (Masse/Kosten)", m.Visibility and body.Visibility)
    App.closeDocument(doc.Name)

    doc = App.openDocument(path)
    helpers = [o for o in doc.Objects if DofCore.isHelper(o)]
    check("Beim Oeffnen wieder AET-Hilfsbindungen",
          helpers and all(isinstance(h.Proxy, DofCore.DofHelperJoint) for h in helpers),
          str({type(h.Proxy).__name__ for h in helpers}))
    mir = [o for o in doc.Objects if DofPattern.isPattern(o)][0]
    m, copy = mir.MirrorShape, [c for c in mir.Copies if c is not None][0]
    body = DofPattern.mirrorResult(m)
    vol = body.Shape.Volume

    # aeltere Datei: Kopie verlinkt auf die Spiegelform selbst, kein Spiegelkoerper
    copy.LinkedObject = m
    doc.removeObject(body.Name)
    m.touch()
    doc.recompute()
    check("Alte Datei: Spiegelform trägt die Form", near(m.Shape.Volume, vol, 0.5)
          and DofPattern.mirrorsToConvert(doc) == [m])
    n = DofPattern.convertMirrors(doc)
    body = DofPattern.mirrorResult(m)
    check("Umgestellt: Spiegelkörper, Kopie verlinkt darauf, Spiegelform leer",
          n == 1 and body is not None and copy.LinkedObject == body and m.Shape.isNull()
          and near(body.Shape.Volume, vol, 0.5) and not DofPattern.mirrorsToConvert(doc),
          "{} {}".format(n, copy.LinkedObject.Name))
    App.closeDocument(doc.Name)


def _ncArea(pts):
    """Flaeche einer DSTV-Kontur [(x, y, r)]: Polygon plus Kreisabschnitte (r: Bogen zum naechsten Punkt)."""
    a = 0.0
    for (x0, y0, r), (x1, y1, _r) in zip(pts, pts[1:]):
        a += 0.5 * (x0 * y1 - x1 * y0)
        if r:
            c = math.hypot(x1 - x0, y1 - y0)
            th = 2 * math.asin(min(1.0, c / (2 * abs(r))))
            a += math.copysign(0.5 * r * r * (th - math.sin(th)), r)
    return a


def testNcExport():
    """DSTV-NC-Export: Lage im Raum, Konturen mit Boegen, Bohrungen, Sackloch, Werkstoff, Stueckzahl."""
    from freecad.aet import NcExport as N

    doc = App.newDocument("NcExport")

    def feat(name, shape, pl=None):
        o = doc.addObject("Part::Feature", name)
        o.Shape = shape
        if pl is not None:
            o.Placement = pl
        return o

    # schraeg im Raum liegende Platte mit Bohrung
    p1 = feat("Lasche_S355", Part.makeBox(200, 100, 10).cut(Part.makeCylinder(9, 10, App.Vector(50, 30, 0))),
              App.Placement(App.Vector(500, -20, 300), App.Rotation(App.Vector(1, 2, 3), 37)))
    d1 = N.plateData(p1)
    check("NC: Maße unabhängig von der Lage", near(d1["length"], 200) and near(d1["width"], 100) and near(d1["thickness"], 10),
          "{:.2f} {:.2f} {:.2f}".format(d1["length"], d1["width"], d1["thickness"]))
    check("NC: Bohrung wie modelliert", d1["holes"] == [(50.0, 30.0, 18.0)], str(d1["holes"]))
    check("NC: Werkstoff aus dem Namen", N.grade(p1) == "S355", N.grade(p1))
    check("NC: Material 'Default' zählt nicht", N.grade(feat("Platte", Part.makeBox(10, 10, 1))) == N.DEFAULT_GRADE)

    # abgerundete Ecken, Langloch, konkave Ausklinkung
    bx = Part.makeBox(300, 120, 8)
    sh = bx.makeFillet(10, [e for e in bx.Edges if abs(e.Vertexes[0].Point.z - e.Vertexes[-1].Point.z) > 1])
    slot = Part.makeCylinder(6, 8, App.Vector(100, 60, 0)).fuse(Part.makeCylinder(6, 8, App.Vector(140, 60, 0)))
    slot = slot.fuse(Part.makeBox(40, 12, 8, App.Vector(100, 54, 0)))
    p2 = feat("Blech", sh.cut(slot).cut(Part.makeCylinder(15, 8, App.Vector(220, 0, 0))).removeSplitter())
    d2 = N.plateData(p2)
    ak, ik = d2["ak"], d2["ik"]
    face = max((f for f in p2.Shape.Faces if abs(f.normalAt(0, 0).z) > 0.99), key=lambda f: f.Area)
    area = _ncArea(ak) + sum(_ncArea(c) for c in ik)
    check("NC: Konturen geschlossen", ak[0][:2] == ak[-1][:2] and all(c[0][:2] == c[-1][:2] for c in ik))
    check("NC: Außen gegen, innen im Uhrzeigersinn", _ncArea(ak) > 0 and len(ik) == 1 and _ncArea(ik[0]) < 0)
    check("NC: Fläche aus Konturen und Bögen = Blechfläche (Radien mit richtigem Vorzeichen)",
          near(area, face.Area, 0.5), "{:.1f} / {:.1f}".format(area, face.Area))
    check("NC: Ausklinkung konkav (Radius negativ), Ecken konvex",
          sorted({round(r) for _x, _y, r in ak if r}) == [-15, 10], str(sorted({round(r) for _x, _y, r in ak if r})))
    check("NC: Lage wie modelliert (Ausklinkung unten bei x 205..235)",
          any(near(x, 205) and near(y, 0) and near(r, -15) for x, y, r in ak), str([p for p in ak if p[2] < 0]))

    # Sackloch und gebogenes Teil
    p3 = feat("Sack", Part.makeBox(100, 50, 20).cut(Part.makeCylinder(5, 10, App.Vector(30, 25, 0))))
    d3 = N.plateData(p3)
    check("NC: Sackloch erkannt, nicht als Bohrung", d3["blind"] == [(30.0, 25.0, 10.0)] and not d3["holes"], str(d3["blind"]))
    p4 = feat("Winkel", Part.makeBox(100, 50, 5).fuse(Part.makeBox(5, 50, 60)))
    try:
        N.plateData(p4)
        bent = False
    except N.NcError:
        bent = True
    check("NC: gebogenes Teil abgelehnt", bent)

    # Datei: gleiche Teile zusammengefasst
    links = []
    for i in range(3):
        lk = doc.addObject("App::Link", "L")
        lk.LinkedObject = p1
        links.append(lk)
    doc.recompute()
    groups = N.groupSelection(links + [p2])
    check("NC: gleiche Teile zusammengefasst", [(o.Name, n) for o, n in groups][0][1] == 3 and len(groups) == 2,
          str([(o.Name, n) for o, n in groups]))
    # gleicher Name in zwei Dokumenten = zwei verschiedene Teile
    docB = App.newDocument("NcZweitdatei")
    boxB = docB.addObject("Part::Box", p1.Name)
    boxB.Length, boxB.Width, boxB.Height = 300, 50, 10
    docB.recompute()
    mixed = N.groupSelection([p1, boxB, p1])
    check("NC: gleicher Name in zwei Dokumenten nicht zusammengefasst",
          len(mixed) == 2 and [n for _, n in mixed] == [2, 1], str([(o.Document.Name, o.Name, n) for o, n in mixed]))
    App.closeDocument(docB.Name)
    path = os.path.join(tempfile.mkdtemp(), "Lasche.nc1")
    N.writeNc1(links[0], path, qty=3)
    lines = open(path, encoding="ascii").read().splitlines()
    check("NC: Datei mit ST/AK/BO/EN, Stückzahl 3, S355",
          lines[0] == "ST" and lines[7].strip() == "3" and lines[6].strip() == "S355" and "AK" in lines and "BO" in lines
          and lines[-1] == "EN", str(lines[:10]))

    # Positionsnummern: gleiche Teile gleiche Nummer, gespeichert, stabil
    def plate(name, shape, pl=None):
        return feat(name, shape, pl)

    base = Part.makeBox(120, 60, 8).cut(Part.makeCylinder(6, 8, App.Vector(30, 30, 0)))
    n1 = plate("N_A", base)
    n2 = plate("N_B", base, App.Placement(App.Vector(300, 40, 5), App.Rotation(App.Vector(0, 0, 1), 180)))  # gedreht
    n3 = plate("N_C", Part.makeBox(120, 60, 8).cut(Part.makeCylinder(6, 8, App.Vector(30, 20, 0))))  # andere Bohrung
    n4 = plate("N_D", Part.makeBox(120, 60, 10).cut(Part.makeCylinder(6, 10, App.Vector(30, 30, 0))))  # andere Dicke
    sel = [n1, n2, n3, n4]
    res = N.numberParts(sel)
    pos = {r["obj"].Name: r["pos"] for r in res}
    check("Nummerierung: gleiche Teile (auch gedreht) gleiche Nummer, andere verschiedene",
          pos["N_A"] == pos["N_B"] == "1" and len({pos["N_A"], pos["N_C"], pos["N_D"]}) == 3, str(pos))
    check("Nummerierung: am Bauteil gespeichert", N.positionOf(n3) == pos["N_C"] and N.storedData(n3) is not None)
    res = N.numberParts(sel)
    check("Nummerierung: zweiter Lauf lässt alles unverändert",
          all(r["status"] == "unchanged" for r in res) and {r["obj"].Name: r["pos"] for r in res} == pos,
          str([(r["obj"].Name, r["pos"], r["status"]) for r in res]))
    n5 = plate("N_E", base, App.Placement(App.Vector(0, 200, 0), App.Rotation()))
    n6 = plate("N_F", Part.makeBox(77, 33, 8))
    r5 = {r["obj"].Name: r for r in N.numberParts(sel + [n5, n6])}
    check("Nummerierung: neues gleiches Teil bekommt vorhandene Nummer, neues anderes die nächste",
          r5["N_E"]["pos"] == pos["N_A"] and r5["N_E"]["status"] == "assigned" and r5["N_F"]["pos"] == "4"
          and r5["N_F"]["status"] == "added", str({k: (v["pos"], v["status"]) for k, v in r5.items()}))
    n3.Shape = Part.makeBox(120, 60, 8).cut(Part.makeCylinder(6, 8, App.Vector(30, 20, 0))).cut(Part.makeCylinder(4, 8, App.Vector(90, 30, 0)))
    r6 = {r["obj"].Name: r for r in N.numberParts([n3])}
    check("Nummerierung: geändertes Teil bekommt neue Nummer (alte wird nicht wieder vergeben)",
          r6["N_C"]["status"] == "renumbered" and r6["N_C"]["pos"] == "5", str(r6["N_C"]))
    n3.Shape = Part.makeBox(120, 60, 8).cut(Part.makeCylinder(6, 8, App.Vector(30, 20, 0))).cut(Part.makeCylinder(4, 8, App.Vector(90, 30, 0))).cut(Part.makeCylinder(3, 8, App.Vector(60, 30, 0)))
    r6b = N.numberParts([n3])[0]  # trägt die höchste Nummer (5) und ändert sich noch einmal
    check("Nummerierung: höchste Nummer wird bei Änderung nicht erneut vergeben", r6b["pos"] == "6", str(r6b))
    nx = plate("N_X", Part.makeBox(33, 44, 8))
    px = N.numberParts([nx])[0]["pos"]
    doc.removeObject(nx.Name)
    ny = plate("N_Y", Part.makeBox(34, 45, 8))
    check("Nummerierung: Nummer eines gelöschten Teils wird nicht erneut vergeben",
          px == "7" and N.numberParts([ny])[0]["pos"] == "8", px)
    n3.Shape = Part.makeBox(120, 60, 8).cut(Part.makeCylinder(6, 8, App.Vector(30, 20, 0)))
    r7 = N.numberParts([n3], {"mode": "keep"})
    check("Nummerierung: Modus 'belassen' fasst vorhandene Nummern nicht an",
          r7[0]["status"] == "unchanged" and r7[0]["pos"] == "6", str(r7[0]))
    n7 = plate("N_G", base, App.Placement(App.Vector(0, 400, 0), App.Rotation()))
    r8 = N.numberParts([n7], {"mode": "keep"})
    check("Nummerierung: Modus 'belassen' vergibt neuen Teilen neue Nummern (auch bei gleichem alten Teil)",
          r8[0]["pos"] == "9" and r8[0]["status"] == "added", str(r8[0]))
    free = N.numberParts([plate("N_R", Part.makeBox(35, 46, 8))], {"reuse": True})[0]["pos"]
    used = {N.positionOf(o) for o in doc.Objects if o.Name != "N_R"}
    check("Nummerierung: Option 'freie Nummern wieder vergeben' nimmt die kleinste freie",
          free == min((str(i) for i in range(1, 20) if str(i) not in used), key=int) and int(free) < 9, free)
    r9 = N.numberParts(sel, {"mode": "renew", "prefix": "P", "start": 10, "scope": "all"})
    p9 = {r["obj"].Name: r["pos"] for r in r9}
    check("Nummerierung: Modus 'neu' mit Vorsatz und Startnummer",
          p9 == {"N_A": "P10", "N_B": "P10", "N_C": "P11", "N_D": "P12"}, str(p9))
    check("Nummerierung: Kriterien wählbar (nur Abmessungen: A, B, C gleich)",
          N.samePart(N.plateData(n1), "S235JR", N.plateData(n3), "S235JR", {"contour": False, "holes": False})
          and not N.samePart(N.plateData(n1), "S235JR", N.plateData(n3), "S235JR"))
    check("Nummerierung: Werkstoff als Kriterium",
          not N.samePart(N.plateData(n1), "S235JR", N.plateData(n2), "S355J2") and
          N.samePart(N.plateData(n1), "S235JR", N.plateData(n2), "S355J2", {"grade": False}))
    asym = Part.makeBox(120, 60, 8).cut(Part.makeCylinder(6, 8, App.Vector(30, 15, 0)))
    pa = plate("N_P", asym)
    mir = plate("N_M", asym.mirror(App.Vector(0, 0, 0), App.Vector(0, 1, 0)))  # Spiegelung quer zur Breite
    check("Nummerierung: gewendetes Blech (Spiegelbild) ist dasselbe Teil",
          N.samePart(N.plateData(pa), "S235JR", N.plateData(mir), "S235JR"))

    def same(sa, sb):
        return N.samePart(N.plateData(plate("T_a", sa)), "S235JR", N.plateData(plate("T_b", sb)), "S235JR")

    def prism(pts, holes=()):
        sh = Part.Face(Part.makePolygon([App.Vector(x, y, 0) for x, y in pts + pts[:1]])).extrude(App.Vector(0, 0, 8))
        for x, y in holes:
            sh = sh.cut(Part.makeCylinder(4, 8, App.Vector(x, y, 0)))
        return sh

    def turned(sh, angle):
        c = sh.copy()
        c.rotate(App.Vector(), App.Vector(0, 0, 1), angle)
        return c

    tri = prism([(0, 0), (120, 0), (0, 50)], [(20, 15)])
    check("Nummerierung: Dreieckblech, im Teil gedreht modelliert, gleiche Nummer",
          same(tri, turned(tri, 67)) and same(tri, turned(tri, 180))
          and same(tri, tri.mirror(App.Vector(), App.Vector(0, 1, 0))))
    check("Nummerierung: Dreieck mit anderer Bohrung ist anderes Teil",
          not same(tri, prism([(0, 0), (120, 0), (0, 50)], [(30, 15)])))
    disc = Part.makeCylinder(50, 8).cut(Part.makeCylinder(5, 8, App.Vector(30, 0, 0))).cut(
        Part.makeCylinder(3, 8, App.Vector(0, 20, 0)))
    check("Nummerierung: Kreisscheibe gedreht und gewendet gleich",
          same(disc, turned(disc, 33)) and same(disc, disc.mirror(App.Vector(), App.Vector(1, 0, 0))))
    top = Part.makeBox(120, 60, 8).cut(Part.makeCylinder(6, 4, App.Vector(30, 15, 4)))
    flipped = top.copy()
    flipped.rotate(App.Vector(60, 30, 4), App.Vector(1, 0, 0), 180)
    other = Part.makeBox(120, 60, 8).cut(Part.makeCylinder(6, 4, App.Vector(30, 15, 0)))  # Sackloch auf der anderen Seite
    check("Nummerierung: Sackloch - gewendet gleich, gespiegelte Seite verschieden",
          same(top, flipped) and not same(top, other))
    ex = N.groupByPosition(N.groupSelection(sel))
    check("Nummerierung: Export fasst gleiche Nummer zusammen (Stückzahl 2)",
          len(ex) == 3 and sorted(q for _o, q in ex) == [1, 1, 2], str([(o.Name, q) for o, q in ex]))
    path2 = os.path.join(tempfile.mkdtemp(), "x.nc1")
    N.writeNc1(n1, path2, qty=2, pos=N.positionOf(n1))
    l2 = open(path2, encoding="ascii").read().splitlines()
    check("Nummerierung: Position steht in der NC-Datei", l2[5].strip() == N.positionOf(n1), l2[5])
    # gekantete Teile und Profile: Vergleich ueber den ganzen Koerper
    def angle(name, hole, pl=None, mirror=False):
        sh = Part.makeBox(100, 40, 5).fuse(Part.makeBox(5, 40, 60)).removeSplitter()
        sh = sh.cut(Part.makeCylinder(4, 5, App.Vector(*hole)))
        if mirror:
            sh = sh.mirror(App.Vector(), App.Vector(0, 1, 0))
        return feat(name, sh, pl)

    turnedPl = App.Placement(App.Vector(300, 50, 20), App.Rotation(App.Vector(1, 2, 3), 77))
    w1 = angle("W1", (60, 10, 0))
    w2 = angle("W2", (60, 10, 0), turnedPl)
    w3 = angle("W3", (60, 10, 0), mirror=True)  # Links/Rechts-Teil
    w4 = angle("W4", (70, 10, 0))
    tube = Part.makeCylinder(30, 500).cut(Part.makeCylinder(26, 500))
    t1, t2 = feat("Rohr1", tube), feat("Rohr2", tube, turnedPl)
    t3 = feat("Rohr3", Part.makeCylinder(30, 400).cut(Part.makeCylinder(26, 400)))
    doc.recompute()
    pw = {r["obj"].Name: r["pos"] for r in N.numberParts([w1, w2, w3, w4, t1, t2, t3], {"mode": "renew"})}
    check("Nummerierung: gekantete Teile und Profile - gedreht gleich, gespiegelt/anders verschieden",
          pw["W1"] == pw["W2"] and pw["Rohr1"] == pw["Rohr2"] and len(set(pw.values())) == 5, str(pw))
    check("Nummerierung: gekantete Teile zweiter Lauf unverändert",
          all(r["status"] == "unchanged" for r in N.numberParts([w1, w2, w3, w4, t1, t2, t3])))
    unf = doc.addObject("Part::FeaturePython", "W1_Unfold")
    unf.addProperty("App::PropertyLinkSub", "baseObject", "x", "")
    unf.addProperty("App::PropertyString", "KFactorStandard", "x", "")
    unf.Shape = Part.makeBox(160, 40, 5)
    unf.baseObject = (w1, ["Face1"])
    check("Nummerierung: Abwicklung hat die Nummer ihres gekanteten Teils",
          N.positionOf(unf) == pw["W1"] and N.numberParts([unf])[0]["pos"] == pw["W1"]
          and "AetPosition" not in unf.PropertiesList)
    # NC-Export: Kantblech mit den Daten seiner Abwicklung, fehlende gemeldet
    w5 = angle("W5", (75, 10, 0))
    w5.addProperty("App::PropertyString", "BendType", "x", "")
    jobs, missing, errors = N.exportJobs([w1, w2, unf, w5, w4])
    check("NC-Export: Kantblech bekommt die Abwicklung (auch bei gleicher Nummer), Abwicklung zählt nicht extra",
          [(o.Name, q, d["length"], d["width"]) for o, q, d in jobs] == [("W1", 2, 160, 40)], str(jobs)[:200])
    check("NC-Export: Kantblech ohne Abwicklung gemeldet, Profil als Fehler",
          [o.Name for o, _q in missing] == ["W5"] and len(errors) == 1 and errors[0][0].Name == "W4", str(errors))
    wall = doc.addObject("Part::FeaturePython", "Kantung")
    wall.addProperty("App::PropertyLinkSub", "baseObject", "x", "")
    wall.Shape = w4.Shape
    wall.baseObject = (w5, ["Face1"])
    check("NC-Export: Kantung ohne Body ist keine Abwicklung",
          N.unfoldedPart(wall) is wall and not N.isBlank(wall) and N.blankOf(w5) is None)
    mir = doc.addObject("App::FeaturePython", "Spiegel")
    mir.addProperty("App::PropertyLink", "Source", "x", "")
    mir.addProperty("App::PropertyStringList", "HoleSources", "x", "")
    mir.Source = w1
    w3.addProperty("App::PropertyLink", "AetMirror", "AET", "")
    w3.AetMirror = mir
    check("NC-Export: gespiegeltes Kantblech nutzt die Abwicklung des Originals", N.blankOf(w3) is unf)
    check("NC-Export: Meldung mit Nummer, Name und Stückzahl, gleiche Teile in einer Zeile",
          N.describe([(w1, 1), (w2, 1), (w5, 1)]) == ["Pos {}: W1 (2 Stk.)".format(pw["W1"]), "W5"],
          str(N.describe([(w1, 1), (w2, 1), (w5, 1)])))
    check("NC-Export: nur Abwicklungen ausgewählt wie bisher", [(o.Name, q) for o, q, _d in N.exportJobs([unf])[0]] == [("W1_Unfold", 1)])
    # fehlende Abwicklung mit SheetMetal erstellen (hier ein Ersatz, SheetMetal fehlt in der CI)
    import types
    from freecad.aet import NcUnfold as U

    calls = []

    def fakeUnfold(result):
        class SMUnfold:
            def __init__(self, obj, step, faces):
                calls.append((step.Name, faces))
                obj.addProperty("App::PropertyLinkSub", "baseObject", "x", "")
                obj.addProperty("App::PropertyFloat", "KFactor", "x", "").KFactor = 0.5
                obj.addProperty("App::PropertyString", "KFactorStandard", "x", "").KFactorStandard = "ansi"
                obj.baseObject = (step, faces)
                obj.Shape = result
        return types.SimpleNamespace(SMUnfold=SMUnfold, SMUnfoldViewProvider=lambda vo: None)

    unf.addProperty("App::PropertyFloat", "KFactor", "x", "").KFactor = 0.8
    unf.KFactorStandard = "din"
    folder = doc.addObject("App::DocumentObjectGroup", "Abwicklungen")
    folder.addObject(unf)
    realSM = sys.modules.get("SheetMetalUnfoldCmd")
    try:
        sys.modules["SheetMetalUnfoldCmd"] = fakeUnfold(w5.Shape)  # nicht eben
        n = len(doc.Objects)
        try:
            U.create(w5)
            failed = False
        except N.NcError:
            failed = True
        check("Abwicklung: misslungene wird gemeldet und nicht angelegt", failed and len(doc.Objects) == n)
        sys.modules["SheetMetalUnfoldCmd"] = fakeUnfold(Part.makeBox(170, 40, 5))
        new = U.create(w5)
        big = max(f.Area for f in w5.Shape.Faces)
        check("Abwicklung: ab der größten ebenen Fläche, K-Faktor und Ordner wie vorhandene",
              abs(w5.Shape.getElement(calls[-1][1][0]).Area - big) < 1e-6 and abs(new.KFactor - 0.8) < 1e-9
              and new.KFactorStandard == "din" and new in folder.Group, str(calls[-1]))
        jobs, missing, _e = N.exportJobs([w5])
        check("Abwicklung: erstellte wird exportiert", not missing and jobs[0][2]["length"] == 170)
    finally:
        if realSM is None:
            del sys.modules["SheetMetalUnfoldCmd"]
        else:
            sys.modules["SheetMetalUnfoldCmd"] = realSM
    # Nummer am Ende der Bezeichnung (Original und Links), ersetzt statt verdoppelt
    orig = feat("Halter", Part.makeBox(80, 40, 6).cut(Part.makeCylinder(3, 6, App.Vector(13, 11, 0))))
    lnk = doc.addObject("App::Link", "HalterLink")
    lnk.LinkedObject = orig
    lnk.Label = "Halter 002"
    doc.recompute()
    p1_ = N.numberParts([lnk])[0]["pos"]
    check("Nummerierung: Position am Ende der Bezeichnung (Original und Link)",
          orig.Label == "Halter [{}]".format(p1_) and lnk.Label == "Halter 002 [{}]".format(p1_),
          orig.Label + " | " + lnk.Label)
    p2_ = N.numberParts([lnk], {"mode": "renew", "start": 40})[0]["pos"]
    check("Nummerierung: neue Nummer ersetzt die alte in der Bezeichnung",
          p2_ == "40" and orig.Label == "Halter [40]" and lnk.Label == "Halter 002 [40]", lnk.Label)
    from freecad.aet import AetLabel

    orig.Label, lnk.Label = "Halter [Pos 40]", "Halter 002 [Pos 40]"
    AetLabel.updateOld(doc)
    check("Nummerierung: altes Format '[Pos 40]' wird umgestellt",
          (orig.Label, lnk.Label) == ("Halter [40]", "Halter 002 [40]"), lnk.Label)
    orig.Label = "Halter [Pos 40]"
    N.numberParts([lnk])
    user = feat("Eigen", Part.makeBox(81, 43, 6))
    user.Label = "Blech [S355]"
    N.numberParts([user])
    first = user.Label
    N.numberParts([user], {"mode": "renew", "start": 60, "prefix": "P"})
    check("Nummerierung: altes Format ersetzt, eigene Klammern im Namen bleiben",
          orig.Label == "Halter [40]" and first.startswith("Blech [S355] [") and user.Label.startswith("Blech [S355] [P")
          and AetLabel.strip(user) == "Blech [S355]", orig.Label + " | " + first + " | " + user.Label)
    from freecad.aet import DofCore

    DofCore.autoLabel(lnk, "Halter", new=True)
    used = lnk.Label
    DofCore.autoLabel(lnk, "Halter")
    check("Nummerierung: automatische Kopien-Namen behalten die Position",
          DofCore.baseName(lnk) == "Halter" and lnk.Label.endswith("[40]") and lnk.Label == used, lnk.Label)
    from freecad.aet import AetLabel

    a1, a2, a3 = (feat("Gleich{}".format(i), Part.makeBox(90 + i, 41, 6)) for i in range(3))
    for o in (a1, a2):
        AetLabel.setName(o, "Lasche")
    check("NC-Export: gleiche Namen ohne Nummer bekommen getrennte Dateien und werden gemeldet",
          N.fileStems([a1, a2, a3]) == ["Lasche", "Lasche_2", "Gleich2"]
          and N.sameNames([a1, a2, a3]) == ["Lasche.nc1, Lasche_2.nc1"] and N.sameNames([a1, a3]) == [],
          str(N.sameNames([a1, a2, a3])))
    N.numberParts([a1, a2])
    other = App.newDocument("Zweite")
    b1 = other.addObject("Part::Feature", "B1")
    b1.Shape = Part.makeBox(300, 41, 6)
    setattr(b1.addProperty("App::PropertyString", N.POS_PROP, "AET"), N.POS_PROP, N.positionOf(a1))
    check("NC-Export: dieselbe Nummer aus mehreren Dateien wird gemeldet",
          N.sharedNumbers([a1, b1]) == ["{}: {}, Zweite".format(N.positionOf(a1), doc.Label)]
          and N.sharedNumbers([a1, a2]) == [], str(N.sharedNumbers([a1, b1])))
    App.closeDocument(other.Name)
    App.setActiveDocument(doc.Name)
    check("NC-Export: mit Nummern keine Meldung zu gleichen Namen", N.sameNames([a1, a2]) == [])
    bare = feat("Ohne Nummer", Part.makeBox(82, 41, 6))
    check("NC-Export: Datei heißt nach der Positionsnummer, sonst nach dem Teil",
          (N.fileStem(orig), N.fileStem(lnk), N.fileStem(bare)) == ("40", "40", "Ohne_Nummer"),
          str((N.fileStem(orig), N.fileStem(lnk), N.fileStem(bare))))
    check("Nummerierung: Teilename im NC-Export ohne Positionszusatz", N.identifiers(lnk)[1] == "Halter", N.identifiers(lnk)[1])
    App.closeDocument(doc.Name)


def testPropertyGroups():
    """Alte Rubriken (AET4FreeCAD ...) werden beim Laden zu "AET"."""
    from freecad.aet import AetLazy

    doc = App.newDocument("Rubrik")
    o = doc.addObject("App::FeaturePython", "O")
    o.addProperty("App::PropertyString", "AetMirror", "AET4FreeCAD", "intern")
    o.addProperty("App::PropertyString", "AetAutoLabel", "Advanced Engineering Tools", "intern")
    o.addProperty("App::PropertyString", "Eigene", "Meine", "")
    o.AetMirror = "x"
    lk = doc.addObject("App::Link", "L")
    lk.LinkedObject = o
    AetLazy.unifyGroups(doc)
    path = os.path.join(tempfile.mkdtemp(), "rubrik.FCStd")
    doc.saveAs(path)
    App.closeDocument(doc.Name)
    doc = App.openDocument(path)
    o = doc.getObject("O")
    groups = [o.getGroupOfProperty(n) for n in ("AetMirror", "AetAutoLabel", "Eigene")]
    check("Rubriken: alte Namen werden zu AET, fremde bleiben (auch nach Speichern)",
          groups == ["AET", "AET", "Meine"] and o.AetMirror == "x", str(groups))
    App.closeDocument(doc.Name)


def testNcAssembly():
    """Baugruppen-Nummern: deckungsgleiche Baugruppen gleich, Garnituren zaehlen nicht."""
    from freecad.aet import NcAssembly as A
    from freecad.aet import NcExport as N

    doc = App.newDocument("NcAsm")
    base = Part.makeBox(200, 100, 10).cut(Part.makeCylinder(9, 10, App.Vector(40, 30, 0)))
    rib = Part.makeBox(80, 8, 60)

    def asm(name, ribAt, pl=App.Placement(), kind="App::Part", ribShape=None):
        a = doc.addObject(kind, name)
        for n, shape, at in (("P", base, App.Vector()), ("R", ribShape or rib, ribAt)):
            f = doc.addObject("Part::Feature", name + n)
            f.Shape = shape
            f.Placement = App.Placement(at, App.Rotation())
            a.addObject(f)
        a.Placement = pl
        return a

    at = App.Vector(20, 60, 10)
    a1 = asm("A1", at)
    a2 = asm("A2", at, App.Placement(App.Vector(500, 70, -30), App.Rotation(App.Vector(1, 2, 3), 71)))  # gedreht im Raum
    a3 = asm("A3", App.Vector(30, 60, 10))  # Rippe 10 mm versetzt
    a4 = asm("A4", at, kind="Assembly::AssemblyObject")
    doc.recompute()
    check("Baugruppe erkannt", A.isAssembly(a1) and A.isAssembly(a4) and not A.isAssembly(a1.Group[0]))
    res = A.numberAssemblies([a1, a2, a3, a4])
    pos = {r["obj"].Name: r["pos"] for r in res}
    check("Baugruppen: deckungsgleiche (auch gedreht, Assembly wie Part) gleiche Nummer, versetzte Rippe neue",
          pos == {"A1": "B1", "A2": "B1", "A3": "B2", "A4": "B1"}, str(pos))
    check("Baugruppen: Teile bekommen dabei keine Baugruppen-Nummer und umgekehrt",
          N.positionOf(a1) is None and A.positionOf(a1.Group[0]) is None)
    pres = N.numberParts(A.collect([a1, a2, a3, a4])[1])
    check("Baugruppen: Teilenummern eigener Nummernkreis",
          sorted({r["pos"] for r in pres}) == ["1", "2"] and len(pres) == 8, str([r["pos"] for r in pres]))
    check("Baugruppen: zweiter Lauf unverändert",
          all(r["status"] == "unchanged" for r in A.numberAssemblies([a1, a2, a3, a4])))
    r2 = A.numberAssemblies([a1, a2, a3, a4], {"mode": "renew", "scope": "all", "start": 7, "asm_start": 100})
    check("Baugruppen: eigene Startnummer, unabhängig von der der Teile",
          {r["obj"].Name: r["pos"] for r in r2} == {"A1": "B100", "A2": "B100", "A3": "B101", "A4": "B100"},
          str([r["pos"] for r in r2]))
    A.numberAssemblies([a1, a2, a3, a4], {"mode": "renew", "scope": "all"})
    hidden = doc.addObject("Part::Feature", "Aus")
    hidden.Shape = Part.makeBox(5, 5, 5)
    a2.addObject(hidden)
    hidden.Visibility = False
    check("Baugruppen: unsichtbare Objekte zählen nicht",
          A.sameAssembly(A.signature(a1), A.signature(a2)))
    a5 = doc.addObject("App::Part", "A5")
    sub = asm("Sub", at, kind="Assembly::AssemblyObject")
    a5.addObject(sub)
    doc.recompute()
    r5 = {r["obj"].Name: r["pos"] for r in A.numberAssemblies([a5])}
    check("Baugruppen: Unterbaugruppe bekommt eigene Nummer, gleicher Inhalt = gleiche Nummer",
          r5 == {"Sub": "B1", "A5": "B1"}, str(r5))
    mir = asm("M", at, ribShape=rib)
    for o in mir.Group:
        o.Shape = o.Shape.mirror(App.Vector(0, 0, 0), App.Vector(1, 0, 0))
        o.Placement.Base.x = -o.Placement.Base.x
    doc.recompute()
    check("Baugruppen: Spiegelbild ist eine andere Baugruppe", not A.sameAssembly(A.signature(a1), A.signature(mir)))
    link = doc.addObject("App::Link", "LinkA1")
    link.LinkedObject = a1
    doc.recompute()
    r6 = A.numberAssemblies([link, a1])
    check("Baugruppen: Link zählt als dieselbe Baugruppe", len(r6) == 1 and r6[0]["pos"] == "B1", str(r6))
    asm2 = doc.addObject("Assembly::AssemblyObject", "Zweimal")
    for i in range(2):
        lk = doc.addObject("App::Link", "Sub{}".format(i))
        lk.LinkedObject = a1
        asm2.addObject(lk)
    doc.recompute()
    jobs, missing, errors = N.exportJobs(A.expand([asm2]))
    check("NC-Export: Baugruppe liefert ihre Teile mit Stückzahl, nicht sich selbst",
          sorted((o.Name, q) for o, q, _d in jobs) == [("A1P", 2), ("A1R", 2)] and not missing and not errors, str(errors))
    body = doc.addObject("PartDesign::Body", "KlickBody")
    step = body.newObject("PartDesign::AdditiveBox", "Schritt")
    lb = doc.addObject("App::Link", "KlickLink")
    lb.LinkedObject = body
    asm2.addObject(lb)
    doc.recompute()
    got = A.selectedParts([(asm2, ["KlickLink.Schritt.Face1", "KlickLink.Schritt.Face2", "Sub0.A1P.Face1", "Sub1.A1P.Face1"]),
                           (asm2, [""]), (body, ["Schritt.Face1"])])
    check("Auswahl: Klick auf eine Fläche meint das Teil in der Baugruppe, nicht den letzten Schritt",
          [o.Name for o in got] == ["KlickLink", "A1P", "A1P", "Zweimal", "KlickBody"], str([o.Name for o in got]))
    check("NC-Export: PartDesign-Schritt zählt als sein Body",
          [o.Name for o, _q, _d in N.exportJobs([step])[0]] == ["KlickBody"])
    asm2.removeObject(lb)
    import FastenersCmd

    screw = doc.addObject("Part::FeaturePython", "Schraube")
    FastenersCmd.FSScrewObject(screw, "ISO7089", None)
    ls = doc.addObject("App::Link", "SchraubeLink")
    ls.LinkedObject = screw
    asm2.addObject(ls)
    doc.recompute()
    check("Auswahl: Schrauben und Scheiben fallen weg (direkt und in der Baugruppe)",
          not A.selectedParts([(screw, [""]), (ls, [""]), (asm2, ["SchraubeLink.Face1"])])
          and len(A.expand([asm2])) == 4)
    asm2.removeObject(ls)
    check("NC-Export: Teil und Unterbaugruppe der ausgewählten Baugruppe zählen nicht doppelt",
          len(A.expand([asm2, a1.Group[0], asm2.Group[0]])) == 4)
    # Baugruppe aus Links auf Teile (ueblicher Assembly-Aufbau) = Baugruppe aus Kopien
    la = doc.addObject("Assembly::AssemblyObject", "LA")
    for i, o in enumerate(a1.Group):
        lk = doc.addObject("App::Link", "Lk{}".format(i))
        lk.LinkedObject = o
        lk.Placement = o.Placement
        la.addObject(lk)
    doc.recompute()
    check("Baugruppen: aus Links aufgebaut = gleiche Nummer",
          A.numberAssemblies([la])[0]["pos"] == "B1", str(A.positionOf(la)))
    App.closeDocument(doc.Name)


def testNcOptions():
    """Startnummer der Teile: Vorgabe 1001, selbst gewaehlte bleibt."""
    from freecad.aet import NcExport as N

    check("Startnummer: Vorgabe 1001 für Teile, 1 für Baugruppen",
          DEFAULT_START == 1001 and N.options()["asm_start"] == 1, str(DEFAULT_START))
    old = N.DEFAULT_OPTIONS["start"]
    N.DEFAULT_OPTIONS["start"] = DEFAULT_START
    try:
        got = [N.loadOptions(o)["start"] for o in
               ({}, {"start": 1}, {"start": 50}, {"start": 1, "version": 2}, {"start": 1001, "version": 2})]
        check("Startnummer: alte Vorgabe wird 1001, selbst gewählte bleibt", got == [1001, 1001, 50, 1, 1001], str(got))
        doc = App.newDocument("NcStart")
        f = doc.addObject("Part::Feature", "T")
        f.Shape = Part.makeBox(100, 50, 10)
        check("Startnummer: erste Teilenummer 1001", N.numberParts([f])[0]["pos"] == "1001" and f.Label == "T [1001]", f.Label)
        App.closeDocument(doc.Name)
    finally:
        N.DEFAULT_OPTIONS["start"] = old


def testNcScope():
    """Nur Auswahl oder ganzes Modell nummerieren; verglichen wird mit dem ganzen Modell."""
    from freecad.aet import NcAssembly as A
    from freecad.aet import NcExport as N

    doc = App.newDocument("NcScope")

    def plate(name, size):
        f = doc.addObject("Part::Feature", name)
        f.Shape = Part.makeBox(size, 50, 10)
        return f

    p1, p2, p3 = plate("S1", 100), plate("S2", 100), plate("S3", 200)
    folder = doc.addObject("App::DocumentObjectGroup", "Ordner")
    folder.addObject(p3)
    doc.recompute()
    asms, parts = A.allObjects(doc)
    check("Alles: oberste Objekte samt Ordnerinhalt, je einmal",
          not asms and sorted(o.Name for o in parts) == ["S1", "S2", "S3"], str([o.Name for o in parts]))
    N.numberParts([p3, p1])
    check("Auswahl: nicht ausgewählte Teile bleiben ohne Nummer",
          N.positionOf(p2) is None and N.positionOf(p1) and N.positionOf(p3))
    before = N.positionOf(p1)
    res = N.numberParts([p2], {"mode": "renew"})
    check("Auswahl, neu nummerieren: gleiches nicht ausgewähltes Teil gibt die Nummer vor",
          res[0]["pos"] == before and N.positionOf(p1) == before, str(res[0]["pos"]))
    p4 = plate("S4", 300)
    doc.recompute()
    pos = N.numberParts([p4], {"mode": "renew"})[0]["pos"]
    check("Auswahl, neu nummerieren: keine Nummer doppelt",
          pos not in (before, N.positionOf(p3)), pos)
    N.numberParts(A.allObjects(doc)[1], {"mode": "renew", "scope": "all"})
    shown = p1.Label
    N.numberParts([p1], {"label": False})
    check("Nummer an der Bezeichnung abschaltbar (wird wieder entfernt, Eigenschaft bleibt)",
          shown == "S1 [1]" and p1.Label == "S1" and N.positionOf(p1) == "1", shown + " / " + p1.Label)
    check("Alles neu: beginnt wieder bei 1",
          sorted({N.positionOf(o) for o in (p1, p2, p3, p4)}) == ["1", "2", "3"])
    App.closeDocument(doc.Name)


def testImportWithOpenDoc():
    """Regression: DofCore importieren, waehrend schon ein Dokument mit Objekten offen ist
    (Lazy Loading). installObserver() lief frueher vor der Definition von isHelper."""
    import importlib.util

    # DofCore patcht beim Import JointObject.Joint.onDocumentRestored (Markierung _aetHook, ein
    # zweiter Import wuerde den Haken nicht ersetzen). Die Testkopie darf den echten Haken
    # nicht verdraengen: Zustand merken und danach wiederherstellen.
    import JointObject

    savedRestore = JointObject.Joint.onDocumentRestored
    doc = App.newDocument("ImportTest")
    doc.addObject("App::FeaturePython", "Obj")
    spec = importlib.util.spec_from_file_location("freecad.aet.DofCore_regress", os.path.join(HERE, "DofCore.py"))
    mod = importlib.util.module_from_spec(spec)
    err = ""
    try:
        spec.loader.exec_module(mod)
    except Exception as e:
        err = repr(e)
    check("DofCore-Import bei offenem Dokument", not err, err)
    if mod._helperObserver is not None:
        App.removeDocumentObserver(mod._helperObserver)
    JointObject.Joint.onDocumentRestored = savedRestore
    App.closeDocument(doc.Name)


def testSelectPart():
    """Schalter "Ganze Teile auswaehlen": Bauteil zu einem angeklickten Element."""
    from freecad.aet.AetSelectPart import partPath

    lib = App.newDocument("SelectLib")
    sub = lib.addObject("Assembly::AssemblyObject", "Unter")
    sub.newObject("Part::Box", "Klotz")
    lib.recompute()
    doc = App.newDocument("SelectPart")
    try:
        asm = doc.addObject("Assembly::AssemblyObject", "Baugruppe")
        part = asm.newObject("App::Part", "Teil")
        plateBody(doc, "Koerper", 0, 10, parent=part)
        src = doc.addObject("Part::Box", "Quelle")
        group = asm.newObject("App::DocumentObjectGroup", "Ordner")
        single = doc.addObject("App::Link", "Einzeln")
        single.LinkedObject = src
        group.addObject(single)
        array = asm.newObject("App::Link", "Feld")
        array.LinkedObject = src
        array.ElementCount = 2
        lib.saveAs(os.path.join(tempfile.mkdtemp(), "lib.FCStd"))
        doc.saveAs(os.path.join(tempfile.mkdtemp(), "doc.FCStd"))
        link = asm.newObject("Assembly::AssemblyLink", "UnterLink")
        link.LinkedObject = sub
        doc.recompute()
        for el in ("Face1", "Edge2", "Vertex3"):
            check("Teil statt " + el, partPath(asm, "Teil.Koerper.KoerperBox." + el) == "Teil.")
        check("Teil im Ordner", partPath(asm, "Ordner.Einzeln.Face1") == "Ordner.Einzeln.")
        elem = array.ElementList[1].Name
        check("Einzelnes Teil eines Feldes", partPath(asm, "Feld.{}.Face1".format(elem)) == "Feld.{}.".format(elem))
        check("Starre Unterbaugruppe als Ganzes", partPath(asm, "UnterLink.Klotz.Face1") == "UnterLink.")
        link.Rigid = False
        doc.recompute()
        child = [o for o in link.Group if o.isDerivedFrom("App::Link")][0].Name
        res = partPath(asm, "UnterLink.{}.Face1".format(child))
        check("Teil einer flexiblen Unterbaugruppe", res == "UnterLink.{}.".format(child), str(res))
        check("Objekt ausserhalb einer Baugruppe", partPath(src, "Face1") == "")
        check("Schon ganz ausgewaehltes Teil bleibt", partPath(asm, "Teil.") is None)
    finally:
        App.closeDocument(doc.Name)
        App.closeDocument(lib.Name)


def testEnumLanguage():
    """Auswahlwerte folgen der Oberflaechensprache, Dateien bleiben in jeder Sprache lesbar."""
    from freecad.aet import AetI18n
    from freecad.aet import DofCore
    from freecad.aet import DofPattern

    def language(code):
        AetI18n._lang, AetI18n._table = code, None

    old = AetI18n.language()
    path = os.path.join(tempfile.mkdtemp(), "sprache.FCStd")
    doc = App.newDocument("Sprache")
    try:
        asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
        asm.newObject("Assembly::JointGroup", "Joints")
        a = plateBody(doc, "BlechA", 0, 10, parent=asm)
        b = plateBody(doc, "BlechB", 10, 10, parent=asm)
        doc.recompute()
        dj = DofCore.createDofJoint(asm, [a, ["Face1", "Vertex1"]], [b, ["Face1", "Vertex1"]])
        DofCore.setAxisMode(dj, "Element")
        pat = DofPattern.createPattern(asm, b, "Radial")
        part = G.create(doc, asm.Name, "BlechB." + topFaceName(b.Shape, 20))
        data = G.dataOf(part)
        G.setClearance(data, "grob")
        G.setHoleOverride(data, a.Name, "fein")
        G.setHoleOverride(data, b.Name, "2")
        G.rebuild(part)
        names = dj.Name, pat.Name, data.Name
        frames = [f.toMatrix() for f in DofCore.frames(dj)]
        want = {
            "de": ("Element", "Radial", "grob", ["fein", "2"]),
            "en": ("Element", "Polar", "coarse", ["fine", "2"]),
        }
        for code in ("de", "en", "de"):  # vorher jeweils in der anderen Sprache gespeichert
            doc.saveAs(path)
            App.closeDocument(doc.Name)
            language(code)
            doc = App.openDocument(path)
            dj, pat, data = [doc.getObject(n) for n in names]
            shown = (dj.AxisMode, pat.PatternType, data.HoleClearance,
                     [e.split("=")[1] for e in data.HoleOverrides])
            check("Auswahlwerte in der Oberflächensprache ({})".format(code), shown == want[code], str(shown))
            keys = (DofCore.axisMode(dj), DofPattern.patternType(pat), G.clearance(data),
                    sorted(G.holeOverrides(data).values()))
            check("Gleiche Bedeutung ({})".format(code), keys == ("Element", "Radial", "grob", ["2", "fein"]), str(keys))
            check("Bohrungen und Achsen unverändert ({})".format(code),
                  near(G.holeDiameter(data.Diameter, G.clearance(data)), 14.5)
                  and near(G.holeDiameterFor(data, "BlechA"), 13) and near(G.holeDiameterFor(data, "BlechB"), 14)
                  and all(near(x, y, 1e-6) for f, m in zip(DofCore.frames(dj), frames)
                          for x, y in zip(f.toMatrix().A, m.A)))
            check("Nach dem Öffnen nichts zu berechnen ({})".format(code),
                  not [o.Name for o in (dj, pat, data) if "Touched" in o.State],
                  str([(o.Name, o.State) for o in (dj, pat, data)]))
    finally:
        language(old)
        App.closeDocument(doc.Name)


def testMigrateDocument():
    """tools/migrate_document.py: Datei mit den Modulnamen bis 0.8.2 umstellen."""
    import zipfile

    import migrate_document
    from freecad.aet import AetLazy
    from freecad.aet import DofPattern

    doc = App.newDocument("Umstellung")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    asm.newObject("Assembly::JointGroup", "Joints")
    plateBody(doc, "BlechA", 0, 10, parent=asm)
    b = plateBody(doc, "BlechB", 10, 10, parent=asm)
    doc.recompute()
    pat = DofPattern.createPattern(asm, b, "Rechteck")
    DofPattern.syncPattern(pat)
    G.create(doc, asm.Name, "BlechB." + topFaceName(b.Shape, 20))
    doc.recompute()

    def modules(d):
        return {o.Name: type(o.Proxy).__module__ + "." + type(o.Proxy).__name__
                for o in d.Objects if getattr(o, "Proxy", None) is not None}

    want = modules(doc)
    folder = tempfile.mkdtemp()
    new, path = os.path.join(folder, "neu.FCStd"), os.path.join(folder, "alt.FCStd")
    doc.saveAs(new)
    App.closeDocument(doc.Name)
    with zipfile.ZipFile(new) as src, zipfile.ZipFile(path, "w") as dst:
        for i in src.infolist():
            dst.writestr(i, src.read(i).replace(b'module="freecad.aet.', b'module="'))
    before = open(path, "rb").read()

    doc = App.openDocument(path)
    lost = AetLazy.withoutProxy(doc)
    check("Alte Datei wird erkannt", len(lost) >= 3,
          str([o.Name for o in lost]))
    App.closeDocument(doc.Name)

    n, backup = migrate_document.migrate(path)
    check("Umstellung: Original gesichert", n >= 3 and open(backup, "rb").read() == before, "{} {}".format(n, backup))
    with zipfile.ZipFile(path) as z, zipfile.ZipFile(new) as z0:
        same = z.namelist() == z0.namelist() and all(z.read(x) == z0.read(x) for x in z.namelist())
    check("Umstellung: sonst unveraendert", same)
    doc = App.openDocument(path)
    check("Umstellung: alle Objekte wieder mit Funktion", modules(doc) == want and not AetLazy.withoutProxy(doc),
          str(set(modules(doc).values())))
    App.closeDocument(doc.Name)
    check("Zweiter Lauf aendert nichts", migrate_document.migrate(path) == (0, None) and len(os.listdir(folder)) == 3,
          str(os.listdir(folder)))


def run():
    from freecad.aet import AetLabel

    before = AetLabel.suffixes()
    setSuffixes(True)
    for t in (testImportWithOpenDoc, testSnap, testRivets, testPlates, testClampCache, testBatch, testSimplified, testAssembly, testRefsMirror, testPatternFollows, testBoltGroup, testFollowers, testPartGroup, testDiameterChange, testRefRepair, testEdgeSnap, testBimParts, testNoSuffixes, testFileWithoutAet, testNcExport, testPropertyGroups, testNcAssembly, testNcOptions, testNcScope, testSelectPart, testEnumLanguage, testMigrateDocument):
        try:
            t()
        except Exception:
            traceback.print_exc()
            check(t.__name__ + " ohne Ausnahme", False)
        setSuffixes(True)
    setSuffixes(before)
    ok = sum(1 for _, r in RESULTS if r)
    print("\n{} von {} Prüfungen bestanden".format(ok, len(RESULTS)))


run()
