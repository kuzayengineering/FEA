# PyInstaller recipe for the stand-alone app:   pyinstaller packaging/kuzay_fea.spec
import glob
import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

root = os.path.abspath(os.path.join(SPECPATH, ".."))

binaries = []
# Gmsh's shared library sits outside the Python package; put it next to gmsh.py
for pat in ("gmsh*.dll", "libgmsh*.so*", "libgmsh*.dylib"):
    binaries += [(p, ".") for p in glob.glob(os.path.join(sys.prefix, "**", pat), recursive=True)]
# Intel MKL for the PARDISO direct solver (Windows wheels keep it in Library/bin).
# Take the core, interface and threading libraries; leave out the large optional parts.
skip = ("sycl", "scalapack", "blacs", "cdft", "pgi", "tbb", "_db")
for folder in (os.path.join(sys.prefix, "Library", "bin"), os.path.join(sys.prefix, "lib")):
    for p in glob.glob(os.path.join(folder, "*")):
        n = os.path.basename(p).lower()
        if ((n.startswith(("mkl_", "libmkl_", "libiomp5")) and not any(k in n for k in skip)
             and not n.endswith((".a", ".dbg", ".lib")))):
            binaries.append((p, "."))

datas = [(os.path.join(root, "feaapp", "assets"), "assets"),
         (os.path.join(root, "examples"), "examples"),
         (os.path.join(root, "docs"), "docs")]
datas += collect_data_files("reportlab") + collect_data_files("pyvista")

hidden = (collect_submodules("vtkmodules", filter=lambda n: ".web" not in n and ".test" not in n)
          + collect_submodules("pyvista", filter=lambda n: "trame" not in n and "jupyter" not in n)
          + ["pyvistaqt", "pypardiso", "scipy.sparse.linalg", "matplotlib.backends.backend_qtagg",
             "matplotlib.backends.backend_agg"])

a = Analysis([os.path.join(root, "packaging", "launch.py")], pathex=[root], binaries=binaries,
             datas=datas, hiddenimports=hidden,
             excludes=["tkinter", "PyQt5", "PyQt6", "IPython", "jupyter", "trame",
                       "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets",
                       "PySide6.QtWebEngineQuick", "PySide6.Qt3DCore", "PySide6.QtQuick3D"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="KuzayFEA",
          icon=os.path.join(root, "feaapp", "assets", "icon.ico"), console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="KuzayFEA")
