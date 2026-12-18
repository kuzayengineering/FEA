"""The 3D view: shows the part, lets the user click faces, and draws results."""
import numpy as np
from PySide6.QtCore import Signal, QObject
from pyvistaqt import QtInteractor

from .. import render
from ..render import item_color  # noqa: F401  (used by the main window)


class _Signals(QObject):
    face_clicked = Signal(int, bool)      # face number, ctrl held
    point_probed = Signal(int)            # node index (results mode)


class Viewer(QtInteractor):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.sig = _Signals()
        self.face_clicked = self.sig.face_clicked
        self.point_probed = self.sig.point_probed
        self.set_background("#f4f6fa", top="#c9d3e3")
        self.add_axes(line_width=3)
        self.geom = None
        self.geo_mesh = self.geo_actor = None
        self.res_mesh = self.res_actor = None
        self.res_vals = None
        self.mode = "model"
        self._press = None
        import vtk
        self.picker = vtk.vtkCellPicker()
        self.picker.SetTolerance(0.0005)
        self.iren.add_observer("LeftButtonPressEvent", self._on_press)
        self.iren.add_observer("LeftButtonReleaseEvent", self._on_release)

    # ------------------------------------------------------------- picking
    def _on_press(self, obj, ev):
        self._press = self.iren.get_event_position()

    def _on_release(self, obj, ev):
        if self._press is None:
            return
        pos = self.iren.get_event_position()
        moved = abs(pos[0] - self._press[0]) + abs(pos[1] - self._press[1])
        self._press = None
        if moved > 3:            # it was a drag (rotate), not a click
            return
        self.pick_at(pos, bool(self.iren.interactor.GetControlKey()))

    def pick_at(self, pos, ctrl=False):
        actor = self.geo_actor if self.mode == "model" else self.res_actor
        if actor is None:
            return
        self.picker.InitializePickList()
        self.picker.AddPickList(actor)
        self.picker.PickFromListOn()
        if not self.picker.Pick(pos[0], pos[1], 0, self.renderer):
            return
        cid = self.picker.GetCellId()
        if cid < 0:
            return
        if self.mode == "model":
            self.face_clicked.emit(int(self.geo_mesh.cell_data["face"][cid]), ctrl)
        else:
            p = np.array(self.picker.GetPickPosition())
            ids = np.array(self.res_mesh.get_cell(cid).point_ids)
            pts = self.res_mesh.points[ids]
            self.point_probed.emit(int(ids[np.argmin(np.linalg.norm(pts - p, axis=1))]))

    # ------------------------------------------------------------ geometry
    def clear_all(self):
        self.clear()
        self.add_axes(line_width=3)
        self.geo_actor = self.res_actor = None

    def show_geometry(self, geom, reset_camera=True):
        self.geom = geom
        self.mode = "model"
        cam = self.camera_position
        self.clear_all()
        self.geo_mesh, self.geo_actor = render.draw_geometry(self, geom)
        if reset_camera:
            self.view_iso()
        else:
            self.camera_position = cam

    def color_faces(self, face_colors):
        if self.geo_mesh is None:
            return
        rgb = np.tile(render.BASE, (self.geo_mesh.n_cells, 1))
        f = self.geo_mesh.cell_data["face"]
        for tag, c in face_colors.items():
            rgb[f == tag] = c
        self.geo_mesh.cell_data["rgb"] = rgb
        self.render()

    def show_arrows(self, arrows):
        if self.geom is not None:
            render.draw_arrows(self, self.geom, arrows)
        self.render()

    def show_fe_mesh(self, mesh, visible=True):
        self.remove_actor("femesh")
        if visible and mesh is not None:
            self.add_mesh(render.lines_polydata(mesh.nodes, render.tri6_edges(mesh.tris)),
                          color="#3a4250", line_width=0.6, name="femesh", pickable=False,
                          opacity=0.8)
        self.render()

    # ------------------------------------------------------------- results
    def show_results(self, res, key, step, scale, clim=None, above_yield=False,
                     show_edges=False, show_undeformed=True, reset_camera=False):
        self.mode = "results"
        cam = self.camera_position
        self.clear_all()
        self.res_mesh, self.res_actor, self.res_vals = render.draw_results(
            self, res, key, step, scale, clim, above_yield, show_edges, show_undeformed)
        if reset_camera:
            self.view_iso()
        else:
            self.camera_position = cam
        self.render()

    def probe_label(self, node, text):
        if self.res_mesh is None:
            return
        self.add_point_labels([self.res_mesh.points[node]], [text], point_size=10,
                              point_color="#111111", font_size=12, shape_opacity=0.85,
                              name="probe", always_visible=True)
        self.render()

    # --------------------------------------------------------------- views
    def view_iso(self):
        render.set_view(self, "iso")
        self.render()

    def set_view(self, name):
        render.set_view(self, name)
        self.render()
