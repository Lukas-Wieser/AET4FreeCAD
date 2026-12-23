# SPDX-License-Identifier: MIT
"""DoF-Bindung: Kernlogik ohne GUI.

Eine DoF-Bindung verbindet zwei Elemente (Flaeche, Kante, Ecke, Ursprungsebene,
Ursprungspunkt, LCS ...) zweier Bauteile und sperrt gezielt einzelne
Freiheitsgrade (Tx, Ty, Tz, Rx, Ry, Rz) im Koordinatensystem von Element 1.

Der eingebaute Assembly-Solver (Ondsel/MbD) kennt nur feste Bindungstypen.
Deshalb erzeugt jede DoF-Bindung unsichtbare Hilfsbindungen (Unterklassen der
FreeCAD-Joint-Klasse), deren Koordinatensysteme (JCS) sie selbst berechnet:

    alle 6 gesperrt         -> Fest (Fixed)
    Tx+Ty+Tz                -> Kugel (Ball)
    einzelne Verschiebung   -> Punkt-in-Ebene (Distance, Typ PointInPlane)
    2 Drehungen             -> Parallel
    1 Drehung               -> Senkrecht (Perpendicular)
    3 Drehungen             -> Parallel + Senkrecht

So entstehen keine doppelt gesperrten Freiheitsgrade, auch nicht bei
Ursprungsebenen und Ursprungspunkten.

Dateien ohne Advanced Engineering Tools: Die Hilfsbindungen werden unter dem Namen der
FreeCAD-Bindungsklasse (JointObject.Joint) gespeichert, mit Detach1/Detach2
(Koordinatensysteme werden nicht nachgerechnet). Ohne AET laedt FreeCAD sie
als eigene Bindungen und loest die Baugruppe wie mit AET. Mit AET werden sie
nach dem Oeffnen wieder zu DofHelperJoint (siehe adoptHelpers).
"""

import re

import FreeCAD as App
import Part

import JointObject
import UtilsAssembly

from . import AetLabel
from .AetI18n import enumKey, localizeEnum, setEnumKey, tr, trf

AXES = ("x", "y", "z")
UNIT = {
    "x": App.Vector(1, 0, 0),
    "y": App.Vector(0, 1, 0),
    "z": App.Vector(0, 0, 1),
}
# zyklische Fortsetzung: Drehung um a wird ueber b . c = 0 gesperrt
CYCLIC = {"x": ("y", "z"), "y": ("z", "x"), "z": ("x", "y")}

AXIS_MODES = ["Bauteil", "Element"]


def tProp(a):
    return "LockT" + a.upper()


def rProp(a):
    return "LockR" + a.upper()


def vProp(a):
    return "Offset" + a.upper()


def rotZto(u):
    """Rotation, die die z-Achse auf u dreht."""
    return App.Rotation(App.Vector(0, 0, 1), u)


# ---------------------------------------------------------------------------
# Koordinatensysteme
# ---------------------------------------------------------------------------


def partGlobalPlacement(part):
    return UtilsAssembly.getGlobalPlacement([part, [""]])


def refFrame(ref, axisMode="Bauteil"):
    """Globales Koordinatensystem eines Bezugs.

    Ursprung: Lage des Elements (wie bei FreeCAD-Bindungen).
    Achsen:   'Bauteil' -> Achsen des Bauteils, 'Element' -> Achsen des Elements.
    """
    g = UtilsAssembly.getGlobalPlacement(ref) * UtilsAssembly.findPlacement(ref)
    if axisMode == "Bauteil":
        part = UtilsAssembly.getMovingPart(ref)
        rot = partGlobalPlacement(part).Rotation
        return App.Placement(g.Base, rot)
    return g


def axisMode(dj):
    """Eintrag aus AXIS_MODES (in der Bindung steht er in der Oberflaechensprache)."""
    return enumKey(dj, "AxisMode", AXIS_MODES)


def setAxisMode(dj, key):
    setEnumKey(dj, "AxisMode", AXIS_MODES, key)


def frames(dj):
    return refFrame(dj.Reference1, axisMode(dj)), refFrame(dj.Reference2, axisMode(dj))


def measured(dj):
    """Aktuelle Lage von Element 2 relativ zu Element 1 (im System von Element 1)."""
    f1, f2 = frames(dj)
    return f1.inverse() * f2


def snapRotation(rot):
    """Rundet eine Rotation auf das naechste Vielfache von 90 Grad je Achse."""
    m = rot.toMatrix()
    cols = []
    for v in (App.Vector(m.A11, m.A21, m.A31), App.Vector(m.A12, m.A22, m.A32)):
        comps = [v.x, v.y, v.z]
        i = max(range(3), key=lambda k: abs(comps[k]))
        w = [0.0, 0.0, 0.0]
        w[i] = 1.0 if comps[i] > 0 else -1.0
        cols.append(App.Vector(*w))
    x, y = cols
    if abs(x.dot(y)) > 0.5:  # degeneriert, Rotation unveraendert lassen
        return rot
    z = x.cross(y)
    mm = App.Matrix(x.x, y.x, z.x, 0, x.y, y.y, z.y, 0, x.z, y.z, z.z, 0, 0, 0, 0, 1)
    return App.Rotation(mm)


# ---------------------------------------------------------------------------
# Hilfsbindungen
# ---------------------------------------------------------------------------


def helperRoles(dj):
    T = [a for a in AXES if getattr(dj, tProp(a))]
    R = [a for a in AXES if getattr(dj, rProp(a))]
    if len(T) == 3 and len(R) == 3:
        return ["FIXED"]
    roles = []
    if len(T) == 3:
        roles.append("BALL")
    else:
        roles += ["T" + a for a in T]
    if len(R) == 3:
        roles += ["PAR_z", "PERP_z"]
    elif len(R) == 2:
        free = [a for a in AXES if a not in R][0]
        roles.append("PAR_" + free)
    elif len(R) == 1:
        roles.append("PERP_" + R[0])
    return roles


ROLE_JOINT_TYPE = {
    "FIXED": "Fixed",
    "BALL": "Ball",
    "T": "Distance",
    "PAR": "Parallel",
    "PERP": "Perpendicular",
}


def roleJointType(role):
    if role.startswith("T"):
        return "Distance"
    return ROLE_JOINT_TYPE[role.split("_")[0]]


def roleLabel(role):
    if role == "FIXED":
        return "fest"
    if role == "BALL":
        return "Tx Ty Tz"
    if role.startswith("T"):
        return "T" + role[1]
    if role.startswith("PAR_"):
        free = role[4]
        return " ".join("R" + a for a in AXES if a != free)
    return "R" + role[5]


def _partShape(part):
    try:
        return Part.getShape(part, noElementMap=True)
    except Exception:
        return None


def planarFaceName(part):
    shape = _partShape(part)
    if shape is None:
        return None
    best = None
    for i, f in enumerate(shape.Faces, 1):
        if f.Surface.TypeId == "Part::GeomPlane":
            if best is None or f.Area > best[1]:
                best = ("Face%d" % i, f.Area)
    return best[0] if best else None


def vertexName(part):
    shape = _partShape(part)
    if shape is None or not shape.Vertexes:
        return None
    return "Vertex1"


def helperRefs(dj):
    """Bezuege fuer die Hilfsbindungen.

    Der Solver erkennt Punkt-in-Ebene nur an einer *ebenen Flaeche* (Bezug 1)
    und einer *Ecke* (Bezug 2). Die Lage dieser Elemente ist egal, weil die
    Hilfsbindung ihre Koordinatensysteme selbst setzt.
    """
    part1 = UtilsAssembly.getMovingPart(dj.Reference1)
    part2 = UtilsAssembly.getMovingPart(dj.Reference2)
    face = planarFaceName(part1)
    vtx = vertexName(part2)
    if face is None:
        raise RuntimeError(
            trf("{} hat keine ebene Fläche.", part1.Label)
        )
    if vtx is None:
        raise RuntimeError(trf("{} hat keine Ecke.", part2.Label))
    return [part1, [face, face]], [part2, [vtx, vtx]]


def syncHelpers(dj):
    """Legt die Hilfsbindungen passend zu den gesperrten Freiheitsgraden an.

    Nicht waehrend eines Recompute aufrufen (legt Objekte an / loescht sie).
    """
    doc = dj.Document
    roles = helperRoles(dj)
    for h in dj.Helpers:
        if h is not None:
            adoptHelper(h)
    existing = {}
    for h in dj.Helpers:
        if h is not None and hasattr(h, "DofRole"):
            existing[h.DofRole] = h

    ref1, ref2 = helperRefs(dj) if roles else (None, None)

    keep = []
    for role in roles:
        h = existing.pop(role, None)
        if h is None:
            h = createHelper(dj, role)
        if h.JointType != roleJointType(role):
            h.JointType = roleJointType(role)
        AetLabel.setName(h, "{} [{}]".format(dj.Label, roleLabel(role)))
        if list(h.Reference1 or []) != ref1 or list(h.Reference2 or []) != ref2:
            h.Reference1 = ref1
            h.Reference2 = ref2
        keep.append(h)

    for h in existing.values():
        doc.removeObject(h.Name)

    dj.Helpers = keep
    for h in keep:
        hideInTree(h)
        h.touch()
    locked = [k + a for k in ("T", "R") for a in AXES if getattr(dj, (tProp if k == "T" else rProp)(a))]
    dj.Label2 = " ".join(locked) if locked else tr("nichts gesperrt")
    return keep


AUTO_LABEL = "AetAutoLabel"
_NUMBERED = re.compile(r"^(.*?)\s*(\d{3})$")
# laufende Nummer mit fuehrender Null; 'Profil 100' gehoert zum Namen
_COUNTER = re.compile(r"^(.*?)\s*0\d\d$")


def baseName(label):
    """'Fußwinkel 002' -> 'Fußwinkel' (Bezeichnung ohne laufende Nummer).
    label: Text oder Objekt (dann auch ohne seine Positionsnummer)."""
    label = AetLabel.strip(label)
    m = _COUNTER.match(label)
    return m.group(1) if m else label


def _usedNumbers(doc, base, skip):
    used = set()
    for o in doc.Objects:
        if o is skip:
            continue
        name = AetLabel.strip(o)
        if name == base:
            used.add(1)  # 'Fußwinkel' belegt die 001
            continue
        m = _NUMBERED.match(name)
        if m and m.group(1) == base:
            used.add(int(m.group(2)))
    return used


def autoLabel(obj, base, new=False, legacy=None):
    """Bezeichnung 'base' setzen, solange sie automatisch ist; mit der Einstellung
    'Zusaetze an Kopien' 'base 001', 'base 002' ...

    Hat der Nutzer das Objekt umbenannt, bleibt sein Name. Aeltere Objekte
    ohne Merker gelten als automatisch, wenn legacy(Label) zutrifft.
    Eine vorhandene Nummer bleibt erhalten, wenn sie frei ist.
    """
    # eigene Eigenschaft: ein Link reicht die seines Ziels durch
    own = AUTO_LABEL in obj.PropertiesList
    stored = obj.getPropertyByName(AUTO_LABEL) if own else None
    pos, name = AetLabel.suffix(obj), AetLabel.strip(obj)  # Positionsnummer bleibt
    numbered = AetLabel.suffixes()
    if stored is not None:
        # auch mit von Hand entfernter Nummer automatisch
        if name not in (stored, baseName(stored)):
            return
    elif not new and not (legacy and legacy(name)):
        return
    label = base
    if numbered:
        used = _usedNumbers(obj.Document, base, obj)
        m = _NUMBERED.match(name) if not new else None
        n = int(m.group(2)) if m else 0
        if n < 1 or n in used:
            n = 1
            while n in used:
                n += 1
        label = "{} {:03d}".format(base, n)
    AetLabel.setName(obj, label + pos)
    if not own:
        obj.addProperty("App::PropertyString", AUTO_LABEL, "AET", "intern")
        obj.setEditorMode(AUTO_LABEL, 2)
    setattr(obj, AUTO_LABEL, AetLabel.strip(obj))


def hideInTree(obj):
    """Hilfsobjekte nicht im Baum zeigen.

    Sie muessen direkt in der Bindungsgruppe liegen (sonst sieht der Solver sie
    nicht), und die Gruppe zeigt alle ihre Objekte an.
    """
    if App.GuiUp and obj.ViewObject is not None and hasattr(obj.ViewObject, "ShowInTree"):
        obj.ViewObject.ShowInTree = False
        obj.ViewObject.Visibility = False  # nicht im Baum, also auch nicht ausblendbar


def createHelper(dj, role):
    group = None
    for o in dj.InList:
        if o.TypeId == "Assembly::JointGroup":
            group = o
            break
    if group is None:
        raise RuntimeError(tr("DoF-Bindung liegt nicht in einer Bindungsgruppe."))
    h = group.newObject("App::FeaturePython", "DofHelper")
    DofHelperJoint(h, dj, role)
    if App.GuiUp:
        from . import DofGui

        DofGui.ViewProviderDofHelper(h.ViewObject)
        h.ViewObject.Visibility = False
        hideInTree(h)
    return h


def refLost(ref):
    """Bezug fehlt oder sein Element ist verloren ("?Face3")."""
    if not ref or len(ref) != 2 or ref[0] is None:
        return True
    return any("?" in str(s) for s in (ref[1] or []))


def parentRefsLost(helper):
    dj = getattr(helper, "DofParent", None)
    if dj is None:
        return False
    return refLost(dj.Reference1) or refLost(dj.Reference2)


class DofHelperJoint(JointObject.Joint):
    """Hilfsbindung fuer den Solver. Koordinatensysteme kommen von der DoF-Bindung."""

    def __init__(self, obj, parent, role):
        # bewusst nicht Joint.__init__: das wuerde setJointConnectors() und
        # damit assembly.undoSolve() aufrufen.
        obj.Proxy = self
        obj.addExtension("App::SuppressibleExtensionPython")
        obj.addProperty(
            "App::PropertyEnumeration", "JointType", "Joint", tr("Bindungstyp"), locked=True
        )
        obj.JointType = JointObject.JointTypes
        obj.JointType = roleJointType(role)
        self.createProperties(obj)
        # global: kein Bereichs-Check ("links are out of scope"), falls Bindung und
        # Hilfsbindung kurzzeitig in verschiedenen Gruppen liegen (Loeschen, Umhaengen)
        obj.addProperty("App::PropertyLinkGlobal", "DofParent", "DoF", tr("Zugehörige DoF-Bindung"))
        obj.addProperty("App::PropertyString", "DofRole", "DoF", tr("Rolle der Hilfsbindung"))
        obj.DofParent = parent
        obj.DofRole = role
        for p in ("JointType", "DofParent", "DofRole"):
            obj.setEditorMode(p, 1)
        # ohne AET: FreeCAD soll die von AET gesetzten Koordinatensysteme behalten
        obj.Detach1 = True
        obj.Detach2 = True

    def onDocumentRestored(self, obj):
        self.createProperties(obj)
        if obj.getTypeIdOfProperty("DofParent") == "App::PropertyLink":
            dj = obj.DofParent  # aeltere Dateien auf globalen Link umstellen
            obj.removeProperty("DofParent")
            obj.addProperty("App::PropertyLinkGlobal", "DofParent", "DoF", tr("Zugehörige DoF-Bindung"))
            obj.DofParent = dj
            obj.setEditorMode("DofParent", 1)

    def execute(self, obj):
        # Bezug der DoF-Bindung verloren: Lage des Elements unbekannt (FreeCAD
        # rechnet dann am Ursprung des Ursprungsteils). Hilfsbindung aussetzen,
        # statt die Bauteile dorthin zu ziehen; wieder aktiv, sobald der Bezug passt.
        lost = parentRefsLost(obj)
        if bool(getattr(obj, "Suppressed", False)) != lost:
            obj.Suppressed = lost
        if lost:
            return
        super().execute(obj)

    def updateJCSPlacements(self, obj):
        dj = getattr(obj, "DofParent", None)
        if dj is None or not dj.Reference1 or not dj.Reference2:
            return
        if parentRefsLost(obj):
            return  # letzte gueltige Lage behalten
        if obj.Reference1 is None or obj.Reference2 is None:
            return
        f1, f2 = frames(dj)
        role = obj.DofRole
        rrel = dj.LockedRotation.Rotation
        toff = App.Vector(*(getattr(dj, vProp(a)).Value for a in AXES))

        if role == "FIXED":
            g1 = f1 * App.Placement(toff, rrel)
            g2 = f2
        elif role == "BALL":
            g1 = f1 * App.Placement(toff, App.Rotation())
            g2 = f2
        elif role.startswith("T"):
            a = role[1]
            g1 = App.Placement(f1.Base, f1.Rotation * rotZto(UNIT[a]))
            g2 = App.Placement(f2.Base, App.Rotation())
            d = getattr(dj, vProp(a)).Value
            if abs(obj.Distance.Value - d) > 1e-12:
                obj.Distance = d
        elif role.startswith("PAR_"):
            u = UNIT[role[4]]
            g1 = App.Placement(f1.Base, f1.Rotation * rotZto(u))
            g2 = App.Placement(f2.Base, f2.Rotation * rrel.inverted() * rotZto(u))
        elif role.startswith("PERP_"):
            b, c = CYCLIC[role[5]]
            g1 = App.Placement(f1.Base, f1.Rotation * rotZto(UNIT[b]))
            g2 = App.Placement(f2.Base, f2.Rotation * rrel.inverted() * rotZto(UNIT[c]))
        else:
            return

        obj.Placement1 = UtilsAssembly.getGlobalPlacement(obj.Reference1).inverse() * g1
        obj.Placement2 = UtilsAssembly.getGlobalPlacement(obj.Reference2).inverse() * g2
        self.redrawJointPlacements(obj)

    def onChanged(self, obj, prop):
        # Abstand wird von der DoF-Bindung gesetzt: kein eigenes Loesen ausloesen.
        if prop == "Distance":
            return
        super().onChanged(obj, prop)


# Gespeichert wird die Hilfsbindung als FreeCAD-Bindung (Modul/Klasse aus
# __module__/__name__): ohne AET laedt FreeCAD dann JointObject.Joint. Aeltere
# Dateien nennen noch DofCore.DofHelperJoint, das bleibt ladbar.
DofHelperJoint.__module__ = "JointObject"
DofHelperJoint.__name__ = DofHelperJoint.__qualname__ = "Joint"


def adoptHelper(obj):
    """Als FreeCAD-Bindung geladene Hilfsbindung wieder von AET rechnen lassen."""
    if not isHelper(obj):
        return False
    proxy = getattr(obj, "Proxy", None)
    if proxy is None or isinstance(proxy, DofHelperJoint) or not isinstance(proxy, JointObject.Joint):
        return False
    proxy.__class__ = DofHelperJoint  # gleiche Instanz: aendert das Dokument nicht
    if App.GuiUp and obj.ViewObject is not None:
        vp = getattr(obj.ViewObject, "Proxy", None)
        try:
            from . import DofGui

            if vp is not None and isinstance(vp, JointObject.ViewProviderJoint) and not isinstance(
                vp, DofGui.ViewProviderDofHelper
            ):
                vp.__class__ = DofGui.ViewProviderDofHelper
        except Exception:
            pass
    return True


def adoptHelpers(doc):
    return sum(1 for o in doc.Objects if adoptHelper(o))


def detachHelpers(doc):
    """Vor dem Speichern: Koordinatensysteme der Hilfsbindungen festhalten (aeltere Dateien)."""
    for o in doc.Objects:
        if isHelper(o):
            for p in ("Detach1", "Detach2"):
                if hasattr(o, p) and not getattr(o, p):
                    setattr(o, p, True)


def _hookJointRestore():
    """Beim Oeffnen ruft FreeCAD onDocumentRestored der geladenen Joint-Klasse;
    danach wird die Hilfsbindung wieder zu DofHelperJoint
    (slotFinishRestoreDocument erreicht Python nicht)."""
    orig = JointObject.Joint.onDocumentRestored
    if getattr(orig, "_aetHook", False):
        return

    def onDocumentRestored(self, joint):
        orig(self, joint)
        try:
            adoptHelper(joint)
        except Exception as e:
            App.Console.PrintWarning("Advanced Engineering Tools (Hilfsbindungen): {}\n".format(e))

    onDocumentRestored._aetHook = True
    JointObject.Joint.onDocumentRestored = onDocumentRestored


_hookJointRestore()


class _HelperObserver:
    def slotStartSaveDocument(self, doc, _filename):
        try:
            detachHelpers(doc)
        except Exception as e:
            App.Console.PrintWarning("Advanced Engineering Tools (Hilfsbindungen): {}\n".format(e))


_helperObserver = None


def installObserver():
    global _helperObserver
    if _helperObserver is None:
        _helperObserver = _HelperObserver()
        App.addDocumentObserver(_helperObserver)
        for doc in App.listDocuments().values():
            adoptHelpers(doc)



# ---------------------------------------------------------------------------
# DoF-Bindung
# ---------------------------------------------------------------------------


class DofJoint:
    def __init__(self, obj):
        obj.Proxy = self
        self.setProperties(obj)

    def setProperties(self, obj):
        def add(typ, name, group, doc):
            if not hasattr(obj, name):
                obj.addProperty(typ, name, group, doc)

        add("App::PropertyXLinkSubHidden", "Reference1", tr("Bezug"), tr("Element 1 (Bezugssystem)"))
        add("App::PropertyXLinkSubHidden", "Reference2", tr("Bezug"), tr("Element 2"))
        add(
            "App::PropertyEnumeration",
            "AxisMode",
            tr("Bezug"),
            tr("Achsen der Freiheitsgrade: Bauteil 1 oder Element 1"),
        )
        if not obj.getEnumerationsOfProperty("AxisMode"):
            obj.AxisMode = AXIS_MODES
        localizeEnum(obj, "AxisMode", AXIS_MODES)
        for a in AXES:
            add("App::PropertyBool", tProp(a), tr("Freiheitsgrade"), trf("Verschiebung entlang {} sperren", a.upper()))
        for a in AXES:
            add("App::PropertyBool", rProp(a), tr("Freiheitsgrade"), trf("Drehung um {} sperren", a.upper()))
        for a in AXES:
            add("App::PropertyDistance", vProp(a), tr("Werte"), trf("Abstand entlang {}", a.upper()))
        add(
            "App::PropertyPlacement",
            "LockedRotation",
            tr("Werte"),
            tr("Gehaltene Ausrichtung von Element 2 relativ zu Element 1"),
        )
        add("App::PropertyLinkListHidden", "Helpers", "DoF", tr("Hilfsbindungen für den Solver"))
        add("App::PropertyString", "Status", "DoF", tr("Zustand"))
        obj.setEditorMode("Status", 1)

    def onDocumentRestored(self, obj):
        self.setProperties(obj)

    def execute(self, obj):
        # wie FreeCAD-Bindungen: Fehler melden, der Baum zeigt dann das "!"-Symbol
        for prop, name in (("Reference1", "Element 1"), ("Reference2", "Element 2")):
            if refLost(getattr(obj, prop, None)):
                obj.Status = tr("Bezug verloren: ") + name
                raise RuntimeError(trf("Bezug verloren in {} ({})", name, prop))
        roles = helperRoles(obj)
        n = 6 - sum(
            [getattr(obj, tProp(a)) for a in AXES] + [getattr(obj, rProp(a)) for a in AXES]
        )
        obj.Status = trf("{} gesperrt, {} frei", 6 - n, n) if roles else tr("nichts gesperrt")

    def dumps(self):
        return None

    def loads(self, state):
        return None


def getAssembly(obj):
    for o in obj.InListRecursive:
        if o.isDerivedFrom("Assembly::AssemblyObject"):
            return o
    return None


def createDofJoint(assembly, ref1, ref2):
    group = UtilsAssembly.getJointGroup(assembly)
    dj = group.newObject("App::FeaturePython", "DofJoint")
    dj.Label = tr("DoF-Bindung")
    DofJoint(dj)
    dj.Reference1 = ref1
    dj.Reference2 = ref2
    setAxisMode(dj, "Bauteil")
    captureCurrent(dj, translations=True, rotation=True)
    if App.GuiUp:
        from . import DofGui

        DofGui.ViewProviderDofJoint(dj.ViewObject)
        dj.ViewObject.Visibility = False  # neue Bindungen ausgeblendet
    return dj


def captureCurrent(dj, translations=True, rotation=True, axes=AXES):
    rel = measured(dj)
    if translations:
        for a in axes:
            setattr(dj, vProp(a), getattr(rel.Base, a))
    if rotation:
        dj.LockedRotation = App.Placement(App.Vector(), rel.Rotation)


def isHelper(obj):
    return hasattr(obj, "DofParent") and hasattr(obj, "DofRole")


def isDofJoint(obj):
    return getattr(obj, "Proxy", None).__class__.__name__ == "DofJoint"


def _brokenRef(value):
    return bool(value) and any(str(s).startswith("?") for s in (value[1] or []))


def helpersBroken(dj):
    for h in getattr(dj, "Helpers", []) or []:
        if h is not None and (_brokenRef(h.Reference1) or _brokenRef(h.Reference2)):
            return True
    return False


def repairHelpers(doc):
    """Hilfsbindungen mit verlorenen Elementbezuegen neu setzen.

    Aendert sich die Form eines Bauteils (Bohrung, SheetMetal neu berechnet),
    findet FreeCAD die gespeicherten Elementnamen manchmal nicht mehr. Fuer
    die Hilfsbindungen ist nur wichtig, *dass* sie eine ebene Flaeche und
    eine Ecke haben; welche, ist egal. Daher werden sie einfach neu gesetzt.
    Nicht waehrend eines Recompute aufrufen. Ergebnis: Anzahl reparierter Bindungen.
    """
    n = 0
    for o in doc.Objects:
        if hasattr(o, "Helpers") and hasattr(o, "Reference1") and helpersBroken(o):
            try:
                syncHelpers(o)
                n += 1
            except Exception as e:
                App.Console.PrintWarning("DoF-Bindung {}: {}\n".format(o.Label, e))
    return n


def deleteDofJoint(dj):
    doc = dj.Document
    helpers = [h for h in dj.Helpers if h is not None]
    dj.Helpers = []
    for h in helpers:
        doc.removeObject(h.Name)
    doc.removeObject(dj.Name)


# Ganz am Ende: adoptHelpers() nutzt Funktionen, die weiter oben noch nicht
# definiert waeren (NameError beim Import mit bereits geoeffnetem Dokument).
installObserver()
