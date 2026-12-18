"""Results of a solved study, and the quantities derived from them."""
import io
import json
from dataclasses import dataclass, field

import numpy as np

from .fem import von_mises, principal, tresca

FIELDS = {
    # key: (label, kind)  kind: stress | disp | strain
    "vm": ("von Mises stress", "stress"),
    "s1": ("Max principal stress", "stress"),
    "s3": ("Min principal stress", "stress"),
    "tresca": ("Stress intensity (Tresca)", "stress"),
    "sxx": ("Stress XX", "stress"),
    "syy": ("Stress YY", "stress"),
    "szz": ("Stress ZZ", "stress"),
    "umag": ("Total displacement", "disp"),
    "ux": ("Displacement X", "disp"),
    "uy": ("Displacement Y", "disp"),
    "uz": ("Displacement Z", "disp"),
    "peeq": ("Plastic strain", "strain"),
}


@dataclass
class Step:
    lam: float
    u: np.ndarray          # (nn,3)
    sig: np.ndarray        # (nn,6) averaged nodal stress
    peeq: np.ndarray       # (nn,) equivalent plastic strain (zeros if elastic)
    vm_max_qp: float       # largest von Mises at any Gauss point (not averaged)
    reactions: list        # per support: [Fx,Fy,Fz] acting on the part
    bolts: list            # per bolt: tension
    monitor: float = 0.0   # displacement of the monitor point along its direction


@dataclass
class Results:
    analysis: str
    units: str
    nodes: np.ndarray
    tets: np.ndarray
    tris: np.ndarray
    tri_face: np.ndarray
    steps: list
    Fy: float
    E: float
    support_names: list
    bolts: list                 # (support index, label, centre)
    load_table: list
    info: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    # ---------------------------------------------------------------- access
    def step_index(self, which="service"):
        if which == "service":
            for i, s in enumerate(self.steps):
                if abs(s.lam - 1.0) < 1e-9:
                    return i
            return 0
        if which == "last":
            return len(self.steps) - 1
        return int(which)

    def field(self, key, step=None):
        s = self.steps[self.step_index("service") if step is None else step]
        if key == "vm":
            return von_mises(s.sig)
        if key == "s1":
            return principal(s.sig)[:, 0]
        if key == "s3":
            return principal(s.sig)[:, 2]
        if key == "tresca":
            return tresca(s.sig)
        if key in ("sxx", "syy", "szz"):
            return s.sig[:, "xyz".index(key[1])]
        if key == "umag":
            return np.linalg.norm(s.u, axis=1)
        if key in ("ux", "uy", "uz"):
            return s.u[:, "xyz".index(key[1])]
        if key == "peeq":
            return s.peeq
        raise KeyError(key)

    def available_fields(self):
        keys = list(FIELDS)
        if self.analysis != "plastic":
            keys.remove("peeq")
        return keys

    def summary(self, step=None):
        i = self.step_index("service") if step is None else step
        s = self.steps[i]
        vm = von_mises(s.sig)
        j = int(np.argmax(vm))
        um = np.linalg.norm(s.u, axis=1)
        k = int(np.argmax(um))
        return dict(lam=s.lam, vm_max=float(vm[j]), vm_at=self.nodes[j].tolist(),
                    vm_max_qp=s.vm_max_qp, u_max=float(um[k]), u_at=self.nodes[k].tolist(),
                    peeq_max=float(s.peeq.max()) if s.peeq is not None else 0.0,
                    yield_ratio=float(vm[j] / self.Fy) if self.Fy else None)

    # ------------------------------------------------------------------ I/O
    def save(self, f):
        arr = dict(nodes=self.nodes, tets=self.tets, tris=self.tris, tri_face=self.tri_face)
        meta = dict(analysis=self.analysis, units=self.units, Fy=self.Fy, E=self.E,
                    support_names=self.support_names, bolts=self.bolts,
                    load_table=self.load_table, info=self.info, warnings=self.warnings,
                    steps=[dict(lam=s.lam, vm_max_qp=s.vm_max_qp, reactions=s.reactions,
                                bolts=s.bolts, monitor=s.monitor) for s in self.steps])
        for i, s in enumerate(self.steps):
            arr[f"u{i}"] = s.u.astype(np.float32)
            arr[f"sig{i}"] = s.sig.astype(np.float32)
            if s.peeq is not None and np.any(s.peeq):
                arr[f"peeq{i}"] = s.peeq.astype(np.float32)
        arr["meta"] = np.frombuffer(json.dumps(meta).encode(), dtype=np.uint8)
        np.savez_compressed(f, **arr)

    @staticmethod
    def load(f):
        z = np.load(f)
        meta = json.loads(bytes(z["meta"]).decode())
        steps = []
        nn = len(z["nodes"])
        for i, sm in enumerate(meta["steps"]):
            peeq = z[f"peeq{i}"].astype(float) if f"peeq{i}" in z else np.zeros(nn)
            steps.append(Step(lam=sm["lam"], u=z[f"u{i}"].astype(float), sig=z[f"sig{i}"].astype(float),
                              peeq=peeq, vm_max_qp=sm["vm_max_qp"], reactions=sm["reactions"],
                              bolts=sm["bolts"], monitor=sm.get("monitor", 0.0)))
        return Results(analysis=meta["analysis"], units=meta["units"], nodes=z["nodes"],
                       tets=z["tets"], tris=z["tris"], tri_face=z["tri_face"], steps=steps,
                       Fy=meta["Fy"], E=meta["E"], support_names=meta["support_names"],
                       bolts=meta["bolts"], load_table=meta["load_table"], info=meta["info"],
                       warnings=meta.get("warnings", []))
