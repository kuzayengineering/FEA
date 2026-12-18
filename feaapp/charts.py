"""Charts (matplotlib), used on screen and in the PDF report."""
import numpy as np


def curve_figure(study, res, figsize=(7, 4.5)):
    """Load factor against deflection of the monitor point, with the twice-elastic-slope line."""
    from matplotlib.figure import Figure
    from .units import UNIT_SYSTEMS
    L = UNIT_SYSTEMS[res.units]["length"]
    fig = Figure(figsize=figsize, dpi=100)
    ax = fig.add_subplot(111)
    d = np.r_[0, [s.monitor for s in res.steps]]
    lam = np.r_[0, [s.lam for s in res.steps]]
    ax.plot(d, lam, "o-", color="#1d4ed8", lw=2, ms=4, label="FE result")
    if len(d) > 1 and d[1] > 0:
        k = lam[1] / d[1]
        xs = np.array([0, d.max() * 1.05])
        ax.plot(xs, k * xs, ":", color="#6b7280", label="Elastic slope")
        ax.plot(xs, 0.5 * k * xs, "--", color="#b91c1c", label="Twice-elastic-slope line")
    tes = res.info.get("tes_factor")
    if tes:
        ax.axhline(tes, color="#b91c1c", lw=0.8)
        ax.text(0.02, tes, f"  collapse {tes:.2f}", va="bottom", color="#b91c1c",
                transform=ax.get_yaxis_transform())
    req = study.analysis.required_factor if study is not None else 0
    if req:
        ax.axhline(req, color="#15803d", lw=1.2, ls="-.")
        ax.text(0.98, req, f"required {req:g}  ", va="bottom", ha="right", color="#15803d",
                transform=ax.get_yaxis_transform())
    ax.axhline(1.0, color="#9ca3af", lw=0.8)
    ax.set_xlabel(f"Deflection of monitor point ({L})")
    ax.set_ylabel("Load factor (× your loads)")
    p = res.info.get("monitor_point")
    if p:
        ax.set_title(f"Load-deflection, monitor point at ({p[0]:.3g}, {p[1]:.3g}, {p[2]:.3g})",
                     fontsize=10)
    ax.set_xlim(left=0)
    ax.set_ylim(bottom=0, top=max(lam.max(), req or 0) * 1.12)
    ax.grid(alpha=0.3)
    ax.legend(loc="lower right", fontsize=8)
    fig.tight_layout()
    return fig
