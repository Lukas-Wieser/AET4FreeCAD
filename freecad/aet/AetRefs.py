# SPDX-License-Identifier: MIT
"""Verlorene Elementbezuege von Bindungen ueber die Geometrie wiederfinden.

Aendert sich die Form eines Bauteils (Ausschnitt, Tasche, SheetMetal neu
berechnet), verliert FreeCAD manchmal den Bezug auf eine Flaeche, Kante oder
Ecke, obwohl das Element noch da ist. Der Bezug erscheint dann als "?Face3",
und die Bindung meldet "Broken link".

Abhilfe in zwei Teilen:

- ``record(doc)`` merkt sich zu jedem gueltigen Bezug die Geometrie des
  Elements im eigenen Koordinatensystem des Bauteils (Ebene und Normale,
  Achse und Radius, Punkt ...). Das passiert nach jedem Neuberechnen; die
  Signatur steht in einer versteckten Eigenschaft der Bindung und wird mit
  der Datei gespeichert (geschrieben nur, wenn sie sich aendert).
- ``repair(doc)`` sucht fuer verlorene Bezuege im neuen Bauteil das Element
  mit derselben Geometrie und setzt den Bezug darauf. Fuer FreeCAD-Bindungen
  ohne gemerkte Geometrie (z. B. direkt nach dem Oeffnen schon verloren)
  dient die zuletzt berechnete Lage der Bindung (Placement1/2) als Anhalt.

Betroffen sind FreeCAD-Bindungen und DoF-Bindungen (auch die Haltebindungen
der Garnituren); die Hilfsbindungen setzt ``DofCore.repairHelpers`` neu.
"""

import json

import FreeCAD as App
import Part

TOL = 1e-3  # mm, Abstand fuer "liegt auf"
ANG = 1e-4  # 1 - |cos|, fuer "parallel"
PROPS = ("Reference1", "Reference2")
SIG_PROP = "AetRefSignature"  # versteckte Eigenschaft an der Bindung
# Stringliste, nicht String: der Bindungsdialog von FreeCAD schreibt beim OK
# jede Stringeigenschaft ungeschuetzt als obj.X = "wert" in Python-Code. Das
# JSON mit seinen Anfuehrungszeichen gaebe einen SyntaxError, und die Bindung
# liesse sich nicht mehr neu setzen. Listen laesst der Dialog aus.
SIG_TYPE = "App::PropertyStringList"


# ---------------------------------------------------------------------------
# Bezuege zerlegen
# ---------------------------------------------------------------------------


def isBindingJoint(obj):
    """FreeCAD-Bindung oder DoF-Bindung (keine Hilfsbindung)."""
    cls = getattr(getattr(obj, "Proxy", None), "__class__", None)
    if hasattr(obj, "DofRole") and hasattr(obj, "DofParent"):
        return False  # Hilfsbindung (heisst beim Speichern auch "Joint")
    return cls is not None and cls.__name__ in ("Joint", "DofJoint") and hasattr(obj, "Reference1")


def _split(sub):
    """'Link.Body.?Face3' -> ('Link.Body.', 'Face3')"""
    s = sub.replace("?", "")
    head, _, elt = s.rpartition(".")
    return (head + "." if head else ""), elt


def _type(elt):
    for t in ("Face", "Edge", "Vertex"):
        if elt.startswith(t) and elt[len(t):].isdigit():
            return t
    return None


def _owner(ref):
    """Objekt, das das Element traegt, und seine Form im eigenen System."""
    import UtilsAssembly

    clean = [ref[0], [s.replace("?", "") for s in ref[1]]]
    obj = UtilsAssembly.getObject(clean)
    if obj is None:
        return None, None
    try:
        shape = Part.getShape(obj, noElementMap=True, transform=False)
    except Exception:
        return obj, None
    return obj, shape


def _element(shape, elt):
    try:
        e = shape.getElement(elt)
    except Exception:
        return None
    return None if e is None or e.isNull() else e


def broken(value):
    return bool(value) and len(value) == 2 and any("?" in str(s) for s in (value[1] or []))


# ---------------------------------------------------------------------------
# Signaturen
# ---------------------------------------------------------------------------


def _vec(v):
    return (v.x, v.y, v.z)


def signature(e):
    """Geometrie eines Elements als einfaches Tupel-Dict."""
    if isinstance(e, Part.Vertex):
        return {"t": "Vertex", "p": _vec(e.Point)}
    if isinstance(e, Part.Edge):
        c = e.Curve
        sig = {"t": "Edge", "c": c.TypeId, "p": _vec(e.CenterOfMass), "l": e.Length}
        if c.TypeId == "Part::GeomLine":
            sig["n"] = _vec(c.Direction)
        elif c.TypeId == "Part::GeomCircle":
            sig["p"], sig["n"], sig["r"] = _vec(c.Center), _vec(c.Axis), c.Radius
        return sig
    if isinstance(e, Part.Face):
        s = e.Surface
        sig = {"t": "Face", "s": s.TypeId, "p": _vec(e.CenterOfMass), "a": e.Area}
        if s.TypeId == "Part::GeomPlane":
            sig["n"] = _vec(e.normalAt(*_uvMid(e)))
        elif s.TypeId in ("Part::GeomCylinder", "Part::GeomCone"):
            sig["o"], sig["n"] = _vec(s.Center if hasattr(s, "Center") else s.Apex), _vec(s.Axis)
            if hasattr(s, "Radius"):
                sig["r"] = s.Radius
        return sig
    return None


def _uvMid(face):
    u0, u1, v0, v1 = face.ParameterRange
    return (u0 + u1) / 2, (v0 + v1) / 2


def _parallel(a, b, sameSense=False):
    d = a.normalize().dot(b.normalize())
    return (d > 1 - ANG) if sameSense else (abs(d) > 1 - ANG)


def _onLine(p, base, direction):
    d = App.Vector(direction).normalize()
    return (p - base).cross(d).Length < TOL


def _dist(shape, p):
    try:
        return shape.distToShape(Part.Vertex(p))[0]
    except Exception:
        return 1e9


def _candidates(shape, sig):
    """(Name, Rang) aller Elemente, die zur Signatur passen; kleiner Rang = besser."""
    t = sig["t"]
    p = App.Vector(*sig["p"])
    n = App.Vector(*sig["n"]) if "n" in sig else None
    elems = {"Face": shape.Faces, "Edge": shape.Edges, "Vertex": shape.Vertexes}[t]
    res = []
    for i, e in enumerate(elems, 1):
        name = "%s%d" % (t, i)
        if t == "Vertex":
            d = (e.Point - p).Length
            if d < TOL:
                res.append((name, d))
            continue
        if t == "Edge":
            c = e.Curve
            if sig.get("c") and c.TypeId != sig["c"]:
                continue
            if c.TypeId == "Part::GeomLine" and n is not None:
                if _parallel(c.Direction, n) and _onLine(p, c.Location, c.Direction):
                    res.append((name, _dist(e, p)))
            elif c.TypeId == "Part::GeomCircle" and n is not None:
                if _parallel(c.Axis, n) and (c.Center - p).Length < TOL and abs(c.Radius - sig.get("r", c.Radius)) < TOL:
                    res.append((name, abs(e.Length - sig.get("l", e.Length))))
            elif (e.CenterOfMass - p).Length < TOL:
                res.append((name, 0.0))
            continue
        # Flaechen
        s = e.Surface
        if sig.get("s") and s.TypeId != sig["s"]:
            continue
        if s.TypeId == "Part::GeomPlane" and n is not None:
            nn = e.normalAt(*_uvMid(e))
            if _parallel(nn, n, sameSense=not sig.get("any")) and abs((e.CenterOfMass - p).dot(nn.normalize())) < TOL:
                # gleiche Ebene: die Flaeche, die dem alten Mittelpunkt am naechsten liegt
                res.append((name, _dist(e, p) + 1e-6 * abs(e.Area - sig.get("a", e.Area))))
        elif s.TypeId in ("Part::GeomCylinder", "Part::GeomCone") and n is not None:
            o = App.Vector(*sig["o"]) if "o" in sig else p
            sc = s.Center if hasattr(s, "Center") else s.Apex
            if _parallel(s.Axis, n) and _onLine(sc, o, n) and abs(getattr(s, "Radius", 0) - sig.get("r", getattr(s, "Radius", 0))) < TOL:
                res.append((name, _dist(e, p)))
        elif (e.CenterOfMass - p).Length < TOL and abs(e.Area - sig.get("a", e.Area)) < max(TOL, 1e-3 * e.Area):
            res.append((name, 0.0))
    res.sort(key=lambda x: x[1])
    return res


def _placementSig(obj, prop, index, elt):
    """Ersatz-Signatur aus der zuletzt berechneten Lage einer FreeCAD-Bindung."""
    name = "Placement" + prop[-1]
    if not hasattr(obj, name):
        return None
    plc = getattr(obj, name)
    z = plc.Rotation.multVec(App.Vector(0, 0, 1))
    t = _type(elt)
    if t == "Vertex":
        return {"t": t, "p": _vec(plc.Base)}
    if t == "Face":
        # FreeCAD legt die Achse nach der Flaechengeometrie, nicht nach der
        # Aussenseite: die Normale kann umgekehrt sein
        return {"t": t, "p": _vec(plc.Base), "n": _vec(z), "s": "Part::GeomPlane", "any": True}
    return None


# ---------------------------------------------------------------------------
# Merken und Reparieren
# ---------------------------------------------------------------------------


def _stored(o):
    """Gespeicherte Signaturen der Bindung: {Eigenschaft: [Teilnamen, Signaturen]}."""
    try:
        value = getattr(o, SIG_PROP, "")
        if not isinstance(value, str):
            value = "".join(value)
        return json.loads(value or "{}")
    except Exception:
        return {}


def _addSigProp(o):
    o.addProperty(SIG_TYPE, SIG_PROP, "Base", "Advanced Engineering Tools: Geometrie der Bezuege (Reparatur)")
    # weder anzeigen noch neu berechnen: reine Merkhilfe
    o.setPropertyStatus(SIG_PROP, ["Hidden", "Output", "NoRecompute"])


def migrate(doc):
    """Signaturen aus Dateien bis 0.8.0 (Stringeigenschaft) umstellen, auch an
    Bindungen mit verlorenem Bezug. Ergebnis: Anzahl umgestellter Bindungen."""
    n = 0
    for o in doc.Objects:
        if not hasattr(o, SIG_PROP) or o.getTypeIdOfProperty(SIG_PROP) == SIG_TYPE:
            continue
        text = getattr(o, SIG_PROP)
        o.removeProperty(SIG_PROP)
        _addSigProp(o)
        setattr(o, SIG_PROP, [text])
        n += 1
    return n


def _store(o, data):
    text = [json.dumps(data, sort_keys=True)]
    if hasattr(o, SIG_PROP) and list(getattr(o, SIG_PROP)) == text:
        return False
    if not hasattr(o, SIG_PROP):
        _addSigProp(o)
    setattr(o, SIG_PROP, text)
    return True


def _round(sig):
    if sig is None:
        return None
    return {k: (tuple(round(x, 6) for x in v) if isinstance(v, tuple) else
                round(v, 6) if isinstance(v, float) else v) for k, v in sig.items()}


def record(doc):
    """Geometrie aller gueltigen Bindungsbezuege merken (in der Bindung, damit
    sie auch nach dem Neuoeffnen da ist). Ergebnis: Anzahl geaenderter Bindungen."""
    migrate(doc)
    n = 0
    shapes = {}  # Form je Bauteil nur einmal holen
    for o in doc.Objects:
        if not isBindingJoint(o):
            continue
        data = _stored(o)
        new = dict(data)
        for prop in PROPS:
            ref = getattr(o, prop, None)
            if not ref or len(ref) != 2 or not ref[1] or broken(ref):
                continue  # verlorene Bezuege: alte Signatur behalten
            ck = (ref[0].Name, _split(ref[1][0])[0])
            if ck not in shapes:
                shapes[ck] = _owner(ref)[1]
            shape = shapes[ck]
            if shape is None:
                continue
            sigs = []
            for sub in ref[1]:
                elt = _split(sub)[1]
                e = _element(shape, elt) if _type(elt) else None
                sigs.append(_round(signature(e)) if e is not None else None)
            new[prop] = [list(ref[1]), sigs]
        # ueber JSON vergleichen (Tupel/Listen)
        if json.loads(json.dumps(new)) != data and _store(o, new):
            n += 1
    return n


def _plan(o, prop):
    """Neue Teilnamen fuer einen verlorenen Bezug oder None."""
    ref = getattr(o, prop, None)
    if not broken(ref):
        return None
    _obj, shape = _owner(ref)
    if shape is None:
        return None
    mem = _stored(o).get(prop)
    subs = list(ref[1])
    out = []
    for i, sub in enumerate(subs):
        head, elt = _split(sub)
        if "?" not in sub:
            out.append(sub)
            continue
        sig = None
        if mem is not None and i < len(mem[1]) and _split(mem[0][i])[1] and mem[1][i] is not None:
            # gemerkte Geometrie gilt nur, wenn derselbe Bezug gemeint war
            if _split(mem[0][i])[0] == head:
                sig = mem[1][i]
        if sig is None and o.Proxy.__class__.__name__ == "Joint" and not hasattr(o, "DofRole"):
            sig = _placementSig(o, prop, i, elt)
        if sig is None:
            return None
        cands = _candidates(shape, sig)
        if not cands and i > 0 and out and _type(_split(out[0])[1]) == "Face" and sig.get("t") == "Vertex":
            # Ecke nicht zu finden (Lage war der Flaechenmittelpunkt): die
            # Flaeche selbst nehmen, FreeCAD nutzt dann wieder deren Mittelpunkt
            out.append(out[0])
            continue
        if not cands:
            return None
        out.append(head + cands[0][0])
    return out


def lost(doc):
    """Verlorene Bezuege, die sich nicht wiederfinden lassen: (Bindung, Eigenschaft)."""
    return [(o, p) for o in doc.Objects if isBindingJoint(o) for p in PROPS
            if broken(getattr(o, p, None)) and not _plan(o, p)]


def repairable(doc):
    return [(o, p) for o in doc.Objects if isBindingJoint(o) for p in PROPS if _plan(o, p)]


def repair(doc):
    """Verlorene Bezuege neu setzen. Ergebnis: Liste (Bindung, Eigenschaft, alt, neu)."""
    done = []
    for o in doc.Objects:
        if not isBindingJoint(o):
            continue
        for prop in PROPS:
            new = _plan(o, prop)
            if not new:
                continue
            ref = getattr(o, prop)
            old = list(ref[1])
            setattr(o, prop, [ref[0], new])
            done.append((o, prop, old, new))
    if done:
        record(doc)
    return done
