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
    defl_limit: float = 360.0
    notes: str = ""

    @staticmethod
    def example(units="US"):
        """A simply supported beam with a uniform load and a point load."""
        if units == "US":
            b = Beam(units="US", length=20.0)
            b.supports = [BeamSupport("pin", 0.0), BeamSupport("roller", 20.0)]
            b.loads = [BeamLoad("udl", 1.0, 0, 0.0, 20.0, "Dead + live"),
                       BeamLoad("point", 5.0, 0, 8.0, 0, "Hoist")]
        else:
            b = Beam(units="SI", length=6.0, material="ASTM A572 Gr 50 steel")
            b.supports = [BeamSupport("pin", 0.0), BeamSupport("roller", 6.0)]
            b.loads = [BeamLoad("udl", 15.0, 0, 0.0, 6.0, "Dead + live"),
                       BeamLoad("point", 20.0, 0, 2.5, 0, "Hoist")]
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
        return b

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
                  "defl_limit", "notes"):
            if k in d:
                setattr(b, k, d[k])
        b.supports = [BeamSupport(**s) for s in d.get("supports", [])]
        b.loads = [BeamLoad(**ld) for ld in d.get("loads", [])]
        if b.units not in BEAM_UNITS:
            b.units = "US"
        return b

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=1)

    @staticmethod
    def load(path):
        with open(path, encoding="utf-8") as f:
            return Beam.from_dict(json.load(f))
