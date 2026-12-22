# SPDX-License-Identifier: MIT
"""Nieten fuer die Fasteners Workbench.

- DIN 660    Halbrundniete (Vollniet)
- ISO 15977  Blindniete, offenes Ende, Flachrundkopf (Al/St)
- ISO 15978  Blindniete, offenes Ende, Senkkopf 120 Grad (Al/St)

Die Typen werden von FstHook in Fasteners eingetragen, sobald dessen Modul
FastenersCmd geladen wird. Masstabellen liegen in data/rivets/*.csv.

Koordinaten wie bei Fasteners: z = 0 ist die Auflageflaeche unter dem Kopf,
der Schaft zeigt nach -z; bei Senkkoepfen ist z = 0 die Kopfoberseite.
"""

import glob
import math
import os

from AetI18n import tr, trf

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # Add-on-Ordner (dieses Modul liegt in aet/)
DATA_DIR = os.path.join(_ROOT, "data", "rivets")
ICON_DIR = os.path.join(_ROOT, "icons")

FAMILY = "Niet"  # Objektname / Label-Endung, z. B. "3x10-Niet"
GROUP = tr("Nieten")  # Werkzeugleiste / Menue

# Typ -> (Beschreibung, Geometriefunktion)
TYPES = {
    "DIN660": (tr("Halbrundniete"), "makeRivetDIN660"),
    "ISO15977": (tr("Blindniete, offenes Ende, Flachrundkopf (Al/St)"), "makeBlindRivetDomed"),
    "ISO15978": (tr("Blindniete, offenes Ende, Senkkopf 120° (Al/St)"), "makeBlindRivetCountersunk"),
}

# Ein gemeinsames Set-Objekt: Fasteners erlaubt den Typwechsel zwischen allen
# Typen mit *demselben* Parameter-Set.
PARAMETERS = {"Type", "Diameter", "Length", "LengthCustom"}


def _faceMaker():
    from FastenerBase import FSFaceMaker

    return FSFaceMaker()


def makeRivetDIN660(self, fa):
    d, dk, k, r, _ = fa.dimTable
    length = fa.calc_len
    # Kopf: Kreisbogen mit Radius r, Mittelpunkt auf der Achse bei z = k - r
    zc = k - r
    x_end = dk / 2
    z_end = zc + math.sqrt(max(r * r - x_end * x_end, 0.0))
    a_end = math.atan2(z_end - zc, x_end)
    a_mid = (math.pi / 2 + a_end) / 2
    fm = _faceMaker()
    fm.AddPoint(0.0, k)
    fm.AddArc(r * math.cos(a_mid), zc + r * math.sin(a_mid), x_end, z_end)
    if z_end > 1e-6:
        fm.AddPoint(x_end, 0.0)
    fm.AddPoint(d / 2, 0.0)
    fm.AddPoint(d / 2, -length)
    fm.AddPoint(0.0, -length)
    return self.RevolveZ(fm.GetFace())


def _boreRadius(dm):
    return dm / 2 + 0.05


def makeBlindRivetDomed(self, fa):
    d, dk, k, dm, _ = fa.dimTable
    length = fa.calc_len
    ri = _boreRadius(dm)
    zb = k * 0.3  # Hoehe des zylindrischen Kopfrands
    x1 = max(dk / 2 - (k - zb), ri + 0.1)  # Ende der flachen Kopfoberseite
    rr = dk / 2 - x1
    c45 = math.cos(math.radians(45))
    fm = _faceMaker()
    fm.AddPoint(ri, k)
    fm.AddPoint(x1, k)
    fm.AddArc(x1 + rr * c45, zb + (k - zb) * c45, dk / 2, zb)
    fm.AddPoint(dk / 2, 0.0)
    fm.AddPoint(d / 2, 0.0)
    fm.AddPoint(d / 2, -length)
    fm.AddPoint(ri, -length)
    return self.RevolveZ(fm.GetFace())


def makeBlindRivetCountersunk(self, fa):
    d, dk, k, dm, _ = fa.dimTable
    length = fa.calc_len  # Gesamtlaenge inkl. Kopf
    ri = _boreRadius(dm)
    fm = _faceMaker()
    fm.AddPoint(ri, 0.0)
    fm.AddPoint(dk / 2, 0.0)
    fm.AddPoint(d / 2, -k)
    fm.AddPoint(d / 2, -length)
    fm.AddPoint(ri, -length)
    return self.RevolveZ(fm.GetFace())


def _bomAddRivet(bom, obj, cnt):
    bom.AddFastener(trf("{} Niet {}x{}", obj.Type, obj.Diameter, obj.Length), cnt)


def register(fc):
    """In das ausgefuehrte Fasteners-Modul FastenersCmd (fc) eintragen."""
    import FastenerBase
    import FSAliases
    import FSutils
    import ScrewMaker
    import screw_maker

    for path in sorted(glob.glob(os.path.join(DATA_DIR, "*.csv"))):
        stem = os.path.splitext(os.path.basename(path))[0]
        tables = FSutils.csv2dict(path, stem, fieldsnamed=True)
        for name, table in tables.items():
            if name == "titles":
                FastenerBase.FsTitles.update(table)
            else:
                FastenerBase.FsData[name] = table

    module = globals()
    for ftype, (desc, func) in TYPES.items():
        setattr(screw_maker.Screw, func, module[func])
        ScrewMaker.screwTables[ftype] = (FAMILY, func)
        fc.FSScrewCommandTable[ftype] = (desc, GROUP, PARAMETERS)
        # absoluter Pfad ohne Endung; os.path.join laesst ihn unveraendert
        FSAliases.FSIconAliases[ftype] = os.path.join(ICON_DIR, ftype)
        if hasattr(fc, "FSAddScrewCommand"):  # nur mit GUI
            fc.FSAddScrewCommand(ftype)

    bom = getattr(FastenerBase, "FSMakeBomCommand", None)
    if bom is not None:
        setattr(bom, "Add" + FAMILY, _bomAddRivet)
