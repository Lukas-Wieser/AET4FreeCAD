# SPDX-License-Identifier: MIT
"""Fehlende Abwicklungen von Kantblechen mit SheetMetal erstellen (fuer den NC-Export)."""

import FreeCAD as App
import Part

from . import AetLabel
from . import NcExport as N
from .AetI18n import tr, trf


def available():
    """Ist das SheetMetal-Add-on installiert?"""
    try:
        import SheetMetalUnfoldCmd

        return hasattr(SheetMetalUnfoldCmd, "SMUnfold")
    except Exception as e:
        App.Console.PrintLog("DSTV: SheetMetal nicht verfügbar: {}\n".format(e))
        return False


def _existing(doc):
    return [o for o in doc.Objects if o.TypeId != "App::Link" and N.isBlank(o)]


def kFactorInfo(obj):
    """Text zum K-Faktor, mit dem abgewickelt wird (er bestimmt die Zuschnittlaenge)."""
    old = _existing(N.bentSource(obj).Document)
    if old and hasattr(old[-1], "KFactor"):
        if getattr(old[-1], "MaterialSheet", "_manual") not in ("_manual", "_none"):
            return trf("K-Faktor nach Tabelle '{}', wie die vorhandenen Abwicklungen", old[-1].MaterialSheet)
        return trf("K-Faktor {:.2f} ({}), wie die vorhandenen Abwicklungen", float(old[-1].KFactor),
                   str(getattr(old[-1], "KFactorStandard", "")).upper())
    return tr("K-Faktor wie zuletzt in SheetMetal verwendet")


def _baseFace(shape):
    """Name der groessten ebenen Flaeche."""
    planes = [(f.Area, -i) for i, f in enumerate(shape.Faces) if isinstance(f.Surface, Part.Plane)]
    if not planes:
        raise N.NcError(tr("Keine ebene Fläche gefunden."))
    return "Face{}".format(1 - max(planes)[1])


def create(obj):
    """Abwicklung zu einem Kantblech anlegen (bei gespiegelten am Original) und liefern.
    K-Faktor und Ordner wie bei vorhandenen Abwicklungen. NcError, wenn es nicht klappt."""
    import SheetMetalUnfoldCmd as SM

    part = N.bentSource(obj)
    doc = part.Document
    old = _existing(doc)
    step = getattr(part, "Tip", None) or part
    face = _baseFace(step.Shape)
    active = App.ActiveDocument
    if active is not doc:
        App.setActiveDocument(doc.Name)  # SheetMetal sucht im aktiven Dokument
    new = None
    try:
        new = doc.addObject("Part::FeaturePython", part.Name + "_Unfold")
        new.Label = AetLabel.strip(part) + "_Unfold"
        SM.SMUnfold(new, step, [face])
        if App.GuiUp:
            SM.SMUnfoldViewProvider(new.ViewObject)
        if old:
            for p in ("KFactorStandard", "KFactor", "MaterialSheet"):  # Norm zuerst
                if hasattr(old[-1], p) and hasattr(new, p):
                    setattr(new, p, getattr(old[-1], p))
        new.recompute()
        if new.Shape.isNull() or not new.isValid():
            raise N.NcError(tr("SheetMetal konnte das Teil nicht abwickeln."))
        N.plateData(new)  # eben?
        groups = {g.Name: g for g in (o.getParentGroup() for o in old) if g is not None}
        if len(groups) == 1:
            list(groups.values())[0].addObject(new)
        new.Visibility = False
        return new
    except Exception as e:
        if new is not None:
            doc.removeObject(new.Name)
        if isinstance(e, N.NcError):
            raise N.NcError(tr("SheetMetal konnte das Teil nicht abwickeln."))
        raise N.NcError(trf("SheetMetal konnte das Teil nicht abwickeln ({}).", e))
    finally:
        if active is not None and active is not doc:
            App.setActiveDocument(active.Name)
