# SPDX-License-Identifier: MIT
"""Bezeichnungen: Positionsnummer am Ende ('Befestigungsteil [Pos 5]') und die
Einstellung, ob Kopien Zusaetze bekommen ('Lasche 002', 'Lasche (gespiegelt)')."""

import re

import FreeCAD as App

PARAM = "User parameter:BaseApp/Preferences/Mod/AET4FreeCAD"
SUFFIXES = "NameSuffixes"  # Standard aus: Kopien heissen wie das Teil
_DOCUMENT = "User parameter:BaseApp/Preferences/Document"

_SUFFIX = re.compile(r"\s*\[Pos [^\]]*\]$")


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


def strip(label):
    """Bezeichnung ohne Positionsnummer."""
    return _SUFFIX.sub("", label or "")


def withPos(label, pos):
    """Bezeichnung mit (ersetzter) Positionsnummer."""
    return "{} [Pos {}]".format(strip(label), pos)


def suffix(label):
    m = _SUFFIX.search(label or "")
    return m.group(0) if m else ""
