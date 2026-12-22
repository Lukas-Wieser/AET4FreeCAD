# SPDX-License-Identifier: MIT
"""Einhaengen der Befehle in FreeCAD (wird von InitGui.py aufgerufen)."""

import FreeCADGui as Gui


class AssemblyToolsManipulator:
    # "insert" + "toolItem"/"menuItem" fuegt VOR dem genannten Befehl ein und
    # wirkt nur dort, wo dieser Befehl existiert (also nur im Assembly-Arbeitsbereich).
    # ("append" verlangt dagegen einen Werkzeugleistennamen unter "toolBar".)
    def modifyToolBars(self):
        return [
            {"insert": "DofJoint_Create", "toolItem": "Assembly_CreateJointRackPinion"},
            {"insert": "DofJoint_ShowDof", "toolItem": "Assembly_CreateJointRackPinion"},
            {"insert": "DofJoint_PatternRect", "toolItem": "Assembly_SolveAssembly"},
            {"insert": "DofJoint_PatternRadial", "toolItem": "Assembly_SolveAssembly"},
            {"insert": "DofJoint_Mirror", "toolItem": "Assembly_SolveAssembly"},
            {"insert": "AET_NcNumber", "toolItem": "Assembly_SolveAssembly"},
            {"insert": "AET_NcExport", "toolItem": "Assembly_SolveAssembly"},
            {"insert": "AET_NcNumber", "toolItem": "SheetMetal_AddCornerRelief"},
            {"insert": "AET_NcExport", "toolItem": "SheetMetal_AddCornerRelief"},
        ]

    def modifyMenuBar(self):
        return [
            {"insert": "DofJoint_Create", "menuItem": "Assembly_CreateJointRackPinion"},
            {"insert": "DofJoint_ShowDof", "menuItem": "Assembly_CreateJointRackPinion"},
            {"insert": "DofJoint_PatternRect", "menuItem": "Assembly_SolveAssembly"},
            {"insert": "DofJoint_PatternRadial", "menuItem": "Assembly_SolveAssembly"},
            {"insert": "DofJoint_Mirror", "menuItem": "Assembly_SolveAssembly"},
            {"insert": "AET_Garnitur", "menuItem": "Assembly_SolveAssembly"},
            {"insert": "AET_NcNumber", "menuItem": "Std_Export"},
            {"insert": "AET_NcExport", "menuItem": "Std_Export"},
        ]


_manipulator = None


def registerManipulator():
    global _manipulator
    if _manipulator is None:
        _manipulator = AssemblyToolsManipulator()
        Gui.addWorkbenchManipulator(_manipulator)


def registerTaskDialog():
    import DofGui

    DofGui.registerTaskDialog()
