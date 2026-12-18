# Notes for Claude

The user is a civil engineer, not a programmer. Explain things in engineering terms and avoid coding jargon. Deliver results as PDFs or result sheets they can open.

Read README.md first. It covers the pipeline, the assumptions and the run commands.

## Current state (Dec 2026)

- The steel is A572 Grade 50, confirmed by the user.
- Two-point pick at holes 1 and 9, sling at 60° from horizontal, 6,750 lb vertical per hole: passes 5:1. Collapse is 40.3 kips at hole 1 and 43.9 kips at hole 9, against 33.75 kips required. See results/.
- Still open: run the same case at 45°. The user asked for it once 60° passed. Use `plastic.py 1 45 6750 50 ...` and `plastic.py 9 45 6750 50 ...`, plus `solve_elastic.py 45 6750 2+42`.
- Open item: holes 6 to 8 looked stretched or gouged in the photos, and holes 5 and 9 showed weld repair. The ± dimensions on the drawing are unverified.

## Known rough edges

- The scripts read their arguments from sys.argv in order and have no argument parser. Results go to the current folder as .npz and .json files.
- `plastic.py` models one end only: x = 0-18" for end 1, x = 15-45" for end 9. The cut face is free, which is slightly conservative.
- Contact uses an active-set loop. The first load step takes 20 or more passes, and later steps are faster.
- `plot_single_hole.py` reads `summary.json`. That file was written by hand for the earlier single-hole study (13,500 lb at one hole), so regenerate it if that study is rerun.
- Memory: the 415k-DOF elastic model needs about 4 GB with PARDISO symmetric (mtype 2). The non-symmetric mode ran out of memory on 7 GB. pyamg was too slow because of the stiff contact springs.
- Good next steps: an argument parser and one config file for geometry and loads; tests that check load balance and the elastic match between the two solvers; an export to CalculiX/Abaqus .inp so a commercial package can check the results.
