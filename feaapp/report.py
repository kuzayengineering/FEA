"""PDF calculation report."""
import datetime
import os
import tempfile

import numpy as np

from .study import SUPPORT_TYPES, LOAD_TYPES, ANALYSIS_TYPES
from .units import UNIT_SYSTEMS
from . import __version__

APP_NAME = "Kuzay Engineering FEA"


def _asset(name):
    import sys
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, "assets", name)


def _support_detail(it, us):
    p, L = it.params, us["length"]
    if it.kind == "fixed_dirs":
        return "holds " + ", ".join(c.upper() for c in "xyz" if p.get(c))
    if it.kind == "bolt":
        k = f"k = {p['stiffness']:,.4g} {us['stiffness']}" if p.get("stiffness") else \
            f"d = {p.get('bolt_dia', 0):g} {L}, grip {p.get('grip', 0):g} {L}"
        return (f"{k}, washer OD {p.get('washer_od', 0):g} {L}, head at {p.get('head_end', '+')} end"
                + (", takes shear" if p.get("shear", True) else ""))
    if it.kind == "elastic":
        return (f"{p.get('k', 0):,.4g} {us['foundation']}, {p.get('direction', 'normal')}"
                + (", compression only" if p.get("compression_only") else ""))
    return ""


def _load_detail(it, us):
    p, F = it.params, us["force"]
    if it.kind in ("force", "bearing"):
        s = f"({p.get('fx', 0):,.5g}, {p.get('fy', 0):,.5g}, {p.get('fz', 0):,.5g}) {F}"
        if it.kind == "bearing":
            s += " per hole"
            if p.get("ring_od"):
                s += f", ear ring OD {p['ring_od']:g} {us['length']}"
        return s
    if it.kind == "pressure":
        return f"{p.get('p', 0):,.5g} {us['stress']}"
    if it.kind == "gravity":
        return f"toward {p.get('direction', '-z').upper()}, × {p.get('factor', 1):g}"
    return ""


def make_report(study, geom, path, title="", project="", prepared_by="", notes="", log=print):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image,
                                    PageBreak, KeepTogether)
    from .render import picture_model, picture_results, auto_scale
    from .gui.report_text import key_numbers, verdict

    res = study.results
    us = UNIT_SYSTEMS[study.units]
    L, F, S = us["length"], us["force"], us["stress_show"]
    sf = us["stress_show_factor"]
    tmp = tempfile.mkdtemp(prefix="feaapp_report_")
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9.5, leading=12.5)
    small = ParagraphStyle("s", parent=body, fontSize=8, leading=10, textColor=colors.HexColor("#4b5563"))
    h1 = ParagraphStyle("h1", parent=ss["Heading1"], fontSize=17, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontSize=12.5, spaceBefore=10, spaceAfter=4,
                        textColor=colors.HexColor("#1e3a8a"))
    W = 7.0 * inch

    def table(rows, widths, header=True, font=8.5):
        t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
        st = [("FONT", (0, 0), (-1, -1), "Helvetica", font),
              ("VALIGN", (0, 0), (-1, -1), "TOP"),
              ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
              ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
        if header:
            st += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                   ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", font)]
        t.setStyle(TableStyle(st))
        return t

    def P(t, style=body):
        return Paragraph(t, style)

    date = datetime.date.today().strftime("%B %d, %Y")
    title = title or study.title
    logo = _asset("logo.png")

    def on_page(c, doc):
        c.saveState()
        if os.path.exists(logo):
            c.drawImage(logo, 0.75 * inch, 10.28 * inch, width=1.9 * inch, height=0.594 * inch,
                        preserveAspectRatio=True, mask="auto")
        c.setFont("Helvetica", 8)
        c.setFillColor(colors.HexColor("#374151"))
        c.drawRightString(7.75 * inch, 10.62 * inch, title[:90])
        c.drawRightString(7.75 * inch, 10.48 * inch, (project + "   " if project else "") + date)
        c.setStrokeColor(colors.HexColor("#94a3b8"))
        c.line(0.75 * inch, 10.22 * inch, 7.75 * inch, 10.22 * inch)
        c.line(0.75 * inch, 0.65 * inch, 7.75 * inch, 0.65 * inch)
        c.drawString(0.75 * inch, 0.48 * inch, f"{APP_NAME} {__version__}"
                     + (f"   Prepared by {prepared_by}" if prepared_by else ""))
        c.drawRightString(7.75 * inch, 0.48 * inch, f"Page {doc.page}")
        c.restoreState()

    doc = SimpleDocTemplate(path, pagesize=letter, leftMargin=0.75 * inch, rightMargin=0.75 * inch,
                            topMargin=1.0 * inch, bottomMargin=0.85 * inch, title=title,
                            author=prepared_by or APP_NAME)
    story = [P(title, h1)]
    if project:
        story.append(P(f"Project: {project}"))
    story.append(P(f"{date}" + (f" &nbsp;&nbsp; Prepared by: {prepared_by}" if prepared_by else "")))
    if notes:
        story += [Spacer(1, 6), P(notes.replace("\n", "<br/>"))]

    # ---------------------------------------------------------------- summary
    step1 = res.step_index("service")
    k = key_numbers(study, res, step1)
    story.append(P("Summary", h2))
    rows = [["Item", "Value"],
            ["Analysis", ANALYSIS_TYPES[res.analysis]],
            [f"Max von Mises stress at your loads", f"{k['vm']:.4g} {S}  (Fy = {k['Fy']:.4g} {S}, ratio {k['ratio']:.2f})"],
            ["Max displacement at your loads", f"{k['u']:.4g} {L}"]]
    if res.analysis == "plastic":
        tes = res.info.get("tes_factor")
        rows.append(["Collapse load factor (twice-elastic-slope)", f"{tes:.3f}" if tes else "not reached"])
        rows.append(["Highest load factor solved", f"{res.info.get('last_factor', 0):.3f} "
                                                   f"({res.info.get('stop_reason', '')})"])
        if study.analysis.required_factor:
            rows.append(["Required load factor", f"{study.analysis.required_factor:g}"])
    story.append(table([[P(a, body), P(b, body)] for a, b in rows], [2.6 * inch, W - 2.6 * inch]))
    v = verdict(study, res)
    if v:
        story += [Spacer(1, 6), P(f"<font color='{v[1]}'><b>{v[0]}</b></font>",
                                  ParagraphStyle("v", parent=body, fontSize=12, leading=15))]
    elif res.analysis == "linear":
        word = "below" if k["ratio"] < 1 else "above"
        story += [Spacer(1, 4), P(f"The peak (nodal-averaged) von Mises stress is {word} yield. "
                                  "Judge it against your design criteria: peaks at holes, sharp "
                                  "corners and supports are often local and mesh-dependent.")]

    # ------------------------------------------------------------------ model
    story.append(P("Model", h2))
    dims = geom.bbox[3:] - geom.bbox[:3] if geom is not None else np.zeros(3)
    m = study.material
    info = res.info
    rows = [["Geometry", f"{study.step_name} (file in {geom.file_units if geom else '?'}), "
                         f"{dims[0]:.4g} × {dims[1]:.4g} × {dims[2]:.4g} {L}"],
            ["Units", us["label"]],
            ["Material", f"{m.name}: E = {m.E(study.units) * sf:,.5g} {S}, ν = {m.nu:g}, "
                         f"Fy = {m.Fy(study.units) * sf:.4g} {S}, Fu = {m.Fu(study.units) * sf:.4g} {S}"],
            ["Mesh", f"{info.get('n_elements', 0):,} ten-node tetrahedra, {info.get('n_nodes', 0):,} nodes, "
                     f"nominal size {info.get('element_size', 0):.3g} {L}"
                     + (f", {len(study.mesh.refinements)} local refinement(s)" if study.mesh.refinements else "")]]
    if res.analysis == "plastic":
        rows.append(["Plasticity", f"von Mises, hardening slope {study.analysis.hardening:g} E after "
                                   f"yield, load raised in automatic steps to {study.analysis.max_factor:g}"])
    story.append(table([[P(a), P(b)] for a, b in rows], [1.3 * inch, W - 1.3 * inch], header=False))

    story.append(P("Supports", h2))
    rows = [["Name", "Type", "Faces", "Details"]]
    for it in study.supports:
        if it.enabled:
            rows.append([P(it.name), P(SUPPORT_TYPES[it.kind]["label"]),
                         P(", ".join(map(str, it.faces))), P(_support_detail(it, us))])
    story.append(table(rows, [1.3 * inch, 1.7 * inch, 1.0 * inch, W - 4.0 * inch]))
    story.append(P("Loads", h2))
    rows = [["Name", "Type", "Faces", "Value", f"Resultant X, Y, Z ({F})"]]
    res_by_name = {n: r for n, _, r in res.load_table}
    for it in study.loads:
        if it.enabled:
            r = res_by_name.get(it.name, [0, 0, 0])
            rows.append([P(it.name), P(LOAD_TYPES[it.kind]["label"]), P(", ".join(map(str, it.faces)) or "-"),
                         P(_load_detail(it, us)), P(", ".join(f"{x:,.0f}" for x in r))])
    story.append(table(rows, [1.1 * inch, 1.3 * inch, 0.7 * inch, 2.1 * inch, W - 5.2 * inch]))

    if geom is not None:
        log("Drawing the model ...")
        a = picture_model(study, geom, os.path.join(tmp, "model1.png"), "iso")
        b = picture_model(study, geom, os.path.join(tmp, "model2.png"), "iso2")
        hw = W / 2 - 4
        pics = Table([[Image(a, width=hw, height=hw * 0.8), Image(b, width=hw, height=hw * 0.8)]],
                     colWidths=[W / 2, W / 2])
        story += [Spacer(1, 8), KeepTogether([pics,
                  P("Model: supports and loads shown in colour (blues/greens = supports, "
                    "reds/oranges = loads, arrows = load directions), seen from two sides.", small)])]

    # --------------------------------------------------------------- results
    def result_pics(step, label):
        out = []
        ky = key_numbers(study, res, step)
        f1, scale = picture_results(res, "vm", step, os.path.join(tmp, f"vm{step}.png"),
                                    clim=(0, res.Fy * sf), above_yield=True)
        out += [Image(f1, width=W, height=W * 9 / 14),
                P(f"von Mises stress {label}, {S}. Colour scale runs 0 to Fy; dark red is above "
                  f"yield. Max {ky['vm']:.4g} {S} (nodal average), {ky['vm_qp']:.4g} {S} at an "
                  f"element integration point. Deflections drawn × {scale:.3g}.", small),
                Spacer(1, 6)]
        f2, scale = picture_results(res, "umag", step, os.path.join(tmp, f"u{step}.png"))
        out += [Image(f2, width=W, height=W * 9 / 14),
                P(f"Total displacement {label}, {L}. Max {ky['u']:.4g} {L}. Deflections drawn "
                  f"× {scale:.3g}.", small)]
        return out

    log("Drawing the results ...")
    story += [PageBreak(), P("Results at your loads (load factor 1.0)", h2)]
    story += result_pics(step1, "at your loads")
    story += [PageBreak(), P("Support reactions and bolt forces at your loads", h2)]
    st = res.steps[step1]
    rows = [["Support", f"X ({F})", f"Y ({F})", f"Z ({F})"]]
    for n, r in zip(res.support_names, st.reactions):
        rows.append([n] + [f"{x:,.0f}" for x in r])
    tot = np.sum(st.reactions, axis=0)
    rows.append(["Total"] + [f"{x:,.0f}" for x in tot])
    app = res.info.get("applied_total", [0, 0, 0])
    rows.append(["Applied loads"] + [f"{x:,.0f}" for x in app])
    story.append(table(rows, [2.5 * inch] + [1.5 * inch] * 3))
    err = res.info.get("equilibrium_error")
    if err is not None:
        story.append(P(f"Reactions balance the applied loads to within {err:.2%}.", small))
    if res.bolts:
        rows = [["Bolt", f"Tension ({F})", "Location"]]
        for (o, lab, c), t in zip(res.bolts, st.bolts):
            rows.append([lab, f"{t:,.0f}", f"({c[0]:.4g}, {c[1]:.4g}, {c[2]:.4g})"])
        story += [Spacer(1, 8), table(rows, [2.5 * inch, 1.5 * inch, 3.0 * inch])]

    if res.analysis == "plastic":
        from .charts import curve_figure
        story += [P("Load-up to collapse", h2)]
        fig = curve_figure(study, res, figsize=(7, 4.2))
        cp = os.path.join(tmp, "curve.png")
        fig.savefig(cp, dpi=160)
        story += [Image(cp, width=W, height=W * 4.2 / 7)]
        rows = [["Load factor", f"Monitor defl. ({L})", "Max plastic strain", f"Max VM ({S})"]
                + ([b[1] for b in res.bolts][:4])]
        for s in res.steps:
            rows.append([f"{s.lam:.3f}", f"{s.monitor:.4g}", f"{s.peeq.max():.4f}",
                         f"{s.vm_max_qp * sf:.4g}"] + [f"{t:,.0f}" for t in s.bolts[:4]])
        nb = min(len(res.bolts), 4)
        story += [Spacer(1, 6), table(rows, [1.0 * inch, 1.3 * inch, 1.2 * inch, 1.1 * inch]
                                      + [(W - 4.6 * inch) / max(nb, 1)] * nb, font=7.5)]
        last = res.step_index("last")
        if last != step1:
            story += [PageBreak(), P(f"Results at the highest load solved "
                                     f"(load factor {res.steps[last].lam:.3f})", h2)]
            f3, scale = picture_results(res, "peeq", last, os.path.join(tmp, "peeq.png"))
            story += [Image(f3, width=W, height=W * 9 / 14),
                      P(f"Equivalent plastic strain at load factor {res.steps[last].lam:.3f}. "
                        f"Deflections drawn × {scale:.3g}.", small), Spacer(1, 6)]
            f4, scale = picture_results(res, "vm", last, os.path.join(tmp, "vmlast.png"),
                                        clim=(0, res.Fy * sf), above_yield=True)
            story += [Image(f4, width=W, height=W * 9 / 14),
                      P(f"von Mises stress at load factor {res.steps[last].lam:.3f}, {S}.", small)]

    # ------------------------------------------------------------ limitations
    story += [P("Method and limitations", h2)]
    lim = [
        "Finite element model of the solid part with 10-node (quadratic) tetrahedral elements. "
        "Stresses are averaged at the nodes; the largest unaveraged value is also reported.",
        "Supports that bear on a rigid surface or bolts can lift off; this is solved by repeating "
        "the analysis until the contact pattern stops changing. Contact is frictionless and "
        "bolts have no pretension.",
        "Local peaks at sharp corners, point-like supports and where supports or bolts are "
        "modelled as rigid are partly artificial and get worse as the mesh is refined. Judge "
        "them with engineering sense.",
        "The elastic-plastic analysis uses von Mises yielding with a nearly flat stress-strain "
        "curve after yield, and small displacements. The collapse factor is taken by the "
        "twice-elastic-slope method. Collapse loads come out somewhat high on coarse meshes "
        "(about 10% with two elements through a plate's thickness, a few percent with four or "
        "more), so confirm them on a refined mesh. It does not check buckling, fatigue, "
        "fracture or weld and bolt strength, which must be checked separately.",
        "This is a preliminary engineering tool, not verified commercial software. Confirm "
        "governing results by hand calculation or with a QA'd program before they go into a "
        "sealed calculation.",
    ]
    for t in lim:
        story.append(P("• " + t))
    for w in res.warnings:
        story.append(P("<font color='#b45309'>Note: " + w + "</font>"))
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return path
