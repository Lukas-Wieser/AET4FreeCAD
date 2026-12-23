# SPDX-License-Identifier: MIT
"""Regeln der automatischen Zeichnungen: Einstellungen und Bezeichnungen.

Alle Einstellungen stehen in DEFAULTS und liegen einzeln unter
Mod/AET4FreeCAD/Drawings in den FreeCAD-Parametern. Muster wie "{pos}" fuellt fill()."""

import re

from .AetI18n import tr

PARAM = "User parameter:BaseApp/Preferences/Mod/AET4FreeCAD/Drawings"

SHEETS = {"A4": (297, 210), "A3": (420, 297), "A2": (594, 420), "A1": (841, 594), "A0": (1189, 841)}
SHEET_ORDER = ("A4", "A3", "A2", "A1", "A0")

DEFAULTS = {
    # Blatt
    "projection": 3,  # Projektionsmethode 1 oder 3 (ISO 5456-2)
    "sheet_min": "A4",
    "sheet_max": "A2",
    "scales": "2:1 1:1 1:2 1:5 1:10 1:15 1:20 1:25 1:50 1:100",
    "company": "",
    "project": "",
    "author": "",
    "tolerance": "",
    # Bemassung
    "dim_mode": "chain",  # chain = Kettenmasse, base = Bezugsmasse ab einer Ecke
    "dim_close": True,  # Kettenmasse bis zum Rand schliessen
    "dim_group": True,  # gleiche Abstaende zusammenfassen: 3x60 (180)
    "decimals": 1,
    "text_size": 3.5,
    "table_from": 16,  # Lochtabelle ab so vielen Loechern
    "hidden": False,
    "centerlines": True,
    "iso": True,
    # Kantteile
    "bend_flat": True,
    "bend_folded": True,
    "bend_side": "outer",  # Schenkelmasse aussen/innen
    "bend_angle": "bend",  # bend = Biegewinkel, open = Oeffnungswinkel
    # Bezeichnungen
    "number": "{pos}",
    "title": "{name}",
    "file": "{nr}",
    "label": "Pos. {pos} | {stk}x {bez} | {werkstoff}",
    "label_place": "top",  # top, bottom, off
    "plate": "BL {t}x{b}x{l}",
    "profile": "{profil}-{l}",
    "hole": "{n}x ⌀{d}",
    "slot": "{n}x ⌀{d}x{l}",
    "bend": "{richtung} {winkel}° R{r}",
    "balloon": "{pos}",
    "balloon_shape": "Circular",
    "balloon_place": "around",  # around, top (nur oben), side (nur rechts)
    # Schweissen
    "weld": True,
    "weld_factor": 0.7,  # a = Faktor * kleinste Blechdicke
    "weld_min": 3.0,
    "weld_step": 1.0,
    "weld_system": "A",  # ISO 2553 System A (Strichlinie) oder B
    "weld_tail": "",
    # Farben; Masse, Positionsnummern und Schweisssymbole folgen TechDraw > Farben
    "bend_color": "#000000",  # Biegelinien
    "bend_text_color": "#000000",  # Text an der Biegelinie
    "number_color": "#000000",  # Lochnummern
    "center_color": "#000000",  # Mittellinien
    "label_color": "#000000",  # Bezeichnung am Teil
    "caption_color": "#000000",  # Ansichtstitel
    "table_color": "#000000",  # Lochtabelle, Stueckliste
    "cloud_color": "#e01b24",  # Aenderungswolken
    # Ausgabe
    "clouds": True,  # Aenderungen beim erneuten Erzeugen mit einer Wolke markieren
    "pdf": True,
    "dxf": False,
}

COLOR = r"#[0-9a-fA-F]{6}"

# erlaubte Werte der Auswahlfelder
CHOICES = {
    "projection": (3, 1),
    "sheet_min": SHEET_ORDER,
    "sheet_max": SHEET_ORDER,
    "dim_mode": ("chain", "base"),
    "bend_side": ("outer", "inner"),
    "bend_angle": ("bend", "open"),
    "label_place": ("top", "bottom", "off"),
    "balloon_shape": ("Circular", "Hexagon", "Square", "None"),
    "balloon_place": ("around", "top", "side"),
    "weld_system": ("A", "B"),
}


def load():
    """Gespeicherte Einstellungen; Fehlendes und Ungueltiges faellt auf die Vorgabe zurueck."""
    import FreeCAD as App

    p, out = App.ParamGet(PARAM), {}
    for key, default in DEFAULTS.items():
        if isinstance(default, bool):
            v = p.GetBool(key, default)
        elif isinstance(default, int):
            v = p.GetInt(key, default)
        elif isinstance(default, float):
            v = p.GetFloat(key, default)
        else:
            v = p.GetString(key, default)
        valid = re.fullmatch(COLOR, v) if isColor(key) else key not in CHOICES or v in CHOICES[key]
        out[key] = v if valid else default
    return out


def isColor(key):
    return key.endswith("_color")


def rgb(text):
    """'#ff0000' -> (1.0, 0.0, 0.0)"""
    return tuple(int(text[i:i + 2], 16) / 255 for i in (1, 3, 5))


def save(values):
    import FreeCAD as App

    p = App.ParamGet(PARAM)
    for key, default in DEFAULTS.items():
        if key not in values:
            continue
        v = values[key]
        if isinstance(default, bool):
            p.SetBool(key, bool(v))
        elif isinstance(default, int):
            p.SetInt(key, int(v))
        elif isinstance(default, float):
            p.SetFloat(key, float(v))
        else:
            p.SetString(key, str(v))


def rules(values=None):
    """Vorgaben, ueberschrieben mit values (fuer Tests ohne gespeicherte Einstellungen)."""
    out = dict(DEFAULTS)
    out.update(values or {})
    return out


POINT = "."  # Dezimalzeichen; mit Oberflaeche das der Masse (DrwSheet.prepare)


def num(value, decimals=1):
    """Zahl ohne ueberfluessige Nullen: 12.50 -> '12.5', 100.0 -> '100'."""
    text = "{:.{}f}".format(float(value), decimals)
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text.replace(".", POINT)


def fill(pattern, **values):
    """Muster fuellen. Unbekannte Platzhalter bleiben stehen (Tippfehler werden so sichtbar).
    In Mustern mit '|' faellt ein Abschnitt weg, wenn einer seiner Platzhalter leer ist;
    ein vorangestelltes "1x " entfaellt bei Bohrungen (n)."""
    def one(part):
        empty = []

        def sub(m):
            key = m.group(1)
            if key not in values:
                return m.group(0)
            v = values[key]
            if v is None or v == "":
                empty.append(key)
                return ""
            return str(v)

        return re.sub(r"\{(\w+)\}", sub, part), bool(empty)

    if values.get("n") == 1:
        pattern = re.sub(r"\{n\}\s*[x×]\s*", "", pattern)
    if "|" not in pattern:
        return one(pattern)[0].strip()
    done = [one(p) for p in pattern.split("|")]
    return " – ".join(t.strip() for t, empty in done if not empty and t.strip())


def scales(text):
    """'1:1 1:2' -> [(1.0, '1:1'), (0.5, '1:2')], gross nach klein; Unlesbares faellt weg."""
    out = {}
    for a, b in re.findall(r"(\d+(?:[.,]\d+)?)\s*:\s*(\d+(?:[.,]\d+)?)", text or ""):
        x, y = float(a.replace(",", ".")), float(b.replace(",", "."))
        if x > 0 and y > 0:
            out[x / y] = "{}:{}".format(num(x, 2), num(y, 2))
    if not out:
        return scales(DEFAULTS["scales"])
    return sorted(out.items(), reverse=True)


def sheets(r):
    """Blattgroessen von der kleinsten bis zur groessten erlaubten."""
    a, b = SHEET_ORDER.index(r["sheet_min"]), SHEET_ORDER.index(r["sheet_max"])
    return SHEET_ORDER[min(a, b):max(a, b) + 1]


def bendText(r, angle, radius):
    """Beschriftung einer Biegung; angle: Oeffnungswinkel mit Vorzeichen (+ = nach oben)."""
    opening = abs(angle)
    shown = opening if r["bend_angle"] == "open" else 180.0 - opening
    return fill(r["bend"], richtung=tr("auf") if angle > 0 else tr("ab"),
                winkel=num(shown, 1), r=num(radius, 1))
