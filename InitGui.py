# SPDX-License-Identifier: MIT
# FreeCAD-Assembly-Tools: haengt die Befehle in die Werkzeugleisten, das Menue und den
# Aufgaben-Dialog des Assembly-Arbeitsbereichs.

import FreeCAD
import FreeCADGui as Gui


class DofJointManipulator:
    # "insert" + "toolItem"/"menuItem" fuegt VOR dem genannten Befehl ein und
    # wirkt nur dort, wo dieser Befehl existiert (also nur im Assembly-Arbeitsbereich).
    def modifyToolBars(self):
        return [
            {"insert": "DofJoint_Create", "toolItem": "Assembly_CreateJointRackPinion"},
            {"insert": "DofJoint_ShowDof", "toolItem": "Assembly_CreateJointRackPinion"},
            {"insert": "DofJoint_PatternRect", "toolItem": "Assembly_SolveAssembly"},
            {"insert": "DofJoint_PatternRadial", "toolItem": "Assembly_SolveAssembly"},
            {"insert": "DofJoint_Mirror", "toolItem": "Assembly_SolveAssembly"},
        ]

    def modifyMenuBar(self):
        return [
            {"insert": "DofJoint_Create", "menuItem": "Assembly_CreateJointRackPinion"},
            {"insert": "DofJoint_ShowDof", "menuItem": "Assembly_CreateJointRackPinion"},
            {"insert": "DofJoint_PatternRect", "menuItem": "Assembly_SolveAssembly"},
            {"insert": "DofJoint_PatternRadial", "menuItem": "Assembly_SolveAssembly"},
            {"insert": "DofJoint_Mirror", "menuItem": "Assembly_SolveAssembly"},
        ]


def _step(what, fn):
    # Jeder Schritt einzeln: ein Fehler darf die anderen nicht verhindern.
    try:
        fn()
    except Exception as e:
        FreeCAD.Console.PrintError("DOF-Bindung ({}): {}\n".format(what, e))


def _commands():
    import DofGui
    import DofPatternGui

    DofGui.register()
    DofPatternGui.register()


def _manipulator():
    Gui.DofJointManipulator = DofJointManipulator()
    Gui.addWorkbenchManipulator(Gui.DofJointManipulator)


def _taskDialog():
    import DofGui

    DofGui.registerTaskDialog()


_step("Befehle", _commands)
_step("Werkzeugleiste", _manipulator)
_step("Aufgaben-Dialog", _taskDialog)
