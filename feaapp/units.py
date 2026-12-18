"""Unit systems and the material library.

The whole model is solved in one consistent set of units, picked per study:

  "in"  - inches, pounds-force, psi   (US customary)
  "mm"  - millimetres, newtons, MPa   (metric)

STEP files are converted to the study's length unit when they are read, so a
part drawn in millimetres can be analysed in inches and the other way round.
"""
from dataclasses import dataclass

UNIT_SYSTEMS = {
    "in": dict(
        label="US customary (in, lbf, psi)",
        length="in", force="lbf", stress="psi", area="in²",
        stiffness="lbf/in", foundation="lbf/in³",
        # results are shown in friendlier units
        stress_show="ksi", stress_show_factor=1e-3,
        occ_unit="INCH",
    ),
    "mm": dict(
        label="Metric (mm, N, MPa)",
        length="mm", force="N", stress="MPa", area="mm²",
        stiffness="N/mm", foundation="N/mm³",
        stress_show="MPa", stress_show_factor=1.0,
        occ_unit="MM",
    ),
}

PSI_PER_MPA = 145.0377377
# weight density: lbf/in³ per kN/m³
LBF_IN3_PER_KN_M3 = 1.0 / 271.447


@dataclass
class Material:
    name: str
    E_mpa: float          # Young's modulus
    nu: float             # Poisson's ratio
    Fy_mpa: float         # yield stress
    Fu_mpa: float         # tensile strength
    gamma_kn_m3: float    # weight density

    # values in the study's unit system -------------------------------------
    def E(self, units):
        return self.E_mpa * (PSI_PER_MPA if units == "in" else 1.0)

    def Fy(self, units):
        return self.Fy_mpa * (PSI_PER_MPA if units == "in" else 1.0)

    def Fu(self, units):
        return self.Fu_mpa * (PSI_PER_MPA if units == "in" else 1.0)

    def gamma(self, units):
        """Weight per unit volume (lbf/in³ or N/mm³)."""
        return self.gamma_kn_m3 * (LBF_IN3_PER_KN_M3 if units == "in" else 1e-6)

    def to_dict(self):
        return dict(name=self.name, E_mpa=self.E_mpa, nu=self.nu, Fy_mpa=self.Fy_mpa,
                    Fu_mpa=self.Fu_mpa, gamma_kn_m3=self.gamma_kn_m3)

    @staticmethod
    def from_dict(d):
        return Material(**d)


def _ksi(v):
    return v * 1000.0 / PSI_PER_MPA


STEEL_E = 29000 * 1000 / PSI_PER_MPA     # 29,000 ksi in MPa
STEEL_GAMMA = 77.0                        # kN/m³ (490 pcf)

MATERIALS = [
    Material("ASTM A36 steel", STEEL_E, 0.3, _ksi(36), _ksi(58), STEEL_GAMMA),
    Material("ASTM A572 Gr 50 steel", STEEL_E, 0.3, _ksi(50), _ksi(65), STEEL_GAMMA),
    Material("ASTM A992 steel", STEEL_E, 0.3, _ksi(50), _ksi(65), STEEL_GAMMA),
    Material("ASTM A514 steel (100 ksi)", STEEL_E, 0.3, _ksi(100), _ksi(110), STEEL_GAMMA),
    Material("ASTM A500 Gr C tube (round)", STEEL_E, 0.3, _ksi(46), _ksi(62), STEEL_GAMMA),
    Material("ASTM A500 Gr C tube (square/rect)", STEEL_E, 0.3, _ksi(50), _ksi(62), STEEL_GAMMA),
    Material("Stainless 304", 193000, 0.29, 205, 515, 78.5),
    Material("Stainless 316", 193000, 0.29, 205, 515, 78.5),
    Material("Aluminum 6061-T6", 68900, 0.33, 276, 310, 26.6),
    Material("Aluminum 5052-H32", 70300, 0.33, 193, 228, 26.3),
]


def material_by_name(name):
    for m in MATERIALS:
        if m.name == name:
            return m
    return None


def fmt(v, digits=4):
    """Format a number with sensible significant figures and thousands separators."""
    if v is None:
        return "-"
    av = abs(v)
    if av == 0:
        return "0"
    if av >= 1000:
        return f"{v:,.0f}"
    if av >= 100:
        return f"{v:.1f}"
    if av >= 1:
        return f"{v:.{max(digits - 2, 1)}f}".rstrip("0").rstrip(".") if digits > 2 else f"{v:.1f}"
    if av >= 1e-3:
        return f"{v:.4f}"
    return f"{v:.3e}"
