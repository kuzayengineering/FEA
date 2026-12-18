"""Shared helpers for the tests: make simple STEP parts and find faces on them."""
import os
import tempfile

import numpy as np


def make_step(builder, name="part.step", folder=None):
    """builder(occ) creates the solid; returns the path of a STEP file (in millimetres
    of 'model units' - the tests read it back with the same units)."""
    import gmsh
    from feaapp.geometry import _gmsh_lock
    folder = folder or tempfile.mkdtemp(prefix="feaapp_test_")
    path = os.path.join(folder, name)
    with _gmsh_lock:
        gmsh.initialize(interruptible=False)
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setString("Geometry.OCCTargetUnit", "MM")   # write true millimetres
        builder(gmsh.model.occ)
        gmsh.model.occ.synchronize()
        gmsh.write(path)
        gmsh.finalize()
    return path


def face_at(geom, point, normal=None, tol=1e-3):
    """The face whose centroid is nearest the point (optionally facing a direction)."""
    best, bd = None, 1e300
    for f in geom.faces.values():
        if normal is not None and (f.normal is None or np.dot(f.normal, normal) < 0.99):
            continue
        d = np.linalg.norm(f.centroid - np.asarray(point, float))
        if d < bd:
            best, bd = f.tag, d
    return best


def round_faces(geom, center, radius, tol=0.02):
    """All round faces with this radius whose axis passes near the point."""
    out = []
    c = np.asarray(center, float)
    for f in geom.faces.values():
        cy = f.cylinder
        if cy is None or abs(cy.radius - radius) > tol * radius:
            continue
        d = c - cy.center
        off = np.linalg.norm(d - np.dot(d, cy.axis) * cy.axis)
        if off < tol * radius + 1e-6:
            out.append(f.tag)
    return out
