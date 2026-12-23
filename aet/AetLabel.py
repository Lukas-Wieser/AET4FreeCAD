# SPDX-License-Identifier: MIT
"""Positionsnummer am Ende der Bezeichnung: 'Befestigungsteil [Pos 5]'."""

import re

_SUFFIX = re.compile(r"\s*\[Pos [^\]]*\]$")


def strip(label):
    """Bezeichnung ohne Positionsnummer."""
    return _SUFFIX.sub("", label or "")


def withPos(label, pos):
    """Bezeichnung mit (ersetzter) Positionsnummer."""
    return "{} [Pos {}]".format(strip(label), pos)


def suffix(label):
    m = _SUFFIX.search(label or "")
    return m.group(0) if m else ""
