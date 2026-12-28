"""AISC 360-16 checks in the beam calculator, against AISC Manual (15th ed.) table values and
hand calculations from the specification equations."""
import math

import pytest

from feaapp.beam.model import Beam, BeamSupport as S, BeamLoad as Ld, DEFAULT_COMBOS
from feaapp.beam.aisc import geometry, flexure, shear, web_local, classify, design_check
from feaapp.beam.solve import solve_beam

E, FY = 29000.0, 50.0
R = math.sqrt(E / FY)

# W12x26 from the AISC Manual, Table 1-1
W12X26 = dict(d=12.2, bf=6.49, tf=0.380, tw=0.230)
W12X26_MANUAL = dict(A=7.65, Ix=204, Sx=33.4, Zx=37.2, Iy=17.3, ry=1.51, J=0.300, Cw=607,
                     rts=1.75, ho=11.8, kdes=0.680)


def w12x26():
    return geometry("ibeam", W12X26, W12X26_MANUAL)


def test_w12x26_matches_manual_table_3_2():
    g = w12x26()
    f = flexure(g, E, FY, 0.0, 1.0)
    assert 0.9 * f.Mn / 12 == pytest.approx(140, abs=0.6)        # phi Mp = 140 kip-ft
    assert f.Lp / 12 == pytest.approx(5.33, abs=0.01)            # Lp = 5.33 ft
    assert f.Lr / 12 == pytest.approx(14.9, abs=0.05)            # Lr = 14.9 ft
    Vn, key, ref, _ = shear(g, E, FY)
    assert key == "v_rolled" and ref == "G2.1(a)"
    assert 1.0 * Vn == pytest.approx(84.2, abs=0.1)              # phi Vn = 84.2 kips (Table 3-2)


def test_ltb_inelastic_and_elastic_ranges():
    g = w12x26()
    Mp, Mr = FY * 37.2, 0.7 * FY * 33.4
    f = flexure(g, E, FY, 0, 1)
    Lp, Lr = f.Lp, f.Lr
    # inelastic: straight line from Mp at Lp to 0.7 Fy Sx at Lr (F2-2)
    Lb = 10 * 12
    expect = Mp - (Mp - Mr) * (Lb - Lp) / (Lr - Lp)
    assert flexure(g, E, FY, Lb, 1.0).Mn == pytest.approx(expect, rel=1e-9)
    assert flexure(g, E, FY, Lb, 1.0).limit == "Lateral-torsional buckling"
    # Cb raises it, but never above Mp
    assert flexure(g, E, FY, Lb, 1.3).Mn == pytest.approx(min(1.3 * expect, Mp), rel=1e-9)
    assert flexure(g, E, FY, 6 * 12, 3.0).Mn == pytest.approx(Mp)
    # elastic (F2-3, F2-4) at 25 ft
    Lb = 25 * 12
    jc = 0.300 / (33.4 * 11.8)
    Fcr = math.pi ** 2 * E / (Lb / 1.75) ** 2 * math.sqrt(1 + 0.078 * jc * (Lb / 1.75) ** 2)
    assert flexure(g, E, FY, Lb, 1.0).Mn == pytest.approx(Fcr * 33.4, rel=1e-9)


def test_flange_local_buckling_w12x65_manual():
    # W12x65 has a noncompact flange at 50 ksi; Manual Table 3-2 lists phi Mp = 356 kip-ft
    g = geometry("ibeam", dict(d=12.1, bf=12.0, tf=0.605, tw=0.390),
                 dict(A=19.1, Ix=533, Sx=87.9, Zx=96.8, Iy=174, ry=3.02, J=2.18, Cw=5770,
                      rts=3.38, ho=11.5))
    assert classify(g, E, FY)[0][4] == "noncompact"
    f = flexure(g, E, FY, 0.0, 1.0)
    assert f.limit == "Flange local buckling" and f.ref == "F3.2"
    assert 0.9 * f.Mn / 12 == pytest.approx(356, abs=0.6)


def test_cb_for_simple_span():
    """Manual Table 3-1: uniform load, braced at the ends Cb = 1.14; point load at midspan
    Cb = 1.32."""
    for loads, cb in (([Ld("udl", 1.0, 0, 0, 20, "", "D")], 1.136),
                      ([Ld("point", 10.0, 0, 10, 0, "", "D")], 1.316)):
        b = Beam(units="US", length=20, supports=[S("pin", 0), S("roller", 20)], loads=loads,
                 shape="ibeam", dims=dict(W12X26), overrides=dict(W12X26_MANUAL),
                 self_weight=False, bracing="supports")
        d = design_check(b)
        row = [r for r in d.rows if r.group == "Flexure"][0]
        assert f"Cb = {cb:.2f}" in row.detail


def test_design_check_uses_factored_loads_and_phi():
    # simple span 20 ft, D = 0.5, L = 1.0 kip/ft, continuously braced: Mu = (1.2*.5 + 1.6)*400/8
    b = Beam(units="US", length=20, supports=[S("pin", 0), S("roller", 20)],
             loads=[Ld("udl", 0.5, 0, 0, 20, "", "D"), Ld("udl", 1.0, 0, 0, 20, "", "L")],
             shape="ibeam", dims=dict(W12X26), overrides=dict(W12X26_MANUAL), self_weight=False,
             bracing="continuous", bearing_support=4.0)
    d = design_check(b)
    flex = [r for r in d.rows if r.group == "Flexure"][0]
    assert flex.ratio == pytest.approx(2.2 * 400 / 8 / (0.9 * 50 * 37.2 / 12), rel=1e-6)
    sh = [r for r in d.rows if r.group == "Shear"][0]
    assert sh.ratio == pytest.approx(2.2 * 10 / 84.18, rel=1e-3)
    # ASD: Ma = (D + L) wL^2/8 against Mn / 1.67
    b.method = "ASD"
    b.combos = [list(c) for c in DEFAULT_COMBOS["ASD"]]
    d = design_check(b)
    flex = [r for r in d.rows if r.group == "Flexure"][0]
    assert flex.ratio == pytest.approx(1.5 * 400 / 8 / (50 * 37.2 / 12 / 1.67), rel=1e-6)
    sh = [r for r in d.rows if r.group == "Shear"][0]
    assert sh.ratio == pytest.approx(1.5 * 10 / (84.18 / 1.5), rel=1e-3)
    # deflection: live alone against L/360, dead + live against L/240
    defl = {r.item.split(",")[1].strip(): r for r in d.rows if r.group == "Deflection"}
    I = 204.0
    live = 5 * (1.0 / 12) * 240 ** 4 / (384 * E * I)
    assert defl["live load"].ratio == pytest.approx(live / (240 / 360), rel=1e-5)
    assert defl["dead + live"].ratio == pytest.approx(1.5 * live / (240 / 240), rel=1e-5)


def test_web_local_yielding_and_crippling_manual_table_9_4():
    """W12x26: phi R1 = 19.6 kips, phi R2 = 11.5 kips/in (J10.2 at the end), phi R3 = 24.6 kips
    (J10.3 at the end, lb/d <= 0.2)."""
    g = w12x26()
    (wly0, *_), (wcr0, *_) = web_local(g, E, FY, 1.0, 0.0, 0.0)
    (wly4, *_), _ = web_local(g, E, FY, 1.0, 0.0, 4.0)
    assert 1.0 * wly0 == pytest.approx(19.6, abs=0.1)
    assert (wly4 - wly0) / 4 == pytest.approx(11.5, abs=0.01)
    assert 0.75 * wcr0 == pytest.approx(24.6, abs=0.1)
    # away from the end: 5k instead of 2.5k, 0.80 instead of 0.40
    (wly, *_), (wcr, *_) = web_local(g, E, FY, 1.0, 100.0, 0.0)
    assert wly == pytest.approx(2 * wly0) and wcr == pytest.approx(2 * wcr0)


def test_slender_web_plate_girder_f5():
    # 48 x 5/16 web, 12 x 1 flanges: h/tw = 147.2 > 5.70 sqrt(E/Fy) = 137.3, slender
    dims = dict(d=50, bf=12, tf=1.0, tw=0.3125)
    g = geometry("ibeam", dims)
    assert classify(g, E, FY)[1][4] == "slender"
    f = flexure(g, E, FY, 0.0, 1.0)
    aw = 48 * 0.3125 / (12 * 1.0)
    Rpg = 1 - aw / (1200 + 300 * aw) * (48 / 0.3125 - 5.7 * R)
    assert f.ref == "F5.1" and f.Mn == pytest.approx(Rpg * FY * g.Sx, rel=1e-9)
    # shear: welded, Cv1 = 1.10 sqrt(5.34 E/Fy) / (h/tw)
    Vn, key, ref, _ = shear(g, E, FY, welded=True)
    cv1 = 1.10 * math.sqrt(5.34 * E / FY) / (48 / 0.3125)
    assert ref == "G2.1(b)" and Vn == pytest.approx(0.6 * FY * 50 * 0.3125 * cv1)


def test_noncompact_web_f4_compression_flange_yielding():
    # h/tw = 46/0.4 = 115: noncompact web
    g = geometry("ibeam", dict(d=48, bf=14, tf=1.0, tw=0.4))
    assert classify(g, E, FY)[1][4] == "noncompact"
    f = flexure(g, E, FY, 0.0, 1.0)
    Myc = FY * g.Sx
    Mp = min(FY * g.Zx, 1.6 * Myc)
    Rpc = Mp / Myc - (Mp / Myc - 1) * (115 - 3.76 * R) / (5.70 * R - 3.76 * R)
    assert f.ref == "F4.1" and f.Mn == pytest.approx(Rpc * Myc, rel=1e-9)


def test_tee_f9():
    dims = dict(d=6.0, bf=6.5, tf=0.38, tw=0.23)
    g = geometry("tee", dims)
    # stem in compression: stem local buckling F9.4, d/tw = 26.1 between 0.84 and 1.52 sqrt(E/Fy)
    f = flexure(g, E, FY, 0.0, 1.0, sagging=False)
    Fcr = (1.43 - 0.515 * (6 / 0.23) * math.sqrt(FY / E)) * FY
    assert f.limit == "Stem local buckling" and f.Mn == pytest.approx(Fcr * g.Sx_bot)
    # stem in tension beyond Lr (F9-9): Mcr (F9-10) with B positive
    Sx = g.Sx
    Lr = 1.95 * (E / FY) * math.sqrt(g.Iy * g.J) / Sx * math.sqrt(2.36 * (FY / E) * 6 * Sx / g.J + 1)
    Lb = 1.5 * Lr
    B = 2.3 * (6 / Lb) * math.sqrt(g.Iy / g.J)
    Mcr = 1.95 * E / Lb * math.sqrt(g.Iy * g.J) * (B + math.sqrt(1 + B ** 2))
    f = flexure(g, E, FY, Lb, 1.0, sagging=True)
    assert f.Lr == pytest.approx(Lr)
    assert f.Mn == pytest.approx(min(Mcr, FY * g.Zx, 1.6 * FY * g.Sx))
    # between Lp and Lr: straight line from Mp to My (F9-6)
    Mp, My = min(FY * g.Zx, 1.6 * FY * Sx), FY * Sx
    Lb = (f.Lp + Lr) / 2
    assert flexure(g, E, FY, Lb, 1.0).Mn == pytest.approx(Mp - (Mp - My) * 0.5)


def test_rect_hss_noncompact_flange_f7():
    # HSS 10x8x1/4 (design t = 0.233): b/t = (8 - 3t)/t = 31.3, noncompact flange
    g = geometry("tube", dict(H=10, B=8, t=0.233))
    assert classify(g, E, FY)[0][4] == "noncompact"
    f = flexure(g, E, FY, 0.0, 1.0)
    lam = (8 - 3 * 0.233) / 0.233
    Mp = FY * g.Zx
    assert f.limit == "Flange local buckling"
    assert f.Mn == pytest.approx(Mp - (Mp - FY * g.Sx) * (3.57 * lam * math.sqrt(FY / E) - 4.0))


def test_round_hss_f8_and_rect_bar_f11():
    g = geometry("pipe", dict(D=20, t=0.25))           # D/t = 80, noncompact (40.6 < 80 < 180)
    f = flexure(g, E, FY, 0.0, 1.0)
    assert f.Mn == pytest.approx((0.021 * E / 80 + FY) * g.Sx)
    g = geometry("rect", dict(h=8, b=0.5))
    Lb = 60.0
    k = Lb * 8 / 0.25                   # Lb d / t^2 = 1920: beyond 1.9 E/Fy = 1102, elastic
    f = flexure(g, E, FY, Lb, 1.0)
    assert f.Mn == pytest.approx(1.9 * E / k * g.Sx)
    Lb = 15.0                           # Lb d / t^2 = 480: inelastic (F11-2)
    k = Lb * 8 / 0.25
    f = flexure(g, E, FY, Lb, 1.0)
    assert f.Mn == pytest.approx(min((1.52 - 0.274 * k * FY / E) * FY * g.Sx, FY * g.Zx))


def test_not_steel_or_custom_is_reported():
    b = Beam.example("US")
    b.material = "Aluminum 6061-T6"
    assert not design_check(b).applicable
    b = Beam.example("US")
    b.shape, b.dims = "custom", dict(A=7.65, I=204, c_top=6.1, c_bot=6.1, Z=37.2, Av=2.8)
    assert not design_check(b).applicable


def test_load_cases_superpose():
    b = Beam.example("US")
    rd = solve_beam(b, {"D": 1, "L": 0})
    rl = solve_beam(b, {"D": 0, "L": 1})
    r = solve_beam(b, {"D": 1.2, "L": 1.6})
    assert r.M_pos == pytest.approx(max(1.2 * rd.M + 1.6 * rl.M), rel=1e-9)


@pytest.mark.parametrize("shape,dims,ov,fy,Lb_ft,cb,Mn", [
    # results of the independent steelmember web app (kuzayengineering/steelmember) for the
    # same AISC Manual properties
    ("ibeam", dict(d=20.7, bf=6.5, tf=0.45, tw=0.35),
     dict(A=13, Ix=843, Sx=81.6, Zx=95.4, Iy=20.7, J=0.77, Cw=2110, rts=1.6, ho=20.25),
     50, 14, 1.0, 2507.18),
    ("ibeam", dict(d=20.7, bf=6.5, tf=0.45, tw=0.35),
     dict(A=13, Ix=843, Sx=81.6, Zx=95.4, Iy=20.7, J=0.77, Cw=2110, rts=1.6, ho=20.25),
     50, 30, 1.3, 1010.72),
    ("ibeam", dict(d=13.74, bf=5.0, tf=0.335, tw=0.23),
     dict(A=6.49, Ix=199, Sx=29, Zx=33.2, Iy=7, J=0.208, Cw=314, rts=1.27, ho=13.405),
     50, 8, 1.3, 1620.60),
    ("channel", dict(d=10, bf=2.6, tf=0.436, tw=0.24),
     dict(A=4.49, Ix=67.4, Sx=13.5, Zx=15.9, Iy=2.28, J=0.209, Cw=45.5, rts=0.868, ho=9.564),
     36, 10, 1.0, 368.73),
])
def test_matches_steelmember_app(shape, dims, ov, fy, Lb_ft, cb, Mn):
    g = geometry(shape, dims, ov)
    assert flexure(g, E, fy, Lb_ft * 12, cb).Mn == pytest.approx(Mn, rel=1e-5)
