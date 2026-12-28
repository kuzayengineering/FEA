"""The beam calculator's input: span, supports, loads, section and material.

Saved as a small text file (JSON) with the extension .feabeam.

Sign conventions shown to the user:
  * loads are positive DOWNWARD (gravity); a negative value is an uplift
  * an applied moment is positive CLOCKWISE
  * positive bending moment = sagging (tension at the bottom)
"""
import json
from dataclasses import dataclass, field, asdict

from .sections import SHAPES

BEAM_UNITS = {
    "US": dict(label="US (ft, kips, in)", length="ft", force="kip", dist="kip/ft",
               moment="kip·ft", dim="in", stress="ksi", defl="in", area="in²", inertia="in⁴",
               modulus="in³", weight="lb/ft"),
    "SI": dict(label="Metric (m, kN, mm)", length="m", force="kN", dist="kN/m", moment="kN·m",
               dim="mm", stress="MPa", defl="mm", area="mm²", inertia="mm⁴", modulus="mm³",
               weight="kN/m"),
}

SUPPORT_KINDS = {
    "pin": "Pin",
    "roller": "Roller",
    "fixed": "Fixed (built in)",
}

LOAD_CASES = {"D": "Dead", "L": "Live"}

# ASCE 7 basic combinations for gravity load: (dead factor, live factor)
DEFAULT_COMBOS = {
    "LRFD": [[1.4, 0.0], [1.2, 1.6]],
    "ASD": [[1.0, 0.0], [1.0, 1.0]],
}

BRACING = {
    "supports": "At the supports only",
    "points": "At the supports and the points listed",
    "continuous": "Continuously (e.g. deck on the compression flange)",
}

LOAD_KINDS = {
    "point": "Point load",
    "moment": "Point moment",
    "udl": "Uniform load",
    "linear": "Varying load",
}

FILE_EXT = ".feabeam"

# US -> metric factors: ft->m, kip->kN, kip/ft->kN/m, kip·ft->kN·m, in->mm
_TO_SI = dict(length=0.3048, force=4.4482216, dist=14.5939029, moment=1.3558179, dim=25.4)
_DIM_POWER = dict(A=2, I=4, Z=3, Av=2)      # custom-section properties


def combo_label(c):
    """'1.2D + 1.6L' from [1.2, 1.6]."""
    parts = []
    for f, name in zip(c, "DL"):
        if f:
            parts.append(f"{f:g}{name}" if f != 1 else name)
    return " + ".join(parts) or "(nothing)"


@dataclass
class BeamSupport:
    kind: str = "pin"
    x: float = 0.0


@dataclass
class BeamLoad:
    kind: str = "point"
    value: float = 0.0       # P, M, w, or the start value of a varying load
    value2: float = 0.0      # end value of a varying load
    x: float = 0.0           # position of a point load or moment; start of a distributed load
    x2: float = 0.0          # end of a distributed load
    name: str = ""
    case: str = "L"          # "D" dead or "L" live


@dataclass
class Beam:
    title: str = "Beam"
    units: str = "US"
    length: float = 20.0
    supports: list = field(default_factory=list)
    loads: list = field(default_factory=list)
    shape: str = "ibeam"
    dims: dict = field(default_factory=dict)
    material: str = "ASTM A992 steel"
    self_weight: bool = True
    defl_limit: float = 360.0          # live-load deflection limit, L/360
    defl_limit_total: float = 240.0    # dead + live deflection limit, L/240
    notes: str = ""
    # ---- AISC 360 design check
    method: str = "LRFD"               # "LRFD" or "ASD"
    combos: list = field(default_factory=lambda: [list(c) for c in DEFAULT_COMBOS["LRFD"]])
    bracing: str = "supports"          # see BRACING
    brace_points: list = field(default_factory=list)   # positions (length unit)
    bearing_support: float = 0.0       # bearing length at supports (section unit, in or mm)
    bearing_load: float = 0.0          # bearing length under point loads (section unit)
    welded: bool = False               # built-up I-shape (affects AISC G2.1 shear)
    overrides: dict = field(default_factory=dict)   # AISC Manual properties (see sections)

    @staticmethod
    def example(units="US"):
        """A simply supported beam with a uniform load and a point load."""
        if units == "US":
            b = Beam(units="US", length=20.0)
            b.supports = [BeamSupport("pin", 0.0), BeamSupport("roller", 20.0)]
            b.loads = [BeamLoad("udl", 0.4, 0, 0.0, 20.0, "Floor dead load", "D"),
                       BeamLoad("udl", 0.6, 0, 0.0, 20.0, "Floor live load", "L"),
                       BeamLoad("point", 5.0, 0, 8.0, 0, "Hoist", "L")]
            b.bearing_support = 4.0
            b.bracing = "continuous"
        else:
            b = Beam(units="SI", length=6.0, material="ASTM A572 Gr 50 steel")
            b.supports = [BeamSupport("pin", 0.0), BeamSupport("roller", 6.0)]
            b.loads = [BeamLoad("udl", 6.0, 0, 0.0, 6.0, "Floor dead load", "D"),
                       BeamLoad("udl", 9.0, 0, 0.0, 6.0, "Floor live load", "L"),
                       BeamLoad("point", 20.0, 0, 2.5, 0, "Hoist", "L")]
            b.bearing_support = 100.0
            b.bracing = "continuous"
        b.shape = "ibeam"
        b.dims = dict(SHAPES["ibeam"]["defaults"][units])
        return b

    def converted(self, units):
        """A copy of this beam with every number changed to the other unit system."""
        import copy
        b = copy.deepcopy(self)
        if units == self.units or units not in BEAM_UNITS:
            return b
        f = _TO_SI if units == "SI" else {k: 1 / v for k, v in _TO_SI.items()}
        b.units = units
        b.length = self.length * f["length"]
        for s in b.supports:
            s.x *= f["length"]
        for ld in b.loads:
            ld.x *= f["length"]
            ld.x2 *= f["length"]
            k = {"point": "force", "moment": "moment"}.get(ld.kind, "dist")
            ld.value *= f[k]
            ld.value2 *= f[k]
        b.dims = {k: v * f["dim"] ** (_DIM_POWER.get(k, 1) if self.shape == "custom" else 1)
                  for k, v in self.dims.items()}
        b.brace_points = [x * f["length"] for x in self.brace_points]
        from .sections import OVERRIDE_KEYS
        pw = {k: p for k, _, p in OVERRIDE_KEYS}
        b.overrides = {k: v * f["dim"] ** pw.get(k, 1) for k, v in self.overrides.items()}
        b.bearing_support = self.bearing_support * f["dim"]
        b.bearing_load = self.bearing_load * f["dim"]
        return b

    def combo_label(self, c):
        return combo_label(c)

    # ------------------------------------------------------------------ files
    def to_dict(self):
        d = asdict(self)
        d["file"] = "Kuzay Engineering FEA beam"
        d["format"] = 1
        return d

    @staticmethod
    def from_dict(d):
        b = Beam()
        for k in ("title", "units", "length", "shape", "dims", "material", "self_weight",
                  "defl_limit", "defl_limit_total", "notes", "method", "combos", "bracing",
                  "brace_points", "bearing_support", "bearing_load", "welded", "overrides"):
            if k in d:
                setattr(b, k, d[k])
        b.supports = [BeamSupport(**s) for s in d.get("supports", [])]
        b.loads = [BeamLoad(**ld) for ld in d.get("loads", [])]
        if b.units not in BEAM_UNITS:
            b.units = "US"
        if b.method not in DEFAULT_COMBOS:
            b.method = "LRFD"
        if b.bracing not in BRACING:
            b.bracing = "supports"
        return b

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=1)

    @staticmethod
    def load(path):
        with open(path, encoding="utf-8") as f:
            return Beam.from_dict(json.load(f))
