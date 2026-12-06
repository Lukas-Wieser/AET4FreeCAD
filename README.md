# AET4FreeCAD

**Advanced Engineering Tools for FreeCAD**: Werkzeuge für den
Assembly-Arbeitsbereich von **FreeCAD 26.3**, Schraubengarnituren und Nieten für
die Fasteners Workbench und eine Kostenberechnung im Dialog *Masseeigenschaften*.

| | Werkzeug | Funktion |
|---|---|---|
| <img src="icons/DofJoint.svg" width="32"> | **DOF-Bindung** | Jeden Freiheitsgrad einzeln sperren, ähnlich wie in Inventor |
| <img src="icons/ShowDof.svg" width="32"> | **Freiheitsgrade anzeigen** | Verbleibende Freiheitsgrade eines Bauteils anzeigen |
| <img src="icons/PatternRect.svg" width="32"> | **Rechteck-Anordnung** | Bauteil in einer oder zwei Richtungen vervielfältigen |
| <img src="icons/PatternRadial.svg" width="32"> | **Radial-Anordnung** | Bauteil um eine Achse vervielfältigen |
| <img src="icons/Mirror.svg" width="32"> | **Spiegeln** | Gespiegeltes Bauteil an einer Ebene erzeugen |
| <img src="icons/Garnitur.svg" width="32"> | **Garnitur** | Schraube, Scheiben und Mutter(n) mit automatischer Länge und Bohrungen |
| <img src="icons/DIN660.svg" width="32"> | **Nieten** | Halbrundniete DIN 660 und Blindniete ISO 15977 / 15978 in der Fasteners Workbench |
| <img src="icons/Cost.svg" width="32"> | **Kosten** | Materialkosten im Dialog *Masseeigenschaften* |

Garnitur und Nieten brauchen die **Fasteners Workbench** (Addon-Manager).
Deren Dateien werden nicht verändert; AET4FreeCAD hängt sich beim Laden ein.

## Installation

Am einfachsten über den **Addon-Manager** mit einem benutzerdefinierten
Repository. So kommen Updates automatisch über den Addon-Manager.

1. *Bearbeiten › Einstellungen › Addon-Manager* öffnen.
2. Unter **Benutzerdefinierte Repositorien** auf **+** klicken und eintragen:
   - URL: `https://github.com/Lukas-Wieser/AET4FreeCAD`
   - Branch: `main`
3. *Werkzeuge › Addon-Manager* öffnen, **AET4FreeCAD** suchen und
   installieren.
4. FreeCAD neu starten.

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
    DOF-Bindung, Freiheitsgrade anzeigen
  - Werkzeugleiste *Assembly* und Aufgaben-Dialog unter *Einfügen*:
    Rechteck-Anordnung, Radial-Anordnung, Spiegeln
  - alle im Menü *Assembly*, dazu *Garnitur einfügen*
- Arbeitsbereich **Fasteners**:
  - *Garnitur einfügen* in der Werkzeugleiste *FS Funktionen* (FS Commands) und im Menü *Fasteners*
  - Nieten als eigene Gruppe *Nieten*

## <img src="icons/DofJoint.svg" width="24"> DOF-Bindung

![DOF-Bindung](docs/images/dof-bindung.png)

1. Zwei Elemente aus zwei Bauteilen auswählen: Fläche, Kante, Ecke,
   Ursprungsebene, Ursprungspunkt oder Koordinatensystem. Das erste ist der Bezug.
2. **DOF-Bindung** klicken. Nichts bewegt sich, weil die aktuelle Lage übernommen wird.
3. Freiheitsgrade sperren, per Haken oder Klick auf das Symbol in der 3D-Ansicht:
   - **grün** = frei
   - **rot** = gesperrt
   - **grau** = schon durch eine andere Bindung gesperrt
4. Den Abstand je Achse eintragen. Ausdrücke sind möglich, z. B. `=BaseShape.width / 2`.

Weil schon gesperrte Freiheitsgrade grau und nicht wählbar sind, entsteht keine
Überbestimmung. Mittelebenen und Ursprünge lassen sich direkt als Bezug nutzen.
Ein Teil kann so zum Beispiel mittig bleiben, auch wenn sich die Maße ändern.

**Anzeige**: Nach dem Erstellen ist die DOF-Bindung ausgeblendet. Blendet man sie
im Baum ein (Leertaste), zeigt die 3D-Ansicht die Achsenkreuze beider Elemente
(x rot, y grün, z blau) und eine gestrichelte Verbindungslinie.

**Bezug verloren**: Ändert sich die Form eines Teils (Ausschnitt, Bohrung,
Neuberechnung eines SheetMetal-Teils), vergibt FreeCAD Flächen- und Eckennamen
manchmal neu. AET4FreeCAD merkt sich zu jedem Bezug Lage und Form des Elements
und hängt Bindungen nach dem Neuberechnen selbst um. Das gilt für DOF-Bindungen und
für die normalen FreeCAD-Bindungen (z. B. *Distance*). Lässt sich ein Element
nicht eindeutig wiederfinden, steht im Baum ein **!** an der Bindung, und das
Ausgabefenster nennt den fehlenden Bezug. Bei einer DOF-Bindung bleibt das
Bauteil dann an seiner Stelle, statt wegzuspringen. Im Dialog die Elemente neu wählen.

## <img src="icons/ShowDof.svg" width="24"> Freiheitsgrade anzeigen

Einschalten und ein Bauteil auswählen. Blaue Pfeile zeigen freie
Verschiebungen, orange Ringe freie Drehungen, dazu kommt die Anzahl.

## <img src="icons/PatternRect.svg" width="24"> <img src="icons/PatternRadial.svg" width="24"> <img src="icons/Mirror.svg" width="24"> Anordnen und Spiegeln

![Rechteck-Anordnung](docs/images/anordnen.png)

Befehl starten, Bauteil wählen, Einstellungen setzen. Die Vorschau
aktualisiert sich sofort.

- **Rechteck**: zwei Richtungen, jeweils Anzahl und Abstand
- **Radial**: Drehachse, Anzahl und Gesamtwinkel
- **Spiegeln**: Spiegelebene. Es entsteht ein eigener gespiegelter Körper. Bewegt
  sich das Original (z. B. durch eine geänderte Bindung), wird nach dem
  Neuberechnen automatisch neu gespiegelt.

![Spiegeln](docs/images/spiegeln.png)

Jede Kopie ist ein eigenes Bauteil, also ein Link auf das Original, und ist fest
an das Original gebunden. Ein Doppelklick auf das Muster öffnet die Einstellungen
wieder. Wird das Muster gelöscht, werden auch die Kopien gelöscht.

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
   Man kann auch zuerst den Befehl starten und dann die Fläche anklicken.
2. **Garnitur einfügen** klicken. Der Dialog öffnet sich, alle Änderungen
   werden sofort angezeigt:
   - **Position**: Versatz X/Y vom Startpunkt und Drehung. **In 3D-Ansicht
     platzieren** ist bei einer neuen Garnitur gleich aktiv: Ein Fadenkreuz folgt
     der Maus über die Fläche und zeigt die Abstände zu den nächsten
     Flächenkanten in ±x und ±y. Eingerastet wird auf diese **Kantenabstände**
     (nicht auf die X/Y-Werte des Bezugspunkts), je nach Zoomstufe auf
     50 / 25 / 10 / 5 / 2,5 / 1 / 0,5 / 0,25 / 0,1 / 0,05 / 0,01 mm. Das aktuelle
     Raster steht neben dem Fadenkreuz. Fadenkreuz, Kugel und
     Maßzahlen haben bei jeder Zoomstufe dieselbe Bildschirmgröße. Weit
     herausgezoomt stehen die Werte hinter dem Flächenrand, damit sie sich nicht
     überlagern. Stark hineingezoomt bleiben sie nahe am Fadenkreuz. Ein Klick
     übernimmt die Position, Esc bricht ab.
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
direkt in ihren gespiegelten Körper; das Original bleibt unverändert. Andere
Teile (Part-Objekte, Links in andere Dateien) werden nicht verändert; die
Garnitur bekommt dann einen ausgeblendeten *Bohrungskörper*. Beim Löschen der
Garnitur (im Baum oder in der 3D-Ansicht) verschwinden die Bohrungen in allen
Teilen wieder, ebenso ihre Bindung und ihre Kopien.

Ändert eine Bohrung Flächennamen, werden die betroffenen Bindungen automatisch
umgehängt (siehe *Bezug verloren* bei der DOF-Bindung).

**Im Baum** ist die Garnitur ein Bauteil (*Garnitur M12x45*) mit
*Garnitur-Daten*, Schraube, Scheiben und Muttern. Ein **Doppelklick auf
Garnitur-Daten** öffnet den Dialog wieder. Im Kontextmenü gibt es
*Länge neu ermitteln* (nach Änderungen an den Blechen) und *Bezug neu einlesen*.

**In Baugruppen** wird die Garnitur ein Bauteil der Baugruppe und mit einer
DOF-Bindung fest an das Bauteil der Fläche gebunden. Bewegt sich das Blech, folgt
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

## Grenzen

- Die Prüfung auf doppelte Sperren berücksichtigt nur Bindungen **direkt
  zwischen denselben zwei Bauteilen**.
- Zahnrad-, Riemen-, Zahnstangen- und Schraubbindungen werden bei der
  Freiheitsgrad-Auswertung nicht berücksichtigt.
- DOF-Bindungen nutzen intern versteckte Standard-Bindungen von FreeCAD, die
  Kosten-Rubrik hängt sich in einen C++-Dialog ein. Eine künftige
  FreeCAD-Version kann beides brechen.
- Garnitur: nur ebene Flächen. Länge und Klemmteile werden nicht bei jeder
  Neuberechnung ermittelt, sondern beim Bearbeiten bzw. per *Länge neu ermitteln*.
- Wird derselbe Body mehrfach verbaut, bekommen alle Exemplare die Bohrung
  (die Body-Geometrie ist gemeinsam).
- Garnitur und Nieten hängen sich in interne Strukturen der Fasteners
  Workbench ein. Eine künftige Fasteners-Version kann das brechen.
- Dokumente mit Garnituren oder Nieten brauchen AET4FreeCAD auch beim Öffnen.

## Lizenz

[MIT](LICENSE). Das Add-on nutzt zur Laufzeit Module von FreeCAD und der
Fasteners Workbench (beide LGPL-2.1-or-later), enthält aber keinen Code daraus.
