"""Beam calculator window: classical beam theory, no mesh.

Everything recalculates as soon as an input changes.
"""
import html
import os

from PySide6.QtCore import Qt, QTimer, QSettings, QUrl
from PySide6.QtGui import QAction, QIcon, QKeySequence, QDesktopServices
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QFormLayout,
                               QGroupBox, QLineEdit, QComboBox, QTableWidget, QTableWidgetItem,
                               QPushButton, QToolButton, QMenu, QCheckBox, QLabel, QScrollArea,
                               QSplitter, QTextBrowser, QFileDialog, QMessageBox, QHeaderView,
                               QDialog, QDialogButtonBox, QTextEdit, QApplication)

from ..beam.model import (Beam, BeamSupport, BeamLoad, BEAM_UNITS, SUPPORT_KINDS, LOAD_KINDS,
                          FILE_EXT)
from ..beam.sections import SHAPES, props, SectionError
from ..beam.solve import solve_beam, BeamError
from ..beam import summary as sm
from ..units import MATERIALS
from .panels import NumberEdit, help_label

STATUS_COLORS = {sm.OK: "#15803d", sm.WARN: "#b45309", sm.BAD: "#b91c1c"}
STATUS_WORDS = {sm.OK: "OK", sm.WARN: "Note", sm.BAD: "Exceeds"}


def _num(text):
    t = (text or "").replace(",", "").strip()
    return float(t) if t else 0.0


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
        self.res = None
        self._filling = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self.recalc)
        self._build()
        self.fill_form()
        self.resize(1400, 900)
        if path:
            self.open(path)
        else:
            self.recalc()
        self.update_title()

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

        # ---- left: inputs
        form = QWidget()
        lv = QVBoxLayout(form)
        lv.setContentsMargins(6, 6, 6, 6)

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

        g = QGroupBox("Supports")
        v = QVBoxLayout(g)
        self.sup_table = QTableWidget(0, 2)
        self.sup_table.verticalHeader().setVisible(False)
        self.sup_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.sup_table.itemChanged.connect(self.changed)
        self.sup_table.setMinimumHeight(110)
        v.addWidget(self.sup_table)
        row = QHBoxLayout()
        b = QPushButton("+ Support")
        b.clicked.connect(self.add_support)
        row.addWidget(b)
        b = QPushButton("Remove")
        b.clicked.connect(lambda: self.remove_row(self.sup_table, self.beam.supports))
        row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        v.addWidget(help_label("Positions are measured from the left end. Pin and roller act "
                               "the same here (vertical loads only). Fixed holds rotation too."))
        lv.addWidget(g)

        g = QGroupBox("Loads")
        v = QVBoxLayout(g)
        self.load_table = QTableWidget(0, 6)
        self.load_table.verticalHeader().setVisible(False)
        hh = self.load_table.horizontalHeader()
        hh.setSectionResizeMode(QHeaderView.Stretch)
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.load_table.itemChanged.connect(self.changed)
        self.load_table.setMinimumHeight(160)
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
        b.clicked.connect(lambda: self.remove_row(self.load_table, self.beam.loads))
        row.addWidget(b)
        row.addStretch()
        v.addLayout(row)
        v.addWidget(help_label("Loads are positive DOWNWARD (type a negative value for uplift). "
                               "Moments are positive CLOCKWISE. A varying load goes in a "
                               "straight line from its start value to its end value."))
        self.sw_box = QCheckBox("Include the beam's own weight")
        self.sw_box.toggled.connect(self.changed)
        v.addWidget(self.sw_box)
        lv.addWidget(g)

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
        self.props_label = QLabel()
        self.props_label.setWordWrap(True)
        self.props_label.setStyleSheet("color:#374151;")
        v.addWidget(self.props_label)
        v.addWidget(help_label("Rolled shapes are built from their plate dimensions without "
                               "fillets, so I and S come out a little below the AISC tables. "
                               "Choose Custom to type tabulated values."))
        f = QFormLayout()
        self.mat_box = QComboBox()
        for mtl in MATERIALS:
            self.mat_box.addItem(mtl.name)
        self.mat_box.currentIndexChanged.connect(self.changed)
        f.addRow("Material:", self.mat_box)
        self.limit_edit = NumberEdit(360)
        self.limit_edit.changed.connect(self.changed)
        row = QHBoxLayout()
        row.addWidget(QLabel("L /"))
        row.addWidget(self.limit_edit)
        f.addRow("Deflection limit:", row)
        v.addLayout(f)
        lv.addWidget(g)
        lv.addStretch()

        scroll = QScrollArea()
        scroll.setWidget(form)
        scroll.setWidgetResizable(True)
        scroll.setMinimumWidth(470)

        # ---- right: diagrams and results
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from matplotlib.figure import Figure
        self.fig = Figure(figsize=(8, 8), dpi=100)
        self.canvas = FigureCanvasQTAgg(self.fig)
        self.canvas.setMinimumHeight(420)
        self.results = QTextBrowser()
        right = QSplitter(Qt.Vertical)
        right.addWidget(self.canvas)
        right.addWidget(self.results)
        right.setSizes([620, 300])
        split = QSplitter(Qt.Horizontal)
        split.addWidget(scroll)
        split.addWidget(right)
        split.setSizes([500, 900])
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
        i = self.mat_box.findText(b.material)
        self.mat_box.setCurrentIndex(max(i, 0))
        self.limit_edit.setValue(b.defl_limit)
        self.shape_box.setCurrentIndex(self.shape_box.findData(b.shape))
        self._fill_dims()
        self._fill_supports()
        self._fill_loads()
        self._filling = False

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

    def _load_headers(self):
        us = BEAM_UNITS[self.beam.units]
        return ["Type", "Value", "End value", f"At / from ({us['length']})",
                f"To ({us['length']})", "Name"]

    def _fill_loads(self):
        t = self.load_table
        t.blockSignals(True)
        t.setHorizontalHeaderLabels(self._load_headers())
        t.setRowCount(len(self.beam.loads))
        for i, ld in enumerate(self.beam.loads):
            t.setCellWidget(i, 0, self._combo(LOAD_KINDS, ld.kind))
            vals = [f"{ld.value:g}", f"{ld.value2:g}", f"{ld.x:g}", f"{ld.x2:g}", ld.name]
            for j, v in enumerate(vals):
                t.setItem(i, j + 1, QTableWidgetItem(v))
            self._grey_unused(i, ld.kind)
        t.blockSignals(False)

    def _grey_unused(self, row, kind):
        t = self.load_table
        unused = {"point": (2, 4), "moment": (2, 4), "udl": (2,), "linear": ()}[kind]
        for j in (2, 4):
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
        """Copy the form into self.beam. Returns an error message for bad numbers, or ''."""
        b = self.beam
        b.title = self.title_edit.text().strip() or "Beam"
        b.length = self.length_edit.value()
        b.self_weight = self.sw_box.isChecked()
        b.material = self.mat_box.currentText()
        b.defl_limit = self.limit_edit.value()
        b.shape = self.shape_box.currentData()
        b.dims = {k: e.value() for k, e in self.dim_edits.items()}
        errors = []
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
            kind = t.cellWidget(i, 0).currentData()
            self._filling, was = True, self._filling
            t.blockSignals(True)
            self._grey_unused(i, kind)
            t.blockSignals(False)
            self._filling = was
            vals = []
            for j in (1, 2, 3, 4):
                txt = t.item(i, j).text() if t.item(i, j) else ""
                try:
                    vals.append(0.0 if txt == "-" else _num(txt))
                except ValueError:
                    errors.append(f"Load {i + 1}: '{txt}' isn't a number.")
                    vals.append(0.0)
            name = t.item(i, 5).text().strip() if t.item(i, 5) else ""
            loads.append(BeamLoad(kind, vals[0], vals[1], vals[2], vals[3], name))
        b.loads = loads
        return " ".join(errors)

    # ------------------------------------------------------------- editing
    def changed(self, *args):
        if self._filling:
            return
        self.dirty = True
        self.update_title()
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
        if kind == "point":
            ld = BeamLoad("point", 1.0, 0.0, L / 2, 0.0)
        elif kind == "moment":
            ld = BeamLoad("moment", 1.0, 0.0, L / 2, 0.0)
        elif kind == "udl":
            ld = BeamLoad("udl", 1.0, 0.0, 0.0, L)
        else:
            ld = BeamLoad("linear", 0.0, 1.0, 0.0, L)
        self.beam.loads.append(ld)
        self._fill_loads()
        self.changed()

    def remove_row(self, table, items):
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

    # ------------------------------------------------------------ calculate
    def recalc(self):
        err = self.read_form()
        b = self.beam
        us = BEAM_UNITS[b.units]
        try:
            p = props(b.shape, b.dims)
            self.props_label.setText(
                f"A = {sm.n(p.A)} {us['area']},  Ix = {sm.n(p.I)} {us['inertia']},  "
                f"S = {sm.n(p.S_top)}" + (f" / {sm.n(p.S_bot)}" if abs(p.S_top - p.S_bot) >
                                          1e-9 * p.S_top else "") + f" {us['modulus']}"
                + (f",  Zx = {sm.n(p.Z)} {us['modulus']}" if p.Z else ""))
        except SectionError as e:
            self.props_label.setText(f"<span style='color:#b91c1c'>{html.escape(str(e))}</span>")
        self.res = None
        if not err:
            try:
                self.res = solve_beam(b)
            except BeamError as e:
                err = str(e)
            except Exception as e:          # never let a bad input crash the window
                err = f"Could not calculate: {e}"
        from ..beam.figure import beam_figure
        try:
            beam_figure(b, self.res, self.fig)
        except Exception:
            self.fig.clear()
        self.canvas.draw_idle()
        if err:
            self.results.setHtml(f"<p style='color:#b91c1c; font-size:13px'><b>"
                                 f"{html.escape(err)}</b></p>")
        else:
            self.results.setHtml(self.results_html())

    def results_html(self):
        b, r = self.beam, self.res
        text, st = sm.verdict(b, r)
        out = [f"<p style='font-size:13px; color:{STATUS_COLORS[st]}'><b>"
               f"{html.escape(text)}</b></p>"]
        for w in r.warnings:
            out.append(f"<p style='color:#b45309'><b>Note:</b> {html.escape(w)}</p>")
        out.append("<table cellspacing=0 cellpadding=3 style='font-size:12px'>")
        for label, value, status in sm.result_rows(b, r):
            badge = ""
            if status:
                badge = (f"<span style='color:{STATUS_COLORS[status]}'><b>"
                         f"{STATUS_WORDS[status]}</b></span>")
            out.append(f"<tr><td style='padding-right:14px'>{html.escape(label)}</td>"
                       f"<td>{html.escape(value)}</td><td style='padding-left:10px'>{badge}</td>"
                       f"</tr>")
        out.append("</table>")
        out.append("<p style='color:#6b7280; font-size:11px'>Classical beam theory: "
                   "σ = M c / I, τ = V Q / (I b). Not a member design check: lateral-torsional "
                   "and local buckling, web crippling and code factors are not included.</p>")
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
        if self.res is None:
            QMessageBox.information(self, "PDF report", "Fix the inputs first: the beam has no "
                                                        "results to report.")
            return
        d = BeamReportDialog(self)
        d.exec()

    def show_help(self):
        QMessageBox.information(self, "Beam calculator", HELP)

    def closeEvent(self, ev):
        if self.maybe_save():
            ev.accept()
        else:
            ev.ignore()


def _safe(name):
    return "".join(c for c in name if c not in '\\/:*?"<>|').strip() or "beam"


HELP = """The beam calculator uses classical beam theory, not finite elements, and needs no \
3D model.

1. Type the beam length and add supports (pin, roller, fixed) at their positions from the \
left end. Overhangs, cantilevers, fixed ends and continuous beams over several supports all \
work.
2. Add loads: point loads, point moments, uniform loads and varying (triangular or trapezoidal) \
loads over all or part of the beam. Loads are positive downward; moments positive clockwise.
3. Pick the section shape and type its dimensions, or choose Custom and type the area, \
moment of inertia and fibre distances from the AISC Manual.
4. Results update as you type: reactions, shear, moment and deflection diagrams, bending and \
shear stresses compared with yield, and deflection compared with your limit (L for spans, 2L \
for cantilevers and overhangs).

File > PDF report makes a calculation sheet with the inputs, diagrams, results, formulas and \
limitations."""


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
            make_beam_report(w.beam, w.res, path, w.beam.title, self.project.text(),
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
