"""The main window."""
import os
import sys

import numpy as np
from PySide6.QtCore import Qt, QSettings, QTimer
from PySide6.QtGui import QAction, QIcon, QKeySequence, QPixmap
from PySide6.QtWidgets import (QMainWindow, QTreeWidget, QTreeWidgetItem, QSplitter, QWidget,
                               QVBoxLayout, QHBoxLayout, QScrollArea, QToolButton, QMenu,
                               QFileDialog, QMessageBox, QPlainTextEdit, QDockWidget,
                               QProgressBar, QPushButton, QLabel, QApplication, QDialog,
                               QDialogButtonBox, QTextBrowser)

from .. import __version__
from ..study import Study, SUPPORT_TYPES, LOAD_TYPES, ANALYSIS_TYPES, new_item, Item
from ..units import UNIT_SYSTEMS
from .panels import (EmptyPanel, GeometryPanel, MaterialPanel, MeshPanel, AnalysisPanel,
                     ItemPanel, ResultsPanel)
from .viewer import Viewer
from .worker import Worker

APP_NAME = "Kuzay Engineering FEA"


def resource(*parts):
    """Path to a file shipped with the app (works from source and from the packaged .exe)."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return os.path.join(base, *parts)
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # feaapp/
    p = os.path.join(here, *parts)
    if os.path.exists(p):
        return p
    return os.path.join(os.path.dirname(here), *parts)                    # repo root


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowIcon(QIcon(resource("assets", "icon.png")))
        self.settings = QSettings("Kuzay Engineering", "FEA")
        self.study = Study()
        self.geom = None
        self.mesh = None
        self.mesh_stale = True
        self.results_stale = False
        self.path = None
        self.dirty = False
        self.worker = None
        self.show_mesh = False
        self.current = ("none", None)
        self.view_state = dict(field="vm", step=0, scale_text="Auto", clim="auto",
                               edges=False, outline=True)
        from .update_dialog import Updater
        self.updater = Updater(self)
        self._build_ui()
        self.update_auto_check_action()
        self.rebuild_tree()
        self.update_title()
        self.resize(1500, 920)
        self.updater.startup_check()

    def update_auto_check_action(self):
        if hasattr(self, "auto_check_act"):
            self.auto_check_act.blockSignals(True)
            self.auto_check_act.setChecked(self.updater.auto_on)
            self.auto_check_act.blockSignals(False)

    # ================================================================== UI
    def _build_ui(self):
        # ---- toolbar and menus
        tb = self.addToolBar("Main")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        mb = self.menuBar()
        fm = mb.addMenu("&File")

        def act(text, fn, shortcut=None, menu=None, bar=True):
            a = QAction(text, self)
            a.triggered.connect(fn)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            if menu is not None:
                menu.addAction(a)
            if bar:
                tb.addAction(a)
            return a

        act("Open STEP...", self.open_step, "Ctrl+I", fm)
        fm.addSeparator()
        act("New study", self.new_study, "Ctrl+N", fm, bar=False)
        act("Open study...", self.open_study, "Ctrl+O", fm)
        act("Save", self.save, "Ctrl+S", fm)
        act("Save as...", self.save_as, "Ctrl+Shift+S", fm, bar=False)
        ex = fm.addMenu("Open example")
        exdir = resource("examples")
        if os.path.isdir(exdir):
            for f in sorted(os.listdir(exdir)):
                if f.endswith(".feastudy"):
                    a = QAction(os.path.splitext(f)[0].replace("_", " "), self)
                    a.triggered.connect(lambda _, p=os.path.join(exdir, f): self.open_study(p))
                    ex.addAction(a)
        fm.addSeparator()
        act("Beam calculator (classical)...", lambda: self.open_beam_calculator(), "Ctrl+B",
            fm).setIconText("Beam calculator")
        fm.addSeparator()
        act("PDF report...", self.make_report, "Ctrl+P", fm, bar=False)
        act("Save picture...", self.save_picture, None, fm, bar=False)
        fm.addSeparator()
        act("Exit", self.close, "Ctrl+Q", fm, bar=False)
        tb.addSeparator()

        self.sup_btn = QToolButton()
        self.sup_btn.setText("+ Support")
        self.sup_btn.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(self)
        for k, d in SUPPORT_TYPES.items():
            m.addAction(d["label"], lambda k=k: self.add_item("support", k))
        self.sup_btn.setMenu(m)
        tb.addWidget(self.sup_btn)
        self.load_btn = QToolButton()
        self.load_btn.setText("+ Load")
        self.load_btn.setPopupMode(QToolButton.InstantPopup)
        m2 = QMenu(self)
        for k, d in LOAD_TYPES.items():
            m2.addAction(d["label"], lambda k=k: self.add_item("load", k))
        self.load_btn.setMenu(m2)
        tb.addWidget(self.load_btn)
        mm = mb.addMenu("&Model")
        sm = mm.addMenu("Add support")
        for k, d in SUPPORT_TYPES.items():
            sm.addAction(d["label"], lambda k=k: self.add_item("support", k))
        lm = mm.addMenu("Add load")
        for k, d in LOAD_TYPES.items():
            lm.addAction(d["label"], lambda k=k: self.add_item("load", k))
        mm.addAction("Add mesh refinement", lambda: self.add_item("refine", "refine"))
        tb.addSeparator()
        act("Mesh", self.generate_mesh, "Ctrl+M", mm)
        self.solve_act = act("Solve", self.solve, "F5", mm)
        tb.addSeparator()
        act("Report", self.make_report, None, None)

        vm = mb.addMenu("&View")
        for name in ("iso", "front", "back", "top", "bottom", "right", "left"):
            vm.addAction(name.capitalize(), lambda n=name: self.viewer.set_view(n))
        hm = mb.addMenu("&Help")
        hm.addAction("How to use", self.show_help)
        hm.addSeparator()
        hm.addAction("Check for updates...", lambda: self.updater.check(manual=True))
        self.auto_check_act = QAction("Check for updates automatically", self)
        self.auto_check_act.setCheckable(True)
        self.auto_check_act.toggled.connect(lambda on: self.updater.set_auto(on))
        hm.addAction(self.auto_check_act)
        hm.addSeparator()
        hm.addAction("About", self.show_about)

        # ---- left side: logo, tree and properties
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(4, 4, 4, 4)
        logo = QLabel()
        pm = QPixmap(resource("assets", "logo.png"))
        if not pm.isNull():
            logo.setPixmap(pm.scaledToWidth(330, Qt.SmoothTransformation))
            logo.setAlignment(Qt.AlignCenter)
            lv.addWidget(logo)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumHeight(200)
        self.tree.itemSelectionChanged.connect(self._tree_selected)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        self.panel_area = QScrollArea()
        self.panel_area.setWidgetResizable(True)
        sp = QSplitter(Qt.Vertical)
        sp.addWidget(self.tree)
        sp.addWidget(self.panel_area)
        sp.setSizes([280, 520])
        lv.addWidget(sp, 1)

        # ---- right side: view buttons and 3D view
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        bar = QHBoxLayout()
        bar.setContentsMargins(6, 4, 6, 0)
        for name in ("iso", "front", "top", "right", "back", "bottom", "left"):
            b = QPushButton(name.capitalize())
            b.setFlat(True)
            b.clicked.connect(lambda _, n=name: self.viewer.set_view(n))
            bar.addWidget(b)
        bar.addStretch(1)
        self.hint = QLabel("")
        self.hint.setStyleSheet("color:#374151;")
        bar.addWidget(self.hint)
        rv.addLayout(bar)
        self.viewer = Viewer(right)
        self.viewer.face_clicked.connect(self.face_clicked)
        self.viewer.point_probed.connect(self.point_probed)
        rv.addWidget(self.viewer.interactor, 1)

        split = QSplitter(Qt.Horizontal)
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([470, 1030])
        left.setMinimumWidth(380)
        self.setCentralWidget(split)

        # ---- log
        self.log_box = QPlainTextEdit()
        self.log_box.setReadOnly(True)
        self.log_box.setMaximumBlockCount(5000)
        dock = QDockWidget("Messages", self)
        dock.setWidget(self.log_box)
        dock.setObjectName("log")
        self.addDockWidget(Qt.BottomDockWidgetArea, dock)
        self.resizeDocks([dock], [150], Qt.Vertical)

        # ---- status bar
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumWidth(160)
        self.progress.hide()
        self.cancel_btn = QPushButton("Stop")
        self.cancel_btn.hide()
        self.cancel_btn.clicked.connect(self.cancel_job)
        self.statusBar().addPermanentWidget(self.progress)
        self.statusBar().addPermanentWidget(self.cancel_btn)
        self.set_panel(EmptyPanel(self))
        self.log(f"{APP_NAME} {__version__}. Open a STEP file to begin.")

    # ============================================================ helpers
    def log(self, text):
        self.log_box.appendPlainText(text)
        self.statusBar().showMessage(text.strip(), 8000)

    def update_title(self):
        name = os.path.basename(self.path) if self.path else "Untitled"
        self.setWindowTitle(f"{name}{' *' if self.dirty else ''} - {APP_NAME}")

    def set_panel(self, w):
        self.panel = w
        self.panel_area.setWidget(w)

    def busy(self):
        if self.worker is not None and self.worker.isRunning():
            QMessageBox.information(self, APP_NAME, "Please wait for the current job to finish "
                                                    "(or press Stop).")
            return True
        return False

    def run_job(self, label, fn, args, on_done, on_fail=None):
        self.log(label)
        w = Worker(fn, *args, parent=self)
        w.log.connect(self.log)
        w.finished_ok.connect(on_done)

        def failed(msg, details):
            self.log("ERROR: " + msg)
            if details:
                self.log(details)
            QMessageBox.warning(self, APP_NAME, msg)
            if on_fail:
                on_fail()

        w.failed.connect(failed)
        w.finished.connect(self._job_ended)
        self.worker = w
        self.progress.show()
        self.cancel_btn.show()
        self.solve_act.setEnabled(False)
        w.start()

    def _job_ended(self):
        self.progress.hide()
        self.cancel_btn.hide()
        self.solve_act.setEnabled(True)

    def cancel_job(self):
        if self.worker is not None:
            self.worker.cancel()
            self.log("Stopping ...")

    # ================================================================ tree
    def rebuild_tree(self):
        self.tree.blockSignals(True)
        self.tree.clear()
        s = self.study
        self._tree_map = {}

        def node(parent, text, key, bold=False):
            it = QTreeWidgetItem(parent, [text])
            if bold:
                f = it.font(0)
                f.setBold(True)
                it.setFont(0, f)
            self._tree_map[id(it)] = key
            it.setData(0, Qt.UserRole, id(it))
            return it

        root = self.tree.invisibleRootItem()
        node(root, f"Geometry: {s.step_name or '(open a STEP file)'}", ("geometry", None), True)
        node(root, f"Material: {s.material.name}", ("material", None), True)
        msh = node(root, "Mesh", ("mesh", None), True)
        for r in s.mesh.refinements:
            node(msh, self._label(r, "refine"), ("refine", r))
        sup = node(root, f"Supports ({len(s.supports)})", ("supports", None), True)
        for it in s.supports:
            node(sup, self._label(it, "support"), ("support", it))
        ld = node(root, f"Loads ({len(s.loads)})", ("loads", None), True)
        for it in s.loads:
            node(ld, self._label(it, "load"), ("load", it))
        node(root, f"Analysis: {ANALYSIS_TYPES[s.analysis.type]}", ("analysis", None), True)
        if s.results is not None:
            node(root, "Results" + (" (out of date)" if self.results_stale else ""),
                 ("results", None), True)
        self.tree.expandAll()
        # restore selection
        for i in range(self.tree.topLevelItemCount()):
            self._reselect(self.tree.topLevelItem(i))
        self.tree.blockSignals(False)

    def _reselect(self, it):
        if self._tree_map.get(id(it)) is not None:
            k = self._tree_map[id(it)]
            if k[0] == self.current[0] and (k[1] is self.current[1]):
                it.setSelected(True)
                self.tree.setCurrentItem(it)
        for j in range(it.childCount()):
            self._reselect(it.child(j))

    def _label(self, it, cat):
        n = it.name
        if not it.enabled:
            n += "  (off)"
        elif cat != "load" or it.kind != "gravity":
            if not it.faces:
                n += "  - pick faces"
        return n

    def _tree_selected(self):
        items = self.tree.selectedItems()
        if not items:
            return
        key = self._tree_map.get(items[0].data(0, Qt.UserRole))
        if key is None:
            return
        self.current = key
        self.show_panel_for_current()
        if key[0] == "results":
            self.draw_results(reset_camera=self.viewer.mode != "results")
        else:
            self.redraw_model()

    def _tree_menu(self, pos):
        it = self.tree.itemAt(pos)
        if it is None:
            return
        key = self._tree_map.get(it.data(0, Qt.UserRole))
        m = QMenu(self)
        if key[0] in ("support", "load", "refine"):
            obj = key[1]
            m.addAction("Duplicate", lambda: self.duplicate_item(key[0], obj))
            m.addAction("Turn off" if obj.enabled else "Turn on", lambda: self._toggle(key[0], obj))
            m.addAction("Delete", lambda: self.delete_item(key[0], obj))
        elif key[0] == "supports":
            for k, d in SUPPORT_TYPES.items():
                m.addAction("Add " + d["label"], lambda k=k: self.add_item("support", k))
        elif key[0] == "loads":
            for k, d in LOAD_TYPES.items():
                m.addAction("Add " + d["label"], lambda k=k: self.add_item("load", k))
        elif key[0] == "mesh":
            m.addAction("Make mesh now", self.generate_mesh)
            m.addAction("Add local refinement", lambda: self.add_item("refine", "refine"))
        if not m.isEmpty():
            m.exec(self.tree.viewport().mapToGlobal(pos))

    def _list_for(self, cat):
        return {"support": self.study.supports, "load": self.study.loads,
                "refine": self.study.mesh.refinements}[cat]

    def add_item(self, cat, kind):
        lst = self._list_for(cat)
        names = {i.name for i in lst}
        if cat == "refine":
            n = 1
            while f"Refinement {n}" in names:
                n += 1
            size = (self.mesh.size if self.mesh else 0) or (self.geom.diag / 35 if self.geom else 1)
            it = Item("refine", f"Refinement {n}", params=dict(size=round(size / 3, 4)))
        else:
            it = new_item(kind, names, cat)
        lst.append(it)
        self.current = (cat, it)
        self.model_changed(mesh_too=cat == "refine")
        self.rebuild_tree()
        self.show_panel_for_current()
        self.redraw_model()
        table = SUPPORT_TYPES if cat == "support" else LOAD_TYPES if cat == "load" else None
        if table is None or table[kind]["faces"]:
            self.log(f"Added '{it.name}'. Now click the faces it applies to in the 3D view.")

    def duplicate_item(self, cat, obj):
        lst = self._list_for(cat)
        d = Item.from_dict(obj.to_dict())
        d.name = obj.name + " copy"
        lst.insert(lst.index(obj) + 1, d)
        self.current = (cat, d)
        self.model_changed(mesh_too=cat == "refine")
        self.show_panel_for_current()

    def _toggle(self, cat, obj):
        obj.enabled = not obj.enabled
        self.model_changed(mesh_too=cat == "refine")
        self.show_panel_for_current()

    def delete_item(self, cat, obj):
        lst = self._list_for(cat)
        if obj in lst:
            lst.remove(obj)
        self.current = ({"support": "supports", "load": "loads", "refine": "mesh"}[cat], None)
        self.model_changed(mesh_too=cat == "refine")
        self.show_panel_for_current()
        self.redraw_model()

    def show_panel_for_current(self):
        cat, obj = self.current
        if cat == "geometry":
            p = GeometryPanel(self)
        elif cat == "material":
            p = MaterialPanel(self)
        elif cat == "mesh":
            p = MeshPanel(self)
        elif cat == "analysis":
            p = AnalysisPanel(self)
        elif cat in ("support", "load", "refine"):
            p = ItemPanel(self, cat, obj)
        elif cat == "results" and self.study.results is not None:
            p = ResultsPanel(self)
        elif cat == "supports":
            p = self._list_panel("Supports", SUPPORT_TYPES, "support")
        elif cat == "loads":
            p = self._list_panel("Loads", LOAD_TYPES, "load")
        else:
            p = EmptyPanel(self)
        self.set_panel(p)
        if cat in ("support", "load", "refine"):
            self.hint.setText("Click faces to add or remove them from "
                              f"'{obj.name}'")
        elif cat == "results":
            self.hint.setText("Click the part to read values")
        else:
            self.hint.setText("Click a face to see what it is")

    def _list_panel(self, title, table, cat):
        from .panels import Panel, help_label
        p = Panel(self, title)
        for k, d in table.items():
            b = QPushButton("+ " + d["label"])
            b.clicked.connect(lambda _, k=k: self.add_item(cat, k))
            p.v.addWidget(b)
            p.v.addWidget(help_label(d["help"]))
        p.finish()
        return p

    # ======================================================= model changes
    def model_changed(self, mesh_too=False, results_too=False):
        self.dirty = True
        if mesh_too:
            self.mesh_stale = True
        if self.study.results is not None:
            self.results_stale = True
        self.update_title()
        QTimer.singleShot(0, self._refresh_after_change)

    def _refresh_after_change(self):
        self.rebuild_tree()
        if self.current[0] != "results":
            self.redraw_model()

    def face_colors(self):
        from ..render import study_face_colors
        cur = self.current[1] if self.current[0] in ("support", "load", "refine") else None
        return study_face_colors(self.study, cur, self.current[0] in ("mesh", "refine"))

    def redraw_model(self):
        if self.geom is None:
            return
        if self.viewer.mode != "model":
            self.viewer.show_geometry(self.geom, reset_camera=False)
            if self.show_mesh and self.mesh is not None:
                self.viewer.show_fe_mesh(self.mesh)
        self.viewer.color_faces(self.face_colors())
        self.viewer.show_arrows(self.load_arrows())

    def load_arrows(self):
        from ..render import load_arrows
        return load_arrows(self.study, self.geom, self.current[1])

    def face_clicked(self, tag, ctrl):
        cat, obj = self.current
        fi = self.geom.faces.get(tag) if self.geom else None
        desc = fi.describe(UNIT_SYSTEMS[self.study.units]["length"]) if fi else f"Face {tag}"
        if cat in ("support", "load", "refine") and not (cat == "load" and obj.kind == "gravity"):
            if tag in obj.faces:
                obj.faces.remove(tag)
                self.log(f"Removed {desc} from '{obj.name}'")
            else:
                obj.faces.append(tag)
                self.log(f"Added {desc} to '{obj.name}'")
            if isinstance(self.panel, ItemPanel):
                self.panel.update_faces()
                if obj.kind == "bolt":
                    self.show_panel_for_current()
            self.model_changed(mesh_too=cat == "refine")
        else:
            self.log(desc)
            cols = self.face_colors()
            cols[tag] = (250, 204, 21)
            self.viewer.color_faces(cols)

    # ============================================================ geometry
    def open_step(self, path=None):
        if self.busy():
            return
        if not path:
            last = self.settings.value("last_dir", os.path.expanduser("~"))
            path, _ = QFileDialog.getOpenFileName(
                self, "Open STEP file", last,
                "CAD files (*.step *.stp *.STEP *.STP *.iges *.igs *.brep);;All files (*)")
            if not path:
                return
        self.settings.setValue("last_dir", os.path.dirname(path))
        keep = True
        if self.study.supports or self.study.loads:
            r = QMessageBox.question(
                self, APP_NAME,
                "Keep the supports and loads you already have?\n\n"
                "Yes: keep them and their faces (fine if you re-exported the same part with "
                "small changes; check each one afterwards).\n"
                "No: keep them but clear their faces.",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
            if r == QMessageBox.Cancel:
                return
            keep = r == QMessageBox.Yes
        self.study.set_geometry(path)
        if not keep:
            for it in self.study.supports + self.study.loads + self.study.mesh.refinements:
                it.faces.clear()
        if self.study.title == "Untitled study":
            self.study.title = os.path.splitext(os.path.basename(path))[0]
        self.study.results = None
        self.results_stale = False
        self.mesh = None
        self.mesh_stale = True
        self.dirty = True
        self.load_geometry()

    def load_geometry(self, then=None):
        from ..geometry import load_geometry
        s = self.study

        def done(g):
            self.geom = g
            self.viewer.show_geometry(g)
            self.redraw_model()
            nf = sum(not f.internal for f in g.faces.values())
            self.log(f"Read {s.step_name}: {g.n_bodies} bod{'y' if g.n_bodies == 1 else 'ies'}, "
                     f"{nf} faces (file units: {g.file_units}, shown in "
                     f"{UNIT_SYSTEMS[s.units]['length']}).")
            self.current = ("geometry", None)
            self.rebuild_tree()
            self.show_panel_for_current()
            self.update_title()
            if then:
                then()

        self.run_job(f"Reading {s.step_name} ...",
                     lambda path, units, log, cancel: load_geometry(path, units),
                     (s.step_path(), s.units), done)

    def set_units(self, u):
        if u == self.study.units:
            return
        self.study.units = u
        self.mesh = None
        self.mesh_stale = True
        self.model_changed(results_too=True)
        if self.study.step_bytes:
            self.load_geometry()

    # ================================================================ mesh
    def generate_mesh(self, then=None):
        if self.busy():
            return
        if not self.study.step_bytes:
            QMessageBox.information(self, APP_NAME, "Open a STEP file first.")
            return
        from ..geometry import build_mesh
        s = self.study

        def done(mesh):
            self.mesh = mesh
            self.mesh_stale = False
            if self.show_mesh and self.viewer.mode == "model":
                self.viewer.show_fe_mesh(mesh)
            if self.current[0] == "mesh":
                self.show_panel_for_current()
            if callable(then):
                then()

        self.run_job("Making the mesh ...",
                     lambda path, units, ms, log, cancel: build_mesh(path, units, ms, log),
                     (s.step_path(), s.units, s.mesh), done)

    def set_show_mesh(self, v):
        self.show_mesh = v
        if self.viewer.mode == "model":
            self.viewer.show_fe_mesh(self.mesh if v else None, v)
        if v and self.mesh is None:
            self.log("No mesh yet: press 'Make mesh now'.")

    # =============================================================== solve
    def solve(self):
        if self.busy():
            return
        s = self.study
        if self.geom is None:
            QMessageBox.information(self, APP_NAME, "Open a STEP file first.")
            return
        problems = []
        if not any(i.enabled for i in s.supports):
            problems.append("There are no supports.")
        if not any(i.enabled for i in s.loads):
            problems.append("There are no loads.")
        for it in s.supports + s.loads:
            if it.enabled and not it.faces and it.kind != "gravity":
                problems.append(f"'{it.name}' has no faces selected.")
        if problems:
            QMessageBox.warning(self, APP_NAME, "Can't solve yet:\n\n" + "\n".join(problems))
            return
        if self.mesh is None or self.mesh_stale:
            self.generate_mesh(then=self._solve)
        else:
            self._solve()

    def _solve(self):
        from ..solver import solve_study

        def done(res):
            self.study.results = res
            self.results_stale = False
            self.dirty = True
            self.view_state["step"] = res.step_index("service")
            if res.analysis == "plastic" and self.view_state["field"] == "vm":
                self.view_state["step"] = res.step_index("service")
            self.current = ("results", None)
            self.rebuild_tree()
            self.show_panel_for_current()
            self.draw_results(reset_camera=True)
            self.update_title()

        self.run_job(f"Solving ({ANALYSIS_TYPES[self.study.analysis.type].lower()}) ...",
                     solve_study, (self.study, self.mesh), done)

    # ============================================================= results
    def deflection_scale(self, res, step):
        from ..render import auto_scale
        t = self.view_state["scale_text"]
        if t.startswith("Undeformed"):
            return 0.0
        if t.startswith("True"):
            return 1.0
        if t == "Auto":
            return auto_scale(res, step)
        try:
            return float(t.lower().replace("x", ""))
        except ValueError:
            return 1.0

    def draw_results(self, reset_camera=False):
        res = self.study.results
        if res is None:
            return
        vs = self.view_state
        step = min(vs["step"], len(res.steps) - 1)
        key = vs["field"] if vs["field"] in res.available_fields() else "vm"
        clim, above = None, False
        from ..results import FIELDS
        if vs["clim"] == "yield" and FIELDS[key][1] == "stress":
            f = UNIT_SYSTEMS[res.units]["stress_show_factor"]
            clim, above = (0.0, res.Fy * f), True
            if key in ("s3", "sxx", "syy", "szz"):
                clim = (-res.Fy * f, res.Fy * f)
        scale = self.deflection_scale(res, step)
        self.viewer.show_results(res, key, step, scale, clim, above, vs["edges"], vs["outline"],
                                 reset_camera=reset_camera)
        self.hint.setText(f"Deflections drawn × {scale:.3g}" if scale not in (0, 1)
                          else ("Undeformed shape" if scale == 0 else "Deflections to true scale"))

    def point_probed(self, node):
        res = self.study.results
        if res is None:
            return
        v = self.viewer.res_vals[node]
        p = res.nodes[node]
        from ..results import FIELDS
        lab, kind = FIELDS[self.view_state["field"]]
        us = UNIT_SYSTEMS[res.units]
        unit = us["stress_show"] if kind == "stress" else us["length"] if kind == "disp" else ""
        self.viewer.probe_label(node, f"{v:.4g}")
        self.log(f"{lab} = {v:.4g} {unit} at ({p[0]:.4g}, {p[1]:.4g}, {p[2]:.4g})")

    def show_curve(self):
        from .charts import CurveDialog
        CurveDialog(self, self.study).exec()

    def save_picture(self):
        if self.study.results is None and self.geom is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save picture", self._default_name(".png"),
                                              "PNG image (*.png)")
        if path:
            self.viewer.screenshot(path, scale=2)
            self.log(f"Saved {path}")

    def _default_name(self, ext):
        d = self.settings.value("last_dir", os.path.expanduser("~"))
        base = os.path.splitext(os.path.basename(self.path))[0] if self.path else self.study.title
        return os.path.join(d, base + ext)

    def make_report(self):
        if self.study.results is None:
            QMessageBox.information(self, APP_NAME, "Solve the model first.")
            return
        from .report_dialog import ReportDialog
        ReportDialog(self).exec()

    # =============================================================== files
    def maybe_save(self):
        if not self.dirty:
            return True
        r = QMessageBox.question(self, APP_NAME, "Save changes to this study first?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Save:
            return self.save()
        return True

    def new_study(self):
        if self.busy() or not self.maybe_save():
            return
        self.study = Study()
        self.geom = self.mesh = None
        self.path = None
        self.dirty = False
        self.results_stale = False
        self.current = ("none", None)
        self.viewer.clear_all()
        self.viewer.render()
        self.rebuild_tree()
        self.set_panel(EmptyPanel(self))
        self.update_title()

    def open_study(self, path=None):
        if self.busy() or not self.maybe_save():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self, "Open study", self.settings.value("last_dir", os.path.expanduser("~")),
                "FEA studies (*.feastudy);;All files (*)")
            if not path:
                return
        try:
            s = Study.load(path)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"Could not open the study:\n{e}")
            return
        self.settings.setValue("last_dir", os.path.dirname(path))
        self.study = s
        self.path = path if not path.startswith(resource("examples")) else None
        self.dirty = False
        self.mesh = None
        self.mesh_stale = True
        self.results_stale = False
        self.geom = None

        def after():
            self.dirty = False
            if s.results is not None:
                self.current = ("results", None)
                self.rebuild_tree()
                self.show_panel_for_current()
                self.draw_results(reset_camera=True)
            self.update_title()

        if s.step_bytes:
            self.load_geometry(then=after)
        else:
            self.rebuild_tree()
        self.update_title()

    def save(self):
        if not self.path:
            return self.save_as()
        try:
            self.study.save(self.path)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"Could not save:\n{e}")
            return False
        self.dirty = False
        self.update_title()
        self.log(f"Saved {self.path}")
        return True

    def save_as(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save study", self._default_name(".feastudy"),
                                              "FEA studies (*.feastudy)")
        if not path:
            return False
        if not path.lower().endswith(".feastudy"):
            path += ".feastudy"
        self.path = path
        self.settings.setValue("last_dir", os.path.dirname(path))
        return self.save()

    def closeEvent(self, ev):
        if self.worker is not None and self.worker.isRunning():
            self.worker.cancel()
            self.worker.wait(5000)
        for w in getattr(self, "_beam_windows", []):
            try:
                if w.isVisible() and not w.close():
                    ev.ignore()
                    return
            except RuntimeError:            # already deleted
                pass
        if self.maybe_save():
            self.viewer.close()
            ev.accept()
        else:
            ev.ignore()

    # ================================================================ help
    def open_beam_calculator(self, path=None):
        """Classical beam theory in its own window; several can be open at once."""
        from .beam_window import BeamWindow
        w = BeamWindow(None, path)
        self._beam_windows = [b for b in getattr(self, "_beam_windows", []) if b.isVisible()]
        self._beam_windows.append(w)
        w.show()
        return w

    def show_help(self):
        d = QDialog(self)
        d.setWindowTitle("How to use")
        d.resize(720, 640)
        v = QVBoxLayout(d)
        t = QTextBrowser()
        t.setOpenExternalLinks(True)
        p = resource("docs", "USER_GUIDE.md")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                t.setMarkdown(f.read())
        else:
            t.setPlainText("See USER_GUIDE.md in the docs folder.")
        v.addWidget(t)
        b = QDialogButtonBox(QDialogButtonBox.Close)
        b.rejected.connect(d.reject)
        v.addWidget(b)
        d.exec()

    def show_about(self):
        d = QDialog(self)
        d.setWindowTitle("About")
        v = QVBoxLayout(d)
        lab = QLabel()
        pm = QPixmap(resource("assets", "logo.png"))
        if not pm.isNull():
            lab.setPixmap(pm.scaledToWidth(520, Qt.SmoothTransformation))
        v.addWidget(lab)
        t = QLabel(f"<b>{APP_NAME}</b> version {__version__}<br><br>"
                   "Stress analysis of solid parts from STEP files: 10-node tetrahedral elements, "
                   "linear elastic and elastic-plastic (von Mises) analysis, lift-off contact "
                   "and bolts. A separate beam calculator (File menu) uses classical beam theory for "
                   "ordinary beams.<br><br>"
                   "This is a preliminary engineering tool, not verified commercial software. "
                   "Check governing results by hand or with a QA'd program before they go "
                   "into a sealed calculation.")
        t.setWordWrap(True)
        v.addWidget(t)
        b = QDialogButtonBox(QDialogButtonBox.Ok)
        b.accepted.connect(d.accept)
        v.addWidget(b)
        d.exec()
