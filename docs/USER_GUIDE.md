# Kuzay Engineering FEA: user guide

Stress analysis of solid steel (or other metal) parts drawn in any CAD program and saved as a STEP file.

## 1. Getting your part out of CAD

- Save or export the part as **STEP** (`.step` or `.stp`). Any version (AP203, AP214, AP242) works. IGES and BREP files also open.
- Export **solid bodies**, not surfaces. If the app says "no solid bodies", the part isn't closed (watertight) in CAD.
- **Units don't matter.** The file records its units, and the app converts to the units you work in (inches or millimetres).
- **Axes:** the app uses the same X, Y and Z as your CAD model. Draw the part so "up" is +Z and loads are easier to enter. The little X/Y/Z triad in the corner of the 3D view shows the directions.
- Several bodies in one file (for example a plate welded to a tube) are **joined where they touch**, as if fully welded.
- **Loads or supports on part of a face:** split the face in CAD first (most programs have a "split face" or "imprint" tool), so the patch is its own face. For example, split the top of a base plate where a washer or a bearing pad sits. Bolt washers and shackle-ear rings are found automatically, so they don't need splitting.

## 2. The steps

1. **Open STEP** (toolbar). The part appears in grey.
2. **Material** (click it in the tree). Pick from the list or type your own E, ν, Fy, Fu and weight density.
3. **+ Support** and **+ Load** (toolbar). Each new item is selected in the tree. **Click faces in the 3D view** to apply it; click a face again to remove it. The faces of the selected item are shown in strong colour, other items' faces in a paler tint. Fill in the values in the panel below the tree.
4. **Solve** (toolbar, or F5). The mesh is made for you on the first solve. Progress shows in the Messages pane, and **Stop** cancels.
5. **Results** appear in the tree. Choose what to show, click the part to read values, and make a **PDF report**.
6. **Save** the study (`.feastudy`). One file holds the STEP geometry, the settings and the results.

**Mouse in the 3D view:** left-drag rotates, the wheel or right-drag zooms, and Shift+left-drag or middle-drag pans. A short click (no drag) picks a face. The view buttons (Iso, Front, Top and so on) are above the view.

## 3. Supports

| Support | What it does | Typical use |
|---|---|---|
| **Fixed** | Faces can't move at all | Welded or clamped end |
| **Roller / fixed directions** | Faces can't move in the ticked global directions (X, Y and/or Z) | Rollers, guides |
| **Frictionless** | Faces can't move through their surface but can slide along it | Symmetry planes, smooth bearing on a wall that can't lift off |
| **Bearing on rigid surface (can lift off)** | Faces press on a rigid surface but can **lift off** it | Base plate or flange sitting on concrete or steel. Combine with bolts. |
| **Bolt (snug, in a hole)** | Pick the **inside face of the bolt hole**. The head or nut bears on a washer ring at one end and works as a spring (A·E/grip, or your stiffness). It **only pulls**. With "takes shear" ticked, it also holds the hole wall sideways. | Anchor bolts, bolted connections |
| **Elastic support** | Springs spread over the faces, in force per length³ | Soil, rubber pads |

**Bolts:** one bolt item can cover many holes; just click them all. Each hole is reported separately (Bolt 1 #1, #2 ...). Holes split into two half-faces in CAD are recognized as one hole. Set "head / nut bears on" to the end of the hole where the head or nut is (for a plate bolted down, the top end).

**Make sure the part can't move freely.** A part only resting on a "bearing" support can still slide sideways or spin. Add bolts, or a roller, to stop that. If something is missing, the app says the part is "not held in place".

## 4. Loads

All forces are entered as **X, Y, Z components** in the global axes. The panel shows the resultant and its angle.

| Load | What it does |
|---|---|
| **Force** | A total force spread evenly over the area of the selected faces |
| **Pressure** | Pressure square to the faces. Positive pushes into the part. |
| **Pin / bearing load in a hole** | A pin or shackle pulling on the inside of a hole. The force is **per hole**. The part of the force square to the hole goes on the half of the hole facing the pull, heaviest in the middle (cosine distribution). The part along the hole (a sideways pull on a lifting lug) goes on as pressure from the shackle ear on a ring around the hole if you give the ring diameter, or as shear on the hole wall if you don't. |
| **Self weight** | The part's own weight from the material density |

**Sling at an angle:** for a sling tension T at angle θ from horizontal, the vertical part is T·sinθ and the horizontal part is T·cosθ. Example: 6,750 lb vertical per hole at 60° gives 6,750 / tan 60° = 3,897 lb horizontal. Enter `Z = 6750`, `Y = 3897` (whichever axis points the way the sling pulls).

## 5. Mesh

- **Mesh density** sets the overall element size relative to the size of the part. Medium suits most first runs.
- **Elements around holes** sets how many elements go around a full circle on holes and fillets.
- **Local refinement**: add one, click the faces of interest (a hole, a fillet), and give a smaller size.
- Elements are **10-node curved tetrahedra**. Aim for at least two elements through a plate's thickness where you care about stress.
- **Check convergence:** refine and solve again. If the peak stress you care about barely changes, the mesh is fine enough. If it keeps climbing at a sharp corner or at a support, it's a stress singularity, not a real number.

## 6. Analysis types

**Linear elastic:** stresses and deflections at your loads. Supports that can lift off and bolts that only pull are still handled properly. The analysis repeats until the contact pattern stops changing, which you'll see as "contact pass" lines in Messages.

**Elastic-plastic load-up to collapse:** all loads are multiplied by a **load factor** that's raised step by step. The material yields (von Mises, elastic-perfectly-plastic with a tiny hardening slope) and load redistributes until the part can't carry more. The collapse load factor is found by the **twice-elastic-slope method** on the load-deflection curve of a monitor point. That's the point that moves most, or one you choose. When a step overshoots the collapse point, the solver goes back and closes in with smaller steps. Results at load factor 1.0 (your loads) are always kept.

**Mesh matters for collapse.** Collapse loads come out too high on coarse meshes: about 10% high with only 2 elements through a plate's thickness, and a few percent with 4 or more. Typical results:

| Case | Coarse mesh | Medium | Fine |
|---|---|---|---|
| Plastic cantilever, against exact Mp/L | +11% (2 through depth) | +10% (3) | +9% (5) |
| 4" × ½" lug plate, weak-axis bending + tension | 1.57 | 1.48 | 1.44 |

(For the cantilever, part of the excess is real: the clamped end stops Poisson's contraction.) Always refine where the plastic strain plot shows yielding and solve again. If the collapse factor barely drops, the mesh is fine enough.

Enter a **required factor** (for example 5 for a 5:1 rigging check) to get a PASS or DOES NOT PASS.

This problem scales with yield: doubling Fy doubles the collapse load, so you can check a different grade without re-running.

## 7. Results

- **Show:** von Mises, principal stresses, Tresca, stress components, displacements, and plastic strain (for elastic-plastic runs).
- **Colour range:** "0 to yield" colours everything above Fy dark red, an easy way to see where the part yields.
- **Deflection scale:** "Auto" exaggerates the deflected shape so it's visible. The factor is shown above the view.
- **Load factor slider** (elastic-plastic runs): step through the load-up.
- The panel lists the **support reactions** (and checks they balance the loads), **bolt tensions**, and for elastic-plastic runs the **collapse factor**.
- **Nodal-averaged vs element stress:** the colour plot and "max" use stresses averaged at the nodes. The unaveraged element value is also listed. A big difference between them means the mesh is too coarse there.

## 8. Beam calculator (classical beam theory and AISC 360-16 checks)

For ordinary beams you don't need a 3D model. **File > Beam calculator** (or **Beam calculator** on the toolbar) opens a separate window that solves the beam with classical beam theory (no mesh) and checks steel members to **AISC 360-16**, LRFD or ASD.

**Inputs**

1. **Beam:** title, units (US: ft, kips, in; or metric: m, kN, mm) and length. Switching units converts every number already typed.
2. **Supports:** pin, roller or fixed, at any position from the left end. Simple spans, cantilevers, overhangs, fixed ends, propped cantilevers and continuous beams all work. Supports are taken as braced points.
3. **Loads:** point loads, point moments, uniform loads and varying (triangular or trapezoidal) loads over all or part of the beam. Enter **service** loads and mark each one **Dead** or **Live**. Loads are positive downward (negative = uplift); moments positive clockwise. The beam's own weight is added as dead load if ticked.
4. **Section:** I-beam/W shape, channel, tee, rectangular HSS, round HSS/pipe, solid rectangle or round bar, from plate dimensions (no fillets or corner radii). For rolled shapes tick **Use AISC Manual properties** and type the Table 1-1 values (A, Ix, Sx, Zx, Iy, ry, J, Cw, rts, ho, kdes). This matters for **rolled channels**: their sloping flanges make plate-size Iy about 25% too high, which is unconservative for lateral-torsional buckling. For HSS, use the design wall thickness (0.93 × nominal for ERW). **Welded (built-up)** I-shapes use φv = 0.90 in shear (G2.1(b)).
5. **Design check:** LRFD or ASD, and the load combinations as text, e.g. `1.4D; 1.2D + 1.6L` (LRFD) or `D; D + L` (ASD). Add your own (e.g. a lifting-device combination) the same way.
6. **Bracing:** at the supports only, at the supports plus listed points (for example `5, 10, 15`), or continuously (a deck on the compression flange; lateral-torsional buckling then doesn't apply). Note that a deck on the top flange doesn't brace the bottom flange where the moment is hogging.
7. **Bearing lengths** at supports and under point loads, for web local yielding and crippling (I-shapes and channels).
8. **Deflection limits:** live load L/360 and dead + live L/240 by default; cantilevers and overhangs are compared with 2L.

**Checks** (each with demand, capacity, ratio and the AISC section)

| Check | AISC 360-16 |
|---|---|
| Width-to-thickness classes | Table B4.1b |
| Flexure: yielding, lateral-torsional buckling (Lb, Cb by Eq. F1-1 per unbraced segment; Cb = 1 for an unbraced cantilever tip), flange and web local buckling | F2, F3, F4, F5 (I-shapes, compact/noncompact/slender webs), F2 channels, F7 rectangular HSS, F8 round HSS, F9 tees (flange or stem in compression), F11 solid bars |
| Shear | G2.1 (rolled I-shapes φ = 1.0), G2.1(b), G3 tees, G4 rectangular HSS, G5 round HSS |
| Concentrated forces on the web | J10.2 web local yielding, J10.3 web crippling, at supports and point loads |
| Deflection | live load and dead + live, per span and overhang |

Pick a combination above the diagrams to see its shear, moment and deflection; the governing one is shown first. **File > PDF report** makes a calculation sheet with the inputs, design basis, diagrams, reactions for every load case and combination, the full check table, method and limitations. Beams save as `.feabeam` files.

**Not covered:** axial load and combined forces (Chapter H), weak-axis bending, torsion, flange local bending under tension forces (J10.1), web compression buckling and panel zones, stiffeners, connections, fatigue, vibration and ponding. Shear deformation is ignored (the window warns when the span is under 8 times the depth). Aluminum, stainless steel and Custom sections get stresses and deflections but no AISC member check.

## 9. Updates

When the app starts it quietly checks GitHub (at most about once a day) for a newer version. If there is one, it shows what's new and asks:

- **Download**, **Later** or **Skip this version.** Nothing is downloaded unless you say so.
- Once downloaded and checked against its checksum, it asks again: **Install and restart** or **Not now**. Installing offers to save your study, closes the app, swaps in the new version and restarts it. Only the app's own files (`KuzayFEA.exe` and the `_internal` folder) are replaced; studies you keep in the same folder are left alone. If anything goes wrong, the old version is put back. A record is kept in `update_log.txt`.

You can check by hand with **Help > Check for updates**, and turn the automatic check on or off in the same menu. If the app folder is somewhere Windows protects (such as `C:\Program Files`), the app can't update itself: keep it in a folder like `C:\KuzayFEA` or your Documents.

## 10. Things it doesn't do (yet)

- No buckling, fatigue, fracture, or weld and bolt capacity checks. Check those by hand or code.
- No friction, no bolt pretension, and no contact between separate parts (touching bodies are welded together).
- Small displacements only. Very large deflections near collapse are indicative only.
- **It's a preliminary engineering tool, not verified commercial software.** Before results go into a sealed calculation, confirm the governing cases by hand calculation or in a QA'd program.
