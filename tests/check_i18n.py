# SPDX-License-Identifier: MIT
"""Uebersetzungen pruefen: alle Texte aus tr()/trf() gegen i18n/*.json.

Aufruf (beliebiges Python 3):

    python tests/check_i18n.py          # fehlende und ueberzaehlige Eintraege
    python tests/check_i18n.py --keys   # alle Schluessel als JSON ausgeben

Dynamische Aufrufe (tr(variable)) stehen in EXTRA.
"""

import ast
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGE = os.path.join(ROOT, "freecad", "aet")
# Werte, die per tr(variable) uebersetzt werden
EXTRA = ["fein", "mittel", "grob", "Bauteil", "Element", "Rechteck", "Radial", "Spiegeln"]


def keys():
    found = {}
    for fn in sorted(os.listdir(PACKAGE)):
        if not fn.endswith(".py") or fn == "AetI18n.py":
            continue
        tree = ast.parse(open(os.path.join(PACKAGE, fn), encoding="utf-8").read())
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in ("tr", "trf", "_tr")
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                found.setdefault(node.args[0].value, "{}:{}".format(fn, node.lineno))
    for k in EXTRA:
        found.setdefault(k, "EXTRA")
    return found


def main():
    k = keys()
    if "--keys" in sys.argv:
        json.dump(sorted(k), sys.stdout, ensure_ascii=False, indent=1)
        return 0
    bad = 0
    folder = os.path.join(ROOT, "i18n")
    for fn in sorted(os.listdir(folder)):
        if not fn.endswith(".json"):
            continue
        table = json.load(open(os.path.join(folder, fn), encoding="utf-8"))
        missing = [x for x in k if x not in table]
        extra = [x for x in table if x not in k]
        fmt = [x for x in k if x in table and x.count("{") != table[x].count("{")]
        print("{}: {} Texte, {} fehlen, {} ueberzaehlig, {} Platzhalter falsch".format(
            fn, len(table), len(missing), len(extra), len(fmt)))
        for x in missing:
            print("  fehlt:", repr(x), k[x])
        for x in extra:
            print("  ueberzaehlig:", repr(x))
        for x in fmt:
            print("  Platzhalter:", repr(x))
        bad += len(missing) + len(fmt)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
