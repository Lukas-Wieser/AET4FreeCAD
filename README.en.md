# AET4FreeCAD

[Deutsch](README.md) · **English**

**Advanced Engineering Tools for FreeCAD**: tools for the Assembly workbench of
**FreeCAD 26.3**, bolt assemblies and rivets for the Fasteners Workbench, and a
cost calculation in the *Mass Properties* dialog.

| | Tool | Function |
|---|---|---|
| <img src="icons/DofJoint.svg" width="32"> | **DOF Joint** | Lock each degree of freedom individually, similar to Inventor |
| <img src="icons/ShowDof.svg" width="32"> | **Show degrees of freedom** | Show the remaining degrees of freedom of a part |
| <img src="icons/PatternRect.svg" width="32"> | **Rectangular pattern** | Copy a part in one or two directions |
| <img src="icons/PatternRadial.svg" width="32"> | **Polar pattern** | Copy a part around an axis |
| <img src="icons/Mirror.svg" width="32"> | **Mirror** | Create a mirrored part at a plane |
| <img src="icons/Garnitur.svg" width="32"> | **Bolt assembly** | Bolt, washers and nut(s) with automatic length and holes |
| <img src="icons/DIN660.svg" width="32"> | **Rivets** | Round head rivets DIN 660 and blind rivets ISO 15977 / 15978 in the Fasteners Workbench |
| <img src="icons/Cost.svg" width="32"> | **Cost** | Material cost in the *Mass Properties* dialog |

Bolt assemblies and rivets need the **Fasteners Workbench** (Addon Manager).
Its files are not changed; AET4FreeCAD hooks in when it is loaded.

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
   - URL: `https://github.com/Lukas-Wieser/AET4FreeCAD`
   - Branch: `main`
3. Open *Tools › Addon Manager*, search for **AET4FreeCAD** and install it.
4. Restart FreeCAD.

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
    DOF Joint, Show degrees of freedom
  - toolbar *Assembly* and the task dialog under *Insert*:
    Rectangular pattern, Polar pattern, Mirror
  - all of them in the *Assembly* menu, plus *Insert bolt assembly*
- **Fasteners** workbench:
  - *Insert bolt assembly* in the *FS Commands* toolbar and the *Fasteners* menu
  - rivets as their own group *Rivets*

## <img src="icons/DofJoint.svg" width="24"> DOF Joint

![DOF Joint](docs/images/en/dof-joint.png)

1. Select two elements from two parts: face, edge, vertex, origin plane, origin
   point or coordinate system. The first one is the reference.
2. Click **DOF Joint**. Nothing moves, because the current position is taken over.
3. Lock degrees of freedom with the check boxes or by clicking the symbol in the 3D view:
   - **green** = free
   - **red** = locked
   - **grey** = already locked by another joint
4. Enter the offset per axis. Expressions are possible, e.g. `=BaseShape.width / 2`.

Because degrees of freedom that are already locked are grey and cannot be
selected, the assembly does not become overconstrained. Mid planes and origins
can be used directly as references, so a part can for example stay centred even
when dimensions change.

**Display**: a new DOF Joint is hidden. When shown in the tree (space bar), the
3D view shows the axis crosses of both elements (x red, y green, z blue) and a
dashed connecting line.

**Lost reference**: when the shape of a part changes (cut-out, hole, recompute
of a SheetMetal part), FreeCAD sometimes renames faces and vertices. AET4FreeCAD
remembers the position and shape of every referenced element and reattaches the
joints after recomputing. This works for DOF Joints and for the regular FreeCAD
joints (e.g. *Distance*). If an element cannot be found unambiguously, the
joint shows a **!** in the tree and the report view names the missing reference.
A part held by a DOF Joint then stays where it is instead of jumping away.
Select the elements again in the dialog.

## <img src="icons/ShowDof.svg" width="24"> Show degrees of freedom

Switch it on and select a part. Blue arrows show free translations, orange rings
free rotations, together with their number.

## <img src="icons/PatternRect.svg" width="24"> <img src="icons/PatternRadial.svg" width="24"> <img src="icons/Mirror.svg" width="24"> Patterns and mirror

![Rectangular pattern](docs/images/en/pattern.png)

Start the command, select the part, adjust the settings. The preview updates
immediately.

- **Rectangular**: two directions, each with count and spacing
- **Polar**: rotation axis, count and total angle
- **Mirror**: mirror plane. A separate mirrored body is created. If the original
  moves (e.g. because of a changed joint), it is mirrored again automatically
  after recomputing.

![Mirror](docs/images/en/mirror.png)

Every copy is a part of its own, i.e. a link to the original, and is fixed to the
original by a joint. Double-clicking the pattern opens its settings again.
Deleting the pattern deletes the copies too.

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
   edge). You can also start the command first and then click the face.
2. Click **Insert bolt assembly**. The dialog opens, every change is shown
   immediately:
   - **Position**: offset X/Y from the start point and rotation. **Place in 3D
     view** is active right away for a new bolt assembly: a crosshair follows the
     mouse over the face and shows the distances to the nearest face edges in ±x
     and ±y. It snaps to these **edge distances** (not to the X/Y values of the
     reference point), depending on the zoom level to
     50 / 25 / 10 / 5 / 2.5 / 1 / 0.5 / 0.25 / 0.1 / 0.05 / 0.01 mm. The current
     grid is shown next to the crosshair. Crosshair, ball and dimensions keep the
     same screen size at every zoom level. Zoomed far out, the values sit beyond
     the face edge so they do not overlap; zoomed in closely, they stay near the
     crosshair. A click takes the position, Esc cancels.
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
mirrored body; the original stays unchanged. Other parts (Part objects, links to
other files) are not changed; the bolt assembly then gets a hidden *Hole body*.
Deleting the bolt assembly (in the tree or in the 3D view) removes the holes from
all parts again, together with its joint and its copies.

If a hole changes face names, the affected joints are reattached automatically
(see *Lost reference* under DOF Joint).

**In the tree** the bolt assembly is a part (*Bolt assembly M12x45*) containing
*Bolt assembly data*, bolt, washers and nuts. **Double-clicking Bolt assembly
data** opens the dialog again. The context menu offers *Redetermine length*
(after changes to the plates) and *Reload reference*.

**In assemblies** the bolt assembly becomes a part of the assembly and is fixed to
the part of the face by a DOF Joint. If the plate moves, the bolt assembly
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

## Limitations

- The check for double locks only considers joints **directly between the same
  two parts**.
- Gear, belt, rack and screw joints are not considered in the degree of freedom
  analysis.
- DOF Joints internally use hidden standard FreeCAD joints, and the cost section
  hooks into a C++ dialog. A future FreeCAD version may break both.
- Bolt assembly: planar faces only. Length and clamped parts are not determined on
  every recompute, but when editing or via *Redetermine length*.
- If the same body is used several times, all instances get the hole (the body
  geometry is shared).
- Bolt assemblies and rivets hook into internal structures of the Fasteners
  Workbench. A future Fasteners version may break this.
- Documents with bolt assemblies or rivets also need AET4FreeCAD when opened.

## License

[MIT](LICENSE). The add-on uses modules of FreeCAD and the Fasteners Workbench
(both LGPL-2.1-or-later) at runtime, but contains no code from them.
