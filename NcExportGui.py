# SPDX-License-Identifier: MIT
"""Befehl DSTV-NC-Export: ausgewaehlte ebene Bleche als .nc1 speichern."""

import os

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets

import NcExport as N
from AetI18n import tr, trf
from DofGui import icon

CMD = "AET_NcExport"
PARAMS = "User parameter:BaseApp/Preferences/Mod/AET4FreeCAD"


def _selection():
    return [o for o in Gui.Selection.getSelection() if getattr(o, "Shape", None) is not None and not o.Shape.isNull()]


def _startDir(obj):
    last = App.ParamGet(PARAMS).GetString("NcExportDir", "")
    if last and os.path.isdir(last):
        return last
    fn = obj.Document.FileName
    if fn and os.path.isdir(os.path.dirname(fn)):
        return os.path.dirname(fn)
    return os.path.expanduser("~")


def _remember(folder):
    App.ParamGet(PARAMS).SetString("NcExportDir", folder)


def _log(msg):
    App.Console.PrintMessage("DSTV: {}\n".format(msg))


def _targets(groups):
    """[(obj, Anzahl, Pfad)] nach Dateidialog(en); None bei Abbruch."""
    mw = Gui.getMainWindow()
    first = groups[0][0]
    if len(groups) == 1:
        _order, pos = N.identifiers(first)
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            mw, tr("DSTV-NC-Datei speichern"), os.path.join(_startDir(first), pos + ".nc1"),
            tr("DSTV-NC-Dateien (*.nc1 *.nc);;Alle Dateien (*)"),
        )
        if not path:
            return None
        if os.path.splitext(path)[1].lower() not in (".nc1", ".nc"):
            path += ".nc1"
        _remember(os.path.dirname(path))
        return [(first, groups[0][1], path)]
    folder = QtWidgets.QFileDialog.getExistingDirectory(mw, tr("Ordner für die DSTV-NC-Dateien"), _startDir(first))
    if not folder:
        return None
    _remember(folder)
    out, used = [], set()
    for obj, qty in groups:
        _order, pos = N.identifiers(obj)
        name, i = pos, 2
        while name.lower() in used:
            name, i = "{}_{}".format(pos, i), i + 1
        used.add(name.lower())
        out.append((obj, qty, os.path.join(folder, name + ".nc1")))
    existing = [p for _o, _q, p in out if os.path.exists(p)]
    if existing:
        btn = QtWidgets.QMessageBox.StandardButton
        ans = QtWidgets.QMessageBox.question(
            mw, tr("DSTV-NC-Export"),
            trf("{} Datei(en) gibt es schon, z. B. {}. Überschreiben?", len(existing), os.path.basename(existing[0])),
            btn.Yes | btn.No,
        )
        if ans != btn.Yes:
            return None
    return out


def export(objs):
    """Bleche exportieren; gleiche Bauteile (Links auf dasselbe Original) werden zu
    einer Datei mit Stückzahl zusammengefasst."""
    groups = N.groupSelection(objs)
    if not groups:
        return
    targets = _targets(groups)
    if not targets:
        return
    written, problems = [], []
    for obj, qty, path in targets:
        try:
            data, g = N.writeNc1(obj, path, qty, log=_log)
        except N.NcError as e:
            problems.append("{}: {}".format(obj.Label, e))
            continue
        except Exception as e:
            problems.append("{}: {}".format(obj.Label, e))
            App.Console.PrintError("DSTV {}: {}\n".format(obj.Label, e))
            continue
        written.append(path)
        _log(trf("{} geschrieben ({}, {} Stk., {:.1f} x {:.1f} x {:.1f}, {} Innenkontur(en), {} Bohrung(en))",
                 path, g, qty, data["length"], data["width"], data["thickness"], len(data["ik"]), len(data["holes"])))
        if data["blind"]:
            problems.append(trf("{}: {} Sackloch/Sacklöcher nicht ausgegeben (DSTV-Bohrungen gehen durch)",
                                obj.Label, len(data["blind"])))
    mw = Gui.getMainWindow()
    text = trf("{} Datei(en) geschrieben.", len(written))
    if written:
        text += "\n" + os.path.dirname(written[0])
    if problems:
        text += "\n\n" + "\n".join(problems)
        for p in problems:
            App.Console.PrintWarning("DSTV: {}\n".format(p))
        QtWidgets.QMessageBox.warning(mw, tr("DSTV-NC-Export"), text)
    else:
        QtWidgets.QMessageBox.information(mw, tr("DSTV-NC-Export"), text)


class CommandNcExport:
    def GetResources(self):
        return {
            "Pixmap": icon("NcExport.svg"),
            "MenuText": tr("DSTV-NC-Export"),
            "ToolTip": tr("Ausgewählte ebene Bleche als DSTV-NC-Datei (.nc1) speichern: Außen- und "
                          "Innenkonturen, Bohrungen, Werkstoff und Stückzahl."),
        }

    def IsActive(self):
        return App.ActiveDocument is not None and bool(Gui.Selection.getSelection())

    def Activated(self):
        objs = _selection()
        if not objs:
            QtWidgets.QMessageBox.warning(Gui.getMainWindow(), tr("DSTV-NC-Export"),
                                          tr("Bitte ein oder mehrere Bleche auswählen."))
            return
        export(objs)


def register():
    if CMD not in Gui.listCommands():
        Gui.addCommand(CMD, CommandNcExport())
