"""Write the lifting tee from the legacy study as a STEP file (in inches).

    python examples/make_lifting_tee.py            -> examples/lifting_tee.step
    python examples/make_lifting_tee.py 0 18 out.step   (just the x = 0-18" end)
"""
import os
import sys

L, BF, H, T, TW, RF, D = 45.0, 7.125, 6.125, 0.625, 0.625, 0.6875, 1.375
HZ = H - 2 - D / 2                       # shackle hole centre height
HOLES = [2, 6, 10, 13, 23.5, 28, 32.5, 36.5, 42]
BOLTS = [(x, 2.5) for x in (2.5, 19, 31)] + [(x, -1.75) for x in (2.5, 11, 27, 36)]
BH = 1.0625                               # bolt hole diameter


def build(occ, x0=0.0, x1=L, scale=25.4):
    """Build the tee (dimensions in inches, model drawn in mm so the STEP file says mm)."""
    import gmsh
    s = scale
    f = occ.addBox(x0 * s, -BF / 2 * s, 0, (x1 - x0) * s, BF * s, T * s)
    w = occ.addBox(x0 * s, -TW / 2 * s, T * s, (x1 - x0) * s, TW * s, (H - T) * s)
    v, _ = occ.fuse([(3, f)], [(3, w)])
    occ.synchronize()
    edges = []
    for _, c in gmsh.model.getEntities(1):
        b = gmsh.model.getBoundingBox(1, c)
        if (abs(b[3] - b[0] - (x1 - x0) * s) < 1e-4 and abs(b[2] - T * s) < 1e-4
                and abs(b[5] - T * s) < 1e-4 and abs(abs(b[1]) - TW / 2 * s) < 1e-4):
            edges.append(c)
    v = occ.fillet([v[0][1]], edges, [RF * s])
    occ.synchronize()
    tools = [(3, occ.addCylinder(x * s, -1 * s, HZ * s, 0, 2 * s, 0, D / 2 * s))
             for x in HOLES if x0 + D / 2 < x < x1 - D / 2]
    tools += [(3, occ.addCylinder(x * s, y * s, -1 * s, 0, 0, 3 * s, BH / 2 * s))
              for x, y in BOLTS if x0 + 1 < x < x1 - 1]
    occ.cut(v, tools)
    occ.synchronize()


def write(path, x0=0.0, x1=L):
    import gmsh
    gmsh.initialize(interruptible=False)
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.option.setString("Geometry.OCCTargetUnit", "MM")
    build(gmsh.model.occ, x0, x1)
    gmsh.write(path)
    gmsh.finalize()
    return path


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    if len(sys.argv) == 4:
        write(sys.argv[3], float(sys.argv[1]), float(sys.argv[2]))
    else:
        print(write(os.path.join(here, "lifting_tee.step")))
