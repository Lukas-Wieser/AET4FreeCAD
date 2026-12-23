# SPDX-License-Identifier: MIT
"""Seiten in Bearbeiten > Einstellungen > AET."""

import os

import FreeCAD as App
import FreeCADGui as Gui

from . import AetLabel
from .AetI18n import ROOT, tr


def apply(on):
    """Einstellung speichern und die Namen in den offenen Dokumenten anpassen."""
    if bool(on) == AetLabel.suffixes():
        return
    App.ParamGet(AetLabel.PARAM).SetBool(AetLabel.SUFFIXES, bool(on))
    from . import DofPattern

    for doc in list(App.listDocuments().values()):
        doc.openTransaction(tr("Namen der Kopien anpassen"))
        try:
            DofPattern.relabel(doc)
        except Exception as e:
            doc.abortTransaction()
            App.Console.PrintWarning("Advanced Engineering Tools: {}: {}\n".format(doc.Label, e))
        else:
            doc.commitTransaction()


class PreferencePage:
    def __init__(self, parent=None):
        from PySide import QtWidgets

        self.form = QtWidgets.QWidget(parent)
        self.form.setWindowTitle(tr("Allgemein"))
        layout = QtWidgets.QVBoxLayout(self.form)
        self.suffixes = QtWidgets.QCheckBox(tr("Zusätze an die Namen von Kopien anhängen"))
        layout.addWidget(self.suffixes)
        hint = QtWidgets.QLabel(tr(
            "Aus: Kopien, Spiegelungen und Anordnungen heißen wie das Original.\n"
            "Ein: z. B. 'Lasche 002', 'Spiegelung Lasche' oder 'Garnitur 4×M6x16 001'."))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch()

    def loadSettings(self):
        self.suffixes.setChecked(AetLabel.suffixes())

    def saveSettings(self):
        apply(self.suffixes.isChecked())


class DrawingsPage:
    """Regeln der Zeichnungen; dasselbe Formular wie im Befehl "Zeichnungen erzeugen"."""

    def __init__(self, parent=None):
        from . import DrwGui

        self.form = DrwGui.SettingsForm(parent)

    def loadSettings(self):
        from . import DrwRules

        self.form.setValues(DrwRules.load())

    def saveSettings(self):
        self.form.save()


def register():
    # Symbol der Rubrik: FreeCAD sucht 'preferences-aet' im Symbolpfad
    Gui.addIconPath(os.path.join(ROOT, "icons"))
    Gui.addPreferencePage(PreferencePage, "AET")
    Gui.addPreferencePage(DrawingsPage, "AET")
