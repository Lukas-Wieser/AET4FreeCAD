# FreeCAD-Assembly-Tools

Werkzeuge für den Assembly-Arbeitsbereich von **FreeCAD 26.3** und eine
Kostenberechnung im Dialog *Masseeigenschaften*.

| | Werkzeug | Funktion |
|---|---|---|
| <img src="icons/DofJoint.svg" width="32"> | **DOF-Bindung** | Jeden Freiheitsgrad einzeln sperren, ähnlich wie in Inventor |
| <img src="icons/ShowDof.svg" width="32"> | **Freiheitsgrade anzeigen** | Verbleibende Freiheitsgrade eines Bauteils anzeigen |
| <img src="icons/PatternRect.svg" width="32"> | **Rechteck-Anordnung** | Bauteil in einer oder zwei Richtungen vervielfältigen |
| <img src="icons/PatternRadial.svg" width="32"> | **Radial-Anordnung** | Bauteil um eine Achse vervielfältigen |
| <img src="icons/Mirror.svg" width="32"> | **Spiegeln** | Gespiegeltes Bauteil an einer Ebene erzeugen |
| <img src="icons/Cost.svg" width="32"> | **Kosten** | Materialkosten im Dialog *Masseeigenschaften* |

## Installation

Am einfachsten über den **Addon-Manager** mit einem benutzerdefinierten
Repository. So kommen Updates automatisch über den Addon-Manager.

1. *Bearbeiten › Einstellungen › Addon-Manager* öffnen.
2. Unter **Benutzerdefinierte Repositorien** auf **+** klicken und eintragen:
   - URL: `https://github.com/Lukas-Wieser/FreeCAD-Assembly-Tools`
   - Branch: `main`
3. *Werkzeuge › Addon-Manager* öffnen, **FreeCAD-Assembly-Tools** suchen und
   installieren.
4. FreeCAD neu starten.

<details>
<summary>Manuell (für die Entwicklung)</summary>

Den Ordner als Verknüpfung in den Mod-Ordner einbinden und FreeCAD neu starten:

```powershell
New-Item -ItemType Junction -Path "$env:APPDATA\FreeCAD\v26-3\Mod\FreeCAD-Assembly-Tools" -Target "<Pfad zu diesem Ordner>"
```
</details>

Wo die Befehle erscheinen, wenn der Arbeitsbereich **Assembly** aktiv ist:

- Werkzeugleiste *Assembly Joints* und Aufgaben-Dialog unter *Randbedingungen*:
  DOF-Bindung, Freiheitsgrade anzeigen
- Werkzeugleiste *Assembly* und Aufgaben-Dialog unter *Einfügen*:
  Rechteck-Anordnung, Radial-Anordnung, Spiegeln
- alle fünf auch im Menü *Assembly*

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

## <img src="icons/ShowDof.svg" width="24"> Freiheitsgrade anzeigen

Einschalten und ein Bauteil auswählen. Blaue Pfeile zeigen freie
Verschiebungen, orange Ringe freie Drehungen, dazu kommt die Anzahl.

## <img src="icons/PatternRect.svg" width="24"> <img src="icons/PatternRadial.svg" width="24"> <img src="icons/Mirror.svg" width="24"> Anordnen und Spiegeln

![Rechteck-Anordnung](docs/images/anordnen.png)

Befehl starten, Bauteil wählen, Einstellungen setzen. Die Vorschau
aktualisiert sich sofort.

- **Rechteck**: zwei Richtungen, jeweils Anzahl und Abstand
- **Radial**: Drehachse, Anzahl und Gesamtwinkel
- **Spiegeln**: Spiegelebene. Es entsteht ein eigener gespiegelter Körper.

Jede Kopie ist ein eigenes Bauteil, also ein Link auf das Original, und ist fest
an das Original gebunden. Ein Doppelklick auf das Muster öffnet die Einstellungen
wieder. Wird das Muster gelöscht, werden auch die Kopien gelöscht.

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
`BaseApp/Preferences/Mod/FreeCAD-Assembly-Tools` ein.

## Grenzen

- Die Prüfung auf doppelte Sperren berücksichtigt nur Bindungen **direkt
  zwischen denselben zwei Bauteilen**.
- Zahnrad-, Riemen-, Zahnstangen- und Schraubbindungen werden bei der
  Freiheitsgrad-Auswertung nicht berücksichtigt.
- DOF-Bindungen nutzen intern versteckte Standard-Bindungen von FreeCAD, die
  Kosten-Rubrik hängt sich in einen C++-Dialog ein. Eine künftige
  FreeCAD-Version kann beides brechen.

## Lizenz

[MIT](LICENSE). Das Add-on nutzt zur Laufzeit Module von FreeCAD
(LGPL-2.1-or-later), enthält aber keinen Code daraus.
