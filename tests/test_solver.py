"""Checks of the solver against hand calculations and textbook answers.

Run with:  python -m pytest tests
"""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from helpers import make_step, face_at, round_faces              # noqa: E402
from feaapp.study import Study, Item                              # noqa: E402
from feaapp.units import Material                                 # noqa: E402
from feaapp.geometry import load_geometry, build_mesh             # noqa: E402
from feaapp.solver import solve_study, SolveError                 # noqa: E402

STEEL = Material("test steel", 200000.0, 0.3, 250.0, 400.0, 77.0)
quiet = lambda *a, **k: None   # noqa: E731


def setup(builder, size, units="mm"):
    path = make_step(builder)
    g = load_geometry(path, units)
    s = Study(units=units)
    s.set_geometry(path)
    s.material = Material(**STEEL.to_dict())
    s.mesh.size = size
    return s, g


def run(s):
    m = build_mesh(s.step_path(), s.units, s.mesh, log=quiet)
    return solve_study(s, m, log=quiet)


def test_cantilever_matches_beam_theory():
    """10 x 1 x 1 cantilever, 100 N tip load: bending stress and deflection."""
    s, g = setup(lambda o: o.addBox(0, 0, 0, 10, 1, 1), 0.25)
    s.supports = [Item("fixed", "Wall", [face_at(g, (0, .5, .5))])]
    s.loads = [Item("force", "Tip", [face_at(g, (10, .5, .5))], dict(fx=0, fy=0, fz=-100))]
    r = run(s)
    st = r.steps[0]
    E, G, I = 200000, 200000 / 2.6, 1 / 12
    tip = r.nodes[:, 0] > 10 - 1e-6
    theory = -(100 * 10 ** 3 / (3 * E * I) + 100 * 10 / (5 / 6 * G))
    assert st.u[tip, 2].mean() == pytest.approx(theory, rel=0.02)
    mid = (np.abs(r.nodes[:, 0] - 5) < 1e-6) & (np.abs(r.nodes[:, 2] - 1) < 1e-6)
    assert r.field("sxx")[mid].mean() == pytest.approx(500 * 0.5 / I, rel=0.01)
    assert r.info["equilibrium_error"] < 1e-6
    assert st.reactions[0][2] == pytest.approx(100, rel=1e-6)


def test_plate_with_hole_stress_concentration():
    """Strip 4 wide with a 1 dia hole in tension: Kt (net section) = 2 + (1 - d/W)^3."""
    def plate(o):
        b = o.addBox(0, 0, 0, 20, 4, 0.25)
        h = o.addCylinder(10, 2, -1, 0, 0, 3, 0.5)
        o.cut([(3, b)], [(3, h)])
    s, g = setup(plate, 0.6)
    hole = round_faces(g, (10, 2, 0), 0.5)
    s.mesh.refinements = [Item("refine", "hole", hole, dict(size=0.06))]
    s.supports = [Item("frictionless", "End", [face_at(g, (0, 2, .125))]),
                  Item("fixed_dirs", "Side", [face_at(g, (10, 0, .125), (0, -1, 0))], dict(y=True)),
                  Item("fixed_dirs", "Bottom", [face_at(g, (5, 1, 0), (0, 0, -1))], dict(z=True))]
    P = 1000.0
    s.loads = [Item("force", "Pull", [face_at(g, (20, 2, .125))], dict(fx=P, fy=0, fz=0))]
    r = run(s)
    sig_net = P / ((4 - 1) * 0.25)
    kt = 2 + (1 - 0.25) ** 3
    near = np.abs(r.nodes[:, 0] - 10) < 0.6
    assert r.field("sxx")[near].max() / sig_net == pytest.approx(kt, rel=0.04)


def test_thick_cylinder_internal_pressure():
    """Quarter of a thick ring (ri 1, ro 2) in plane strain: Lame hoop stress at the bore."""
    def ring(o):
        a = o.addCylinder(0, 0, 0, 0, 0, 0.5, 2.0, angle=np.pi / 2)
        b = o.addCylinder(0, 0, -1, 0, 0, 3, 1.0)
        o.cut([(3, a)], [(3, b)])
    s, g = setup(ring, 0.12)
    s.mesh.curvature = 40
    bore = round_faces(g, (0, 0, 0), 1.0)
    p = 10.0
    s.supports = [Item("frictionless", "Sym", [face_at(g, (1.5, 0, .25)), face_at(g, (0, 1.5, .25)),
                                               face_at(g, (1, 1, 0), (0, 0, -1)),
                                               face_at(g, (1, 1, .5), (0, 0, 1))])]
    s.loads = [Item("pressure", "Inside", bore, dict(p=p))]
    r = run(s)
    rad = np.hypot(r.nodes[:, 0], r.nodes[:, 1])
    inner = np.abs(rad - 1) < 1e-3
    hoop = p * (4 + 1) / (4 - 1)
    assert np.median(r.field("s1")[inner]) == pytest.approx(hoop, rel=0.03)
    # radial displacement at the bore, plane strain Lame solution
    E, nu = 200000, 0.3
    ur = p * 1 * (1 + nu) / (E * 3) * ((1 - 2 * nu) * 1 + 4)
    u = r.steps[0].u
    assert np.median(np.hypot(u[inner, 0], u[inner, 1])) == pytest.approx(ur, rel=0.02)


def test_prying_with_bolts_and_lift_off():
    """A plate on a rigid seat with a bolt at each end, lifted in the middle (a classic
    prying case). Statics must balance, the bolts must share the load equally, prying
    must add to the bolt force, and the middle of the plate must lift off the seat."""
    def plate(o):
        b = o.addBox(0, 0, 0, 10, 4, 0.5)
        h1 = o.addCylinder(2.5, 2, -1, 0, 0, 3, 0.25)     # bolt holes
        h3 = o.addCylinder(7.5, 2, -1, 0, 0, 3, 0.25)
        h2 = o.addCylinder(5, 2, -1, 0, 0, 3, 0.4)        # pin hole (axis Z)
        o.cut([(3, b)], [(3, h1), (3, h2), (3, h3)])
    s, g = setup(plate, 0.3)
    bolt = round_faces(g, (2.5, 2, 0), 0.25) + round_faces(g, (7.5, 2, 0), 0.25)
    pin = round_faces(g, (5, 2, 0), 0.4)
    s.supports = [Item("compression_only", "Seat", [face_at(g, (5, 2, 0), (0, 0, -1))]),
                  Item("bolt", "Bolt", bolt, dict(bolt_dia=0.5, grip=2, stiffness=1e6, washer_od=0.7,
                                                  head_end="+", shear=True))]
    # the pin pulls sideways (bearing) and up along the hole (shear on the hole wall)
    s.loads = [Item("bearing", "Pin", pin, dict(fx=0, fy=300, fz=1000, ring_od=0))]
    r = run(s)
    st = r.steps[0]
    assert r.info["equilibrium_error"] < 1e-6
    assert np.array(r.info["applied_total"]) == pytest.approx([0, 300, 1000], abs=1e-6 * 1000)
    assert len(st.bolts) == 2
    assert st.bolts[0] == pytest.approx(st.bolts[1], rel=0.02)    # symmetric
    T = sum(st.bolts)
    seat = np.array(st.reactions[0])
    assert seat[2] > 0                                  # prying: the seat pushes up at the ends
    assert T - seat[2] == pytest.approx(1000, rel=1e-3) # vertical statics
    assert T > 1000                                     # prying adds to the bolt force
    u = r.steps[0].u
    mid = (np.abs(r.nodes[:, 0] - 5) < 1.5) & (r.nodes[:, 2] < 1e-6)
    assert u[mid, 2].max() > 0                          # the middle lifts off the seat


def test_unsupported_part_is_reported():
    s, g = setup(lambda o: o.addBox(0, 0, 0, 4, 1, 1), 0.5)
    s.supports = [Item("compression_only", "Seat", [face_at(g, (2, .5, 0), (0, 0, -1))])]
    s.loads = [Item("force", "Push", [face_at(g, (4, .5, .5))], dict(fx=10, fy=0, fz=-100))]
    with pytest.raises(SolveError):
        run(s)


def test_plastic_bar_collapses_at_yield_load():
    """Uniaxial bar (1 x 1) pulled to collapse: limit load = Fy * A."""
    s, g = setup(lambda o: o.addBox(0, 0, 0, 4, 1, 1), 0.4)
    s.supports = [Item("frictionless", "End", [face_at(g, (0, .5, .5))]),
                  Item("frictionless", "Side", [face_at(g, (2, 0, .5), (0, -1, 0))]),
                  Item("frictionless", "Bottom", [face_at(g, (2, .5, 0), (0, 0, -1))])]
    s.loads = [Item("force", "Pull", [face_at(g, (4, .5, .5))], dict(fx=100, fy=0, fz=0))]
    s.analysis.type = "plastic"
    s.analysis.max_factor = 4
    s.analysis.first_step = 0.5
    s.analysis.min_step = 0.01
    r = run(s)
    collapse = r.info["tes_factor"] * 100
    assert collapse == pytest.approx(250 * 1.0, rel=0.02)
    assert r.steps[r.step_index("service")].lam == 1.0


def test_plastic_hinge_in_a_cantilever():
    """Clamped 1 x 1 cantilever, tip load, to collapse. Beam theory gives Mp/L = 6.25.
    The 10-node tets with three elements through the depth come out about 10% high
    (partly the clamped end restraining Poisson's contraction, partly the mesh). This
    test pins that behaviour down so any change to it is noticed."""
    s, g = setup(lambda o: o.addBox(0, 0, 0, 10, 1, 1), 0.33)
    s.supports = [Item("fixed", "Wall", [face_at(g, (0, .5, .5))])]
    s.loads = [Item("force", "Tip", [face_at(g, (10, .5, .5))], dict(fx=0, fy=0, fz=-1))]
    s.analysis.type = "plastic"
    s.analysis.max_factor = 12
    s.analysis.first_step = 2
    s.analysis.min_step = 0.02
    r = run(s)
    ratio = r.info["tes_factor"] / 6.25
    assert 1.0 < ratio < 1.12


def test_study_save_and_reload(tmp_path):
    s, g = setup(lambda o: o.addBox(0, 0, 0, 4, 1, 1), 0.5)
    s.supports = [Item("fixed", "Wall", [face_at(g, (0, .5, .5))])]
    s.loads = [Item("force", "Tip", [face_at(g, (4, .5, .5))], dict(fx=0, fy=0, fz=-50))]
    s.results = run(s)
    p = str(tmp_path / "a.feastudy")
    s.save(p)
    s2 = Study.load(p)
    assert s2.loads[0].params["fz"] == -50
    assert s2.results.summary()["vm_max"] == pytest.approx(s.results.summary()["vm_max"], rel=1e-5)
    g2 = load_geometry(s2.step_path(), s2.units)
    assert sorted(g2.faces) == sorted(g.faces)
