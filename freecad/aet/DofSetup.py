# SPDX-License-Identifier: MIT
"""Einhaengen der Befehle in FreeCAD (wird von init_gui.py aufgerufen)."""

import FreeCADGui as Gui


ASSEMBLY_TOOLBAR = "Assembly Joints"  # letzte Leiste des Assembly-Arbeitsbereichs
ASSEMBLY_TOOLS = [
    "AET_SelectWholeParts",
    "AET_DofJoint",
    "AET_ShowDof",
    "AET_PatternRect",
    "AET_PatternRadial",
    "AET_Mirror",
    "AET_NcNumber",
    "AET_NcExport",
    "AET_Drawings",
]


def _assemblyActive():
    try:
        return Gui.activeWorkbench().name() == "AssemblyWorkbench"
    except Exception:
        return False


class AssemblyToolsManipulator:
    # "insert" + "toolItem"/"menuItem" fuegt VOR dem genannten Befehl ein und
    # wirkt nur dort, wo dieser Befehl existiert (also nur im Assembly-Arbeitsbereich).
    # ("append" verlangt dagegen einen Werkzeugleistennamen unter "toolBar".)
    def modifyToolBars(self):
        bars = [
            {"insert": "AET_NcNumber", "toolItem": "SheetMetal_AddCornerRelief"},
            {"insert": "AET_NcExport", "toolItem": "SheetMetal_AddCornerRelief"},
            {"insert": "AET_Drawings", "toolItem": "SheetMetal_AddCornerRelief"},
        ]
        if _assemblyActive():
            # Alle Befehle des Add-ons ans Ende der Assembly-Werkzeugleisten, mit Trennstrich
            # zu den Standard-Symbolen.
            bars.append({"append": "Separator", "toolBar": ASSEMBLY_TOOLBAR})
            bars += [{"append": c, "toolBar": ASSEMBLY_TOOLBAR} for c in ASSEMBLY_TOOLS]
        return bars

    def modifyMenuBar(self):
        return [
            {"insert": "AET_DofJoint", "menuItem": "Assembly_CreateJointRackPinion"},
            {"insert": "AET_ShowDof", "menuItem": "Assembly_CreateJointRackPinion"},
            {"insert": "AET_PatternRect", "menuItem": "Assembly_SolveAssembly"},
            {"insert": "AET_PatternRadial", "menuItem": "Assembly_SolveAssembly"},
            {"insert": "AET_Mirror", "menuItem": "Assembly_SolveAssembly"},
            {"insert": "AET_Garnitur", "menuItem": "Assembly_SolveAssembly"},
            {"insert": "AET_SelectWholeParts", "menuItem": "Assembly_SolveAssembly"},
            {"insert": "AET_NcNumber", "menuItem": "Std_Export"},
            {"insert": "AET_NcExport", "menuItem": "Std_Export"},
            {"insert": "AET_Drawings", "menuItem": "Std_Export"},
        ]


_manipulator = None


def registerManipulator():
    global _manipulator
    if _manipulator is None:
        _manipulator = AssemblyToolsManipulator()
        Gui.addWorkbenchManipulator(_manipulator)


def registerTaskDialog():
    from . import DofGui

    DofGui.registerTaskDialog()
