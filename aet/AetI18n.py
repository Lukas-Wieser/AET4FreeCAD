# SPDX-License-Identifier: MIT
"""Uebersetzung der Oberflaeche.

Die Texte im Code sind deutsch und dienen als Schluessel. ``i18n/<code>.json``
ordnet ihnen die Uebersetzung zu (z. B. ``en.json``). Die Sprache folgt der
FreeCAD-Einstellung *Bearbeiten > Einstellungen > Allgemein > Sprache*; ohne
eigene Datei fuer diese Sprache wird Englisch genommen. Fehlt ein Text in der
Datei, erscheint der deutsche.

Zum Testen laesst sich die Sprache mit der Umgebungsvariablen ``AET_LANG``
(z. B. ``en`` oder ``de``) erzwingen.
"""

import json
import os

import FreeCAD as App

HERE = os.path.dirname(os.path.abspath(__file__))  # .../aet
ROOT = os.path.dirname(HERE)  # Add-on-Ordner
I18N = os.path.join(ROOT, "i18n")
SOURCE = "de"
FALLBACK = "en"

# FreeCAD speichert den englischen Namen der Sprache
_NAMES = {
    "german": "de", "deutsch": "de",
    "english": "en", "english (united kingdom)": "en", "english (united states)": "en",
    "french": "fr", "italian": "it", "spanish": "es", "spanish (spain)": "es",
    "portuguese": "pt", "portuguese (brazilian)": "pt", "portuguese (portugal)": "pt",
    "dutch": "nl", "polish": "pl", "czech": "cs", "russian": "ru", "swedish": "sv",
    "norwegian": "no", "danish": "da", "finnish": "fi", "hungarian": "hu",
    "turkish": "tr", "japanese": "ja", "korean": "ko", "chinese simplified": "zh",
    "chinese traditional": "zh", "ukrainian": "uk", "slovak": "sk", "slovenian": "sl",
    "croatian": "hr", "romanian": "ro", "greek": "el", "catalan": "ca",
}

_lang = None
_table = None


def _systemLanguage():
    try:
        from PySide import QtCore

        return QtCore.QLocale.system().name()[:2].lower()
    except Exception:
        return FALLBACK


def language():
    """Kuerzel der Oberflaechensprache, z. B. "de" oder "en"."""
    global _lang
    if _lang is None:
        code = os.environ.get("AET_LANG", "").strip().lower()
        if not code:
            name = App.ParamGet("User parameter:BaseApp/Preferences/General").GetString("Language", "")
            code = _NAMES.get(name.strip().lower(), "") if name else _systemLanguage()
            if not code and name:
                code = name[:2].lower()
        _lang = code or FALLBACK
    return _lang


def _load(code):
    path = os.path.join(I18N, code + ".json")
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        App.Console.PrintWarning("Advanced Engineering Tools: {} nicht lesbar: {}\n".format(path, e))
        return {}


def table():
    global _table
    if _table is None:
        code = language()
        if code == SOURCE:
            _table = {}
        else:
            _table = _load(code)
            if _table is None:
                _table = _load(FALLBACK) or {}
    return _table


def tr(text):
    """Text in der Oberflaechensprache (deutscher Text als Schluessel)."""
    if not text:
        return text
    return table().get(text, text)


def trf(text, *args, **kwargs):
    """Wie tr(), danach str.format."""
    return tr(text).format(*args, **kwargs)
