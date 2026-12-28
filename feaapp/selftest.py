"""A quick check that the installed app works: mesh and solve a small cantilever.

    python -m feaapp --selftest           (or  KuzayFEA.exe --selftest)

Writes the outcome to feaapp_selftest.txt in the current folder and exits with
code 0 if the answer matches beam theory.
"""
import os
import sys
import tempfile
import time
import traceback


class _Lines(list):
    """Collects the self-test lines and prints each one as it comes (so a crash still
    shows how far it got)."""

    def append(self, text):
        super().append(text)
        print(text, flush=True)


def run(report=None):
    if report is None:
        # build servers have no graphics card: skip the report pictures there
        report = not os.environ.get("FEAAPP_SELFTEST_NO_PICTURES")
    lines = _Lines()
    ok = True
    t0 = time.time()
    try:
        import numpy as np
        import gmsh
        from .geometry import load_geometry, build_mesh, _gmsh_lock
        from .study import Study, Item
        from .units import Material
        from .solver import solve_study, pypardiso
        lines.append(f"Python {sys.version.split()[0]}, Gmsh {gmsh.__version__}, "
                     f"PARDISO {'yes' if pypardiso is not None else 'no (SciPy fallback)'}")
        folder = tempfile.mkdtemp(prefix="feaapp_selftest_")
        step = os.path.join(folder, "beam.step")
        with _gmsh_lock:
            gmsh.initialize(interruptible=False)
            gmsh.option.setNumber("General.Terminal", 0)
            gmsh.option.setString("Geometry.OCCTargetUnit", "MM")
            gmsh.model.occ.addBox(0, 0, 0, 10, 1, 1)
            gmsh.model.occ.synchronize()
            gmsh.write(step)
            gmsh.finalize()
        g = load_geometry(step, "mm")
        wall = min(g.faces.values(), key=lambda f: f.centroid[0]).tag
        tip = max(g.faces.values(), key=lambda f: f.centroid[0]).tag
        s = Study(units="mm")
        s.set_geometry(step)
        s.material = Material("test", 200000, 0.3, 250, 400, 77)
        s.mesh.size = 0.3
        s.supports = [Item("fixed", "Wall", [wall])]
        s.loads = [Item("force", "Tip", [tip], dict(fx=0, fy=0, fz=-100))]
        m = build_mesh(s.step_path(), s.units, s.mesh, log=lambda *a: None)
        r = solve_study(s, m, log=lambda *a: None)
        sxx = r.field("sxx")
        mid = (np.abs(r.nodes[:, 0] - 5) < 1e-6) & (np.abs(r.nodes[:, 2] - 1) < 1e-6)
        got = float(sxx[mid].mean())
        err = abs(got - 3000) / 3000
        lines.append(f"Cantilever bending stress {got:.1f} (theory 3000.0), error {err:.2%}")
        ok = err < 0.01
        ok = _beam_check(lines, folder, report) and ok
        if report:
            try:
                from .report import make_report
                pdf = os.path.join(folder, "selftest.pdf")
                make_report(s.__class__.load(_save(s, r, folder)), g, pdf, log=lambda *a: None)
                lines.append(f"PDF report written ({os.path.getsize(pdf):,} bytes)")
            except Exception as e:      # pictures need OpenGL; not fatal for the check
                lines.append(f"PDF report could not be made here: {e}")
    except Exception:
        ok = False
        lines.append(traceback.format_exc())
    lines.append(f"{'PASSED' if ok else 'FAILED'} in {time.time() - t0:.1f} s")
    text = "\n".join(lines)
    try:
        with open("feaapp_selftest.txt", "w", encoding="utf-8") as f:
            f.write(text + "\n")
    except OSError:
        pass
    return ok


def _beam_check(lines, folder, report):
    """Classical beam calculator: simple span under uniform load, M = wL²/8."""
    from .beam.model import Beam, BeamSupport, BeamLoad
    from .beam.solve import solve_beam
    b = Beam(units="US", length=20, supports=[BeamSupport("pin", 0), BeamSupport("roller", 20)],
             loads=[BeamLoad("udl", 1.0, 0, 0, 20)], shape="rect", dims=dict(h=12, b=2),
             self_weight=False)
    r = solve_beam(b)
    err = abs(r.M_pos - 50.0) / 50.0
    lines.append(f"Beam calculator moment {r.M_pos:.3f} kip-ft (theory wL^2/8 = 50.000), "
                 f"error {err:.2%}")
    if report:
        try:
            from .beam.report import make_beam_report
            pdf = os.path.join(folder, "beam.pdf")
            make_beam_report(b, None, pdf)
            lines.append(f"Beam PDF report written ({os.path.getsize(pdf):,} bytes)")
        except Exception as e:
            lines.append(f"Beam PDF report could not be made here: {e}")
    return err < 1e-6


def _save(s, r, folder):
    s.results = r
    p = os.path.join(folder, "selftest.feastudy")
    s.save(p)
    return p


if __name__ == "__main__":
    sys.exit(0 if run() else 1)
