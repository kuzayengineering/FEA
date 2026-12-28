"""Classical beam calculator checked against beam-table formulas (AISC Manual Table 3-23)."""
import math

import pytest

from feaapp.beam.model import Beam, BeamSupport as S, BeamLoad as Ld
from feaapp.beam.solve import solve_beam, BeamError
from feaapp.beam.sections import props

E = 29000.0                      # ksi, the steel in the material library
DIMS = dict(d=12.0, bf=6.5, tf=0.38, tw=0.23)
I = props("ibeam", DIMS).I       # in^4


def beam(L, supports, loads, units="US", **kw):
    b = Beam(units=units, length=L, supports=supports, loads=loads, shape="ibeam",
             dims=dict(DIMS), material="ASTM A992 steel", self_weight=False, **kw)
    return solve_beam(b)


def close(a, b, rel=1e-6, abs_=1e-9):
    return a == pytest.approx(b, rel=rel, abs=abs_)


def reaction_at(r, x):
    return next(q for q in r.reactions if abs(q.x - x) < 1e-9)


def test_simple_span_uniform_load():
    L, w = 20.0, 1.0                                   # ft, kip/ft
    r = beam(L, [S("pin", 0), S("roller", L)], [Ld("udl", w, 0, 0, L)])
    assert close(reaction_at(r, 0).force, w * L / 2)
    assert close(r.M_pos, w * L ** 2 / 8)              # 50 kip·ft
    assert close(r.M_pos_at, L / 2)
    assert close(abs(r.V_max), w * L / 2)
    d, at = r.defl_max
    exact = 5 * (w / 12) * (L * 12) ** 4 / (384 * E * I)
    assert close(-d, exact, 1e-5) and close(at, L / 2)
    sec = props("ibeam", DIMS)
    assert close(r.sigma_max, 50 * 12 * sec.c_bot / I)  # M c / I in ksi
    assert r.total_load == pytest.approx(w * L)


def test_cantilever_point_load():
    L, P = 10.0, 5.0
    r = beam(L, [S("fixed", 0)], [Ld("point", P, 0, L)])
    R = reaction_at(r, 0)
    assert close(R.force, P)
    assert close(R.moment, P * L)                      # counterclockwise reaction, 50 kip·ft
    assert close(r.M_neg, -P * L) and close(r.M_neg_at, 0)
    d, at = r.defl_max
    assert close(-d, P * (L * 12) ** 3 / (3 * E * I), 1e-6) and close(at, L)
    assert r.span_checks[0].label == "Cantilever"


def test_propped_cantilever_uniform_load():
    L, w = 24.0, 2.0
    r = beam(L, [S("fixed", 0), S("roller", L)], [Ld("udl", w, 0, 0, L)])
    assert close(reaction_at(r, L).force, 3 * w * L / 8)
    assert close(reaction_at(r, 0).force, 5 * w * L / 8)
    assert close(r.M_neg, -w * L ** 2 / 8)
    assert close(r.M_pos, 9 * w * L ** 2 / 128, 1e-4)  # at 3L/8 from the roller
    assert close(r.M_pos_at, L - 3 * L / 8, 1e-2)
    d, _ = r.defl_max
    assert close(-d, (w / 12) * (L * 12) ** 4 / (185 * E * I), 2e-3)   # table: wL^4/185EI


def test_fixed_fixed_uniform_load():
    L, w = 18.0, 1.5
    r = beam(L, [S("fixed", 0), S("fixed", L)], [Ld("udl", w, 0, 0, L)])
    assert close(r.M_neg, -w * L ** 2 / 12)
    assert close(r.M_pos, w * L ** 2 / 24)
    assert close(-r.defl_max[0], (w / 12) * (L * 12) ** 4 / (384 * E * I), 1e-6)


def test_two_equal_spans():
    L, w = 15.0, 1.0
    r = beam(2 * L, [S("pin", 0), S("roller", L), S("roller", 2 * L)], [Ld("udl", w, 0, 0, 2 * L)])
    assert close(reaction_at(r, 0).force, 0.375 * w * L)
    assert close(reaction_at(r, L).force, 1.25 * w * L)
    assert close(r.M_neg, -w * L ** 2 / 8) and close(r.M_neg_at, L)
    assert close(r.M_pos, 9 * w * L ** 2 / 128, 1e-4)
    assert len(r.span_checks) == 2


def test_end_moment_on_simple_span():
    """Clockwise moment M0 at the left end: sagging moment M0(1 - x/L), deflection down,
    largest M0 L^2/(9 sqrt3 EI) at L(1 - 1/sqrt3) from the moment end."""
    L, M0 = 20.0, 40.0
    r = beam(L, [S("pin", 0), S("roller", L)], [Ld("moment", M0, 0, 0)])
    assert close(reaction_at(r, 0).force, -M0 / L)
    assert close(r.M_pos, M0)
    d, at = r.defl_max
    assert d < 0
    assert close(-d, M0 * 12 * (L * 12) ** 2 / (9 * math.sqrt(3) * E * I), 1e-4)
    assert close(at, L * (1 - 1 / math.sqrt(3)), 5e-3)


def test_triangular_load():
    L, w0 = 12.0, 3.0                                  # zero at the left, w0 at the right
    r = beam(L, [S("pin", 0), S("roller", L)], [Ld("linear", 0.0, w0, 0, L)])
    assert close(reaction_at(r, 0).force, w0 * L / 6)
    assert close(reaction_at(r, L).force, w0 * L / 3)
    assert close(r.M_pos, w0 * L ** 2 / (9 * math.sqrt(3)), 1e-5)
    assert close(r.M_pos_at, L / math.sqrt(3), 5e-3)


def test_overhang_and_partial_load():
    # supports at 0 and 16 ft, overhang to 20 ft; point load at the tip, partial uniform load
    r = beam(20.0, [S("pin", 0), S("roller", 16)],
             [Ld("point", 4.0, 0, 20), Ld("udl", 2.0, 0, 4, 10)])
    W, xw = 2.0 * 6, 7.0
    Rb = (4.0 * 20 + W * xw) / 16
    assert close(reaction_at(r, 16).force, Rb)
    assert close(reaction_at(r, 0).force, 4.0 + W - Rb)
    assert close(r.M_neg, -4.0 * 4) and close(r.M_neg_at, 16)
    labels = [c.label for c in r.span_checks]
    assert labels[-1] == "Right overhang" and len(labels) == 2


def test_metric_units():
    L, w = 6.0, 10.0                                   # m, kN/m
    b = Beam(units="SI", length=L, supports=[S("pin", 0), S("roller", L)],
             loads=[Ld("udl", w, 0, 0, L)], shape="rect", dims=dict(h=300, b=100),
             material="ASTM A36 steel", self_weight=False)
    r = solve_beam(b)
    assert close(r.M_pos, w * L ** 2 / 8)              # 45 kN·m
    Ir = 100 * 300 ** 3 / 12
    assert close(r.sigma_max, 45e6 * 150 / Ir)         # MPa
    assert close(r.tau_max, 1.5 * 30e3 / (100 * 300))  # 1.5 V/A
    Em = 29000 * 1000 / 145.0377377
    assert close(-r.defl_max[0], 5 * w * 6000 ** 4 / (384 * Em * Ir), 1e-5)


def test_self_weight():
    b = Beam(units="US", length=20, supports=[S("pin", 0), S("roller", 20)], loads=[],
             shape="rect", dims=dict(h=12, b=1), material="ASTM A36 steel", self_weight=True)
    r = solve_beam(b)
    plf = 12 * 490 / 144                               # 12 in² of steel at 490 pcf
    assert r.self_weight == pytest.approx(plf, rel=2e-3)
    assert r.total_load == pytest.approx(plf * 20 / 1000, rel=2e-3)


def test_unstable_beam_is_refused():
    with pytest.raises(BeamError):
        beam(10, [S("pin", 5)], [Ld("point", 1, 0, 2)])
    with pytest.raises(BeamError):
        beam(10, [S("pin", 0), S("roller", 0)], [Ld("point", 1, 0, 2)])
    with pytest.raises(BeamError):
        beam(10, [S("pin", 0), S("roller", 12)], [])


def test_save_and_load(tmp_path):
    b = Beam.example("US")
    p = tmp_path / "b.feabeam"
    b.save(p)
    b2 = Beam.load(p)
    assert b2.to_dict() == b.to_dict()
    assert solve_beam(b2).M_pos == pytest.approx(solve_beam(b).M_pos)


def test_unit_switch_gives_the_same_answer():
    b = Beam.example("US")
    b.supports = [S("fixed", 0), S("roller", 14)]
    b.loads.append(Ld("moment", 10, 0, 4))
    r1 = solve_beam(b)
    r2 = solve_beam(b.converted("SI"))
    assert r2.M_neg == pytest.approx(r1.M_neg * 1.3558179, rel=1e-6)
    assert r2.sigma_max == pytest.approx(r1.sigma_max * 6.894757, rel=1e-5)
    assert -r2.defl_max[0] == pytest.approx(-r1.defl_max[0] * 25.4, rel=1e-5)
    back = b.converted("SI").converted("US")
    assert back.dims["d"] == pytest.approx(b.dims["d"]) and back.length == pytest.approx(20)
