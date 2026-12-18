"""Drawing the model and results with PyVista (used on screen and for report pictures)."""
import numpy as np
import pyvista as pv

from .results import FIELDS
from .units import UNIT_SYSTEMS

BASE = np.array([205, 208, 214], np.uint8)
SUPPORT_COLOR = {"fixed": (40, 110, 230), "fixed_dirs": (0, 150, 200), "frictionless": (0, 160, 140),
                 "compression_only": (60, 160, 60), "bolt": (110, 70, 210), "elastic": (120, 140, 40)}
LOAD_COLOR = {"force": (220, 50, 40), "pressure": (235, 130, 0), "bearing": (200, 0, 110),
              "gravity": (150, 90, 40)}


def item_color(category, kind):
    if category == "support":
        return SUPPORT_COLOR.get(kind, (40, 110, 230))
    if category == "load":
        return LOAD_COLOR.get(kind, (220, 50, 40))
    return (150, 60, 200)


def blend(c, f=0.45):
    return tuple(int(v) for v in (np.array(c) * f + BASE * (1 - f)))


def tri6_to_tri3(tris):
    """Split each 6-node triangle into 4 flat triangles for display."""
    t = tris
    return np.vstack([t[:, [0, 3, 5]], t[:, [3, 1, 4]], t[:, [5, 4, 2]], t[:, [3, 4, 5]]])


def tri6_edges(tris):
    segs = np.vstack([tris[:, [0, 3]], tris[:, [3, 1]], tris[:, [1, 4]], tris[:, [4, 2]],
                      tris[:, [2, 5]], tris[:, [5, 0]]])
    return np.unique(np.sort(segs, axis=1), axis=0)


def lines_polydata(points, segs):
    cells = np.hstack([np.full((len(segs), 1), 2), segs]).ravel()
    return pv.PolyData(points, lines=cells)


def tri_polydata(points, tris):
    return pv.PolyData(points, np.hstack([np.full((len(tris), 1), 3), tris]).ravel())


def feature_edges(res):
    """Sharp outline edges of the undeformed part (for the ghost outline)."""
    cached = getattr(res, "_outline", None)
    if cached is not None:
        return cached
    tri3 = res.tris[:, :3]
    P = res.nodes
    n = np.cross(P[tri3[:, 1]] - P[tri3[:, 0]], P[tri3[:, 2]] - P[tri3[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1), 1e-300)[:, None]
    e = np.vstack([tri3[:, [0, 1]], tri3[:, [1, 2]], tri3[:, [2, 0]]])
    owner = np.tile(np.arange(len(tri3)), 3)
    mids = np.concatenate([res.tris[:, 3], res.tris[:, 4], res.tris[:, 5]])
    es = np.sort(e, axis=1)
    order = np.lexsort((es[:, 1], es[:, 0]))
    es, owner, mids = es[order], owner[order], mids[order]
    same = np.all(es[1:] == es[:-1], axis=1)
    i = np.where(same)[0]
    a, b = owner[i], owner[i + 1]
    sharp = (np.einsum("ij,ij->i", n[a], n[b]) < 0.94) | (res.tri_face[a] != res.tri_face[b])
    sel = i[sharp]
    segs = np.vstack([np.c_[es[sel, 0], mids[sel]], np.c_[mids[sel], es[sel, 1]]])
    res._outline = segs
    return segs


# ---------------------------------------------------------------------------
def study_face_colors(study, current=None, show_refine=False):
    cols = {}
    groups = [("support", study.supports), ("load", study.loads)]
    if show_refine:
        groups.append(("refine", study.mesh.refinements))
    for cat, lst in groups:
        for it in lst:
            if (not it.enabled and it is not current) or it is current:
                continue
            for f in it.faces:
                cols[f] = blend(item_color(cat, it.kind), 0.55 if current is not None else 0.9)
    if current is not None:
        cat = "support" if current in study.supports else "load" if current in study.loads else "refine"
        for f in current.faces:
            cols[f] = item_color(cat, current.kind)
    return cols


def load_arrows(study, geom, current=None):
    """(tip point, direction, colour) for each load."""
    g = geom
    out = []
    for it in study.loads:
        if not it.enabled:
            continue
        c = (255, 0, 0) if it is current else item_color("load", it.kind)
        p = it.params
        faces = [g.faces[f] for f in it.faces if f in g.faces]
        if it.kind == "gravity":
            d = np.zeros(3)
            dn = p.get("direction", "-z")
            d["xyz".index(dn[-1])] = -1 if dn[0] == "-" else 1
            out.append(((g.bbox[:3] + g.bbox[3:]) / 2, d, c))
        elif not faces:
            continue
        elif it.kind == "force":
            v = np.array([p.get("fx", 0), p.get("fy", 0), p.get("fz", 0)], float)
            a = np.array([f.area for f in faces])
            ctr = (np.array([f.centroid for f in faces]) * a[:, None]).sum(0) / a.sum()
            out.append((ctr, v, c))
        elif it.kind == "bearing":
            v = np.array([p.get("fx", 0), p.get("fy", 0), p.get("fz", 0)], float)
            seen = []
            for f in faces:
                ctr = f.cylinder.center if f.cylinder is not None else f.centroid
                if any(np.linalg.norm(ctr - s) < 1e-3 * g.diag for s in seen):
                    continue
                seen.append(ctr)
                out.append((ctr, v, c))
        elif it.kind == "pressure":
            sgn = 1 if p.get("p", 0) >= 0 else -1
            for f in faces:
                if f.normal is not None:
                    out.append((f.centroid, -sgn * f.normal, c))
    return out


def draw_geometry(pl, geom, face_colors=None):
    m = tri_polydata(geom.points, geom.tris)
    m.cell_data["face"] = geom.tri_face
    rgb = np.tile(BASE, (m.n_cells, 1))
    for tag, c in (face_colors or {}).items():
        rgb[geom.tri_face == tag] = c
    m.cell_data["rgb"] = rgb
    actor = pl.add_mesh(m, scalars="rgb", rgb=True, show_scalar_bar=False, smooth_shading=False,
                        specular=0.15, name="geometry")
    if len(geom.edge_lines):
        pl.add_mesh(lines_polydata(geom.points, geom.edge_lines), color="#20242c",
                    line_width=1.2, name="edges", pickable=False)
    return m, actor


def draw_arrows(pl, geom, arrows, name="arrows"):
    pl.remove_actor(name)
    L = geom.diag * 0.14
    meshes = []
    for p, d, c in arrows:
        d = np.asarray(d, float)
        n = np.linalg.norm(d)
        if n == 0:
            continue
        d = d / n
        a = pv.Arrow(start=np.asarray(p) - d * L, direction=d, scale=L,
                     tip_length=0.3, tip_radius=0.09, shaft_radius=0.035)
        a.cell_data["rgb"] = np.tile(np.array(c, np.uint8), (a.n_cells, 1))
        meshes.append(a)
    if meshes:
        merged = meshes[0].merge(meshes[1:]) if len(meshes) > 1 else meshes[0]
        pl.add_mesh(merged, scalars="rgb", rgb=True, name=name, pickable=False,
                    show_scalar_bar=False)


def field_title(res, key):
    us = UNIT_SYSTEMS[res.units]
    label, kind = FIELDS[key]
    if kind == "stress":
        return f"{label} ({us['stress_show']})", us["stress_show_factor"]
    if kind == "disp":
        return f"{label} ({us['length']})", 1.0
    return label, 1.0


def draw_results(pl, res, key, step, scale, clim=None, above_yield=False, show_edges=False,
                 show_undeformed=True, font_scale=1.0):
    title, factor = field_title(res, key)
    vals = res.field(key, step) * factor
    U = res.steps[step].u
    pts = res.nodes + scale * U
    m = tri_polydata(pts, tri6_to_tri3(res.tris))
    m.point_data["v"] = vals
    lo, hi = (float(np.nanmin(vals)), float(np.nanmax(vals))) if clim is None else clim
    if hi <= lo:
        hi = lo + max(abs(lo) * 1e-6, 1e-12)
    kw = {}
    fs = font_scale
    sargs = dict(title=title + "\n", n_labels=9, fmt="%.4g", vertical=True,
                 position_x=0.86, position_y=0.12, height=0.75, width=0.06,
                 title_font_size=int(14 * fs), label_font_size=int(12 * fs), color="#1a1d23")
    if above_yield:
        kw["above_color"] = "#5a0a1e"
        sargs["above_label"] = "Above Fy"
    actor = pl.add_mesh(m, scalars="v", cmap="turbo", clim=(lo, hi), n_colors=12,
                        scalar_bar_args=sargs, name="result", smooth_shading=False, **kw)
    if show_edges:
        pl.add_mesh(lines_polydata(pts, tri6_edges(res.tris)), color="#20242c", line_width=0.4,
                    opacity=0.6, name="resedges", pickable=False)
    if show_undeformed and scale > 0 and np.abs(U).max() > 0:
        pl.add_mesh(lines_polydata(res.nodes, feature_edges(res)), color="#6b7280", line_width=1,
                    opacity=0.6, name="undeformed", pickable=False)
    j = int(np.nanargmax(vals))
    pl.add_point_labels([pts[j]], [f"Max {vals[j]:.4g}"], point_size=12, point_color="#c00000",
                        font_size=int(13 * fs), shape_opacity=0.85, name="maxlabel",
                        always_visible=True)
    if key in ("s3", "sxx", "syy", "szz", "ux", "uy", "uz"):
        k = int(np.nanargmin(vals))
        pl.add_point_labels([pts[k]], [f"Min {vals[k]:.4g}"], point_size=12,
                            point_color="#0040c0", font_size=int(13 * fs), shape_opacity=0.85,
                            name="minlabel", always_visible=True)
    return m, actor, vals


def set_view(pl, name):
    v = {"iso": ((1, -1, 0.8), (0, 0, 1)), "iso2": ((-1, 1, 0.8), (0, 0, 1)),
         "front": ((0, -1, 0), (0, 0, 1)), "back": ((0, 1, 0), (0, 0, 1)),
         "top": ((0, 0, 1), (0, 1, 0)), "bottom": ((0, 0, -1), (0, 1, 0)),
         "right": ((1, 0, 0), (0, 0, 1)), "left": ((-1, 0, 0), (0, 0, 1))}
    d, up = v[name]
    pl.view_vector(d, viewup=up)
    pl.reset_camera()


def auto_scale(res, step):
    um = np.linalg.norm(res.steps[step].u, axis=1).max()
    span = np.linalg.norm(np.ptp(res.nodes, axis=0))
    return 0.0 if um == 0 else min(0.05 * span / um, 1e6)


# ---------------------------------------------------------------------------
# Off-screen pictures for reports
# ---------------------------------------------------------------------------
def _offscreen(size):
    pl = pv.Plotter(off_screen=True, window_size=size)
    pl.set_background("white")
    pl.add_axes(line_width=3)
    return pl


def picture_model(study, geom, path, view="iso", size=(1000, 800)):
    pl = _offscreen(size)
    draw_geometry(pl, geom, study_face_colors(study))
    draw_arrows(pl, geom, load_arrows(study, geom))
    set_view(pl, view)
    pl.camera.zoom(1.2)
    pl.screenshot(path)
    pl.close()
    return path


def picture_results(res, key, step, path, view="iso", scale=None, clim=None, above_yield=False,
                    size=(1400, 900), title=None):
    pl = _offscreen(size)
    if scale is None:
        scale = auto_scale(res, step)
    draw_results(pl, res, key, step, scale, clim, above_yield, font_scale=2.0)
    if title:
        pl.add_text(title, position="upper_left", font_size=12, color="#111111")
    set_view(pl, view)
    pl.camera.zoom(1.3)
    pl.screenshot(path)
    pl.close()
    return path, scale
