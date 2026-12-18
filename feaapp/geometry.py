"""Reading STEP geometry and meshing it with Gmsh.

Faces are identified by Gmsh's surface numbers. Reading the same file with the
same settings always gives the same numbers, so supports and loads saved
against face numbers still line up when a study is reopened.
"""
import re
import threading
from dataclasses import dataclass, field

import numpy as np

_gmsh_lock = threading.Lock()


class GeometryError(Exception):
    pass


# ---------------------------------------------------------------------------
# Gmsh session helpers
# ---------------------------------------------------------------------------
class _Gmsh:
    """Context manager: one clean Gmsh session at a time."""

    def __enter__(self):
        _gmsh_lock.acquire()
        import gmsh
        self.gmsh = gmsh
        gmsh.initialize(interruptible=False)
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("General.Verbosity", 2)
        return gmsh

    def __exit__(self, *exc):
        try:
            self.gmsh.finalize()
        finally:
            _gmsh_lock.release()


def _import_shapes(gmsh, path, units):
    from .units import UNIT_SYSTEMS
    gmsh.option.setString("Geometry.OCCTargetUnit", UNIT_SYSTEMS[units]["occ_unit"])
    # heal small gaps/slivers that CAD exports often contain
    gmsh.option.setNumber("Geometry.OCCFixDegenerated", 1)
    gmsh.option.setNumber("Geometry.OCCFixSmallEdges", 1)
    gmsh.option.setNumber("Geometry.OCCFixSmallFaces", 1)
    gmsh.option.setNumber("Geometry.OCCSewFaces", 1)
    gmsh.option.setNumber("Geometry.OCCMakeSolids", 1)
    try:
        gmsh.model.occ.importShapes(path)
    except Exception as e:
        raise GeometryError(f"Could not read the file:\n{e}")
    gmsh.model.occ.synchronize()
    vols = gmsh.model.getEntities(3)
    if not vols:
        raise GeometryError(
            "The file has no solid bodies, only surfaces. Export solids from your CAD "
            "program (in most programs: make sure the body is closed / 'watertight').")
    if len(vols) > 1:
        # Glue touching bodies together so they act as one welded part.
        gmsh.model.occ.fragment(vols[:1], vols[1:])
        gmsh.model.occ.removeAllDuplicates()
        gmsh.model.occ.synchronize()
    return gmsh.model.getEntities(3)


def step_file_units(path):
    """Read the length unit written in a STEP file (for information only)."""
    try:
        with open(path, "r", errors="ignore") as f:
            txt = f.read(400000)
    except OSError:
        return "unknown"
    t = txt.upper()
    m = re.search(r"CONVERSION_BASED_UNIT\s*\(\s*'([A-Z]+)'", t)
    if m and "LENGTH" in t[m.start():m.start() + 400]:
        return {"INCH": "inches", "FOOT": "feet"}.get(m.group(1), m.group(1).lower())
    m = re.search(r"LENGTH_UNIT\s*\(\s*\)\s*NAMED_UNIT\s*\(\s*\*\s*\)\s*SI_UNIT\s*\(\s*([.A-Z$]+)\s*,\s*\.METRE\.", t)
    if m:
        return {".MILLI.": "millimetres", ".CENTI.": "centimetres", "$": "metres"}.get(m.group(1), m.group(1))
    if re.search(r"SI_UNIT\s*\(\s*\.MILLI\.\s*,\s*\.METRE\.", t):
        return "millimetres"
    return "unknown"


# ---------------------------------------------------------------------------
# Fitting a cylinder to a hole
# ---------------------------------------------------------------------------
@dataclass
class Cylinder:
    axis: np.ndarray        # unit vector, sign set so its largest component is positive
    center: np.ndarray      # a point on the axis
    radius: float
    s_min: float            # extent along the axis, measured from center
    s_max: float
    error: float            # rms misfit / radius

    @property
    def axis_label(self):
        k = int(np.argmax(np.abs(self.axis)))
        return "XYZ"[k] if abs(self.axis[k]) > 0.999 else "axis"


def fit_cylinder(points, normals, extent_points=None):
    """Best-fit cylinder to points on a surface and the surface normals there.

    extent_points (optional) sets how far the cylinder runs along its axis."""
    n = normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-30)
    w, v = np.linalg.eigh(n.T @ n)
    a = v[:, 0]
    if w[0] > 0.05 * max(w[1], 1e-30):    # normals don't all lie in one plane
        return None
    a = a * np.sign(a[np.argmax(np.abs(a))])
    # circle fit in the plane square to the axis
    e1 = np.cross(a, [1, 0, 0] if abs(a[0]) < 0.9 else [0, 1, 0])
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(a, e1)
    x, y = points @ e1, points @ e2
    A = np.c_[2 * x, 2 * y, np.ones_like(x)]
    sol, *_ = np.linalg.lstsq(A, x * x + y * y, rcond=None)
    cx, cy, c = sol
    r = np.sqrt(max(c + cx * cx + cy * cy, 0))
    if r <= 0:
        return None
    s = points @ a
    c3 = cx * e1 + cy * e2 + np.mean(s) * a
    rho = np.hypot(x - cx, y - cy)
    err = np.sqrt(np.mean((rho - r) ** 2)) / r
    sp = ((points if extent_points is None else extent_points) - c3) @ a
    return Cylinder(a, c3, float(r), float(sp.min()), float(sp.max()), float(err))


# ---------------------------------------------------------------------------
# Geometry for display and face picking
# ---------------------------------------------------------------------------
@dataclass
class FaceInfo:
    tag: int
    type: str
    area: float
    centroid: np.ndarray
    normal: np.ndarray = None       # for flat faces
    cylinder: Cylinder = None       # for round faces
    internal: bool = False          # shared by two bodies (not on the outside)

    def describe(self, length="in"):
        a = f"area {self.area:.4g} {length}²"
        if self.cylinder is not None and self.cylinder.error < 0.02:
            c = self.cylinder
            return (f"Face {self.tag}: round, dia {2 * c.radius:.4g} {length}, "
                    f"length {c.s_max - c.s_min:.4g} {length}, axis along {c.axis_label}, {a}")
        if self.normal is not None:
            n = self.normal
            k = int(np.argmax(np.abs(n)))
            d = (("+" if n[k] > 0 else "-") + "XYZ"[k]) if abs(n[k]) > 0.999 else \
                f"({n[0]:.2f}, {n[1]:.2f}, {n[2]:.2f})"
            return f"Face {self.tag}: flat, facing {d}, {a}"
        return f"Face {self.tag}: {self.type.lower()}, {a}"


@dataclass
class Geometry:
    path: str
    units: str
    file_units: str
    n_bodies: int
    volume: float
    bbox: np.ndarray                      # xmin,ymin,zmin,xmax,ymax,zmax
    faces: dict = field(default_factory=dict)   # tag -> FaceInfo
    # display triangulation
    points: np.ndarray = None
    tris: np.ndarray = None
    tri_face: np.ndarray = None
    edge_lines: list = field(default_factory=list)  # list of (n,3) polylines

    @property
    def diag(self):
        return float(np.linalg.norm(self.bbox[3:] - self.bbox[:3]))


def load_geometry(path, units="in"):
    with _Gmsh() as gmsh:
        vols = _import_shapes(gmsh, path, units)
        occ = gmsh.model.occ
        bbox = np.array(gmsh.model.getBoundingBox(-1, -1))
        volume = sum(occ.getMass(3, t) for _, t in vols)
        diag = np.linalg.norm(bbox[3:] - bbox[:3])

        # faces shared by two bodies are internal
        count = {}
        for _, v in vols:
            _, surfs = gmsh.model.getAdjacencies(3, v)
            for s in surfs:
                count[s] = count.get(s, 0) + 1

        faces = {}
        for _, tag in gmsh.model.getEntities(2):
            typ = gmsh.model.getType(2, tag)
            area = occ.getMass(2, tag)
            cen = np.array(occ.getCenterOfMass(2, tag))
            fi = FaceInfo(tag, typ, area, cen, internal=count.get(tag, 0) > 1)
            try:
                (u0, v0), (u1, v1) = np.array(gmsh.model.getParametrizationBounds(2, tag)).T
                uu, vv = np.meshgrid(np.linspace(u0, u1, 9), np.linspace(v0, v1, 9))
                par = np.c_[uu.ravel(), vv.ravel()].ravel()
                nrm = np.array(gmsh.model.getNormal(tag, par)).reshape(-1, 3)
                pts = np.array(gmsh.model.getValue(2, tag, par)).reshape(-1, 3)
                if typ == "Plane" or np.allclose(nrm, nrm[0], atol=1e-6):
                    fi.normal = nrm[0] / np.linalg.norm(nrm[0])
                elif typ in ("Cylinder", "Cone", "BSpline surface", "Surface of Revolution",
                             "Trimmed surface", "Bezier surface", "Unknown"):
                    cyl = fit_cylinder(pts, nrm)
                    if cyl is not None and cyl.error < 0.02:
                        fi.cylinder = cyl
            except Exception:
                pass
            faces[tag] = fi

        # coarse surface triangulation for the 3D view
        gmsh.option.setNumber("Mesh.MeshSizeMax", diag / 45)
        gmsh.option.setNumber("Mesh.MeshSizeMin", diag / 2000)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 28)
        gmsh.option.setNumber("Mesh.Algorithm", 6)
        try:
            gmsh.model.mesh.generate(2)
        except Exception as e:
            raise GeometryError(f"Could not triangulate the surfaces for display:\n{e}")
        ntags, xyz, _ = gmsh.model.mesh.getNodes()
        idx = np.zeros(int(ntags.max()) + 1, int)
        idx[ntags.astype(int)] = np.arange(len(ntags))
        P = xyz.reshape(-1, 3)
        tris, tface = [], []
        for _, tag in gmsh.model.getEntities(2):
            if faces[tag].internal:
                continue
            et, _, en = gmsh.model.mesh.getElements(2, tag)
            for t, e in zip(et, en):
                if t == 2:
                    tt = idx[np.asarray(e, int).reshape(-1, 3)]
                    tris.append(tt)
                    tface.append(np.full(len(tt), tag))
        lines = []
        for _, tag in gmsh.model.getEntities(1):
            et, _, en = gmsh.model.mesh.getElements(1, tag)
            for t, e in zip(et, en):
                if t == 1:
                    seg = idx[np.asarray(e, int).reshape(-1, 2)]
                    lines.append(seg)

        # A flat face's normal follows the CAD surface's own orientation, which can point
        # into the part: flip it if a point just off the face, on that side, is inside.
        eps = 1e-4 * diag
        for tt, tag in zip(tris, [tf[0] for tf in tface]):
            fi = faces[tag]
            if fi.normal is None or not len(tt):
                continue
            k = int(np.argmax(np.linalg.norm(np.cross(P[tt[:, 1]] - P[tt[:, 0]],
                                                      P[tt[:, 2]] - P[tt[:, 0]]), axis=1)))
            p = P[tt[k]].mean(0) + eps * fi.normal
            try:
                inside = any(gmsh.model.isInside(3, v, p.tolist()) for _, v in vols)
            except Exception:
                inside = False
            if inside:
                fi.normal = -fi.normal

    if not tris:
        raise GeometryError("No outside faces found in the file.")
    # The parametric limits of a round face can run past its trimmed edges: take the
    # length and centre of each hole from the triangulated face instead.
    tris_all, tface_all = np.vstack(tris), np.concatenate(tface)
    for tag, fi in faces.items():
        c = fi.cylinder
        sel = tface_all == tag
        if c is None or not sel.any():
            continue
        s = (P[np.unique(tris_all[sel])] - c.center) @ c.axis
        mid = 0.5 * (s.min() + s.max())
        c.center = c.center + mid * c.axis
        c.s_min, c.s_max = float(s.min() - mid), float(s.max() - mid)
    return Geometry(path=path, units=units, file_units=step_file_units(path),
                    n_bodies=len(vols), volume=volume, bbox=bbox, faces=faces,
                    points=P, tris=np.vstack(tris), tri_face=np.concatenate(tface),
                    edge_lines=np.vstack(lines) if lines else np.zeros((0, 2), int))


# ---------------------------------------------------------------------------
# Finite element mesh
# ---------------------------------------------------------------------------
# Gmsh 10-node tet:   corners 0-3, then edges 01, 12, 20, 30, 32, 31
# VTK quadratic tet:  corners 0-3, then edges 01, 12, 20, 03, 13, 23
GMSH_TO_VTK_TET10 = np.array([0, 1, 2, 3, 4, 5, 6, 7, 9, 8])


@dataclass
class FEMesh:
    nodes: np.ndarray          # (nn,3)
    tets: np.ndarray           # (ne,10)  gmsh order
    tris: np.ndarray           # (nt,6)   outside surface, normals pointing out
    tri_face: np.ndarray       # (nt,)    CAD face number of each surface triangle
    size: float                # nominal element size used
    n_straightened: int = 0    # curved elements that had to be made straight

    @property
    def n_nodes(self):
        return len(self.nodes)

    @property
    def n_elements(self):
        return len(self.tets)

    @property
    def n_dof(self):
        return 3 * len(self.nodes)


def element_size(settings, diag):
    from .study import MESH_QUALITY
    if settings.size and settings.size > 0:
        return float(settings.size)
    return diag * MESH_QUALITY.get(settings.quality, MESH_QUALITY["medium"])[1]


def build_mesh(path, units, settings, log=print):
    """Mesh the solid with 10-node (quadratic) tetrahedra."""
    with _Gmsh() as gmsh:
        vols = _import_shapes(gmsh, path, units)
        bbox = np.array(gmsh.model.getBoundingBox(-1, -1))
        diag = float(np.linalg.norm(bbox[3:] - bbox[:3]))
        h = element_size(settings, diag)
        log(f"Meshing: element size {h:.4g}, {settings.curvature} elements around holes and fillets")
        gmsh.option.setNumber("Mesh.MeshSizeMax", h)
        gmsh.option.setNumber("Mesh.MeshSizeMin", h / 50)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", int(settings.curvature))
        gmsh.option.setNumber("Mesh.MeshSizeExtendFromBoundary", 1)
        gmsh.option.setNumber("Mesh.Algorithm", 6)
        gmsh.option.setNumber("Mesh.Algorithm3D", 10)
        gmsh.option.setNumber("General.NumThreads", 0)
        gmsh.option.setNumber("Mesh.ElementOrder", 1)

        valid_faces = {t for _, t in gmsh.model.getEntities(2)}
        fields = []
        fl = gmsh.model.mesh.field
        for r in settings.refinements:
            if not r.enabled:
                continue
            fs = [f for f in r.faces if f in valid_faces]
            size = float(r.params.get("size", h / 3))
            if not fs or size <= 0:
                continue
            d = fl.add("Distance")
            fl.setNumbers(d, "SurfacesList", fs)
            fl.setNumber(d, "Sampling", 30)
            t = fl.add("Threshold")
            fl.setNumber(t, "InField", d)
            fl.setNumber(t, "SizeMin", size)
            fl.setNumber(t, "SizeMax", h)
            fl.setNumber(t, "DistMin", size * 1.5)
            fl.setNumber(t, "DistMax", size * 1.5 + 4 * (h - size))
            fields.append(t)
        if fields:
            m = fl.add("Min")
            fl.setNumbers(m, "FieldsList", fields)
            fl.setAsBackgroundMesh(m)

        try:
            gmsh.model.mesh.generate(3)
        except Exception as e:
            log(f"  first mesh attempt failed ({e}); trying the slower, more robust mesher")
            gmsh.model.mesh.clear()
            gmsh.option.setNumber("Mesh.Algorithm3D", 1)
            gmsh.model.mesh.generate(3)
        gmsh.model.mesh.setOrder(2)

        ntags, xyz, _ = gmsh.model.mesh.getNodes()
        P = np.zeros((int(ntags.max()) + 1, 3))
        P[ntags.astype(int)] = xyz.reshape(-1, 3)
        tets = []
        for _, v in vols:
            et, _, en = gmsh.model.mesh.getElements(3, v)
            for t, e in zip(et, en):
                if t == 11:
                    tets.append(np.asarray(e, int).reshape(-1, 10))
        if not tets:
            raise GeometryError("Meshing produced no solid elements.")
        tets = np.vstack(tets)
        tris, tface = [], []
        for _, s in gmsh.model.getEntities(2):
            et, _, en = gmsh.model.mesh.getElements(2, s)
            for t, e in zip(et, en):
                if t == 9:
                    tt = np.asarray(e, int).reshape(-1, 6)
                    tris.append(tt)
                    tface.append(np.full(len(tt), s))
        tris = np.vstack(tris)
        tface = np.concatenate(tface)

    used = np.unique(tets)
    mp = -np.ones(len(P), int)
    mp[used] = np.arange(len(used))
    P = P[used]
    tets = mp[tets]
    tris = mp[tris]
    keep = (tris >= 0).all(1)
    tris, tface = tris[keep], tface[keep]
    tris, tface = _outside_and_orient(P, tets, tris, tface)
    nfix = _straighten_bad_elements(P, tets)
    if nfix:
        log(f"  {nfix} curved elements were made straight-sided to keep them valid")
    mesh = FEMesh(P, tets, tris, tface, h, nfix)
    log(f"Mesh: {mesh.n_elements:,} elements, {mesh.n_nodes:,} nodes, {mesh.n_dof:,} unknowns")
    return mesh


def _outside_and_orient(P, tets, tris, tface):
    """Keep only outside surface triangles and make their normals point outwards."""
    nn = len(P)
    faces_local = np.array([[0, 1, 2], [0, 1, 3], [0, 2, 3], [1, 2, 3]])
    tf = np.sort(tets[:, faces_local], axis=2).reshape(-1, 3).astype(np.int64)
    keys = (tf[:, 0] * nn + tf[:, 1]) * nn + tf[:, 2]
    owner = np.repeat(np.arange(len(tets)), 4)
    order = np.argsort(keys)
    keys, owner = keys[order], owner[order]
    ts = np.sort(tris[:, :3], axis=1).astype(np.int64)
    tk = (ts[:, 0] * nn + ts[:, 1]) * nn + ts[:, 2]
    lo = np.searchsorted(keys, tk, "left")
    hi = np.searchsorted(keys, tk, "right")
    outside = (hi - lo) == 1
    tris, tface, lo = tris[outside], tface[outside], lo[outside]
    tet = owner[lo]
    c_tet = P[tets[tet, :4]].mean(1)
    X = P[tris[:, :3]]
    n = np.cross(X[:, 1] - X[:, 0], X[:, 2] - X[:, 0])
    flip = np.einsum("ij,ij->i", n, X.mean(1) - c_tet) < 0
    tris = tris.copy()
    tris[flip] = tris[flip][:, [0, 2, 1, 5, 4, 3]]
    return tris, tface


def _straighten_bad_elements(P, tets):
    from .fem import tet10_detj
    total = 0
    for _ in range(3):
        bad = np.where(tet10_detj(P, tets, check_corners=True).min(1) <= 0)[0]
        if len(bad) == 0:
            break
        edges = np.array([[0, 1], [1, 2], [2, 0], [3, 0], [3, 2], [3, 1]])
        for k, (a, b) in enumerate(edges):
            P[tets[bad, 4 + k]] = 0.5 * (P[tets[bad, a]] + P[tets[bad, b]])
        total += len(bad)
    return total
