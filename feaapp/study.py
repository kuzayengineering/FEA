"""The study: everything that defines one analysis.

A study is saved as a single ``.feastudy`` file. It is a zip archive that
holds the settings (study.json), a copy of the STEP file, and the results
once the model has been solved, so one file can be emailed or archived.
"""
import io
import json
import os
import tempfile
import zipfile
from dataclasses import dataclass, field, asdict

from .units import Material, MATERIALS

STUDY_VERSION = 1

# ---------------------------------------------------------------------------
# Support and load types.  Each entry: label shown to the user, whether it
# needs faces, default parameters, and a short explanation.
# ---------------------------------------------------------------------------
SUPPORT_TYPES = {
    "fixed": dict(
        label="Fixed",
        faces=True, params={},
        help="The selected faces cannot move in any direction (fully welded or clamped).",
    ),
    "fixed_dirs": dict(
        label="Roller / fixed directions",
        faces=True, params=dict(x=False, y=False, z=True),
        help="The selected faces cannot move in the ticked global directions, "
             "but are free in the others.",
    ),
    "frictionless": dict(
        label="Frictionless (slides on face)",
        faces=True, params={},
        help="The faces cannot move through their own surface but can slide along it. "
             "Also used for planes of symmetry.",
    ),
    "compression_only": dict(
        label="Bearing on rigid surface (can lift off)",
        faces=True, params={},
        help="The faces rest on a rigid surface. They can push on it but can lift off it, "
             "like a base plate sitting on concrete. Does not stop sliding: add another "
             "support (for example bolts) to hold the part sideways.",
    ),
    "bolt": dict(
        label="Bolt (snug, in a hole)",
        faces=True,
        params=dict(bolt_dia=1.0, grip=3.8, stiffness=0.0, washer_od=2.5,
                    head_end="+", shear=True),
        help="Pick the inside face of a bolt hole. The bolt head or nut bears on a washer "
             "ring around the hole at one end and acts as a spring of stiffness "
             "A·E/grip (or the stiffness you enter). It only pulls, never pushes. "
             "With 'bolt takes shear' ticked, the hole wall is held sideways, "
             "as if the bolt fills the hole.",
    ),
    "elastic": dict(
        label="Elastic support (soil / pad)",
        faces=True, params=dict(k=1000.0, direction="normal", compression_only=False),
        help="Spreads springs over the faces: stiffness per unit area (force per length³), "
             "like a modulus of subgrade reaction.",
    ),
}

LOAD_TYPES = {
    "force": dict(
        label="Force",
        faces=True, params=dict(fx=0.0, fy=0.0, fz=-1000.0),
        help="A total force spread evenly over the area of the selected faces.",
    ),
    "pressure": dict(
        label="Pressure",
        faces=True, params=dict(p=100.0),
        help="Pressure acting square to the faces. Positive pushes into the part.",
    ),
    "bearing": dict(
        label="Pin / bearing load in a hole",
        faces=True, params=dict(fx=0.0, fy=0.0, fz=1000.0, ring_od=0.0),
        help="A pin or shackle pulling on the inside of a hole. The part of the force "
             "square to the hole is spread over the half of the hole facing the pull, "
             "heaviest in the middle (cosine distribution). The part along the hole "
             "(sideways pull) goes on as pressure from the shackle ear on a ring around "
             "the hole if a ring diameter is given, or as shear on the hole wall if not.",
    ),
    "gravity": dict(
        label="Self weight",
        faces=False, params=dict(direction="-z", factor=1.0),
        help="The part's own weight, from the material density.",
    ),
}

ANALYSIS_TYPES = {
    "linear": "Linear elastic",
    "plastic": "Elastic-plastic load-up to collapse",
}

MESH_QUALITY = {  # fraction of the model's overall diagonal
    "coarse": ("Coarse", 1 / 18),
    "medium": ("Medium", 1 / 35),
    "fine": ("Fine", 1 / 60),
    "very_fine": ("Very fine", 1 / 100),
}


@dataclass
class Item:
    """A support, a load or a mesh refinement."""
    kind: str
    name: str
    faces: list = field(default_factory=list)
    params: dict = field(default_factory=dict)
    enabled: bool = True

    def to_dict(self):
        return asdict(self)

    @staticmethod
    def from_dict(d):
        return Item(kind=d["kind"], name=d["name"], faces=list(d.get("faces", [])),
                    params=dict(d.get("params", {})), enabled=d.get("enabled", True))


@dataclass
class MeshSettings:
    quality: str = "medium"
    size: float = 0.0           # 0 = use the quality setting
    curvature: int = 16         # elements around a full circle (holes, fillets)
    refinements: list = field(default_factory=list)   # Items with kind "refine", params size

    def to_dict(self):
        d = asdict(self)
        d["refinements"] = [r.to_dict() for r in self.refinements]
        return d

    @staticmethod
    def from_dict(d):
        m = MeshSettings(quality=d.get("quality", "medium"), size=d.get("size", 0.0),
                         curvature=d.get("curvature", 16))
        m.refinements = [Item.from_dict(r) for r in d.get("refinements", [])]
        return m


@dataclass
class AnalysisSettings:
    type: str = "linear"
    # elastic-plastic
    max_factor: float = 6.0     # stop the load-up at this multiple of the loads
    first_step: float = 0.5
    min_step: float = 0.02
    hardening: float = 0.001    # tangent slope after yield, as a fraction of E
    required_factor: float = 0.0  # e.g. 5.0 for a 5:1 rigging check; 0 = no check
    monitor_auto: bool = True   # watch the point that moves most ...
    monitor: list = field(default_factory=lambda: [0.0, 0.0, 0.0])  # ... or the node nearest here

    def to_dict(self):
        return asdict(self)

    @staticmethod
    def from_dict(d):
        a = AnalysisSettings()
        for k, v in d.items():
            if hasattr(a, k):
                setattr(a, k, v)
        return a


@dataclass
class Study:
    title: str = "Untitled study"
    units: str = "in"
    step_name: str = ""          # original file name of the geometry
    step_bytes: bytes = b""      # the STEP file itself
    material: Material = field(default_factory=lambda: MATERIALS[1])
    mesh: MeshSettings = field(default_factory=MeshSettings)
    supports: list = field(default_factory=list)
    loads: list = field(default_factory=list)
    analysis: AnalysisSettings = field(default_factory=AnalysisSettings)
    notes: str = ""
    # not saved in json: results object (see results.py)
    results: object = None
    _step_tmp: str = ""

    # ------------------------------------------------------------------ files
    def step_path(self):
        """A path on disk to the geometry (written to a temp folder if needed)."""
        if not self.step_bytes:
            return ""
        if self._step_tmp and os.path.exists(self._step_tmp):
            return self._step_tmp
        ext = os.path.splitext(self.step_name)[1].lower() or ".step"
        fd, path = tempfile.mkstemp(suffix=ext, prefix="feaapp_geom_")
        with os.fdopen(fd, "wb") as f:
            f.write(self.step_bytes)
        self._step_tmp = path
        return path

    def set_geometry(self, path):
        with open(path, "rb") as f:
            self.step_bytes = f.read()
        self.step_name = os.path.basename(path)
        self._step_tmp = ""

    def to_json(self):
        return dict(
            version=STUDY_VERSION, title=self.title, units=self.units,
            step_name=self.step_name, material=self.material.to_dict(),
            mesh=self.mesh.to_dict(),
            supports=[s.to_dict() for s in self.supports],
            loads=[l.to_dict() for l in self.loads],
            analysis=self.analysis.to_dict(), notes=self.notes,
        )

    @staticmethod
    def from_json(d):
        s = Study()
        s.title = d.get("title", s.title)
        s.units = d.get("units", "in")
        s.step_name = d.get("step_name", "")
        s.material = Material.from_dict(d["material"]) if "material" in d else s.material
        s.mesh = MeshSettings.from_dict(d.get("mesh", {}))
        s.supports = [Item.from_dict(x) for x in d.get("supports", [])]
        s.loads = [Item.from_dict(x) for x in d.get("loads", [])]
        s.analysis = AnalysisSettings.from_dict(d.get("analysis", {}))
        s.notes = d.get("notes", "")
        return s

    def save(self, path):
        tmp = path + ".tmp"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("study.json", json.dumps(self.to_json(), indent=1))
            if self.step_bytes:
                z.writestr("geometry/" + (self.step_name or "model.step"), self.step_bytes)
            if self.results is not None:
                buf = io.BytesIO()
                self.results.save(buf)
                z.writestr("results.npz", buf.getvalue())
        os.replace(tmp, path)

    @staticmethod
    def load(path):
        from .results import Results
        with zipfile.ZipFile(path) as z:
            s = Study.from_json(json.loads(z.read("study.json")))
            for n in z.namelist():
                if n.startswith("geometry/") and not n.endswith("/"):
                    s.step_bytes = z.read(n)
                    s.step_name = os.path.basename(n)
            if "results.npz" in z.namelist():
                try:
                    s.results = Results.load(io.BytesIO(z.read("results.npz")))
                except Exception:   # results from an older version: just re-solve
                    s.results = None
        return s


def new_item(kind, existing_names, category):
    table = SUPPORT_TYPES if category == "support" else LOAD_TYPES
    base = table[kind]["label"].split(" (")[0].split(" /")[0]
    n = 1
    while f"{base} {n}" in existing_names:
        n += 1
    return Item(kind=kind, name=f"{base} {n}", params=dict(table[kind]["params"]))
