# SPDX-License-Identifier: MIT
# FreeCAD-Assembly-Tools: haengt die Befehle in die Werkzeugleisten, das Menue und den
# Aufgaben-Dialog des Assembly-Arbeitsbereichs.
#
# Hinweis: FreeCAD fuehrt diese Datei mit getrennten globalen/lokalen
# Namensraeumen aus. Funktionen hier sehen daher keine Namen, die hier oben
# definiert werden. Alles Noetige steckt deshalb in importierten Modulen.

import FreeCAD

for _what, _fn in (
    ("Befehle", "registerCommands"),
    ("Werkzeugleiste", "registerManipulator"),
    ("Aufgaben-Dialog", "registerTaskDialog"),
):
    # Jeder Schritt einzeln: ein Fehler darf die anderen nicht verhindern.
    try:
        import DofSetup

        getattr(DofSetup, _fn)()
    except Exception as _e:
        FreeCAD.Console.PrintError("FreeCAD-Assembly-Tools ({}): {}\n".format(_what, _e))

# Rubrik "Cost" im Dialog Masseeigenschaften (Std_MassProperties), in allen Arbeitsbereichen.
try:
    import MassCost

    MassCost.install()
except Exception as _e:
    FreeCAD.Console.PrintError("FreeCAD-Assembly-Tools (Kosten): {}\n".format(_e))
