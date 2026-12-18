"""Plain-language summaries of results (shared by the results panel and the PDF report)."""
import numpy as np

from ..units import UNIT_SYSTEMS


def key_numbers(study, res, step):
    us = UNIT_SYSTEMS[res.units]
    sf = us["stress_show_factor"]
    sm = res.summary(step)
    out = dict(
        lam=sm["lam"],
        vm=sm["vm_max"] * sf, vm_qp=sm["vm_max_qp"] * sf, vm_at=sm["vm_at"],
        Fy=res.Fy * sf, ratio=sm["yield_ratio"],
        u=sm["u_max"], u_at=sm["u_at"], peeq=sm["peeq_max"],
        S=us["stress_show"], L=us["length"], F=us["force"],
    )
    return out


def verdict(study, res):
    """(text, colour) for the elastic-plastic pass/fail, or None."""
    if res.analysis != "plastic":
        return None
    req = study.analysis.required_factor
    tes = res.info.get("tes_factor")
    last = res.info.get("last_factor", 0)
    if not req:
        return None
    if tes:
        ok = tes >= req
        return (f"{'PASSES' if ok else 'DOES NOT PASS'}: collapse at {tes:.2f} × the loads, "
                f"required {req:g}", "#15803d" if ok else "#b91c1c")
    if last >= req:
        return (f"PASSES: carried {last:.2f} × the loads with no collapse, required {req:g}",
                "#15803d")
    return (f"DOES NOT PASS: the solver could only reach {last:.2f} × the loads, "
            f"required {req:g}", "#b91c1c")


def results_html(study, res, step):
    k = key_numbers(study, res, step)
    S, L, F = k["S"], k["L"], k["F"]
    h = []
    if res.analysis == "plastic":
        h.append(f"<p><b>Showing load factor {k['lam']:.3f}</b> "
                 f"({'your loads' if abs(k['lam'] - 1) < 1e-9 else 'loads × ' + format(k['lam'], '.3f')})</p>")
        tes = res.info.get("tes_factor")
        h.append("<p><b>Collapse:</b> ")
        if tes:
            h.append(f"load factor <b>{tes:.3f}</b> (twice-elastic-slope method). ")
        else:
            h.append("not reached by the twice-elastic-slope test. ")
        h.append(f"Highest load factor solved: {res.info.get('last_factor', 0):.3f}, "
                 f"stopped because {res.info.get('stop_reason', '')}.</p>")
        v = verdict(study, res)
        if v:
            h.append(f"<p style='color:{v[1]}; font-weight:bold'>{v[0]}</p>")
    ratio = k["ratio"]
    col = "#b91c1c" if ratio and ratio > 1 else "#15803d"
    h.append("<table cellspacing=0 cellpadding=2>")
    h.append(f"<tr><td>Max von Mises stress</td><td align=right><b>{k['vm']:.4g} {S}</b></td></tr>")
    h.append(f"<tr><td>&nbsp;&nbsp;at</td><td align=right>({', '.join(f'{c:.3g}' for c in k['vm_at'])}) {L}</td></tr>")
    h.append(f"<tr><td>&nbsp;&nbsp;unaveraged (element)</td><td align=right>{k['vm_qp']:.4g} {S}</td></tr>")
    h.append(f"<tr><td>Yield stress Fy</td><td align=right>{k['Fy']:.4g} {S}</td></tr>")
    h.append(f"<tr><td>Max stress / Fy</td><td align=right style='color:{col}'><b>{ratio:.2f}</b></td></tr>")
    h.append(f"<tr><td>Max displacement</td><td align=right><b>{k['u']:.4g} {L}</b></td></tr>")
    if res.analysis == "plastic":
        h.append(f"<tr><td>Max plastic strain</td><td align=right>{k['peeq']:.4g}</td></tr>")
    h.append("</table>")
    st = res.steps[step]
    if res.support_names:
        h.append(f"<p><b>Support reactions on the part</b> ({F})</p><table cellspacing=0 cellpadding=2>"
                 "<tr><th align=left>Support</th><th>X</th><th>Y</th><th>Z</th></tr>")
        for n, r in zip(res.support_names, st.reactions):
            h.append(f"<tr><td>{n}</td>" + "".join(f"<td align=right>{v:,.0f}</td>" for v in r) + "</tr>")
        tot = np.sum(st.reactions, axis=0)
        h.append("<tr><td><i>Total</i></td>" + "".join(f"<td align=right><i>{v:,.0f}</i></td>" for v in tot) + "</tr>")
        h.append("</table>")
    if res.bolts:
        h.append(f"<p><b>Bolt tensions</b> ({F})</p><table cellspacing=0 cellpadding=2>")
        for (o, lab, c), t in zip(res.bolts, st.bolts):
            h.append(f"<tr><td>{lab}</td><td align=right>{t:,.0f}</td>"
                     f"<td>&nbsp;at ({c[0]:.3g}, {c[1]:.3g}, {c[2]:.3g})</td></tr>")
        h.append("</table>")
    err = res.info.get("equilibrium_error")
    if err is not None:
        h.append(f"<p style='color:#4b5563'>Check: reactions balance the loads to within "
                 f"{err:.2%}.</p>")
    for w in res.warnings:
        h.append(f"<p style='color:#b45309'>Note: {w}</p>")
    return "".join(h)
