"""Linear elastic and elastic-plastic solvers.

Both handle supports that can lift off (bearing on a rigid surface, bolts that
only pull) with an active-set loop: solve, see which springs are pushing the
wrong way, switch them off, and solve again until nothing changes.

The elastic-plastic solver uses von Mises (J2) plasticity with radial return
and a consistent tangent, Newton iterations, and automatic load stepping. The
load is raised until the solver can no longer find equilibrium (collapse).
"""
import time

import numpy as np
import scipy.sparse as sp

from .fem import MVEC, PDEV, von_mises
from .model import build_model, ModelError
from .results import Results, Step


class Cancelled(Exception):
    pass


class SolveError(Exception):
    pass


# ---------------------------------------------------------------------------
# Sparse symmetric solve (upper triangle given)
# ---------------------------------------------------------------------------
try:
    import pypardiso
except ImportError:      # e.g. Apple-silicon Macs: fall back to SciPy's direct solver
    pypardiso = None


class SymSolver:
    """Solves K x = b for a symmetric K given as its upper triangle (PARDISO if available)."""

    def __init__(self):
        self.ps = None
        self.lu = None
        self.n_factor = 0

    def solve(self, A, b):
        A = A.tocsr()
        A.sort_indices()
        self.free()
        self.n_factor += 1
        if pypardiso is not None:
            self.ps = pypardiso.PyPardisoSolver(mtype=-2)
            return self.ps.solve(A, b)
        from scipy.sparse.linalg import splu
        self.lu = splu((A + sp.triu(A, 1).T).tocsc())
        return self.lu.solve(b)

    def free(self):
        if self.ps is not None:
            self.ps.free_memory(everything=True)
        self.ps = self.lu = None


def solve_upper(A, b):
    s = SymSolver()
    try:
        return s.solve(A, b)
    finally:
        s.free()


def _spring_matrix(model, active):
    """Upper triangle of the spring stiffness for the active springs."""
    rows, cols, vals = [], [], []
    for s, act in zip(model.springs, active):
        if not act.any():
            continue
        n, d, k = s.nodes[act], s.dirs[act], s.k[act]
        for a in range(3):
            for b in range(a, 3):
                rows.append(3 * n + a)
                cols.append(3 * n + b)
                vals.append(k * d[:, a] * d[:, b])
    N = model.geo.N
    if not rows:
        return sp.csr_matrix((N, N))
    return sp.coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))),
                         shape=(N, N)).tocsr()


def _spring_forces(model, u, active):
    """Force of each spring on the part, summed per node (N,) vector."""
    f = np.zeros(model.geo.N)
    U = u.reshape(-1, 3)
    for s, act in zip(model.springs, active):
        g = np.einsum("ij,ij->i", U[s.nodes], s.dirs) * s.k * act
        np.add.at(f, (3 * s.nodes[:, None] + np.arange(3)).ravel(), (-g[:, None] * s.dirs).ravel())
    return f


def _new_active(model, u):
    U = u.reshape(-1, 3)
    out = []
    for s in model.springs:
        if s.unilateral:
            out.append(np.einsum("ij,ij->i", U[s.nodes], s.dirs) > 0)
        else:
            out.append(np.ones(len(s.nodes), bool))
    return out


def _same(a, b):
    return all((x == y).all() for x, y in zip(a, b))


def _reactions(model, u, f_int, lamF, active):
    """Reaction force of each support on the part, and each bolt's tension."""
    ns = len(model.support_names)
    R = np.zeros((ns, 3))
    r_dof = f_int - lamF
    for d, o in zip(model.fixed_dofs, model.fixed_owner):
        R[o, d % 3] += r_dof[d]
    bolts = np.zeros(len(model.bolts))
    U = u.reshape(-1, 3)
    for s, act in zip(model.springs, active):
        g = np.einsum("ij,ij->i", U[s.nodes], s.dirs) * s.k * act
        R[s.owner] += -(g[:, None] * s.dirs).sum(0)
        if s.bolt >= 0:
            bolts[s.bolt] += g.sum()
    return R.tolist(), bolts.tolist()


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------
def solve_study(study, mesh, log=print, cancel=lambda: False):
    t0 = time.time()
    log("Setting up supports and loads ...")
    model = build_model(study, mesh, log)
    for w in model.warnings:
        log("  Note: " + w)
    for name, kind, v in model.load_table:
        log(f"  {name}: resultant ({v[0]:,.1f}, {v[1]:,.1f}, {v[2]:,.1f})")
    if study.analysis.type == "plastic":
        res = _solve_plastic(study, model, log, cancel)
    else:
        res = _solve_linear(study, model, log, cancel)
    res.info["solve_seconds"] = time.time() - t0
    res.info["n_elements"] = int(mesh.n_elements)
    res.info["n_nodes"] = int(mesh.n_nodes)
    res.info["element_size"] = float(mesh.size)
    res.info["material"] = study.material.name
    res.info["nu"] = study.material.nu
    res.warnings = model.warnings + res.warnings
    log(f"Done in {res.info['solve_seconds']:.0f} s.")
    return res


def _new_results(model, analysis):
    m = model.mesh
    return Results(analysis=analysis, units=model.units, nodes=m.nodes, tets=m.tets, tris=m.tris,
                   tri_face=m.tri_face, steps=[], Fy=model.Fy, E=model.E,
                   support_names=list(model.support_names), bolts=list(model.bolts),
                   load_table=list(model.load_table))


def _equilibrium_check(res, model, R, lam):
    Ftot = np.array([lam * model.F[k::3].sum() for k in range(3)])
    Rtot = np.sum(R, axis=0) if len(R) else np.zeros(3)
    scale = max(np.abs(model.F).reshape(-1, 3).sum(0).max() * lam, 1e-30)
    err = float(np.linalg.norm(Ftot + Rtot) / max(np.linalg.norm(Ftot), scale * 1e-3))
    res.info["equilibrium_error"] = err
    res.info["applied_total"] = Ftot.tolist()
    res.info["reaction_total"] = Rtot.tolist()
    if err > 0.01:
        res.warnings.append(f"Supports and loads are out of balance by {err:.1%}. "
                            f"The model may be poorly supported.")


def _check_held(model, u, res):
    span = np.linalg.norm(np.ptp(model.mesh.nodes, axis=0))
    if not np.all(np.isfinite(u)) or np.abs(u).max() > span:
        raise SolveError(
            "The part is not held in place: it can slide or spin freely under the loads. "
            "Add supports that stop movement in every direction (for example, a part "
            "resting on a surface also needs bolts or a support that stops it sliding).")


def _runaway(model, u):
    span = np.linalg.norm(np.ptp(model.mesh.nodes, axis=0))
    return not np.all(np.isfinite(u)) or np.abs(u).max() > 0.2 * span


def _solve_linear(study, model, log, cancel):
    geo, N = model.geo, model.geo.N
    log(f"Building stiffness ({geo.ne:,} elements) ...")
    K = geo.stiffness(model.D)
    stab = sp.diags(np.full(N, 1e-14 * K.diagonal().mean()))
    free = model.free_dofs
    active = [np.ones(len(s.nodes), bool) for s in model.springs]
    has_uni = any(s.unilateral for s in model.springs)
    u = np.zeros(N)
    ls = SymSolver()
    for it in range(80):
        if cancel():
            ls.free()
            raise Cancelled()
        A = (K + _spring_matrix(model, active) + stab).tocsr()[free][:, free]
        t = time.time()
        u = np.zeros(N)
        u[free] = ls.solve(sp.triu(A), model.F[free])
        _check_held(model, u, None)
        new = _new_active(model, u)
        if has_uni:
            n_on = sum(a.sum() for a in new)
            n_all = sum(len(a) for a in new)
            log(f"  contact pass {it + 1}: {n_on:,} of {n_all:,} contact points pressing "
                f"({time.time() - t:.1f} s)")
        if not has_uni or _same(new, active):
            break
        active = new
    else:
        model.warnings.append("Lift-off contact did not settle after 80 passes; "
                              "results are approximate.")
    ls.free()
    log("Computing stresses ...")
    eps = geo.strain(u)
    sig = eps @ model.D.T
    f_int = geo.internal_force(sig)
    R, bolts = _reactions(model, u, f_int, model.F, active)
    res = _new_results(model, "linear")
    res.steps.append(Step(lam=1.0, u=u.reshape(-1, 3), sig=geo.nodal_average(sig),
                          peeq=np.zeros(geo.nn), vm_max_qp=float(von_mises(sig).max()),
                          reactions=R, bolts=bolts))
    _equilibrium_check(res, model, R, 1.0)
    return res


# ---------------------------------------------------------------------------
# Elastic-plastic
# ---------------------------------------------------------------------------
def _return_map(model, H, eps, sig0, alp0, eps0):
    """Radial return for J2 plasticity with linear hardening H."""
    E, nu, Fy, D = model.E, model.nu, model.Fy, model.D
    G = E / (2 * (1 + nu))
    Kb = E / (3 * (1 - 2 * nu))
    st = sig0 + (eps - eps0) @ D.T
    p = st[..., :3].mean(-1, keepdims=True)
    s = st.copy()
    s[..., :3] -= p
    ns = np.sqrt((s[..., :3] ** 2).sum(-1) + 2 * (s[..., 3:] ** 2).sum(-1)) + 1e-30
    fy = ns - np.sqrt(2 / 3) * (Fy + H * alp0)
    pl = fy > 0
    dg = np.where(pl, fy / (2 * G + 2 * H / 3), 0)
    n = s / ns[..., None]
    sig = st - 2 * G * dg[..., None] * n
    alp = alp0 + np.sqrt(2 / 3) * dg
    Dt = np.broadcast_to(D, st.shape[:-1] + (6, 6)).copy()
    if pl.any():
        beta = 1 - 2 * G * dg[pl] / ns[pl]
        gb = 1 / (1 + H / (3 * G)) - (1 - beta)
        npl = n[pl]
        Dt[pl] = (Kb * np.outer(MVEC, MVEC) + 2 * G * beta[:, None, None] * PDEV
                  - 2 * G * gb[:, None, None] * np.einsum("ni,nj->nij", npl, npl))
    return sig, alp, Dt


def _solve_plastic(study, model, log, cancel):
    a = study.analysis
    geo = model.geo
    res = _new_results(model, "plastic")
    res.info["hardening"] = a.hardening
    st = dict(
        H=a.hardening * model.E, free=model.free_dofs,
        Fnorm=np.linalg.norm(model.F[model.free_dofs]),
        sig=np.zeros((geo.ne, 4, 6)), alp=np.zeros((geo.ne, 4)), eps=np.zeros((geo.ne, 4, 6)),
        u=np.zeros(geo.N), active=[np.ones(len(s.nodes), bool) for s in model.springs],
        stab=None, ls=SymSolver(),
    )
    lam, dlam = 0.0, max(a.first_step, a.min_step)
    monitor = None
    reason = f"reached the maximum load factor of {a.max_factor:g}"
    log(f"Load-up: first step {dlam:g}, up to {a.max_factor:g} x the loads")
    try:
        while lam < a.max_factor - 1e-9:
            target = min(lam + dlam, a.max_factor)
            if lam < 1.0 - 1e-9 < target:          # always stop at exactly 1.0 (service)
                target = 1.0
            t = time.time()
            ok, trial, its = _plastic_step(model, st, target, cancel)
            if not ok:
                dlam = (target - lam) / 2
                log(f"  load factor {target:6.3f}: no equilibrium found, trying a smaller "
                    f"step ({dlam:.3g})")
                if dlam < a.min_step:
                    reason = "the part could not carry more load (collapse)"
                    break
                continue
            if _runaway(model, trial["u"]):
                ok = False
            crossed = False
            if ok and monitor is not None and len(res.steps) >= 1 and res.steps[0].monitor > 0:
                # has this step crossed the twice-elastic-slope line? then close in on it
                k_half = 0.5 * res.steps[0].lam / res.steps[0].monitor
                m_try = float(trial["u"].reshape(-1, 3)[monitor[0]] @ monitor[1])
                crossed = target - k_half * m_try <= 0 < lam - k_half * res.steps[-1].monitor
                if crossed and target - lam > 2 * a.min_step:
                    dlam = (target - lam) / 2
                    log(f"  load factor {target:6.3f}: past collapse, closing in with a smaller "
                        f"step ({dlam:.3g})")
                    continue
            if not ok:
                dlam = (target - lam) / 2
                log(f"  load factor {target:6.3f}: deflections run away, trying a smaller "
                    f"step ({dlam:.3g})")
                if dlam < a.min_step:
                    reason = "the part could not carry more load (collapse)"
                    break
                continue
            st.update(trial)
            dl, lam = target - lam, target
            U = st["u"].reshape(-1, 3)
            if monitor is None:
                if a.monitor_auto:
                    nmon = int(np.argmax(np.linalg.norm(U, axis=1)))
                else:
                    nmon = int(np.argmin(np.linalg.norm(model.mesh.nodes - np.asarray(a.monitor, float),
                                                        axis=1)))
                dmon = U[nmon] / max(np.linalg.norm(U[nmon]), 1e-300)
                monitor = (nmon, dmon)
                res.info["monitor_node"] = nmon
                res.info["monitor_point"] = model.mesh.nodes[nmon].tolist()
                res.info["monitor_dir"] = dmon.tolist()
            mon = float(U[monitor[0]] @ monitor[1])
            R, bolts = _reactions(model, st["u"], trial["f_int"], lam * model.F, st["active"])
            alp = st["alp"]
            peeq_n = geo.nodal_average(alp[..., None])[:, 0]
            res.steps.append(Step(lam=lam, u=U.copy(), sig=geo.nodal_average(st["sig"]),
                                  peeq=np.maximum(peeq_n, 0),
                                  vm_max_qp=float(von_mises(st["sig"]).max()),
                                  reactions=R, bolts=bolts, monitor=mon))
            log(f"  load factor {lam:6.3f}: monitor deflection {mon:.5g}, "
                f"max plastic strain {alp.max():.4f}, yielded {(alp > 1e-12).mean():.1%}, "
                f"{its} iterations, {time.time() - t:.0f} s")
            # step size: grow while the response is nearly elastic, shrink as it softens
            if len(res.steps) >= 2 and res.steps[0].monitor > 0:
                k_e = res.steps[0].lam / res.steps[0].monitor
                dd = res.steps[-1].monitor - res.steps[-2].monitor
                ratio = (dl / dd) / k_e if dd > 0 else 1.0
            else:
                ratio = 1.0
            if ratio > 0.7 and its <= 8:
                dlam = dl * 1.5
            elif ratio > 0.35:
                dlam = dl
            else:
                dlam = dl * 0.5
            dlam = min(max(dlam, a.min_step), max(a.first_step, a.min_step) * 2)
            if crossed:
                reason = "the collapse load was found (twice-elastic-slope)"
                break
    finally:
        st["ls"].free()
    if not res.steps:
        raise SolveError(
            f"No load step could be solved, even at {a.min_step:g} × the loads. Either the part "
            f"collapses under a very small fraction of the loads (check the load values and "
            f"units), or it is not held in place (check that the supports stop it sliding and "
            f"spinning in every direction). A linear analysis will tell you which.")
    res.info["last_factor"] = res.steps[-1].lam
    res.info["stop_reason"] = reason
    tes = twice_elastic_slope(res)
    res.info["tes_factor"] = tes
    i1 = res.step_index("service")
    _equilibrium_check(res, model, res.steps[i1].reactions, res.steps[i1].lam)
    log(f"Last converged load factor: {res.steps[-1].lam:.3f} ({reason})")
    if tes:
        log(f"Collapse load factor by the twice-elastic-slope method: {tes:.3f}")
    return res


def _plastic_step(model, st, lam, cancel):
    """Newton iterations (inside an active-set loop for lift-off) for one load factor."""
    geo, N, free = model.geo, model.geo.N, st["free"]
    u = st["u"].copy()
    active = [a.copy() for a in st["active"]]
    total = 0
    has_uni = any(s.unilateral for s in model.springs)
    for co in range(80):
        conv = False
        for it in range(25):
            if cancel():
                raise Cancelled()
            eps = geo.strain(u)
            sig, alp, Dt = _return_map(model, st["H"], eps, st["sig"], st["alp"], st["eps"])
            f_int = geo.internal_force(sig)
            r = lam * model.F - f_int + _spring_forces(model, u, active)
            nr = np.linalg.norm(r[free]) / (lam * st["Fnorm"])
            if not np.isfinite(nr) or nr > 1e3:
                return False, None, total
            if nr < 1e-7 and it > 0:
                conv = True
                break
            K = geo.stiffness(Dt)
            if st["stab"] is None:
                st["stab"] = 1e-14 * K.diagonal().mean()
            A = (K + _spring_matrix(model, active) + sp.diags(np.full(N, st["stab"]))).tocsr()
            du = np.zeros(N)
            du[free] = st["ls"].solve(sp.triu(A[free][:, free]), r[free])
            u += du
            total += 1
        if not conv:
            return False, None, total
        new = _new_active(model, u)
        if not has_uni or _same(new, active):
            return True, dict(u=u, active=active, sig=sig, alp=alp, eps=eps, f_int=f_int), total
        active = new
    return False, None, total


def twice_elastic_slope(res):
    """Collapse load factor where the load-deflection curve meets a line of half the
    initial (elastic) slope."""
    pts = [(0.0, 0.0)] + [(s.monitor, s.lam) for s in res.steps]
    if len(pts) < 3 or pts[1][0] <= 0:
        return None
    k_half = 0.5 * pts[1][1] / pts[1][0]
    g = [lam - k_half * d for d, lam in pts]
    for i in range(2, len(pts)):
        if g[i] <= 0 < g[i - 1]:
            f = g[i - 1] / (g[i - 1] - g[i])
            return pts[i - 1][1] + f * (pts[i][1] - pts[i - 1][1])
    return None
