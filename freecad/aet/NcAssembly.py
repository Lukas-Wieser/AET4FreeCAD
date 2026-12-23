# SPDX-License-Identifier: MIT
"""Positionsnummern fuer Baugruppen (eigener Nummernkreis, Vorgabe B1, B2, ...).

Baugruppe = Assembly oder App::Part (keine Garnitur). Gleich sind zwei Baugruppen, wenn
ihre Koerper nach einer Verschiebung und Drehung deckungsgleich liegen: gleiche Teile in
gleicher Anzahl und gleicher Lage zueinander, gleicher Werkstoff. Garnituren, Schrauben
(Fasteners) und unsichtbare Objekte zaehlen nicht und bekommen keine Nummer.
Spiegelbildliche Baugruppen sind verschieden. Unterbaugruppen (Assembly in Assembly)
bekommen eigene Nummern; im Vergleich der Oberbaugruppe zaehlen ihre Koerper.
"""

import json

import FreeCAD as App
import Part

from . import FstGarnitur as G
from . import NcExport as N
from . import NcShape as S
from .AetI18n import tr, trf

POS_PROP = "AetAssemblyPosition"
POS_DATA_PROP = "AetAssemblyData"
META_MAX = "AetAssemblyMax"


def _linked(obj):
    """Original hinter App::Link / Assembly::AssemblyLink."""
    if obj.TypeId == "Assembly::AssemblyLink":
        return getattr(obj, "LinkedObject", None) or obj
    return N.target(obj)


def isAssembly(obj):
    t = _linked(obj)
    return (t.isDerivedFrom("Assembly::AssemblyObject") or t.TypeId == "App::Part") and not G.isGarniturPart(t)


def _skip(obj):
    if obj is None or obj.TypeId in G.SKIP_TYPES or not G._visible(obj):
        return True
    return isExcluded(obj)


def isExcluded(obj):
    """Garnitur, Schraube (Fasteners) oder Hilfsobjekt: bekommt keine Nummer."""
    t = _linked(obj)
    return (G.isGarniturPart(t) or G.isFastener(t) or hasattr(t, "DofRole")
            or type(getattr(t, "Proxy", None)).__name__ == G.DATA_TYPE)


def walk(assembly):
    """Inhalt einer Baugruppe: ([(Objekt, Koerper im System der Baugruppe)], [Unterbaugruppen])."""
    leaves, subs = [], []

    def children(cont, frame):
        for c in G.directChildren(getattr(cont, "Group", [])):
            visit(c, frame)

    def visit(obj, frame):
        if _skip(obj):
            return
        t = _linked(obj)
        if t.isDerivedFrom("Assembly::AssemblyObject"):
            subs.append(obj)
        if t.isDerivedFrom("App::DocumentObjectGroup"):
            children(t, frame)
        elif t.isDerivedFrom("Assembly::AssemblyObject") or t.TypeId == "App::Part":
            placed = frame * obj.Placement
            if t is not obj and getattr(obj, "LinkTransform", False):
                placed = placed * t.Placement
            children(t, placed)
        else:
            if G.isLink(obj) or obj.TypeId == "App::Link":
                if getattr(obj, "ElementCount", 0):  # Link-Array: alle Elemente zusammen
                    shape = Part.getShape(obj)
                    place = frame
                else:
                    shape, place = G.localShape(obj), G.childFrame(frame, obj)
            else:
                shape, place = G.localShape(obj), G.childFrame(frame, obj)
            if shape is None or shape.isNull() or not shape.Solids:
                return
            shape = shape.copy(False)  # nur neue Lage, Geometrie nicht verdoppeln
            shape.Placement = place.multiply(shape.Placement)
            leaves.append((obj, shape.Solids))

    children(_linked(assembly), App.Placement())
    return leaves, subs


def signature(assembly):
    """Fingerabdruck der Baugruppe (NcShape.signature ueber alle ihre Koerper)."""
    leaves, _subs = walk(assembly)
    sig = S.signature([(s, N.grade(o)) for o, ss in leaves for s in ss])
    if sig is None:
        raise N.NcError(trf("'{}' enthält keine Volumenkörper.", assembly.Label))
    return sig


def sameAssembly(s1, s2, opts=None):
    o = N.options(opts)
    return S.congruent(s1, s2, o["tol"], o["grade"])


def positionOf(obj):
    t = _linked(obj)
    return getattr(t, POS_PROP, "") or None


class _Assemblies:
    prop = POS_PROP
    meta = META_MAX

    def target(self, obj):
        return _linked(obj)

    def data(self, obj):
        return signature(obj)

    def stored(self, obj):
        t = _linked(obj)
        try:
            j = json.loads(getattr(t, POS_DATA_PROP))
            return (getattr(t, POS_PROP), j["data"], N.options(j["options"])) if getattr(t, POS_PROP) else None
        except Exception:
            return None

    def position(self, obj):
        return positionOf(obj)

    def same(self, a, b, opts):
        return sameAssembly(a, b, opts)

    def prefix(self, o):
        return o["asm_prefix"]

    def store(self, obj, pos, data, o):
        t = _linked(obj)
        for name, doc in ((POS_PROP, tr("Positionsnummer der Baugruppe (von der Nummerierung vergeben)")),
                          (POS_DATA_PROP, tr("Geometriestand bei der Vergabe (JSON)"))):
            if name not in t.PropertiesList:
                t.addProperty("App::PropertyString", name, N.POS_GROUP, doc)
        t.setPropertyStatus(POS_DATA_PROP, ["Hidden", "ReadOnly"])
        setattr(t, POS_PROP, pos)
        opt = {k: o[k] for k in ("tol", "grade")}
        setattr(t, POS_DATA_PROP, json.dumps({"data": data, "options": opt}, separators=(",", ":")))


def allObjects(doc):
    """(Baugruppen, Teile) des ganzen Modells: die sichtbaren obersten Objekte, Ordner
    aufgeloest; ohne Garnituren und Schrauben."""
    inside = {c.Name for o in doc.Objects if o.hasExtension("App::GroupExtension") for c in o.Group}
    asms, parts = [], []

    def visit(o):
        if _skip(o):
            return
        if o.isDerivedFrom("App::DocumentObjectGroup"):
            for c in G.directChildren(o.Group):
                visit(c)
        elif isAssembly(o):
            asms.append(o)
        else:
            shape = getattr(o, "Shape", None)
            if shape is not None and not shape.isNull() and shape.Solids:
                parts.append(o)

    for o in doc.Objects:
        if o.Name not in inside:
            visit(o)
    return asms, parts


def collect(assemblies):
    """(alle Baugruppen samt Unterbaugruppen, alle Teile darin); je Original einmal."""
    asms, parts, seen = [], [], set()

    def add(asm):
        t = _linked(asm)
        key = (t.Document.Name, t.Name)
        if key in seen:
            return
        seen.add(key)
        leaves, subs = walk(asm)
        for s in subs:
            add(s)
        asms.append(asm)  # Unterbaugruppen zuerst
        parts.extend(o for o, _s in leaves)

    for a in assemblies:
        add(a)
    return asms, parts


def selectedParts(selection):
    """Teile bzw. Baugruppen zu einer Auswahl [(oberstes Objekt, [Unterpfade])]
    (Gui.Selection.getSelectionEx("", 0)). In der 3D-Ansicht waehlt ein Klick den letzten
    Schritt eines Bodys (z. B. seine Bohrung); gemeint ist das Teil in der Baugruppe.
    Garnituren, Schrauben und Hilfsobjekte fallen weg."""
    out, seen = [], set()
    for root, subs in selection:
        for sub in subs or [""]:
            cur, path = root, ""
            for name in sub.split("."):
                if not (isAssembly(cur) or cur.isDerivedFrom("App::DocumentObjectGroup")):
                    break  # Teil erreicht
                if not name or name.startswith(";"):
                    break
                try:
                    nxt = root.getSubObject(path + name + ".", retType=1)
                except Exception:
                    nxt = None
                if nxt is None:
                    break  # Flaeche, Kante ...
                cur, path = nxt, path + name + "."
            key = (root.Document.Name, root.Name, path)
            if key not in seen and not isExcluded(cur):
                seen.add(key)
                out.append(cur)
    return out


def expand(objs):
    """Baugruppen durch ihre Teile ersetzen, je Vorkommen einmal (fuer die Stueckzahl).
    Was in einer ausgewaehlten Baugruppe liegt, zaehlt nicht noch einmal."""
    asms = [o for o in objs if isAssembly(o)]
    tops = [_linked(a) for a in asms]

    def nested(o):
        p = o.getParentGeoFeatureGroup() or o.getParentGroup()
        return p is not None and (p in tops or nested(p))

    parts = []
    for a in asms:
        if nested(a):
            continue
        for o, _solids in walk(a)[0]:
            n = getattr(o, "ElementCount", 0) if o.TypeId == "App::Link" else 0
            parts += [N.target(o)] * n if n else [o]
    return parts + [o for o in objs if o not in asms and o not in parts]


def numberAssemblies(assemblies, opts=None, log=None, progress=None):
    """Baugruppen (samt Unterbaugruppen) nummerieren; Ergebnis wie NcExport.number()."""
    say = log or (lambda _m: None)
    o = N.options(opts)
    o["start"] = o["asm_start"]  # eigener Nummernkreis
    return N.number(_Assemblies(), collect(assemblies)[0], o, say, progress)
