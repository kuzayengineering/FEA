"""Classical (Euler-Bernoulli) beam analysis.

Support reactions of statically indeterminate beams (propped cantilevers,
fixed-end and continuous beams) come from the slope-deflection equations of
each beam segment, solved together; for a beam that is statically determinate
they are the same as plain statics. Shear and bending moment then follow from
statics on the free body to the left of each section (exact, closed form), and
deflections are the exact Euler-Bernoulli values at closely spaced stations.

Stresses use the classical formulas:  bending  sigma = M c / I,
shear  tau = V Q / (I b) at the neutral axis.
"""
import math
from dataclasses import dataclass, field

import numpy as np

from ..units import material_by_name, PSI_PER_MPA, LBF_IN3_PER_KN_M3
from .model import BEAM_UNITS, SUPPORT_KINDS
from .sections import props, SectionError, apply_overrides

# display unit -> internal unit (US: in, kip, ksi;  SI: mm, N, MPa)
_CONV = {
    "US": dict(length=12.0, force=1.0, dist=1 / 12.0, moment=12.0),
    "SI": dict(length=1000.0, force=1000.0, dist=1.0, moment=1.0e6),
}


class BeamError(ValueError):
    pass


@dataclass
class Reaction:
    kind: str
    x: float            # display length unit
    force: float        # display force unit, positive UP
    moment: float       # display moment unit, positive COUNTERCLOCKWISE (fixed supports only)


@dataclass
class SpanCheck:
    label: str
    x1: float
    x2: float
    length: float
    defl: float         # largest deflection in the span, display deflection unit (magnitude)
    at: float
    allowed: float
    ratio_text: str     # e.g. "L/512"
    overhang: bool = False


@dataclass
class BeamResult:
    units: str
    E: float                     # display stress unit
    Fy: float
    sec: object                  # SectionProps (section unit)
    self_weight: float           # included self weight, display unit (lb/ft or kN/m); 0 if off
    section_weight: float        # weight of the section per length, display unit
    x: np.ndarray                # stations along the beam (display length)
    V: np.ndarray                # shear (display force), positive = left part pushed up
    M: np.ndarray                # moment (display moment), positive = sagging
    y: np.ndarray                # deflection (display deflection unit), positive UP
    reactions: list
    M_pos: float = 0.0
    M_pos_at: float = 0.0
    M_neg: float = 0.0
    M_neg_at: float = 0.0
    V_max: float = 0.0
    V_max_at: float = 0.0
    sigma_max: float = 0.0       # largest bending stress (magnitude), display stress
    sigma_at: float = 0.0
    sigma_tension: float = 0.0
    sigma_compression: float = 0.0
    tau_max: float = 0.0
    My: float = 0.0              # first-yield moment S_min Fy (display moment)
    Mp: float = 0.0              # plastic moment Z Fy (display moment; 0 if Z unknown)
    span_checks: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    factors: dict = field(default_factory=dict)      # load-case factors used, {"D":, "L":}

    @property
    def M_max(self):
        return max(abs(self.M_pos), abs(self.M_neg))

    @property
    def bending_ratio(self):
        return self.sigma_max / self.Fy

    @property
    def shear_ratio(self):
        return self.tau_max / (self.Fy / math.sqrt(3))

    @property
    def defl_max(self):
        i = int(np.argmax(np.abs(self.y)))
        return float(self.y[i]), float(self.x[i])

    @property
    def total_load(self):
        """Sum of the vertical reactions (display force) = total applied load."""
        return sum(r.force for r in self.reactions)


def _material(beam):
    m = material_by_name(beam.material)
    if m is None:
        raise BeamError(f"Unknown material '{beam.material}'. Choose one from the list.")
    if beam.units == "US":
        return m.E_mpa * PSI_PER_MPA / 1000, m.Fy_mpa * PSI_PER_MPA / 1000, \
            m.gamma_kn_m3 * LBF_IN3_PER_KN_M3 / 1000
    return m.E_mpa, m.Fy_mpa, m.gamma_kn_m3 * 1e-6


def _elem_k(EI, h):
    c = EI / h ** 3
    return c * np.array([[12, 6 * h, -12, 6 * h],
                         [6 * h, 4 * h * h, -6 * h, 2 * h * h],
                         [-12, -6 * h, 12, -6 * h],
                         [6 * h, 2 * h * h, -6 * h, 4 * h * h]])


def _elem_load(q1, q2, h):
    """Equivalent nodal loads for an upward line load varying from q1 to q2."""
    return np.array([h * (7 * q1 + 3 * q2) / 20, h * h * (3 * q1 + 2 * q2) / 60,
                     h * (3 * q1 + 7 * q2) / 20, -h * h * (2 * q1 + 3 * q2) / 60])


def solve_beam(beam, factors=None, defl_limit=None, stations=400):
    """Solve the beam for one combination of the load cases.

    factors: {"D": dead factor, "L": live factor}; default 1 and 1 (service, D + L).
    defl_limit: the L/limit used for the span deflection checks (default: the total-load
    limit).
    """
    fac = {"D": 1.0, "L": 1.0}
    if factors:
        fac.update(factors)
    if defl_limit is None:
        defl_limit = beam.defl_limit_total
    us = BEAM_UNITS[beam.units]
    cv = _CONV[beam.units]
    L = float(beam.length) * cv["length"]
    if not L > 0:
        raise BeamError("The beam length must be greater than zero.")
    tol = L * 1e-9
    try:
        sec = apply_overrides(props(beam.shape, beam.dims), beam.shape,
                              getattr(beam, "overrides", {}))
    except SectionError as e:
        raise BeamError(f"Section: {e}")
    E, Fy, gamma = _material(beam)
    EI = E * sec.I

    # ---- supports
    if not beam.supports:
        raise BeamError("Add at least one support.")
    sup = []
    for s in beam.supports:
        if s.kind not in SUPPORT_KINDS:
            raise BeamError(f"Unknown support type '{s.kind}'.")
        x = float(s.x) * cv["length"]
        if x < -tol or x > L + tol:
            raise BeamError(f"A support at {s.x:g} {us['length']} is off the beam "
                            f"(0 to {beam.length:g} {us['length']}).")
        sup.append((s.kind, min(max(x, 0.0), L)))
    n_fixed = sum(1 for k, _ in sup if k == "fixed")
    n_places = len({round(x / L, 9) for _, x in sup})
    if n_fixed == 0 and n_places < 2:
        raise BeamError("The beam is not held in place: it needs a fixed support, or pins or "
                        "rollers at two or more different places.")

    # ---- loads (internal units; q is UPWARD, so a downward user load is negative)
    points, couples, dists = [], [], []        # (x, F up) / (x, C clockwise) / (a, b, q1, q2)
    for i, ld in enumerate(beam.loads):
        what = ld.name or f"Load {i + 1}"
        k = fac.get(getattr(ld, "case", "L"), 1.0)
        if ld.kind in ("point", "moment"):
            x = float(ld.x) * cv["length"]
            if x < -tol or x > L + tol:
                raise BeamError(f"{what} at {ld.x:g} {us['length']} is off the beam.")
            x = min(max(x, 0.0), L)
            if ld.kind == "point":
                points.append((x, -k * float(ld.value) * cv["force"]))
            else:
                couples.append((x, k * float(ld.value) * cv["moment"]))
        elif ld.kind in ("udl", "linear"):
            a, b = float(ld.x) * cv["length"], float(ld.x2) * cv["length"]
            if a > b:
                a, b = b, a
            if a < -tol or b > L + tol:
                raise BeamError(f"{what} runs off the beam (0 to {beam.length:g} {us['length']}).")
            if b - a <= tol:
                raise BeamError(f"{what} has no length: give different start and end positions.")
            a, b = max(a, 0.0), min(b, L)
            w1 = float(ld.value) * cv["dist"]
            w2 = (float(ld.value2) if ld.kind == "linear" else float(ld.value)) * cv["dist"]
            dists.append((a, b, -k * w1, -k * w2))
        else:
            raise BeamError(f"Unknown load type '{ld.kind}'.")
    wsec = sec.A * gamma
    sw = wsec * fac["D"] if beam.self_weight else 0.0
    if sw:
        dists.append((0.0, L, -sw, -sw))

    # ---- nodes at the ends, supports and load positions. Between them each segment is
    # exact (slope-deflection with fixed-end forces), so no subdivision is needed.
    special = [0.0, L] + [x for _, x in sup] + [x for x, _ in points] + [x for x, _ in couples]
    for a, b, _, _ in dists:
        special += [a, b]
    xs = np.unique(np.array(special))
    keep = np.concatenate([[True], np.diff(xs) > tol])
    xs = xs[keep]
    xs[-1] = L
    n = len(xs)

    def node(x):
        return int(np.argmin(np.abs(xs - x)))

    ndof = 2 * n
    K = np.zeros((ndof, ndof))
    F = np.zeros(ndof)
    for e in range(n - 1):
        h = xs[e + 1] - xs[e]
        idx = slice(2 * e, 2 * e + 4)
        K[idx, idx] += _elem_k(EI, h)
        xm = 0.5 * (xs[e] + xs[e + 1])
        q1 = q2 = 0.0
        for a, b, qa, qb in dists:
            if a <= xm <= b:
                s = (qb - qa) / (b - a)
                q1 += qa + s * (xs[e] - a)
                q2 += qa + s * (xs[e + 1] - a)
        if q1 or q2:
            F[idx] += _elem_load(q1, q2, h)
    for x, P in points:
        F[2 * node(x)] += P
    for x, C in couples:
        F[2 * node(x) + 1] -= C            # rotation dof is counterclockwise-positive

    fixed = set()
    for kind, x in sup:
        i = node(x)
        fixed.add(2 * i)
        if kind == "fixed":
            fixed.add(2 * i + 1)
    fixed = sorted(fixed)
    free = np.setdiff1d(np.arange(ndof), fixed)
    u = np.zeros(ndof)
    import scipy.linalg as sla
    try:
        if len(free):
            c = sla.cho_factor(K[np.ix_(free, free)])
            u[free] = sla.cho_solve(c, F[free])
    except np.linalg.LinAlgError:
        raise BeamError("The beam is not held in place. Check the supports.")
    R = K @ u - F                          # reactions at the fixed dofs

    # ---- reactions, combined per support position
    reactions = []
    seen = {}
    for kind, x in sup:
        i = node(x)
        if i in seen:
            if kind == "fixed":
                reactions[seen[i]].kind = "fixed"
            continue
        seen[i] = len(reactions)
        reactions.append(Reaction(kind, xs[i], R[2 * i], 0.0))
    for r in reactions:
        if r.kind == "fixed":
            r.moment = R[2 * node(r.x) + 1]

    # ---- shear and moment by statics on the free body left of each section
    forces = [(x, P) for x, P in points] + [(r.x, r.force) for r in reactions]
    cw = [(x, C) for x, C in couples] + [(r.x, -r.moment) for r in reactions if r.kind == "fixed"]

    def shear_moment(X, left):
        V = np.zeros(len(X))
        M = np.zeros(len(X))
        for a, P in forces:
            on = (X > a + tol) | ((np.abs(X - a) <= tol) & ~left)
            V += np.where(on, P, 0.0)
            M += np.where(on, P * (X - a), 0.0)
        for a, C in cw:
            on = (X > a + tol) | ((np.abs(X - a) <= tol) & ~left)
            M += np.where(on, C, 0.0)
        for a, b, qa, qb in dists:
            k = (qb - qa) / (b - a)
            T = np.clip(np.minimum(X, b) - a, 0.0, None)
            d = X - a
            V += qa * T + k * T ** 2 / 2
            M += qa * (d * T - T ** 2 / 2) + k * (d * T ** 2 / 2 - T ** 3 / 3)
        return V, M

    # ---- stations for the diagrams: each segment subdivided, both sides of every jump
    X, left, Y = [], [], []
    gap = 0.0
    from numpy.polynomial import polynomial as Pn
    for e in range(n - 1):
        x0, x1 = xs[e], xs[e + 1]
        h = x1 - x0
        m = max(4, int(math.ceil(stations * h / L)))
        t = np.linspace(0.0, h, m + 1)
        # deflection: M is at most cubic inside a segment, so EI v'' = M integrates exactly
        tc = h * (1 - np.cos(np.pi * (np.arange(6) + 0.5) / 6)) / 2
        _, Mc = shear_moment(x0 + tc, np.zeros(6, bool))
        c2 = Pn.polyint(Pn.polyfit(tc, Mc, 3), 2)
        y = u[2 * e] + u[2 * e + 1] * t + Pn.polyval(t, c2) / EI
        X.append(x0 + t)
        lf = np.zeros(m + 1, bool)
        lf[-1] = True                      # the segment's end is just left of the next node
        left.append(lf)
        Y.append(y)
        gap = max(gap, abs(y[-1] - u[2 * e + 2]))
    X = np.concatenate(X)
    left = np.concatenate(left)
    Y = np.concatenate(Y)
    V, M = shear_moment(X, left)
    if gap > 1e-6 * np.abs(Y).max():
        raise BeamError("Internal check failed: the deflected shape doesn't close.")

    # ---- check that the reactions balance the loads (statics)
    total = sum(P for _, P in points) + sum((b - a) * (qa + qb) / 2 for a, b, qa, qb in dists)
    big = max(abs(total), max([abs(P) for _, P in forces] + [1e-30]))
    if abs(total + sum(r.force for r in reactions)) > 1e-6 * big:
        raise BeamError("Internal check failed: the reactions don't balance the loads.")
    # past the right end everything must be in balance: no shear, no moment
    Vend, Mend = shear_moment(np.array([L]), np.array([False]))
    if abs(Mend[0]) > 1e-6 * (np.abs(M).max() + abs(big) * L):
        raise BeamError("Internal check failed: the moments don't balance.")
    warnings = []

    # ---- back to display units
    fl, ff, fm = cv["length"], cv["force"], cv["moment"]
    res = BeamResult(units=beam.units, E=E, Fy=Fy, sec=sec,
                     self_weight=((wsec if beam.self_weight else 0.0)
                                  * (12 * 1000 if beam.units == "US" else 1)),
                     section_weight=(wsec * 12 * 1000 if beam.units == "US" else wsec),
                     x=X / fl, V=V / ff, M=M / fm, y=Y, reactions=[])
    for r in reactions:
        res.reactions.append(Reaction(r.kind, r.x / fl, r.force / ff, r.moment / fm))
    i = int(np.argmax(M))
    res.M_pos, res.M_pos_at = (float(M[i] / fm), float(X[i] / fl)) if M[i] > 0 else (0.0, 0.0)
    i = int(np.argmin(M))
    res.M_neg, res.M_neg_at = (float(M[i] / fm), float(X[i] / fl)) if M[i] < 0 else (0.0, 0.0)
    i = int(np.argmax(np.abs(V)))
    res.V_max, res.V_max_at = float(V[i] / ff), float(X[i] / fl)

    # stresses (internal units: moment in kip·in or N·mm, section in in or mm)
    s_bot = M * sec.c_bot / sec.I          # positive = tension
    s_top = -M * sec.c_top / sec.I
    res.sigma_tension = float(max(s_bot.max(), s_top.max(), 0.0))
    res.sigma_compression = float(min(s_bot.min(), s_top.min(), 0.0))
    sm = np.maximum(np.abs(s_bot), np.abs(s_top))
    i = int(np.argmax(sm))
    res.sigma_max, res.sigma_at = float(sm[i]), float(X[i] / fl)
    res.tau_max = float(np.abs(V).max() * sec.shear_factor)
    res.My = sec.S_min * Fy / fm
    res.Mp = sec.Z * Fy / fm if sec.Z else 0.0

    # ---- deflection checks per span and overhang
    sx = sorted({round(r.x, 12) for r in res.reactions})
    Lb = float(beam.length)
    segs = []
    if sx[0] > 1e-9 * Lb:
        segs.append(("Left overhang", 0.0, sx[0], True))
    for a, b in zip(sx[:-1], sx[1:]):
        segs.append((f"Span {a:g} to {b:g} {us['length']}", a, b, False))
    if sx[-1] < Lb * (1 - 1e-9):
        segs.append(("Right overhang" if len(sx) > 1 or sx[0] > 0 else "Cantilever",
                     sx[-1], Lb, True))
    if len(segs) == 1 and segs[0][3]:
        segs[0] = ("Cantilever",) + segs[0][1:]
    ydisp = res.y
    for label, a, b, overhang in segs:
        m = (res.x >= a - 1e-12) & (res.x <= b + 1e-12)
        j = int(np.argmax(np.abs(ydisp[m])))
        d = float(abs(ydisp[m][j]))
        Ls = (b - a) * fl                  # in deflection units (in or mm)
        Leff = 2 * Ls if overhang else Ls
        lim = Leff / defl_limit if defl_limit > 0 else 0.0
        ratio = (f"{'2L' if overhang else 'L'}/{Leff / d:,.0f}" if d > Leff * 1e-12
                 else "no deflection")
        res.span_checks.append(SpanCheck(label, a, b, b - a, d, float(res.x[m][j]), lim, ratio,
                                         overhang))

    if res.sigma_max > res.Fy:
        warnings.append("The bending stress is above yield: these elastic results no longer "
                        "apply at this load.")
    if sec.depth / fl > Lb / 8:
        warnings.append("The beam is deep for its length (span less than 8 times the depth): "
                        "shear deformation, which classical beam theory ignores, adds to the "
                        "deflection.")
    res.warnings = warnings
    res.factors = dict(fac)
    return res
