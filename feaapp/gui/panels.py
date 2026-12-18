"""Property panels shown under the model tree for the selected item."""
import numpy as np
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QDoubleValidator
from PySide6.QtWidgets import (QWidget, QFormLayout, QLineEdit, QLabel, QComboBox, QCheckBox,
                               QPushButton, QVBoxLayout, QHBoxLayout, QGroupBox, QSpinBox,
                               QTextEdit, QSlider, QTableWidget, QTableWidgetItem,
                               QHeaderView, QSizePolicy, QAbstractItemView)

from ..study import SUPPORT_TYPES, LOAD_TYPES, ANALYSIS_TYPES, MESH_QUALITY
from ..units import UNIT_SYSTEMS, MATERIALS, Material, PSI_PER_MPA, LBF_IN3_PER_KN_M3
from ..results import FIELDS


class NumberEdit(QLineEdit):
    """A text box for numbers. Accepts 6750, 6,750, 6e6 and so on."""
    changed = Signal(float)

    def __init__(self, value=0.0, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignRight)
        self._v = float(value)
        self.setValue(value)
        self.editingFinished.connect(self._commit)

    def setValue(self, v):
        self._v = float(v)
        self.setText(f"{self._v:,.6g}" if abs(self._v) < 1e6 else f"{self._v:.6g}")

    def value(self):
        return self._v

    def _commit(self):
        txt = self.text().replace(",", "").strip()
        try:
            v = float(txt) if txt else 0.0
        except ValueError:
            self.setValue(self._v)
            return
        if v != self._v:
            self._v = v
            self.setValue(v)
            self.changed.emit(v)
        else:
            self.setValue(v)


def help_label(text):
    lab = QLabel(text)
    lab.setWordWrap(True)
    lab.setStyleSheet("color:#4b5563; font-size:11px;")
    return lab


def title_label(text):
    lab = QLabel(text)
    lab.setStyleSheet("font-weight:600; font-size:14px; margin-bottom:4px;")
    return lab


class Panel(QWidget):
    def __init__(self, mw, title):
        super().__init__()
        self.mw = mw
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(8, 8, 8, 8)
        self.v.addWidget(title_label(title))
        self.form = QFormLayout()
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.v.addLayout(self.form)

    def finish(self):
        self.v.addStretch(1)

    def num(self, label, value, on_change, unit=""):
        w = NumberEdit(value)
        w.changed.connect(on_change)
        if unit:
            row = QHBoxLayout()
            row.addWidget(w, 1)
            u = QLabel(unit)
            u.setMinimumWidth(40)
            row.addWidget(u)
            self.form.addRow(label, row)
        else:
            self.form.addRow(label, w)
        return w


# ---------------------------------------------------------------------------
class EmptyPanel(Panel):
    def __init__(self, mw):
        super().__init__(mw, "Getting started")
        self.v.addWidget(help_label(
            "1. Open a STEP file (File > Open STEP, or the toolbar).\n\n"
            "2. Pick a material.\n\n"
            "3. Add supports and loads with the + buttons. Select one in the tree, then click "
            "faces in the 3D view to apply it to them. Ctrl+click is not needed: each click "
            "adds or removes a face.\n\n"
            "4. Press Solve. The mesh is made for you.\n\n"
            "5. Look at the results, then make a PDF report.\n\n"
            "Mouse: left-drag to rotate, right-drag or wheel to zoom, middle-drag (or "
            "Shift+left-drag) to pan."))
        self.finish()


class GeometryPanel(Panel):
    def __init__(self, mw):
        super().__init__(mw, "Geometry")
        s, g = mw.study, mw.geom
        us = UNIT_SYSTEMS[s.units]
        self.form.addRow("File:", QLabel(s.step_name or "(none)"))
        if g is not None:
            self.form.addRow("Units in file:", QLabel(g.file_units))
            dims = g.bbox[3:] - g.bbox[:3]
            L = us["length"]
            self.form.addRow("Size (X × Y × Z):", QLabel(f"{dims[0]:.4g} × {dims[1]:.4g} × {dims[2]:.4g} {L}"))
            self.form.addRow("Bodies:", QLabel(str(g.n_bodies)))
            self.form.addRow("Faces:", QLabel(str(sum(not f.internal for f in g.faces.values()))))
            self.form.addRow("Volume:", QLabel(f"{g.volume:.5g} {L}³"))
            w = g.volume * s.material.gamma(s.units)
            self.form.addRow("Weight:", QLabel(f"{w:,.4g} {us['force']}"))
        self.units = QComboBox()
        for k, d in UNIT_SYSTEMS.items():
            self.units.addItem(d["label"], k)
        self.units.setCurrentIndex(list(UNIT_SYSTEMS).index(s.units))
        self.units.currentIndexChanged.connect(lambda i: mw.set_units(self.units.itemData(i)))
        self.form.addRow("Model units:", self.units)
        self.v.addWidget(help_label(
            "The file is converted to the model units when it is read, whatever units it "
            "was drawn in. Changing units does not convert numbers you have already typed "
            "into loads and supports."))
        if g is not None and g.n_bodies > 1:
            self.v.addWidget(help_label(
                f"This file has {g.n_bodies} bodies. Where they touch they are joined, as "
                "if fully welded."))
        b = QPushButton("Replace geometry (re-import STEP)...")
        b.clicked.connect(mw.open_step)
        self.v.addWidget(b)
        self.finish()


class MaterialPanel(Panel):
    def __init__(self, mw):
        super().__init__(mw, "Material")
        s = mw.study
        self.combo = QComboBox()
        names = [m.name for m in MATERIALS]
        for n in names:
            self.combo.addItem(n)
        if s.material.name not in names:
            self.combo.addItem(s.material.name)
        self.combo.setCurrentText(s.material.name)
        self.combo.currentTextChanged.connect(self._pick)
        self.form.addRow("Material:", self.combo)
        us = UNIT_SYSTEMS[s.units]
        st = us["stress"]
        m = s.material
        self.E = self.num("Young's modulus E:", m.E(s.units), self._edit, st)
        self.nu = self.num("Poisson's ratio:", m.nu, self._edit)
        self.Fy = self.num("Yield stress Fy:", m.Fy(s.units), self._edit, st)
        self.Fu = self.num("Tensile strength Fu:", m.Fu(s.units), self._edit, st)
        self.g = self.num("Weight density:", m.gamma(s.units), self._edit,
                          "lbf/in³" if s.units == "in" else "N/mm³")
        self.v.addWidget(help_label(
            "Pick from the list, or type your own values (the name changes to 'Custom'). "
            "Fy is used to show where the part yields and, in an elastic-plastic analysis, "
            "where it starts to flow. Fu is listed in the report for reference."))
        self.finish()

    def _pick(self, name):
        for m in MATERIALS:
            if m.name == name:
                self.mw.study.material = Material(**m.to_dict())
                self.mw.model_changed(results_too=True)
                self.mw.show_panel_for_current()
                return

    def _edit(self, _=None):
        s = self.mw.study
        f = PSI_PER_MPA if s.units == "in" else 1.0
        gf = LBF_IN3_PER_KN_M3 if s.units == "in" else 1e-6
        s.material = Material("Custom", self.E.value() / f, self.nu.value(), self.Fy.value() / f,
                              self.Fu.value() / f, self.g.value() / gf)
        self.combo.blockSignals(True)
        if self.combo.findText("Custom") < 0:
            self.combo.addItem("Custom")
        self.combo.setCurrentText("Custom")
        self.combo.blockSignals(False)
        self.mw.model_changed(results_too=True)


class MeshPanel(Panel):
    def __init__(self, mw):
        super().__init__(mw, "Mesh")
        s = mw.study
        ms = s.mesh
        L = UNIT_SYSTEMS[s.units]["length"]
        self.q = QComboBox()
        for k, (lab, _) in MESH_QUALITY.items():
            self.q.addItem(lab, k)
        self.q.setCurrentIndex(list(MESH_QUALITY).index(ms.quality))
        self.q.currentIndexChanged.connect(self._quality)
        self.form.addRow("Mesh density:", self.q)
        from ..geometry import element_size
        auto = element_size(type(ms)(quality=ms.quality), mw.geom.diag) if mw.geom else 0
        self.size = self.num("Element size:", ms.size, self._size, L)
        self.size.setPlaceholderText(f"auto ({auto:.3g})")
        if not ms.size:
            self.size.setText("")
        self.form.addRow("", help_label(f"Leave blank to use the density setting "
                                        f"(about {auto:.3g} {L})."))
        self.curv = QSpinBox()
        self.curv.setRange(6, 60)
        self.curv.setValue(ms.curvature)
        self.curv.valueChanged.connect(self._curv)
        self.form.addRow("Elements around holes:", self.curv)
        if mw.mesh is not None:
            m = mw.mesh
            self.form.addRow("Current mesh:", QLabel(f"{m.n_elements:,} elements, {m.n_nodes:,} nodes"))
            self.form.addRow("", QLabel(f"{m.n_dof:,} unknowns, size {m.size:.3g} {L}"))
        else:
            self.form.addRow("Current mesh:", QLabel("not made yet"))
        b = QPushButton("Make mesh now")
        b.clicked.connect(mw.generate_mesh)
        self.v.addWidget(b)
        cb = QCheckBox("Show mesh in the 3D view")
        cb.setChecked(mw.show_mesh)
        cb.toggled.connect(mw.set_show_mesh)
        self.v.addWidget(cb)
        b2 = QPushButton("+ Add local refinement")
        b2.clicked.connect(lambda: mw.add_item("refine", "refine"))
        self.v.addWidget(b2)
        self.v.addWidget(help_label(
            "Elements are 10-node (curved, quadratic) tetrahedra. Aim for at least two "
            "elements through the thickness of plates where you care about the stress, and "
            "use local refinement on the faces around holes and corners of interest. "
            "Check important answers by refining and solving again: if the peak stress "
            "barely changes, the mesh is fine enough."))
        self.finish()

    def _quality(self, i):
        self.mw.study.mesh.quality = self.q.itemData(i)
        self.mw.model_changed(mesh_too=True)
        self.mw.show_panel_for_current()

    def _size(self, v):
        self.mw.study.mesh.size = max(v, 0.0)
        self.mw.model_changed(mesh_too=True)

    def _curv(self, v):
        self.mw.study.mesh.curvature = int(v)
        self.mw.model_changed(mesh_too=True)


class AnalysisPanel(Panel):
    def __init__(self, mw):
        super().__init__(mw, "Analysis settings")
        a = mw.study.analysis
        self.t = QComboBox()
        for k, lab in ANALYSIS_TYPES.items():
            self.t.addItem(lab, k)
        self.t.setCurrentIndex(list(ANALYSIS_TYPES).index(a.type))
        self.t.currentIndexChanged.connect(self._type)
        self.form.addRow("Type:", self.t)
        if a.type == "linear":
            self.v.addWidget(help_label(
                "Linear elastic: stresses and deflections at the loads you entered. Stresses "
                "above yield are not redistributed, so peaks at holes and corners can read "
                "higher than reality. Supports that can lift off (bearing surfaces, bolts) "
                "are still handled correctly."))
        else:
            self.num("Go up to load factor:", a.max_factor, lambda v: self._set("max_factor", v))
            self.num("First step:", a.first_step, lambda v: self._set("first_step", v))
            self.num("Smallest step:", a.min_step, lambda v: self._set("min_step", v))
            self.num("Hardening (fraction of E):", a.hardening, lambda v: self._set("hardening", v))
            self.num("Required factor (0 = none):", a.required_factor,
                     lambda v: self._set("required_factor", v))
            cb = QCheckBox("Watch the point that moves most")
            cb.setChecked(a.monitor_auto)
            cb.toggled.connect(lambda v: (self._set("monitor_auto", v), self.mw.show_panel_for_current()))
            self.form.addRow("Collapse monitor:", cb)
            if not a.monitor_auto:
                L = UNIT_SYSTEMS[mw.study.units]["length"]
                for i, c in enumerate("XYZ"):
                    self.num(f"  Monitor point {c}:", a.monitor[i],
                             lambda v, i=i: self._set_mon(i, v), L)
            self.v.addWidget(help_label(
                "All loads are multiplied by a load factor that is raised step by step. The "
                "steel yields (von Mises, elastic-perfectly-plastic with a tiny hardening "
                "slope to help the solver) and the load redistributes until the part can't "
                "carry any more. The collapse load factor is taken by the twice-elastic-slope "
                "method on the deflection of the point that moves most. Results at load "
                "factor 1.0 (your loads) are always saved. The monitor point is the one whose "
                "deflection is plotted; untick the box to choose it yourself (the nearest node "
                "is used, deflection measured in the direction it first moves).\n\n"
                "Enter the required factor to get a pass/fail, e.g. 5 for a 5:1 rigging check.\n\n"
                "MESH MATTERS HERE: collapse loads come out too high on coarse meshes, by about "
                "10% with only 2 elements through a plate's thickness, and a few percent with 4 "
                "or more. Refine where the part yields (the plastic strain plot shows where) and "
                "solve again: if the collapse factor barely drops, the mesh is fine enough."))
        self.finish()

    def _type(self, i):
        self.mw.study.analysis.type = self.t.itemData(i)
        self.mw.model_changed(results_too=True)
        self.mw.show_panel_for_current()

    def _set(self, k, v):
        setattr(self.mw.study.analysis, k, v)
        self.mw.model_changed(results_too=True)

    def _set_mon(self, i, v):
        self.mw.study.analysis.monitor[i] = v
        self.mw.model_changed(results_too=True)


# ---------------------------------------------------------------------------
class ItemPanel(Panel):
    """Support, load or mesh refinement."""

    def __init__(self, mw, category, item):
        table = SUPPORT_TYPES if category == "support" else LOAD_TYPES if category == "load" else None
        title = table[item.kind]["label"] if table else "Local mesh refinement"
        super().__init__(mw, title)
        self.category, self.item = category, item
        us = UNIT_SYSTEMS[mw.study.units]
        self.us = us
        name = QLineEdit(item.name)
        name.editingFinished.connect(lambda: self._rename(name.text()))
        self.form.addRow("Name:", name)
        en = QCheckBox("Active (untick to leave it out of the analysis)")
        en.setChecked(item.enabled)
        en.toggled.connect(self._enable)
        self.form.addRow("", en)
        needs_faces = table[item.kind]["faces"] if table else True
        if needs_faces:
            box = QGroupBox("Faces")
            bl = QVBoxLayout(box)
            self.face_lab = QLabel()
            self.face_lab.setWordWrap(True)
            bl.addWidget(self.face_lab)
            bl.addWidget(help_label("Click faces in the 3D view to add them; click again to "
                                    "remove. Hidden faces: rotate the view first."))
            clr = QPushButton("Clear faces")
            clr.clicked.connect(self._clear)
            bl.addWidget(clr)
            self.v.addWidget(box)
            self.update_faces()
        p = item.params
        L, Fu, St = us["length"], us["force"], us["stress"]
        k = item.kind
        self.pform = QFormLayout()
        self.v.addLayout(self.pform)
        if k == "fixed_dirs":
            row = QHBoxLayout()
            for c in "xyz":
                cb = QCheckBox(c.upper())
                cb.setChecked(bool(p.get(c)))
                cb.toggled.connect(lambda v, c=c: self._set(c, v))
                row.addWidget(cb)
            self.pform.addRow("Hold in:", row)
        elif k == "bolt":
            self._pnum("Bolt diameter:", "bolt_dia", L)
            self._pnum("Grip length:", "grip", L)
            self.kauto = QLabel()
            self._pnum("Stiffness (0 = auto):", "stiffness", us["stiffness"])
            self.pform.addRow("", self.kauto)
            self._pnum("Washer / head OD:", "washer_od", L)
            ax = self._hole_axis()
            he = QComboBox()
            he.addItem(f"+{ax} end of the hole", "+")
            he.addItem(f"-{ax} end of the hole", "-")
            he.setCurrentIndex(0 if p.get("head_end", "+") == "+" else 1)
            he.currentIndexChanged.connect(lambda i: self._set("head_end", he.itemData(i)))
            self.pform.addRow("Head / nut bears on:", he)
            cb = QCheckBox("Bolt takes shear (holds the hole wall sideways)")
            cb.setChecked(bool(p.get("shear", True)))
            cb.toggled.connect(lambda v: self._set("shear", v))
            self.pform.addRow("", cb)
            self._update_k()
        elif k == "elastic":
            self._pnum("Stiffness per area:", "k", us["foundation"])
            d = QComboBox()
            for v, lab in (("normal", "Square to the face"), ("x", "X"), ("y", "Y"), ("z", "Z")):
                d.addItem(lab, v)
            d.setCurrentIndex(["normal", "x", "y", "z"].index(p.get("direction", "normal")))
            d.currentIndexChanged.connect(lambda i: self._set("direction", d.itemData(i)))
            self.pform.addRow("Direction:", d)
            cb = QCheckBox("Compression only (can lift off)")
            cb.setChecked(bool(p.get("compression_only")))
            cb.toggled.connect(lambda v: self._set("compression_only", v))
            self.pform.addRow("", cb)
        elif k in ("force", "bearing"):
            lab = "Total force" if k == "force" else "Force on each hole"
            self.pform.addRow(QLabel(f"<b>{lab}</b> (global X, Y, Z components)"))
            self._pnum("X:", "fx", Fu)
            self._pnum("Y:", "fy", Fu)
            self._pnum("Z:", "fz", Fu)
            self.mag = QLabel()
            self.pform.addRow("Resultant:", self.mag)
            self._update_mag()
            if k == "bearing":
                self._pnum("Shackle ear ring OD:", "ring_od", L)
                self.pform.addRow("", help_label("0 = put the force along the hole on the hole "
                                                 "wall as shear instead."))
        elif k == "pressure":
            self._pnum("Pressure:", "p", St)
        elif k == "gravity":
            d = QComboBox()
            for v in ("-z", "+z", "-y", "+y", "-x", "+x"):
                d.addItem(v.upper(), v)
            d.setCurrentIndex(["-z", "+z", "-y", "+y", "-x", "+x"].index(p.get("direction", "-z")))
            d.currentIndexChanged.connect(lambda i: self._set("direction", d.itemData(i)))
            self.pform.addRow("Gravity acts toward:", d)
            self._pnum("Multiplier:", "factor", "")
            w = (mw.geom.volume * mw.study.material.gamma(mw.study.units)) if mw.geom else 0
            self.pform.addRow("Part weight:", QLabel(f"{w:,.4g} {Fu}"))
        elif k == "refine":
            self._pnum("Element size here:", "size", L)
        if table:
            self.v.addWidget(help_label(table[item.kind]["help"]))
        else:
            self.v.addWidget(help_label("Makes the mesh finer on and near the selected faces."))
        b = QPushButton("Delete")
        b.clicked.connect(lambda: mw.delete_item(category, item))
        self.v.addWidget(b)
        self.finish()

    # helpers
    def _pnum(self, label, key, unit):
        w = NumberEdit(self.item.params.get(key, 0.0))
        w.changed.connect(lambda v, key=key: self._set(key, v))
        row = QHBoxLayout()
        row.addWidget(w, 1)
        u = QLabel(unit)
        u.setMinimumWidth(48)
        row.addWidget(u)
        self.pform.addRow(label, row)
        return w

    def _hole_axis(self):
        g = self.mw.geom
        if g is not None:
            for f in self.item.faces:
                fi = g.faces.get(f)
                if fi is not None and fi.cylinder is not None:
                    return fi.cylinder.axis_label.replace("axis", "axis")
        return "Z"

    def _set(self, k, v):
        self.item.params[k] = v
        if k in ("fx", "fy", "fz") and hasattr(self, "mag"):
            self._update_mag()
        if self.item.kind == "bolt":
            self._update_k()
        self.mw.model_changed(mesh_too=self.category == "refine")

    def _update_mag(self):
        p = self.item.params
        v = np.array([p.get("fx", 0), p.get("fy", 0), p.get("fz", 0)], float)
        n = np.linalg.norm(v)
        txt = f"{n:,.4g} {self.us['force']}"
        h = np.hypot(v[0], v[1])
        if n > 0:
            txt += f", {np.degrees(np.arctan2(v[2], h)):.1f}° from the XY plane"
        self.mag.setText(txt)

    def _update_k(self):
        p = self.item.params
        if p.get("stiffness"):
            self.kauto.setText("using the stiffness entered")
        else:
            d, L = p.get("bolt_dia", 0), p.get("grip", 0)
            E = self.mw.study.material.E(self.mw.study.units)
            k = np.pi * d * d / 4 * E / L if d and L else 0
            self.kauto.setText(f"auto: A·E/grip = {k:,.4g} {self.us['stiffness']}")

    def _rename(self, t):
        if t.strip() and t != self.item.name:
            self.item.name = t.strip()
            self.mw.model_changed()

    def _enable(self, v):
        self.item.enabled = v
        self.mw.model_changed(mesh_too=self.category == "refine")

    def _clear(self):
        self.item.faces.clear()
        self.update_faces()
        self.mw.model_changed(mesh_too=self.category == "refine")

    def update_faces(self):
        f = self.item.faces
        if not f:
            self.face_lab.setText("<span style='color:#b91c1c'>No faces selected yet.</span>")
        else:
            g = self.mw.geom
            area = sum(g.faces[t].area for t in f if t in g.faces) if g else 0
            L = self.us["length"]
            self.face_lab.setText(f"{len(f)} face{'s' if len(f) > 1 else ''}: "
                                  f"{', '.join(map(str, f))}<br>total area {area:.4g} {L}²")


# ---------------------------------------------------------------------------
class ResultsPanel(Panel):
    redraw = Signal()

    def __init__(self, mw):
        super().__init__(mw, "Results")
        res = mw.study.results
        self.res = res
        us = UNIT_SYSTEMS[res.units]
        self.us = us
        vs = mw.view_state
        if mw.results_stale:
            w = QLabel("The model has changed since it was solved. Press Solve to update.")
            w.setWordWrap(True)
            w.setStyleSheet("color:#b45309; font-weight:600;")
            self.v.addWidget(w)
        self.field = QComboBox()
        for k in res.available_fields():
            self.field.addItem(FIELDS[k][0], k)
        self.field.setCurrentIndex(max(res.available_fields().index(vs["field"]), 0)
                                   if vs["field"] in res.available_fields() else 0)
        self.field.currentIndexChanged.connect(self._field)
        self.form.addRow("Show:", self.field)
        if len(res.steps) > 1:
            self.step = QSlider(Qt.Horizontal)
            self.step.setRange(0, len(res.steps) - 1)
            self.step.setValue(vs["step"])
            self.step.valueChanged.connect(self._step)
            self.step_lab = QLabel()
            self.form.addRow("Load factor:", self.step)
            self.form.addRow("", self.step_lab)
            row = QHBoxLayout()
            for txt, which in (("At 1.0 (service)", "service"), ("Last", "last")):
                b = QPushButton(txt)
                b.clicked.connect(lambda _, w=which: self.step.setValue(res.step_index(w)))
                row.addWidget(b)
            self.form.addRow("", row)
        self.scale = QComboBox()
        self.scale.setEditable(True)
        for t in ("Auto", "True scale (1x)", "Undeformed", "10", "50", "100", "500", "1000"):
            self.scale.addItem(t)
        self.scale.setCurrentText(vs["scale_text"])
        self.scale.currentTextChanged.connect(self._scale)
        self.form.addRow("Deflection scale:", self.scale)
        self.cmax = QComboBox()
        self.cmax.addItem("Automatic", "auto")
        self.cmax.addItem("0 to yield (grey-red above Fy)", "yield")
        self.cmax.setCurrentIndex(0 if vs["clim"] == "auto" else 1)
        self.cmax.currentIndexChanged.connect(self._clim)
        self.form.addRow("Colour range:", self.cmax)
        cb = QCheckBox("Show element edges")
        cb.setChecked(vs["edges"])
        cb.toggled.connect(lambda v: self._vs("edges", v))
        self.form.addRow("", cb)
        cb2 = QCheckBox("Show undeformed outline")
        cb2.setChecked(vs["outline"])
        cb2.toggled.connect(lambda v: self._vs("outline", v))
        self.form.addRow("", cb2)
        self.summary = QTextEdit()
        self.summary.setReadOnly(True)
        self.summary.setMinimumHeight(260)
        self.v.addWidget(self.summary, 1)
        row = QHBoxLayout()
        if res.analysis == "plastic":
            b = QPushButton("Load-deflection chart")
            b.clicked.connect(mw.show_curve)
            row.addWidget(b)
        b = QPushButton("Save picture...")
        b.clicked.connect(mw.save_picture)
        row.addWidget(b)
        b2 = QPushButton("PDF report...")
        b2.clicked.connect(mw.make_report)
        row.addWidget(b2)
        self.v.addLayout(row)
        self.v.addWidget(help_label("Click on the part to read the value at a point."))
        self.update_step_label()
        self.update_summary()

    def _vs(self, k, v):
        self.mw.view_state[k] = v
        self.mw.draw_results()

    def _field(self, i):
        self._vs("field", self.field.itemData(i))

    def _step(self, i):
        self.mw.view_state["step"] = i
        self.update_step_label()
        self.update_summary()
        self.mw.draw_results()

    def _scale(self, t):
        self._vs("scale_text", t)

    def _clim(self, i):
        self._vs("clim", self.cmax.itemData(i))

    def update_step_label(self):
        if hasattr(self, "step_lab"):
            s = self.res.steps[self.mw.view_state["step"]]
            self.step_lab.setText(f"{s.lam:.3f} × the loads")

    def update_summary(self):
        from .report_text import results_html
        self.summary.setHtml(results_html(self.mw.study, self.res, self.mw.view_state["step"]))
