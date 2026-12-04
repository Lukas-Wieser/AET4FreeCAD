# SPDX-License-Identifier: MIT
"""Freiheitsgrad-Analyse (Schraubentheorie, linearisiert).

Jede Bindung sperrt Bewegungsrichtungen. Eine gesperrte Verschiebung entlang n
am Punkt p und eine gesperrte Drehung um a werden als Zeilen einer Matrix
geschrieben, die auf die Relativbewegung (v, w) wirkt:

    Verschiebung:  [ n , (p - c) x n ]
    Drehung:       [ 0 , a ]

Rang der Matrix = gesperrte Freiheitsgrade, Nullraum = freie Bewegungen.
Eine neue Sperre ist doppelt (redundant), wenn sie den Rang nicht erhoeht.
"""

import math

import FreeCAD as App
import Part

import UtilsAssembly
import DofCore

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

TOL = 1e-6


# ---------------------------------------------------------------------------
# Hilfsfunktionen
# ---------------------------------------------------------------------------


def _axes(plc):
    r = plc.Rotation
    return (
        r.multVec(App.Vector(1, 0, 0)),
        r.multVec(App.Vector(0, 1, 0)),
        r.multVec(App.Vector(0, 0, 1)),
    )


def _jcs(joint, idx):
    ref = joint.Reference1 if idx == 1 else joint.Reference2
    plc = joint.Placement1 if idx == 1 else joint.Placement2
    return UtilsAssembly.getJcsGlobalPlc(plc, ref)


def _elementKind(ref):
    """'Point', 'Line', 'Circle', 'Plane', 'Cylinder', ... oder 'Other'."""
    try:
        name = UtilsAssembly.getElementName(ref[1][0])
    except Exception:
        return "Other"
    if not name:
        return "Other"
    obj = UtilsAssembly.getObject(ref)
    if obj is None:
        return "Other"
    try:
        shape = Part.getShape(obj, noElementMap=True)
        el = shape.getElement(name)
    except Exception:
        return "Other"
    if name.startswith("Vertex"):
        return "Point"
    if name.startswith("Edge"):
        t = el.Curve.TypeId
        if t == "Part::GeomLine":
            return "Line"
        if t == "Part::GeomCircle":
            return "Circle"
        return "Edge"
    if name.startswith("Face"):
        t = el.Surface.TypeId
        return {
            "Part::GeomPlane": "Plane",
            "Part::GeomCylinder": "Cylinder",
            "Part::GeomSphere": "Sphere",
            "Part::GeomCone": "Cone",
            "Part::GeomTorus": "Torus",
        }.get(t, "Face")
    return "Other"


def _isActive(joint):
    if getattr(joint, "Suppressed", False):
        return False
    if hasattr(joint, "Activated") and not joint.Activated:
        return False
    return True


# ---------------------------------------------------------------------------
# Sperren je Bindung
# ---------------------------------------------------------------------------


def jointLocks(joint):
    """Liefert (Teil1, Teil2, [('T', n, p) | ('R', a, None)], bekannt).

    Alle Vektoren global. 'bekannt' ist False, wenn der Bindungstyp nicht
    ausgewertet werden kann.
    """
    ref1, ref2 = joint.Reference1, joint.Reference2
    if not ref1 or not ref2:
        return None
    p1 = UtilsAssembly.getMovingPart(ref1)
    p2 = UtilsAssembly.getMovingPart(ref2)
    g1, g2 = _jcs(joint, 1), _jcs(joint, 2)
    x1, y1, z1 = _axes(g1)
    o1 = g1.Base
    jt = joint.JointType
    L = []

    def T(*vs, p=o1):
        for v in vs:
            L.append(("T", v, p))

    def R(*vs):
        for v in vs:
            L.append(("R", v, None))

    known = True
    if jt == "Fixed":
        T(x1, y1, z1)
        R(x1, y1, z1)
    elif jt == "Revolute":
        T(x1, y1, z1)
        R(x1, y1)
    elif jt == "Cylindrical":
        T(x1, y1)
        R(x1, y1)
    elif jt == "Slider":
        T(x1, y1)
        R(x1, y1, z1)
    elif jt == "Ball":
        T(x1, y1, z1)
    elif jt == "Parallel":
        R(x1, y1)
    elif jt in ("Perpendicular", "Angle"):
        z2 = _axes(g2)[2]
        a = z1.cross(z2)
        if a.Length < 1e-9:
            a = x1
        R(a.normalize())
    elif jt == "Distance":
        k1, k2 = _elementKind(ref1), _elementKind(ref2)
        x2, y2, z2 = _axes(g2)
        kinds = {k1, k2}
        if k1 == "Point" and k2 == "Point":
            if abs(joint.Distance.Value) < 1e-9:
                T(x1, y1, z1)
            else:
                n = g2.Base - g1.Base
                T(n.normalize() if n.Length > 1e-9 else z1)
        elif kinds == {"Point", "Plane"}:
            if k1 == "Plane":
                T(z1)
            else:
                T(z2, p=g2.Base)
        elif kinds == {"Line", "Plane"}:
            if k1 == "Plane":
                zp, d = z1, z2
            else:
                zp, d = z2, z1
            a = d.cross(zp)
            T(zp)
            if a.Length > 1e-9:
                R(a.normalize())
        elif kinds == {"Point", "Line"}:
            if k1 == "Line":
                T(x1, y1)
            else:
                T(x2, y2, p=g2.Base)
        elif k1 == "Plane" and k2 == "Plane" or "Other" in kinds:
            # Ebene-Ebene (auch Ursprungsebenen, Ursprungspunkte, LCS)
            T(z1)
            R(x1, y1)
        else:
            known = False
    else:
        known = False
    return p1, p2, L, known


def jointsOf(assembly):
    group = UtilsAssembly.getJointGroup(assembly)
    if group is None:
        return []
    return [o for o in group.Group if hasattr(o, "JointType") and _isActive(o)]


def groundedParts(assembly):
    group = UtilsAssembly.getJointGroup(assembly)
    res = set()
    if group is None:
        return res
    for o in group.Group:
        if hasattr(o, "ObjectToGround") and o.ObjectToGround is not None:
            res.add(o.ObjectToGround)
    return res


# ---------------------------------------------------------------------------
# Matrix / Rang
# ---------------------------------------------------------------------------


def _rows(locks, c, Ls):
    rows = []
    for kind, v, p in locks:
        if kind == "T":
            m = (p - c) * (1.0 / Ls)
            w = m.cross(v)
            rows.append([v.x, v.y, v.z, w.x, w.y, w.z])
        else:
            rows.append([0.0, 0.0, 0.0, v.x, v.y, v.z])
    return rows


def _rank(rows):
    if not rows:
        return 0
    return int(np.linalg.matrix_rank(np.array(rows, dtype=float), tol=TOL))


def _scale(parts):
    bb = App.BoundBox()
    for p in parts:
        try:
            bb.add(p.Shape.BoundBox)
        except Exception:
            pass
    if not bb.isValid():
        return App.Vector(), 100.0
    return bb.Center, max(bb.DiagonalLength, 1.0)


def locksBetween(assembly, partA, partB, exclude=()):
    """Alle Sperren aus Bindungen, die genau partA und partB verbinden."""
    res = []
    unknown = []
    ex = set(o.Name for o in exclude)
    for j in jointsOf(assembly):
        if j.Name in ex:
            continue
        r = jointLocks(j)
        if r is None:
            continue
        p1, p2, L, known = r
        if {p1, p2} != {partA, partB}:
            continue
        if not known:
            unknown.append(j)
        res.append((j, L))
    return res, unknown


def dofStatus(dj):
    """Status der 6 Freiheitsgrade einer DOF-Bindung.

    Rueckgabe: dict 'Tx'.. 'Rz' -> 'frei' | 'gesperrt' | 'anderweitig'
    plus Liste der Bindungen, die nicht ausgewertet werden konnten.
    """
    assembly = DofCore.getAssembly(dj)
    partA = UtilsAssembly.getMovingPart(dj.Reference1)
    partB = UtilsAssembly.getMovingPart(dj.Reference2)
    f1, _f2 = DofCore.frames(dj)
    x, y, z = _axes(f1)
    ax = {"x": x, "y": y, "z": z}

    others, unknown = locksBetween(assembly, partA, partB, exclude=list(dj.Helpers) + [dj])
    c, Ls = _scale([partA, partB])
    base = []
    for _j, L in others:
        base += _rows(L, c, Ls)

    grounded = groundedParts(assembly)
    res = {}
    for a in DofCore.AXES:
        for kind, prop in (("T", DofCore.tProp(a)), ("R", DofCore.rProp(a))):
            key = kind + a
            if getattr(dj, prop):
                res[key] = "gesperrt"
                continue
            cand = _rows([(kind, ax[a], f1.Base)], c, Ls)
            if base and _rank(base + cand) == _rank(base):
                res[key] = "anderweitig"
            else:
                res[key] = "frei"
    # doppelt: selbst gesperrt UND anderweitig gesperrt
    doubled = []
    for a in DofCore.AXES:
        for kind, prop in (("T", DofCore.tProp(a)), ("R", DofCore.rProp(a))):
            if getattr(dj, prop) and base:
                cand = _rows([(kind, ax[a], f1.Base)], c, Ls)
                if _rank(base + cand) == _rank(base):
                    doubled.append(kind + a)
    return res, doubled, unknown, (partA in grounded and partB in grounded)


def partFreedom(assembly, part):
    """Verbleibende Freiheitsgrade eines Bauteils, andere Bauteile als fest betrachtet.

    Rueckgabe: dict mit 'count', 'translations' [Vector], 'rotations'
    [(Achse, Punkt)], 'unknown' [Bindungen], 'grounded' bool.
    """
    if part in groundedParts(assembly):
        return {"count": 0, "translations": [], "rotations": [], "unknown": [], "grounded": True}
    locks = []
    unknown = []
    for j in jointsOf(assembly):
        r = jointLocks(j)
        if r is None:
            continue
        p1, p2, L, known = r
        if part not in (p1, p2) or p1 == p2:
            continue
        if not known:
            unknown.append(j)
        locks += L
    c, Ls = _scale([part])
    rows = _rows(locks, c, Ls)
    if rows:
        M = np.array(rows, dtype=float)
        _u, s, vt = np.linalg.svd(M)
        rank = int((s > TOL * max(1.0, s[0])).sum())
        N = vt[rank:].T  # 6 x k
    else:
        N = np.eye(6)
    k = N.shape[1]
    translations = []
    rotations = []
    if k:
        Nw = N[3:, :]
        # reine Verschiebungen: Kombinationen mit w = 0
        if Nw.size:
            _u2, s2, vt2 = np.linalg.svd(Nw)
            r2 = int((s2 > TOL).sum())
            Z = vt2[r2:].T
        else:
            Z = np.eye(k)
        if Z.size:
            Tv = N[:3, :] @ Z
            Q, _ = np.linalg.qr(Tv)
            for i in range(Tv.shape[1]):
                v = Q[:, i]
                translations.append(App.Vector(*v))
        # Drehungen: Rest des Nullraums
        nT = len(translations)
        if k - nT > 0:
            # Orthogonales Komplement der reinen Verschiebungen im Nullraum
            if Z.size:
                P = np.eye(k) - Z @ np.linalg.pinv(Z)
                U, s3, _ = np.linalg.svd(P)
                Rb = N @ U[:, : k - nT]
            else:
                Rb = N
            for i in range(Rb.shape[1]):
                v = Rb[:3, i]
                w = Rb[3:, i]
                wn = float(np.dot(w, w))
                if wn < 1e-12:
                    continue
                axis = App.Vector(*w).normalize()
                # Punkt auf der Achse (skaliert zurueck)
                pm = np.cross(w, v) / wn
                point = c + App.Vector(*pm) * Ls
                rotations.append((axis, point))
    return {
        "count": k,
        "translations": translations,
        "rotations": rotations,
        "unknown": unknown,
        "grounded": False,
    }
