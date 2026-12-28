# Changes

Each version's notes are shown in the app's "Update available" window.

## v0.2.0

- New beam calculator (File > Beam calculator): classical beam theory for ordinary beams, no 3D model or mesh needed.
- Simple spans, cantilevers, overhangs, fixed ends and continuous beams; dead and live point loads, moments, uniform and varying loads, self weight.
- AISC 360-16 member checks, LRFD or ASD, with your load combinations: flexure with lateral-torsional buckling (Lb and Cb per unbraced segment) and flange/web local buckling, shear, web local yielding and crippling, and live and total load deflection.
- I-beam, channel, tee, rectangular and round HSS, solid bar sections from plate sizes, or with AISC Manual properties typed in.
- Shear, moment and deflection diagrams for every combination, and a PDF calculation sheet.
- US (ft, kips, in) or metric (m, kN, mm) units.

## v0.1.0

First release of Kuzay Engineering FEA.

- Opens STEP, IGES and BREP files in any units; click faces to apply supports and loads.
- Supports: fixed, roller, frictionless, bearing that can lift off, snug bolts, elastic.
- Loads: force, pressure, pin/shackle bearing in holes, self weight.
- Linear elastic and elastic-plastic load-up to collapse (twice-elastic-slope).
- Results plots, reactions with a balance check, bolt tensions, PDF report.
- Checks for new versions and asks before downloading and installing them.
