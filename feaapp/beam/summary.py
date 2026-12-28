"""Result tables shared by the beam window and the PDF report."""
from collections import OrderedDict
from dataclasses import dataclass, field

from .model import BEAM_UNITS, SUPPORT_KINDS, LOAD_KINDS, LOAD_CASES, BRACING, combo_label
from .sections import SHAPES, OVERRIDE_KEYS, active_overrides

OK, WARN, BAD = "ok", "warning", "exceeds"


def n(v, digits=4):
    if v is None:
        return "-"
    if v == 0:
        return "0"
    av = abs(v)
    if av >= 1000:
        return f"{v:,.0f}"
    if av >= 1e-3:
        s = f"{v:,.{digits}g}"
        return s if "e" not in s else f"{v:,.1f}"
    return f"{v:.3e}"


# ============================================================== the whole calculation
@dataclass
class Evaluation:
    design: object                                  # aisc.DesignResult
    views: OrderedDict = field(default_factory=OrderedDict)   # label -> BeamResult
    default: str = ""

    @property
    def service(self):
        return self.design.service


def evaluate(beam):
    """Solve every load combination and run the checks. Raises BeamError for bad input."""
    from .aisc import design_check
    from .solve import solve_beam
    d = design_check(beam)
    ev = Evaluation(design=d)
    strength = "factored" if beam.method == "LRFD" else "ASD"
    for label, c, r in d.combos:
        ev.views[f"{label}  ({strength})"] = r
    ev.views["D + L  (service)"] = d.service
    ev.views["Dead load only"] = solve_beam(beam, {"D": 1.0, "L": 0.0})
    ev.views["Live load only"] = d.live
    ev.default = "D + L  (service)"
    if d.applicable:
        flex = [r for r in d.rows if r.group == "Flexure"]
        worst = max(flex, key=lambda r: r.ratio).combo if flex else d.combos[0][0]
        ev.default = next((k for k in ev.views if k.startswith(worst + "  ")),
                          next(iter(ev.views)))
    return ev


def verdict(beam, ev):
    """(text, status)"""
    d = ev.design
    if d.applicable:
        g = d.governing
        what = g.item if g else ""
        if d.passes:
            return (f"AISC 360-16 {beam.method}: the beam is adequate. Highest ratio "
                    f"{d.max_ratio:.2f} ({what.lower()}).", OK)
        bad = [r.item for r in d.rows if r.status == BAD]
        return (f"AISC 360-16 {beam.method}: the beam is NOT adequate. Highest ratio "
                f"{d.max_ratio:.2f} ({what.lower()}). Fails: " + "; ".join(bad) + ".", BAD)
    # no AISC check: elastic stress under service load and deflection
    r = d.service
    bad = [x.item for x in d.rows if x.status == BAD]
    if r.sigma_max > r.Fy:
        bad.insert(0, "bending stress above yield")
    head = f"No AISC member check: {d.reason} "
    if bad:
        return (head + "Exceeds: " + "; ".join(bad) + ".", BAD)
    return (head + "Service stresses are below yield and deflections are within the limits.",
            WARN)


# ============================================================== inputs
def input_tables(beam, res=None):
    us = BEAM_UNITS[beam.units]
    Lu, F = us["length"], us["force"]
    sup = [["Support", "Type", f"Position ({Lu})"]]
    for i, s in enumerate(sorted(beam.supports, key=lambda s: s.x)):
        sup.append([str(i + 1), SUPPORT_KINDS.get(s.kind, s.kind), n(s.x)])
    lds = [["Load", "Case", "Type", "Value", f"Where ({Lu})"]]
    for i, ld in enumerate(beam.loads):
        name = ld.name or f"Load {i + 1}"
        if ld.kind == "point":
            val = f"{n(abs(ld.value))} {F} " + ("down" if ld.value >= 0 else "up")
            where = f"at {n(ld.x)}"
        elif ld.kind == "moment":
            val = f"{n(abs(ld.value))} {us['moment']} " + \
                  ("clockwise" if ld.value >= 0 else "counterclockwise")
            where = f"at {n(ld.x)}"
        elif ld.kind == "udl":
            val = f"{n(ld.value)} {us['dist']}"
            where = f"{n(ld.x)} to {n(ld.x2)}"
        else:
            val = f"{n(ld.value)} to {n(ld.value2)} {us['dist']}"
            where = f"{n(ld.x)} to {n(ld.x2)}"
        lds.append([name, LOAD_CASES.get(ld.case, ld.case), LOAD_KINDS.get(ld.kind, ld.kind),
                    val, where])
    if beam.self_weight and res is not None:
        lds.append(["Self weight", "Dead", "Uniform load",
                    f"{n(res.self_weight)} {us['weight']}", f"0 to {n(beam.length)}"])
    return sup, lds


def design_input_rows(beam):
    us = BEAM_UNITS[beam.units]
    rows = [["Design method", f"AISC 360-16, {beam.method}"],
            ["Load combinations", "; ".join(combo_label(c) for c in beam.combos)],
            ["Lateral bracing", BRACING.get(beam.bracing, beam.bracing)
             + (": " + ", ".join(f"{x:g}" for x in beam.brace_points) + f" {us['length']}"
                if beam.bracing == "points" and beam.brace_points else "")],
            ["Deflection limits", f"live load L/{beam.defl_limit:g}, dead + live "
                                  f"L/{beam.defl_limit_total:g} (2L for cantilevers)"]]
    if beam.shape in ("ibeam", "channel"):
        rows.append(["Bearing length", f"{n(beam.bearing_support)} {us['dim']} at supports, "
                                       f"{n(beam.bearing_load)} {us['dim']} under point loads"])
    if beam.shape == "ibeam":
        rows.append(["Fabrication", "welded (built up)" if beam.welded else "rolled"])
    return rows


def section_rows(beam, res):
    us = BEAM_UNITS[beam.units]
    D = us["dim"]
    sh = SHAPES[beam.shape]
    rows = [["Shape", sh["label"]]]
    for k, label in sh["dims"]:
        u = {"A": us["area"], "I": us["inertia"], "Z": us["modulus"],
             "Av": us["area"]}.get(k, D)
        rows.append([label, f"{n(float(beam.dims.get(k, 0)))} {u}"])
    ov = active_overrides(beam.shape, beam.overrides)
    if ov:
        unit = {1: D, 2: us["area"], 3: us["modulus"], 4: us["inertia"], 6: f"{D}⁶"}
        typed = ", ".join(f"{lab} = {n(ov[k])} {unit[p]}" for k, lab, p in OVERRIDE_KEYS
                          if k in ov)
        rows.append(["AISC Manual values used", typed])
    s = res.sec
    rows += [["Area A", f"{n(s.A)} {us['area']}"],
             ["Moment of inertia Ix", f"{n(s.I)} {us['inertia']}"],
             ["Section modulus, top / bottom", f"{n(s.S_top)} / {n(s.S_bot)} {us['modulus']}"],
             ["Plastic modulus Zx", f"{n(s.Z)} {us['modulus']}" if s.Z else "not given"],
             ["Weight", f"{n(res.section_weight)} {us['weight']}"]]
    rows += [["Material", beam.material],
             ["E / Fy", f"{n(res.E)} / {n(res.Fy)} {us['stress']}"]]
    return rows


def class_rows(design):
    rows = []
    for name, lam, lp, lr, cls in design.classes:
        rows.append([name, f"{lam:.3g}", f"{lp:.3g}", f"{lr:.3g}", cls])
    return rows


def aisc_props_rows(beam, design):
    return [[k, f"{n(v)} {u}"] for k, v, u in design.props_rows]


# ============================================================== results
def reaction_rows(beam, ev):
    """Rows of reactions per support: one column per load case and combination."""
    us = BEAM_UNITS[beam.units]
    cols = ["Dead load only", "Live load only"] + [k for k in ev.views
                                                    if k not in ("Dead load only",
                                                                 "Live load only")]
    head = [f"Support ({us['length']})"] + [c.replace("  ", " ") for c in cols]
    rows = [head]
    first = ev.views[cols[0]]
    for i, r0 in enumerate(sorted(first.reactions, key=lambda r: r.x)):
        row = [f"{n(r0.x)} ({r0.kind})"]
        for c in cols:
            r = sorted(ev.views[c].reactions, key=lambda r: r.x)[i]
            txt = f"{n(r.force)} {us['force']}"
            if r.kind == "fixed":
                txt += f", {n(r.moment)} {us['moment']}"
            row.append(txt)
        rows.append(row)
    return rows


def result_rows(beam, res, checks=False):
    """Analysis results for one combination: (label, value, status)."""
    us = BEAM_UNITS[beam.units]
    Lu, F, Mu, S, D = us["length"], us["force"], us["moment"], us["stress"], us["defl"]
    rows = []
    for r in sorted(res.reactions, key=lambda r: r.x):
        txt = f"{n(abs(r.force))} {F} {'up' if r.force >= 0 else 'down'}"
        if r.kind == "fixed":
            txt += (f",  {n(abs(r.moment))} {Mu} "
                    f"{'counterclockwise' if r.moment >= 0 else 'clockwise'}")
        rows.append([f"Reaction at {n(r.x)} {Lu} ({r.kind})", txt, ""])
    rows.append(["Total load carried", f"{n(res.total_load)} {F}", ""])
    if res.M_pos:
        rows.append(["Largest sagging moment (+)", f"{n(res.M_pos)} {Mu} at {n(res.M_pos_at)} {Lu}",
                     ""])
    if res.M_neg:
        rows.append(["Largest hogging moment (-)", f"{n(res.M_neg)} {Mu} at {n(res.M_neg_at)} {Lu}",
                     ""])
    rows.append(["Largest shear", f"{n(abs(res.V_max))} {F} at {n(res.V_max_at)} {Lu}", ""])
    st = (BAD if res.bending_ratio > 1 else (WARN if res.bending_ratio > 0.66 else OK)) \
        if checks else ""
    rows.append(["Largest bending stress  M c / I",
                 f"{n(res.sigma_max)} {S} at {n(res.sigma_at)} {Lu}  "
                 f"({res.bending_ratio:.2f} × Fy)", st])
    rows.append(["  tension / compression",
                 f"{n(res.sigma_tension)} / {n(abs(res.sigma_compression))} {S}", ""])
    st = (BAD if res.shear_ratio > 1 else (WARN if res.shear_ratio > 0.66 else OK)) \
        if checks else ""
    rows.append(["Largest shear stress  " + ("V Q / (I b)" if "VQ" in res.sec.shear_note
                                             else "V / Av"),
                 f"{n(res.tau_max)} {S}  ({res.shear_ratio:.2f} × shear yield Fy/√3)", st])
    d, at = res.defl_max
    rows.append(["Largest deflection", f"{n(abs(d))} {D} {'down' if d <= 0 else 'up'} at "
                                       f"{n(at)} {Lu}", ""])
    return rows


METHOD = [
    "Classical Euler-Bernoulli beam theory, linear elastic, small deflections. Each load "
    "combination is solved on its own (dead and live loads factored, then superposed).",
    "Reactions: statics; for statically indeterminate beams (fixed ends, propped cantilevers, "
    "continuous spans) the slope-deflection equations of each segment between supports and "
    "loads are solved together, which is exact for this theory.",
    "Shear V and moment M at each section: statics of the free body to its left. "
    "Deflection: EI y'' = M integrated exactly between supports and load points.",
    "Member checks to AISC 360-16 (LRFD or ASD): Table B4.1b width-to-thickness classes; "
    "flexure by Chapter F (F2 to F5 I-shapes and channels, F7 rectangular HSS, F8 round HSS, "
    "F9 tees, F11 solid bars) for each unbraced segment, with Cb from Eq. F1-1 (1.0 for "
    "cantilevers with an unbraced free end); shear by Chapter G (G2 to G5) without "
    "stiffeners; web local yielding (J10.2) and web crippling (J10.3) under point loads and at "
    "supports of I-shapes and channels.",
    "Supports are taken as braced points (lateral movement and twist restrained).",
    "Deflection: live load against L / limit and dead + live against L / limit_total; "
    "cantilevers and overhangs against twice their length (IBC Table 1604.3 note h).",
]

LIMITATIONS = [
    "Strong-axis bending from vertical loads only: no axial load, weak-axis bending, torsion "
    "or combined forces (Chapter H). Loads act through the shear centre; channels and tees "
    "loaded off the shear centre also twist.",
    "Not checked: flange local bending under tension forces (J10.1), web compression "
    "buckling and panel-zone shear (J10.5 to J10.6), stiffener design, connections, "
    "fatigue, vibration, ponding, and the stability of the bracing itself.",
    "Plates are modelled without fillets or corner radii unless AISC Manual values are typed "
    "in; rolled channels need Manual values for Iy, J and Cw (sloping flanges).",
    "Shear deformation is ignored, which underestimates deflection of short, deep beams.",
    "Load combinations are those listed. Add others (snow, wind, impact) by typing them, "
    "with loads entered under Dead or Live as appropriate.",
]
