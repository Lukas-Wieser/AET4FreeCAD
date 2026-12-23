# Advanced Engineering Tools ![Logo](docs/images/icons/AET.svg)

**English** · [Deutsch](README.de.md)

**Advanced Engineering Tools**: some additional useful tools for the Assembly workbench of
**FreeCAD 26.3**, bolt assemblies and rivets for the Fasteners Workbench, and a
cost calculation in the *Mass Properties* dialog.

| | Tool | Function |
|---|---|---|
| ![DoF Joint](docs/images/icons/DofJoint.svg) | **DoF Joint** | Lock each degree of freedom individually, similar to Inventor |
| ![Show degrees of freedom](docs/images/icons/ShowDof.svg) | **Show degrees of freedom** | Show the remaining degrees of freedom of a part |
| ![Rectangular pattern](docs/images/icons/PatternRect.svg) | **Rectangular pattern** | Copy one or more parts in one or two directions |
| ![Polar pattern](docs/images/icons/PatternRadial.svg) | **Polar pattern** | Copy one or more parts around an axis |
| ![Mirror](docs/images/icons/Mirror.svg) | **Mirror** | Mirror one or more parts at a plane |
| ![Bolt assembly](docs/images/icons/Garnitur.svg) | **Bolt assembly** | Bolt, washers and nut(s) with automatic length and holes |
| ![Rivets](docs/images/icons/DIN660.svg) | **Rivets** | Round head rivets DIN 660 and blind rivets ISO 15977 / 15978 in the Fasteners Workbench |
| ![Cost](docs/images/icons/Cost.svg) | **Cost** | Material cost in the *Mass Properties* dialog |
| ![DSTV NC export](docs/images/icons/NcExport.svg) | **DSTV NC export** | Plates as DSTV NC file (.nc1) for cutting and drilling machines, bent sheets via their unfold |
| ![Numbering](docs/images/icons/NcNumber.svg) | **Numbering** | Position numbers for equal parts and assemblies (geometry comparison), used by the NC export |
| ![Create drawings](docs/images/icons/Drawings.svg) | **Create drawings** | Dimensioned TechDraw drawings of plates, bent parts (with flat pattern), profiles, weldments and assemblies |
| ![Select whole parts](docs/images/icons/SelectPart.svg) | **Select whole parts** | Switch: a click selects the whole part instead of a face, edge or vertex |

Bolt assemblies and rivets need the **Fasteners Workbench** (Addon Manager).
Its files are not changed; Advanced Engineering Tools hooks in when it is loaded.

**Language**: the user interface is available in German and English. It follows
the FreeCAD language (*Edit › Preferences › General › Language*, then restart
FreeCAD). Any other language gets English. A further language is one file
`i18n/<code>.json` (template: `i18n/en.json`); `python tests/check_i18n.py`
reports missing texts.

## Installation

The easiest way is the **Addon Manager** with a custom repository. Updates then
arrive through the Addon Manager.

1. Open *Edit › Preferences › Addon Manager*.
2. Under **Custom repositories** click **+** and enter:
   - URL: `https://github.com/Lukas-Wieser/Advanced-Engineering-Tools`
   - Branch: `main`
3. Open *Tools › Addon Manager*, search for **Advanced Engineering Tools** and install it.
4. Restart FreeCAD.

**Fasteners Workbench**: install it via the Addon Manager as well; bolt
assemblies and rivets need it. Advanced Engineering Tools hooks into internal structures of the
Fasteners Workbench, so **after every Fasteners update** check that bolt
assemblies and rivets still work. If not, update Advanced Engineering Tools or reinstall it
(Addon Manager) and restart FreeCAD.

**Files from version 0.8.2 or older** must be converted once before opening them,
otherwise their joints, patterns and bolt assemblies do not work:
`python tools/migrate_document.py model.FCStd`, or run the script as a macro in
FreeCAD. The original is kept as a copy.

### Manual (for development)

Link the folder into the Mod folder and restart FreeCAD:

```powershell
New-Item -ItemType Junction -Path "$env:APPDATA\FreeCAD\v26-3\Mod\AET4FreeCAD" -Target "<path to this folder>"
```

Tests without GUI: `freecadcmd.exe tests\test_garnitur.py` and `tests\test_drawings.py`

Where the commands appear:

- **Assembly** workbench:
  - at the end of the toolbar *Assembly Joints*, after the separator: Select whole
    parts, DoF Joint, Show degrees of freedom, Rectangular and Polar pattern, Mirror,
    Numbering, DSTV NC export, Create drawings
  - task dialog: DoF commands under *Constraints*, patterns and mirror under *Insert*
  - *Assembly* menu: all except Numbering, NC export and drawings, plus *Insert bolt assembly*
- **File** menu: Numbering, DSTV NC export and Create drawings; all are also in the
  *Sheet Metal* toolbar
- **Fasteners** workbench:
  - *Insert bolt assembly* in the *FS Commands* toolbar and the *Fasteners* menu
  - rivets as their own group *Rivets*

## DoF Joint ![DoF Joint](docs/images/icons/DofJoint.svg)

![DoF Joint](docs/images/en/dof-joint.png)

1. Select two elements from two parts: face, edge, vertex, origin plane, origin
   point or coordinate system. The first one is the reference.
2. Click **DoF Joint**. Nothing moves, because the current position is taken over.
3. Lock degrees of freedom with the check boxes or by clicking the symbol in the 3D view:
   - **green** = free
   - **red** = locked
   - **grey** = already locked by another joint
4. Enter the offset per axis. Expressions are possible, e.g. `=BaseShape.width / 2`.

Because degrees of freedom that are already locked are grey and cannot be
selected, the assembly does not become overconstrained. Mid planes and origins
can be used directly as references, so a part can for example stay centred even
when dimensions change.

## Show degrees of freedom ![Show degrees of freedom](docs/images/icons/ShowDof.svg)

Switch it on and select a part. Blue arrows show free translations, orange rings
free rotations, together with their number.

## Select whole parts ![Select whole parts](docs/images/icons/SelectPart.svg)

Switch in the Assembly toolbar, first icon of the add-on. While it is on, a click in
the 3D view selects the whole part of the assembly; Ctrl+click adds or removes parts.
The setting is remembered. It only works in the Assembly workbench; while a task
panel is open (e.g. when creating a joint), faces, edges and vertices stay selectable.

## Patterns and mirror ![Rectangular pattern](docs/images/icons/PatternRect.svg) ![Polar pattern](docs/images/icons/PatternRadial.svg) ![Mirror](docs/images/icons/Mirror.svg)

![Rectangular pattern](docs/images/en/pattern.png)

Start the command, select one or more parts, adjust the settings. The preview
updates immediately. Parts selected beforehand are taken over; further parts are
added by clicking them (for *Mirror* with *Add parts*) and removed again with
*Remove part*. All parts share the same settings, and an axis or plane "through
the part centre" goes through the common centre of all parts, so the group is
rotated or mirrored as a whole.

- **Rectangular**: two directions, each with count and spacing
- **Polar**: rotation axis, count and total angle
- **Mirror**: mirror plane. Once the parts are chosen, the dialog waits for the
  mirror plane (a planar face or a plane); until then the preview uses the plane
  through the centre. A separate mirrored body is created.

If the original moves (e.g. because of a changed joint), patterns and mirrors are
updated automatically after recomputing.

![Mirror](docs/images/en/mirror.png)

Every copy is a part of its own, i.e. a link to the original, and is fixed to the
original by a joint. Each part gets a pattern of its own in the tree.
Double-clicking the pattern opens its settings again, together with the patterns
of all parts that were created with it.
Deleting the pattern deletes the copies too.

**In the tree** the original and its copies sit in one group, e.g. *Bracket (4×)*;
the copies have the same name as the original. When the last pattern is deleted,
the group is dissolved again.

**Names of copies**: suffixes can be turned on under *Edit › Preferences › AET*
(off by default). The copies are then called *Bracket 002*, *Bracket 003* ...

**Display**: patterns and mirrors are hidden after creation. When shown, the 3D
view displays arrows in both directions with a dot per copy for the rectangular
pattern, the axis, an arc and dots for the polar pattern, and a semi-transparent
mirror plane for the mirror.

## Bolt assembly ![Bolt assembly](docs/images/icons/Garnitur.svg)

![Placing a bolt assembly](docs/images/en/bolt-assembly.png)

Places bolt, washers and nut(s) on a face. The bolt length is determined
automatically and the holes are cut into the clamped parts.

1. Select a **planar face**, optionally a **vertex** (start point) and an **edge**
   (x direction).
2. Click **Insert bolt assembly** and set position, bolt pattern (`50 2*70` = four
   bolts in a row), bolt, washers/nuts and hole clearance. **Search depth** limits
   which parts are clamped.
3. **OK**, or *Cancel* to undo everything.

- **Edit:** double-click *Bolt assembly data*. After changes to the plates, run
  *Redetermine length* from the context menu.
- **Length warning:** if no standard length is long enough, the longest one is
  taken and the status warns.
- **Holes:** PartDesign bodies, mirrored parts and BIM parts get real holes. Other
  parts (Part objects, links to other files) are **not changed**; they only get a
  hidden *Hole body*. Deleting the bolt assembly removes its holes and copies.
- **Assemblies:** the bolt assembly is fixed to the plate and follows it. Use the
  patterns to multiply it. Patterned or mirrored parts get matching bolt
  assemblies automatically (can be switched off with *Copy bolt assemblies*).
- **Material** can be set per bolt assembly or on the **Fasteners** group.
  *Simplified* shows simple solids instead of Fasteners parts.
- Bolts, nuts and washers are regular Fasteners objects and appear in the
  Fasteners bill of materials.

![Bolt assemblies are patterned and mirrored too](docs/images/en/bolt-assembly-pattern.png)

## Rivets ![Rivets](docs/images/icons/DIN660.svg)

The Fasteners Workbench gets the group **Rivets**:

| Type | Description | Diameter | Lengths |
|---|---|---|---|
| DIN 660 | Round head rivet (solid rivet) | 1 – 8 mm | 2 – 40 mm |
| ISO 15977 | Blind rivet, open end, dome head (Al/St) | 2.4 – 6.4 mm | 4 – 30 mm |
| ISO 15978 | Blind rivet, open end, countersunk head 120° (Al/St) | 2.4 – 6.4 mm | 5 – 30 mm (incl. head) |

- As with screws: select the edge of a hole, then click the rivet. The diameter
  adapts to the hole.
- **Invert** and **Offset** only work (as with all Fasteners objects) when the
  rivet is attached to an edge (property *Base Object*). Inserted without a
  selected edge, they change nothing.
- Blind rivets are shown as the rivet sleeve as delivered (without mandrel).
- The dimensions are nominal values from common tables; check them against the
  standard or data sheet for critical applications. They are in `data/rivets/*.csv`.

## Cost in "Mass Properties" ![Cost](docs/images/icons/Cost.svg)

![Cost section](docs/images/en/cost.png)

The **Mass Properties** dialog (`Std_MassProperties`) gets the section **Cost**,
in all workbenches:

- **Cost** = mass × price per kg
- **Price per kg**, for several parts as an average weighted by mass
- for several parts a table with part, material, mass, price and cost
- a note about parts without a price

Enter the price in the **material editor**: add the model **Costs** to the
material and enter the price per kg in **SpecificPrice**. The default currency
is €. Set another one as the text parameter `Currency` under
`BaseApp/Preferences/Mod/AET4FreeCAD` (the old path
`.../Mod/FreeCAD-Assembly-Tools` is still read).

## DSTV NC export ![DSTV NC export](docs/images/icons/NcExport.svg)

Select one or more plates or an assembly and run **DSTV NC export** (*File* menu,
Assembly and Sheet Metal toolbars). One `.nc1` file is written per part; for several
parts you choose a folder. The file is named after the position number (e.g.
`1006.nc1`), otherwise after the part.

- **Orientation**: the position in space does not matter. The largest flat face is
  the view, X runs along the longer side of the smallest enclosing rectangle and
  follows the part's own axes where possible, so the file matches the model.
- **Outer contour (AK)** counter-clockwise, **inner contours (IK)** clockwise.
  Arcs are written as a signed radius on their start point (positive =
  counter-clockwise, at most 180° per arc); other curves as polygons.
- **Holes (BO)**: round through holes. Blind holes are reported and not written.
- **Grade**: property *Werkstoff*, *SteelGrade* or *Grade*, otherwise the
  material set on the part, otherwise a grade in the name (e.g. *Plate S355*),
  otherwise S235JR. **Weight** per metre from the material density (otherwise
  7.85 kg/dm³, aluminium 2.70).
- **Quantity**: several links to the same part become one file with that quantity.
- **Assemblies**: if one is selected, its parts are written with their quantity
  (without bolt assemblies, fasteners and hidden objects), not the assembly itself.
- **Without position numbers**: a warning appears before writing. Parts with the same
  name get separate files (`Plate.nc1`, `Plate_2.nc1`).
- **Bent sheets**: if the model has a SheetMetal unfold, it is written (for mirrored
  parts the original's). If it is missing, the export asks whether SheetMetal should
  create it (K-factor as in existing unfolds).
- Steps, chamfers and countersinks are rejected.

### Numbering ![Numbering](docs/images/icons/NcNumber.svg)

Run **Numbering** for the selection or for the whole model (parts are always
compared with the whole model). Equal parts get the same position number (as in
Tekla). It is stored as property *Aet Position* on the original and appended to the
label (*Tab [1003]*, can be switched off). The DSTV NC export uses it.

![Numbering](docs/images/en/nc-numbering.png)

- **Procedure:** compare with existing numbers (default), renumber everything, or
  keep existing numbers.
- **Equal parts:** dimensions, contours, holes and grade (selectable, with a
  tolerance). A rotated or turned-over plate is the same part.
- **Numbers:** parts from 1001, assemblies (*Assembly* or *Part*) from B1; first number
  and prefix can be set. Freed numbers are reused only if you tick that option.
- Bolt assemblies and fasteners are not numbered.
- **Bent parts and profiles** are compared by their whole solid; equal after
  rotating = same number, left/right parts stay different. An unfold has the
  number of its part.

## Create drawings ![Create drawings](docs/images/icons/Drawings.svg)

Select parts or assemblies (no selection: whole model) and run **Create drawings**.
Each part and assembly gets a TechDraw page in the group *Drawings* and a PDF file.
Sheet size and scale are chosen automatically.

![Drawing of a weldment](docs/images/en/drawing.png)

- **Plates:** overall sizes, hole spacing, holes, slots, cutouts and radii, with a hole
  table if there are many holes.
- **Changes:** regenerating a drawing marks changed dimensions, holes and texts with revision
  clouds (can be switched off). Opening a page tells you if the part has changed since.
- **Bent parts:** flat pattern with bend lines (color adjustable), direction, angle and radius, plus the
  bent views. The part's SheetMetal unfold is used; if it is missing, it can be created
  on the way.
- **Profiles:** I, U, L and T sections, hollow sections and round bars with length,
  holes, copes and mitres. Common rolled sections (IPE, HEA, HEB, HEM, UPE, UPN) are
  recognised by their cross-section.
- **Weldments and assemblies:** item numbers, parts list, position dimensions. An
  assembly without bolts whose parts touch is treated as a weldment and gets ISO 2553
  weld symbols (can be changed in the dialog). The
  welds are **proposed** from the contact faces and the throat only follows the rule in
  the settings: please check them, this is not a strength verification.
- **Settings** (in the dialog or *Edit › Preferences › AET › Drawings*): projection
  method (default third angle), sheet sizes, scales, chain or baseline dimensions,
  flange dimensions, angle value, content and position of labels, weld rules.
- **After changing the model** run the command again, the pages are replaced. Set the
  property *Aet Locked* to keep a page you edited by hand.

## Support the project

If this project is useful to you, you can support its development:
[Buy me a coffee](https://buymeacoffee.com/lukas.wieser)

<a href="https://buymeacoffee.com/lukas.wieser"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy Me a Coffee: support this project" height="48"></a>

## Limitations

- The check for double locks only considers joints **directly between the same
  two parts**.
- Gear, belt, rack and screw joints are not considered in the degree of freedom
  analysis.
- DoF Joints internally use hidden standard FreeCAD joints, and the cost section
  hooks into a C++ dialog. A future FreeCAD version may break both.
- Bolt assembly: planar faces only. Length and clamped parts are not determined on
  every recompute, but when editing or via *Redetermine length*.
- Drawings: blind holes, countersinks, chamfers and threads are not dimensioned. PDF
  needs the GUI.
- If the same body is used several times, all instances get the hole (the body
  geometry is shared).
- Bolt assemblies and rivets hook into internal structures of the Fasteners
  Workbench. A future Fasteners version may break this.
- Documents with bolt assemblies or rivets also need Advanced Engineering Tools when opened.
- Without Advanced Engineering Tools, copies, mirrored parts and DoF Joints still load and
  display correctly: the hidden joints are saved as standard FreeCAD joints and
  each mirrored shape as a plain, hidden solid. They can only be edited with
  Advanced Engineering Tools. Older files are converted when opened with version 0.6.0 or later.

## License

[MIT](LICENSE). The add-on uses modules of FreeCAD and the Fasteners Workbench
(both LGPL-2.1-or-later) at runtime, but contains no code from them.
