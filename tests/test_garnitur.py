# SPDX-License-Identifier: MIT
"""Headless-Tests fuer Nieten und Garnituren.

Aufruf (FreeCAD 26.3, AET4FreeCAD im Mod-Ordner eingebunden):

    "C:\\Program Files\\FreeCAD 26.3\\bin\\freecadcmd.exe" tests\\test_garnitur.py

Gibt je Pruefung OK/FEHLER aus und am Ende eine Zusammenfassung.
"""

import os
import sys
import tempfile
import traceback

import FreeCAD as App
import Part

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import FstHook  # noqa: E402

FstHook.install()
import FstGarnitur as G  # noqa: E402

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
    import FstRivets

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
    import DofPattern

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
    check("Assembly: DOF-Bindung zum Blech", bool(data.HoldJoint) and doc.getObject(data.HoldJoint) is not None,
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


def run():
    for t in (testRivets, testPlates, testAssembly):
        try:
            t()
        except Exception:
            traceback.print_exc()
            check(t.__name__ + " ohne Ausnahme", False)
    ok = sum(1 for _, r in RESULTS if r)
    print("\n{} von {} Prüfungen bestanden".format(ok, len(RESULTS)))


run()
