"""Result tables shared by the beam window and the PDF report."""

from .model import BEAM_UNITS, SUPPORT_KINDS, LOAD_KINDS
from .sections import SHAPES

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


def input_tables(beam, res=None):
    us = BEAM_UNITS[beam.units]
    Lu, F = us["length"], us["force"]
    sup = [["Support", "Type", f"Position ({Lu})"]]
    for i, s in enumerate(sorted(beam.supports, key=lambda s: s.x)):
        sup.append([str(i + 1), SUPPORT_KINDS.get(s.kind, s.kind), n(s.x)])
    lds = [["Load", "Type", "Value", f"Where ({Lu})"]]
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
        lds.append([name, LOAD_KINDS.get(ld.kind, ld.kind), val, where])
    if beam.self_weight and res is not None:
        lds.append(["Self weight", "Uniform load", f"{n(res.self_weight)} {us['weight']}",
                    f"0 to {n(beam.length)}"])
    return sup, lds


def section_rows(beam, res):
    us = BEAM_UNITS[beam.units]
    D = us["dim"]
    sh = SHAPES[beam.shape]
    rows = [["Shape", sh["label"]]]
    for k, label in sh["dims"]:
        u = {"A": us["area"], "I": us["inertia"], "Z": us["modulus"],
             "Av": us["area"]}.get(k, D)
        rows.append([label, f"{n(float(beam.dims.get(k, 0)))} {u}"])
    s = res.sec
    rows += [["Area A", f"{n(s.A)} {us['area']}"],
             ["Moment of inertia Ix", f"{n(s.I)} {us['inertia']}"],
             ["Section modulus, top / bottom", f"{n(s.S_top)} / {n(s.S_bot)} {us['modulus']}"],
             ["Plastic modulus Zx", f"{n(s.Z)} {us['modulus']}" if s.Z else "not given"],
             ["Weight", f"{n(res.section_weight)} {us['weight']}"]]
    rows += [["Material", beam.material],
             ["E / Fy", f"{n(res.E)} / {n(res.Fy)} {us['stress']}"]]
    return rows


def result_rows(beam, res):
    """(label, value, status) rows. status is OK / WARN / BAD or ''."""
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
    st = BAD if res.bending_ratio > 1 else (WARN if res.bending_ratio > 0.66 else OK)
    rows.append(["Largest bending stress  M c / I",
                 f"{n(res.sigma_max)} {S} at {n(res.sigma_at)} {Lu}  "
                 f"({res.bending_ratio:.2f} × Fy)", st])
    rows.append(["  tension / compression",
                 f"{n(res.sigma_tension)} / {n(abs(res.sigma_compression))} {S}", ""])
    st = BAD if res.shear_ratio > 1 else (WARN if res.shear_ratio > 0.66 else OK)
    rows.append(["Largest shear stress  " + ("V Q / (I b)" if "VQ" in res.sec.shear_note
                                             else "V / Av"),
                 f"{n(res.tau_max)} {S}  ({res.shear_ratio:.2f} × shear yield Fy/√3)", st])
    rows.append(["First-yield moment My = S Fy", f"{n(res.My)} {Mu}  "
                                                 f"(largest moment is {res.M_max / res.My:.2f} My)",
                 ""])
    if res.Mp:
        rows.append(["Plastic moment Mp = Z Fy", f"{n(res.Mp)} {Mu}", ""])
    for c in res.span_checks:
        if c.allowed > 0:
            st = OK if c.defl <= c.allowed * (1 + 1e-9) else BAD
            lim = f"limit {'2L' if c.overhang else 'L'}/{beam.defl_limit:g} = {n(c.allowed)} {D}"
        else:
            st, lim = "", "no limit set"
        rows.append([f"Deflection, {c.label.lower()}",
                     f"{n(c.defl)} {D} at {n(c.at)} {Lu} = {c.ratio_text}; {lim}", st])
    return rows


def verdict(beam, res):
    """(text, status) one-line conclusion."""
    rows = result_rows(beam, res)
    bad = [r[0].strip() for r in rows if r[2] == BAD]
    if bad:
        return ("Check fails: " + "; ".join(b.split("  ")[0] for b in bad) + ".", BAD)
    return (f"Stresses are below yield and deflections are within L/{beam.defl_limit:g}. "
            "This is not a full code check (see Limitations).", OK)


METHOD = [
    "Classical Euler-Bernoulli beam theory, linear elastic, small deflections.",
    "Reactions: statics; for statically indeterminate beams (fixed ends, propped cantilevers, "
    "continuous spans) the slope-deflection equations of each segment between supports and "
    "loads are solved together, which is exact for this theory.",
    "Shear V and moment M at each section: statics of the free body to its left.",
    "Deflection: EI y'' = M integrated exactly between supports and load points.",
    "Bending stress σ = M c / I at the top and bottom fibres; shear stress τ = V Q / (I b) at "
    "the neutral axis (or V / Av for a custom section).",
    "Deflection limits: spans are compared with L / limit and cantilevers or overhangs with "
    "2L / limit (twice the cantilever length, as in IBC Table 1604.3 note h).",
]

LIMITATIONS = [
    "This is a stress and deflection calculation, not a member design check. It does not "
    "check lateral-torsional buckling, flange or web local buckling, web shear buckling, web "
    "yielding or crippling under concentrated loads, or apply AISC resistance or safety factors.",
    "Shear deformation is ignored, which underestimates deflection of short, deep beams.",
    "Loads act vertically through the shear centre in one plane; torsion and axial load are "
    "not included. Channels and tees loaded off the shear centre also twist.",
    "Section properties come from the plate dimensions without fillets or corner radii; type "
    "tabulated values with a Custom section to match the AISC Manual exactly.",
]
