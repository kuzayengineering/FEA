"""Start the app."""
import os
import sys


def _frozen_setup():
    """When running as a packaged .exe, point PARDISO at the bundled Intel MKL library."""
    base = getattr(sys, "_MEIPASS", None)
    if not base:
        return
    os.environ.setdefault("MKL_THREADING_LAYER", "INTEL")   # the bundled layer (libiomp5)
    if os.environ.get("PYPARDISO_MKL_RT"):
        return
    import glob
    hits = sorted(glob.glob(os.path.join(base, "**", "*mkl_rt*"), recursive=True), key=len)
    if hits:
        os.environ["PYPARDISO_MKL_RT"] = hits[0]


def main():
    _frozen_setup()
    if "--finish-update" in sys.argv:          # started by the old version to install us
        from ..updates import finish_update
        i = sys.argv.index("--finish-update")
        sys.exit(0 if finish_update(sys.argv[i + 1], int(sys.argv[i + 2])) else 1)
    if "--selftest" in sys.argv:
        from ..selftest import run
        sys.exit(0 if run() else 1)
    # keep VTK/Qt happy on high-DPI screens
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")
    if sys.platform == "win32":
        try:   # own taskbar icon instead of the Python one
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("KuzayEngineering.FEA")
        except Exception:
            pass
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QIcon
    app = QApplication(sys.argv)
    app.setApplicationName("Kuzay Engineering FEA")
    app.setOrganizationName("Kuzay Engineering")
    app.setStyle("Fusion")
    from .main_window import MainWindow, resource
    app.setWindowIcon(QIcon(resource("assets", "icon.png")))
    w = MainWindow()
    w.show()
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if args:
        p = args[0]
        if p.lower().endswith(".feastudy"):
            w.open_study(p)
        else:
            w.open_step(p)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
