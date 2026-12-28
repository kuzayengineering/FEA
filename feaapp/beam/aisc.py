"""AISC 360-16 member checks for the beam calculator (strong-axis bending, gravity loads).

  Chapter B  Table B4.1b width-to-thickness classification
  Chapter F  flexure: F2 to F5 (I-shapes, channels), F7 (rectangular HSS), F8 (round HSS),
             F9 (tees), F11 (solid rectangles and rounds), with Lb and Cb per braced segment
  Chapter G  shear: G2 (I-shapes, channels), G3 (tees), G4 (rectangular HSS), G5 (round HSS)
  Chapter J  J10.2 web local yielding and J10.3 web crippling under point loads and reactions
  Deflection under live load and under dead + live load (serviceability, Chapter L)

Internal units: the section unit (in or mm) with ksi or MPa, so moments are kip·in or N·mm
and forces kip or N. Plates are modelled without fillets or corner radii.
"""
import math
from dataclasses import dataclass, field

import numpy as np

from .model import BEAM_UNITS, combo_label
from .sections import props, active_overrides
from .solve import solve_beam, _CONV, _material

OK, BAD = "ok", "exceeds"
PHI = {  # (LRFD phi, ASD Omega)
    "b": (0.90, 1.67),
    "v": (0.90, 1.67),
    "v_rolled": (1.00, 1.50),
    "wly": (1.00, 1.50),
    "wcr": (0.75, 2.00),
}


def steel_ok(material):
    """AISC 360 covers carbon and low-alloy structural steel, not stainless or aluminum."""
    m = material.lower()
    return "steel" in m and "stainless" not in m and m.startswith("astm a")


# ============================================================== section geometry
@dataclass
class Geo:
    shape: str
    d: float = 0.0          # depth
    bf: float = 0.0         # flange width (or tube width B)
    tf: float = 0.0         # flange thickness (or tube wall t)
    tw: float = 0.0         # web thickness (or tube wall t)
    h: float = 0.0          # web height used for width-to-thickness and shear
    ho: float = 0.0         # distance between flange centroids
    A: float = 0.0
    Ix: float = 0.0
    Sx_top: float = 0.0
    Sx_bot: float = 0.0
    Zx: float = 0.0
    Iy: float = 0.0
    ry: float = 0.0
    J: float = 0.0
    Cw: float = 0.0
    rts: float = 0.0
    c: float = 1.0          # F2 c factor (1 for I, channel formula)
    k: float = 0.0          # distance from the outer flange face to the web toe of fillet
    from_manual: tuple = ()  # properties typed from the AISC Manual

    @property
    def Sx(self):
        return min(self.Sx_top, self.Sx_bot)


def geometry(shape, dims, overrides=None):
    p = props(shape, dims)
    g = Geo(shape, A=p.A, Ix=p.I, Sx_top=p.S_top, Sx_bot=p.S_bot, Zx=p.Z, d=p.depth)
    D = {k: float(v) for k, v in dims.items()}
    if shape in ("ibeam", "channel"):
        d, bf, tf, tw = D["d"], D["bf"], D["tf"], D["tw"]
        g.bf, g.tf, g.tw, g.h, g.ho = bf, tf, tw, d - 2 * tf, d - tf
        if shape == "ibeam":
            g.Iy = 2 * tf * bf ** 3 / 12 + g.h * tw ** 3 / 12
            g.J = (2 * bf * tf ** 3 + (d - tf) * tw ** 3) / 3
            g.Cw = g.Iy * g.ho ** 2 / 4
            g.c = 1.0
        else:
            xb = (2 * bf * tf * bf / 2 + g.h * tw * tw / 2) / g.A
            g.Iy = (2 * (tf * bf ** 3 / 12 + bf * tf * (bf / 2 - xb) ** 2)
                    + g.h * tw ** 3 / 12 + g.h * tw * (tw / 2 - xb) ** 2)
            b1, h1 = bf - tw / 2, d - tf
            g.J = (2 * b1 * tf ** 3 + h1 * tw ** 3) / 3
            g.Cw = (tf * b1 ** 3 * h1 ** 2 / 12) * (3 * b1 * tf + 2 * h1 * tw) / (6 * b1 * tf + h1 * tw)
            g.c = g.ho / 2 * math.sqrt(g.Iy / g.Cw)
        g.rts = math.sqrt(math.sqrt(g.Iy * g.Cw) / g.Sx)
    elif shape == "tee":
        d, bf, tf, tw = D["d"], D["bf"], D["tf"], D["tw"]
        g.bf, g.tf, g.tw, g.h = bf, tf, tw, d
        g.Iy = tf * bf ** 3 / 12 + (d - tf) * tw ** 3 / 12
        g.J = (bf * tf ** 3 + (d - tf / 2) * tw ** 3) / 3
    elif shape == "tube":
        H, B, t = D["H"], D["B"], D["t"]
        g.bf, g.tf, g.tw, g.h = B, t, t, H - 3 * t
        g.Iy = (H * B ** 3 - (H - 2 * t) * (B - 2 * t) ** 3) / 12
        g.J = 2 * t * (B - t) ** 2 * (H - t) ** 2 / ((B - t) + (H - t))
    elif shape == "pipe":
        g.bf, g.tf, g.tw = D["D"], D["t"], D["t"]
        g.Iy = g.Ix
        g.J = 2 * g.Ix
    elif shape == "rect":
        g.bf, g.tw = D["b"], D["b"]
        g.Iy = D["h"] * D["b"] ** 3 / 12
    elif shape == "round":
        g.bf = D["d"]
        g.Iy = g.Ix
    g.k = g.tf
    ov = active_overrides(shape, overrides)
    if ov:
        for key, attr in (("A", "A"), ("Ix", "Ix"), ("Zx", "Zx"), ("Iy", "Iy"), ("J", "J"),
                          ("Cw", "Cw"), ("ho", "ho"), ("kdes", "k")):
            if key in ov:
                setattr(g, attr, ov[key])
        if "Sx" in ov:
            g.Sx_top = g.Sx_bot = ov["Sx"]
        g.from_manual = tuple(ov)
        if shape in ("ibeam", "channel") and g.Cw:
            if shape == "channel":
                g.c = g.ho / 2 * math.sqrt(g.Iy / g.Cw)
            g.rts = ov.get("rts") or math.sqrt(math.sqrt(g.Iy * g.Cw) / g.Sx)
    g.ry = math.sqrt(g.Iy / g.A) if g.Iy else 0.0
    if ov.get("ry"):
        g.ry = ov["ry"]
    return g


# ============================================================== classification
def classify(g, E, Fy):
    """[(element, lambda, lambda_p, lambda_r, class)] per Table B4.1b."""
    r = math.sqrt(E / Fy)
    out = []

    def add(name, lam, lp, lr):
        cls = "compact" if lam <= lp else ("noncompact" if lam <= lr else "slender")
        out.append((name, lam, lp, lr, cls))

    if g.shape == "ibeam":
        add("Flange  bf/2tf", g.bf / (2 * g.tf), 0.38 * r, 1.0 * r)
        add("Web  h/tw", g.h / g.tw, 3.76 * r, 5.70 * r)
    elif g.shape == "channel":
        add("Flange  bf/tf", g.bf / g.tf, 0.38 * r, 1.0 * r)
        add("Web  h/tw", g.h / g.tw, 3.76 * r, 5.70 * r)
    elif g.shape == "tee":
        add("Flange  bf/2tf", g.bf / (2 * g.tf), 0.38 * r, 1.0 * r)
        add("Stem  d/tw", g.d / g.tw, 0.84 * r, 1.52 * r)
    elif g.shape == "tube":
        add("Flange  b/t", (g.bf - 3 * g.tf) / g.tf, 1.12 * r, 1.40 * r)
        add("Web  h/t", g.h / g.tw, 2.42 * r, 5.70 * r)
    elif g.shape == "pipe":
        add("Wall  D/t", g.bf / g.tf, 0.07 * E / Fy, 0.31 * E / Fy)
    return out


# ============================================================== flexure
@dataclass
class Flex:
    Mn: float
    limit: str          # governing limit state
    ref: str            # AISC section
    notes: list = field(default_factory=list)
    Lp: float = 0.0
    Lr: float = 0.0


class NotCovered(Exception):
    pass


def _lin(Mp, Mlow, x, x1, x2):
    return Mp - (Mp - Mlow) * (x - x1) / (x2 - x1)


def flexure(g, E, Fy, Lb, Cb, sagging=True):
    """Nominal flexural strength Mn for one unbraced length (internal units)."""
    cl = {c[0].split()[0]: c for c in classify(g, E, Fy)}
    r = math.sqrt(E / Fy)
    cands = []           # (Mn, limit state, reference)
    if g.shape in ("ibeam", "channel"):
        Sx, Zx = g.Sx, g.Zx
        Mp = Fy * Zx
        lam_f, lpf, lrf, cf = cl["Flange"][1:]
        lam_w, lpw, lrw, cw = cl["Web"][1:]
        if g.shape == "channel" and (cf != "compact" or cw != "compact"):
            raise NotCovered("AISC F2 covers channels with compact flanges and web only.")
        kc = min(max(4 / math.sqrt(g.h / g.tw), 0.35), 0.76)
        if cw == "compact":
            ref = "F2" if cf == "compact" else "F3"
            cands.append((Mp, "Yielding", "F2.1"))
            Lp = 1.76 * g.ry * r
            jc = g.J * g.c / (Sx * g.ho)
            Lr = 1.95 * g.rts * E / (0.7 * Fy) * math.sqrt(jc + math.sqrt(jc ** 2 + 6.76 * (0.7 * Fy / E) ** 2))
            if Lb > Lp:
                if Lb <= Lr:
                    Mn = min(Cb * _lin(Mp, 0.7 * Fy * Sx, Lb, Lp, Lr), Mp)
                else:
                    Fcr = Cb * math.pi ** 2 * E / (Lb / g.rts) ** 2 * math.sqrt(
                        1 + 0.078 * jc * (Lb / g.rts) ** 2)
                    Mn = min(Fcr * Sx, Mp)
                cands.append((Mn, "Lateral-torsional buckling", "F2.2"))
            if cf != "compact":
                if cf == "noncompact":
                    Mn = _lin(Mp, 0.7 * Fy * Sx, lam_f, lpf, lrf)
                else:
                    Mn = 0.9 * E * kc * Sx / lam_f ** 2
                cands.append((Mn, "Flange local buckling", "F3.2"))
        else:
            # doubly symmetric I with a noncompact (F4) or slender (F5) web
            hc = g.h
            aw = min(hc * g.tw / (g.bf * g.tf), 10.0)
            rt = g.bf / math.sqrt(12 * (1 + aw / 6))
            Myc = Fy * Sx
            if cw == "noncompact":
                ref = "F4"
                Mp = min(Fy * Zx, 1.6 * Fy * Sx)
                Rpc = min(Mp / Myc - (Mp / Myc - 1) * (lam_w - lpw) / (lrw - lpw), Mp / Myc)
                FL = 0.7 * Fy
                cands.append((Rpc * Myc, "Compression flange yielding", "F4.1"))
                Lp = 1.1 * rt * r
                jx = g.J / (Sx * g.ho)
                Lr = 1.95 * rt * E / FL * math.sqrt(jx + math.sqrt(jx ** 2 + 6.76 * (FL / E) ** 2))
                if Lb > Lp:
                    if Lb <= Lr:
                        Mn = min(Cb * _lin(Rpc * Myc, FL * Sx, Lb, Lp, Lr), Rpc * Myc)
                    else:
                        Fcr = Cb * math.pi ** 2 * E / (Lb / rt) ** 2 * math.sqrt(
                            1 + 0.078 * jx * (Lb / rt) ** 2)
                        Mn = min(Fcr * Sx, Rpc * Myc)
                    cands.append((Mn, "Lateral-torsional buckling", "F4.2"))
                if cf == "noncompact":
                    cands.append((_lin(Rpc * Myc, FL * Sx, lam_f, lpf, lrf),
                                  "Flange local buckling", "F4.3"))
                elif cf == "slender":
                    cands.append((0.9 * E * kc * Sx / lam_f ** 2, "Flange local buckling", "F4.3"))
            else:
                ref = "F5"
                if lam_w > 260:
                    raise NotCovered("The web is too slender (h/tw > 260) for an unstiffened "
                                     "web (AISC F13.2).")
                Rpg = min(1 - aw / (1200 + 300 * aw) * (hc / g.tw - 5.7 * r), 1.0)
                cands.append((Rpg * Fy * Sx, "Compression flange yielding", "F5.1"))
                Lp = 1.1 * rt * r
                Lr = math.pi * rt * math.sqrt(E / (0.7 * Fy))
                if Lb > Lp:
                    if Lb <= Lr:
                        Fcr = min(Cb * (Fy - 0.3 * Fy * (Lb - Lp) / (Lr - Lp)), Fy)
                    else:
                        Fcr = min(Cb * math.pi ** 2 * E / (Lb / rt) ** 2, Fy)
                    cands.append((Rpg * Fcr * Sx, "Lateral-torsional buckling", "F5.2"))
                if cf != "compact":
                    if cf == "noncompact":
                        Fcr = Fy - 0.3 * Fy * (lam_f - lpf) / (lrf - lpf)
                    else:
                        Fcr = 0.9 * E * kc / lam_f ** 2
                    cands.append((Rpg * Fcr * Sx, "Flange local buckling", "F5.3"))
        f = _pick(cands, ref)
        f.Lp, f.Lr = Lp, Lr
        return f

    if g.shape == "tee":
        Sx = g.Sx                       # to the stem tip (the smaller)
        My = Fy * Sx
        rIJ = math.sqrt(g.Iy * g.J)
        B = 2.3 * (g.d / Lb) * math.sqrt(g.Iy / g.J) if Lb > 0 else math.inf
        notes = ["Cb taken as 1.0 for tees (AISC F9 has no Cb)."]
        if sagging:                     # flange in compression, stem in tension
            Mp = min(Fy * g.Zx, 1.6 * My)
            cands.append((Mp, "Yielding", "F9.1"))
            Lp = 1.76 * g.ry * r
            Lr = 1.95 * (E / Fy) * rIJ / Sx * math.sqrt(2.36 * (Fy / E) * g.d * Sx / g.J + 1)
            if Lb > Lp:
                if Lb <= Lr:
                    Mn = _lin(Mp, My, Lb, Lp, Lr)
                else:
                    Mn = 1.95 * E / Lb * rIJ * (B + math.sqrt(1 + B ** 2))
                cands.append((min(Mn, Mp), "Lateral-torsional buckling", "F9.2(a)"))
            lam, lp, lr, cf = cl["Flange"][1:]
            Sxc = g.Sx_top
            if cf == "noncompact":
                cands.append((min(_lin(Mp, 0.7 * Fy * Sxc, lam, lp, lr), 1.6 * My),
                              "Flange local buckling", "F9.3"))
            elif cf == "slender":
                cands.append((0.7 * E * Sxc / lam ** 2, "Flange local buckling", "F9.3"))
        else:                           # stem in compression
            Lp = Lr = 0.0
            cands.append((My, "Yielding", "F9.1"))
            if Lb > 0:
                Mcr = 1.95 * E / Lb * rIJ * (-B + math.sqrt(1 + B ** 2))
                cands.append((min(Mcr, My), "Lateral-torsional buckling", "F9.2(b)"))
            lam = g.d / g.tw
            if lam <= 0.84 * r:
                Fcr = Fy
            elif lam <= 1.52 * r:
                Fcr = (1.43 - 0.515 * lam / r) * Fy
            else:
                Fcr = 1.52 * E / lam ** 2
            cands.append((Fcr * g.Sx_bot, "Stem local buckling", "F9.4"))
        f = _pick(cands, "F9")
        f.notes += notes
        f.Lp, f.Lr = Lp, Lr
        return f

    if g.shape == "tube":
        Sx, Zx = g.Sx, g.Zx
        Mp = Fy * Zx
        t = g.tf
        lam_f, lpf, lrf, cf = cl["Flange"][1:]
        lam_w, lpw, lrw, cw = cl["Web"][1:]
        if cw == "slender":
            raise NotCovered("Rectangular HSS with a slender web is outside this check.")
        cands.append((Mp, "Yielding", "F7.1"))
        if cf == "noncompact":
            cands.append((min(Mp - (Mp - Fy * Sx) * (3.57 * lam_f / r - 4.0), Mp),
                          "Flange local buckling", "F7.2"))
        elif cf == "slender":
            b = g.bf - 3 * t
            be = min(1.92 * t * r * (1 - 0.38 / lam_f * r), b)
            cands.append((Fy * _tube_Se(g, b - be), "Flange local buckling", "F7.2"))
        if cw == "noncompact":
            cands.append((min(Mp - (Mp - Fy * Sx) * (0.305 * lam_w / r - 0.738), Mp),
                          "Web local buckling", "F7.3"))
        rja = math.sqrt(g.J * g.A)
        Lp = 0.13 * E * g.ry * rja / Mp
        Lr = 2 * E * g.ry * rja / (0.7 * Fy * Sx)
        if Lb > Lp:
            if Lb <= Lr:
                Mn = min(Cb * _lin(Mp, 0.7 * Fy * Sx, Lb, Lp, Lr), Mp)
            else:
                Mn = min(2 * E * Cb * rja / (Lb / g.ry), Mp)
            cands.append((Mn, "Lateral-torsional buckling", "F7.4"))
        f = _pick(cands, "F7")
        f.Lp, f.Lr = Lp, Lr
        return f

    if g.shape == "pipe":
        Dt = g.bf / g.tf
        if Dt >= 0.45 * E / Fy:
            raise NotCovered("D/t is above 0.45E/Fy, outside AISC F8.")
        S = g.Sx
        cands.append((Fy * g.Zx, "Yielding", "F8.1"))
        if Dt > 0.07 * E / Fy:
            if Dt <= 0.31 * E / Fy:
                cands.append(((0.021 * E / Dt + Fy) * S, "Local buckling", "F8.2"))
            else:
                cands.append((0.33 * E / Dt * S, "Local buckling", "F8.2"))
        return _pick(cands, "F8")

    if g.shape in ("rect", "round"):
        My = Fy * g.Sx
        Mp = min(Fy * g.Zx, 1.6 * My)
        cands.append((Mp, "Yielding", "F11.1"))
        if g.shape == "rect" and Lb > 0:
            k = Lb * g.d / g.bf ** 2
            if k > 0.08 * E / Fy:
                if k <= 1.9 * E / Fy:
                    Mn = Cb * (1.52 - 0.274 * k * Fy / E) * My
                else:
                    Mn = 1.9 * E * Cb / k * g.Sx
                cands.append((min(Mn, Mp), "Lateral-torsional buckling", "F11.2"))
        return _pick(cands, "F11")

    raise NotCovered("No AISC flexure provisions for this section.")


def _pick(cands, ref):
    Mn, limit, sec = min(cands, key=lambda c: c[0])
    f = Flex(Mn, limit, sec)
    f.chapter = ref
    return f


def _tube_Se(g, lost):
    """Effective section modulus of a rectangular tube with `lost` width removed from the
    compression flange (F7.2(c)); corners sharp, as in the gross properties."""
    H, B, t = g.d, g.bf, g.tf
    rects = [(B, H, H / 2), (-(B - 2 * t), H - 2 * t, H / 2), (-lost, t, H - t / 2)]
    A = sum(w * h for w, h, _ in rects)
    yb = sum(w * h * y for w, h, y in rects) / A
    I = sum(w * h ** 3 / 12 + w * h * (y - yb) ** 2 for w, h, y in rects)
    return I / (H - yb)


# ============================================================== shear
def _cv2(h_t, kv, E, Fy):
    a = 1.10 * math.sqrt(kv * E / Fy)
    if h_t <= a:
        return 1.0
    if h_t <= 1.37 * math.sqrt(kv * E / Fy):
        return a / h_t
    return 1.51 * kv * E / (h_t ** 2 * Fy)


def shear(g, E, Fy, welded=False, Lv=None):
    """(Vn, phi key, reference, notes)"""
    if g.shape in ("ibeam", "channel"):
        Aw = g.d * g.tw
        ht = g.h / g.tw
        if g.shape == "ibeam" and not welded and ht <= 2.24 * math.sqrt(E / Fy):
            return 0.6 * Fy * Aw, "v_rolled", "G2.1(a)", ["Cv1 = 1.0, rolled I-shape"]
        kv = 5.34
        lim = 1.10 * math.sqrt(kv * E / Fy)
        cv1 = 1.0 if ht <= lim else lim / ht
        return 0.6 * Fy * Aw * cv1, "v", "G2.1(b)", [f"Cv1 = {cv1:.3f}, kv = 5.34 (no stiffeners)"]
    if g.shape == "tee":
        cv2 = _cv2(g.d / g.tw, 1.2, E, Fy)
        return 0.6 * Fy * g.d * g.tw * cv2, "v", "G3", [f"Cv2 = {cv2:.3f}, kv = 1.2"]
    if g.shape == "tube":
        cv2 = _cv2(g.h / g.tw, 5.0, E, Fy)
        return 0.6 * Fy * 2 * g.h * g.tw * cv2, "v", "G4", [f"Cv2 = {cv2:.3f}, h = H - 3t"]
    if g.shape == "pipe":
        Dt = g.bf / g.tf
        Lv = Lv or 1e9
        Fcr = min(max(1.60 * E / (math.sqrt(Lv / g.bf) * Dt ** 1.25), 0.78 * E / Dt ** 1.5),
                  0.6 * Fy)
        return Fcr * g.A / 2, "v", "G5", [f"Fcr = {Fcr:.4g}"]
    # solid bars: no specific AISC provision; shear yielding of the gross area
    return 0.6 * Fy * g.A, "v", "G1", ["no specific AISC provision for solid bars: 0.6 Fy A"]


# ============================================================== concentrated forces
def web_local(g, E, Fy, P, dist_end, lb):
    """J10.2 web local yielding and J10.3 web crippling for a compressive point force.
    k is taken as tf (no fillet), which is conservative. Returns [(Rn, phi key, name, ref)]."""
    d, tw, tf, k = g.d, g.tw, g.tf, g.k
    if dist_end > d:
        wly = Fy * tw * (5 * k + lb)
    else:
        wly = Fy * tw * (2.5 * k + lb)
    root = math.sqrt(E * Fy * tf / tw)
    r = (tw / tf) ** 1.5
    if dist_end >= d / 2:
        wcr = 0.80 * tw ** 2 * (1 + 3 * (lb / d) * r) * root
    elif lb / d <= 0.2:
        wcr = 0.40 * tw ** 2 * (1 + 3 * (lb / d) * r) * root
    else:
        wcr = 0.40 * tw ** 2 * (1 + (4 * lb / d - 0.2) * r) * root
    return [(wly, "wly", "Web local yielding", "J10.2"),
            (wcr, "wcr", "Web crippling", "J10.3")]


# ============================================================== the whole check
@dataclass
class CheckRow:
    group: str          # "Flexure", "Shear", "Web", "Deflection"
    item: str
    demand: str
    capacity: str
    ratio: float
    ref: str
    detail: str = ""
    combo: str = ""

    @property
    def status(self):
        return OK if self.ratio <= 1.0 + 1e-9 else BAD


@dataclass
class DesignResult:
    applicable: bool
    reason: str = ""
    method: str = "LRFD"
    combos: list = field(default_factory=list)        # [(label, factors, BeamResult)]
    service: object = None                            # D + L
    live: object = None                               # L only
    rows: list = field(default_factory=list)
    classes: list = field(default_factory=list)
    geo: object = None
    notes: list = field(default_factory=list)
    props_rows: list = field(default_factory=list)

    @property
    def max_ratio(self):
        return max([r.ratio for r in self.rows] + [0.0])

    @property
    def governing(self):
        return max(self.rows, key=lambda r: r.ratio) if self.rows else None

    @property
    def passes(self):
        return all(r.status == OK for r in self.rows)


def _segments(beam, res):
    """Unbraced lengths: [(a, b, free_end)] in display length units."""
    L = beam.length
    sup = sorted({round(r.x, 9) for r in res.reactions})
    if beam.bracing == "continuous":
        return [(0.0, L, False)]
    pts = set(sup)
    if beam.bracing == "points":
        pts |= {round(min(max(float(x), 0.0), L), 9) for x in beam.brace_points}
    pts = sorted(pts)
    segs = []
    if pts[0] > 1e-9 * L:
        segs.append((0.0, pts[0], True))
    for a, b in zip(pts[:-1], pts[1:]):
        if b - a > 1e-9 * L:
            segs.append((a, b, False))
    if pts[-1] < L * (1 - 1e-9):
        segs.append((pts[-1], L, True))
    return segs


def _cb(x, M, a, b):
    m = (x >= a - 1e-12) & (x <= b + 1e-12)
    Mmax = float(np.abs(M[m]).max()) if m.any() else 0.0
    if Mmax == 0:
        return 1.0
    q = [float(abs(np.interp(a + k * (b - a) / 4, x, M))) for k in (1, 2, 3)]
    return 12.5 * Mmax / (2.5 * Mmax + 3 * q[0] + 4 * q[1] + 3 * q[2])


def _deflection_rows(beam, out):
    """Live-load deflection against L/limit, dead + live against L/limit_total
    (cantilevers and overhangs against 2L)."""
    us = BEAM_UNITS[beam.units]
    Lu, D = us["length"], us["defl"]
    rows = []
    has_live = any(ld.case == "L" for ld in beam.loads)
    for res, lim, what in ((out.live, beam.defl_limit, "live load"),
                           (out.service, beam.defl_limit_total, "dead + live")):
        if lim <= 0 or (what == "live load" and not has_live):
            continue
        for sc in res.span_checks:
            ratio = sc.defl / sc.allowed if sc.allowed > 0 else 0.0
            rows.append(CheckRow(
                "Deflection", f"Deflection, {what}, {sc.label.lower()}",
                f"{sc.defl:.4g} {D} ({sc.ratio_text})",
                f"{'2L' if sc.overhang else 'L'}/{lim:g} = {sc.allowed:.4g} {D}", ratio,
                "L3", f"at {sc.at:.4g} {Lu}"))
    return rows


def _shear_span(res):
    """Lv for AISC G5: distance from the largest shear to the nearest zero shear."""
    V, x = res.V, res.x
    i = int(np.argmax(np.abs(V)))
    best = x[-1] - x[0]
    for j in range(i + 1, len(V)):
        if V[j] * V[i] <= 0:
            best = min(best, x[j] - x[i])
            break
    for j in range(i - 1, -1, -1):
        if V[j] * V[i] <= 0:
            best = min(best, x[i] - x[j])
            break
    return max(best, 1e-9)


def design_check(beam):
    us = BEAM_UNITS[beam.units]
    out = DesignResult(applicable=False, method=beam.method)
    out.service = solve_beam(beam, {"D": 1.0, "L": 1.0}, beam.defl_limit_total)
    out.live = solve_beam(beam, {"D": 0.0, "L": 1.0}, beam.defl_limit)
    if beam.shape == "custom":
        out.reason = ("The AISC checks need the plate dimensions: choose a shape instead of "
                      "Custom.")
    elif not steel_ok(beam.material):
        out.reason = f"AISC 360 applies to structural steel, not {beam.material}."
    if out.reason:
        out.rows = _deflection_rows(beam, out)
        return out
    lrfd = beam.method == "LRFD"
    combos = [c for c in beam.combos if any(c)] or [[1.4, 0.0], [1.2, 1.6]]
    for c in combos:
        r = solve_beam(beam, {"D": c[0], "L": c[1]})
        out.combos.append((combo_label(c), c, r))
    E, Fy, _ = _material(beam)
    g = geometry(beam.shape, beam.dims, beam.overrides)
    out.geo = g
    out.classes = classify(g, E, Fy)
    out.applicable = True
    cv = _CONV[beam.units]
    fl, ff, fm = cv["length"], cv["force"], cv["moment"]
    Lu, F, Mu_ = us["length"], us["force"], us["moment"]

    def cap(Rn, key):
        phi, om = PHI[key]
        return Rn * phi if lrfd else Rn / om

    sym = ("φ", "u") if lrfd else ("/Ω", "a")

    def capname(n):
        return f"φ{n}" if lrfd else f"{n}/Ω"

    # ---- flexure, per unbraced segment, worst combination
    try:
        for a, b, free in _segments(beam, out.combos[0][2]):
            Lb = 0.0 if beam.bracing == "continuous" else (b - a) * fl
            worst = None
            for label, c, r in out.combos:
                m = (r.x >= a - 1e-12) & (r.x <= b + 1e-12)
                if not m.any():
                    continue
                Cb = 1.0 if free else _cb(r.x, r.M, a, b)
                for sag in (True, False):
                    Mreq = float(r.M[m].max()) if sag else float(-r.M[m].min())
                    if Mreq <= 1e-9 * (np.abs(r.M).max() + 1e-30):
                        continue
                    f = flexure(g, E, Fy, Lb, Cb, sag)
                    Mc = cap(f.Mn, "b") / fm
                    ratio = Mreq / Mc
                    if worst is None or ratio > worst[0]:
                        worst = (ratio, label, Mreq, Mc, f, Cb, sag)
            if worst is None:
                continue
            ratio, label, Mreq, Mc, f, Cb, sag = worst
            where = (f"{'Cantilever ' if free else ''}{a:g} to {b:g} {Lu}"
                     if beam.bracing != "continuous" else "Whole beam (continuously braced)")
            det = (f"Lb = {Lb / fl:.4g} {Lu}, Cb = {Cb:.2f}; {f.limit} governs "
                   f"({f.ref}); {'sagging' if sag else 'hogging'}; {label}")
            if f.Lp or f.Lr:
                det += f"; Lp = {f.Lp / fl:.3g}, Lr = {f.Lr / fl:.3g} {Lu}"
            for n in getattr(f, "notes", []):
                if n not in out.notes:
                    out.notes.append(n)
            out.rows.append(CheckRow("Flexure", f"Bending, {where}",
                                     f"M{sym[1]} = {Mreq:.4g} {Mu_}",
                                     f"{capname('Mn')} = {Mc:.4g} {Mu_}", ratio, f.ref, det,
                                     label))
    except NotCovered as e:
        out.applicable = False
        out.reason = str(e)
        out.rows = _deflection_rows(beam, out)
        return out
    if beam.bracing == "continuous" and any(r.M_neg < 0 for _, _, r in out.combos) \
            and g.shape not in ("pipe", "round"):
        out.notes.append("Continuous bracing is assumed for both flanges. Where the moment is "
                         "hogging (over interior supports, at fixed ends, on overhangs) the "
                         "bottom flange is in compression, and a deck on the top flange does "
                         "not brace it: list brace points instead if it isn't braced.")

    # ---- shear: the largest shear in any combination
    worst = max(((abs(r.V_max), label, r.V_max_at, r) for label, c, r in out.combos),
                key=lambda t: t[0])
    Vn, key, ref, notes = shear(g, E, Fy, beam.welded, _shear_span(worst[3]) * fl)
    Vc = cap(Vn, key) / ff
    out.rows.append(CheckRow("Shear", "Shear", f"V{sym[1]} = {worst[0]:.4g} {F}",
                             f"{capname('Vn')} = {Vc:.4g} {F}", worst[0] / Vc, ref,
                             f"at {worst[2]:.4g} {Lu}; {'; '.join(notes)}; {worst[1]}"))

    # ---- concentrated forces on I-shapes and channels
    if g.shape in ("ibeam", "channel"):
        forces = {}     # position -> (kind, worst force per combo)
        for label, c, r in out.combos:
            for rx in r.reactions:
                if rx.kind != "fixed" and rx.force > 0:
                    k = ("Support", round(rx.x, 9))
                    if rx.force > forces.get(k, (0, ""))[0]:
                        forces[k] = (rx.force, label)
        for label, c, r in out.combos:
            fac = {"D": c[0], "L": c[1]}
            tot = {}
            for ld in beam.loads:
                if ld.kind == "point":
                    tot[round(ld.x, 9)] = tot.get(round(ld.x, 9), 0.0) + \
                        fac.get(ld.case, 1.0) * ld.value
            for x, P in tot.items():
                k = ("Point load", x)
                if P > forces.get(k, (0, ""))[0]:
                    forces[k] = (P, label)
        for (kind, x), (P, label) in sorted(forces.items(), key=lambda t: t[0][1]):
            lb = beam.bearing_support if kind == "Support" else beam.bearing_load
            dist = min(x, beam.length - x) * fl
            for Rn, key, name, ref in web_local(g, E, Fy, P * ff, dist, lb):
                Rc = cap(Rn, key) / ff
                out.rows.append(CheckRow(
                    "Web", f"{name}, {kind.lower()} at {x:g} {Lu}",
                    f"{'R' if kind == 'Support' else 'P'}{sym[1]} = {P:.4g} {F}",
                    f"{capname('Rn')} = {Rc:.4g} {F}", P / Rc, ref,
                    f"bearing length {lb:g} {us['dim']}, "
                    f"{'within d of the end' if dist <= g.d else 'away from the end'}; {label}"))
        if "kdes" not in g.from_manual:
            out.notes.append("Web local yielding and crippling use k = tf (no fillet), which "
                             "is conservative; type kdes from the Manual for the exact value.")
        out.notes.append("No bearing stiffeners are assumed at supports or point loads.")

    out.rows += _deflection_rows(beam, out)

    if g.shape == "channel" and not {"Iy", "Cw", "J"} <= set(g.from_manual):
        out.notes.append("Rolled channels have sloping flanges: Iy and Cw from plate sizes are "
                         "too high (about 25% for a C10), so lateral-torsional buckling would be "
                         "unconservative. Type Iy, J and Cw from the AISC Manual for C and MC "
                         "shapes.")
    if g.shape == "tube" and not g.from_manual:
        out.notes.append("HSS: enter the design wall thickness (0.93 × nominal for ERW tubes). "
                         "Corner radii are ignored.")

    # ---- properties used, for the report
    dim, mod = us["dim"], us["modulus"]
    pr = [("Iy", g.Iy, us["inertia"]), ("ry", g.ry, dim), ("J", g.J, us["inertia"])]
    if g.Cw:
        pr += [("Cw", g.Cw, f"{dim}⁶"), ("rts", g.rts, dim), ("ho", g.ho, dim)]
    pr += [("Sx (min)", g.Sx, mod), ("Zx", g.Zx, mod)]
    out.props_rows = pr
    return out
