# SPDX-License-Identifier: MIT
"""Ablauf der Zeichnungserzeugung ohne Dialoge: Auswahl in Auftraege zerlegen, je Auftrag
Inhalt, Blatt und TechDraw-Seite anlegen. Eine Zeichnung je Positionsnummer."""

import os
import re

import FreeCAD as App
import Part

from . import DrwAssembly as DA
from . import DrwChange as C
from . import DrwData as D
from . import DrwLayout as L
from . import DrwSheet as S
from . import FstGarnitur as G
from . import NcAssembly as A
from . import NcExport as N
from .AetI18n import tr
from .DrwRules import fill


class Job:
    """Eine Zeichnung. kind: part oder asm."""

    def __init__(self, obj, kind, qty):
        self.obj, self.kind, self.qty = obj, kind, qty
        self.pos = (A.positionOf(obj) if kind == "asm" else N.positionOf(obj)) or ""
        self.name = DA.partName(obj)
        self.bought = kind == "part" and len(getattr(N.target(obj).Shape, "Solids", [])) > 1

    def key(self):
        """Kennung der Seite: Positionsnummer, sonst das Original. Zahl und Name aendern sich nicht
        mit der Lage in der Baugruppe."""
        if self.pos:
            return "{}:{}".format(self.kind, self.pos)
        t = A._linked(self.obj) if self.kind == "asm" else N.target(self.obj)
        return "{}/{}".format(self.kind, t.Name)


def _subs(asm):
    """Unmittelbare Unterbaugruppen (auch in Ordnern)."""
    out = []
    for c in G.directChildren(getattr(A._linked(asm), "Group", [])):
        if A._skip(c):
            continue
        if A._linked(c).isDerivedFrom("App::DocumentObjectGroup"):
            out += _subs(c)
        elif A.isAssembly(c):
            out.append(c)
    return out


def _wholeModel(doc):
    """Oberste Baugruppen und Teile. Lose liegende Originale und Spiegel-Vorlagen von Teilen, die
    in einer Baugruppe verbaut sind, zaehlen nicht extra."""
    asms, parts = A.allObjects(doc)
    used = {(t.Document.Name, t.Name) for o in A.expand(asms) for t in N._mirrorSources(o)}
    return asms + [p for p in parts if not any((t.Document.Name, t.Name) in used for t in N._mirrorSources(p))]


def jobs(doc, objs=()):
    """Auftraege fuer die Auswahl, ohne Auswahl fuer das ganze Modell: zuerst Baugruppen,
    dann Teile, nach Nummern sortiert."""
    objs = list(objs) or _wholeModel(doc)
    objs = [o if N.isBlank(o) or A.isAssembly(o) else N.unfoldedPart(o) for o in objs]
    objs = [N.unfoldedPart(o) if N.isBlank(o) else o for o in objs]
    asms, order = {}, []

    def add(asm):
        job = Job(asm, "asm", 1)
        if job.key() in asms:
            asms[job.key()].qty += 1
        else:
            asms[job.key()] = job
            order.append(job)
        for s in _subs(asm):
            add(s)

    unique = []
    for o in objs:
        if o not in unique:
            unique.append(o)
    top = [o for o in unique if A.isAssembly(o)]
    inner = [A._linked(s) for a in top for s in _subs(a)]
    for a in top:
        if A._linked(a) not in inner:
            add(a)
    parts = [Job(o, "part", q) for o, q in N.groupByPosition(N.groupSelection(A.expand(unique)))]

    def rank(j):
        return not j.pos, N._numberOf(j.pos), j.name

    return sorted(order, key=rank) + sorted(parts, key=rank)


def missingBlanks(todo):
    """Kantteile ohne Abwicklung: [(Objekt, Anzahl)]."""
    return [(j.obj, j.qty) for j in todo
            if j.kind == "part" and N.isSheetMetal(j.obj) and N.blankOf(j.obj) is None]


def _safe(name):
    return re.sub(r'[\\/:*?"<>|\x00-\x1f]+', "_", name).strip(" .") or "Zeichnung"


def _print(job):
    """Abdruck der Form eines Auftrags, unabhaengig von der Lage des Teils."""
    if job.kind == "asm":
        shape = Part.getShape(A._linked(job.obj))
    else:
        shape = N.target(job.obj).Shape.copy()
        shape.Placement = App.Placement()
    return C.fingerprint(shape)


def _remember(doc, job, sheet, old, r):
    """(Stand der neuen Seite, Flaechen der Aenderungswolken). Verglichen wird mit dem Stand vor der
    letzten Aenderung am Bauteil; Neu-Erzeugen ohne Aenderung laesst die Wolken also stehen,
    und geaenderte Einstellungen allein ergeben keine."""
    data = {"obj": job.obj.Name if job.obj.Document == doc else "", "kind": job.kind, "qty": job.qty,
            "print": _print(job), "content": C.content(sheet)}
    if old:
        base = old["content"] if C.differs(data["print"], old["print"]) else old.get("base")
        if base:
            data["base"] = base
    return data, C.changes(sheet, data["base"]) if r["clouds"] and "base" in data else []


def outdated(page):
    """(Auftrag, Abdruck), wenn sich das Bauteil seit dem Erzeugen der Seite geaendert hat, sonst
    (None, None)."""
    old = S.state(page)
    obj = page.Document.getObject(old["obj"]) if old.get("obj") else None
    if obj is None:
        return None, None
    job = Job(obj, old["kind"], old["qty"])
    now = _print(job)
    if job.key() != getattr(page, S.KEY) or not C.differs(now, old["print"]):
        return None, None
    return job, now


def make(doc, job, r, progress=None):
    """Eine Zeichnung erzeugen. Ergebnis: (Seite, Drawing). Die alte Seite wird ersetzt;
    ist sie gesperrt, bleibt sie und es kommt (alte Seite, None)."""
    old = S.pageFor(doc, job.key())
    if old is not None and getattr(old, S.LOCK, False):
        return old, None
    r = S.prepare(r)
    if job.kind == "asm":
        d = DA.assemblyDrawing(job.obj, job.qty, r, progress)
    else:
        d = D.partDrawing(job.obj, job.qty, r)
    d.name, d.pos = job.name, job.pos
    # ohne Nummer steht der Name an ihrer Stelle, wie beim NC-Export
    number = fill(r["number"], pos=job.pos, name=job.name) if job.pos else job.name
    title = fill(r["title"], pos=job.pos, name=job.name, bez=d.designation) or job.name
    d.header = fill(r["label"], pos=job.pos, stk=job.qty, bez=d.designation or job.name,
                    werkstoff=d.grade, name=job.name, nr=number)
    d.table_title = tr("Bohrungen (Maße ab der unteren linken Ecke)")
    sheet = L.arrange(d, r)
    if sheet is None:
        raise N.NcError(tr("Die Zeichnung passt auf kein erlaubtes Blatt. Bitte in den Einstellungen "
                           "ein größeres Blatt oder kleinere Maßstäbe zulassen."))
    label = number if number == title else "{} {}".format(number, title)
    d.file = _safe(fill(r["file"], nr=number, pos=job.pos or job.name, name=job.name, bez=d.designation))
    data, clouds = _remember(doc, job, sheet, S.state(old) if old is not None else {}, r)
    page = S.build(doc, sheet, r, S.values(d, r, number, title), job.key(), label, clouds)
    S.setState(page, data)
    if old is not None:  # erst jetzt: schlaegt das Erzeugen fehl, bleibt die alte Zeichnung
        S.removePage(old)
        S.dropEmptyGroup(doc)
    return page, d


def fileNames(stems):
    """Gleiche Dateinamen mit _2, _3 ... unterscheiden (auch bei anderer Gross-/Kleinschreibung)."""
    seen, out = {}, []
    for s in stems:
        n = seen[s.lower()] = seen.get(s.lower(), 0) + 1
        out.append(s if n == 1 else "{}_{}".format(s, n))
    return out


def defaultFolder(doc):
    """Ordner "Zeichnungen" neben der Datei, bei ungespeicherter Datei der persoenliche Ordner."""
    base = os.path.dirname(doc.FileName) if doc.FileName else ""
    return os.path.join(base if os.path.isdir(base) else os.path.expanduser("~"), tr("Zeichnungen"))


def log(text):
    App.Console.PrintMessage("AET: {}\n".format(text))
