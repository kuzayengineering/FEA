"""Beam calculator window: classical beam theory and AISC 360-16 member checks, no mesh.

Everything recalculates as soon as an input changes.
"""
import html
import os
import re

from PySide6.QtCore import Qt, QTimer, QSettings, QUrl
from PySide6.QtGui import QAction, QIcon, QKeySequence, QDesktopServices
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
                               QGroupBox, QLineEdit, QComboBox, QTableWidget, QTableWidgetItem,
                               QPushButton, QToolButton, QMenu, QCheckBox, QLabel, QScrollArea,
                               QSplitter, QTextBrowser, QFileDialog, QMessageBox, QHeaderView,
                               QDialog, QDialogButtonBox, QTextEdit, QApplication)

from ..beam.model import (Beam, BeamSupport, BeamLoad, BEAM_UNITS, SUPPORT_KINDS, LOAD_KINDS,
                          LOAD_CASES, DEFAULT_COMBOS, BRACING, FILE_EXT, combo_label)
from ..beam.sections import (SHAPES, props, SectionError, OVERRIDE_KEYS, OVERRIDE_SHAPES,
                             apply_overrides)
from ..beam.solve import BeamError
from ..beam import summary as sm
from ..units import MATERIALS
from .panels import NumberEdit, help_label

STATUS_COLORS = {sm.OK: "#15803d", sm.WARN: "#b45309", sm.BAD: "#b91c1c"}
STATUS_WORDS = {sm.OK: "OK", sm.WARN: "Note", sm.BAD: "Exceeds"}

# load table columns
C_TYPE, C_CASE, C_V1, C_V2, C_X1, C_X2, C_NAME = range(7)


def _num(text):
    t = (text or "").replace(",", "").strip()
    return float(t) if t else 0.0


def parse_combos(text):
    """'1.4D; 1.2D + 1.6L' -> [[1.4, 0], [1.2, 1.6]]. Raises ValueError."""
    out = []
    for part in re.split(r"[;\n]", text):
        if not part.strip():
            continue
        f = {"D": 0.0, "L": 0.0}
        for term in part.split("+"):
            m = re.fullmatch(r"\s*([0-9]*\.?[0-9]*)\s*\*?\s*([DdLl])\s*", term)
            if not m:
                raise ValueError(f"'{term.strip()}' in the load combinations: write terms like "
                                 "1.2D or 1.6L, joined by + and separated by ;")
            f[m.group(2).upper()] += float(m.group(1)) if m.group(1) else 1.0
        out.append([f["D"], f["L"]])
    if not out:
        raise ValueError("Type at least one load combination, e.g. 1.2D + 1.6L")
    return out


def parse_points(text):
    vals = []
    for t in re.split(r"[,;\s]+", text.strip()):
        if t:
            vals.append(float(t))
    return vals


class BeamWindow(QMainWindow):
    def __init__(self, parent=None, path=None):
        super().__init__(parent)
        from .main_window import resource
        self.setWindowIcon(QIcon(resource("assets", "icon.png")))
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.settings = QSettings("Kuzay Engineering", "FEA")
        units = self.settings.value("beam/units", "US")
        self.beam = Beam.example(units if units in BEAM_UNITS else "US")
        self.path = None
        self.dirty = False
        self.ev = None
        self._filling = False
        self._view_choice = None
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(150)
        self._timer.timeout.connect(self.recalc)
        self._build()
        self.fill_form()
        self.resize(1450, 940)
        if path:
            self.open(path)
        else:
            self.recalc()
        self.update_title()

    @property
    def res(self):
        """The result shown in the diagrams (None if the inputs have an error)."""
        if self.ev is None:
            return None
        return self.ev.views.get(self.view_box.currentData() or self.ev.default)

    # ----------------------------------------------------------------- layout
    def _build(self):
        tb = self.addToolBar("Beam")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        fm = self.menuBar().addMenu("&File")

        def act(text, fn, key=None, bar=True):
            a = QAction(text, self)
            a.triggered.connect(fn)
            if key:
                a.setShortcut(QKeySequence(key))
            fm.addAction(a)
            if bar:
                tb.addAction(a)
            return a

        act("New beam", self.new, "Ctrl+N")
        act("Open...", self.open, "Ctrl+O")
        act("Save", self.save, "Ctrl+S")
        act("Save as...", self.save_as, "Ctrl+Shift+S", bar=False)
        fm.addSeparator()
        act("PDF report...", self.report, "Ctrl+P")
        act("Save diagrams picture...", self.save_picture, None, bar=False)
        fm.addSeparator()
        act("Close", self.close, "Ctrl+W", bar=False)
        hm = self.menuBar().addMenu("&Help")
        hm.addAction("How the beam calculator works", self.show_help)

        form = QWidget()
        lv = QVBoxLayout(form)
        lv.setContentsMargins(6, 6, 6, 6)

        # ---- beam
        g = QGroupBox("Beam")
        f = QFormLayout(g)
        self.title_edit = QLineEdit()
        self.title_edit.editingFinished.connect(self.changed)
        f.addRow("Title:", self.title_edit)
        self.units_box = QComboBox()
        for k, u in BEAM_UNITS.items():
            self.units_box.addItem(u["label"], k)
        self.units_box.currentIndexChanged.connect(self.units_changed)
        f.addRow("Units:", self.units_box)
        self.length_edit = NumberEdit()
        self.length_edit.changed.connect(self.changed)
        self.length_label = QLabel()
        row = QHBoxLayout()
        row.addWidget(self.length_edit)
        row.addWidget(self.length_label)
        f.addRow("Length:", row)
        lv.addWidget(g)

        # ---- supports
        g = QGroupBox("Supports")
        v = QVBoxLayout(g)
        self.sup_table = QTableWidget(0, 2)
        self.sup_table.verticalHeader().setVisible(False)
        self.sup_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.sup_table.itemChanged.connect(self.changed)
        self.sup_table.setMinimumHeight(100)
        v.addWidget(self.sup_table)
        row = QHBoxLayout()
        b = QPushButton("+ Support")
        b.clicked.connect(self.add_support)
        row.addWidget(b)
        b = QPushButton("Remove")
        b.clicked.connect(lambda: self.remove_row(self.sup_table))
        row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        v.addWidget(help_label("Positions are measured from the left end. Pin and roller act "
                               "the same here (vertical loads only). Fixed holds rotation too. "
                               "Supports are taken as braced points."))
        lv.addWidget(g)

        # ---- loads
        g = QGroupBox("Loads")
        v = QVBoxLayout(g)
        self.load_table = QTableWidget(0, 7)
        self.load_table.verticalHeader().setVisible(False)
        hh = self.load_table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Stretch)
        hh.setSectionResizeMode(C_TYPE, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(C_CASE, QHeaderView.ResizeToContents)
        self.load_table.itemChanged.connect(self.changed)
        self.load_table.setMinimumHeight(150)
        v.addWidget(self.load_table)
        row = QHBoxLayout()
        b = QToolButton()
        b.setText("+ Load")
        b.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(self)
        for k, label in LOAD_KINDS.items():
            m.addAction(label, lambda k=k: self.add_load(k))
        b.setMenu(m)
        row.addWidget(b)
        b = QPushButton("Remove")
        b.clicked.connect(lambda: self.remove_row(self.load_table))
        row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        v.addWidget(help_label("Loads are positive DOWNWARD (negative = uplift); moments "
                               "positive CLOCKWISE. Case: Dead or Live, for the load "
                               "combinations. Enter service (unfactored) loads."))
        self.sw_box = QCheckBox("Include the beam's own weight (as dead load)")
        self.sw_box.toggled.connect(self.changed)
        v.addWidget(self.sw_box)
        lv.addWidget(g)

        # ---- section and material
        g = QGroupBox("Section and material")
        v = QVBoxLayout(g)
        self.shape_box = QComboBox()
        for k, d in SHAPES.items():
            self.shape_box.addItem(d["label"], k)
        self.shape_box.currentIndexChanged.connect(self.shape_changed)
        v.addWidget(self.shape_box)
        self.dims_form = QFormLayout()
        v.addLayout(self.dims_form)
        self.dim_edits = {}
        self.welded_box = QCheckBox("Welded (built-up) I-shape")
        self.welded_box.toggled.connect(self.changed)
        v.addWidget(self.welded_box)
        self.props_label = QLabel()
        self.props_label.setWordWrap(True)
        self.props_label.setStyleSheet("color:#374151;")
        v.addWidget(self.props_label)
        self.manual_box = QCheckBox("Use AISC Manual properties (Table 1-1 etc.)")
        self.manual_box.toggled.connect(self.manual_toggled)
        v.addWidget(self.manual_box)
        self.manual_w = QWidget()
        self.manual_form = QFormLayout(self.manual_w)
        self.manual_form.setContentsMargins(16, 0, 0, 0)
        self.manual_edits = {}
        for k, label, p in OVERRIDE_KEYS:
            e = NumberEdit(0)
            e.changed.connect(self.changed)
            lab = QLabel()
            row = QHBoxLayout()
            row.addWidget(e)
            row.addWidget(lab)
            self.manual_form.addRow(label + ":", row)
            self.manual_edits[k] = (e, lab, p)
        v.addWidget(self.manual_w)
        self.shape_help = help_label("")
        v.addWidget(self.shape_help)
        f = QFormLayout()
        self.mat_box = QComboBox()
        for mtl in MATERIALS:
            self.mat_box.addItem(mtl.name)
        self.mat_box.currentIndexChanged.connect(self.changed)
        f.addRow("Material:", self.mat_box)
        v.addLayout(f)
        lv.addWidget(g)

        # ---- design check
        g = QGroupBox("Design check (AISC 360-16)")
        f = QFormLayout(g)
        self.method_box = QComboBox()
        self.method_box.addItem("LRFD (factored loads, φ)", "LRFD")
        self.method_box.addItem("ASD (service loads, Ω)", "ASD")
        self.method_box.currentIndexChanged.connect(self.method_changed)
        f.addRow("Method:", self.method_box)
        self.combo_edit = QLineEdit()
        self.combo_edit.editingFinished.connect(self.changed)
        self.combo_edit.setToolTip("Separate combinations with ;  for example  1.4D; 1.2D + 1.6L")
        f.addRow("Combinations:", self.combo_edit)
        self.brace_box = QComboBox()
        for k, label in BRACING.items():
            self.brace_box.addItem(label, k)
        self.brace_box.currentIndexChanged.connect(self.changed)
        f.addRow("Braced:", self.brace_box)
        self.brace_edit = QLineEdit()
        self.brace_edit.setPlaceholderText("e.g. 5, 10, 15")
        self.brace_edit.editingFinished.connect(self.changed)
        self.brace_label = QLabel("Brace points:")
        f.addRow(self.brace_label, self.brace_edit)
        self.bear_sup = NumberEdit(0)
        self.bear_sup.changed.connect(self.changed)
        self.bear_load = NumberEdit(0)
        self.bear_load.changed.connect(self.changed)
        self.bear_units = [QLabel(), QLabel()]
        for lab, e, u in (("Bearing at supports:", self.bear_sup, self.bear_units[0]),
                          ("Bearing under point loads:", self.bear_load, self.bear_units[1])):
            row = QHBoxLayout()
            row.addWidget(e)
            row.addWidget(u)
            f.addRow(lab, row)
        self.bear_rows = [f.rowCount() - 2, f.rowCount() - 1]
        self.limit_edit = NumberEdit(360)
        self.limit_edit.changed.connect(self.changed)
        self.limit_total_edit = NumberEdit(240)
        self.limit_total_edit.changed.connect(self.changed)
        row = QHBoxLayout()
        row.addWidget(QLabel("live L /"))
        row.addWidget(self.limit_edit)
        row.addWidget(QLabel("  total L /"))
        row.addWidget(self.limit_total_edit)
        f.addRow("Deflection:", row)
        self.design_form = f
        lv.addWidget(g)
        lv.addStretch()

        scroll = QScrollArea()
        scroll.setWidget(form)
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(500)

        # ---- right: diagrams and results
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure
        self.fig = Figure(figsize=(8, 8), dpi=100)
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.canvas.setMinimumHeight(420)
        top = QWidget()
        tv = QVBoxLayout(top)
        tv.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        row.addWidget(QLabel("Diagrams for:"))
        self.view_box = QComboBox()
        self.view_box.currentIndexChanged.connect(self.view_changed)
        row.addWidget(self.view_box, 1)
        tv.addLayout(row)
        tv.addWidget(self.canvas, 1)
        self.results = QTextBrowser()
        right = QSplitter(Qt.Vertical)
        right.addWidget(top)
        right.addWidget(self.results)
        right.setSizes([560, 380])
        split = QSplitter(Qt.Horizontal)
        split.addWidget(scroll)
        split.addWidget(right)
        split.setSizes([540, 910])
        self.setCentralWidget(split)

    # ------------------------------------------------------- form <-> beam
    def fill_form(self):
        self._filling = True
        b = self.beam
        us = BEAM_UNITS[b.units]
        self.title_edit.setText(b.title)
        self.units_box.setCurrentIndex(self.units_box.findData(b.units))
        self.length_edit.setValue(b.length)
        self.length_label.setText(us["length"])
        self.sw_box.setChecked(b.self_weight)
        self.mat_box.setCurrentIndex(max(self.mat_box.findText(b.material), 0))
        self.limit_edit.setValue(b.defl_limit)
        self.limit_total_edit.setValue(b.defl_limit_total)
        self.shape_box.setCurrentIndex(self.shape_box.findData(b.shape))
        self.welded_box.setChecked(b.welded)
        self.method_box.setCurrentIndex(self.method_box.findData(b.method))
        self.combo_edit.setText("; ".join(combo_label(c) for c in b.combos))
        self.brace_box.setCurrentIndex(max(self.brace_box.findData(b.bracing), 0))
        self.brace_edit.setText(", ".join(f"{x:g}" for x in b.brace_points))
        self.bear_sup.setValue(b.bearing_support)
        self.bear_load.setValue(b.bearing_load)
        for lab in self.bear_units:
            lab.setText(us["dim"])
        self.manual_box.setChecked(bool(b.overrides))
        unit = {1: us["dim"], 2: us["area"], 3: us["modulus"], 4: us["inertia"],
                6: us["dim"] + "⁶"}
        for k, (e, lab, p) in self.manual_edits.items():
            e.setValue(float(b.overrides.get(k, 0.0)))
            lab.setText(unit[p])
        self._fill_dims()
        self._fill_supports()
        self._fill_loads()
        self._update_visibility()
        self._filling = False

    def _update_visibility(self):
        shape = self.shape_box.currentData()
        self.welded_box.setVisible(shape == "ibeam")
        self.manual_box.setVisible(shape in OVERRIDE_SHAPES)
        self.manual_w.setVisible(shape in OVERRIDE_SHAPES and self.manual_box.isChecked())
        pts = self.brace_box.currentData() == "points"
        self.brace_edit.setVisible(pts)
        self.brace_label.setVisible(pts)
        web = shape in ("ibeam", "channel")
        for r in self.bear_rows:
            for role in (QFormLayout.LabelRole, QFormLayout.FieldRole):
                it = self.design_form.itemAt(r, role)
                if it is not None:
                    if it.widget():
                        it.widget().setVisible(web)
                    elif it.layout():
                        for i in range(it.layout().count()):
                            w = it.layout().itemAt(i).widget()
                            if w:
                                w.setVisible(web)
        notes = {
            "ibeam": "Plate sizes without fillets give I and S a little below the AISC "
                     "tables; tick 'Use AISC Manual properties' to type the tabulated values.",
            "channel": "Rolled channels have sloping flanges: type Iy, J and Cw from the AISC "
                       "Manual, or lateral-torsional buckling is unconservative.",
            "tube": "Use the design wall thickness (0.93 × nominal for ERW HSS). Corner radii "
                    "are ignored unless Manual values are typed.",
            "custom": "A custom section gets stresses and deflections, but no AISC member "
                      "check (that needs the plate dimensions).",
        }
        self.shape_help.setText(notes.get(shape, ""))
        self.shape_help.setVisible(shape in notes)

    def _fill_dims(self):
        b = self.beam
        us = BEAM_UNITS[b.units]
        while self.dims_form.rowCount():
            self.dims_form.removeRow(0)
        self.dim_edits = {}
        defaults = SHAPES[b.shape]["defaults"][b.units]
        for k, label in SHAPES[b.shape]["dims"]:
            e = NumberEdit(b.dims.get(k, defaults[k]))
            e.changed.connect(self.changed)
            unit = {"A": us["area"], "Av": us["area"], "I": us["inertia"],
                    "Z": us["modulus"]}.get(k, us["dim"]) if b.shape == "custom" else us["dim"]
            row = QHBoxLayout()
            row.addWidget(e)
            lab = QLabel(unit)
            lab.setMinimumWidth(34)
            row.addWidget(lab)
            self.dims_form.addRow(label + ":", row)
            self.dim_edits[k] = e

    def _combo(self, items, current):
        c = QComboBox()
        for k, label in items.items():
            c.addItem(label, k)
        c.setCurrentIndex(max(c.findData(current), 0))
        c.currentIndexChanged.connect(self.changed)
        return c

    def _fill_supports(self):
        t = self.sup_table
        us = BEAM_UNITS[self.beam.units]
        t.blockSignals(True)
        t.setHorizontalHeaderLabels(["Type", f"Position ({us['length']})"])
        t.setRowCount(len(self.beam.supports))
        for i, s in enumerate(self.beam.supports):
            t.setCellWidget(i, 0, self._combo(SUPPORT_KINDS, s.kind))
            t.setItem(i, 1, QTableWidgetItem(f"{s.x:g}"))
        t.blockSignals(False)

    def _fill_loads(self):
        t = self.load_table
        us = BEAM_UNITS[self.beam.units]
        t.blockSignals(True)
        t.setHorizontalHeaderLabels(["Type", "Case", "Value", "End value",
                                     f"At / from ({us['length']})", f"To ({us['length']})",
                                     "Name"])
        t.setRowCount(len(self.beam.loads))
        for i, ld in enumerate(self.beam.loads):
            t.setCellWidget(i, C_TYPE, self._combo(LOAD_KINDS, ld.kind))
            t.setCellWidget(i, C_CASE, self._combo(LOAD_CASES, ld.case))
            vals = {C_V1: f"{ld.value:g}", C_V2: f"{ld.value2:g}", C_X1: f"{ld.x:g}",
                    C_X2: f"{ld.x2:g}", C_NAME: ld.name}
            for j, val in vals.items():
                t.setItem(i, j, QTableWidgetItem(val))
            self._grey_unused(i, ld.kind)
        t.blockSignals(False)

    def _grey_unused(self, row, kind):
        t = self.load_table
        unused = {"point": (C_V2, C_X2), "moment": (C_V2, C_X2), "udl": (C_V2,),
                  "linear": ()}[kind]
        for j in (C_V2, C_X2):
            it = t.item(row, j)
            if it is None:
                continue
            if j in unused:
                it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                it.setForeground(Qt.gray)
                it.setText("-")
            else:
                it.setFlags(it.flags() | Qt.ItemIsEditable)
                it.setForeground(Qt.black)
                if it.text() == "-":
                    it.setText("0")

    def read_form(self):
        """Copy the form into self.beam. Returns an error message for bad input, or ''."""
        b = self.beam
        b.title = self.title_edit.text().strip() or "Beam"
        b.length = self.length_edit.value()
        b.self_weight = self.sw_box.isChecked()
        b.material = self.mat_box.currentText()
        b.defl_limit = self.limit_edit.value()
        b.defl_limit_total = self.limit_total_edit.value()
        b.shape = self.shape_box.currentData()
        b.dims = {k: e.value() for k, e in self.dim_edits.items()}
        b.welded = self.welded_box.isChecked()
        b.method = self.method_box.currentData()
        b.bracing = self.brace_box.currentData()
        b.bearing_support = self.bear_sup.value()
        b.bearing_load = self.bear_load.value()
        b.overrides = ({k: e.value() for k, (e, _, _) in self.manual_edits.items() if e.value()}
                       if self.manual_box.isChecked() else {})
        errors = []
        try:
            b.combos = parse_combos(self.combo_edit.text())
        except ValueError as e:
            errors.append(str(e))
        try:
            b.brace_points = parse_points(self.brace_edit.text())
        except ValueError:
            errors.append("Brace points: type positions separated by commas.")
        sups = []
        for i in range(self.sup_table.rowCount()):
            kind = self.sup_table.cellWidget(i, 0).currentData()
            try:
                x = _num(self.sup_table.item(i, 1).text() if self.sup_table.item(i, 1) else "")
            except ValueError:
                errors.append(f"Support {i + 1}: the position isn't a number.")
                x = 0.0
            sups.append(BeamSupport(kind, x))
        b.supports = sups
        loads = []
        t = self.load_table
        for i in range(t.rowCount()):
            kind = t.cellWidget(i, C_TYPE).currentData()
            case = t.cellWidget(i, C_CASE).currentData()
            t.blockSignals(True)
            self._grey_unused(i, kind)
            t.blockSignals(False)
            vals = []
            for j in (C_V1, C_V2, C_X1, C_X2):
                txt = t.item(i, j).text() if t.item(i, j) else ""
                try:
                    vals.append(0.0 if txt == "-" else _num(txt))
                except ValueError:
                    errors.append(f"Load {i + 1}: '{txt}' isn't a number.")
                    vals.append(0.0)
            name = t.item(i, C_NAME).text().strip() if t.item(i, C_NAME) else ""
            loads.append(BeamLoad(kind, vals[0], vals[1], vals[2], vals[3], name, case))
        b.loads = loads
        return " ".join(errors)

    # ------------------------------------------------------------- editing
    def changed(self, *args):
        if self._filling:
            return
        self.dirty = True
        self.update_title()
        self._update_visibility()
        self._timer.start()

    def units_changed(self):
        if self._filling:
            return
        new = self.units_box.currentData()
        self.read_form()
        self.beam = self.beam.converted(new)
        self.settings.setValue("beam/units", new)
        self.fill_form()
        self.changed()

    def shape_changed(self):
        if self._filling:
            return
        self.read_form()
        self.beam.shape = self.shape_box.currentData()
        self.beam.dims = dict(SHAPES[self.beam.shape]["defaults"][self.beam.units])
        self._filling = True
        self._fill_dims()
        self._filling = False
        self.changed()

    def method_changed(self):
        if self._filling:
            return
        m = self.method_box.currentData()
        self.combo_edit.setText("; ".join(combo_label(c) for c in DEFAULT_COMBOS[m]))
        self.changed()

    def manual_toggled(self, on):
        if self._filling:
            return
        if on and not any(e.value() for e, _, _ in self.manual_edits.values()):
            # start from the plate-dimension values so only what differs needs typing
            try:
                from ..beam.aisc import geometry
                g = geometry(self.shape_box.currentData(),
                             {k: e.value() for k, e in self.dim_edits.items()})
                start = dict(A=g.A, Ix=g.Ix, Sx=g.Sx, Zx=g.Zx, Iy=g.Iy, ry=g.ry, J=g.J,
                             Cw=g.Cw, rts=g.rts, ho=g.ho, kdes=g.k)
                for k, (e, _, _) in self.manual_edits.items():
                    e.setValue(round(start.get(k, 0.0), 4))
            except Exception:
                pass
        self.changed()

    def add_support(self):
        self.read_form()
        xs = [s.x for s in self.beam.supports]
        x = self.beam.length if 0.0 in xs else 0.0
        self.beam.supports.append(BeamSupport("roller" if xs else "pin", x))
        self._fill_supports()
        self.changed()

    def add_load(self, kind):
        self.read_form()
        L = self.beam.length
        ld = {"point": BeamLoad("point", 1.0, 0.0, L / 2, 0.0),
              "moment": BeamLoad("moment", 1.0, 0.0, L / 2, 0.0),
              "udl": BeamLoad("udl", 1.0, 0.0, 0.0, L),
              "linear": BeamLoad("linear", 0.0, 1.0, 0.0, L)}[kind]
        self.beam.loads.append(ld)
        self._fill_loads()
        self.changed()

    def remove_row(self, table):
        self.read_form()
        r = table.currentRow()
        if r < 0:
            r = table.rowCount() - 1
        if r < 0:
            return
        if table is self.sup_table:
            del self.beam.supports[r]
            self._fill_supports()
        else:
            del self.beam.loads[r]
            self._fill_loads()
        self.changed()

    def view_changed(self):
        if self._filling or self.ev is None:
            return
        self._view_choice = self.view_box.currentData()
        self._draw()

    # ------------------------------------------------------------ calculate
    def recalc(self):
        err = self.read_form()
        b = self.beam
        us = BEAM_UNITS[b.units]
        try:
            p = apply_overrides(props(b.shape, b.dims), b.shape, b.overrides)
            self.props_label.setText(
                f"A = {sm.n(p.A)} {us['area']},  Ix = {sm.n(p.I)} {us['inertia']},  "
                f"S = {sm.n(p.S_top)}" + (f" / {sm.n(p.S_bot)}" if abs(p.S_top - p.S_bot) >
                                          1e-9 * p.S_top else "") + f" {us['modulus']}"
                + (f",  Zx = {sm.n(p.Z)} {us['modulus']}" if p.Z else ""))
        except SectionError as e:
            self.props_label.setText(f"<span style='color:#b91c1c'>{html.escape(str(e))}</span>")
        self.ev = None
        if not err:
            try:
                self.ev = sm.evaluate(b)
            except BeamError as e:
                err = str(e)
            except Exception as e:          # never let a bad input crash the window
                err = f"Could not calculate: {e}"
        # combination list for the diagrams; keep the user's choice when it still exists
        self._filling = True
        self.view_box.clear()
        if self.ev is not None:
            for k in self.ev.views:
                self.view_box.addItem(k, k)
            want = self._view_choice if self._view_choice in self.ev.views else self.ev.default
            self.view_box.setCurrentIndex(max(self.view_box.findData(want), 0))
        self._filling = False
        self._draw()
        if err:
            self.results.setHtml(f"<p style='color:#b91c1c; font-size:13px'><b>"
                                 f"{html.escape(err)}</b></p>")
        else:
            self.results.setHtml(self.results_html())

    def _draw(self):
        from ..beam.figure import beam_figure
        try:
            beam_figure(self.beam, self.res, self.fig, self.view_box.currentText())
        except Exception:
            self.fig.clear()
        self.canvas.draw_idle()
        if self.ev is not None:
            self.results.setHtml(self.results_html())

    def results_html(self):
        b, ev = self.beam, self.ev
        d = ev.design
        text, st = sm.verdict(b, ev)
        e = html.escape
        out = [f"<p style='font-size:13px; color:{STATUS_COLORS[st]}'><b>{e(text)}</b></p>"]
        for w in ev.service.warnings:
            out.append(f"<p style='color:#b45309'><b>Note:</b> {e(w)}</p>")
        out.append("<table cellspacing=0 cellpadding=3 style='font-size:12px'>"
                   "<tr style='background:#e2e8f0'><th align=left>Check</th>"
                   "<th align=left>Demand</th><th align=left>Capacity</th>"
                   "<th align=right>Ratio</th><th></th><th align=left>AISC</th></tr>")
        for r in d.rows:
            out.append(
                f"<tr><td>{e(r.item)}<br><span style='color:#6b7280; font-size:10px'>"
                f"{e(r.detail)}</span></td><td>{e(r.demand)}</td><td>{e(r.capacity)}</td>"
                f"<td align=right><b>{r.ratio:.2f}</b></td>"
                f"<td style='color:{STATUS_COLORS[r.status]}'><b>{STATUS_WORDS[r.status]}</b>"
                f"</td><td>{e(r.ref)}</td></tr>")
        out.append("</table>")
        if d.applicable and d.classes:
            out.append("<p style='font-size:12px'><b>Section classes (Table B4.1b):</b> " +
                       "; ".join(f"{e(c[0])} = {c[1]:.3g} ({c[4]}, λp = {c[2]:.3g}, "
                                 f"λr = {c[3]:.3g})" for c in d.classes) + "</p>")
        for note in d.notes:
            out.append(f"<p style='color:#b45309; font-size:11px'><b>Note:</b> {e(note)}</p>")
        res = self.res
        if res is not None:
            out.append(f"<p style='font-size:12px; margin-top:10px'><b>Analysis results: "
                       f"{e(self.view_box.currentText())}</b></p>")
            out.append("<table cellspacing=0 cellpadding=2 style='font-size:12px'>")
            for label, value, status in sm.result_rows(b, res, checks=not d.applicable):
                badge = (f"<span style='color:{STATUS_COLORS[status]}'><b>"
                         f"{STATUS_WORDS[status]}</b></span>") if status else ""
                out.append(f"<tr><td style='padding-right:14px'>{e(label)}</td>"
                           f"<td>{e(value)}</td><td style='padding-left:10px'>{badge}</td></tr>")
            out.append("</table>")
        out.append("<p style='color:#6b7280; font-size:11px'>Classical beam theory with AISC "
                   "360-16 member checks for strong-axis bending. Not covered: axial load, "
                   "torsion, weak-axis bending, connections, flange local bending (J10.1), "
                   "stiffeners, fatigue and vibration.</p>")
        return "".join(out)

    # ----------------------------------------------------------------- files
    def update_title(self):
        name = os.path.basename(self.path) if self.path else self.beam.title
        self.setWindowTitle(f"Beam calculator - {name}{' *' if self.dirty else ''}")

    def maybe_save(self):
        if not self.dirty:
            return True
        r = QMessageBox.question(self, "Beam calculator", "Save changes to this beam?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def new(self):
        if not self.maybe_save():
            return
        self.beam = Beam.example(self.beam.units)
        self.path = None
        self.fill_form()
        self.dirty = False
        self.recalc()
        self.update_title()

    def open(self, path=None):
        if not path:
            if not self.maybe_save():
                return
            path, _ = QFileDialog.getOpenFileName(
                self, "Open beam", self.settings.value("beam/folder", ""),
                f"Beam calculation (*{FILE_EXT})")
            if not path:
                return
        try:
            self.beam = Beam.load(path)
        except Exception as e:
            QMessageBox.warning(self, "Open beam", f"Could not read {path}:\n{e}")
            return
        self.path = path
        self.settings.setValue("beam/folder", os.path.dirname(path))
        self.fill_form()
        self.dirty = False
        self.recalc()
        self.update_title()

    def save(self):
        if not self.path:
            return self.save_as()
        self.read_form()
        try:
            self.beam.save(self.path)
        except OSError as e:
            QMessageBox.warning(self, "Save", f"Could not save:\n{e}")
            return False
        self.dirty = False
        self.update_title()
        return True

    def save_as(self):
        start = os.path.join(self.settings.value("beam/folder", ""),
                             _safe(self.beam.title) + FILE_EXT)
        path, _ = QFileDialog.getSaveFileName(self, "Save beam", start,
                                              f"Beam calculation (*{FILE_EXT})")
        if not path:
            return False
        if not path.lower().endswith(FILE_EXT):
            path += FILE_EXT
        self.path = path
        self.settings.setValue("beam/folder", os.path.dirname(path))
        return self.save()

    def save_picture(self):
        start = os.path.join(self.settings.value("beam/folder", ""),
                             _safe(self.beam.title) + ".png")
        path, _ = QFileDialog.getSaveFileName(self, "Save picture", start, "PNG picture (*.png)")
        if path:
            self.fig.savefig(path, dpi=200)

    def report(self):
        self.recalc()
        if self.ev is None:
            QMessageBox.information(self, "PDF report", "Fix the inputs first: the beam has no "
                                                        "results to report.")
            return
        BeamReportDialog(self).exec()

    def show_help(self):
        QMessageBox.information(self, "Beam calculator", HELP)

    def closeEvent(self, ev):
        if self.maybe_save():
            ev.accept()
        else:
            ev.ignore()


def _safe(name):
    return "".join(c for c in name if c not in '\\/:*?"<>|').strip() or "beam"


HELP = """The beam calculator uses classical beam theory (no finite elements, no 3D model) and \
checks steel members to AISC 360-16.

1. Type the beam length and add supports (pin, roller, fixed) at their positions from the \
left end. Overhangs, cantilevers, fixed ends and continuous beams all work.
2. Add service loads and mark each Dead or Live: point loads, moments, uniform and varying \
loads. Loads are positive downward; moments positive clockwise.
3. Pick the section and type its plate dimensions. For rolled shapes tick 'Use AISC Manual \
properties' and type the tabulated values (needed for rolled channels).
4. Choose LRFD or ASD and the load combinations, how the beam is braced, and the bearing \
lengths at supports and under point loads.

The results list every AISC check with demand, capacity and ratio: flexure per unbraced \
segment (yielding, lateral-torsional buckling with Cb, flange and web local buckling), shear, \
web local yielding and crippling, and live and total deflection. Pick a combination above the \
diagrams to see its shear, moment and deflection.

File > PDF report makes a calculation sheet with all inputs, diagrams and checks."""


class BeamReportDialog(QDialog):
    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.setWindowTitle("PDF report")
        self.resize(520, 340)
        v = QVBoxLayout(self)
        f = QFormLayout()
        s = w.settings
        self.title = QLineEdit(w.beam.title)
        self.project = QLineEdit(s.value("report/project", ""))
        self.by = QLineEdit(s.value("report/by", ""))
        self.notes = QTextEdit(w.beam.notes)
        self.notes.setPlaceholderText("Description, load case, assumptions ...")
        f.addRow("Title:", self.title)
        f.addRow("Project:", self.project)
        f.addRow("Prepared by:", self.by)
        f.addRow("Notes:", self.notes)
        v.addLayout(f)
        self.open_after = QCheckBox("Open the PDF when it's done")
        self.open_after.setChecked(True)
        v.addWidget(self.open_after)
        b = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        b.accepted.connect(self.go)
        b.rejected.connect(self.reject)
        v.addWidget(b)

    def go(self):
        w = self.w
        start = os.path.join(w.settings.value("beam/folder", ""),
                             _safe(self.title.text() or w.beam.title) + ".pdf")
        path, _ = QFileDialog.getSaveFileName(self, "Save report", start, "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        w.settings.setValue("report/project", self.project.text())
        w.settings.setValue("report/by", self.by.text())
        w.beam.notes = self.notes.toPlainText()
        if self.title.text().strip() and self.title.text().strip() != w.beam.title:
            w.beam.title = self.title.text().strip()
            w.title_edit.setText(w.beam.title)
            w.dirty = True
            w.update_title()
        from ..beam.report import make_beam_report
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            make_beam_report(w.beam, w.ev, path, w.beam.title, self.project.text(),
                             self.by.text(), w.beam.notes)
        except PermissionError:
            QMessageBox.warning(self, "PDF report", "Could not write the file. Is it open in "
                                                    "another program?")
            return
        except Exception as e:
            QMessageBox.warning(self, "PDF report", f"Could not make the report:\n{e}")
            return
        finally:
            QApplication.restoreOverrideCursor()
        if self.open_after.isChecked():
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.abspath(path)))
        self.accept()
