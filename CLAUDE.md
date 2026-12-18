# Notes for Claude

The user is a civil engineer, not a programmer. Explain things in engineering terms and avoid coding jargon. Deliver results they can open: the app, PDFs, pictures.

This repository is **Kuzay Engineering FEA**, a Windows desktop app (Python, PySide6, PyVista, Gmsh, PARDISO). Read README.md for the layout and docs/USER_GUIDE.md for how it's used.

## Working rules

- Run `python -m pytest tests` after any change to `fem.py`, `model.py` or `solver.py`. The tests compare against hand calculations; never loosen a tolerance to make a test pass without understanding why it failed.
- On Linux, Gmsh needs `libglu1-mesa libxcursor1 libxinerama1 libxft2 libxrender1`, and the GUI needs `xvfb-run -a` to run headless.
- `python -m feaapp --selftest` is a quick end-to-end check (mesh, solve, PDF).
- Units: everything inside the solver is in the study's units (in-lbf-psi or mm-N-MPa). Stresses are shown in ksi or MPa.
- Face numbers are Gmsh surface tags. They're stable for the same file and Gmsh version, and supports and loads are saved against them.
- `.github/workflows/build.yml` runs the tests and builds the Windows .exe with PyInstaller (`packaging/kuzay_fea.spec`). It checks the .exe with `--selftest`.
- Releases: bump `__version__` in `feaapp/__init__.py`, add a `## vX.Y.Z` section to `CHANGELOG.md`, push, then the user publishes a release with tag `vX.Y.Z` on GitHub's website (cloud sessions can't create tags). Publishing triggers the workflow, which refuses a tag that doesn't match `__version__`, and publishes `KuzayFEA-Windows.zip` plus `.sha256`, which the in-app updater (`feaapp/updates.py`) looks for by name. Never publish a release without the user's go-ahead.
- The updater must always ask before downloading and again before installing.
- `legacy/lifting-tee/` is the original single-purpose toolkit. Keep it for reference; the app replaces it.

## Ideas not done yet

- Remote loads and moments, bolt pretension, friction, contact between separate bodies.
- Weld and bolt capacity checks (AISC), buckling.
- Export to CalculiX/Abaqus `.inp` for checking in a commercial package.
- Picking the monitor point and load patches by clicking instead of typing coordinates.
