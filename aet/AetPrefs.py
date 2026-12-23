# SPDX-License-Identifier: MIT
"""Seite in Bearbeiten > Einstellungen > AET."""

import os

import FreeCAD as App
import FreeCADGui as Gui

import AetLabel
from AetI18n import tr


def apply(on):
    """Einstellung speichern und die Namen in den offenen Dokumenten anpassen."""
    if bool(on) == AetLabel.suffixes():
        return
    App.ParamGet(AetLabel.PARAM).SetBool(AetLabel.SUFFIXES, bool(on))
    import DofPattern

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
            "Aus: angeordnete und gespiegelte Teile heißen wie das Original.\n"
            "Ein: sie werden nummeriert (z. B. 'Lasche 002'), Spiegelformen bekommen '(gespiegelt)'."))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        layout.addStretch()

    def loadSettings(self):
        self.suffixes.setChecked(AetLabel.suffixes())

    def saveSettings(self):
        apply(self.suffixes.isChecked())


def register():
    # Symbol der Rubrik: FreeCAD sucht 'preferences-aet' im Symbolpfad
    Gui.addIconPath(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons"))
    Gui.addPreferencePage(PreferencePage, "AET")
