# Kuzay Engineering FEA

![Kuzay Engineering FEA](feaapp/assets/logo.png)

A Windows desktop app for stress analysis of solid parts. Draw the part in any CAD program, save it as a STEP file, open it here, click faces to put on supports and loads, and solve. The results show as colour plots in 3D and go into a PDF report.

- **Geometry:** STEP (also IGES and BREP), in any units. Several bodies in one file are welded together where they touch.
- **Supports:** fixed, rollers, frictionless and symmetry, bearing on a rigid surface that can lift off, snug bolts that only pull, and elastic (soil or pad) supports.
- **Loads:** forces, pressures, pin and shackle bearing loads in holes (cosine distribution, with the sideways pull from the shackle ear), and self weight.
- **Analysis:** linear elastic, and elastic-plastic load-up to collapse (von Mises, twice-elastic-slope collapse load, pass/fail against a required factor such as 5:1).
- **Elements:** 10-node quadratic tetrahedra, meshed with Gmsh and solved with the PARDISO direct solver.
- **Results:** stresses, displacements, plastic strain, support reactions with a load-balance check, bolt tensions, the load-deflection curve, and a PDF report.
- **Beam calculator:** for ordinary beams, a separate classical-beam-theory window (no 3D model, no mesh): simple spans, cantilevers, overhangs, fixed ends and continuous beams with point, moment, uniform and varying loads. It gives shear, moment and deflection diagrams, reactions, M·c/I and V·Q/(I·b) stresses and deflection checks, with its own PDF calculation sheet.

See **[docs/USER_GUIDE.md](docs/USER_GUIDE.md)** for how to use it. The same guide is under Help > How to use in the app.

## Installing on Windows

**Option A: the ready-to-run app (no Python needed).**
Go to **[Releases](https://github.com/kuzayengineering/FEA/releases)**, download **KuzayFEA-Windows.zip** from the latest release, unzip it to a folder you own (for example `C:\KuzayFEA`), and run `KuzayFEA.exe`. If Windows shows "Windows protected your PC", click **More info**, then **Run anyway**.

The app checks for new releases when it starts and **asks before downloading and before installing** them (Help > Check for updates does it on demand).

Test builds of every push are also under **Actions** (latest green **Test and build** run, **KuzayFEA-Windows** at the bottom).

**Option B: run from this folder.**
1. Install Python 3.11 or newer from [python.org](https://www.python.org/downloads/). Tick **"Add python.exe to PATH"**.
2. Download this repository (green **Code** button > **Download ZIP**) and unzip it.
3. Double-click **`Install.bat`**. It sets everything up, runs a self-check, and puts a **Kuzay FEA** shortcut on your desktop.
4. After that, start the app from the shortcut or from **`Start FEA.bat`**.

To check an install is working, run `KuzayFEA.exe --selftest` (or `Start FEA.bat --selftest`). It solves a small cantilever, compares it with beam theory, and writes the result to `feaapp_selftest.txt`.

## Example

**File > Open example > Lifting tee - two-point pick 60 deg** opens the lifting tee from the earlier study: a 45" tee bolted down to a cofferdam wall and picked at holes 1 and 9 with the sling at 60°. It has the flange seat (can lift off), all seven bolts, and the shackle loads. Press Solve.

## How the results have been checked

`tests/test_solver.py` runs automatically on every push. It compares the solver with:

| Check | Expected | Tolerance |
|---|---|---|
| Cantilever tip deflection and bending stress | Beam theory (with shear deflection) | 2% and 1% |
| Strip with a hole in tension | Kt = 2 + (1 - d/W)³ (Heywood) | 4% |
| Thick ring under internal pressure | Lamé hoop stress and bore growth | 3% and 2% |
| Plate bolted at both ends, lifted in the middle | Statics balance, equal bolt forces, prying, lift-off | exact / 2% |
| Bar pulled to collapse | Fy × A | 2% |
| Clamped cantilever to collapse | Mp/L; the app is about 10% high with 3 elements through the depth (see the user guide on mesh) | +0 to +12% |
| A part with no sideways support | Reported as "not held in place" | - |
| Save and reopen a study | Same results | - |

`tests/test_beam.py` checks the beam calculator against the AISC Manual beam-table formulas: simple span under uniform load (wL²/8, 5wL⁴/384EI), cantilever with a tip load, propped cantilever (3wL/8, wL²/8, 9wL²/128), fixed-fixed beam (wL²/12, wL²/24, wL⁴/384EI), two equal continuous spans (1.25wL interior reaction), end moment on a simple span, triangular load (wL²/9√3), an overhang with a partial load, metric units, self weight, and unit switching. Reactions and fixed-end moments match exactly; peak moments and deflections match to within 0.01% (0.2% for the propped-cantilever deflection, where the table rounds its coefficient to wL⁴/185EI).

It was also run against the original lifting-tee scripts (in `legacy/lifting-tee`) on the same end-of-tee model at service load: top-of-stem sway 0.0179" (original 0.0185"), bolt B4 6,202 lb (6,054 lb), peak stress 28.3 ksi (28.5 ksi). The reactions balance the applied load exactly. Elastic-plastic, same model: collapse at 4.36 × service with Fy = 36 ksi, which is 40.9 kips at Grade 50 (original 40.3 kips).

**Status:** this is a preliminary engineering tool, not verified commercial software. Before results go into a sealed calculation, confirm the governing cases by hand calculation or in a QA'd package such as ANSYS or Abaqus.

## Publishing a new version

1. Change `__version__` in `feaapp/__init__.py` (for example to `0.2.0`).
2. Add a `## v0.2.0` section to `CHANGELOG.md`. It becomes the "What's new" text users see.
3. Commit and put the change on the `main` branch.

When `main` holds a version number that has no release yet, GitHub runs the checks, builds and self-tests the .exe, and publishes release `v0.2.0` with the zip, its checksum and the notes from `CHANGELOG.md` (about 15 minutes). Pushing to `main` without changing the version builds and tests but publishes nothing. Installed copies offer the update the next time they start.

## For developers

```
python -m venv .venv
.venv\Scripts\activate            (Windows)   or   source .venv/bin/activate
pip install -r requirements.txt pytest
python -m feaapp                  # start the app
python -m pytest tests            # run the checks
pyinstaller packaging/kuzay_fea.spec --noconfirm    # build dist/KuzayFEA/KuzayFEA.exe
```

| Folder or file | What's in it |
|---|---|
| `feaapp/geometry.py` | Reading STEP files (Gmsh/OpenCASCADE), face information, meshing |
| `feaapp/fem.py` | 10-node tetrahedron: shape functions, stiffness, stresses, surface loads |
| `feaapp/model.py` | Turns supports and loads into restraints, springs and nodal forces |
| `feaapp/solver.py` | Linear and elastic-plastic solvers, lift-off contact, collapse search |
| `feaapp/results.py`, `report.py`, `render.py`, `charts.py` | Results, PDF report, pictures, charts |
| `feaapp/study.py`, `units.py` | The saved study file, units and the material library |
| `feaapp/beam/`, `gui/beam_window.py` | Classical beam calculator: sections, solution, diagrams, PDF sheet, window |
| `feaapp/updates.py`, `gui/update_dialog.py` | Checking for, downloading and installing new versions |
| `feaapp/gui/` | The window (PySide6 + PyVista) |
| `examples/` | The lifting tee STEP file and example study |
| `legacy/lifting-tee/` | The original scripts and result sheets from the first study |
