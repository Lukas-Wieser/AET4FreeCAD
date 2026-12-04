# FreeCAD-Assembly-Tools (Prototyp 0.1)

Werkzeuge für den Assembly-Arbeitsbereich von FreeCAD 26.3: **DOF-Bindung**,
**Freiheitsgrade anzeigen**, **Rechteck-Anordnung**, **Radial-Anordnung** und
**Spiegeln**.

## DOF-Bindung im Überblick

Bindungen im Assembly-Arbeitsbereich, bei denen jeder Freiheitsgrad einzeln
gesperrt wird, ähnlich wie in Inventor. Mittelebenen, Ursprungspunkte und
Koordinatensysteme lassen sich verwenden, ohne dass das Modell überbestimmt wird.

## Installation

Den Ordner nach `%APPDATA%\FreeCAD\v26-3\Mod\FreeCAD-Assembly-Tools` kopieren
oder dort als Verknüpfung (Junction) einbinden:

```powershell
New-Item -ItemType Junction -Path "$env:APPDATA\FreeCAD\v26-3\Mod\FreeCAD-Assembly-Tools" -Target "<Pfad zu diesem Ordner>"
```

Danach FreeCAD neu starten. Im Arbeitsbereich **Assembly** erscheinen:

- Werkzeugleiste *Assembly Joints* (vor „Zahnstange-Ritzel“) und Aufgaben-Dialog
  unter *Randbedingungen*: **DOF-Bindung**, **Freiheitsgrade anzeigen**
- Werkzeugleiste *Assembly* (vor „Lösen“) und Aufgaben-Dialog unter *Einfügen*:
  **Rechteck-Anordnung**, **Radial-Anordnung**, **Spiegeln**
- alle fünf auch im Menü *Assembly*

## DOF-Bindung

1. Zwei Elemente aus zwei Bauteilen auswählen, mit Strg im Baum oder in der
   3D-Ansicht: Flächen, Kanten, Ecken, Ursprungsebenen, Ursprungspunkte oder
   lokale Koordinatensysteme.
   Das **erste** Element ist das Bezugssystem. An ihm erscheinen die Symbole.
2. **DOF-Bindung** klicken. Nichts bewegt sich, denn alle Werte werden aus der
   aktuellen Lage übernommen.
3. Freiheitsgrade sperren:
   - Haken bei Verschiebung X/Y/Z oder Drehung um X/Y/Z setzen, oder
   - in der 3D-Ansicht einen **grünen** Pfeil oder Ring anklicken.
   Ein **roter** Pfeil oder Ring ist gesperrt, ein Klick gibt ihn wieder frei.
   Ein **grauer** ist schon durch eine andere Bindung gesperrt und lässt sich
   nicht anklicken. So entsteht keine Überbestimmung.
4. Den Abstand je Achse eintragen. Ausdrücke sind möglich, zum Beispiel
   `=BaseShape.width / 2`.
5. Mit OK übernehmen. Mit Abbrechen wird alles rückgängig gemacht.

Richtungen: Standard sind die **Achsen von Bauteil 1**, also X/Y/Z wie beim
Modellieren. Alternativ die Achsen von Element 1, zum Beispiel die Normale einer
schrägen Fläche.

Drehsperren halten die Ausrichtung fest, die beim ersten Setzen bestand.
„Ausrichtung auf 90° runden“ macht daraus eine achsparallele Ausrichtung.

### Beispiel: Winkel mittig auf dem Kantblech

- Element 1: Kantblech › Origin › XZ-Ebene
- Element 2: Verstärkungswinkel › Origin › Ursprung
- Haken bei **Y**, Abstand **0 mm**

Ändern sich die Breite des Blechs oder die Länge des Winkels, bleibt der Winkel
mittig.

## Freiheitsgrade anzeigen

Einschalten und dann ein Bauteil auswählen. Angezeigt werden die
verbleibenden Freiheitsgrade: blaue Pfeile für Verschiebungen, orange Ringe für
Drehungen, dazu die Anzahl. Andere Bauteile gelten dabei als fest.

## Muster: Rechteck-Anordnung, Radial-Anordnung, Spiegeln

Werkzeugleiste *Assembly* (vor „Lösen“) und Aufgaben-Dialog unter *Einfügen*.

1. Befehl starten und das Bauteil auswählen, das kopiert werden soll. Es kann
   auch schon vorher ausgewählt sein.
2. Einstellungen wählen. Die Vorschau aktualisiert sich sofort.
   - **Rechteck:** Richtung 1 und 2 (±X/±Y/±Z der Baugruppe oder *aus
     Auswahl* = Kante oder Fläche), Anzahl inklusive Original, Abstand
   - **Radial:** Drehachse (X/Y/Z durch die Bauteilmitte oder *aus Auswahl*
     = Kante, Zylinderfläche oder Achse), Anzahl inklusive Original,
     Gesamtwinkel (360° = gleichmäßig rundum)
   - **Spiegeln:** Ebene (YZ/XZ/XY durch die Bauteilmitte oder *aus Auswahl* =
     ebene Fläche oder Ursprungsebene). Dabei entsteht ein **gespiegelter
     Körper** (Part-Spiegelung des Originals im Dokument) als eigenes Bauteil.
3. OK.

Jede Kopie ist ein **eigenes Bauteil** (Link auf das Original) und hängt mit
einer voll gesperrten DOF-Bindung am Original. Bewegt sich das Original, folgen
die Kopien. Diese Bindungen sind im Baum ausgeblendet. Ein Doppelklick auf das
Muster öffnet die Einstellungen wieder. Wird das Muster gelöscht, werden die
Kopien mitgelöscht.

Spiegeln: Die Ebene wird beim OK übernommen. Wird das Original später
verschoben, folgt die Kopie parallel mit. Für eine echte Spiegelung das Muster
öffnen und mit OK neu spiegeln.

## Kosten in „Masseeigenschaften“ (Std_MassProperties)

Der Dialog **Masseeigenschaften** bekommt unter *Physical Properties* den
Abschnitt **Cost**. Das gilt in allen Arbeitsbereichen. Angezeigt werden:

- **Kosten** = Masse [kg] × Preis pro kg, für alle ausgewählten Teile zusammen
- **Preis pro kg**, bei mehreren Teilen als Mittelwert nach Masse gewichtet
- bei mehreren Teilen eine Tabelle mit Teil, Material, Masse, Preis und Kosten
- ein Hinweis, wenn Teile keinen Preis haben. Diese Teile zählen dann nicht mit.

Der Preis kommt aus dem Material des Bauteils (`ShapeMaterial`): Im
Material-Editor das Modell **Costs** hinzufügen und bei **SpecificPrice** den
Preis pro kg eintragen. Ein PartDesign-Body zählt mit seinem Material. Bei
Baugruppen und App::Part wird jedes sichtbare Teil gezählt, auch mehrere Links
auf dasselbe Teil.

FreeCAD kennt keine Währungseinheit. Standard ist **€**. Eine andere Währung
lässt sich als Text-Parameter `Currency` unter
`BaseApp/Preferences/Mod/FreeCAD-Assembly-Tools` einstellen
(Werkzeuge › Parameter bearbeiten).

## Funktionsweise

Der Solver von FreeCAD (Ondsel/MbD) kennt nur feste Bindungstypen. Jede
DOF-Bindung legt deshalb verborgene Hilfsbindungen an. Sie müssen direkt in der
Gruppe *Joints* liegen, sonst findet der Solver sie nicht. Deshalb sind sie im
Baum ausgeblendet. Welche Freiheitsgrade gesperrt sind, steht in der
Beschreibung der DOF-Bindung (Spalte „Beschreibung“). Die Hilfsbindungen setzen
ihre Koordinatensysteme selbst:

| gesperrt | Solver-Bindung |
|---|---|
| alle 6 | Fest |
| Tx Ty Tz | Kugel |
| einzelne Verschiebung | Punkt in Ebene |
| 2 Drehungen | Parallel |
| 1 Drehung | Senkrecht |
| 3 Drehungen | Parallel + Senkrecht |

## Grenzen des Prototyps

- Die Prüfung auf doppelte Sperren berücksichtigt nur Bindungen **direkt
  zwischen denselben zwei Bauteilen**, keine Ketten über weitere Bauteile.
- Zahnrad-, Riemen-, Zahnstangen- und Schraubbindungen sowie einige
  Abstandsvarianten (Zylinder, Kreis) werden nicht ausgewertet. Sie erscheinen
  dann als „nicht ausgewertet“.
- Für Verschiebungssperren braucht Bauteil 1 irgendeine ebene Fläche und
  Bauteil 2 irgendeine Ecke. Der Solver erkennt den Typ „Punkt in Ebene“ nur
  daran.
- Die Hilfsbindungen nutzen die interne Joint-Klasse von FreeCAD. Eine
  künftige FreeCAD-Version kann das brechen.

## Lizenz

MIT, siehe [LICENSE](LICENSE). Das Add-on nutzt zur Laufzeit Module des
Assembly-Arbeitsbereichs von FreeCAD (LGPL-2.1-or-later), enthält aber keinen
Code daraus.
