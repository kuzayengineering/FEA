"""Beam sketch and shear, moment and deflection diagrams (matplotlib)."""
import numpy as np

from .model import BEAM_UNITS

INK = "#191919"
INK2 = "#666666"
GRID = "#e5e7eb"
SERIES = "#257de0"     # the diagrams
LOAD = "#f47230"       # load arrows in the sketch
FILL_ALPHA = 0.18


def _num(v):
    av = abs(v)
    if av == 0:
        return "0"
    if av >= 1000:
        return f"{v:,.0f}"
    if av >= 10:
        return f"{v:.1f}"
    if av >= 1:
        return f"{v:.2f}"
    return f"{v:.3g}"


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#9ca3af")
    ax.tick_params(colors=INK2, labelsize=8)
    ax.grid(True, color=GRID, lw=0.6)
    ax.set_axisbelow(True)


def _sketch(ax, beam, res, us):
    L = beam.length
    ax.set_xlim(-0.04 * L, 1.04 * L)
    ax.set_ylim(-1.0, 1.9)
    ax.axis("off")
    ax.plot([0, L], [0, 0], color=INK, lw=4, solid_capstyle="butt", zorder=3)
    tri = 0.045 * L
    for s in beam.supports:
        x = s.x
        if s.kind == "fixed":
            side = -1 if x < L / 2 else 1
            ax.plot([x, x], [-0.55, 0.55], color=INK, lw=2.5, zorder=4)
            for yy in np.linspace(-0.5, 0.45, 6):
                ax.plot([x, x + side * 0.02 * L], [yy, yy + 0.12], color=INK2, lw=1)
        else:
            ax.fill([x, x - tri / 2, x + tri / 2], [-0.04, -0.45, -0.45], color="white",
                    ec=INK, lw=1.5, zorder=4)
            if s.kind == "roller":
                ax.plot([x - tri / 2, x + tri / 2], [-0.58, -0.58], color=INK, lw=1.5)
                for dx in (-tri / 4, tri / 4):
                    ax.add_patch(__import__("matplotlib").patches.Circle(
                        (x + dx, -0.51), 0.05, fc="white", ec=INK, lw=1, zorder=4))
            else:
                ax.plot([x - tri * 0.7, x + tri * 0.7], [-0.47, -0.47], color=INK, lw=1.5)
    # distributed loads: drawn above the beam, height to scale
    dist = [ld for ld in beam.loads if ld.kind in ("udl", "linear")]
    wmax = max([abs(ld.value) for ld in dist] + [abs(ld.value2) for ld in dist
                                                 if ld.kind == "linear"] + [1e-30])
    # loads that overlap along the beam are stacked one above the other, with room for
    # each label; the whole stack is scaled to fit the sketch
    base, label_h = 0.12, 0.22
    placed = []                           # (a, b, top)
    shapes = []
    for ld in dist:
        a, b = sorted((ld.x, ld.x2))
        w1 = ld.value
        w2 = ld.value2 if ld.kind == "linear" else ld.value
        if ld.x > ld.x2:
            w1, w2 = w2, w1
        h1, h2 = abs(w1) / wmax, abs(w2) / wmax
        y0 = max([top for pa, pb, top in placed if pa < b and a < pb] + [0.0])
        placed.append((a, b, y0 + max(h1, h2) + label_h))
        shapes.append((ld, a, b, w1, w2, y0, h1, h2))
    top = max([t for _, _, t in placed] + [1e-9])
    sc = min(0.7, 1.45 / top)             # stack height in sketch units
    for ld, a, b, w1, w2, y0, h1, h2 in shapes:
        y0, h1, h2 = base + sc * y0, sc * h1, sc * h2
        ax.fill([a, b, b, a], [y0, y0, y0 + h2, y0 + h1], color=LOAD, alpha=0.15, lw=0)
        ax.plot([a, b], [y0 + h1, y0 + h2], color=LOAD, lw=1.5)
        for xx in np.linspace(a, b, max(3, int(12 * (b - a) / L) + 1)):
            hh = h1 + (h2 - h1) * (xx - a) / (b - a)
            if hh > 0.06:
                ax.annotate("", (xx, y0), (xx, y0 + hh),
                            arrowprops=dict(arrowstyle="-|>", color=LOAD, lw=1,
                                            mutation_scale=8))
        txt = (f"{_num(w1)} {us['dist']}" if ld.kind == "udl" or w1 == w2
               else f"{_num(w1)} → {_num(w2)} {us['dist']}") + f" ({ld.case})"
        pts = [p.x for p in beam.loads if p.kind in ("point", "moment")]
        cands = [a + f * (b - a) for f in (0.5, 0.75, 0.25, 0.9, 0.1)]
        lx = max(cands, key=lambda c: min([abs(c - q) for q in pts] + [L]) - 1e-3 * abs(
            c - (a + b) / 2))
        ax.text(lx, y0 + max(h1, h2) + 0.06, txt, ha="center", va="bottom",
                fontsize=8, color=INK)
    for ld in beam.loads:
        x = ld.x
        if ld.kind == "point":
            down = ld.value >= 0
            y_tail, y_head = (1.45, 0.1) if down else (-0.95, -0.1)
            ax.annotate("", (x, y_head), (x, y_tail),
                        arrowprops=dict(arrowstyle="-|>", color=LOAD, lw=2, mutation_scale=14))
            ax.text(x, 1.5 if down else -1.0, f"{_num(abs(ld.value))} {us['force']}" + ("" if down else " up") + f" ({ld.case})",
                    ha="center",
                    va="bottom" if down else "top", fontsize=8, color=INK)
        elif ld.kind == "moment":
            from matplotlib.patches import FancyArrowPatch
            cw = ld.value >= 0
            r = 0.035 * L
            p = FancyArrowPatch((x - r, 0.35), (x + r, 0.35),
                                connectionstyle=f"arc3,rad={-1.2 if cw else 1.2}",
                                arrowstyle="-|>", mutation_scale=12, color=LOAD, lw=1.8)
            if not cw:
                p = FancyArrowPatch((x + r, 0.35), (x - r, 0.35),
                                    connectionstyle="arc3,rad=1.2", arrowstyle="-|>",
                                    mutation_scale=12, color=LOAD, lw=1.8)
            ax.add_patch(p)
            ax.text(x, 1.0, f"{_num(abs(ld.value))} {us['moment']} "
                            f"{'clockwise' if cw else 'counterclockwise'} ({ld.case})",
                    ha="center", va="bottom", fontsize=8, color=INK)
    sw = f"; plus self weight {_num(res.self_weight)} {us['weight']} (D)" if res and \
        res.self_weight else ""
    ax.set_title(f"Service loads and supports{sw}", fontsize=9.5, color=INK, loc="left")


def _diagram(ax, x, y, title, unit, mark=()):
    ax.fill_between(x, 0, y, color=SERIES, alpha=FILL_ALPHA, lw=0)
    ax.plot(x, y, color=SERIES, lw=2)
    ax.axhline(0, color=INK2, lw=0.8)
    ax.set_title(f"{title} ({unit})", fontsize=9.5, color=INK, loc="left")
    lo, hi = float(np.min(y)), float(np.max(y))
    span = max(hi - lo, 1e-30)
    ax.set_ylim(lo - 0.22 * span, hi + 0.22 * span)
    for xv, yv in mark:
        if yv == 0:
            continue
        ax.plot([xv], [yv], "o", ms=5, color=SERIES, mec="white", mew=1.2, zorder=5)
        ax.annotate(f"{_num(yv)} at {_num(xv)}", (xv, yv),
                    xytext=(6, 6 if yv > 0 else -12), textcoords="offset points", fontsize=8,
                    color=INK)


def beam_figure(beam, res, fig=None, view=""):
    """Draw the sketch and the three diagrams on a matplotlib figure."""
    if fig is None:
        from matplotlib.figure import Figure
        fig = Figure(figsize=(8, 9), dpi=100)
    fig.clear()
    fig.set_facecolor("white")
    us = BEAM_UNITS[beam.units]
    gs = fig.add_gridspec(4, 1, height_ratios=[1.15, 1, 1, 1], hspace=0.55)
    a0 = fig.add_subplot(gs[0])
    _sketch(a0, beam, res, us)
    if view:
        a0.text(1.0, 1.0, f"Diagrams: {view.replace('  ', ' ')}", transform=a0.transAxes,
                ha="right", va="bottom", fontsize=9, color=INK2)
    if res is None:
        return fig
    axes = [fig.add_subplot(gs[i], sharex=a0) for i in (1, 2, 3)]
    for ax in axes:
        _style(ax)
    i = int(np.argmax(np.abs(res.V)))
    _diagram(axes[0], res.x, res.V, "Shear", us["force"], [(res.x[i], res.V[i])])
    _diagram(axes[1], res.x, res.M, "Bending moment, + = sagging", us["moment"],
             [(res.M_pos_at, res.M_pos), (res.M_neg_at, res.M_neg)])
    d, at = res.defl_max
    _diagram(axes[2], res.x, res.y, "Deflection, + = up", us["defl"], [(at, d)])
    axes[2].set_xlabel(f"Position along the beam ({us['length']})", fontsize=8.5, color=INK2)
    for ax in axes[:2]:
        ax.tick_params(labelbottom=False)
    a0.set_xlim(-0.04 * beam.length, 1.04 * beam.length)
    w_px, h_px = fig.get_figwidth() * fig.dpi, fig.get_figheight() * fig.dpi
    fig.subplots_adjust(left=min(0.12, 70 / w_px), right=1 - 20 / w_px, top=1 - 28 / h_px,
                        bottom=52 / h_px)
    return fig
