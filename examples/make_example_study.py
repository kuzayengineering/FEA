"""Build the example study that ships with the app (File > Open example).

    python examples/make_example_study.py
"""
import os
import sys

import numpy as np

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(here))
sys.path.insert(0, os.path.join(os.path.dirname(here), "tests"))

from helpers import face_at, round_faces            # noqa: E402
from feaapp.study import Study, Item                 # noqa: E402
from feaapp.units import material_by_name            # noqa: E402
from feaapp.geometry import load_geometry            # noqa: E402
import make_lifting_tee as tee                       # noqa: E402

step = os.path.join(here, "lifting_tee.step")
if not os.path.exists(step):
    tee.write(step)
g = load_geometry(step, "in")

s = Study(units="in", title="Lifting tee - two-point pick, 60 deg sling")
s.set_geometry(step)
s.material = material_by_name("ASTM A572 Gr 50 steel")
s.notes = ("Lifting tee bolted to a cofferdam wall, picked at holes 1 and 9 with the sling at 60 deg "
           "from horizontal toward the grating side: 6,750 lb up and 3,897 lb sideways at each hole. "
           "Flange bears on a rigid seat and can lift off; seven 1\" bolts, snug, 6,000 kip/in each.")

seat = face_at(g, (22.5, 0, 0), (0, 0, -1))
bolt_holes = []
for x, y in tee.BOLTS:
    bolt_holes += round_faces(g, (x, y, 0), tee.BH / 2)
s.supports = [
    Item("compression_only", "Seat (flange on wall)", [seat]),
    Item("bolt", "Bolts B1-B7", bolt_holes,
         dict(bolt_dia=1.0, grip=3.8, stiffness=6.0e6, washer_od=2.5, head_end="+", shear=True)),
]
FV = 6750.0
FH = FV / np.tan(np.radians(60))
pins = round_faces(g, (2, 0, tee.HZ), tee.D / 2) + round_faces(g, (42, 0, tee.HZ), tee.D / 2)
s.loads = [Item("bearing", "Shackles at holes 1 and 9", pins,
                dict(fx=0.0, fy=round(FH, 1), fz=FV, ring_od=2.5))]
s.mesh.quality = "medium"
s.mesh.refinements = [Item("refine", "Around the loaded holes", pins, dict(size=0.2))]
s.analysis.required_factor = 5.0
out = os.path.join(here, "Lifting tee - two-point pick 60 deg.feastudy")
s.save(out)
print(out, "bolt holes:", len(bolt_holes), "pin faces:", pins, "seat:", seat)
