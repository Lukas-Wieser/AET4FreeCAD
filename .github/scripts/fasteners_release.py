# SPDX-License-Identifier: MIT
"""Hilfen fuer .github/workflows/fasteners-watch.yml.

    python fasteners_release.py state                     -> tested_version/tested_commit/freecad (GITHUB_OUTPUT-Format)
    python fasteners_release.py remote FASTENERS_DIR      -> version/commit der geklonten Fasteners-WB
    python fasteners_release.py bump VERSION COMMIT       -> Patch-Version in package.xml erhoehen, Datum setzen,
                                                             .github/fasteners-tested.txt schreiben; gibt neue Version aus
    python fasteners_release.py bump-level patch|minor|major -> Version in package.xml erhoehen, Datum setzen
                                                             (fuer release.yml); gibt neue Version aus
"""

import datetime
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PACKAGE = os.path.join(ROOT, "package.xml")
STATE = os.path.join(ROOT, ".github", "fasteners-tested.txt")
STATE_HEAD = (
    "# Zuletzt mit Advanced Engineering Tools gepruefte Fasteners-Version (wird vom Workflow\n"
    "# fasteners-watch.yml gepflegt, nicht von Hand aendern)\n"
)


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _tag(text, name):
    m = re.search(r"<{0}>\s*([^<\s]+)\s*</{0}>".format(name), text)
    return m.group(1) if m else ""


def state():
    vals = {}
    if os.path.isfile(STATE):
        for line in _read(STATE).splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                vals[k.strip()] = v.strip()
    pkg = _read(PACKAGE)
    return {
        "tested_version": vals.get("version", ""),
        "tested_commit": vals.get("commit", ""),
        "aet_version": _tag(pkg, "version"),
        # conda-forge fuehrt FreeCAD als "26.3", package.xml als "26.3.0"
        "freecad": ".".join(_tag(pkg, "freecadmin").split(".")[:2]),
    }


def remote(path):
    commit = subprocess.check_output(["git", "-C", path, "rev-parse", "HEAD"], text=True).strip()
    return {"version": _tag(_read(os.path.join(path, "package.xml")), "version"), "commit": commit}


def bump_level(level="patch"):
    pkg = _read(PACKAGE)
    old = _tag(pkg, "version")
    parts = [int(p) for p in old.split(".")]
    while len(parts) < 3:
        parts.append(0)
    idx = {"major": 0, "minor": 1, "patch": 2}[level]
    parts[idx] += 1
    for i in range(idx + 1, 3):
        parts[i] = 0
    new = ".".join(str(p) for p in parts)
    pkg = re.sub(r"<version>\s*[^<]*</version>", "<version>{}</version>".format(new), pkg, count=1)
    pkg = re.sub(r"<date>\s*[^<]*</date>", "<date>{}</date>".format(datetime.date.today().isoformat()), pkg, count=1)
    with open(PACKAGE, "w", encoding="utf-8", newline="\n") as f:
        f.write(pkg)
    return new


def bump(version, commit):
    new = bump_level("patch")
    with open(STATE, "w", encoding="utf-8", newline="\n") as f:
        f.write(STATE_HEAD + "version={}\ncommit={}\n".format(version, commit))
    return new


def _out(d):
    for k, v in d.items():
        print("{}={}".format(k, v))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "state":
        _out(state())
    elif cmd == "remote":
        _out(remote(sys.argv[2]))
    elif cmd == "bump-level":
        print(bump_level(sys.argv[2]))
    elif cmd == "bump":
        print(bump(sys.argv[2], sys.argv[3]))
    else:
        sys.exit("unbekannt: " + cmd)
