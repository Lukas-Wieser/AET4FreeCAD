# <img src="icons/AET.svg" width="40"> Advanced Engineering Tools

[English](README.md) · **Deutsch**

**Advanced Engineering Tools**: Werkzeuge für den
Assembly-Arbeitsbereich von **FreeCAD 26.3**, Schraubengarnituren und Nieten für
die Fasteners Workbench und eine Kostenberechnung im Dialog *Masseeigenschaften*.

| | Werkzeug | Funktion |
|---|---|---|
| <img src="icons/DofJoint.svg" width="32"> | **DoF-Bindung** | Jeden Freiheitsgrad einzeln sperren, ähnlich wie in Inventor |
| <img src="icons/ShowDof.svg" width="32"> | **Freiheitsgrade anzeigen** | Verbleibende Freiheitsgrade eines Bauteils anzeigen |
| <img src="icons/PatternRect.svg" width="32"> | **Rechteck-Anordnung** | Ein oder mehrere Bauteile in einer oder zwei Richtungen vervielfältigen |
| <img src="icons/PatternRadial.svg" width="32"> | **Radial-Anordnung** | Ein oder mehrere Bauteile um eine Achse vervielfältigen |
| <img src="icons/Mirror.svg" width="32"> | **Spiegeln** | Ein oder mehrere Bauteile an einer Ebene spiegeln |
| <img src="icons/Garnitur.svg" width="32"> | **Garnitur** | Schraube, Scheiben und Mutter(n) mit automatischer Länge und Bohrungen |
| <img src="icons/DIN660.svg" width="32"> | **Nieten** | Halbrundniete DIN 660 und Blindniete ISO 15977 / 15978 in der Fasteners Workbench |
| <img src="icons/Cost.svg" width="32"> | **Kosten** | Materialkosten im Dialog *Masseeigenschaften* |
| <img src="icons/NcExport.svg" width="32"> | **DSTV-NC-Export** | Ebene Bleche als DSTV-NC-Datei (.nc1) für Brennschneid- und Bohranlagen |
| <img src="icons/NcNumber.svg" width="32"> | **Nummerierung** | Positionsnummern für gleiche Bleche (Geometrievergleich), vom NC-Export verwendet |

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

<details>
<summary>Manuell (für die Entwicklung)</summary>

Den Ordner als Verknüpfung in den Mod-Ordner einbinden und FreeCAD neu starten:

```powershell
New-Item -ItemType Junction -Path "$env:APPDATA\FreeCAD\v26-3\Mod\AET4FreeCAD" -Target "<Pfad zu diesem Ordner>"
```

Tests ohne Oberfläche: `freecadcmd.exe tests\test_garnitur.py`
</details>

Wo die Befehle erscheinen:

- Arbeitsbereich **Assembly**:
  - Werkzeugleiste *Assembly Joints* und Aufgaben-Dialog unter *Randbedingungen*:
    DoF-Bindung, Freiheitsgrade anzeigen
  - Werkzeugleiste *Assembly* und Aufgaben-Dialog unter *Einfügen*:
    Rechteck-Anordnung, Radial-Anordnung, Spiegeln
  - alle im Menü *Assembly*, dazu *Garnitur einfügen*
- Arbeitsbereich **Fasteners**:
  - *Garnitur einfügen* in der Werkzeugleiste *FS Funktionen* (FS Commands) und im Menü *Fasteners*
  - Nieten als eigene Gruppe *Nieten*

## <img src="icons/DofJoint.svg" width="24"> DoF-Bindung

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

## <img src="icons/ShowDof.svg" width="24"> Freiheitsgrade anzeigen

Einschalten und ein Bauteil auswählen. Blaue Pfeile zeigen freie
Verschiebungen, orange Ringe freie Drehungen, dazu kommt die Anzahl.

## <img src="icons/PatternRect.svg" width="24"> <img src="icons/PatternRadial.svg" width="24"> <img src="icons/Mirror.svg" width="24"> Anordnen und Spiegeln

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
  Ebene durch die Mitte. Es entsteht ein eigener gespiegelter Körper. Bewegt
  sich das Original (z. B. durch eine geänderte Bindung), wird nach dem
  Neuberechnen automatisch neu gespiegelt.

![Spiegeln](docs/images/spiegeln.png)

Jede Kopie ist ein eigenes Bauteil, also ein Link auf das Original, und ist fest
an das Original gebunden. Jedes Bauteil bekommt im Baum ein eigenes Muster. Ein
Doppelklick auf das Muster öffnet die Einstellungen – zusammen mit den Mustern
aller Bauteile, die gemeinsam angelegt wurden –
wieder. Wird das Muster gelöscht, werden auch die Kopien gelöscht.

**Im Baum** liegen Original und Kopien in einer Gruppe, z. B. *Fußwinkel (4×)*;
die Kopien heißen *Fußwinkel 002*, *Fußwinkel 003* ... Wird das letzte Muster
gelöscht, löst sich die Gruppe wieder auf.

**Anzeige**: Muster und Spiegelungen sind nach dem Erstellen ausgeblendet.
Eingeblendet zeigt die 3D-Ansicht bei der Rechteck-Anordnung Pfeile in beide
Richtungen mit einem Punkt je Kopie. Die Radial-Anordnung zeigt Achse, Bogen
und Punkte, die Spiegelung eine halbtransparente Spiegelebene.

## <img src="icons/Garnitur.svg" width="24"> Garnitur

![Garnitur platzieren](docs/images/garnitur.png)

Eine Schraubengarnitur (Schraube, Scheiben, Mutter, auch Kontermutter) wird
auf einer Fläche gesetzt. Die Schraubenlänge wird automatisch ermittelt, und die
Bohrungen werden in die geklemmten Teile geschnitten.

1. Eine **ebene Fläche** wählen. Optional dazu eine **Ecke** (Startpunkt, sonst
   die Flächenmitte) und eine **Kante** (x-Richtung, sonst die längste Kante).
2. **Garnitur einfügen** klicken. Der Dialog öffnet sich, alle Änderungen
   werden sofort angezeigt:
   - **Position**: Versatz X/Y vom Startpunkt und Drehung.
   - **Lochbild**: *Abstände X* und *Abstände Y* zwischen den
     Schrauben, getrennt durch Leerzeichen; `n*a` heißt n-mal der Abstand a.
     `50 2*70` ergibt zum Beispiel vier Schrauben in einer Reihe, leer heißt eine
     Schraube in dieser Richtung. *Mittig zum Bezugspunkt* zentriert das Lochbild
     auf die Position. Jede Schraube bekommt ihre eigene Länge (bei
     unterschiedlicher Klemmlänge steht z. B. `M12x40/45` im Namen) und ihre
     eigene Bohrung.
   - **Schraube**: Typ, Durchmesser und Mindest-Überstand über die letzte Mutter.
     Die Typen sind wie in der Fasteners-Werkzeugleiste gruppiert
     (Sechskant, Innensechskant, …).
   - **Prüfabstand**: Bis zu dieser Tiefe wird nach Teilen gesucht. Geklemmt wird
     bis zur letzten Austrittsfläche innerhalb des Abstands. Teile, die darüber
     hinausreichen, zählen nicht.
   - **Richtung umkehren**: Kopf auf der Gegenseite, Mutter an der gewählten Fläche.
   - **Unter dem Kopf / Mutterseite**: Scheiben und Muttern in beliebiger
     Reihenfolge, jeweils von der Fläche aus gezählt.
   - **Bohrung**: Durchgangsloch nach ISO 273 (fein, mittel, grob) als Standard.
     In der Tabelle darunter lässt sich das Lochspiel **je geklemmtem Teil**
     abweichend wählen: eine andere ISO-273-Reihe oder ein Spiel in mm
     (Bohrung = Nenndurchmesser + Spiel).
3. **OK**. *Abbrechen* nimmt alles zurück.

**Länge**: kürzeste Normlänge ≥ Scheiben + Klemmlänge + Scheiben/Muttern + Überstand.
Gibt es keine, wird die längste genommen und im Status gewarnt.

**Bohrungen**: In PartDesign-Bodies entsteht ein Feature *Bohrung (Garnitur …)*
an der Spitze des Bodies. Es folgt der Garnitur und schneidet auch die Bohrungen
aller Kopien. **Gespiegelte Teile** (aus *Spiegeln*) bekommen die Bohrung
direkt in ihren gespiegelten Körper; das Original bleibt unverändert.
**BIM-Bauteile** (Arch/BIM-Profile, Platten und andere Bauteile mit
*Subtractions*) bekommen einen ausgeblendeten Körper *Bohrungen (Bauteil)* in
ihren Subtractions, mit den Bohrungen aller Garnituren, die sie klemmen. Andere
Teile (Part-Objekte, Links in andere Dateien) werden nicht verändert; die
Garnitur bekommt dann einen ausgeblendeten *Bohrungskörper*. Beim Löschen der
Garnitur (im Baum oder in der 3D-Ansicht) verschwinden die Bohrungen in allen
Teilen wieder, ebenso ihre Bindung und ihre Kopien.

Ändert eine Bohrung Flächennamen, werden die betroffenen Bindungen automatisch
umgehängt.

**Im Baum** ist die Garnitur ein Bauteil (*Garnitur 1×M12x45 001*) mit
*Garnitur-Daten*, Schraube, Scheiben und Muttern. Ein **Doppelklick auf
Garnitur-Daten** öffnet den Dialog wieder. Im Kontextmenü gibt es
*Länge neu ermitteln* (nach Änderungen an den Blechen) und *Bezug neu einlesen*.

In einer Baugruppe liegen alle Garnituren und ihre Kopien in der Gruppe
**Verbindungsmittel**. Kopien werden fortlaufend benannt (*Lasche 002*,
*Garnitur 1×M12x45 002* ...). Benennt man ein Objekt selbst um, bleibt der Name.

**Material**: Ein Material an der Garnitur (Befehl *Material* oder Eigenschaft
*Shape Material*) geht an Schraube, Scheiben und Muttern. Ein Material an der
Gruppe **Verbindungsmittel** geht an alle Garnituren darin; einzelne Garnituren
lassen sich danach noch abweichend setzen.

**Vereinfachte Darstellung** (Häkchen im Dialog, Eigenschaft *Simplified* an der
Garnitur oder an der Gruppe **Verbindungsmittel** für alle): einfache Körper statt
Fasteners-Teilen. Sechskantköpfe und Muttern werden Sechskant-Prismen, runde Köpfe
Zylinder, Senkköpfe Kegel, Scheiben Zwölfecke, jeweils mit runder Bohrung; ohne
Fasen und Gewinde. Höhen und Bohrungen stammen aus den Fasteners-Teilen:
Schraubenlängen und Lagen bleiben gleich, die Masse in der Kostenberechnung bleibt
etwa gleich (bei den üblichen Typen auf wenige Prozent).

**In Baugruppen** wird die Garnitur ein Bauteil der Baugruppe und mit einer
DoF-Bindung fest an das Bauteil der Fläche gebunden. Bewegt sich das Blech, folgt
die Garnitur. Eingeblendet zeigt diese Bindung die Schraubenachse mit Ringen an der
Ober- und Unterseite der geklemmten Teile. Zum **Vervielfältigen** die Garnitur mit der *Rechteck-* oder
*Radial-Anordnung* anordnen; die Bohrungen der Kopien entstehen automatisch.

**Garnituren auf angeordneten oder gespiegelten Teilen**: Bekommt ein Teil, das
mit *Anordnen* oder *Spiegeln* vervielfältigt wurde, nachträglich eine Garnitur,
dann erhält jede Kopie automatisch eine passende Garnitur (*… (Kopie-Name)* im
Baum), bei Spiegelungen an der gespiegelten Stelle. Die Bohrungen der Kopien
werden mit denen des Originals zusammengefasst: Jede Bohrung entsteht nur einmal,
auch wenn sich Original und Kopie dasselbe Gegenstück teilen. Ändert man die
Original-Garnitur oder das Muster, ziehen die Kopien nach. Das gilt auch, wenn
man eine Spiegelung noch einmal spiegelt oder anordnet: Die Garnituren der Kopie
kommen mit. Abschalten lässt sich das je Muster mit der Eigenschaft
*Include Garnituren* bzw. im Dialog mit *Garnituren mitkopieren*.

![Garnituren werden mit angeordnet und gespiegelt](docs/images/garnitur-anordnen.png)

Schrauben, Muttern und Scheiben sind normale Fasteners-Objekte, die
Fasteners-Stückliste zählt sie also mit.

## <img src="icons/DIN660.svg" width="24"> Nieten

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

## <img src="icons/Cost.svg" width="24"> Kosten in „Masseeigenschaften“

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

## <img src="icons/NcExport.svg" width="24"> DSTV-NC-Export

Ein oder mehrere ebene Bleche auswählen (auch Links in einer Baugruppe oder
SheetMetal-Abwicklungen) und **DSTV-NC-Export** aufrufen (Menü *Datei*,
Werkzeugleisten Assembly und Sheet Metal). Je Bauteil entsteht eine `.nc1`-Datei;
bei mehreren Teilen wird ein Ordner gewählt.

- **Lage**: die Lage im Raum spielt keine Rolle. Die größte ebene Fläche ist die
  Ansicht, X liegt entlang der längeren Seite des kleinsten umschließenden
  Rechtecks und folgt nach Möglichkeit den Achsen des Bauteils, die Datei passt
  also zum Modell.
- **Außenkontur (AK)** gegen, **Innenkonturen (IK)** im Uhrzeigersinn. Kreisbögen
  stehen als Radius mit Vorzeichen auf ihrem Anfangspunkt (positiv = gegen den
  Uhrzeigersinn, höchstens 180° je Bogen), andere Kurven als Polygon.
- **Bohrungen (BO)**: runde Durchgangsbohrungen. Sacklöcher werden gemeldet und
  nicht ausgegeben.
- **Werkstoff**: Eigenschaft *Werkstoff*, *SteelGrade* oder *Grade*, sonst das am
  Teil gesetzte Material, sonst ein Kürzel im Namen (z. B. *Lasche S355*), sonst
  S235JR. **Gewicht** je Meter aus der Dichte des Materials (sonst 7,85 kg/dm³,
  Aluminium 2,70).
- **Stückzahl**: mehrere Links auf dasselbe Teil ergeben eine Datei mit dieser
  Stückzahl.
- Gebogene Teile, Stufen, Fasen und Senkungen werden abgelehnt (vorher abwickeln).

### <img src="icons/NcNumber.svg" width="20"> Nummerierung

Bleche auswählen und **Nummerierung** aufrufen (neben dem DSTV-NC-Export). Im
Aufgabenfenster wählst du, wie nummeriert wird und was für „gleiches Teil“ zählt.
Gleiche Teile bekommen dieselbe Positionsnummer (wie die Positionsnummern in Tekla
Structures), verschiedene Teile verschiedene. Die Nummer steht als Eigenschaft
*Aet Position* am Bauteil (bei Links am Original) und bleibt im Dokument erhalten.
Der DSTV-NC-Export schreibt sie als Position in die Datei und fasst Teile mit
derselben Nummer zu einer Datei mit Stückzahl zusammen.

![Nummerierung](docs/images/nc-numbering.png)

- **Mit vorhandenen Nummern vergleichen** (Vorgabe): unveränderte Teile behalten
  ihre Nummer; ein neues Teil, das einem nummerierten gleicht, bekommt dessen
  Nummer; ein geändertes Teil bekommt die Nummer eines gleichen Teils, sonst eine
  neue.
- **Alles neu nummerieren**: alle ausgewählten Teile werden neu vergeben (ab der
  Startnummer). Vorhandene Nummern dieser Teile gehen verloren.
- **Vorhandene Nummern belassen**: Teile mit Nummer bleiben unberührt, Teile ohne
  Nummer bekommen neue Nummern (untereinander gleiche dieselbe), auch wenn sie
  einem nummerierten Teil gleichen.
- **Gleich, wenn übereinstimmen**: Abmessungen, Außen-/Innenkonturen, Bohrungen
  und Sacklöcher, Werkstoff. Dazu die **Toleranz** (Vorgabe 0,05 mm), ein
  **Vorsatz** (z. B. *P* ergibt P1, P2 …) und die **erste Nummer**. Die Lage im
  Raum und die Drehung in der Blechebene spielen keine Rolle. Auch gewendete Bleche
  (Spiegelbild) sind dasselbe Teil, weil sie sich durch Drehen zur Deckung
  bringen lassen (bei Sacklöchern zählt, auf welcher Seite sie liegen).
- Neue Nummern sind die höchste je vergebene plus 1 (im Dokument gemerkt). Frei gewordene Nummern, auch gelöschter Teile, werden ohne die Option *Frei gewordene Nummern wieder vergeben*
  nicht wieder vergeben. Hat sich ein Teil seit der Nummerierung geändert, meldet
  der NC-Export das.

**Baugruppen**: Sind *Assembly*-Objekte oder *Part*-Container ausgewählt, bekommen
auch sie eine Positionsnummer (Eigenschaft *Aet Assembly Position*), in einem
eigenen Nummernkreis mit eigenem Vorsatz (Vorgabe *B*: B1, B2 …).

- Gleich sind zwei Baugruppen, wenn ihre Körper nach Verschieben und Drehen
  deckungsgleich liegen: gleiche Teile, gleiche Anzahl, gleiche Lage zueinander,
  gleicher Werkstoff (abwählbar). Spiegelbilder sind verschieden.
- Garnituren, Schrauben (Fasteners) und unsichtbare Objekte bekommen keine Nummer
  und zählen beim Vergleich nicht. Bohrungen zählen, soweit sie in der Geometrie
  der Teile stecken (Garnitur-Bohrungen bei PartDesign-Bodies).
- Unterbaugruppen (*Assembly* in Assembly) bekommen eigene Nummern.
- Die Teile darin werden mit nummeriert (abwählbar). Teile, die keine ebenen
  Bleche sind (z. B. Profile), bekommen keine Teilenummer, zählen aber beim
  Vergleich der Baugruppen.
- Die drei Vorgehen gelten auch für Baugruppen. Der NC-Export verwendet nur die
  Teilenummern.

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
