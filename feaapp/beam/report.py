"""PDF calculation sheet for the beam calculator."""
import datetime
import os
import tempfile

from .. import __version__
from ..report import _asset, APP_NAME
from .figure import beam_figure
from .model import BEAM_UNITS
from . import summary as sm

STATUS_HEX = {sm.OK: "#15803d", sm.WARN: "#b45309", sm.BAD: "#b91c1c"}
STATUS_WORDS = {sm.OK: "OK", sm.WARN: "Note", sm.BAD: "FAILS"}


def _fonts():
    """DejaVu Sans (shipped with matplotlib) has the symbols the standard PDF fonts lack:
    superscript 4, sigma, tau, square root."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.lib.fonts import addMapping
    import matplotlib
    try:
        pdfmetrics.getFont("DejaVuSans")
        return "DejaVuSans"
    except KeyError:
        pass
    d = os.path.join(matplotlib.get_data_path(), "fonts", "ttf")
    try:
        pdfmetrics.registerFont(TTFont("DejaVuSans", os.path.join(d, "DejaVuSans.ttf")))
        pdfmetrics.registerFont(TTFont("DejaVuSans-Bold", os.path.join(d, "DejaVuSans-Bold.ttf")))
    except Exception:
        return "Helvetica"
    addMapping("DejaVuSans", 0, 0, "DejaVuSans")
    addMapping("DejaVuSans", 1, 0, "DejaVuSans-Bold")
    addMapping("DejaVuSans", 0, 1, "DejaVuSans")
    addMapping("DejaVuSans", 1, 1, "DejaVuSans-Bold")
    return "DejaVuSans"


def make_beam_report(beam, ev, path, title="", project="", prepared_by="", notes=""):
    """ev: summary.Evaluation (or a Beam is solved here when ev is None)."""
    if ev is None:
        ev = sm.evaluate(beam)
    res = ev.service
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import letter
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
                                    Image, KeepTogether)
    from matplotlib.figure import Figure

    us = BEAM_UNITS[beam.units]
    title = title or beam.title
    ss = getSampleStyleSheet()
    font = _fonts()
    bold = font + "-Bold" if font != "Helvetica" else "Helvetica-Bold"
    body = ParagraphStyle("b", parent=ss["BodyText"], fontName=font, fontSize=9, leading=12)
    small = ParagraphStyle("s", parent=body, fontSize=8, leading=10.5,
                           textColor=colors.HexColor("#374151"))
    h1 = ParagraphStyle("h1", parent=ss["Heading1"], fontName=bold, fontSize=17, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontName=bold, fontSize=12.5, spaceBefore=10, spaceAfter=4,
                        textColor=colors.HexColor("#1e3a8a"))
    W = 7.0 * inch

    def P(t, style=body):
        return Paragraph(t, style)

    def esc(t):
        return (str(t).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))

    def table(rows, widths, header=True):
        rows = [[c if not isinstance(c, str) else P(esc(c), small) for c in r] for r in rows]
        t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
        st = [("VALIGN", (0, 0), (-1, -1), "TOP"),
              ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
              ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]
        if header:
            st.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")))
        t.setStyle(TableStyle(st))
        return t

    date = datetime.date.today().strftime("%B %d, %Y")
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
        c.drawString(0.75 * inch, 0.48 * inch, f"{APP_NAME} {__version__} - beam calculator"
                     + (f"   Prepared by {prepared_by}" if prepared_by else ""))
        c.drawRightString(7.75 * inch, 0.48 * inch, f"Page {doc.page}")
        c.restoreState()

    doc = SimpleDocTemplate(path, pagesize=letter, leftMargin=0.75 * inch, rightMargin=0.75 * inch,
                            topMargin=1.0 * inch, bottomMargin=0.85 * inch, title=title,
                            author=prepared_by or APP_NAME)
    story = [P(esc(title), h1)]
    if project:
        story.append(P(f"Project: {esc(project)}"))
    story.append(P(date + (f" &nbsp;&nbsp; Prepared by: {esc(prepared_by)}" if prepared_by
                           else "")))
    if notes:
        story += [Spacer(1, 6), P(esc(notes).replace("\n", "<br/>"))]

    # ---- conclusion
    d = ev.design
    text, st = sm.verdict(beam, ev)
    story += [P("Conclusion", h2),
              P(f"<font color='{STATUS_HEX[st]}'><b>{esc(text)}</b></font>")]
    for w in res.warnings:
        story.append(P(f"<font color='#b45309'><b>Note:</b></font> {esc(w)}"))

    # ---- inputs
    sup, lds = sm.input_tables(beam, res)
    story.append(P("Beam, supports and loads", h2))
    story.append(P(f"Length {sm.n(beam.length)} {us['length']}. Service (unfactored) loads; "
                   f"positive downward, moments positive clockwise, positions from the left end."))
    story.append(Spacer(1, 4))
    story.append(table(sup, [0.8 * inch, 2.4 * inch, 1.6 * inch]))
    story.append(Spacer(1, 6))
    story.append(table(lds, [1.5 * inch, 0.6 * inch, 1.2 * inch, 2.2 * inch, 1.5 * inch]))
    story.append(P("Section and material", h2))
    story.append(table(sm.section_rows(beam, res), [2.4 * inch, W - 2.4 * inch], header=False))
    story.append(P("Design basis", h2))
    story.append(table(sm.design_input_rows(beam), [2.4 * inch, W - 2.4 * inch], header=False))

    # ---- diagrams for the governing strength combination and for service loads
    tmp = tempfile.mkdtemp(prefix="feaapp_beam_")
    pngs = []
    shown = [ev.default] + (["D + L  (service)"] if ev.default != "D + L  (service)" else [])
    for i, key in enumerate(shown):
        png = os.path.join(tmp, f"diagrams{i}.png")
        fig = Figure(figsize=(8, 8.6), dpi=100)
        beam_figure(beam, ev.views[key], fig, key)
        fig.savefig(png, dpi=160)
        pngs.append(png)
        label = key.replace("  ", " ")
        story.append(KeepTogether([P(f"Diagrams: {esc(label)}", h2),
                                   Image(png, width=W, height=W * 8.6 / 8)]))

    # ---- reactions
    story.append(P("Support reactions (positive up; moments counterclockwise)", h2))
    rr = sm.reaction_rows(beam, ev)
    ncol = len(rr[0]) - 1
    story.append(table(rr, [1.1 * inch] + [(W - 1.1 * inch) / ncol] * ncol))

    # ---- AISC checks
    story.append(P("Member checks" + (f" (AISC 360-16, {beam.method})" if d.applicable
                                       else ""), h2))
    if not d.applicable:
        story.append(P(f"<b>No AISC member check:</b> {esc(d.reason)}"))
    if d.applicable and d.classes:
        rows = [["Element", "λ", "λp", "λr", "Class"]] + sm.class_rows(d)
        story.append(table(rows, [2.2 * inch, 1.0 * inch, 1.0 * inch, 1.0 * inch, 1.8 * inch]))
        story.append(Spacer(1, 6))
    rows = [["Check", "Demand", "Capacity", "Ratio", "", "AISC"]]
    for r in d.rows:
        badge = P(f"<font color='{STATUS_HEX[r.status]}'><b>{STATUS_WORDS[r.status]}</b></font>",
                  small)
        rows.append([P(f"{esc(r.item)}<br/><font size='6.5' color='#6b7280'>{esc(r.detail)}"
                       f"</font>", small), r.demand, r.capacity, f"{r.ratio:.2f}", badge, r.ref])
    story.append(table(rows, [2.4 * inch, 1.3 * inch, 1.45 * inch, 0.45 * inch, 0.6 * inch,
                              0.8 * inch]))
    for note in d.notes:
        story.append(P(f"<font color='#b45309'><b>Note:</b></font> {esc(note)}", small))
    if d.applicable and d.props_rows:
        story.append(Spacer(1, 4))
        story.append(P("Properties used: " + ", ".join(f"{k} = {sm.n(v)} {u}"
                                                       for k, v, u in d.props_rows), small))

    # ---- elastic results, service
    story.append(P("Analysis results, service loads (D + L)", h2))
    rows = [["Item", "Value", ""]]
    for label, value, status in sm.result_rows(beam, res, checks=not d.applicable):
        badge = (P(f"<font color='{STATUS_HEX[status]}'><b>{STATUS_WORDS[status]}</b></font>",
                   small) if status else "")
        rows.append([label.strip(), value, badge])
    story.append(table(rows, [2.3 * inch, 3.9 * inch, 0.8 * inch]))

    story.append(P("Method", h2))
    for m in sm.METHOD:
        story.append(P("• " + esc(m), small))
    story.append(P("Limitations", h2))
    for m in sm.LIMITATIONS:
        story.append(P("• " + esc(m), small))
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    try:
        for png in pngs:
            os.remove(png)
        os.rmdir(tmp)
    except OSError:
        pass
    return path
