"""Cross-section properties for the classical beam calculator.

Every shape except the round ones is built from rectangles (a hollow tube is an
outer rectangle minus an inner one), which gives exact area, centroid, moment of
inertia, first moment Q and plastic modulus Z. Fillets and corner radii are
ignored, so values are slightly below the AISC tables for rolled shapes and HSS;
use "Custom" to type tabulated values instead.

Dimensions are in the beam's section unit (in or mm). y is measured up from the
bottom of the section; bending is about the horizontal axis (strong axis).
"""
import math
from dataclasses import dataclass

SHAPES = {
    "ibeam": dict(label="I-beam / W shape", dims=[("d", "Depth d"), ("bf", "Flange width bf"),
                                                   ("tf", "Flange thickness tf"),
                                                   ("tw", "Web thickness tw")],
                  defaults={"US": dict(d=12.0, bf=6.5, tf=0.38, tw=0.23),
                            "SI": dict(d=300.0, bf=150.0, tf=10.0, tw=6.0)}),
    "channel": dict(label="Channel (strong axis)", dims=[("d", "Depth d"), ("bf", "Flange width bf"),
                                                         ("tf", "Flange thickness tf"),
                                                         ("tw", "Web thickness tw")],
                    defaults={"US": dict(d=10.0, bf=2.75, tf=0.44, tw=0.38),
                              "SI": dict(d=250.0, bf=75.0, tf=11.0, tw=9.0)}),
    "tee": dict(label="Tee (flange on top)", dims=[("d", "Overall depth d"),
                                                   ("bf", "Flange width bf"),
                                                   ("tf", "Flange thickness tf"),
                                                   ("tw", "Stem thickness tw")],
                defaults={"US": dict(d=6.0, bf=6.5, tf=0.38, tw=0.23),
                          "SI": dict(d=150.0, bf=150.0, tf=10.0, tw=6.0)}),
    "tube": dict(label="Rectangular tube (HSS)", dims=[("H", "Depth H"), ("B", "Width B"),
                                                       ("t", "Wall thickness t")],
                 defaults={"US": dict(H=8.0, B=4.0, t=0.25), "SI": dict(H=200.0, B=100.0, t=6.0)}),
    "pipe": dict(label="Pipe / round tube", dims=[("D", "Outside diameter D"),
                                                  ("t", "Wall thickness t")],
                 defaults={"US": dict(D=6.625, t=0.28), "SI": dict(D=168.3, t=7.1)}),
    "rect": dict(label="Solid rectangle / plate", dims=[("h", "Depth h"), ("b", "Width b")],
                 defaults={"US": dict(h=6.0, b=1.0), "SI": dict(h=150.0, b=25.0)}),
    "round": dict(label="Solid round bar", dims=[("d", "Diameter d")],
                  defaults={"US": dict(d=2.0), "SI": dict(d=50.0)}),
    "custom": dict(label="Custom (type the properties)",
                   dims=[("A", "Area A"), ("I", "Moment of inertia Ix"),
                         ("c_top", "Centroid to top fibre"), ("c_bot", "Centroid to bottom fibre"),
                         ("Z", "Plastic modulus Zx (0 = unknown)"),
                         ("Av", "Shear area, e.g. d·tw (0 = use A)")],
                   defaults={"US": dict(A=7.65, I=204.0, c_top=6.11, c_bot=6.11, Z=37.2, Av=2.81),
                             "SI": dict(A=5000.0, I=8.0e7, c_top=150.0, c_bot=150.0, Z=6.0e5,
                                        Av=1800.0)}),
}


class SectionError(ValueError):
    pass


@dataclass
class SectionProps:
    A: float            # area
    I: float            # moment of inertia about the horizontal centroidal axis
    depth: float
    c_top: float        # centroid to top fibre
    c_bot: float        # centroid to bottom fibre
    Z: float            # plastic section modulus (0 if unknown)
    shear_factor: float  # max shear stress = V * shear_factor  (= Q/(I b) at the neutral axis)
    shear_note: str

    @property
    def S_top(self):
        return self.I / self.c_top

    @property
    def S_bot(self):
        return self.I / self.c_bot

    @property
    def S_min(self):
        return min(self.S_top, self.S_bot)


def _rects(shape, d):
    """(width, height, y_centre) rectangles; negative width removes material."""
    if shape == "rect":
        return [(d["b"], d["h"], d["h"] / 2)]
    if shape == "tube":
        H, B, t = d["H"], d["B"], d["t"]
        if 2 * t >= min(H, B):
            raise SectionError("The wall is too thick for the tube size.")
        return [(B, H, H / 2), (-(B - 2 * t), H - 2 * t, H / 2)]
    if shape in ("ibeam", "channel"):
        D, bf, tf, tw = d["d"], d["bf"], d["tf"], d["tw"]
        if 2 * tf >= D:
            raise SectionError("The flanges are thicker than the depth allows.")
        if tw > bf:
            raise SectionError("The web is wider than the flanges.")
        return [(bf, tf, D - tf / 2), (tw, D - 2 * tf, D / 2), (bf, tf, tf / 2)]
    if shape == "tee":
        D, bf, tf, tw = d["d"], d["bf"], d["tf"], d["tw"]
        if tf >= D:
            raise SectionError("The flange is thicker than the overall depth.")
        if tw > bf:
            raise SectionError("The stem is wider than the flange.")
        return [(bf, tf, D - tf / 2), (tw, D - tf, (D - tf) / 2)]
    raise SectionError(f"Unknown shape {shape}")


def _area_above(rects, y):
    """Area and first moment (about y) of the material above level y."""
    a = q = 0.0
    for w, h, yc in rects:
        lo, hi = yc - h / 2, yc + h / 2
        top, bot = hi, max(lo, y)
        if top > bot:
            a += w * (top - bot)
            q += w * (top - bot) * ((top + bot) / 2 - y)
    return a, q


def _width_at(rects, y):
    return sum(w for w, h, yc in rects if yc - h / 2 < y < yc + h / 2)


def props(shape, dims):
    """Section properties for a shape and its dimensions (all in the section unit)."""
    if shape not in SHAPES:
        raise SectionError(f"Unknown shape {shape}")
    d = {k: float(dims.get(k, 0.0)) for k, _ in SHAPES[shape]["dims"]}
    if shape == "custom":
        for k in ("A", "I", "c_top", "c_bot"):
            if d[k] <= 0:
                raise SectionError("Area, moment of inertia and both fibre distances must be "
                                   "greater than zero.")
        Av = d["Av"] if d["Av"] > 0 else d["A"]
        return SectionProps(d["A"], d["I"], d["c_top"] + d["c_bot"], d["c_top"], d["c_bot"],
                            max(d["Z"], 0.0), 1.0 / Av,
                            "average shear on the shear area, V/Av")
    for k, label in SHAPES[shape]["dims"]:
        if d[k] <= 0:
            raise SectionError(f"{label} must be greater than zero.")
    if shape == "round":
        D = d["d"]
        A = math.pi * D ** 2 / 4
        return SectionProps(A, math.pi * D ** 4 / 64, D, D / 2, D / 2, D ** 3 / 6, 4 / (3 * A),
                            "at the neutral axis, VQ/(Ib) = 4V/(3A)")
    if shape == "pipe":
        D, t = d["D"], d["t"]
        if 2 * t >= D:
            raise SectionError("The wall is too thick for the pipe diameter.")
        Di = D - 2 * t
        A = math.pi * (D ** 2 - Di ** 2) / 4
        I = math.pi * (D ** 4 - Di ** 4) / 64
        Q = (D ** 3 - Di ** 3) / 12
        return SectionProps(A, I, D, D / 2, D / 2, (D ** 3 - Di ** 3) / 6, Q / (I * 2 * t),
                            "at the neutral axis, VQ/(Ib)")
    rects = _rects(shape, d)
    A = sum(w * h for w, h, _ in rects)
    ybar = sum(w * h * yc for w, h, yc in rects) / A
    I = sum(w * h ** 3 / 12 + w * h * (yc - ybar) ** 2 for w, h, yc in rects)
    depth = max(yc + h / 2 for w, h, yc in rects)
    _, Q = _area_above(rects, ybar)
    b = _width_at(rects, ybar)
    # plastic neutral axis: equal area above and below
    lo, hi = 0.0, depth
    for _ in range(200):
        mid = (lo + hi) / 2
        if _area_above(rects, mid)[0] > A / 2:
            lo = mid
        else:
            hi = mid
    ypna = (lo + hi) / 2
    a_up, q_up = _area_above(rects, ypna)
    # first moment of the part below the PNA = (total first moment about PNA) - part above
    q_total = sum(w * h * (yc - ypna) for w, h, yc in rects)
    Z = q_up + (q_up - q_total)
    return SectionProps(A, I, depth, depth - ybar, ybar, Z, Q / (I * b),
                        "at the neutral axis, VQ/(Ib)")


# ---- AISC Manual properties typed by the user, replacing the plate-dimension values
# (key, label, power of the section length unit)
OVERRIDE_KEYS = [("A", "Area A", 2), ("Ix", "Ix", 4), ("Sx", "Sx", 3), ("Zx", "Zx", 3),
                 ("Iy", "Iy", 4), ("ry", "ry", 1), ("J", "J", 4), ("Cw", "Cw", 6),
                 ("rts", "rts", 1), ("ho", "ho", 1), ("kdes", "k (design)", 1)]
OVERRIDE_SHAPES = ("ibeam", "channel", "tube", "pipe")


def active_overrides(shape, ov):
    """The overrides that apply: only for doubly symmetric rolled shapes, values > 0."""
    if shape not in OVERRIDE_SHAPES or not ov:
        return {}
    return {k: float(v) for k, v in ov.items() if v and float(v) > 0}


def apply_overrides(sec, shape, ov):
    ov = active_overrides(shape, ov)
    if "A" in ov:
        sec.A = ov["A"]
    if "Ix" in ov:
        sec.I = ov["Ix"]
    if "Sx" in ov:
        sec.c_top = sec.c_bot = sec.I / ov["Sx"]
    if "Zx" in ov:
        sec.Z = ov["Zx"]
    return sec
