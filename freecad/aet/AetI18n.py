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

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # Add-on-Ordner (enthaelt freecad/aet)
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


# ---------------------------------------------------------------------------
# Auswahlwerte (App::PropertyEnumeration)
#
# Im Dokument steht die Liste in der Sprache, in der es zuletzt gespeichert
# wurde. Der Code arbeitet mit den deutschen Schluesseln, zugeordnet wird ueber
# die Position in der Liste. So bleiben Dateien in jeder Sprache lesbar.
# ---------------------------------------------------------------------------


def localizeEnum(obj, prop, keys):
    """Auswahlliste in der Oberflaechensprache setzen, der gewaehlte Eintrag bleibt."""
    texts = [tr(k) for k in keys]
    if obj.getEnumerationsOfProperty(prop) != texts:
        key = enumKey(obj, prop, keys)
        setattr(obj, prop, texts)
        setattr(obj, prop, tr(key))


def enumKey(obj, prop, keys):
    """Gewaehlter Eintrag als deutscher Schluessel."""
    names = obj.getEnumerationsOfProperty(prop) or []
    value = getattr(obj, prop)
    i = names.index(value) if value in names else 0
    return keys[i] if i < len(keys) else keys[0]


def setEnumKey(obj, prop, keys, key):
    """Eintrag ueber den deutschen Schluessel waehlen."""
    setattr(obj, prop, obj.getEnumerationsOfProperty(prop)[keys.index(key)])


_values = {}  # Uebersetzung -> Schluessel, je Schluesselliste


def keyOf(text, keys):
    """Deutscher Schluessel zu einem Wert in beliebiger Sprache, sonst None."""
    keys = tuple(keys)
    if keys not in _values:
        res = {}
        for fn in sorted(os.listdir(I18N)):
            if fn.endswith(".json"):
                t = _load(fn[:-5]) or {}
                for k in keys:
                    res.setdefault(t.get(k, k), k)
        res.update((k, k) for k in keys)
        _values[keys] = res
    return _values[keys].get(text)
