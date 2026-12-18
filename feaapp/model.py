"""Turns the supports and loads of a study into restraints, springs and nodal forces."""
from dataclasses import dataclass, field

import numpy as np

from .fem import SurfaceSet, TetGeometry, elastic_D
from .geometry import fit_cylinder


class ModelError(Exception):
    """A problem with the model setup that the user needs to fix."""


@dataclass
class SpringSet:
    owner: int                # index into FEModel.support_names
    nodes: np.ndarray
    dirs: np.ndarray          # (m,3) unit vectors
    k: np.ndarray             # (m,) stiffness of each node's spring
    unilateral: bool          # True: only acts when the part pushes into it (u·d > 0)
    bolt: int = -1            # index into FEModel.bolts, or -1


@dataclass
class FEModel:
    mesh: object
    geo: TetGeometry
    E: float
    nu: float
    Fy: float
    D: np.ndarray
    units: str
    support_names: list = field(default_factory=list)
    fixed_dofs: np.ndarray = None
    fixed_owner: np.ndarray = None
    springs: list = field(default_factory=list)
    F: np.ndarray = None                     # load vector at load factor 1
    load_table: list = field(default_factory=list)   # (name, kind, resultant 3-vector)
    bolts: list = field(default_factory=list)        # (support index, label)
    warnings: list = field(default_factory=list)
    penalty: float = 0.0

    @property
    def free_dofs(self):
        mask = np.ones(self.geo.N, bool)
        mask[self.fixed_dofs] = False
        return np.where(mask)[0]


def _face_groups(mesh):
    order = np.argsort(mesh.tri_face, kind="stable")
    tags, starts = np.unique(mesh.tri_face[order], return_index=True)
    ends = np.r_[starts[1:], len(order)]
    return {int(t): order[s:e] for t, s, e in zip(tags, starts, ends)}


def _hole_groups(mesh, groups, faces, item_name, tol=0.05):
    """Split the picked faces into holes: faces on the same axis and radius form one hole."""
    fits = []
    for f in faces:
        tri = groups[f]
        S = SurfaceSet(mesh.nodes, mesh.tris[tri])
        pts = S.xq.reshape(-1, 3)
        nrm = S.nq.reshape(-1, 3)
        cyl = fit_cylinder(pts, nrm)
        if cyl is None or cyl.error > 0.03:
            raise ModelError(f"'{item_name}': face {f} is not a round hole. "
                             f"Pick the inside face of the hole.")
        fits.append((f, cyl))
    holes = []
    for f, c in fits:
        for h in holes:
            c0 = h["cyl"]
            same_axis = abs(np.dot(c.axis, c0.axis)) > 0.999
            d = c.center - c0.center
            off = np.linalg.norm(d - np.dot(d, c0.axis) * c0.axis)
            if same_axis and off < tol * c0.radius and abs(c.radius - c0.radius) < tol * c0.radius:
                h["faces"].append(f)
                break
        else:
            holes.append(dict(faces=[f], cyl=c))
    # refit each hole using all of its faces
    for h in holes:
        tri = np.concatenate([groups[f] for f in h["faces"]])
        S = SurfaceSet(mesh.nodes, mesh.tris[tri])
        h["cyl"] = fit_cylinder(S.xq.reshape(-1, 3), S.nq.reshape(-1, 3), mesh.nodes[S.nodes])
        h["tris"] = tri
        h["surf"] = S
    holes.sort(key=lambda h: tuple(np.round(h["cyl"].center, 3)))
    return holes


def _ring_tris(mesh, surf_all, cyl, end_sign, r_in, r_out, item_name, what):
    """Outside triangles on the flat face at one end of a hole, inside a ring."""
    a = cyl.axis
    out_n = end_sign * a                                     # outward normal of that face
    s_end = cyl.s_max if end_sign > 0 else cyl.s_min
    c = surf_all.centroid_t - cyl.center
    s = c @ a
    rho = np.linalg.norm(c - np.outer(s, a), axis=1)
    tol = 0.02 * cyl.radius + 1e-9
    sel = ((surf_all.normal_t @ out_n) > 0.98) & (np.abs(s - s_end) < tol) & \
          (rho > r_in * 0.98) & (rho < r_out)
    idx = np.where(sel)[0]
    if len(idx) == 0:
        raise ModelError(f"'{item_name}': could not find a flat face around the "
                         f"{'+' if end_sign > 0 else '-'} end of the hole for the {what}. "
                         f"Check the diameter and which end it is on.")
    return idx


def _axis_index(n, tol=1e-6):
    k = int(np.argmax(np.abs(n)))
    return k if abs(abs(n[k]) - 1) < tol else -1


def build_model(study, mesh, log=print):
    units = study.units
    mat = study.material
    E, nu = mat.E(units), mat.nu
    geo = TetGeometry(mesh.nodes, mesh.tets)
    m = FEModel(mesh=mesh, geo=geo, E=E, nu=nu, Fy=mat.Fy(units), D=elastic_D(E, nu), units=units)
    nn, N = geo.nn, geo.N
    groups = _face_groups(mesh)
    surf_all = SurfaceSet(mesh.nodes, mesh.tris)
    m.penalty = 100.0 * E / mesh.size        # stiffness per area of "rigid" contact
    fixed = {}

    def faces_of(item):
        fs = [f for f in item.faces if f in groups]
        missing = [f for f in item.faces if f not in groups]
        if missing:
            m.warnings.append(f"'{item.name}': faces {missing} are not on the outside of the "
                              f"mesh and were skipped.")
        if not fs:
            raise ModelError(f"'{item.name}' has no faces selected. Select it in the tree, "
                             f"then click faces in the 3D view.")
        return fs

    def surf_of(fs):
        return SurfaceSet(mesh.nodes, mesh.tris[np.concatenate([groups[f] for f in fs])])

    def fix(nodes, comps, owner):
        for c in comps:
            for d in 3 * nodes + c:
                fixed.setdefault(int(d), owner)

    def add_springs(owner, S, k_area, dirs=None, unilateral=False, bolt=-1, scale_total=None):
        trib = S.tributary(nn)
        nodes = S.nodes
        if dirs is None:
            d = S.nodal_normals(nn)[nodes]
        else:
            d = np.broadcast_to(np.asarray(dirs, float), (len(nodes), 3)).copy()
        k = k_area * trib[nodes]
        if scale_total is not None:
            k *= scale_total / k.sum()
        m.springs.append(SpringSet(owner, nodes, d, k, unilateral, bolt))

    # ------------------------------------------------------------- supports
    for it in study.supports:
        if not it.enabled:
            continue
        owner = len(m.support_names)
        m.support_names.append(it.name)
        p = it.params
        if it.kind == "fixed":
            S = surf_of(faces_of(it))
            fix(S.nodes, (0, 1, 2), owner)
        elif it.kind == "fixed_dirs":
            comps = [k for k, c in enumerate("xyz") if p.get(c)]
            if not comps:
                raise ModelError(f"'{it.name}': tick at least one direction to hold.")
            fix(surf_of(faces_of(it)).nodes, comps, owner)
        elif it.kind == "frictionless":
            for f in faces_of(it):
                S = surf_of([f])
                k = _axis_index(S.normal_t[0])
                if k >= 0 and np.all(np.abs(S.normal_t[:, k]) > 1 - 1e-6):
                    fix(S.nodes, (k,), owner)
                else:
                    add_springs(owner, S, m.penalty)
        elif it.kind == "compression_only":
            add_springs(owner, surf_of(faces_of(it)), m.penalty, unilateral=True)
        elif it.kind == "elastic":
            S = surf_of(faces_of(it))
            dname = p.get("direction", "normal")
            dirs = None if dname == "normal" else np.eye(3)["xyz".index(dname[-1])]
            add_springs(owner, S, float(p.get("k", 0)), dirs, bool(p.get("compression_only")))
        elif it.kind == "bolt":
            holes = _hole_groups(mesh, groups, faces_of(it), it.name)
            kb = float(p.get("stiffness") or 0)
            if kb <= 0:
                d = float(p.get("bolt_dia", 0))
                L = float(p.get("grip", 0))
                if d <= 0 or L <= 0:
                    raise ModelError(f"'{it.name}': enter the bolt diameter and grip length, "
                                     f"or a stiffness.")
                kb = np.pi * d * d / 4 * E / L
            sign = 1 if p.get("head_end", "+") == "+" else -1
            for j, h in enumerate(holes):
                cyl = h["cyl"]
                label = it.name if len(holes) == 1 else f"{it.name} #{j + 1}"
                bi = len(m.bolts)
                m.bolts.append((owner, label, cyl.center.tolist()))
                ring = _ring_tris(mesh, surf_all, cyl, sign, cyl.radius,
                                  float(p.get("washer_od", 0)) / 2, it.name, "washer")
                Sw = SurfaceSet(mesh.nodes, mesh.tris[ring])
                add_springs(owner, Sw, 1.0, dirs=sign * cyl.axis, unilateral=True, bolt=bi,
                            scale_total=kb)
                if p.get("shear", True):
                    k = _axis_index(cyl.axis, 1e-4)
                    if k >= 0:
                        fix(h["surf"].nodes, [c for c in range(3) if c != k], owner)
                    else:
                        e1 = np.cross(cyl.axis, [1, 0, 0] if abs(cyl.axis[0]) < .9 else [0, 1, 0])
                        e1 /= np.linalg.norm(e1)
                        e2 = np.cross(cyl.axis, e1)
                        add_springs(owner, h["surf"], m.penalty, dirs=e1)
                        add_springs(owner, h["surf"], m.penalty, dirs=e2)
            log(f"  {it.name}: {len(holes)} bolt(s), stiffness {kb:,.4g} each")
        else:
            raise ModelError(f"Unknown support type {it.kind}")

    if not fixed and not m.springs:
        raise ModelError("The model has no supports. Add at least one support.")
    m.fixed_dofs = np.array(sorted(fixed), dtype=np.int64)
    m.fixed_owner = np.array([fixed[d] for d in m.fixed_dofs], dtype=int)

    # ---------------------------------------------------------------- loads
    F = np.zeros(N)
    for it in study.loads:
        if not it.enabled:
            continue
        p = it.params
        before = F.copy()
        if it.kind == "force":
            S = surf_of(faces_of(it))
            v = np.array([p.get("fx", 0), p.get("fy", 0), p.get("fz", 0)], float)
            F += S.load_vector(N, lambda x, n: np.broadcast_to(v / S.area, x.shape))
        elif it.kind == "pressure":
            S = surf_of(faces_of(it))
            pr = float(p.get("p", 0))
            F += S.load_vector(N, lambda x, n: -pr * n)
        elif it.kind == "bearing":
            v = np.array([p.get("fx", 0), p.get("fy", 0), p.get("fz", 0)], float)
            for h in _hole_groups(mesh, groups, faces_of(it), it.name):
                F += _bearing_load(mesh, surf_all, h, v, float(p.get("ring_od", 0)), N, it.name)
        elif it.kind == "gravity":
            dname = p.get("direction", "-z")
            g = np.zeros(3)
            g["xyz".index(dname[-1])] = -1.0 if dname[0] == "-" else 1.0
            F += geo.body_force(g * mat.gamma(units) * float(p.get("factor", 1.0)))
        else:
            raise ModelError(f"Unknown load type {it.kind}")
        dF = F - before
        m.load_table.append((it.name, it.kind, [float(dF[k::3].sum()) for k in range(3)]))
    if not np.any(F):
        raise ModelError("The model has no loads. Add at least one load.")
    m.F = F
    return m


def _bearing_load(mesh, surf_all, h, v, ring_od, N, name):
    """Pin load in one hole: cosine bearing for the in-plane part, ring/shear for the axial part."""
    cyl, S = h["cyl"], h["surf"]
    a, c0 = cyl.axis, cyl.center
    Fa = float(v @ a)
    Fr = v - Fa * a
    f = np.zeros(N)
    if np.linalg.norm(Fr) > 1e-12 * max(np.linalg.norm(v), 1):
        d = Fr / np.linalg.norm(Fr)

        def trac(x, n):
            r = x - c0
            r = r - (r @ a)[..., None] * a
            r /= np.linalg.norm(r, axis=-1, keepdims=True)
            return np.maximum(r @ d, 0)[..., None] * r

        f0 = S.load_vector(N, trac)
        along = f0.reshape(-1, 3).sum(0) @ d
        if along <= 0:
            raise ModelError(f"'{name}': could not apply the pin load to the hole.")
        f0 *= np.linalg.norm(Fr) / along
        # a coarse or uneven mesh leaves a tiny sideways leftover: spread a correction
        # evenly over the loaded half of the hole so the total is exactly the pin force
        err = Fr - f0.reshape(-1, 3).sum(0)
        half = SurfaceSet(mesh.nodes, S.tris[((S.centroid_t - c0) @ d) > 0])
        if half.area > 0:
            f0 += half.load_vector(N, lambda x, n: np.broadcast_to(err / half.area, x.shape))
        f += f0
    if abs(Fa) > 1e-12 * max(np.linalg.norm(v), 1):
        if ring_od > 0:
            # the ear pushes on the face whose outward normal points against the force
            end = -1 if Fa > 0 else 1
            idx = _ring_tris(mesh, surf_all, cyl, end, cyl.radius, ring_od / 2, name,
                             "shackle ear ring")
            R = SurfaceSet(mesh.nodes, mesh.tris[idx])
            t = Fa * a / R.area
            f += R.load_vector(N, lambda x, n: np.broadcast_to(t, x.shape))
        else:
            t = Fa * a / S.area
            f += S.load_vector(N, lambda x, n: np.broadcast_to(t, x.shape))
    return f
