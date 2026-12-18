# Lifting Tee FEA

A small finite element toolkit built to check an existing steel lifting tee: a tee bolted down to a cofferdam wall, with shackle holes in the stem. It covers the whole job: geometry and mesh, elastic analysis, elastic-plastic load-up to collapse, stress heat maps, and the dimensioned drawing.

The tee itself: 45" long, 7-1/8" flange, 6-1/8" tall, 5/8" stem and flange, 11/16" rolled fillet. It has nine 1-3/8" shackle holes with 2" clear to the top of the stem, and seven 1" SAE Grade 5 bolts. Dimensions marked ± on the drawing were scaled from photos and haven't been verified.

## What each script does

| Script | Purpose |
|---|---|
| `src/mesh.py` | Builds the 3D tee in Gmsh (fillets, all holes) and writes `mesh.npz` (linear tets; the solver raises them to quadratic). |
| `src/solve_elastic.py` | Linear elastic analysis of the whole tee with scikit-fem (quadratic tets). Handles shackle pin bearing, the sideways pull from the shackle ear, bolt springs, and the flange lifting off its seat (contact found by an active-set loop). |
| `src/plastic.py` | The author's own elastic-plastic solver: 10-node tets, von Mises (J2) plasticity with radial return and consistent tangent, Newton iterations, contact. Models one end of the tee and raises the load until it collapses. |
| `src/post_regions.py` | Prints peak stresses by region (stem base, around the pin, flange, at the bolt holes). |
| `src/plot_single_hole.py`, `src/plot_two_point.py`, `src/sheet_two_point.py` | Heat maps and the 11x17 result sheets. |
| `src/drawing_pdf.py` | The dimensioned shop-style drawing of the tee (PDF). |

## Running it

Needs Python 3.11 or later and the packages in `requirements.txt` (`pip install -r requirements.txt`). On Linux, Gmsh also needs `libglu1-mesa`, `libxcursor1`, `libxinerama1`, `libxft2` and `libxrender1`.

Run from a working folder:

```
python3 src/mesh.py                                # -> mesh.npz
python3 src/solve_elastic.py 60 6750 2+42          # sling angle, vertical lb per hole, hole x-positions joined by '+'
python3 src/solve_elastic.py 60 13500 2 23.5 42    # three separate single-hole cases
python3 src/plastic.py 1 60 6750 36 1,2,3,4,4.5,5  # end (1 or 9), angle, service lb, Fy ksi, load multipliers
python3 src/plastic.py 1 60 6750 36 1 elastic      # same model, elastic only (for checking)
python3 src/plot_two_point.py 60 res_60_2+42_6750.npz
python3 src/sheet_two_point.py                      # needs pl_1_60_36.json and pl_9_60_36.json
```

Hole positions from End A: 2, 6, 10, 13, 23.5, 28, 32.5, 36.5 and 42 in. Bolts: B1 to B3 sit 2.5" toward the grating side at x = 2.5, 19 and 31; B4 to B7 sit 1.75" toward the other side at x = 2.5, 11, 27 and 36.

Run times on a 2-core, 7 GB machine: about 3 to 8 minutes per elastic case, and 15 to 25 minutes per plastic load-up. The direct solver is the main memory cost, so run one job at a time.

## Model assumptions

- Units are lb and inches. Steel: E = 29,000 ksi, ν = 0.3.
- The sling pulls across the tee, toward the grating side. Its angle is measured from horizontal.
- The shackle pin bears on the top half of the hole with a cosine-distributed pressure. The sideways component is applied as pressure from the shackle ear on the stem face around the hole.
- The flange rests on a rigid flat plate and can lift off (compression-only penalty contact).
- Bolts are snug, with no pretension. Each is a 6,000 kip/in vertical spring spread over a 2-1/2" washer. The bolt-hole walls take the horizontal load in bearing, which produces artificial stress peaks at the bolt holes; those peaks are ignored.
- Plasticity is elastic-perfectly plastic, with a tiny hardening term (E/1000) to help convergence. Collapse load uses the twice-elastic-slope method on load versus sway at the top of the stem.
- This problem scales exactly with yield stress: the Grade 50 response equals the Fy = 36 ksi response with load and displacement both multiplied by 50/36.

## Checks that were run

- The plastic solver, run elastically, matched the whole-tee scikit-fem model: sway within 2%, bolt forces within 3 to 7%.
- The bolt forces minus the bearing under the flange add up to the applied vertical load in every case.

## Status

This is a preliminary engineering tool, not verified commercial software. Before results go into a sealed calculation, confirm the governing cases in a QA'd package such as ANSYS or Abaqus, or by hand calculation.
