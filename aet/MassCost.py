# SPDX-License-Identifier: MIT
"""Rubrik "Cost" im Dialog Std_MassProperties (Masseeigenschaften).

Der Dialog ist in C++ geschrieben und bietet keine Erweiterungsschnittstelle.
Dieses Modul erkennt, wann er geoeffnet wird, und haengt unter "Physical
Properties" eine eigene Rubrik ein. Die Kosten werden je Bauteil berechnet:

    Kosten = Masse [kg] x SpecificPrice [Waehrung/kg]

SpecificPrice kommt aus dem Material-Modell "Costs" des Materials am Bauteil
(ShapeMaterial). Die Masse wird hier selbst berechnet (Volumen x Dichte des
Materials), mit derselben Auswahl-Logik wie der Dialog: Links werden
aufgeloest, ein PartDesign-Body zaehlt mit seinem Tip, Gruppen wie App::Part
oder Assembly werden durchlaufen, ausgeblendete Objekte zaehlen nicht.

Die Waehrung ist frei einstellbar (FreeCAD kennt keine Waehrungseinheit):
Parameter "Currency" unter
User parameter:BaseApp/Preferences/Mod/AET4FreeCAD (Standard "€"; der alte
Pfad .../Mod/FreeCAD-Assembly-Tools wird weiterhin gelesen).
"""

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui

try:
    from PySide import QtWidgets
except ImportError:  # sehr alte PySide-Varianten
    QtWidgets = QtGui

COSTS_MODEL_UUID = "881df808-8726-4c2e-be38-688bb6cce466"
PARAM_PATH = "User parameter:BaseApp/Preferences/Mod/AET4FreeCAD"
OLD_PARAM_PATH = "User parameter:BaseApp/Preferences/Mod/FreeCAD-Assembly-Tools"
BOX_NAME = "AssemblyToolsCostBox"

_watcher = None


def _tr(text):
    from AetI18n import tr

    return tr(text)


def currency():
    value = App.ParamGet(PARAM_PATH).GetString("Currency", "")
    if not value:
        value = App.ParamGet(OLD_PARAM_PATH).GetString("Currency", "")
    return value or "€"


# --------------------------------------------------------------------------
# Berechnung (ohne GUI, auch in Tests nutzbar)
# --------------------------------------------------------------------------

def _material_of(obj, owner=None):
    """ShapeMaterial des Objekts, sonst des Besitzers (z. B. Body des Tips)."""
    for o in (obj, owner):
        if o is None:
            continue
        mat = getattr(o, "ShapeMaterial", None)
        if mat is not None:
            return mat
    return None


def _physical(mat, name):
    try:
        if mat is not None and mat.hasPhysicalProperty(name):
            return mat.getPhysicalValue(name)
    except Exception:
        pass
    return None


def specific_price(mat):
    """SpecificPrice des Materials als float oder None, wenn nicht gesetzt."""
    value = _physical(mat, "SpecificPrice")
    if value is None or value == "":
        return None
    try:
        if isinstance(value, str):
            value = value.replace(",", ".").strip()
        return float(value)
    except (TypeError, ValueError):
        return None


def density_kg_mm3(mat):
    value = _physical(mat, "Density")
    if value is None:
        return None
    try:
        return App.Units.Quantity(value).getValueAs("kg/mm^3").Value
    except Exception:
        try:
            return float(value)
        except (TypeError, ValueError):
            return None


def _solid_volume(obj):
    shape = getattr(obj, "Shape", None)
    if shape is None or shape.isNull():
        return 0.0
    if shape.ShapeType not in ("Solid", "CompSolid", "Compound", "Shell", "Face"):
        return 0.0
    try:
        return abs(shape.Volume)
    except Exception:
        return 0.0


def _is_visible(obj):
    try:
        return bool(obj.Visibility)
    except Exception:
        return True


def _nested_in_subgroups(group):
    """Namen der Objekte, die in einer Untergruppe von group liegen.

    Assembly.Group listet ab FreeCAD 26 auch den Inhalt einfacher Gruppen
    (App::DocumentObjectGroup) mit auf; ohne diesen Filter wuerden diese
    Teile doppelt gezaehlt.
    """
    nested = set()
    stack = [o for o in group if o is not None and o.isDerivedFrom("App::DocumentObjectGroup")]
    while stack:
        g = stack.pop()
        for o in getattr(g, "Group", None) or []:
            if o is None or o.Name in nested:
                continue
            nested.add(o.Name)
            if o.isDerivedFrom("App::DocumentObjectGroup"):
                stack.append(o)
    return nested


def collect_parts(entries):
    """Liefert die zu bewertenden Teile.

    entries: Liste von (Objekt, Schluessel). Der Schluessel unterscheidet
    mehrere Instanzen desselben Objekts (z. B. mehrere Links darauf).
    Ergebnis: Liste von dicts mit name, obj, material_owner.
    """
    parts = []
    seen = set()

    def visit(obj, key, depth=0):
        if obj is None or depth > 50 or not _is_visible(obj):
            return
        resolved = obj.getLinkedObject(True) if hasattr(obj, "getLinkedObject") else obj
        if resolved is None:
            return
        label = obj.Label

        # Gespiegelter Koerper (AET Spiegeln): Material des Originals
        mirror = getattr(resolved, "AetMirror", None) if resolved.TypeId == "Part::Feature" else resolved
        source = getattr(mirror, "Source", None)
        if type(getattr(mirror, "Proxy", None)).__name__ == "MirrorShape" and source is not None:
            if source.TypeId == "PartDesign::Body" and getattr(source, "Tip", None) is not None:
                _add(resolved, source, label, key, source.Tip)
            else:
                _add(resolved, None, label, key, source)
            return

        if resolved.TypeId == "PartDesign::Body":
            tip = getattr(resolved, "Tip", None)
            if tip is not None:
                _add(tip, resolved, label, key)
            return

        # Container (App::Part, Assembly, Gruppen): Kinder bewerten.
        group = getattr(resolved, "Group", None)
        if isinstance(group, list) and not resolved.isDerivedFrom("Part::Feature"):
            nested = _nested_in_subgroups(group)
            for child in group:
                if child.Name in nested:
                    continue  # kommt ueber seine Untergruppe
                visit(child, key + "/" + child.Name, depth + 1)
            return

        _add(resolved, None, label, key)

    def _add(obj, owner, label, key, matobj=None):
        if key in seen:
            return
        if _solid_volume(obj) <= 0.0:
            return
        seen.add(key)
        parts.append({"name": label, "obj": obj, "owner": owner, "matobj": matobj})

    for obj, key in entries:
        visit(obj, key)
    return parts


def evaluate(parts):
    """Berechnet Masse und Kosten je Teil und gesamt."""
    rows = []
    total_mass = 0.0
    total_cost = 0.0
    priced_mass = 0.0
    missing = 0
    for part in parts:
        mat = _material_of(part.get("matobj") or part["obj"], part["owner"])
        rho = density_kg_mm3(mat)
        volume = _solid_volume(part["obj"])
        mass = volume * rho if rho else 0.0
        price = specific_price(mat)
        cost = mass * price if price is not None else None
        rows.append({
            "name": part["name"],
            "material": mat.Name if mat is not None else "",
            "mass": mass,
            "price": price,
            "cost": cost,
        })
        total_mass += mass
        if cost is None:
            missing += 1
        else:
            total_cost += cost
            priced_mass += mass
    return {
        "rows": rows,
        "mass": total_mass,
        "cost": total_cost,
        "price": (total_cost / priced_mass) if priced_mass > 0 else None,
        "missing": missing,
    }


def selection_entries():
    """Aktuelle Auswahl als (Objekt, Schluessel), Unterelemente auf Objekte gehoben."""
    entries = []
    for sel in Gui.Selection.getSelectionEx("", 0):
        root = sel.Object
        subs = sel.SubElementNames or ("",)
        for sub in subs:
            # Unterelement (Face1, Edge2 ...) abschneiden: der Dialog nimmt das ganze Objekt.
            path = sub[: sub.rfind(".") + 1] if "." in sub else ""
            obj = root
            if path:
                try:
                    chain = root.getSubObjectList(path)
                    if chain:
                        obj = chain[-1]
                    if not all(_is_visible(o) for o in chain[1:]):
                        continue
                except Exception:
                    pass
            entries.append((obj, "{}|{}|{}".format(root.Document.Name, root.Name, path)))
    return entries


# --------------------------------------------------------------------------
# GUI: Rubrik in den Dialog einhaengen
# --------------------------------------------------------------------------

def _fmt_money(value):
    if value is None:
        return ""
    loc = QtCore.QLocale()
    return "{} {}".format(loc.toString(float(value), "f", 2), currency())


def _fmt_price(value):
    if value is None:
        return ""
    loc = QtCore.QLocale()
    return "{} {}/kg".format(loc.toString(float(value), "f", 2), currency())


def _fmt_mass(value):
    loc = QtCore.QLocale()
    return "{} kg".format(loc.toString(float(value), "f", 3))


def _themed_stylesheet():
    """Regeln des aktiven Themes fuer QSint--ActionGroup auf diese Box umschreiben.

    Die Abschnitte des Dialogs sind C++-TaskBoxen (QSint::ActionGroup), die sich
    aus Python nicht anlegen lassen. Mit den umgeschriebenen Regeln sehen Kopf-
    und Inhaltsbereich trotzdem genauso aus wie die anderen Abschnitte.
    """
    import re

    app_ss = QtWidgets.QApplication.instance().styleSheet() or ""
    app_ss = re.sub(r"/\*.*?\*/", "", app_ss, flags=re.S)
    rules = []
    for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", app_ss):
        selectors = [s.strip() for s in match.group(1).split(",")]
        selectors = [s.replace("QSint--ActionGroup", "#" + BOX_NAME)
                     for s in selectors if s.startswith("QSint--ActionGroup")]
        if selectors:
            rules.append("{} {{{}}}".format(", ".join(selectors), match.group(2)))
    return "\n".join(rules)


def _guarded(widget, method):
    """Slot als einfache Funktion statt gebundener Methode.

    Signale des Masse-Dialogs koennen noch kommen, wenn die Rubrik schon
    abgebaut ist; PySide meldet dann "Slot 'CostBox::' not found". So wird
    der Aufruf in diesem Fall still uebergangen.
    """
    import weakref

    ref = weakref.ref(widget)

    def call(*args):
        w = ref()
        if w is None or not _is_alive(w):
            return
        try:
            getattr(w, method)()
        except RuntimeError:
            pass  # C++-Objekt waehrend des Aufrufs geloescht

    return call


class CostBox(QtWidgets.QWidget):
    def __init__(self, panel_root, template_box=None, parent=None):
        super().__init__(parent)
        self.setObjectName(BOX_NAME)
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self._panel_root = panel_root

        # Kopfzeile wie bei den anderen Abschnitten: Symbol + Titel + Pfeil zum Einklappen
        header = QtWidgets.QFrame()
        header.setProperty("class", "header")
        hl = QtWidgets.QHBoxLayout(header)
        hl.setContentsMargins(4, 2, 8, 2)
        self.title = QtWidgets.QToolButton()
        self.title.setProperty("class", "header")
        self.title.setText(_tr("Cost"))
        self.title.setToolButtonStyle(QtCore.Qt.ToolButtonTextBesideIcon)
        self.title.setAutoRaise(True)
        self.title.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Preferred)
        font = self.title.font()
        font.setBold(True)
        self.title.setFont(font)
        if template_box is not None:
            for button in template_box.findChildren(QtWidgets.QToolButton):
                if button.property("class") == "header" and not button.icon().isNull():
                    self.title.setIconSize(button.iconSize())
                    break
        import os
        self.title.setIcon(QtGui.QIcon(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons", "Cost.svg")))
        self.fold = QtWidgets.QLabel()
        self.fold.setProperty("fold", True)
        self.fold.setFixedSize(16, 16)
        self.fold.setCursor(QtCore.Qt.PointingHandCursor)
        hl.addWidget(self.title)
        hl.addWidget(self.fold)
        self.title.clicked.connect(_guarded(self, "toggle"))
        self.fold.mousePressEvent = lambda event, t=_guarded(self, "toggle"): t()

        self.content = QtWidgets.QFrame()
        self.content.setProperty("class", "content")
        self.content.setProperty("header", "true")

        form = QtWidgets.QFormLayout()
        form.setHorizontalSpacing(6)
        form.setVerticalSpacing(6)
        self.costEdit = self._line_edit()
        self.priceEdit = self._line_edit()
        form.addRow(_tr("Kosten"), self.costEdit)
        form.addRow(_tr("Preis pro kg"), self.priceEdit)

        self.note = QtWidgets.QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color: #e67e22;")
        self.note.hide()

        self.table = QtWidgets.QTreeWidget()
        self.table.setRootIsDecorated(False)
        self.table.setAlternatingRowColors(True)
        self.table.setHeaderLabels([_tr("Teil"), _tr("Material"), _tr("Masse"),
                                    _tr("Preis"), _tr("Kosten")])
        self.table.header().setStretchLastSection(False)
        self.table.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
        self.table.hide()

        cl = QtWidgets.QVBoxLayout(self.content)
        cl.setContentsMargins(14, 14, 14, 14)
        cl.setSpacing(6)
        cl.addLayout(form)
        cl.addWidget(self.note)
        cl.addWidget(self.table)

        self.separator = QtWidgets.QFrame()
        self.separator.setFixedHeight(1)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(header)
        layout.addWidget(self.separator)
        layout.addWidget(self.content)

        header.setObjectName(BOX_NAME + "Header")
        self.content.setObjectName(BOX_NAME + "Content")
        self.separator.setObjectName(BOX_NAME + "Separator")
        self._fold_open = self._fold_closed = None
        self.setStyleSheet(_themed_stylesheet() + "\n" + self._template_look(template_box))

        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(60)
        self._timer.timeout.connect(_guarded(self, "refresh"))

        # Der Dialog schreibt Masse/Volumen neu, sobald sich die Auswahl aendert.
        for name in ("massEdit", "volumeEdit", "densityEdit"):
            edit = panel_root.findChild(QtWidgets.QLineEdit, name)
            if edit is not None:
                edit.textChanged.connect(_guarded(self, "schedule"))
        self.schedule()

    def _template_look(self, box):
        """Flaechen, Trennlinie und Pfeil wie die anderen Abschnitte.

        Die TaskBoxen zeichnen Kopf und Inhalt selbst (gefuellte Flaeche,
        Trennlinie in Panel-Farbe), ohne Stylesheet. Die Farben werden daher
        von einem gerenderten Nachbarabschnitt abgelesen.
        """
        if box is None:
            return ""
        try:
            img = box.grab().toImage()
            header = None
            for w in box.findChildren(QtWidgets.QWidget):
                name = w.metaObject().className()
                if name == "QSint::TaskHeader" and header is None:
                    header = w
            h = header.height() if header is not None else 26
            ratio = img.devicePixelRatio() or 1.0
            x = int(img.width() / 2)

            def color(y):
                return img.pixelColor(x, min(img.height() - 1, int(y * ratio))).name()

            head, sep, body = color(2), color(h), color(h + 3)
            if header is not None:
                for lab in header.findChildren(QtWidgets.QLabel):
                    pm = lab.pixmap()
                    if lab.metaObject().className() == "QLabel" and pm is not None and not pm.isNull():
                        self._fold_open = pm
                        self._fold_closed = QtGui.QPixmap.fromImage(pm.toImage().mirrored(False, True))
                        self.fold.setPixmap(pm)
                        break
        except Exception:
            return ""
        return ("#{n}Header {{ background-color: {h}; }}\n"
                "#{n}Separator {{ background-color: {s}; }}\n"
                "#{n}Content {{ background-color: {b}; }}").format(n=BOX_NAME, h=head, s=sep, b=body)

    def toggle(self):
        visible = not self.content.isVisible()
        self.content.setVisible(visible)
        self.separator.setVisible(visible)
        pm = self._fold_open if visible else self._fold_closed
        if pm is not None:
            self.fold.setPixmap(pm)
        self.fold.setProperty("fold", visible)
        self.fold.style().unpolish(self.fold)
        self.fold.style().polish(self.fold)

    @staticmethod
    def _line_edit():
        edit = QtWidgets.QLineEdit()
        edit.setReadOnly(True)
        return edit

    def schedule(self, *args):
        self._timer.start()

    def clear(self):
        self.costEdit.clear()
        self.priceEdit.clear()
        self.note.hide()
        self.table.clear()
        self.table.hide()

    def refresh(self):
        try:
            mass_edit = self._panel_root.findChild(QtWidgets.QLineEdit, "massEdit")
            if mass_edit is not None and not mass_edit.text():
                self.clear()
                return
            result = evaluate(collect_parts(selection_entries()))
        except Exception as e:  # nie den Dialog stoeren
            App.Console.PrintWarning("Advanced Engineering Tools (Cost): {}\n".format(e))
            self.clear()
            return

        rows = result["rows"]
        if not rows:
            self.clear()
            return

        n_priced = len(rows) - result["missing"]
        self.costEdit.setText(_fmt_money(result["cost"]) if n_priced else "")
        suffix = _tr(" (Mittelwert)") if n_priced > 1 else ""
        self.priceEdit.setText(_fmt_price(result["price"]) + suffix if result["price"] is not None else "")
        self.costEdit.setCursorPosition(0)
        self.priceEdit.setCursorPosition(0)

        if result["missing"]:
            if len(rows) == 1:
                text = _tr("Kein Preis im Material. Im Material-Editor das Modell \"Costs\" hinzufügen und SpecificPrice (pro kg) eintragen.")
            else:
                text = _tr("{0} von {1} Teilen haben keinen Preis im Material und sind nicht enthalten.").format(
                    result["missing"], len(rows))
            self.note.setText(text)
            self.note.show()
        else:
            self.note.hide()

        self.table.clear()
        if len(rows) > 1:
            for r in rows:
                item = QtWidgets.QTreeWidgetItem([
                    r["name"], r["material"], _fmt_mass(r["mass"]),
                    _fmt_price(r["price"]) if r["price"] is not None else "–",
                    _fmt_money(r["cost"]) if r["cost"] is not None else "–",
                ])
                for col in (2, 3, 4):
                    item.setTextAlignment(col, QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
                self.table.addTopLevelItem(item)
            for col in range(1, 5):
                self.table.resizeColumnToContents(col)
            self.table.header().setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
            # Hoehe passend zu den Zeilen (hoechstens 10), damit kein Leerraum bleibt.
            row_h = self.table.sizeHintForRow(0) if rows else 18
            shown = min(len(rows), 10)
            self.table.setFixedHeight(self.table.header().height() + row_h * shown
                                      + 2 * self.table.frameWidth() + 2)
            self.table.show()
        else:
            self.table.hide()


def _inject():
    mw = Gui.getMainWindow()
    page = mw.findChild(QtWidgets.QWidget, "physicalPropertiesPage")
    if page is None:
        return
    # Hoch bis zur TaskBox "Physical Properties", dann in deren Panel einfuegen.
    box = page
    while box is not None and box.metaObject().className() != "Gui::TaskView::TaskBox":
        box = box.parentWidget()
    if box is None:
        return
    container = box.parentWidget()
    if container is None or container.findChild(QtWidgets.QWidget, BOX_NAME) is not None:
        return
    layout = container.layout()
    if layout is None:
        return
    index = layout.indexOf(box)
    cost = CostBox(container, box, container)
    layout.insertWidget(index + 1, cost)
    # Das Panel wird von anderen Aufgaben-Dialogen weiterverwendet: die Rubrik
    # muss mit dem Masse-Dialog verschwinden.
    # Erst nach dem Abbau des Dialogs aufraeumen, nie mitten im Loeschen
    # (sonst Zugriffsverletzung in Qt).
    page.destroyed.connect(lambda *args: QtCore.QTimer.singleShot(0, _remove_boxes))
    _state["active"] = True


_state = {"active": False}


def _is_alive(widget):
    try:
        import shiboken6 as shiboken
    except ImportError:
        try:
            import shiboken2 as shiboken
        except ImportError:
            return widget is not None
    return widget is not None and shiboken.isValid(widget)


def _remove_boxes():
    _state["active"] = False
    mw = Gui.getMainWindow()
    if mw.findChild(QtWidgets.QWidget, "physicalPropertiesPage") is not None:
        return  # Masse-Dialog (wieder) offen: Rubrik bleibt
    for widget in mw.findChildren(QtWidgets.QWidget, BOX_NAME):
        if _is_alive(widget):
            widget.hide()
            widget.deleteLater()


class _Watcher(QtCore.QObject):
    """Prueft bei offenem Aufgaben-Dialog, ob der Masse-Dialog da ist."""

    def __init__(self):
        super().__init__(Gui.getMainWindow())
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _tick(self):
        try:
            if _state["active"]:
                # Rueckfallebene, falls das destroyed-Signal nicht ankam
                mw = Gui.getMainWindow()
                if mw.findChild(QtWidgets.QWidget, "physicalPropertiesPage") is None:
                    _remove_boxes()
            if Gui.Control.activeDialog():
                _inject()
        except Exception as e:
            App.Console.PrintWarning("Advanced Engineering Tools (Cost): {}\n".format(e))


def install():
    global _watcher
    if _watcher is None:
        _watcher = _Watcher()
