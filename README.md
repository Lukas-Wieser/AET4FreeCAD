# <img src="icons/AET.svg" width="40"> Advanced Engineering Tools

**English** · [Deutsch](README.de.md)

**Advanced Engineering Tools**: tools for the Assembly workbench of
**FreeCAD 26.3**, bolt assemblies and rivets for the Fasteners Workbench, and a
cost calculation in the *Mass Properties* dialog.

| | Tool | Function |
|---|---|---|
| <img src="icons/DofJoint.svg" width="32"> | **DoF Joint** | Lock each degree of freedom individually, similar to Inventor |
| <img src="icons/ShowDof.svg" width="32"> | **Show degrees of freedom** | Show the remaining degrees of freedom of a part |
| <img src="icons/PatternRect.svg" width="32"> | **Rectangular pattern** | Copy one or more parts in one or two directions |
| <img src="icons/PatternRadial.svg" width="32"> | **Polar pattern** | Copy one or more parts around an axis |
| <img src="icons/Mirror.svg" width="32"> | **Mirror** | Mirror one or more parts at a plane |
| <img src="icons/Garnitur.svg" width="32"> | **Bolt assembly** | Bolt, washers and nut(s) with automatic length and holes |
| <img src="icons/DIN660.svg" width="32"> | **Rivets** | Round head rivets DIN 660 and blind rivets ISO 15977 / 15978 in the Fasteners Workbench |
| <img src="icons/Cost.svg" width="32"> | **Cost** | Material cost in the *Mass Properties* dialog |
| <img src="icons/NcExport.svg" width="32"> | **DSTV NC export** | Flat plates as DSTV NC file (.nc1) for cutting and drilling machines |
| <img src="icons/NcNumber.svg" width="32"> | **Numbering** | Position numbers for equal plates (geometry comparison), used by the NC export |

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

<details>
<summary>Manual (for development)</summary>

Link the folder into the Mod folder and restart FreeCAD:

```powershell
New-Item -ItemType Junction -Path "$env:APPDATA\FreeCAD\v26-3\Mod\AET4FreeCAD" -Target "<path to this folder>"
```

Tests without GUI: `freecadcmd.exe tests\test_garnitur.py`
</details>

Where the commands appear:

- **Assembly** workbench:
  - toolbar *Assembly Joints* and the task dialog under *Constraints*:
    DoF Joint, Show degrees of freedom
  - toolbar *Assembly* and the task dialog under *Insert*:
    Rectangular pattern, Polar pattern, Mirror
  - all of them in the *Assembly* menu, plus *Insert bolt assembly*
- **Fasteners** workbench:
  - *Insert bolt assembly* in the *FS Commands* toolbar and the *Fasteners* menu
  - rivets as their own group *Rivets*

## <img src="icons/DofJoint.svg" width="24"> DoF Joint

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

## <img src="icons/ShowDof.svg" width="24"> Show degrees of freedom

Switch it on and select a part. Blue arrows show free translations, orange rings
free rotations, together with their number.

## <img src="icons/PatternRect.svg" width="24"> <img src="icons/PatternRadial.svg" width="24"> <img src="icons/Mirror.svg" width="24"> Patterns and mirror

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
  through the centre. A separate mirrored body is created. If the original
  moves (e.g. because of a changed joint), it is mirrored again automatically
  after recomputing.

![Mirror](docs/images/en/mirror.png)

Every copy is a part of its own, i.e. a link to the original, and is fixed to the
original by a joint. Each part gets a pattern of its own in the tree.
Double-clicking the pattern opens its settings again, together with the patterns
of all parts that were created with it.
Deleting the pattern deletes the copies too.

**In the tree** the original and its copies sit in one group, e.g. *Bracket (4×)*;
the copies are called *Bracket 002*, *Bracket 003* ... When the last pattern is
deleted, the group is dissolved again.

**Display**: patterns and mirrors are hidden after creation. When shown, the 3D
view displays arrows in both directions with a dot per copy for the rectangular
pattern, the axis, an arc and dots for the polar pattern, and a semi-transparent
mirror plane for the mirror.

## <img src="icons/Garnitur.svg" width="24"> Bolt assembly

![Placing a bolt assembly](docs/images/en/bolt-assembly.png)

A bolt assembly (bolt, washers, nut, also a lock nut) is placed on a face. The
bolt length is determined automatically and the holes are cut into the clamped
parts.

1. Select a **planar face**. Optionally also a **vertex** (start point, otherwise
   the centre of the face) and an **edge** (x direction, otherwise the longest
   edge).
2. Click **Insert bolt assembly**. The dialog opens, every change is shown
   immediately:
   - **Position**: offset X/Y from the start point and rotation.
   - **Bolt pattern**: *Spacings X* and *Spacings Y* between the bolts,
     separated by spaces; `n*a` means n times the spacing a. `50 2*70` for
     example gives four bolts in a row, empty means one bolt in this direction.
     *Centred on reference point* centres the pattern on the position. Every bolt
     gets its own length (with different grip lengths the name shows e.g.
     `M12x40/45`) and its own hole.
   - **Bolt**: type, diameter and minimum protrusion beyond the last nut. The
     types are grouped like in the Fasteners toolbar (hex head, socket head, …).
   - **Search depth**: parts are searched up to this depth. The clamp ends at the
     last exit face within this depth; parts reaching beyond it do not count.
   - **Reverse direction**: head on the opposite side, nut at the selected face.
   - **Under the head / nut side**: washers and nuts in any order, each counted
     from the face.
   - **Hole**: clearance hole according to ISO 273 (fine, medium, coarse) as the
     default. The table below allows a different hole clearance **per clamped
     part**: another ISO 273 series or a clearance in mm
     (hole = nominal diameter + clearance).
3. **OK**. *Cancel* undoes everything.

**Length**: shortest standard length ≥ washers + grip length + washers/nuts +
protrusion. If there is none, the longest one is taken and the status shows a
warning.

**Holes**: in PartDesign bodies a feature *Hole (Bolt assembly …)* is added at the
tip of the body. It follows the bolt assembly and also cuts the holes of all
copies. **Mirrored parts** (from *Mirror*) get the hole directly in their
mirrored body; the original stays unchanged. **BIM parts** (Arch/BIM structures,
plates and other components with *Subtractions*) get one hidden *Holes (part)*
object in their Subtractions with the holes of all bolt assemblies that clamp them.
Other parts (Part objects, links to
other files) are not changed; the bolt assembly then gets a hidden *Hole body*.
Deleting the bolt assembly (in the tree or in the 3D view) removes the holes from
all parts again, together with its joint and its copies.

If a hole changes face names, the affected joints are reattached automatically.

**In the tree** the bolt assembly is a part (*Bolt assembly 1×M12x45 001*) containing
*Bolt assembly data*, bolt, washers and nuts. **Double-clicking Bolt assembly
data** opens the dialog again. The context menu offers *Redetermine length*
(after changes to the plates) and *Reload reference*.

In an assembly, all bolt assemblies and their copies sit in the group
**Fasteners**. Copies are numbered consecutively (*Plate 002*,
*Bolt assembly 1×M12x45 002* ...). If you rename an object yourself, your name is kept.

**Material**: a material on the bolt assembly (command *Material* or property
*Shape Material*) is passed on to bolt, washers and nuts. A material on the
**Fasteners** group is passed on to all bolt assemblies in it; single bolt
assemblies can still be set differently afterwards.

**Simplified display** (checkbox in the panel, property *Simplified* on the bolt
assembly or on the **Fasteners** group for all of them): simple solids instead of
Fasteners parts. Hex heads and nuts become hexagonal prisms, round heads
cylinders, countersunk heads cones, washers 12-sided prisms with a round hole; no
chamfers or thread. Heights and holes are taken from the Fasteners parts, so bolt
lengths and positions stay the same and the mass in the cost calculation stays
about the same (within a few percent for common types).

**In assemblies** the bolt assembly becomes a part of the assembly and is fixed to
the part of the face by a DoF Joint. If the plate moves, the bolt assembly
follows. When shown, this joint displays the bolt axis with rings at the top and
bottom of the clamped parts. To **multiply** it, use the *rectangular* or *polar
pattern* on the bolt assembly; the holes of the copies are created
automatically.

**Bolt assemblies on patterned or mirrored parts**: if a part that was copied
with a *pattern* or *Mirror* later gets a bolt assembly, every copy
automatically gets a matching bolt assembly (*… (copy name)* in the tree), at
the mirrored position for mirrors. The holes of the copies are combined with
those of the original: each hole is cut only once, even if original and copy
share the same counterpart. Changing the original bolt assembly or the pattern
updates the copies. This also works when a mirror is mirrored or patterned
again: the bolt assemblies of the copy come along. It can be switched off per
pattern with the property *Include Garnituren* or in the dialog with *Copy bolt
assemblies*.

![Bolt assemblies are patterned and mirrored too](docs/images/en/bolt-assembly-pattern.png)

Bolts, nuts and washers are regular Fasteners objects, so the Fasteners bill of
materials counts them.

## <img src="icons/DIN660.svg" width="24"> Rivets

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

## <img src="icons/Cost.svg" width="24"> Cost in "Mass Properties"

![Cost section](docs/images/kosten.png)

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

## <img src="icons/NcExport.svg" width="24"> DSTV NC export

Select one or more flat plates (also links in an assembly or SheetMetal unfolds)
and run **DSTV NC export** (*File* menu, Assembly and Sheet Metal toolbars). One
`.nc1` file is written per part; for several parts you choose a folder.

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
- Bent parts, steps, chamfers and countersinks are rejected (unfold first).

### <img src="icons/NcNumber.svg" width="20"> Numbering

Select plates and run **Numbering** (next to DSTV NC export). In the task panel you
choose how to number and what counts as the same part. Equal parts get the same
position number (like position numbers in Tekla Structures), different parts get
different ones. The number is stored as the property *Aet Position* on the part
(on the original for links) and stays in the document. The DSTV NC export writes
it as the position in the file and merges parts with the same number into one file
with a quantity.

![Numbering](docs/images/en/nc-numbering.png)

- **Compare with existing numbers** (default): unchanged parts keep their number;
  a new part equal to a numbered one gets its number; a changed part gets the
  number of an equal part, otherwise a new one.
- **Renumber everything**: all selected parts are numbered again (from the first
  number). Existing numbers of these parts are lost.
- **Keep existing numbers**: parts with a number stay untouched, parts without one
  get new numbers (equal ones share one), even if they equal a numbered part.
- **Equal if these match**: dimensions, outer/inner contours, holes and blind
  holes, grade. Plus the **tolerance** (default 0.05 mm), a **prefix** (e.g. *P*
  gives P1, P2 …) and the **first number**. Position in space and rotation within
  the plate plane do not matter. A plate turned over
  (mirror image) is the same part too, since rotating it makes it coincide (with
  blind holes the side they are on counts).
- New numbers are the highest number ever assigned plus 1 (remembered in the document). Freed numbers, also of deleted parts, are not reused unless you tick
  *Reuse freed numbers* (then the smallest free number is taken first).
  If a part has changed since numbering, the NC export reports it.

**Assemblies**: if *Assembly* objects or *Part* containers are selected, they get a
position number too (property *Aet Assembly Position*), in a separate number range
with its own prefix (default *B*: B1, B2 …).

- Two assemblies are equal if their solids coincide after moving and rotating:
  same parts, same count, same arrangement, same grade (optional). Mirror images
  are different.
- Bolt assemblies, fasteners and invisible objects get no number and are ignored
  in the comparison. Holes count as far as they are part of the part geometry
  (holes of bolt assemblies in PartDesign bodies).
- Subassemblies (*Assembly* inside an assembly) get their own numbers.
- The parts inside are numbered too (optional). Parts that are not flat plates
  (e.g. profiles) get no part number but still count when comparing assemblies.
- The three procedures apply to assemblies as well. The NC export only uses part
  numbers.
## Support the project

If this project is useful to you, you can support its development: 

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
