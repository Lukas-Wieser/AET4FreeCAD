# SPDX-License-Identifier: MIT
"""Bezeichnungen: Positionsnummer am Ende ('Befestigungsteil [5]') und die
Einstellung, ob Kopien Zusaetze bekommen ('Lasche 002', 'Lasche (gespiegelt)')."""

import re

import FreeCAD as App

PARAM = "User parameter:BaseApp/Preferences/Mod/AET4FreeCAD"
SUFFIXES = "NameSuffixes"  # Standard aus: Kopien heissen wie das Teil
_DOCUMENT = "User parameter:BaseApp/Preferences/Document"

_OLD_SUFFIX = re.compile(r"\s*\[Pos [^\]]*\]$")  # frueheres Format '[Pos 5]'
_POSITIONS = ("AetPosition", "AetAssemblyPosition")


def suffixes():
    """True, wenn Kopien laufende Nummern und '(gespiegelt)' bekommen sollen."""
    return App.ParamGet(PARAM).GetBool(SUFFIXES, False)


def setName(obj, label):
    """Bezeichnung setzen, auch wenn es sie schon gibt.

    Ohne die FreeCAD-Einstellung 'doppelte Bezeichnungen' wuerde FreeCAD sonst
    selbst '001' anhaengen; sie wird nur fuer diese Zuweisung eingeschaltet."""
    if obj.Label == label:
        return
    prefs = App.ParamGet(_DOCUMENT)
    if prefs.GetBool("DuplicateLabels", False):
        obj.Label = label
        return
    prefs.SetBool("DuplicateLabels", True)
    try:
        obj.Label = label
    finally:
        prefs.SetBool("DuplicateLabels", False)


def positions(obj):
    """Positionsnummern des Objekts (bei Links die des Originals)."""
    t = getattr(obj, "LinkedObject", None) if obj.TypeId == "Assembly::AssemblyLink" else None
    t = t or obj.getLinkedObject(True) or obj
    return [getattr(t, p) for p in _POSITIONS if p in t.PropertiesList and getattr(t, p)]


def _split(obj):
    """(Bezeichnung, angefuegte Nummer). Nur die eigene Nummer zaehlt: ein '[S355]' oder
    '[2]' des Nutzers gehoert zum Namen. Statt eines Objekts geht auch ein Text."""
    label = obj if isinstance(obj, str) else obj.Label
    m = _OLD_SUFFIX.search(label)
    if m:
        return label[:m.start()], m.group(0)
    for pos in () if isinstance(obj, str) else positions(obj):
        end = " [{}]".format(pos)
        if label.endswith(end):
            return label[:-len(end)], end
    return label, ""


def strip(obj):
    """Bezeichnung ohne Positionsnummer."""
    return _split(obj)[0]


def suffix(obj):
    """Angefuegte Positionsnummer (' [5]') oder ''."""
    return _split(obj)[1]


def withPos(name, pos):
    """Bezeichnung (ohne Nummer) mit Positionsnummer."""
    return "{} [{}]".format(name, pos)


def updateOld(doc):
    """Bezeichnungen im frueheren Format '[Pos 5]' auf '[5]' umstellen."""
    for o in doc.Objects:
        m = _OLD_SUFFIX.search(o.Label)
        if m and m.group(0).strip()[5:-1] in positions(o):
            setName(o, withPos(o.Label[:m.start()], m.group(0).strip()[5:-1]))
