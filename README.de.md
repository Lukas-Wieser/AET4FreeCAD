# Advanced Engineering Tools ![Logo](docs/images/icons/AET.svg)

[English](README.md) · **Deutsch**

**Advanced Engineering Tools**: zusätzliche Werkzeuge für den
Assembly-Arbeitsbereich von **FreeCAD 26.3**, Schraubengarnituren und Nieten für
die Fasteners Workbench und eine Kostenberechnung im Dialog *Masseeigenschaften*.

| | Werkzeug | Funktion |
|---|---|---|
| ![DoF-Bindung](docs/images/icons/DofJoint.svg) | **DoF-Bindung** | Jeden Freiheitsgrad einzeln sperren, ähnlich wie in Inventor |
| ![Freiheitsgrade anzeigen](docs/images/icons/ShowDof.svg) | **Freiheitsgrade anzeigen** | Verbleibende Freiheitsgrade eines Bauteils anzeigen |
| ![Rechteck-Anordnung](docs/images/icons/PatternRect.svg) | **Rechteck-Anordnung** | Ein oder mehrere Bauteile in einer oder zwei Richtungen vervielfältigen |
| ![Radial-Anordnung](docs/images/icons/PatternRadial.svg) | **Radial-Anordnung** | Ein oder mehrere Bauteile um eine Achse vervielfältigen |
| ![Spiegeln](docs/images/icons/Mirror.svg) | **Spiegeln** | Ein oder mehrere Bauteile an einer Ebene spiegeln |
| ![Garnitur](docs/images/icons/Garnitur.svg) | **Garnitur** | Schraube, Scheiben und Mutter(n) mit automatischer Länge und Bohrungen |
| ![Nieten](docs/images/icons/DIN660.svg) | **Nieten** | Halbrundniete DIN 660 und Blindniete ISO 15977 / 15978 in der Fasteners Workbench |
| ![Kosten](docs/images/icons/Cost.svg) | **Kosten** | Materialkosten im Dialog *Masseeigenschaften* |
| ![DSTV-NC-Export](docs/images/icons/NcExport.svg) | **DSTV-NC-Export** | Bleche als DSTV-NC-Datei (.nc1) für Brennschneid- und Bohranlagen, Kantbleche über ihre Abwicklung |
| ![Nummerierung](docs/images/icons/NcNumber.svg) | **Nummerierung** | Positionsnummern für gleiche Teile und Baugruppen (Geometrievergleich), vom NC-Export verwendet |
| ![Zeichnungen erzeugen](docs/images/icons/Drawings.svg) | **Zeichnungen erzeugen** | Bemaßte TechDraw-Zeichnungen für Bleche, Kantteile (mit Abwicklung), Profile, Schweißteile und Baugruppen |
| ![Ganze Teile auswählen](docs/images/icons/SelectPart.svg) | **Ganze Teile auswählen** | Schalter: ein Klick wählt das ganze Teil statt Fläche, Kante oder Ecke |

Garnitur und Nieten brauchen die **Fasteners Workbench** (Addon-Manager).
Deren Dateien werden nicht verändert; Advanced Engineering Tools hängt sich beim Laden ein.

**Sprache**: Die Oberfläche gibt es auf Deutsch und Englisch. Sie folgt der
Sprache von FreeCAD (*Bearbeiten › Einstellungen › Allgemein › Sprache*,
danach FreeCAD neu starten). Bei jeder anderen Sprache erscheint Englisch.
Weitere Sprachen sind eine Datei `i18n/<Kürzel>.json` (Vorlage: `i18n/en.json`);
`python tests/check_i18n.py` meldet fehlende Texte.

## Installation

Am einfachsten über den **Addon-Manager** mit einem benutzerdefinierten
Repository. So kommen Updates automatisch über den Addon-Manager.

1. *Bearbeiten › Einstellungen › Addon-Manager* öffnen.
2. Unter **Benutzerdefinierte Repositorien** auf **+** klicken und eintragen:
   - URL: `https://github.com/Lukas-Wieser/Advanced-Engineering-Tools`
   - Branch: `main`
3. *Werkzeuge › Addon-Manager* öffnen, **Advanced Engineering Tools** suchen und
   installieren.
4. FreeCAD neu starten.

**Fasteners Workbench**: ebenfalls über den Addon-Manager installieren; Garnitur
und Nieten brauchen sie. Advanced Engineering Tools greift in interne Strukturen der Fasteners
Workbench ein, daher **nach jedem Fasteners-Update** prüfen, ob Garnitur und
Nieten noch funktionieren. Falls nicht, Advanced Engineering Tools aktualisieren bzw. neu
installieren (Addon-Manager) und FreeCAD neu starten.

**Dateien aus Version 0.8.2 oder älter** vor dem Öffnen einmal umstellen, sonst sind
Bindungen, Anordnungen und Garnituren darin ohne Funktion:
`python tools/migrate_document.py Modell.FCStd`, oder das Skript in FreeCAD als Makro
ausführen. Das Original bleibt als Kopie erhalten.

### Manuell (für die Entwicklung)

Den Ordner als Verknüpfung in den Mod-Ordner einbinden und FreeCAD neu starten:

```powershell
New-Item -ItemType Junction -Path "$env:APPDATA\FreeCAD\v26-3\Mod\AET4FreeCAD" -Target "<Pfad zu diesem Ordner>"
```

Tests ohne Oberfläche: `freecadcmd.exe tests\test_garnitur.py` und `tests\test_drawings.py`

Wo die Befehle erscheinen:

- Arbeitsbereich **Assembly**:
  - am Ende der Werkzeugleiste *Assembly Joints*, nach dem Trennstrich: Ganze Teile
    auswählen, DoF-Bindung, Freiheitsgrade anzeigen, Rechteck- und Radial-Anordnung,
    Spiegeln, Nummerierung, DSTV-NC-Export, Zeichnungen erzeugen
  - Aufgaben-Dialog: DoF-Befehle unter *Randbedingungen*, Anordnungen und Spiegeln
    unter *Einfügen*
  - Menü *Assembly*: alle außer Nummerierung, NC-Export und Zeichnungen, dazu *Garnitur einfügen*
- Menü **Datei**: Nummerierung, DSTV-NC-Export und Zeichnungen erzeugen; alle auch in
  der Werkzeugleiste von *Sheet Metal*
- Arbeitsbereich **Fasteners**:
  - *Garnitur einfügen* in der Werkzeugleiste *FS Funktionen* (FS Commands) und im Menü *Fasteners*
  - Nieten als eigene Gruppe *Nieten*

## DoF-Bindung ![DoF-Bindung](docs/images/icons/DofJoint.svg)

![DoF-Bindung](docs/images/dof-bindung.png)

1. Zwei Elemente aus zwei Bauteilen auswählen: Fläche, Kante, Ecke,
   Ursprungsebene, Ursprungspunkt oder Koordinatensystem. Das erste ist der Bezug.
2. **DoF-Bindung** klicken. Nichts bewegt sich, weil die aktuelle Lage übernommen wird.
3. Freiheitsgrade sperren, per Haken oder Klick auf das Symbol in der 3D-Ansicht:
   - **grün** = frei
   - **rot** = gesperrt
   - **grau** = schon durch eine andere Bindung gesperrt
4. Den Abstand je Achse eintragen. Ausdrücke sind möglich, z. B. `=BaseShape.width / 2`.

Weil schon gesperrte Freiheitsgrade grau und nicht wählbar sind, entsteht keine
Überbestimmung. Mittelebenen und Ursprünge lassen sich direkt als Bezug nutzen.
Ein Teil kann so zum Beispiel mittig bleiben, auch wenn sich die Maße ändern.

## Freiheitsgrade anzeigen ![Freiheitsgrade anzeigen](docs/images/icons/ShowDof.svg)

Einschalten und ein Bauteil auswählen. Blaue Pfeile zeigen freie
Verschiebungen, orange Ringe freie Drehungen, dazu kommt die Anzahl.

## Ganze Teile auswählen ![Ganze Teile auswählen](docs/images/icons/SelectPart.svg)

Schalter in der Assembly-Leiste, erstes Symbol des Add-ons. Ist er an, wählt ein
Klick in der 3D-Ansicht das ganze Teil der Baugruppe aus, Strg+Klick nimmt Teile
hinzu oder wieder weg.
Die Einstellung bleibt gespeichert. Sie wirkt nur im Assembly-Arbeitsbereich; bei
offenem Aufgabenfenster (z. B. beim Erstellen einer Bindung) bleiben Flächen,
Kanten und Ecken wählbar.

## Anordnen und Spiegeln ![Rechteck-Anordnung](docs/images/icons/PatternRect.svg) ![Radial-Anordnung](docs/images/icons/PatternRadial.svg) ![Spiegeln](docs/images/icons/Mirror.svg)

![Rechteck-Anordnung](docs/images/anordnen.png)

Befehl starten, ein oder mehrere Bauteile wählen, Einstellungen setzen. Die
Vorschau aktualisiert sich sofort. Vorher ausgewählte Bauteile werden übernommen,
weitere kommen durch Anklicken dazu (beim *Spiegeln* über *Bauteile hinzufügen*)
und lassen sich mit *Bauteil entfernen* wieder herausnehmen. Alle Bauteile haben
dieselben Einstellungen; eine Achse oder Ebene „durch Bauteilmitte“ geht durch die
gemeinsame Mitte aller Bauteile, die Gruppe wird also als Ganzes gedreht oder
gespiegelt.

- **Rechteck**: zwei Richtungen, jeweils Anzahl und Abstand
- **Radial**: Drehachse, Anzahl und Gesamtwinkel
- **Spiegeln**: Spiegelebene. Sind die Bauteile gewählt, wartet der Dialog auf
  die Spiegelebene (ebene Fläche oder Ebene); bis dahin zeigt die Vorschau die
  Ebene durch die Mitte. Es entsteht ein eigener gespiegelter Körper.

Bewegt sich das Original (z. B. durch eine geänderte Bindung), werden Anordnungen und
Spiegelungen nach dem Neuberechnen automatisch nachgezogen.

![Spiegeln](docs/images/spiegeln.png)

Jede Kopie ist ein eigenes Bauteil, also ein Link auf das Original, und ist fest
an das Original gebunden. Jedes Bauteil bekommt im Baum ein eigenes Muster. Ein
Doppelklick auf das Muster öffnet die Einstellungen wieder, zusammen mit den Mustern
aller Bauteile, die gemeinsam angelegt wurden. Wird das Muster gelöscht, werden auch die Kopien gelöscht.

**Im Baum** liegen Original und Kopien in einer Gruppe, z. B. *Fußwinkel (4×)*;
die Kopien heißen wie das Original. Wird das letzte Muster gelöscht, löst sich
die Gruppe wieder auf.

**Namen der Kopien**: Unter *Bearbeiten › Einstellungen › AET* lassen sich
Zusätze einschalten (Standard: aus). Dann heißen die Kopien *Fußwinkel 002*,
*Fußwinkel 003* ...

**Anzeige**: Muster und Spiegelungen sind nach dem Erstellen ausgeblendet.
Eingeblendet zeigt die 3D-Ansicht bei der Rechteck-Anordnung Pfeile in beide
Richtungen mit einem Punkt je Kopie. Die Radial-Anordnung zeigt Achse, Bogen
und Punkte, die Spiegelung eine halbtransparente Spiegelebene.

## Garnitur ![Garnitur](docs/images/icons/Garnitur.svg)

![Garnitur platzieren](docs/images/garnitur.png)

Setzt Schraube, Scheiben und Mutter(n) auf eine Fläche. Die Schraubenlänge wird
automatisch ermittelt, die Bohrungen werden in die geklemmten Teile geschnitten.

1. Eine **ebene Fläche** wählen, optional eine **Ecke** (Startpunkt) und eine
   **Kante** (x-Richtung).
2. **Garnitur einfügen** klicken und Position, Lochbild (`50 2*70` = vier
   Schrauben in einer Reihe), Schraube, Scheiben/Muttern und Lochspiel einstellen.
   Der **Prüfabstand** begrenzt, welche Teile geklemmt werden.
3. **OK**, oder *Abbrechen* nimmt alles zurück.

- **Bearbeiten:** Doppelklick auf *Garnitur-Daten*. Nach Änderungen an den Blechen
  *Länge neu ermitteln* im Kontextmenü aufrufen.
- **Längenwarnung:** Reicht keine Normlänge, wird die längste genommen und im
  Status gewarnt.
- **Bohrungen:** PartDesign-Bodies, gespiegelte Teile und BIM-Bauteile bekommen
  echte Bohrungen. Andere Teile (Part-Objekte, Links in andere Dateien) werden
  **nicht verändert**; sie erhalten nur einen ausgeblendeten *Bohrungskörper*.
  Beim Löschen der Garnitur verschwinden ihre Bohrungen und Kopien.
- **Baugruppen:** Die Garnitur ist fest an das Blech gebunden und folgt ihm. Zum
  Vervielfältigen die Anordnungen verwenden. Angeordnete oder gespiegelte Teile
  bekommen passende Garnituren automatisch (abschaltbar mit *Garnituren
  mitkopieren*).
- **Material** lässt sich je Garnitur oder an der Gruppe **Verbindungsmittel**
  setzen. *Vereinfachte Darstellung* zeigt einfache Körper statt Fasteners-Teilen.
- Schrauben, Muttern und Scheiben sind normale Fasteners-Objekte und stehen in der
  Fasteners-Stückliste.

![Garnituren werden mit angeordnet und gespiegelt](docs/images/garnitur-anordnen.png)

## Nieten ![Nieten](docs/images/icons/DIN660.svg)

In der Fasteners Workbench gibt es die Gruppe **Nieten**:

| Typ | Beschreibung | Durchmesser | Längen |
|---|---|---|---|
| DIN 660 | Halbrundniete (Vollniet) | 1 – 8 mm | 2 – 40 mm |
| ISO 15977 | Blindniete, offenes Ende, Flachrundkopf (Al/St) | 2,4 – 6,4 mm | 4 – 30 mm |
| ISO 15978 | Blindniete, offenes Ende, Senkkopf 120° (Al/St) | 2,4 – 6,4 mm | 5 – 30 mm (inkl. Kopf) |

- Wie bei Schrauben: Kante einer Bohrung wählen, dann den Niet anklicken. Der
  Durchmesser passt sich an die Bohrung an.
- **Invert** und **Offset** wirken (wie bei allen Fasteners-Objekten) nur, wenn
  der Niet an einer Kante hängt (Eigenschaft *Base Object*). Ohne gewählte Kante
  eingefügt, ändern sie nichts.
- Blindniete sind als Niethülse im Lieferzustand dargestellt (ohne Dorn).
- Die Maße sind Nennwerte aus gängigen Tabellen; für kritische Anwendungen mit der
  Norm bzw. dem Datenblatt abgleichen. Sie stehen in `data/rivets/*.csv`.

## Kosten in „Masseeigenschaften“ ![Kosten](docs/images/icons/Cost.svg)

![Kosten-Rubrik](docs/images/kosten.png)

Der Dialog **Masseeigenschaften** (`Std_MassProperties`) bekommt den Abschnitt
**Cost**, und zwar in allen Arbeitsbereichen:

- **Kosten** = Masse × Preis pro kg
- **Preis pro kg**, bei mehreren Teilen als Mittelwert nach Masse gewichtet
- bei mehreren Teilen eine Tabelle mit Teil, Material, Masse, Preis und Kosten
- ein Hinweis auf Teile ohne Preis

Den Preis im **Material-Editor** hinterlegen: dem Material das Modell **Costs**
hinzufügen und bei **SpecificPrice** den Preis pro kg eintragen. Die Währung
ist standardmäßig €. Eine andere stellst du als Text-Parameter `Currency` unter
`BaseApp/Preferences/Mod/AET4FreeCAD` ein (der alte Pfad
`.../Mod/FreeCAD-Assembly-Tools` wird weiterhin gelesen).

## DSTV-NC-Export ![DSTV-NC-Export](docs/images/icons/NcExport.svg)

Ein oder mehrere Bleche oder eine Baugruppe auswählen und **DSTV-NC-Export** aufrufen
(Menü *Datei*, Werkzeugleisten Assembly und Sheet Metal). Je Bauteil entsteht eine
`.nc1`-Datei; bei mehreren Teilen wird ein Ordner gewählt. Die Datei heißt nach der
Positionsnummer (z. B. `1006.nc1`), ohne Nummer nach dem Teil.

- **Lage**: die Lage im Raum spielt keine Rolle. Die größte ebene Fläche ist die
  Ansicht, X liegt entlang der längeren Seite des kleinsten umschließenden
  Rechtecks und folgt nach Möglichkeit den Achsen des Bauteils, die Datei passt
  also zum Modell.
- **Außenkontur (AK)** gegen, **Innenkonturen (IK)** im Uhrzeigersinn. Kreisbögen
  stehen als Radius mit Vorzeichen auf ihrem Anfangspunkt (positiv = gegen den
  Uhrzeigersinn, höchstens 180° je Bogen), andere Kurven als Polygon.
- **Baugruppen**: Ist eine ausgewählt, werden ihre Teile mit Stückzahl ausgegeben
  (ohne Garnituren, Schrauben und Unsichtbares), nicht die Baugruppe selbst.
- **Ohne Positionsnummer**: Vor dem Schreiben kommt eine Warnung. Teile mit gleichem
  Namen bekommen getrennte Dateien (`Lasche.nc1`, `Lasche_2.nc1`).
- **Kantbleche**: Gibt es im Modell eine SheetMetal-Abwicklung, wird sie ausgegeben
  (bei gespiegelten Teilen die des Originals). Fehlt sie, fragt der Export, ob
  SheetMetal sie erstellen soll (K-Faktor wie bei vorhandenen).
- **Bohrungen (BO)**: runde Durchgangsbohrungen. Sacklöcher werden gemeldet und
  nicht ausgegeben.
- **Werkstoff**: Eigenschaft *Werkstoff*, *SteelGrade* oder *Grade*, sonst das am
  Teil gesetzte Material, sonst ein Kürzel im Namen (z. B. *Lasche S355*), sonst
  S235JR. **Gewicht** je Meter aus der Dichte des Materials (sonst 7,85 kg/dm³,
  Aluminium 2,70).
- **Stückzahl**: mehrere Links auf dasselbe Teil ergeben eine Datei mit dieser
  Stückzahl.
- Stufen, Fasen und Senkungen werden abgelehnt.

### Nummerierung ![Nummerierung](docs/images/icons/NcNumber.svg)

**Nummerierung** aufrufen: für die Auswahl oder für das ganze Modell (verglichen wird
immer mit dem ganzen Modell). Gleiche Teile bekommen dieselbe Positionsnummer (wie in
Tekla). Sie steht als Eigenschaft *Aet Position* am Original und am Ende der
Bezeichnung (*Lasche [1003]*, abschaltbar). Der DSTV-NC-Export verwendet sie.

![Nummerierung](docs/images/nc-numbering.png)

- **Vorgehen:** mit vorhandenen Nummern vergleichen (Vorgabe), alles neu
  nummerieren oder vorhandene Nummern belassen.
- **Gleiche Teile:** Abmessungen, Konturen, Bohrungen und Werkstoff (wählbar, mit
  Toleranz). Gedrehte oder gewendete Bleche sind dasselbe Teil.
- **Nummern:** Teile ab 1001, Baugruppen (*Assembly* oder *Part*) ab B1; Startnummer
  und Vorsatz sind einstellbar. Frei gewordene Nummern werden nur mit der
  entsprechenden Option wieder vergeben.
- Garnituren und Schrauben werden nicht nummeriert.
- **Gekantete Teile und Profile** werden über den ganzen Körper verglichen;
  gedreht gleich = dieselbe Nummer, Links/Rechts-Teile bleiben verschieden. Eine
  Abwicklung hat die Nummer ihres Teils.

## Zeichnungen erzeugen ![Zeichnungen erzeugen](docs/images/icons/Drawings.svg)

Teile oder Baugruppen auswählen (ohne Auswahl: ganzes Modell) und **Zeichnungen
erzeugen** aufrufen. Je Teil und Baugruppe entsteht eine TechDraw-Seite im Ordner
*Zeichnungen* und eine PDF-Datei. Blatt und Maßstab werden automatisch gewählt.

![Zeichnung eines Schweißteils](docs/images/zeichnung.png)

- **Bleche:** Außenmaße, Lochabstände, Bohrungen, Langlöcher, Ausschnitte und
  Radien, bei vielen Löchern eine Lochtabelle.
- **Änderungen:** Beim erneuten Erzeugen werden geänderte Maße, Bohrungen und Texte mit
  Änderungswolken markiert (abschaltbar). Wurde das Bauteil geändert, weist das Öffnen der
  Seite darauf hin.
- **Kantteile:** Abwicklung mit Biegelinien (Farbe einstellbar), Richtung, Winkel und Radius, dazu die
  gekanteten Ansichten. Verwendet wird die SheetMetal-Abwicklung des Teils; fehlt sie,
  kann sie dabei erstellt werden.
- **Profile:** I-, U-, L- und T-Profile, Rohre und Rundstäbe mit Länge, Bohrungen,
  Ausklinkungen und Gehrung. Gängige Walzprofile (IPE, HEA, HEB, HEM, UPE, UPN) werden
  am Querschnitt erkannt.
- **Schweißteile und Baugruppen:** Positionsnummern, Stückliste, Einbaumaße. Eine
  Baugruppe ohne Schrauben, deren Teile sich berühren, gilt als Schweißteil und bekommt
  Nahtsymbole nach ISO 2553 (im Dialog umstellbar).
  Die Nähte sind aus den Berührflächen **vorgeschlagen**, die Nahtdicke folgt nur der
  eingestellten Regel: bitte prüfen, das ist kein Festigkeitsnachweis.
- **Einstellungen** (im Dialog oder *Bearbeiten › Einstellungen › AET › Zeichnungen*):
  Projektionsmethode (Vorgabe 3), Blattgrößen, Maßstäbe, Ketten- oder Bezugsmaße,
  Schenkelmaße, Winkelangabe, Inhalt und Platz der Bezeichnungen, Nahtregeln.
- **Nach Änderungen am Modell** den Befehl erneut aufrufen, die Seiten werden ersetzt.
  Mit der Eigenschaft *Aet Locked* bleibt eine von Hand bearbeitete Seite erhalten.

## Grenzen

- Die Prüfung auf doppelte Sperren berücksichtigt nur Bindungen **direkt
  zwischen denselben zwei Bauteilen**.
- Zahnrad-, Riemen-, Zahnstangen- und Schraubbindungen werden bei der
  Freiheitsgrad-Auswertung nicht berücksichtigt.
- DoF-Bindungen nutzen intern versteckte Standard-Bindungen von FreeCAD, die
  Kosten-Rubrik hängt sich in einen C++-Dialog ein. Eine künftige
  FreeCAD-Version kann beides brechen.
- Garnitur: nur ebene Flächen. Länge und Klemmteile werden nicht bei jeder
  Neuberechnung ermittelt, sondern beim Bearbeiten bzw. per *Länge neu ermitteln*.
- Zeichnungen: Sacklöcher, Senkungen, Fasen und Gewinde werden nicht bemaßt. PDF
  braucht die Oberfläche.
- Wird derselbe Body mehrfach verbaut, bekommen alle Exemplare die Bohrung
  (die Body-Geometrie ist gemeinsam).
- Garnitur und Nieten hängen sich in interne Strukturen der Fasteners
  Workbench ein. Eine künftige Fasteners-Version kann das brechen.
- Dokumente mit Garnituren oder Nieten brauchen Advanced Engineering Tools auch beim Öffnen.
- Kopien, gespiegelte Bauteile und DoF-Bindungen werden auch ohne Advanced Engineering Tools
  vollständig geladen und richtig angezeigt: die versteckten Bindungen werden als
  Standard-Bindungen von FreeCAD gespeichert, jede gespiegelte Form als einfacher,
  ausgeblendeter Körper. Bearbeiten lassen sie sich nur mit Advanced Engineering Tools. Ältere
  Dateien werden beim Öffnen ab Version 0.6.0 umgestellt.

## Lizenz

[MIT](LICENSE). Das Add-on nutzt zur Laufzeit Module von FreeCAD und der
Fasteners Workbench (beide LGPL-2.1-or-later), enthält aber keinen Code daraus.
