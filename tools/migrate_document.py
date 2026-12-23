# SPDX-License-Identifier: MIT
"""Dateien aus Advanced Engineering Tools bis 0.8.2 auf die neuen Modulnamen umstellen.

FreeCAD speichert zu jeder DoF-Bindung, Anordnung und Garnitur das Python-Modul, aus
dem sie stammt. Bis 0.8.2 hiessen die Module z. B. ``DofCore``, seither
``freecad.aet.DofCore``. Das Skript ersetzt nur diese Namen, alles andere in der Datei
bleibt unveraendert. Das Original bleibt als ``<Name>_vor_Umstellung.FCStd`` erhalten.

Die Datei darf dabei nicht in FreeCAD offen sein. Aufruf mit beliebigem Python 3, z. B.
dem von FreeCAD:

    "C:\\Program Files\\FreeCAD 26.3\\bin\\python.exe" migrate_document.py Modell.FCStd

Ohne Dateiangabe (z. B. als Makro in FreeCAD ausgefuehrt) erscheint ein Dateidialog.
"""

import os
import re
import shutil
import sys
import zipfile

PACKAGE = "freecad.aet."
MODULES = ("DofCore", "DofGui", "DofPattern", "DofPatternGui", "FstGarnitur", "FstGarniturGui", "FstHole", "FstSimple")
_PROXY = re.compile(r'(<Python\b[^>]*?\smodule=")({})(")'.format("|".join(MODULES)).encode())


def migrate(path):
    """Datei umstellen. Ergebnis: (Anzahl ersetzter Namen, Pfad der Sicherung oder None)."""
    path = os.path.abspath(path)
    base, ext = os.path.splitext(path)
    tmp = base + "_umstellung.tmp"
    count = 0
    try:
        with zipfile.ZipFile(path) as src, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as dst:
            for info in src.infolist():  # Reihenfolge beibehalten, FreeCAD liest der Reihe nach
                data = src.read(info)
                if info.filename in ("Document.xml", "GuiDocument.xml"):
                    data, n = _PROXY.subn(rb"\g<1>" + PACKAGE.encode() + rb"\g<2>\g<3>", data)
                    count += n
                dst.writestr(info, data)
        if not count:
            return 0, None
        backup = base + "_vor_Umstellung" + ext
        i = 1
        while os.path.exists(backup):
            i += 1
            backup = "{}_vor_Umstellung_{}{}".format(base, i, ext)
        shutil.copy2(path, backup)
        os.replace(tmp, path)
        return count, backup
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _dialog():
    from PySide import QtWidgets

    files, _filter = QtWidgets.QFileDialog.getOpenFileNames(None, "Dateien umstellen", "", "FreeCAD (*.FCStd)")
    return files


def main(files):
    texts = []
    for f in files:
        try:
            n, backup = migrate(f)
            texts.append("{}: {}".format(f, "{} Einträge umgestellt, Original: {}".format(n, backup) if n
                                         else "nichts umzustellen"))
        except Exception as e:
            texts.append("{}: FEHLER {}".format(f, e))
    return texts


if __name__ == "__main__":
    if "FreeCADGui" in sys.modules:
        from PySide import QtWidgets

        _texts = main(_dialog())
        if _texts:
            QtWidgets.QMessageBox.information(None, "Advanced Engineering Tools", "\n\n".join(_texts))
    elif len(sys.argv) > 1:
        print("\n".join(main(sys.argv[1:])))
    else:
        print(__doc__)
